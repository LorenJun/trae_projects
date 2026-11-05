"""第150轮独立最终复读：分段、排序计数、融合、报告与来源。"""
from collections import Counter
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.diagnose_market_earlystop_ranking_risk import score_counts, weighted_roc
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_rank_models import sources, POLICY, SPECS, FOLDER


def verify():
    paths = {k: WORK/f"change_direction_round150_{v}_2026-11-01.{ext}" for k, v, ext in (
        ("final", "final_audit", "json"), ("report", "method", "md"),
        ("verification", "verification", "json"), ("metrics", "metrics", "json"),
        ("risk", "day_risk_audit", "json"), ("state", "pipeline", "json"))}
    output = WORK/"change_direction_round150_report_readback_2026-11-01.json"
    assert not output.exists()
    final, v, m, r, state = (load(paths[k]) for k in ("final", "verification", "metrics", "risk", "state"))
    assert final["status"] == "PASS_FINAL_READBACK"
    assert v["status"] == m["status"] == state["status"] == "PASS"
    assert state["stage"] == "complete" and r["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert v["refits"] == v["target_pollution_checks"] == v["partition_checks"] == 352
    assert v["independent_vector_checks"] == 2866
    assert m["independent_probability_metric_groups"] == r["independent_scalar_metric_groups"] == 2352
    hashes = dict(final["source_hashes"])
    hashes_readback(hashes)
    assert all(hashes[k] == value for k, value in sources().items())
    assert load(FOLDER/"model_policy.json") == POLICY
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")
    names = list(summary["overall"])
    new = [n for n in names if n.startswith("market_rank150_")]
    assert len(rows) == len({q["id"] for q in rows}) == 258
    assert len(names) == 294 and len(new) == 12
    parent = {q["id"]: q for q in load(WORK/"change_direction_round149_2026-11-01/predictions.json")}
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
            if name.endswith(("_market25", "_round94_25")):
                suffix = "_market25" if name.endswith("_market25") else "_round94_25"
                base = "market" if suffix == "_market25" else "round94_best"
                pure = name[:-len(suffix)]
                assert p == [.25*row["arms"][pure][c]+.75*row["arms"][base][c] for c in range(3)]
                fusion_checks += 1
    assert fusion_checks == 2064
    pool, folds = load(FOLDER/"features.json"), load(FOLDER/"folds.json")
    assert len(pool) == 1433 and len(folds) == 88
    selected, offsets = {n: Counter() for n in SPECS}, {n: Counter() for n in SPECS}
    zero, cold = {n: [] for n in SPECS}, {n: [] for n in SPECS}
    identities = learned = selected_steps = conditional_checks = tuning_rank_rows = full_rank_rows = 0
    coverage = []
    for fold in folds:
        coverage.extend(fold["target_ids"])
        assert set(fold["schemes"]) == set(SPECS)
        assert all(ri[k]["date"] == fold["date"] and ri[k]["league"] == fold["league"] for k in fold["target_ids"])
        past = [q for q in pool if q["date"] < fold["date"] and q["league"] == fold["league"]]
        assert fold["training_ids"] == [q["id"] for q in past]
        days = sorted({q["date"] for q in past})
        a = days[3*len(days)//5] if days else None
        b = days[4*len(days)//5] if days else None
        ordered = sorted(past, key=lambda q: (q["date"], q["id"]))
        tuning = [q for q in ordered if a and q["date"] < a]
        selection = [q for q in ordered if a and a <= q["date"] < b]
        calibration = [q for q in ordered if b and q["date"] >= b]
        parts = (tuning, selection, calibration)
        assert [q["id"] for p in parts for q in p] == [q["id"] for q in ordered]
        assert all(not {q["date"] for q in parts[i]} & {
            q["date"] for q in parts[j]} for i in range(3) for j in range(i))
        for name in SPECS:
            meta = fold["schemes"][name]
            assert meta["boundaries"] == [a, b] and meta["training_ids"] == fold["training_ids"]
            for segment, segment_rows in zip(("tuning", "selection", "calibration"), parts):
                assert meta[segment+"_ids"] == [q["id"] for q in segment_rows]
                assert meta[segment+"_current_rows"] == sum(q["season"] == "2026" for q in segment_rows)
                identities += len(segment_rows)
            selected[name][str(meta["selected_steps"])] += 1
            offsets[name][str(meta["selected_offset"])] += 1
            reasons = (["tuning_fewer_than30_rows"] if len(tuning) < 30 else [])+(
                ["tuning_missing_class"] if {q["label"] for q in tuning} != {0, 1, 2} else [])+(
                ["selection_fewer_than30_rows"] if len(selection) < 30 else [])+(
                ["calibration_fewer_than30_rows"] if len(calibration) < 30 else [])
            assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
            if not meta["learned"]:
                cold[name].extend(fold["target_ids"])
                assert meta["selected_steps"] == meta["selected_lambda"] == meta["selected_offset"] == 0
                assert not meta["selection_checkpoints"] and not meta["offset_candidates"]
                assert all(ri[k]["arms"][name] == ri[k]["arms"]["market"] for k in fold["target_ids"])
            else:
                learned += 1
                selected_steps += meta["selected_steps"]
                tuning_rank_rows += len(tuning)*80
                full_rank_rows += len(past)*meta["selected_steps"]
                for prefix, data, steps in (("tuning_fit", tuning, 80), ("full_fit", past, meta["selected_steps"])):
                    assert meta[prefix]["training_ids"] == [q["id"] for q in data]
                    assert meta[prefix]["raw_training_rows"] == meta[prefix]["draw_effective_rows"] == len(data)
                    assert meta[prefix]["conditional_effective_rows"] == sum(q["label"] != 1 for q in data)
                    assert len(meta[prefix]["steps"]) == steps
                    assert all(math.isfinite(s["draw_update_center"]) and s["rank_loss_before"] >= 0
                               for s in meta[prefix]["steps"])
                    conditional_checks += 1
                records = meta["selection_checkpoints"]
                assert [q["steps"] for q in records] == [0, 5, 10, 20, 40, 80]
                chosen = min(records, key=lambda q: (q["shrink"]["weighted_nll"], q["steps"], q["shrink"]["lambda"]))
                assert (meta["selected_steps"], meta["selected_lambda"]) == (
                    chosen["steps"], chosen["shrink"]["lambda"])
                assert records[0]["steps"] == records[0]["shrink"]["lambda"] == 0
                assert records[0]["probabilities"] == [q["arms"]["market"] for q in selection]
                candidates = meta["offset_candidates"]
                assert [q["offset"] for q in candidates] == [i/10 for i in range(-4, 9)]
                zero_loss = next(q["weighted_nll"] for q in candidates if q["offset"] == 0)
                for q in candidates:
                    assert q["eligible"] == (q["weighted_nll"] <= zero_loss+.01)
                    assert q["objective"] == q["weighted_accuracy"]-.05*q["weighted_changed"]
                choice = min((q for q in candidates if q["eligible"]),
                    key=lambda q: (-q["objective"], abs(q["offset"]), q["offset"]))
                assert meta["selected_offset"] == choice["offset"]
            assert 0 <= meta["selected_lambda"] <= 1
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
    detail = r["rounds"]["150"]
    assert detail["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    assert detail["independent_subgroup_identity_checks"] == identities
    assert v["calibration_supervision_isolation_checks"] == v["tuning_target_pollution_checks"] == learned
    assert v["shrink_optimality_checks"] == learned*6 and v["offset_candidate_checks"] == learned*13
    assert v["tuning_tree_fits"] == learned*160 and v["full_tree_fits"] == selected_steps*2
    assert v["tuning_center_checks"] == learned*80 and v["full_center_checks"] == selected_steps
    assert v["tuning_rank_term_checks"] == tuning_rank_rows and v["full_rank_term_checks"] == full_rank_rows
    assert v["tuning_zero_weight_semantic_checks"] > 0
    for name in SPECS:
        q = detail["training_diagnostics"][name]
        assert q["learned_folds"] == sum(f["schemes"][name]["learned"] for f in folds)
        assert q["selected_steps_counts"] == {str(s): selected[name][str(s)] for s in (0, 5, 10, 20, 40, 80)}
        assert q["selected_offset_counts"] == {str(i/10): offsets[name][str(i/10)] for i in range(-4, 9)}
        assert q["zero_lambda_target_ids"] == zero[name] and q["cold_start_target_ids"] == cold[name]
    text = paths["report"].read_text()
    tables = [[part.strip() for part in line.split("|")[1:-1]] for line in text.splitlines() if line.startswith("|")]
    overall = {q[0]: q[1:] for q in tables if len(q) == 7 and q[0] in new}
    grouped = {(q[0], q[1]): q[2:] for q in tables if len(q) == 7 and q[1] in new}
    comparisons = {(q[0], q[1]): q[2:] for q in tables if len(q) == 6 and q[0] in new}
    ranking = {q[0]: q[1:] for q in tables if len(q) == 4 and q[0] in new+["market", "round94_best"]}
    training = {q[0]: q[1:] for q in tables if len(q) == 5 and q[0] in SPECS}
    offset_tables = {q[0]: q[1] for q in tables if len(q) == 2 and q[0] in SPECS}
    assert len(overall) == 12 and len(grouped) == 84 and len(comparisons) == 24
    assert len(ranking) == 14 and len(training) == len(offset_tables) == 4
    for name, q in detail["training_diagnostics"].items():
        assert training[name] == [str(q["learned_folds"]),
            "/".join(str(q["selected_steps_counts"][str(s)]) for s in (0, 5, 10, 20, 40, 80)),
            str(len(zero[name])), str(len(cold[name]))]
        assert offset_tables[name] == ", ".join(f"{k}:{v}" for k, v in q["selected_offset_counts"].items())
    days = sorted({q["date"] for q in rows})
    auc_checks, max_auc_error = 0, 0.
    for name, scores in detail["three_class_ranking_descriptive"].items():
        independently = []
        for c in range(3):
            positive, negative = score_counts(rows, name, c, days)
            value = float(weighted_roc(np.ones((1, len(days))), positive, negative)[0])
            error = abs(value-scores[str(c)])
            assert error < 1e-12
            max_auc_error = max(max_auc_error, error)
            independently.append(f"{value:.6f}")
            auc_checks += 1
        assert ranking[name] == independently
    assert auc_checks == 42
    for data in detail["matched_comparisons"].values():
        candidate, control = data["candidate"], data["control"]
        gain = loss = 0
        for row in rows:
            a = max(range(3), key=lambda c: row["arms"][control][c]) == row["label"]
            b = max(range(3), key=lambda c: row["arms"][candidate][c]) == row["label"]
            gain += b and not a
            loss += a and not b
        a, b = summary["overall"][control], summary["overall"][candidate]
        assert comparisons[candidate, control] == [f"{gain}/{loss}", str(gain-loss),
            f"{b['nll']-a['nll']:.6f}", f"{b['brier']-a['brier']:.6f}"]
    for name in new:
        q = metrics(rows, name)
        assert q == summary["overall"][name]
        d = detail["overall"]["all"][name]
        high = d["high_confidence_errors"]["0.7"]
        assert overall[name] == [str(q["hits"]), f"{q['accuracy']:.4f}", f"{q['nll']:.6f}",
            f"{q['brier']:.6f}", f"{d['ece10_descriptive']:.6f}", f"{high['errors']}/{high['samples']}"]
        for scope in ("by_league", "by_month"):
            for group, values in detail[scope].items():
                q = values[name]
                assert grouped[group, name] == [str(q["samples"]), str(q["hits"]), f"{q['nll']:.6f}",
                    f"{q['brier']:.6f}", f"{q['ece10_descriptive']:.6f}"]
    research = (WORK/"change_direction_research_2026-10-31.md").read_text()
    assert research.count("<!-- trend-round150:start -->") == 1
    assert "<!-- trend-round150:start -->\n"+text+"\n<!-- trend-round150:end -->" in research
    best = max(summary["overall"][n]["hits"] for n in new)
    historical = max(summary["overall"][n]["hits"] for n in names if n not in new)
    assert final["candidate_best_hits"] == best and final["historical_best_hits"] == historical
    assert final["full_target_denominator"] == 258 and final["goal_required_hits"] == 168
    assert final["goal_achieved"] == (max(best, historical) >= 168)
    assert final["untouched_holdout"] is False and final["production_activation"] is False
    for p in (*paths.values(), Path(__file__).resolve()):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    save(output, {"status": "PASS_REPORT_AND_FINAL_SOURCE_READBACK", "round": 150,
                  "full_target_denominator": 258, "report_rows": 12, "subgroup_report_rows": 84,
                  "matched_comparison_rows": 24, "fusion_probability_checks": fusion_checks,
                  "conditional_effective_row_checks": conditional_checks, "inherited_arms_preserved": 282,
                  "independent_auc_checks": auc_checks, "max_auc_error": max_auc_error,
                  "candidate_best_hits": best, "historical_best_hits": historical,
                  "source_hashes": hashes, "sources_rechecked": len(hashes), "production_activation": False,
                  "scope": "report_and_partition_readback_not_additional_refitting"})
    print("REPORT_FINAL_READBACK_PASS", 150, best, historical, len(hashes), flush=True)


if __name__ == "__main__":
    verify()
