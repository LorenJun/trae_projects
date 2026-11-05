"""第154轮全目标、分支监督/缓存、指标及报告复读；不替代前置独立重拟合。"""
from collections import Counter
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.research_market_separate_models import FOLDER, POLICY, SPECS, RECEIPT, sources
from scripts.research.research_market_geometry_tree import independent_vectors
from scripts.research.research_market_prequential_core import numeric, fingerprint
from scripts.research.research_state_exposure import WORK, hashes_readback


def top(p):
    return max(range(3), key=lambda c: p[c])


def verify():
    output = WORK / "change_direction_round154_report_readback_2026-11-01.json"
    assert not output.exists()
    final_path = WORK / "change_direction_round154_final_audit_2026-11-01.json"
    state_path = WORK / "change_direction_round154_pipeline_2026-11-01.json"
    report_path = WORK / "change_direction_round154_method_2026-11-01.md"
    metric_path = WORK / "change_direction_round154_metrics_2026-11-01.json"
    risk_path = WORK / "change_direction_round154_day_risk_audit_2026-11-01.json"
    eligibility_path = WORK / "change_direction_round154_eligibility_2026-11-01.json"
    final, state, m, rr, eligibility, v = (
        load(path) for path in (final_path, state_path, metric_path, risk_path, eligibility_path, RECEIPT))
    assert final["status"] == "PASS_FINAL_READBACK"
    assert state["status"] == m["status"] == v["status"] == "PASS"
    assert state["stage"] == "complete" and rr["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert v["refits"] == v["partition_checks"] == v["target_pollution_checks"] == 352
    assert m["independent_probability_metric_groups"] == rr["independent_scalar_metric_groups"] == 2736
    assert v["independent_vector_checks"] == 5732
    hashes = dict(final["source_hashes"])
    hashes_readback(hashes)
    assert all(hashes[path] == value for path, value in sources().items())
    assert load(FOLDER / "model_policy.json") == POLICY
    rows, summary, pool, folds = (load(FOLDER / (name+".json"))
                                  for name in ("predictions", "summary", "features", "folds"))
    ri, fi = {r["id"]: r for r in rows}, {r["id"]: r for r in pool}
    assert len(rows) == len(ri) == 258 and len(pool) == len(fi) == 1433 and len(folds) == 88
    names = list(summary["overall"])
    new = [name for name in names if name.startswith("market_separate154_")]
    assert len(names) == 342 and len(new) == 12
    parent = {r["id"]: r for r in load(WORK / "change_direction_round153_2026-11-01/predictions.json")}
    assert set(parent) == set(ri)
    fusion_checks = vector_checks = 0
    for row in pool:
        for design in ("compact", "expanded"):
            independent_vectors(row, design)
            vector_checks += 2
    assert vector_checks == 5732
    for row in rows:
        assert set(row["arms"]) == set(names)
        assert all(row[key] == parent[row["id"]][key] for key in (
            "date", "league", "label", "goals", "home", "away"))
        assert all(row["arms"][name] == p for name, p in parent[row["id"]]["arms"].items())
        for name in new:
            p = row["arms"][name]
            assert all(math.isfinite(value) and value > 0 for value in p)
            assert abs(math.fsum(p)-1) < 1e-10
            for suffix, base in (("_market25", "market"), ("_round94_25", "round94_best")):
                if name.endswith(suffix):
                    pure = name[:-len(suffix)]
                    assert p == [.25*row["arms"][pure][c]+.75*row["arms"][base][c] for c in range(3)]
                    fusion_checks += 1
    assert fusion_checks == 2064
    cache = load(FOLDER / "oof_cache.json")
    index = {}
    for entry in cache:
        record = entry["record"]
        assert entry["hash"] == fingerprint(record)
        spec = record["spec"]
        key = (record["league"], record["season"], record["date"], spec["design"], spec["depth"])
        assert key not in index
        index[key] = record
        train = [r for r in pool if r["league"] == record["league"] and r["date"] < record["date"]]
        daily = sorted((r for r in pool if r["league"] == record["league"] and
                        r["season"] == record["season"] and r["date"] == record["date"]),
                       key=lambda r: r["id"])
        assert record["training_ids"] == record["fit"]["training_ids"] == [r["id"] for r in train]
        assert record["target_ids"] == [r["id"] for r in daily]
        assert record["input_hash"] == fingerprint([numeric(r) for r in train+daily])
        assert record["fit"]["head_widths"] == (
            [54, 58] if spec["design"] == "compact" else [118, 122])
        assert [p["steps"] for p in record["checkpoints"]] == [0, 5, 10, 20, 40, 80]
        assert record["checkpoints"][0]["probabilities"] == [r["arms"]["market"] for r in daily]
    assert len(index) == v["oof_unique_fit_calls"] == eligibility["unique_oof_dates_per_scheme"]*4
    assert v["oof_checks"]["target_pollution_checks"] == len(index)
    qualified = {(f["date"], f["league"]): f for f in eligibility["folds"]}
    detail = rr["detail"]
    coverage, expected_keys = [], set()
    learned = consumptions = selected_steps = 0
    training = {}
    for fold in folds:
        coverage.extend(fold["target_ids"])
        q = qualified[fold["date"], fold["league"]]
        assert fold["training_ids"] == q["training_ids"] and fold["target_ids"] == q["target_ids"]
        assert set(fold["schemes"]) == set(SPECS)
        for name, spec in SPECS.items():
            meta = fold["schemes"][name]
            for key in ("training_ids", "target_season", "boundary", "selection_ids",
                        "calibration_ids", "selection_supervision_ids", "learned", "cold_start_reasons"):
                assert meta[key] == q[key]
            expected_days = sorted({fi[key]["date"] for key in q["training_ids"]
                                    if fi[key]["season"] == q["target_season"]})
            assert meta["current_history_days"] == expected_days
            assert len(meta["oof_days"]) == len(q["oof_history"])
            for daily, receipt in zip(q["oof_history"], meta["oof_days"]):
                key = (fold["league"], q["target_season"], daily["date"], spec["design"], spec["depth"])
                record = index[key]
                expected_keys.add(key)
                assert receipt == {
                    "date": daily["date"], "training_ids": daily["training_ids"],
                    "target_ids": daily["target_ids"], "learned": not daily["reasons"],
                    "cold_start_reasons": daily["reasons"], "record_hash": fingerprint(record)}
                assert daily["date"] < fold["date"]
                consumptions += 1
            if meta["learned"]:
                learned += 1
                maximum = max(meta["selected_steps"])
                selected_steps += maximum
                assert all(step in (0, 5, 10, 20, 40, 80) for step in meta["selected_steps"])
                assert all(0 <= weight <= 1 for weight in meta["selected_lambda"])
                assert meta["full_fit"]["training_ids"] == q["training_ids"]
                assert len(meta["full_fit"]["steps"]) == maximum
                assert len(meta["selection_checkpoints"]) == 2
                assert all(len(points) == 6 for points in meta["selection_checkpoints"])
            else:
                assert meta["selected_steps"] == [0, 0] and meta["selected_lambda"] == [0., 0.]
                assert meta["selected_offset"] == 0
                assert all(ri[key]["arms"][name] == ri[key]["arms"]["market"] for key in fold["target_ids"])
            training[name, fold["date"], fold["league"]] = [
                str(meta["learned"]), "/".join(str(step) for step in meta["selected_steps"]),
                "/".join(f"{weight:.12g}" for weight in meta["selected_lambda"]),
                str(meta["selected_offset"]),
                "/".join(str(len(keys)) for keys in meta["selection_supervision_ids"]),
                str(len(meta["calibration_ids"]))]
    assert Counter(coverage) == Counter(ri.keys()) and expected_keys == set(index)
    assert learned == eligibility["learned_folds_per_scheme"]*4
    assert v["binary_shrink_optimality_checks"] == learned*12
    assert v["offset_candidate_checks"] == learned*13 and v["nll_factorization_checks"] == learned
    assert v.get("full_tree_fits", 0) == selected_steps*2
    assert consumptions == v["oof_day_identity_checks"]
    for name, diagnostic in detail["training_diagnostics"].items():
        assert diagnostic["learned_folds"] == eligibility["learned_folds_per_scheme"]
        assert diagnostic["cold_start_target_ids"] == eligibility["cold_target_ids_per_scheme"]
        expected = [{**{key: fold[key] for key in ("date", "league", "target_ids")},
                     **{key: fold["schemes"][name][key] for key in (
                         "learned", "cold_start_reasons", "selected_steps", "selected_lambda",
                         "selected_offset", "selection_supervision_ids", "selection_ids", "calibration_ids")}}
                    for fold in folds]
        assert diagnostic["by_fold"] == expected
    group_checks = 0
    groups = {
        "overall": {"all": rows},
        "by_league": {l: [r for r in rows if r["league"] == l] for l in summary["by_league"]},
        "by_month": {m: [r for r in rows if r["date"][:7] == m] for m in summary["by_month"]}}
    for scope, grouped in groups.items():
        for group, selected in grouped.items():
            for name in names:
                calculated = metrics(selected, name)
                stored = summary["overall"][name] if scope == "overall" else summary[scope][group][name]
                assert calculated == stored
                assert all(detail[scope][group][name][key] == value for key, value in calculated.items())
                group_checks += 1
    assert group_checks == 2736
    auc_checks = 0
    for name, values in detail["three_class_ranking_descriptive"].items():
        for c in range(3):
            positive = [r["arms"][name][c] for r in rows if r["label"] == c]
            negative = [r["arms"][name][c] for r in rows if r["label"] != c]
            auc = math.fsum((p > n)+.5*(p == n) for p in positive for n in negative) / (
                len(positive)*len(negative))
            assert abs(values[str(c)]-auc) < 1e-12
            auc_checks += 1
    assert auc_checks == 42
    text = report_path.read_text()
    tables = [[part.strip() for part in line.split("|")[1:-1]]
              for line in text.splitlines() if line.startswith("|")]
    overall = {row[0]: row[1:] for row in tables if len(row) == 7 and row[0] in new}
    subgroup = {(row[0], row[1], row[2]): row[3:] for row in tables if len(row) == 8 and row[2] in new}
    comparisons = {(row[0], row[1]): row[2:] for row in tables if len(row) == 6 and row[0] in new}
    ranking = {row[0]: row[1:] for row in tables if len(row) == 4 and row[0] in new+["market", "round94_best"]}
    training_rows = {(row[0], row[1], row[2]): row[3:] for row in tables
                     if len(row) == 9 and row[0] in SPECS}
    assert len(overall) == 12 and len(subgroup) == 84 and len(comparisons) == 12 and len(ranking) == 14
    assert training_rows == training and len(training) == 352
    for name in new:
        q, d = summary["overall"][name], detail["overall"]["all"][name]
        high = d["high_confidence_errors"]["0.7"]
        assert overall[name] == [
            str(q["hits"]), f"{q['accuracy']:.4f}", f"{q['nll']:.6f}", f"{q['brier']:.6f}",
            f"{d['ece10_descriptive']:.6f}", f"{high['errors']}/{high['samples']}"]
    for scope in ("by_league", "by_month"):
        for group, values in detail[scope].items():
            for name in new:
                q = values[name]
                assert subgroup[scope, group, name] == [
                    str(q["samples"]), str(q["hits"]), f"{q['nll']:.6f}", f"{q['brier']:.6f}",
                    f"{q['ece10_descriptive']:.6f}"]
    for name, values in detail["three_class_ranking_descriptive"].items():
        assert ranking[name] == [f"{values[str(c)]:.6f}" for c in range(3)]
    for c in detail["matched_comparisons"].values():
        control, candidate = c["control"], c["candidate"]
        gain = sum(top(r["arms"][candidate]) == r["label"] and
                   top(r["arms"][control]) != r["label"] for r in rows)
        loss = sum(top(r["arms"][candidate]) != r["label"] and
                   top(r["arms"][control]) == r["label"] for r in rows)
        a, b = summary["overall"][control], summary["overall"][candidate]
        assert comparisons[candidate, control] == [
            f"{gain}/{loss}", str(gain-loss), f"{b['nll']-a['nll']:.6f}", f"{b['brier']-a['brier']:.6f}"]
    candidate_hits = max(summary["overall"][name]["hits"] for name in new)
    historical_hits = max(summary["overall"][name]["hits"] for name in names if name not in new)
    assert final["candidate_best_hits"] == candidate_hits and final["historical_best_hits"] == historical_hits
    assert final["goal_achieved"] == (max(candidate_hits, historical_hits) >= 168)
    hashes_readback(hashes)
    for path in (final_path, Path(__file__).resolve(), eligibility_path):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    save(output, {
        "status": "PASS_REPORT_AND_FINAL_SOURCE_READBACK", "round": 154,
        "full_target_denominator": 258, "candidate_best_hits": candidate_hits,
        "historical_best_hits": historical_hits, "inherited_arms_preserved": 330,
        "fusion_probability_checks": fusion_checks, "real_head_vector_checks": vector_checks,
        "independent_metric_groups": group_checks, "independent_auc_checks": auc_checks,
        "cache_records_rechecked": len(index), "history_day_consumptions_rechecked": consumptions,
        "report_rows": 12, "subgroup_report_rows": 84, "matched_comparison_rows": 12,
        "training_report_rows": 352, "source_hashes": hashes, "sources_rechecked": len(hashes),
        "production_activation": False, "scope": "complete_readback_not_additional_refitting"})
    print("REPORT_FINAL_READBACK_PASS", 154, candidate_hits, historical_hits, len(hashes), flush=True)


if __name__ == "__main__":
    verify()
