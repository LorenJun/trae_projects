"""第152轮最终报告、完整身份、逐日缓存及全部概率复读。"""
from collections import Counter
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.diagnose_market_earlystop_ranking_risk import score_counts, weighted_roc
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_prequential_models import sources, POLICY, SPECS, FOLDER
from scripts.research.research_market_prequential_core import fingerprint, numeric


def calibration_error(rows, name):
    residuals = [[] for _ in range(10)]
    for row in rows:
        p = row["arms"][name]
        c = max(range(3), key=lambda i: p[i])
        residuals[min(9, int(max(p)*10))].append((c == row["label"])-max(p))
    return math.fsum(abs(math.fsum(v)) for v in residuals)/len(rows)


def verify():
    paths = {k: WORK/f"change_direction_round152_{v}_2026-11-01.{ext}" for k, v, ext in (
        ("final", "final_audit", "json"), ("report", "method", "md"),
        ("verification", "verification", "json"), ("metrics", "metrics", "json"),
        ("risk", "day_risk_audit", "json"), ("state", "pipeline", "json"))}
    output = WORK/"change_direction_round152_report_readback_2026-11-01.json"
    assert not output.exists()
    final, v, m, r, state = (load(paths[k]) for k in ("final", "verification", "metrics", "risk", "state"))
    assert final["status"] == "PASS_FINAL_READBACK"
    assert v["status"] == m["status"] == state["status"] == "PASS"
    assert state["stage"] == "complete" and r["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert v["refits"] == v["target_pollution_checks"] == v["partition_checks"] == 352
    assert v["independent_vector_checks"] == 2866
    assert m["independent_probability_metric_groups"] == r["independent_scalar_metric_groups"] == 2544
    hashes = dict(final["source_hashes"])
    hashes_readback(hashes)
    assert all(hashes[k] == value for k, value in sources().items())
    assert load(FOLDER/"model_policy.json") == POLICY
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")["overall"]
    names, new = list(summary), [n for n in summary if n.startswith("market_prequential152_")]
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(names) == 318 and len(new) == 12
    parent = {q["id"]: q for q in load(WORK/"change_direction_round151_2026-11-01/predictions.json")}
    ri = {q["id"]: q for q in rows}
    assert set(parent) == set(ri)
    fusion_checks = 0
    for row in rows:
        assert set(row["arms"]) == set(names)
        assert all(row["arms"][n] == p for n, p in parent[row["id"]]["arms"].items())
        assert all(row[k] == parent[row["id"]][k] for k in ("date", "league", "label", "goals", "home", "away"))
        for name in new:
            p = row["arms"][name]
            assert all(math.isfinite(a) and a > 0 for a in p) and abs(math.fsum(p)-1.) < 1e-10
            for suffix, base in (("_market25", "market"), ("_round94_25", "round94_best")):
                if name.endswith(suffix):
                    pure = name[:-len(suffix)]
                    assert p == [.25*row["arms"][pure][c]+.75*row["arms"][base][c] for c in range(3)]
                    fusion_checks += 1
    assert fusion_checks == 2064
    pool, folds, cached = (load(FOLDER/(name+".json")) for name in ("features", "folds", "oof_cache"))
    fi = {q["id"]: q for q in pool}
    assert len(pool) == len(fi) == 1433 and len(folds) == 88
    cache = {}
    cache_tree_fits = cache_checkpoint_groups = 0
    for entry in cached:
        q = entry["record"]
        key = (q["league"], q["season"], q["date"], q["spec"]["design"], q["spec"]["depth"])
        assert key not in cache and fingerprint(q) == entry["hash"]
        cache[key] = entry
        past = [r for r in pool if r["league"] == q["league"] and r["date"] < q["date"]]
        daily = sorted((r for r in pool if r["league"] == q["league"]
                        and r["season"] == q["season"] and r["date"] == q["date"]), key=lambda r: r["id"])
        assert q["training_ids"] == q["fit"]["training_ids"] == [r["id"] for r in past]
        assert q["target_ids"] == [r["id"] for r in daily] and daily
        assert q["input_hash"] == fingerprint([numeric(r) for r in past+daily])
        reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
            ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])
        assert q["fit"]["cold_start_reasons"] == reasons and q["fit"]["learned"] == (not reasons)
        assert q["fit"]["raw_training_rows"] == q["fit"]["draw_effective_rows"] == len(past)
        assert q["fit"]["conditional_effective_rows"] == sum(r["label"] != 1 for r in past)
        assert len(q["fit"]["steps"]) == (0 if reasons else 80)
        if reasons:
            assert not q["checkpoints"]
        else:
            assert [p["steps"] for p in q["checkpoints"]] == [0, 5, 10, 20, 40, 80]
            assert q["checkpoints"][0]["probabilities"] == [r["arms"]["market"] for r in daily]
            assert all(len(p["probabilities"]) == len(daily) for p in q["checkpoints"])
            cache_tree_fits += 160
            cache_checkpoint_groups += 6
    detail = r["rounds"]["152"]
    assert len(cache) == v["oof_unique_fit_calls"] == detail["oof_cache_unique_fits"]
    assert v["oof_checks"]["tree_fits"] == cache_tree_fits
    assert v["oof_checks"]["checkpoint_groups"] == cache_checkpoint_groups
    assert v["oof_checks"]["target_pollution_checks"] == len(cache)
    coverage, consumed, learned, selected_steps = [], 0, 0, 0
    diagnostics = {}
    used_keys = set()
    for name in SPECS:
        diagnostics[name] = {"selected": Counter(), "offsets": Counter(), "zero": [], "cold": [],
                             "learned": 0, "selection": [], "calibration": []}
    for fold in folds:
        coverage.extend(fold["target_ids"])
        assert set(fold["schemes"]) == set(SPECS)
        assert all(ri[k]["date"] == fold["date"] and ri[k]["league"] == fold["league"] for k in fold["target_ids"])
        seasons = {fi[k]["season"] for k in fold["target_ids"]}
        assert len(seasons) == 1
        season = next(iter(seasons))
        past = [q for q in pool if q["date"] < fold["date"] and q["league"] == fold["league"]]
        assert fold["training_ids"] == [q["id"] for q in past]
        current = sorted((q for q in past if q["season"] == season), key=lambda q: (q["date"], q["id"]))
        days = sorted({q["date"] for q in current})
        boundary = days[3*len(days)//4] if len(days) >= 3 else None
        selection = [q for q in current if boundary and q["date"] < boundary]
        calibration = [q for q in current if boundary and q["date"] >= boundary]
        if days:
            assert all(q["season"] == season for q in past if q["date"] >= days[0])
        reasons = (["current_history_fewer_than3_days"] if len(days) < 3 else [])+(
            ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
            ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])
        for name, spec in SPECS.items():
            meta = fold["schemes"][name]
            assert meta["training_ids"] == fold["training_ids"] and meta["boundary"] == boundary
            assert meta["target_season"] == season and meta["current_history_days"] == days
            assert meta["selection_ids"] == [q["id"] for q in selection]
            assert meta["calibration_ids"] == [q["id"] for q in calibration]
            rr = list(reasons)
            by_id = {}
            if not reasons:
                assert len(meta["oof_days"]) == len(days)
                invalid = []
                for day, receipt in zip(days, meta["oof_days"]):
                    key = (fold["league"], season, day, spec["design"], spec["depth"])
                    used_keys.add(key)
                    entry = cache[key]
                    record = entry["record"]
                    assert day < fold["date"] and receipt == {
                        "date": day, "training_ids": record["training_ids"],
                        "target_ids": record["target_ids"], "learned": record["fit"]["learned"],
                        "cold_start_reasons": record["fit"]["cold_start_reasons"],
                        "record_hash": entry["hash"]}
                    consumed += 1
                    if not record["fit"]["learned"]:
                        invalid.append(day)
                    for j, k in enumerate(record["target_ids"]):
                        by_id[k] = {p["steps"]: p["probabilities"][j] for p in record["checkpoints"]}
                rr = ["oof_history_fit_ineligible:"+day for day in invalid]
            else:
                assert not meta["oof_days"]
            assert meta["cold_start_reasons"] == rr and meta["learned"] == (not rr)
            d = diagnostics[name]
            d["selected"][str(meta["selected_steps"])] += 1
            d["offsets"][str(meta["selected_offset"])] += 1
            if rr:
                d["cold"].extend(fold["target_ids"])
                assert meta["selected_steps"] == meta["selected_lambda"] == meta["selected_offset"] == 0
                assert not meta["selection_checkpoints"] and not meta["offset_candidates"]
                assert all(ri[k]["arms"][name] == ri[k]["arms"]["market"] for k in fold["target_ids"])
            else:
                learned += 1
                d["learned"] += 1
                d["selection"].append(len(selection))
                d["calibration"].append(len(calibration))
                selected_steps += meta["selected_steps"]
                assert meta["full_fit"]["training_ids"] == [q["id"] for q in past]
                assert len(meta["full_fit"]["steps"]) == meta["selected_steps"]
                records = meta["selection_checkpoints"]
                assert [q["steps"] for q in records] == [0, 5, 10, 20, 40, 80]
                assert all(q["probabilities"] == [by_id[r["id"]][q["steps"]] for r in selection]
                           for q in records)
                chosen = min(records, key=lambda q: (q["shrink"]["weighted_nll"], q["steps"], q["shrink"]["lambda"]))
                assert (meta["selected_steps"], meta["selected_lambda"]) == (chosen["steps"], chosen["shrink"]["lambda"])
                assert records[0]["shrink"]["lambda"] == 0
                candidates = meta["offset_candidates"]
                assert [q["offset"] for q in candidates] == [i/10 for i in range(-4, 9)]
                loss = next(q["weighted_nll"] for q in candidates if q["offset"] == 0)
                assert all(q["eligible"] == (q["weighted_nll"] <= loss+.01) and
                           q["objective"] == q["weighted_accuracy"]-.05*q["weighted_changed"] for q in candidates)
                chosen = min((q for q in candidates if q["eligible"]),
                             key=lambda q: (-q["objective"], abs(q["offset"]), q["offset"]))
                assert meta["selected_offset"] == chosen["offset"]
            if meta["selected_lambda"] == 0:
                d["zero"].extend(fold["target_ids"])
    assert Counter(coverage) == Counter(ri.keys()) and used_keys == set(cache)
    assert detail["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    assert consumed == v["oof_day_identity_checks"] == detail["oof_day_consumptions"]
    assert v["shrink_optimality_checks"] == learned*6 and v["offset_candidate_checks"] == learned*13
    assert v.get("full_tree_fits", 0) == selected_steps*2
    text = paths["report"].read_text()
    tables = [[part.strip() for part in line.split("|")[1:-1]] for line in text.splitlines() if line.startswith("|")]
    overall = {q[0]: q[1:] for q in tables if len(q) == 7 and q[0] in new}
    grouped = {(q[0], q[1]): q[2:] for q in tables if len(q) == 7 and q[1] in new}
    comparisons = {(q[0], q[1]): q[2:] for q in tables if len(q) == 6 and q[0] in new}
    ranking = {q[0]: q[1:] for q in tables if len(q) == 4 and q[0] in new+["market", "round94_best"]}
    training = {q[0]: q[1:] for q in tables if len(q) == 5 and q[0] in SPECS}
    ranges = {q[0]: q[1:] for q in tables if len(q) == 3 and q[0] in SPECS}
    assert len(overall) == 12 and len(grouped) == 84 and len(comparisons) == 24 and len(ranking) == 14
    assert len(training) == len(ranges) == 4
    for name, d in diagnostics.items():
        q = detail["training_diagnostics"][name]
        assert q["learned_folds"] == d["learned"]
        assert q["selected_steps_counts"] == {str(s): d["selected"][str(s)] for s in (0, 5, 10, 20, 40, 80)}
        assert q["selected_offset_counts"] == {str(i/10): d["offsets"][str(i/10)] for i in range(-4, 9)}
        assert q["zero_lambda_target_ids"] == d["zero"] and q["cold_start_target_ids"] == d["cold"]
        assert training[name] == [str(d["learned"]), "/".join(str(d["selected"][str(s)]) for s in (0, 5, 10, 20, 40, 80)),
                                  str(len(d["zero"])), str(len(d["cold"]))]
        for j, segment in enumerate(("selection", "calibration")):
            counts = d[segment]
            values = [min(counts), statistics.median(counts), max(counts)] if counts else []
            assert q[segment+"_learned_min_median_max"] == values
            assert ranges[name][j] == "/".join(str(v) for v in values)
    days = sorted({q["date"] for q in rows})
    auc_checks = 0
    for name, scores in detail["three_class_ranking_descriptive"].items():
        values = []
        for c in range(3):
            positive, negative = score_counts(rows, name, c, days)
            value = float(weighted_roc(np.ones((1, len(days))), positive, negative)[0])
            assert abs(value-scores[str(c)]) < 1e-12
            values.append(f"{value:.6f}")
            auc_checks += 1
        assert ranking[name] == values
    assert auc_checks == 42
    for q in detail["matched_comparisons"].values():
        candidate, control = q["candidate"], q["control"]
        gain = loss = 0
        for row in rows:
            a = max(range(3), key=lambda c: row["arms"][control][c]) == row["label"]
            b = max(range(3), key=lambda c: row["arms"][candidate][c]) == row["label"]
            gain += b and not a
            loss += a and not b
        a, b = summary[control], summary[candidate]
        assert comparisons[candidate, control] == [f"{gain}/{loss}", str(gain-loss),
            f"{b['nll']-a['nll']:.6f}", f"{b['brier']-a['brier']:.6f}"]
    metric_checks = 0
    for scope, groups in (("overall", {"all": rows}),
                          ("by_league", {l: [q for q in rows if q["league"] == l] for l in detail["by_league"]}),
                          ("by_month", {m: [q for q in rows if q["date"][:7] == m] for m in detail["by_month"]})):
        for group, selected in groups.items():
            for name in names:
                q = metrics(selected, name)
                stored = detail[scope][group][name]
                assert all(stored[k] == value for k, value in q.items())
                assert abs(calibration_error(selected, name)-stored["ece10_descriptive"]) < 1e-12
                metric_checks += 1
                if name in new:
                    if scope == "overall":
                        assert q == summary[name]
                        high = stored["high_confidence_errors"]["0.7"]
                        samples = sum(max(r["arms"][name]) >= .7 for r in selected)
                        errors = sum(max(r["arms"][name]) >= .7 and
                                     max(range(3), key=lambda c: r["arms"][name][c]) != r["label"] for r in selected)
                        assert high["samples"] == samples and high["errors"] == errors
                        assert overall[name] == [str(q["hits"]), f"{q['accuracy']:.4f}", f"{q['nll']:.6f}",
                            f"{q['brier']:.6f}", f"{stored['ece10_descriptive']:.6f}", f"{errors}/{samples}"]
                    else:
                        assert grouped[group, name] == [str(q["samples"]), str(q["hits"]), f"{q['nll']:.6f}",
                            f"{q['brier']:.6f}", f"{stored['ece10_descriptive']:.6f}"]
    assert metric_checks == 2544
    research = (WORK/"change_direction_research_2026-10-31.md").read_text()
    assert research.count("<!-- trend-round152:start -->") == 1
    assert "<!-- trend-round152:start -->\n"+text+"\n<!-- trend-round152:end -->" in research
    best, historical = max(summary[n]["hits"] for n in new), max(summary[n]["hits"] for n in names if n not in new)
    assert final["candidate_best_hits"] == best and final["historical_best_hits"] == historical
    assert final["full_target_denominator"] == 258 and final["goal_required_hits"] == 168
    assert final["goal_achieved"] == (max(best, historical) >= 168)
    assert final["untouched_holdout"] is False and final["production_activation"] is False
    for p in (*paths.values(), Path(__file__).resolve()):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    save(output, {"status": "PASS_REPORT_AND_FINAL_SOURCE_READBACK", "round": 152,
                  "full_target_denominator": 258, "candidate_best_hits": best, "historical_best_hits": historical,
                  "goal_required_hits": 168, "goal_achieved": max(best, historical) >= 168,
                  "report_rows": 12, "subgroup_report_rows": 84, "matched_comparison_rows": 24,
                  "fusion_probability_checks": fusion_checks, "scalar_metric_and_ece_groups": metric_checks,
                  "ranking_auc_checks": auc_checks, "oof_cache_identity_checks": len(cache),
                  "oof_day_consumption_checks": consumed, "source_hashes": hashes,
                  "production_activation": False, "untouched_holdout": False})
    print("REPORT152_AND_FINAL_READBACK_PASS", best, historical, len(hashes), flush=True)


if __name__ == "__main__":
    verify()
