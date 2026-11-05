"""158完整产物独立读回；不追加真实拟合或选择候选。"""
from collections import Counter
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.research_market_season_cap_models import FOLDER, POLICY, SPECS, RECEIPT, sources
from scripts.research.research_market_season_cap_tree import ALGORITHM, SPLIT_OBJECTIVE
from scripts.research.research_market_prequential_core import numeric, fingerprint
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.verify_market_curvature_final_readback import tree_metadata, top


def weight_metadata(fit, train):
    """独立手算权重，不调用训练权重生成函数。"""
    old = sum(r["season"] == "2025" for r in train)
    current = sum(r["season"] == "2026" for r in train)
    assert old+current == len(train)
    w = .25
    if old and current and old/4 > current+25:
        w = (current+25)/old
    expected = dict(
        policy="old_total_weight_cap_current_rows_plus25_when_current_present",
        buffer=25, old_rows=old, current_rows=current, old_row_weight=w,
        old_total_weight=old*w, current_total_weight=float(current),
        cap_active=bool(old and current and w < .25))
    assert fit["algorithm"] == ALGORITHM
    assert fit["training_ids"] == [r["id"] for r in train]
    assert fit["raw_training_rows"] == fit["draw_effective_rows"] == len(train)
    assert fit["conditional_effective_rows"] == sum(r["label"] != 1 for r in train)
    saved = fit["training_weight_policy"]
    assert saved.keys() == expected.keys()
    for k, value in expected.items():
        assert (abs(saved[k]-value) < 1e-10 if isinstance(value, float) else saved[k] == value)
    return expected


