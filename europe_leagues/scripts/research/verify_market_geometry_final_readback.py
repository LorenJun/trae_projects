"""第153轮完整身份/缓存/指标/报告复读，不替代前置独立重拟合。"""
from collections import Counter
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.research_market_geometry_models import (
    FOLDER, POLICY, SPECS, RECEIPT, sources)
from scripts.research.research_market_geometry_tree import independent_vectors
from scripts.research.research_market_prequential_core import numeric, fingerprint
from scripts.research.research_state_exposure import WORK, hashes_readback


def top(p):
    return max(range(3), key=lambda c: p[c])


def verify():
    output = WORK / "change_direction_round153_report_readback_2026-11-01.json"
    assert not output.exists()
    paths = {
        key: WORK / f"change_direction_round153_{value}_2026-11-01.{extension}"
        for key, value, extension in (
            ("final", "final_audit", "json"), ("report", "method", "md"),
            ("metrics", "metrics", "json"), ("risk", "day_risk_audit", "json"),
            ("state", "pipeline", "json"), ("eligibility", "eligibility", "json"))}
    final, m, rr, state, eligibility = (
        load(paths[key]) for key in ("final", "metrics", "risk", "state", "eligibility"))
    v = load(RECEIPT)
    assert final["status"] == "PASS_FINAL_READBACK"
    assert v["status"] == m["status"] == state["status"] == "PASS"
    assert state["stage"] == "complete" and rr["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert v["refits"] == v["partition_checks"] == v["target_pollution_checks"] == 352
    assert v["independent_vector_checks"] == 5732
    assert m["independent_probability_metric_groups"] == rr["independent_scalar_metric_groups"] == 2640
    hashes = dict(final["source_hashes"])
    hashes_readback(hashes)
    assert all(hashes[path] == value for path, value in sources().items())
    assert load(FOLDER / "model_policy.json") == POLICY
    rows, summary, pool, folds = (
        load(FOLDER / (name+".json")) for name in ("predictions", "summary", "features", "folds"))
    ri, fi = {r["id"]: r for r in rows}, {r["id"]: r for r in pool}
    assert len(rows) == len(ri) == 258 and len(pool) == len(fi) == 1433 and len(folds) == 88
    names = list(summary["overall"])
    new = [name for name in names if name.startswith("market_geometry153_")]
    assert len(names) == 330 and len(new) == 12
    parent = {
        row["id"]: row for row in load(WORK / "change_direction_round152_2026-11-01/predictions.json")}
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
        train = [row for row in pool if row["league"] == record["league"]
                 and row["date"] < record["date"]]
        daily = sorted((row for row in pool if row["league"] == record["league"]
                        and row["season"] == record["season"] and row["date"] == record["date"]),
                       key=lambda row: row["id"])
        assert record["training_ids"] == record["fit"]["training_ids"] == [r["id"] for r in train]
        assert record["target_ids"] == [r["id"] for r in daily]
        assert record["input_hash"] == fingerprint([numeric(r) for r in train+daily])
        assert record["fit"]["head_widths"] == (
            [54, 58] if spec["design"] == "compact" else [118, 122])
        assert [point["steps"] for point in record["checkpoints"]] == [0, 5, 10, 20, 40, 80]
        assert record["checkpoints"][0]["probabilities"] == [r["arms"]["market"] for r in daily]
    assert len(index) == v["oof_unique_fit_calls"] == 332
    assert v["oof_checks"]["target_pollution_checks"] == len(index)
    qualified = {(f["date"], f["league"]): f for f in eligibility["folds"]}
    detail = rr["rounds"]["153"]
    coverage, expected_keys = [], set()
    learned = consumptions = selected_steps = 0
    selected_counts = {name: Counter() for name in SPECS}
    offset_counts = {name: Counter() for name in SPECS}
    zero, cold = {name: [] for name in SPECS}, {name: [] for name in SPECS}
    sizes = {name: {"selection": [], "calibration": []} for name in SPECS}
    for fold in folds:
        coverage.extend(fold["target_ids"])
        q = qualified[fold["date"], fold["league"]]
        assert fold["training_ids"] == q["training_ids"] and fold["target_ids"] == q["target_ids"]
        assert set(fold["schemes"]) == set(SPECS)
        for name, spec in SPECS.items():
            meta = fold["schemes"][name]
            for key in (
                "training_ids", "target_season", "boundary", "selection_ids",
                "calibration_ids", "learned", "cold_start_reasons"):
                assert meta[key] == q[key]
            expected_days = sorted({fi[key]["date"] for key in q["training_ids"]
                                    if fi[key]["season"] == q["target_season"]})
            assert meta["current_history_days"] == expected_days
            selected_counts[name][str(meta["selected_steps"])] += 1
            offset_counts[name][str(meta["selected_offset"])] += 1
            for daily, receipt in zip(q["oof_history"], meta["oof_days"]):
                key = (fold["league"], q["target_season"], daily["date"], spec["design"], spec["depth"])
                record = index[key]
                expected_keys.add(key)
                assert daily["date"] < fold["date"]
                assert receipt == {
                    "date": daily["date"], "training_ids": daily["training_ids"],
                    "target_ids": daily["target_ids"], "learned": not daily["reasons"],
                    "cold_start_reasons": daily["reasons"], "record_hash": fingerprint(record)}
                consumptions += 1
            assert len(meta["oof_days"]) == len(q["oof_history"])
            if meta["learned"]:
                learned += 1
                selected_steps += meta["selected_steps"]
                assert meta["full_fit"]["training_ids"] == q["training_ids"]
                assert len(meta["full_fit"]["steps"]) == meta["selected_steps"]
                assert meta["full_fit"]["head_widths"] == (
                    [54, 58] if spec["design"] == "compact" else [118, 122])
                for segment in ("selection", "calibration"):
                    sizes[name][segment].append(len(meta[segment+"_ids"]))
            else:
                cold[name].extend(fold["target_ids"])
                assert meta["selected_steps"] == meta["selected_lambda"] == meta["selected_offset"] == 0
                assert all(ri[key]["arms"][name] == ri[key]["arms"]["market"]
                           for key in fold["target_ids"])
            if meta["selected_lambda"] == 0:
                zero[name].extend(fold["target_ids"])
    assert Counter(coverage) == Counter(ri.keys())
    assert expected_keys == set(index)
    assert learned == 252 and v["shrink_optimality_checks"] == learned*6
    assert v["offset_candidate_checks"] == learned*13
    assert v.get("full_tree_fits", 0) == selected_steps*2
    assert consumptions == v["oof_day_identity_checks"] == detail["oof_day_consumptions"]
    for name, diagnostic in detail["training_diagnostics"].items():
        assert diagnostic["learned_folds"] == 63
        assert diagnostic["cold_start_target_ids"] == cold[name] and len(cold[name]) == 82
        assert diagnostic["zero_lambda_target_ids"] == zero[name]
        assert diagnostic["selected_steps_counts"] == {
            str(step): selected_counts[name][str(step)] for step in (0, 5, 10, 20, 40, 80)}
        assert diagnostic["selected_offset_counts"] == {
            str(i/10): offset_counts[name][str(i/10)] for i in range(-4, 9)}
        for segment, counts in sizes[name].items():
            assert diagnostic[segment+"_learned_min_median_max"] == [
                min(counts), statistics.median(counts), max(counts)]
    group_checks = 0
    groups = {
        "overall": {"all": rows},
        "by_league": {league: [r for r in rows if r["league"] == league] for league in summary["by_league"]},
        "by_month": {month: [r for r in rows if r["date"][:7] == month] for month in summary["by_month"]}}
    for scope, grouped in groups.items():
        for group, selected in grouped.items():
            for name in names:
                calculated = metrics(selected, name)
                stored = summary["overall"][name] if scope == "overall" else summary[scope][group][name]
                assert calculated == stored
                assert all(detail[scope][group][name][key] == value for key, value in calculated.items())
                group_checks += 1
    assert group_checks == 2640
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
    text = paths["report"].read_text()
    tables = [[part.strip() for part in line.split("|")[1:-1]]
              for line in text.splitlines() if line.startswith("|")]
    overall = {row[0]: row[1:] for row in tables if len(row) == 7 and row[0] in new}
    grouped = {(row[0], row[1]): row[2:] for row in tables if len(row) == 7 and row[1] in new}
    comparisons = {(row[0], row[1]): row[2:] for row in tables if len(row) == 6 and row[0] in new}
    ranking = {row[0]: row[1:] for row in tables
               if len(row) == 4 and row[0] in new+["market", "round94_best"]}
    training = {row[0]: row[1:] for row in tables if len(row) == 5 and row[0] in SPECS}
    ranges = {row[0]: row[1:] for row in tables if len(row) == 3 and row[0] in SPECS}
    assert len(overall) == 12 and len(grouped) == 84 and len(comparisons) == 12 and len(ranking) == 14
    assert len(training) == len(ranges) == 4
    for name, diagnostic in detail["training_diagnostics"].items():
        assert training[name] == [
            str(diagnostic["learned_folds"]),
            "/".join(str(diagnostic["selected_steps_counts"][str(s)]) for s in (0, 5, 10, 20, 40, 80)),
            str(len(diagnostic["zero_lambda_target_ids"])), str(len(diagnostic["cold_start_target_ids"]))]
        assert ranges[name] == [
            "/".join(str(value) for value in diagnostic[segment+"_learned_min_median_max"])
            for segment in ("selection", "calibration")]
    for name in new:
        q, risk = summary["overall"][name], detail["overall"]["all"][name]
        high = risk["high_confidence_errors"]["0.7"]
        assert overall[name] == [
            str(q["hits"]), f"{q['accuracy']:.4f}", f"{q['nll']:.6f}", f"{q['brier']:.6f}",
            f"{risk['ece10_descriptive']:.6f}", f"{high['errors']}/{high['samples']}"]
    for scope in ("by_league", "by_month"):
        for group, values in detail[scope].items():
            for name in new:
                q = values[name]
                assert grouped[group, name] == [
                    str(q["samples"]), str(q["hits"]), f"{q['nll']:.6f}", f"{q['brier']:.6f}",
                    f"{q['ece10_descriptive']:.6f}"]
    for name, values in detail["three_class_ranking_descriptive"].items():
        assert ranking[name] == [f"{values[str(c)]:.6f}" for c in range(3)]
    for comparison in detail["matched_comparisons"].values():
        control, candidate = comparison["control"], comparison["candidate"]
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
    save(output, {
        "status": "PASS_REPORT_AND_FINAL_SOURCE_READBACK", "round": 153,
        "full_target_denominator": 258, "candidate_best_hits": candidate_hits,
        "historical_best_hits": historical_hits, "inherited_arms_preserved": 318,
        "fusion_probability_checks": fusion_checks, "real_head_vector_checks": vector_checks,
        "independent_metric_groups": group_checks, "independent_auc_checks": auc_checks,
        "cache_records_rechecked": len(index), "history_day_consumptions_rechecked": consumptions,
        "report_rows": len(overall), "subgroup_report_rows": len(grouped),
        "matched_comparison_rows": len(comparisons), "source_hashes": hashes,
        "sources_rechecked": len(hashes), "production_activation": False,
        "scope": "complete_report_and_identity_readback_not_additional_refitting"})
    print("REPORT_FINAL_READBACK_PASS", 153, candidate_hits, historical_hits, len(hashes), flush=True)


if __name__ == "__main__":
    verify()
