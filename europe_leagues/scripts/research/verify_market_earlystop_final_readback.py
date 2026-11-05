"""第145轮独立复读完整报告、历史选轮分段及冻结来源；不冒称再次拟合。"""
from collections import Counter
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_tree_core import library_sources


def verify():
    folder = WORK/"change_direction_round145_2026-11-01"
    final_path = WORK/"change_direction_round145_final_audit_2026-11-01.json"
    report_path = WORK/"change_direction_round145_method_2026-11-01.md"
    vpath = WORK/"change_direction_round145_verification_2026-11-01.json"
    mpath = WORK/"change_direction_round145_metrics_2026-11-01.json"
    rpath = WORK/"change_direction_round145_day_risk_audit_2026-11-01.json"
    state_path = WORK/"change_direction_round145_pipeline_2026-11-01.json"
    out = WORK/"change_direction_round145_report_readback_2026-11-01.json"
    assert not out.exists()
    final, v, m, r = (load(p) for p in (final_path, vpath, mpath, rpath))
    assert final["status"] == "PASS_FINAL_READBACK"
    assert v["status"] == m["status"] == "PASS"
    assert r["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert load(state_path)["status"] == "PASS" and load(state_path)["stage"] == "complete"
    assert v["refits"] == v["target_pollution_checks"] == v["partition_checks"] == 352
    assert m["independent_probability_metric_groups"] == r["independent_scalar_metric_groups"] == 1872
    hashes = dict(final["source_hashes"])
    hashes_readback(hashes)
    assert all(hashes[k] == value for k, value in library_sources().items())
    mixed_path = WORK/"change_direction_round145_mixed_weight_supplement_2026-11-01.json"
    mixed = load(mixed_path)
    assert mixed["status"] == "PASS_SYNTHETIC_MIXED_SEASON_ONLY" and not mixed["real_fit"]
    assert len(mixed["checks"]) == 4
    for check in mixed["checks"]:
        assert check["tuning_current_rows"] > 0 and check["validation_current_rows"] > 0
        assert check["checks"]["target_pollution_checks"] == 1
        assert check["checks"]["validation_structure_pollution_checks"] == 1
        assert check["checks"]["validation_checkpoint_groups"] == 6
    for p, value in mixed["source_hashes"].items():
        assert p not in hashes or hashes[p] == value
        hashes[p] = value
    hashes[str(mixed_path)] = digest(mixed_path)
    rows, summary = load(folder/"predictions.json"), load(folder/"summary.json")
    assert len(rows) == len({a["id"] for a in rows}) == 258
    names = list(summary["overall"])
    new = [name for name in names if name.startswith("market_earlystop145_")]
    assert len(names) == 234 and len(new) == 12
    prior = {a["id"]: a for a in load(WORK/"change_direction_round144_2026-11-01/predictions.json")}
    assert set(prior) == {a["id"] for a in rows}
    for row in rows:
        assert len(row["arms"]) == 234 and set(row["arms"]) == set(names)
        assert all(row["arms"][name] == value for name, value in prior[row["id"]]["arms"].items())
        assert all(row[k] == prior[row["id"]][k] for k in
            ("date", "league", "label", "goals", "home", "away"))
    detail = r["rounds"]["145"]
    assert detail["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    pool, folds = load(folder/"features.json"), load(folder/"folds.json")
    assert len(folds) == 88 and len(pool) == 1433
    models = [n for n in new if not n.endswith(("_market25", "_round94_25"))]
    chosen = {n: Counter() for n in models}
    zero, cold = {n: [] for n in models}, {n: [] for n in models}
    tuning_total = selected_total = identity_total = 0
    for fold in folds:
        past = [q for q in pool if q["date"] < fold["date"] and q["league"] == fold["league"]]
        assert fold["training_ids"] == [q["id"] for q in past]
        days = sorted({q["date"] for q in past})
        boundary = days[3*len(days)//4] if days else None
        ordered = sorted(past, key=lambda q: (q["date"], q["id"]))
        a = [q for q in ordered if q["date"] < boundary] if boundary else []
        b = [q for q in ordered if q["date"] >= boundary] if boundary else []
        for n in models:
            meta = fold["schemes"][n]
            assert meta["boundary"] == boundary
            assert meta["tuning_ids"] == [q["id"] for q in a]
            assert meta["validation_ids"] == [q["id"] for q in b]
            assert meta["training_ids"] == fold["training_ids"]
            identity_total += len(a)+len(b)
            chosen[n][str(meta["selected_steps"])] += 1
            if not meta["learned"]:
                cold[n].extend(fold["target_ids"])
            else:
                tuning_total += 80
                selected_total += meta["selected_steps"]
                assert meta["selected_steps"] == min(meta["validation_checkpoints"],
                    key=lambda q: (q["weighted_nll"], q["steps"]))["steps"]
                assert meta["tuning_fit"]["training_ids"] == meta["tuning_ids"]
                assert meta["full_fit"]["training_ids"] == fold["training_ids"]
            if meta["selected_steps"] == 0:
                zero[n].extend(fold["target_ids"])
    for n in models:
        d = detail["training_diagnostics"][n]
        assert d["selected_steps_counts"] == {str(k): chosen[n][str(k)] for k in (0, 5, 10, 20, 40, 80)}
        assert d["zero_steps_target_ids"] == zero[n] and d["cold_start_target_ids"] == cold[n]
    assert v["tuning_tree_fits"] == 3*tuning_total and v["full_tree_fits"] == 3*selected_total
    assert detail["independent_subgroup_identity_checks"] == identity_total
    text = report_path.read_text()
    tables = [[part.strip() for part in line.split("|")[1:-1]] for line in text.splitlines()
        if line.startswith("|")]
    overall = {a[0]: a[1:] for a in tables if len(a) == 7 and a[0] in new}
    grouped = {(a[0], a[1]): a[2:] for a in tables if len(a) == 7 and a[1] in new}
    assert len(overall) == 12 and len(grouped) == 84
    for n in new:
        q = metrics(rows, n)
        assert q == summary["overall"][n]
        d = detail["overall"]["all"][n]
        high = d["high_confidence_errors"]["0.7"]
        assert overall[n] == [str(q["hits"]), f"{q['accuracy']:.4f}", f"{q['nll']:.6f}",
            f"{q['brier']:.6f}", f"{d['ece10_descriptive']:.6f}",
            f"{high['errors']}/{high['samples']}"]
        for scope in ("by_league", "by_month"):
            for group, values in detail[scope].items():
                d = values[n]
                assert grouped[group, n] == [str(d["samples"]), str(d["hits"]),
                    f"{d['nll']:.6f}", f"{d['brier']:.6f}", f"{d['ece10_descriptive']:.6f}"]
    research = (WORK/"change_direction_research_2026-10-31.md").read_text()
    block = "<!-- trend-round145:start -->\n"+text+"\n<!-- trend-round145:end -->"
    assert research.count("<!-- trend-round145:start -->") == 1 and block in research
    best = max(summary["overall"][n]["hits"] for n in new)
    historical = max(summary["overall"][n]["hits"] for n in names if n not in new)
    assert final["candidate_best_hits"] == best and final["historical_best_hits"] == historical
    assert final["full_target_denominator"] == 258 and final["goal_required_hits"] == 168
    assert final["goal_achieved"] == (max(best, historical) >= 168)
    assert final["untouched_holdout"] is False and final["production_activation"] is False
    for p in (final_path, vpath, mpath, rpath, state_path, Path(__file__).resolve()):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    save(out, {"status": "PASS_REPORT_AND_FINAL_SOURCE_READBACK", "round": 145,
        "report_rows": 12, "subgroup_report_rows": 84, "full_target_denominator": 258,
        "inherited_arms_preserved": 222, "candidate_best_hits": best,
        "historical_best_hits": historical, "sources_rechecked": len(hashes), "source_hashes": hashes,
        "scope": "report_artifact_integrity_and_partition_readback_not_additional_refitting",
        "production_activation": False})
    print("REPORT_FINAL_READBACK_PASS", 145, best, historical, len(hashes), flush=True)


if __name__ == "__main__":
    verify()
