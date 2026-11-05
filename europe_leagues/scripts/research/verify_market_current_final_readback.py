"""第151轮最终独立复读：本季边界、资格、报告与全量概率。"""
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
from scripts.research.research_market_current_models import sources, POLICY, SPECS, FOLDER


def verify():
    paths = {k: WORK/f"change_direction_round151_{v}_2026-11-01.{ext}" for k, v, ext in (
        ("final", "final_audit", "json"), ("report", "method", "md"),
        ("verification", "verification", "json"), ("metrics", "metrics", "json"),
        ("risk", "day_risk_audit", "json"), ("state", "pipeline", "json"))}
    output = WORK/"change_direction_round151_report_readback_2026-11-01.json"
    assert not output.exists()
    final, v, m, r, state = (load(paths[k]) for k in ("final", "verification", "metrics", "risk", "state"))
    assert final["status"] == "PASS_FINAL_READBACK"
    assert v["status"] == m["status"] == state["status"] == "PASS"
    assert state["stage"] == "complete" and r["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert v["refits"] == v["target_pollution_checks"] == v["partition_checks"] == v["input_identity_checks"] == 352
    assert v["current_season_segment_checks"] == 704 and v["independent_vector_checks"] == 2866
    assert m["independent_probability_metric_groups"] == r["independent_scalar_metric_groups"] == 2448
    hashes = dict(final["source_hashes"])
    hashes_readback(hashes)
    assert all(hashes[k] == value for k, value in sources().items())
    assert load(FOLDER/"model_policy.json") == POLICY
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")["overall"]
    names, new = list(summary), [n for n in summary if n.startswith("market_current151_")]
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(names) == 306 and len(new) == 12
    parent = {q["id"]: q for q in load(WORK/"change_direction_round150_2026-11-01/predictions.json")}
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
    pool, folds = load(FOLDER/"features.json"), load(FOLDER/"folds.json")
    fi = {q["id"]: q for q in pool}
    assert len(pool) == len(fi) == 1433 and len(folds) == 88
    detail = r["rounds"]["151"]
    selected, offsets = {n: Counter() for n in SPECS}, {n: Counter() for n in SPECS}
    zero, cold = {n: [] for n in SPECS}, {n: [] for n in SPECS}
    counts = {n: {"selection": [], "calibration": [], "learned": 0} for n in SPECS}
    identities = learned = selected_steps = 0
    coverage = []
    for fold in folds:
        coverage.extend(fold["target_ids"])
        assert set(fold["schemes"]) == set(SPECS)
        assert all(ri[k]["date"] == fold["date"] and ri[k]["league"] == fold["league"] for k in fold["target_ids"])
        seasons = {fi[k]["season"] for k in fold["target_ids"]}
        assert len(seasons) == 1
        season = next(iter(seasons))
        past = [q for q in pool if q["date"] < fold["date"] and q["league"] == fold["league"]]
        assert fold["training_ids"] == [q["id"] for q in past]
        dates = sorted({q["date"] for q in past if q["season"] == season})
        ordered = sorted(past, key=lambda q: (q["date"], q["id"]))
        if len(dates) >= 3:
            a, b = dates[3*len(dates)//5], dates[4*len(dates)//5]
            parts = ([q for q in ordered if q["date"] < a],
                     [q for q in ordered if a <= q["date"] < b],
                     [q for q in ordered if q["date"] >= b])
        else:
            a = b = None
            parts = (ordered, [], [])
        assert [q["id"] for p in parts for q in p] == [q["id"] for q in ordered]
        assert all(q["season"] == season for q in parts[1]+parts[2])
        assert all(not {q["date"] for q in parts[i]} & {q["date"] for q in parts[j]} for i in range(3) for j in range(i))
        assert all(max(q["date"] for q in parts[i]) < min(q["date"] for q in parts[j])
                   for i in range(3) for j in range(i+1, 3) if parts[i] and parts[j])
        tuning, selection, calibration = parts
        reasons = (["current_history_fewer_than3_days"] if len(dates) < 3 else [])+(
            ["tuning_fewer_than30_rows"] if len(tuning) < 30 else [])+(
            ["tuning_missing_class"] if {q["label"] for q in tuning} != {0, 1, 2} else [])+(
            ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
            ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])
        for name in SPECS:
            meta = fold["schemes"][name]
            assert meta["training_ids"] == fold["training_ids"] and meta["boundaries"] == [a, b]
            assert meta["target_season"] == season and meta["current_history_days"] == dates
            assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
            for segment, segment_rows in zip(("tuning", "selection", "calibration"), parts):
                assert meta[segment+"_ids"] == [q["id"] for q in segment_rows]
                assert meta[segment+"_current_rows"] == sum(q["season"] == season for q in segment_rows)
                identities += len(segment_rows)
            selected[name][str(meta["selected_steps"])] += 1
            offsets[name][str(meta["selected_offset"])] += 1
            if reasons:
                cold[name].extend(fold["target_ids"])
                assert meta["selected_steps"] == meta["selected_lambda"] == meta["selected_offset"] == 0
                assert not meta["selection_checkpoints"] and not meta["offset_candidates"]
                assert all(ri[k]["arms"][name] == ri[k]["arms"]["market"] for k in fold["target_ids"])
            else:
                learned += 1
                counts[name]["learned"] += 1
                counts[name]["selection"].append(len(selection))
                counts[name]["calibration"].append(len(calibration))
                selected_steps += meta["selected_steps"]
                for prefix, data, steps in (("tuning_fit", tuning, 80), ("full_fit", past, meta["selected_steps"])):
                    assert meta[prefix]["training_ids"] == [q["id"] for q in data]
                    assert meta[prefix]["raw_training_rows"] == meta[prefix]["draw_effective_rows"] == len(data)
                    assert meta[prefix]["conditional_effective_rows"] == sum(q["label"] != 1 for q in data)
                    assert len(meta[prefix]["steps"]) == steps
                records = meta["selection_checkpoints"]
                assert [q["steps"] for q in records] == [0, 5, 10, 20, 40, 80]
                chosen = min(records, key=lambda q: (q["shrink"]["weighted_nll"], q["steps"], q["shrink"]["lambda"]))
                assert (meta["selected_steps"], meta["selected_lambda"]) == (chosen["steps"], chosen["shrink"]["lambda"])
                assert records[0]["steps"] == records[0]["shrink"]["lambda"] == 0
                assert records[0]["probabilities"] == [q["arms"]["market"] for q in selection]
                candidates = meta["offset_candidates"]
                assert [q["offset"] for q in candidates] == [i/10 for i in range(-4, 9)]
                zero_loss = next(q["weighted_nll"] for q in candidates if q["offset"] == 0)
                for q in candidates:
                    assert q["eligible"] == (q["weighted_nll"] <= zero_loss+.01)
                    assert q["objective"] == q["weighted_accuracy"]-.05*q["weighted_changed"]
                chosen = min((q for q in candidates if q["eligible"]), key=lambda q: (-q["objective"], abs(q["offset"]), q["offset"]))
                assert meta["selected_offset"] == chosen["offset"]
            if meta["selected_lambda"] == 0:
                zero[name].extend(fold["target_ids"])
                for k in fold["target_ids"]:
                    p, offset = ri[k]["arms"]["market"], meta["selected_offset"]
                    if offset == 0:
                        assert ri[k]["arms"][name] == p
                    else:
                        d = 1/(1+math.exp(-(math.log(p[1])-math.log1p(-p[1])+offset)))
                        qp = [(1-d)*p[0]/(1-p[1]), d, (1-d)*p[2]/(1-p[1])]
                        assert max(abs(x-y) for x, y in zip(qp, ri[k]["arms"][name])) < 1e-10
    assert Counter(coverage) == Counter(ri.keys())
    assert detail["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    assert detail["independent_subgroup_identity_checks"] == identities
    assert v["selection_supervision_isolation_checks"] == v["calibration_supervision_isolation_checks"] == v["tuning_target_pollution_checks"] == learned
    assert v["shrink_optimality_checks"] == learned*6 and v["offset_candidate_checks"] == learned*13
    assert v["tuning_tree_fits"] == learned*160 and v["full_tree_fits"] == selected_steps*2
    text = paths["report"].read_text()
    tables = [[part.strip() for part in line.split("|")[1:-1]] for line in text.splitlines() if line.startswith("|")]
    overall = {q[0]: q[1:] for q in tables if len(q) == 7 and q[0] in new}
    grouped = {(q[0], q[1]): q[2:] for q in tables if len(q) == 7 and q[1] in new}
    comparisons = {(q[0], q[1]): q[2:] for q in tables if len(q) == 6 and q[0] in new}
    ranking = {q[0]: q[1:] for q in tables if len(q) == 4 and q[0] in new+["market", "round94_best"]}
    training = {q[0]: q[1:] for q in tables if len(q) == 5 and q[0] in SPECS}
    ranges = {q[0]: q[1:] for q in tables if len(q) == 3 and q[0] in SPECS}
    offset_tables = {q[0]: q[1] for q in tables if len(q) == 2 and q[0] in SPECS}
    assert len(overall) == 12 and len(grouped) == 84 and len(comparisons) == 24 and len(ranking) == 14
    assert len(training) == len(ranges) == len(offset_tables) == 4
    for name in SPECS:
        q = detail["training_diagnostics"][name]
        assert q["learned_folds"] == counts[name]["learned"]
        assert q["selected_steps_counts"] == {str(s): selected[name][str(s)] for s in (0, 5, 10, 20, 40, 80)}
        assert q["selected_offset_counts"] == {str(i/10): offsets[name][str(i/10)] for i in range(-4, 9)}
        assert q["zero_lambda_target_ids"] == zero[name] and q["cold_start_target_ids"] == cold[name]
        assert training[name] == [str(q["learned_folds"]), "/".join(str(q["selected_steps_counts"][str(s)]) for s in (0, 5, 10, 20, 40, 80)), str(len(zero[name])), str(len(cold[name]))]
        assert offset_tables[name] == ", ".join(f"{k}:{v}" for k, v in q["selected_offset_counts"].items())
        for j, segment in enumerate(("selection", "calibration")):
            cs = counts[name][segment]
            values = [min(cs), statistics.median(cs), max(cs)] if cs else []
            assert q[segment+"_learned_min_median_max"] == values
            assert ranges[name][j] == "/".join(str(a) for a in values)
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
    for data in detail["matched_comparisons"].values():
        candidate, control = data["candidate"], data["control"]
        gain = loss = 0
        for row in rows:
            a = max(range(3), key=lambda c: row["arms"][control][c]) == row["label"]
            b = max(range(3), key=lambda c: row["arms"][candidate][c]) == row["label"]
            gain += b and not a
            loss += a and not b
        a, b = summary[control], summary[candidate]
        assert comparisons[candidate, control] == [f"{gain}/{loss}", str(gain-loss), f"{b['nll']-a['nll']:.6f}", f"{b['brier']-a['brier']:.6f}"]
    for name in new:
        q, d = metrics(rows, name), detail["overall"]["all"][name]
        assert q == summary[name]
        high = d["high_confidence_errors"]["0.7"]
        assert overall[name] == [str(q["hits"]), f"{q['accuracy']:.4f}", f"{q['nll']:.6f}", f"{q['brier']:.6f}", f"{d['ece10_descriptive']:.6f}", f"{high['errors']}/{high['samples']}"]
        for scope in ("by_league", "by_month"):
            for group, values in detail[scope].items():
                q = values[name]
                assert grouped[group, name] == [str(q["samples"]), str(q["hits"]), f"{q['nll']:.6f}", f"{q['brier']:.6f}", f"{q['ece10_descriptive']:.6f}"]
    research = (WORK/"change_direction_research_2026-10-31.md").read_text()
    assert research.count("<!-- trend-round151:start -->") == 1 and "<!-- trend-round151:start -->\n"+text+"\n<!-- trend-round151:end -->" in research
    best, historical = max(summary[n]["hits"] for n in new), max(summary[n]["hits"] for n in names if n not in new)
    assert final["candidate_best_hits"] == best and final["historical_best_hits"] == historical
    assert final["full_target_denominator"] == 258 and final["goal_required_hits"] == 168
    assert final["goal_achieved"] == (max(best, historical) >= 168)
    assert final["untouched_holdout"] is False and final["production_activation"] is False
    for p in (*paths.values(), Path(__file__).resolve()):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    save(output, {"status": "PASS_REPORT_AND_FINAL_SOURCE_READBACK", "round": 151,
                  "full_target_denominator": 258, "report_rows": 12, "subgroup_report_rows": 84,
                  "matched_comparison_rows": 24, "fusion_probability_checks": fusion_checks,
                  "inherited_arms_preserved": 294, "independent_auc_checks": auc_checks,
                  "candidate_best_hits": best, "historical_best_hits": historical,
                  "source_hashes": hashes, "sources_rechecked": len(hashes), "production_activation": False,
                  "scope": "report_and_partition_readback_not_additional_refitting"})
    print("REPORT_FINAL_READBACK_PASS", 151, best, historical, len(hashes), flush=True)


if __name__ == "__main__":
    verify()