def verify():
    output = WORK/"change_direction_round158_report_readback_2026-11-01.json"
    assert not output.exists()
    paths = {k: WORK/f"change_direction_round158_{k}_2026-11-01.json"
             for k in ("final_audit", "pipeline", "metrics", "day_risk_audit")}
    final, state, m, rr = (load(p) for p in paths.values())
    v = load(RECEIPT)
    assert final["status"] == "PASS_FINAL_READBACK"
    assert state["status"] == m["status"] == v["status"] == "PASS"
    assert state["stage"] == "complete" and rr["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert v["refits"] == v["partition_checks"] == v["target_pollution_checks"] == 352
    assert m["independent_probability_metric_groups"] == rr["independent_scalar_metric_groups"] == 3120
    hashes = dict(final["source_hashes"])
    hashes_readback(hashes)
    assert all(hashes[p] == h for p, h in sources().items())
    assert load(FOLDER/"model_policy.json") == POLICY
    rows, summary, pool, folds = (load(FOLDER/(n+".json"))
                                  for n in ("predictions", "summary", "features", "folds"))
    ri, fi = {r["id"]: r for r in rows}, {r["id"]: r for r in pool}
    assert len(rows) == len(ri) == 258 and len(pool) == len(fi) == 1433 and len(folds) == 88
    names = list(summary["overall"])
    new = [n for n in names if n.startswith("market_season_cap158_")]
    assert len(names) == 390 and len(new) == 12
    parent = {r["id"]: r for r in load(WORK/"change_direction_round157_2026-11-01/predictions.json")}
    assert set(parent) == set(ri)
    fusions = 0
    for row in rows:
        assert set(row["arms"]) == set(names)
        assert all(row[k] == parent[row["id"]][k] for k in
                   ("date", "league", "label", "goals", "home", "away"))
        assert all(row["arms"][n] == p for n, p in parent[row["id"]]["arms"].items())
        for n in new:
            p = row["arms"][n]
            assert len(p) == 3 and all(math.isfinite(x) and x > 0 for x in p)
            assert abs(math.fsum(p)-1) < 1e-10
            for suffix, base in (("_market25", "market"), ("_round94_25", "round94_best")):
                if n.endswith(suffix):
                    pure = n[:-len(suffix)]
                    assert p == [.25*row["arms"][pure][c]+.75*row["arms"][base][c] for c in range(3)]
                    fusions += 1
    assert fusions == 2064
    index = {}
    oof_nodes = oof_splits = oof_supervision = oof_leaves = oof_weight_rows = 0
    for entry in load(FOLDER/"oof_cache.json"):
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
        assert record["training_ids"] == [r["id"] for r in train]
        assert record["target_ids"] == [r["id"] for r in daily]
        assert record["input_hash"] == fingerprint([numeric(r) for r in train+daily])
        weight_metadata(record["fit"], train)
        oof_weight_rows += len(train)
        assert record["fit"]["head_widths"] == ([54, 58] if spec["design"] == "compact" else [118, 122])
        assert [p["steps"] for p in record["checkpoints"]] == [0, 5, 10, 20, 40, 80]
        assert record["checkpoints"][0]["probabilities"] == [r["arms"]["market"] for r in daily]
        n, s = tree_metadata(record["fit"])
        oof_nodes += n
        oof_splits += s
        oof_supervision += len(train)*len(record["fit"]["steps"])*2
        oof_leaves += sum(len(t["leaves"]) for step in record["fit"]["steps"] for t in step["heads"])
    eligibility = load(WORK/"change_direction_round155_eligibility_2026-11-01.json")
    qualified = {(f["date"], f["league"]): f for f in eligibility["folds"]}
    assert len(index) == v["oof_unique_fit_calls"] == eligibility["unique_oof_dates_per_scheme"]*4
    for k, count in (("target_pollution_checks", len(index)), ("weight_policy_checks", len(index)),
                     ("curvature_node_checks", oof_nodes), ("curvature_split_nonincrease_checks", oof_splits),
                     ("curvature_supervision_checks", oof_supervision), ("leaf_newton_checks", oof_leaves),
                     ("season_weight_checks", oof_weight_rows)):
        assert v["oof_checks"][k] == count
    coverage, expected = [], set()
    learned = consumptions = steps_total = penalties = full_nodes = full_splits = full_supervision = 0
    full_leaves = full_weight_rows = 0
    training, weights = {}, {}
    for fold in folds:
        coverage.extend(fold["target_ids"])
        q = qualified[fold["date"], fold["league"]]
        assert fold["training_ids"] == q["training_ids"] and fold["target_ids"] == q["target_ids"]
        assert set(fold["schemes"]) == set(SPECS)
        assert q["recent_history_days"] == sorted({fi[k]["date"] for k in q["training_ids"]})[-20:]
        for n, spec in SPECS.items():
            meta = fold["schemes"][n]
            for k in ("training_ids", "target_season", "boundary", "selection_ids", "calibration_ids",
                      "selection_supervision_ids", "learned", "cold_start_reasons", "recent_history_days"):
                assert meta[k] == q[k]
            assert len(meta["oof_days"]) == len(q["oof_history"])
            for daily, receipt in zip(q["oof_history"], meta["oof_days"]):
                key = (fold["league"], daily["season"], daily["date"], spec["design"], spec["depth"])
                record = index[key]
                expected.add(key)
                assert receipt == dict(date=daily["date"], season=daily["season"],
                    training_ids=daily["training_ids"], target_ids=daily["target_ids"],
                    learned=not daily["reasons"], cold_start_reasons=daily["reasons"],
                    record_hash=fingerprint(record))
                assert daily["date"] < fold["date"]
                consumptions += 1
            if meta["learned"]:
                learned += 1
                maximum = max(meta["selected_steps"])
                steps_total += maximum
                assert len(meta["full_fit"]["steps"]) == maximum
                wm = weight_metadata(meta["full_fit"], [fi[k] for k in q["training_ids"]])
                assert meta["full_fit"]["head_widths"] == (
                    [54, 58] if spec["design"] == "compact" else [118, 122])
                full_weight_rows += len(q["training_ids"])
                full_leaves += sum(len(t["leaves"]) for step in meta["full_fit"]["steps"]
                                   for t in step["heads"])
                nn, ss = tree_metadata(meta["full_fit"])
                full_nodes += nn
                full_splits += ss
                full_supervision += len(q["training_ids"])*maximum*2
                values = [str(wm["old_rows"]), str(wm["current_rows"]), f"{wm['old_row_weight']:.12g}",
                          f"{wm['old_total_weight']:.12g}", str(wm["cap_active"])]
            else:
                assert meta["selected_steps"] == [0, 0] and meta["selected_lambda"] == [0., 0.]
                assert meta["selected_offset"] == 0
                assert all(ri[k]["arms"][n] == ri[k]["arms"]["market"] for k in fold["target_ids"])
                values = ["-"]*5
            weights[n, fold["date"], fold["league"]] = [str(meta["learned"]), *values]
            for head in (0, 1):
                if meta["learned"]:
                    points = meta["selection_checkpoints"][head]
                    assert [p["steps"] for p in points] == [0, 5, 10, 20, 40, 80]
                    ids = q["selection_supervision_ids"][head]
                    count = sum(fi[k]["season"] == "2026" for k in ids)
                    total = math.fsum(.25 if fi[k]["season"] == "2025" else 1. for k in ids)
                    assert all(head == 0 or fi[k]["label"] != 1 for k in ids)
                    for p in points:
                        z = p["shrink"]
                        assert 0 <= z["lambda"] <= 1 and z["current_supervision_rows"] == count
                        assert z["rho"] == 1/(count+8)
                        assert z["supervision_rows"] == len(ids) and z["effective_weight"] == total
                        assert abs(z["penalized_objective"]-z["binary_nll"]-z["rho"]*z["lambda"]**2) < 1e-12
                        penalties += 1
                    chosen = min(points, key=lambda p: (
                        p["shrink"]["penalized_objective"], p["steps"], p["shrink"]["lambda"]))
                    z = chosen["shrink"]
                    assert meta["selected_steps"][head] == chosen["steps"]
                    assert meta["selected_lambda"][head] == z["lambda"]
                    fields = [str(chosen["steps"]), f"{z['lambda']:.12g}", str(count),
                              f"{z['rho']:.12g}", f"{z['binary_nll']:.12g}",
                              f"{z['penalized_objective']:.12g}"]
                else:
                    fields = ["0", "0", "-", "-", "-", "-"]
                training[n, fold["date"], fold["league"], str(head)] = [str(meta["learned"]), *fields]
    assert Counter(coverage) == Counter(ri.keys()) and expected == set(index)
    assert learned == eligibility["learned_folds_per_scheme"]*4
    assert penalties == v["support_penalty_checks"] == v["binary_shrink_optimality_checks"] == learned*12
    assert v["offset_candidate_checks"] == learned*13 and v["nll_factorization_checks"] == learned
    assert v.get("full_tree_fits", 0) == steps_total*2 and consumptions == v["oof_day_identity_checks"]
    assert v.get("full_weight_policy_checks", 0) == learned
    for k, count in (("full_curvature_node_checks", full_nodes),
                     ("full_curvature_split_nonincrease_checks", full_splits),
                     ("full_curvature_supervision_checks", full_supervision),
                     ("full_leaf_newton_checks", full_leaves), ("full_season_weight_checks", full_weight_rows)):
        assert v.get(k, 0) == count
    detail = rr["detail"]
    for n, diagnostics in detail["training_diagnostics"].items():
        assert len(diagnostics) == 88
        for f, saved in zip(folds, diagnostics):
            assert saved == {**{k: f[k] for k in ("date", "league", "target_ids")}, **f["schemes"][n]}
    groups = dict(overall={"all": rows},
        by_league={l: [r for r in rows if r["league"] == l] for l in summary["by_league"]},
        by_month={mo: [r for r in rows if r["date"][:7] == mo] for mo in summary["by_month"]})
    group_checks = 0
    for scope, grouped in groups.items():
        for group, selected in grouped.items():
            for n in names:
                calculated = metrics(selected, n)
                stored = summary["overall"][n] if scope == "overall" else summary[scope][group][n]
                assert calculated == stored
                assert all(detail[scope][group][n][k] == val for k, val in calculated.items())
                group_checks += 1
    assert group_checks == 3120
    auc_checks = 0
    for n, values in detail["three_class_ranking_descriptive"].items():
        for c in range(3):
            pos = [r["arms"][n][c] for r in rows if r["label"] == c]
            neg = [r["arms"][n][c] for r in rows if r["label"] != c]
            auc = math.fsum((p > val)+.5*(p == val) for p in pos for val in neg)/(len(pos)*len(neg))
            assert abs(values[str(c)]-auc) < 1e-12
            auc_checks += 1
    assert auc_checks == 42
    report_path = WORK/"change_direction_round158_method_2026-11-01.md"
    text = report_path.read_text()
    assert "min(0.25,(C+25)/O)" in text and "选择偏差未校正" in text
    tables = [[p.strip() for p in line.split("|")[1:-1]] for line in text.splitlines()
              if line.startswith("|")]
    overall = {r[0]: r[1:] for r in tables if len(r) == 7 and r[0] in new}
    subgroup = {(r[0], r[1], r[2]): r[3:] for r in tables if len(r) == 8 and r[2] in new}
    comparisons = {(r[0], r[1]): r[2:] for r in tables if len(r) == 6 and r[0] in new}
    ranking = {r[0]: r[1:] for r in tables if len(r) == 4 and r[0] in new+["market", "round94_best"]}
    tr = {(r[0], r[1], r[2], r[4]): [r[3], *r[5:]] for r in tables if len(r) == 11 and r[0] in SPECS}
    wr = {(r[0], r[1], r[2]): [r[3], *r[4:]] for r in tables if len(r) == 9 and r[0] in SPECS}
    assert tr == training and len(tr) == 704 and wr == weights and len(wr) == 352
    assert len(overall) == 12 and len(subgroup) == 84 and len(comparisons) == 12 and len(ranking) == 14
    for n in new:
        q, d = summary["overall"][n], detail["overall"]["all"][n]
        h = d["high_confidence_errors"]["0.7"]
        assert overall[n] == [str(q["hits"]), f"{q['accuracy']:.4f}", f"{q['nll']:.6f}",
            f"{q['brier']:.6f}", f"{d['ece10_descriptive']:.6f}", f"{h['errors']}/{h['samples']}"]
    for scope in ("by_league", "by_month"):
        for group, values in detail[scope].items():
            for n in new:
                q = values[n]
                assert subgroup[scope, group, n] == [str(q["samples"]), str(q["hits"]),
                    f"{q['nll']:.6f}", f"{q['brier']:.6f}", f"{q['ece10_descriptive']:.6f}"]
    for n, values in detail["three_class_ranking_descriptive"].items():
        assert ranking[n] == [f"{values[str(c)]:.6f}" for c in range(3)]
    for c in detail["matched_comparisons"].values():
        control, candidate = c["control"], c["candidate"]
        assert control == candidate.replace("market_season_cap158_", "market_curvature157_")
        gain = sum(top(r["arms"][candidate]) == r["label"] and top(r["arms"][control]) != r["label"]
                   for r in rows)
        loss = sum(top(r["arms"][candidate]) != r["label"] and top(r["arms"][control]) == r["label"]
                   for r in rows)
        a, b = summary["overall"][control], summary["overall"][candidate]
        assert comparisons[candidate, control] == [f"{gain}/{loss}", str(gain-loss),
            f"{b['nll']-a['nll']:.6f}", f"{b['brier']-a['brier']:.6f}"]
    candidate = max(summary["overall"][n]["hits"] for n in new)
    historical = max(summary["overall"][n]["hits"] for n in names if n not in new)
    assert final["candidate_best_hits"] == candidate and final["historical_best_hits"] == historical
    assert final["goal_achieved"] == (max(candidate, historical) >= 168)
    assert final["production_activation"] is False and rr["selection_bias_corrected"] is False
    hashes[str(paths["final_audit"])] = digest(paths["final_audit"])
    hashes_readback(hashes)
    save(output, dict(status="PASS_REPORT_AND_FINAL_SOURCE_READBACK", round=158,
        full_target_denominator=258, candidate_best_hits=candidate, historical_best_hits=historical,
        inherited_arms_preserved=378, fusion_probability_checks=fusions,
        independent_metric_groups=group_checks, independent_auc_checks=auc_checks,
        cache_records_rechecked=len(index), history_day_consumptions_rechecked=consumptions,
        support_penalty_fields_rechecked=penalties, training_report_rows=704, weight_report_rows=352,
        oof_weight_policies_rechecked=len(index), full_weight_policies_rechecked=learned,
        oof_curvature_nodes_rechecked=oof_nodes, full_curvature_nodes_rechecked=full_nodes,
        source_hashes=hashes, sources_rechecked=len(hashes), production_activation=False,
        scope="complete_readback_not_additional_refitting"))
    print("REPORT_FINAL_READBACK_PASS", 158, candidate, historical, len(hashes), flush=True)


if __name__ == "__main__":
    verify()
