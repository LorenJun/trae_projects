"""第147轮报告与完整分段复读；独立核对概率恒等式和来源。"""
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_draw_models import sources, POLICY


def verify():
    folder = WORK/"change_direction_round147_2026-11-01"
    final_path = WORK/"change_direction_round147_final_audit_2026-11-01.json"
    report_path = WORK/"change_direction_round147_method_2026-11-01.md"
    vp = WORK/"change_direction_round147_verification_2026-11-01.json"
    mp = WORK/"change_direction_round147_metrics_2026-11-01.json"
    rp = WORK/"change_direction_round147_day_risk_audit_2026-11-01.json"
    sp = WORK/"change_direction_round147_pipeline_2026-11-01.json"
    output = WORK/"change_direction_round147_report_readback_2026-11-01.json"
    assert not output.exists()
    final, v, m, r = (load(p) for p in (final_path, vp, mp, rp))
    assert final["status"] == "PASS_FINAL_READBACK"
    assert v["status"] == m["status"] == "PASS"
    assert r["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert load(sp)["status"] == "PASS" and load(sp)["stage"] == "complete"
    assert v["refits"] == v["target_pollution_checks"] == v["partition_checks"] == 352
    assert m["independent_probability_metric_groups"] == r["independent_scalar_metric_groups"] == 2064
    hashes = dict(final["source_hashes"])
    hashes_readback(hashes)
    assert all(hashes[k] == value for k, value in sources().items())
    assert load(folder/"model_policy.json") == POLICY
    rows, summary = load(folder/"predictions.json"), load(folder/"summary.json")
    assert len(rows) == len({q["id"] for q in rows}) == 258
    names = list(summary["overall"])
    new = [n for n in names if n.startswith("market_draw147_")]
    assert len(names) == 258 and len(new) == 12
    parent = {q["id"]: q for q in load(WORK/"change_direction_round146_2026-11-01/predictions.json")}
    assert set(parent) == {r["id"] for r in rows}
    ri = {r["id"]: r for r in rows}
    draw_checks = 0
    for row in rows:
        assert set(row["arms"]) == set(names)
        assert all(row["arms"][n] == p for n, p in parent[row["id"]]["arms"].items())
        assert all(row[k] == parent[row["id"]][k] for k in
                   ("date", "league", "label", "goals", "home", "away"))
        for name in new:
            if not name.endswith("_round94_25"):
                assert row["arms"][name][1] == row["arms"]["market"][1]
                draw_checks += 1
        for name in new:
            if name.endswith(("_market25", "_round94_25")):
                suffix = "_market25" if name.endswith("_market25") else "_round94_25"
                base = "market" if suffix == "_market25" else "round94_best"
                pure = name[:-len(suffix)]
                for c in range(3):
                    expected = row["arms"]["market"][1] if c == 1 and base == "market" else (
                        .25*row["arms"][pure][c]+.75*row["arms"][base][c])
                    assert row["arms"][name][c] == expected
    assert draw_checks == 2064
    pool, folds = load(folder/"features.json"), load(folder/"folds.json")
    assert len(pool) == 1433 and len(folds) == 88
    models = [n for n in new if not n.endswith(("_market25", "_round94_25"))]
    selected, zero, cold = {n: Counter() for n in models}, {n: [] for n in models}, {n: [] for n in models}
    identities = learned = selected_steps = 0
    for fold in folds:
        past = [q for q in pool if q["date"] < fold["date"] and q["league"] == fold["league"]]
        assert fold["training_ids"] == [q["id"] for q in past]
        days = sorted({q["date"] for q in past})
        boundary = days[3*len(days)//4] if days else None
        ordered = sorted(past, key=lambda q: (q["date"], q["id"]))
        tuning = [q for q in ordered if boundary and q["date"] < boundary]
        validation = [q for q in ordered if boundary and q["date"] >= boundary]
        for name in models:
            meta = fold["schemes"][name]
            assert meta["boundary"] == boundary and meta["training_ids"] == fold["training_ids"]
            for segment, segment_rows in (("tuning", tuning), ("validation", validation)):
                assert meta[segment+"_ids"] == [q["id"] for q in segment_rows]
                assert meta[segment+"_rows"] == len(segment_rows)
                assert meta[segment+"_classes"] == sorted({q["label"] for q in segment_rows})
                assert meta[segment+"_current_rows"] == sum(q["season"] == "2026" for q in segment_rows)
                identities += len(segment_rows)
            selected[name][str(meta["selected_steps"])] += 1
            reasons = (["tuning_fewer_than30_rows"] if len(tuning) < 30 else [])+(
                ["tuning_missing_class"] if {q["label"] for q in tuning} != {0, 1, 2} else [])+(
                ["validation_fewer_than30_rows"] if len(validation) < 30 else [])
            assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
            if not meta["learned"]:
                cold[name].extend(fold["target_ids"])
            else:
                learned += 1
                selected_steps += meta["selected_steps"]
                assert meta["tuning_fit"]["training_ids"] == meta["tuning_ids"]
                assert meta["full_fit"]["training_ids"] == fold["training_ids"]
                records = meta["validation_checkpoints"]
                chosen = min(records, key=lambda q: (q["shrink"]["weighted_nll"],
                                                     q["steps"], q["shrink"]["lambda"]))
                assert (meta["selected_steps"], meta["selected_lambda"]) == (
                    chosen["steps"], chosen["shrink"]["lambda"])
                assert records[0]["steps"] == records[0]["shrink"]["lambda"] == 0
                for record in records:
                    assert all(p[1] == q["arms"]["market"][1]
                               for q, p in zip(validation, record["probabilities"]))
            assert 0 <= meta["selected_lambda"] <= 1
            if meta["selected_lambda"] == 0:
                zero[name].extend(fold["target_ids"])
                assert all(ri[k]["arms"][name] == ri[k]["arms"]["market"] for k in fold["target_ids"])
    detail = r["rounds"]["147"]
    assert detail["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    assert detail["independent_subgroup_identity_checks"] == identities
    assert detail["exact_market_draw_probability_checks"] == draw_checks
    assert v["target_draw_identity_checks"] == 1032
    assert v["selection_checks"] == v["tuning_target_pollution_checks"] == learned
    assert v["shrink_optimality_checks"] == v["validation_checkpoint_groups"] == learned*6
    assert v["tuning_tree_fits"] == learned*80*3
    assert v["full_tree_fits"] == selected_steps*3 and v["selected_steps_sum"] == selected_steps
    for name in models:
        q = detail["training_diagnostics"][name]
        assert q["selected_steps_counts"] == {str(s): selected[name][str(s)] for s in (0, 5, 10, 20, 40, 80)}
        assert q["zero_lambda_target_ids"] == zero[name] and q["cold_start_target_ids"] == cold[name]
    text = report_path.read_text()
    tables = [[part.strip() for part in line.split("|")[1:-1]]
              for line in text.splitlines() if line.startswith("|")]
    overall = {q[0]: q[1:] for q in tables if len(q) == 7 and q[0] in new}
    grouped = {(q[0], q[1]): q[2:] for q in tables if len(q) == 7 and q[1] in new}
    assert len(overall) == 12 and len(grouped) == 84
    comparison_rows = {(q[0], q[1]): q[2:] for q in tables
                       if len(q) == 6 and q[0] in new}
    assert len(comparison_rows) == 24
    for data in detail["matched_comparisons"].values():
        candidate, control = data["candidate"], data["control"]
        gain = loss = 0
        for row in rows:
            a = max(range(3), key=lambda c: row["arms"][control][c]) == row["label"]
            b = max(range(3), key=lambda c: row["arms"][candidate][c]) == row["label"]
            gain += b and not a
            loss += a and not b
        a, b = summary["overall"][control], summary["overall"][candidate]
        assert comparison_rows[candidate, control] == [
            f"{gain}/{loss}", str(gain-loss), f"{b['nll']-a['nll']:.6f}",
            f"{b['brier']-a['brier']:.6f}"]
    for name in new:
        q = metrics(rows, name)
        assert q == summary["overall"][name]
        d = detail["overall"]["all"][name]
        high = d["high_confidence_errors"]["0.7"]
        assert overall[name] == [str(q["hits"]), f"{q['accuracy']:.4f}", f"{q['nll']:.6f}",
                                 f"{q['brier']:.6f}", f"{d['ece10_descriptive']:.6f}",
                                 f"{high['errors']}/{high['samples']}"]
        for scope in ("by_league", "by_month"):
            for group, values in detail[scope].items():
                q = values[name]
                assert grouped[group, name] == [str(q["samples"]), str(q["hits"]),
                    f"{q['nll']:.6f}", f"{q['brier']:.6f}", f"{q['ece10_descriptive']:.6f}"]
    research = (WORK/"change_direction_research_2026-10-31.md").read_text()
    assert research.count("<!-- trend-round147:start -->") == 1
    assert "<!-- trend-round147:start -->\n"+text+"\n<!-- trend-round147:end -->" in research
    best = max(summary["overall"][n]["hits"] for n in new)
    historical = max(summary["overall"][n]["hits"] for n in names if n not in new)
    assert final["candidate_best_hits"] == best and final["historical_best_hits"] == historical
    assert final["full_target_denominator"] == 258 and final["goal_required_hits"] == 168
    assert final["goal_achieved"] == (max(best, historical) >= 168)
    assert final["untouched_holdout"] is False and final["production_activation"] is False
    for p in (final_path, vp, mp, rp, sp, Path(__file__).resolve()):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    save(output, {"status": "PASS_REPORT_AND_FINAL_SOURCE_READBACK", "round": 147,
                  "full_target_denominator": 258, "report_rows": 12, "subgroup_report_rows": 84,
                  "matched_comparison_rows": 24, "exact_draw_probability_checks": draw_checks,
                  "inherited_arms_preserved": 246, "candidate_best_hits": best,
                  "historical_best_hits": historical, "source_hashes": hashes,
                  "sources_rechecked": len(hashes), "production_activation": False,
                  "scope": "report_and_partition_readback_not_additional_refitting"})
    print("REPORT_FINAL_READBACK_PASS", 147, best, historical, len(hashes), flush=True)


if __name__ == "__main__":
    verify()
