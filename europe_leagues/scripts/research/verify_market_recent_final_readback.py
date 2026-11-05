"""第155轮全258目标、混合季监督/缓存、2832指标与报告独立复读。"""
from collections import Counter
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.research_market_recent_models import FOLDER, POLICY, SPECS, RECEIPT, sources
from scripts.research.research_market_geometry_tree import independent_vectors
from scripts.research.research_market_prequential_core import numeric, fingerprint
from scripts.research.research_state_exposure import WORK, hashes_readback


def top(p):
    return max(range(3), key=lambda c: p[c])


def verify():
    output = WORK / "change_direction_round155_report_readback_2026-11-01.json"
    assert not output.exists()
    paths = {name: WORK / f"change_direction_round155_{name}_2026-11-01.json"
             for name in ("final_audit", "pipeline", "metrics", "day_risk_audit", "eligibility")}
    report_path = WORK / "change_direction_round155_method_2026-11-01.md"
    final, state, m, rr, eligibility = (load(paths[key]) for key in paths)
    v = load(RECEIPT)
    assert final["status"] == "PASS_FINAL_READBACK"
    assert state["status"] == m["status"] == v["status"] == "PASS" and state["stage"] == "complete"
    assert rr["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert v["refits"] == v["partition_checks"] == v["target_pollution_checks"] == 352
    assert m["independent_probability_metric_groups"] == rr["independent_scalar_metric_groups"] == 2832
    hashes = dict(final["source_hashes"])
    hashes_readback(hashes)
    assert all(hashes[path] == value for path, value in sources().items())
    assert load(FOLDER / "model_policy.json") == POLICY and "minimum_current_days" not in POLICY
    rows, summary, pool, folds = (load(FOLDER / (name+".json"))
                                  for name in ("predictions", "summary", "features", "folds"))
    ri, fi = {r["id"]: r for r in rows}, {r["id"]: r for r in pool}
    assert len(rows) == len(ri) == 258 and len(pool) == len(fi) == 1433 and len(folds) == 88
    names = list(summary["overall"])
    new = [name for name in names if name.startswith("market_recent155_")]
    assert len(names) == 354 and len(new) == 12
    parent = {r["id"]: r for r in load(WORK / "change_direction_round154_2026-11-01/predictions.json")}
    assert set(parent) == set(ri)
    fusion_checks = vector_checks = 0
    for row in pool:
        for design in ("compact", "expanded"):
            independent_vectors(row, design)
            vector_checks += 2
    assert vector_checks == v["independent_vector_checks"] == 5732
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
    index = {}
    for entry in load(FOLDER / "oof_cache.json"):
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
    assert detail["qualification_changes_from154"] == eligibility["parent_qualification_changes"]
    assert detail["oldest_day_age_min_median_max"] == eligibility["oldest_day_age_min_median_max"]
    coverage, expected_keys = [], set()
    learned = consumptions = selected_steps = 0
    training = {}
    for fold in folds:
        coverage.extend(fold["target_ids"])
        q = qualified[fold["date"], fold["league"]]
        assert fold["training_ids"] == q["training_ids"] and fold["target_ids"] == q["target_ids"]
        assert set(fold["schemes"]) == set(SPECS)
        for segment, ids in (
            ("selection", q["selection_ids"]), ("calibration", q["calibration_ids"]),
            ("conditional_selection", q["selection_supervision_ids"][1])):
            old = sum(fi[key]["season"] == "2025" for key in ids)
            current = sum(fi[key]["season"] == "2026" for key in ids)
            total = .25*old+current
            assert old+current == len(ids)
            assert q["segment_season_counts"][segment] == {
                "old_rows": old, "current_rows": current, "effective_weight": total,
                "current_weight_fraction": current/total if total else None}
        for name, spec in SPECS.items():
            meta = fold["schemes"][name]
            for key in ("training_ids", "target_season", "boundary", "selection_ids",
                        "calibration_ids", "selection_supervision_ids", "learned", "cold_start_reasons"):
                assert meta[key] == q[key]
            assert meta["recent_history_days"] == q["recent_history_days"]
            assert q["recent_history_days"] == sorted({fi[key]["date"] for key in q["training_ids"]})[-20:]
            assert len(meta["oof_days"]) == len(q["oof_history"])
            for daily, receipt in zip(q["oof_history"], meta["oof_days"]):
                key = (fold["league"], daily["season"], daily["date"], spec["design"], spec["depth"])
                record = index[key]
                expected_keys.add(key)
                assert receipt == {
                    "date": daily["date"], "season": daily["season"],
                    "training_ids": daily["training_ids"], "target_ids": daily["target_ids"],
                    "learned": not daily["reasons"], "cold_start_reasons": daily["reasons"],
                    "record_hash": fingerprint(record)}
                assert daily["date"] < fold["date"]
                consumptions += 1
            if meta["learned"]:
                learned += 1
                maximum = max(meta["selected_steps"])
                selected_steps += maximum
                assert all(step in (0, 5, 10, 20, 40, 80) for step in meta["selected_steps"])
                assert all(0 <= alpha <= 1 for alpha in meta["selected_lambda"])
                assert meta["full_fit"]["training_ids"] == q["training_ids"]
                assert len(meta["full_fit"]["steps"]) == maximum
                assert all(len(points) == 6 for points in meta["selection_checkpoints"])
                for head, points in enumerate(meta["selection_checkpoints"]):
                    total = math.fsum(.25 if fi[key]["season"] == "2025" else 1.
                                      for key in q["selection_supervision_ids"][head])
                    assert all(p["shrink"]["effective_weight"] == total for p in points)
            else:
                assert meta["selected_steps"] == [0, 0] and meta["selected_lambda"] == [0., 0.]
                assert meta["selected_offset"] == 0
                assert all(ri[key]["arms"][name] == ri[key]["arms"]["market"] for key in fold["target_ids"])
            counts = [q["segment_season_counts"][s] for s in ("selection", "calibration")]
            training[name, fold["date"], fold["league"]] = [
                str(meta["learned"]), "/".join(str(step) for step in meta["selected_steps"]),
                "/".join(f"{alpha:.12g}" for alpha in meta["selected_lambda"]),
                str(meta["selected_offset"]),
                "/".join(str(len(keys)) for keys in meta["selection_supervision_ids"]),
                str(len(meta["calibration_ids"])),
                *[f"{c['old_rows']}/{c['current_rows']}" for c in counts],
                f"{q['oldest_selected_day_age_days']}/{q['selected_date_span_days']}"]
    assert Counter(coverage) == Counter(ri.keys()) and expected_keys == set(index)
    assert learned == eligibility["learned_folds_per_scheme"]*4
    assert v["binary_shrink_optimality_checks"] == learned*12
    assert v["offset_candidate_checks"] == learned*13 and v["nll_factorization_checks"] == learned
    assert v.get("full_tree_fits", 0) == selected_steps*2 and consumptions == v["oof_day_identity_checks"]
    for name, d in detail["training_diagnostics"].items():
        assert d["learned_folds"] == eligibility["learned_folds_per_scheme"]
        assert d["cold_start_target_ids"] == eligibility["cold_target_ids_per_scheme"]
        for f, saved in zip(folds, d["by_fold"]):
            assert all(saved[key] == f["schemes"][name][key] for key in (
                "learned", "cold_start_reasons", "selected_steps", "selected_lambda", "selected_offset",
                "selection_supervision_ids", "selection_ids", "calibration_ids"))
            assert all(saved[key] == qualified[f["date"], f["league"]][key] for key in (
                "segment_season_counts", "oldest_selected_day_age_days", "selected_date_span_days"))
    groups = {
        "overall": {"all": rows},
        "by_league": {l: [r for r in rows if r["league"] == l] for l in summary["by_league"]},
        "by_month": {m: [r for r in rows if r["date"][:7] == m] for m in summary["by_month"]}}
    group_checks = 0
    for scope, grouped in groups.items():
        for group, selected in grouped.items():
            for name in names:
                calculated = metrics(selected, name)
                stored = summary["overall"][name] if scope == "overall" else summary[scope][group][name]
                assert calculated == stored
                assert all(detail[scope][group][name][key] == value for key, value in calculated.items())
                group_checks += 1
    assert group_checks == 2832
    auc_checks = 0
    for name, values in detail["three_class_ranking_descriptive"].items():
        for c in range(3):
            pos = [r["arms"][name][c] for r in rows if r["label"] == c]
            neg = [r["arms"][name][c] for r in rows if r["label"] != c]
            auc = math.fsum((p > n)+.5*(p == n) for p in pos for n in neg)/(len(pos)*len(neg))
            assert abs(values[str(c)]-auc) < 1e-12
            auc_checks += 1
    assert auc_checks == 42
    tables = [[p.strip() for p in line.split("|")[1:-1]]
              for line in report_path.read_text().splitlines() if line.startswith("|")]
    overall = {r[0]: r[1:] for r in tables if len(r) == 7 and r[0] in new}
    subgroup = {(r[0], r[1], r[2]): r[3:] for r in tables if len(r) == 8 and r[2] in new}
    comparisons = {(r[0], r[1]): r[2:] for r in tables if len(r) == 6 and r[0] in new}
    ranking = {r[0]: r[1:] for r in tables if len(r) == 4 and r[0] in new+["market", "round94_best"]}
    training_rows = {(r[0], r[1], r[2]): r[3:] for r in tables if len(r) == 12 and r[0] in SPECS}
    assert len(overall) == 12 and len(subgroup) == 84 and len(comparisons) == 12 and len(ranking) == 14
    assert training_rows == training and len(training) == 352
    for name in new:
        q, d = summary["overall"][name], detail["overall"]["all"][name]
        h = d["high_confidence_errors"]["0.7"]
        assert overall[name] == [str(q["hits"]), f"{q['accuracy']:.4f}", f"{q['nll']:.6f}",
                                 f"{q['brier']:.6f}", f"{d['ece10_descriptive']:.6f}",
                                 f"{h['errors']}/{h['samples']}"]
    for scope in ("by_league", "by_month"):
        for group, values in detail[scope].items():
            for name in new:
                q = values[name]
                assert subgroup[scope, group, name] == [str(q["samples"]), str(q["hits"]),
                    f"{q['nll']:.6f}", f"{q['brier']:.6f}", f"{q['ece10_descriptive']:.6f}"]
    for name, values in detail["three_class_ranking_descriptive"].items():
        assert ranking[name] == [f"{values[str(c)]:.6f}" for c in range(3)]
    for c in detail["matched_comparisons"].values():
        control, candidate = c["control"], c["candidate"]
        gain = sum(top(r["arms"][candidate]) == r["label"] and top(r["arms"][control]) != r["label"] for r in rows)
        loss = sum(top(r["arms"][candidate]) != r["label"] and top(r["arms"][control]) == r["label"] for r in rows)
        a, b = summary["overall"][control], summary["overall"][candidate]
        assert comparisons[candidate, control] == [f"{gain}/{loss}", str(gain-loss),
                                                   f"{b['nll']-a['nll']:.6f}", f"{b['brier']-a['brier']:.6f}"]
    candidate = max(summary["overall"][name]["hits"] for name in new)
    historical = max(summary["overall"][name]["hits"] for name in names if name not in new)
    assert final["candidate_best_hits"] == candidate and final["historical_best_hits"] == historical
    assert final["goal_achieved"] == (max(candidate, historical) >= 168)
    hashes[str(paths["final_audit"])] = digest(paths["final_audit"])
    hashes_readback(hashes)
    save(output, {
        "status": "PASS_REPORT_AND_FINAL_SOURCE_READBACK", "round": 155,
        "full_target_denominator": 258, "candidate_best_hits": candidate, "historical_best_hits": historical,
        "inherited_arms_preserved": 342, "fusion_probability_checks": fusion_checks,
        "real_head_vector_checks": vector_checks, "independent_metric_groups": group_checks,
        "independent_auc_checks": auc_checks, "cache_records_rechecked": len(index),
        "history_day_consumptions_rechecked": consumptions, "training_report_rows": 352,
        "source_hashes": hashes, "sources_rechecked": len(hashes), "production_activation": False,
        "scope": "complete_readback_not_additional_refitting"})
    print("REPORT_FINAL_READBACK_PASS", 155, candidate, historical, len(hashes), flush=True)


if __name__ == "__main__":
    verify()
