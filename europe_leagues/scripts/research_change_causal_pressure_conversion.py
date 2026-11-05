"""第122轮球队压迫推进到机会关联：完整258场及无转化对照。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_pressure_conversion_history import PressureConversionHistory, POLICY as HISTORY
from scripts.research_change_causal_pressure_territory import dependency_audit
from scripts.research_change_causal_opponent_changepoint import audit_inputs
from scripts.research_change_team_changepoint import fit, verify_fit
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

SPECS = {"conversion_trend_native": ["cp", False, .03],
         "pressure_conversion_native": ["cp", False, .03],
         "pressure_conversion_offset": ["cp", True, .3]}
POLICY = {**HISTORY, "schema": "causal_pressure_conversion_classifier_v1", "specs": SPECS,
          "full_target_denominator": 258, "raw_pool": 3908, "native_pool": 3686,
          "priced_pool": 1433, "old_weight": .25, "current_weight": 1.,
          "feature_dimension": 64, "offset_bound": .6, "intercept_l2": .1,
          "fixed_blends": [.25], "control": "conversion_trend_native_36_dimensions",
          "no_label_consumption": "feature_history_only_training_uses_prior_labels"}
FEATURE_FIELDS = ("cp_features", "conversion_trend_features", "cp_dependency_ids",
                  "pressure_nested_dependency_ids")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def model_rows(rows, name):
    if name == "conversion_trend_native":
        return [{**q, "cp_features": q["conversion_trend_features"]} for q in rows]
    return rows


def process_diagnostic(history, native, raw, before):
    """完整当前季机会误差；所有拟合在目标之前，结果仅用来评估。"""
    current = [q for q in native if q["season"] == "2026"]
    raw_current = [q for q in raw if q["season"] == "2026"]
    ids = {q["id"] for q in current}
    priced_ids = {q["id"] for q in before}
    assert (len(current), len(raw_current), len(priced_ids)) == (365, 404, 258)
    sides = []
    for q in current:
        for side, team in enumerate((q["home_id"], q["away_id"])):
            feature, deps, _ = history.team(q, team)
            actual = history.observation(q, side)[0][:2]
            predictions = {"shrunk_level": feature[:2], "recent_goal_change": feature[:2]+feature[6:8],
                           "pressure_conditioned_level": feature[26:28]}
            sides.append({"id": q["id"], "league": q["league"], "date": q["date"], "side": side,
                          "three_market_target": q["id"] in priced_ids, "dependency_ids": deps,
                          "actual_opportunity_residual": actual.tolist(),
                          "predictions": {n: v.tolist() for n, v in predictions.items()}})
    groups = {}
    for group in ("all_native", "three_market_target", "outside_three_market_research_queue"):
        subset = [s for s in sides if group == "all_native" or
                  s["three_market_target"] == (group == "three_market_target")]
        groups[group] = {
            "matches": len({s["id"] for s in subset}), "team_sides": len(subset),
            "mse": {name: np.mean([(np.array(s["predictions"][name])-
                                   s["actual_opportunity_residual"])**2 for s in subset], axis=0).tolist()
                    for name in sides[0]["predictions"]}}
    return {"current_raw": 404, "current_native": 365, "cold_start": 39,
            "cold_start_ids": [q["id"] for q in raw_current if q["id"] not in ids],
            "groups": groups, "sides": sides, "diagnostic_only": True,
            "does_not_prove_no_real_odds_outside_queue": True}


def all_history_pollution(raw, features):
    count = 0
    for league in sorted({q["league"] for q in features}):
        changed = copy.deepcopy([q for q in raw if q["league"] == league])
        for q in changed:
            q.update(label=2, goals=[99, 88], xg=[77., 66.])
        originals = [q for q in features if q["league"] == league]
        rebuilt = PressureConversionHistory(changed).build(originals)
        for q, r in zip(originals, rebuilt):
            assert all(q[k] == r[k] for k in FEATURE_FIELDS)
        count += len(originals)
        print("PAST_LABEL_SCORE_XG_POLLUTION_PASS_122", league, count, flush=True)
    assert count == 3686
    return count


def execute(workspace, output, verify, receipt, preflight=False):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    control = workspace/"change_direction_round121_2026-10-31"
    native, raw, before = load(source/"features.json"), load(source/"raw.json"), load(incumbent/"predictions.json")
    prices, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {q["id"]: q for q in prices}
    controls = {q["id"]: q for q in load(control/"predictions.json")}
    assert (len(native), len(raw), len(pri), len(before)) == (3686, 3908, 1433, 258)
    assert set(controls) == {q["id"] for q in before}
    paths = {str(Path(__file__).resolve()),
             str(ROOT/"scripts/research_change_pressure_conversion_history.py"),
             str(ROOT/"scripts/research_change_pressure_conversion_pipeline.py"),
             str(ROOT/"scripts/research_change_causal_pressure_territory.py"),
             str(workspace/"change_direction_round122_preregistration_2026-11-01.md")}
    for parent in (source, priced, incumbent, control):
        for name in ("features.json", "predictions.json", "source_hashes.json"):
            p = parent/name
            if p.exists():
                paths.add(str(p))
        for p, sha in load(parent/"source_hashes.json").items():
            assert digest(p) == sha, p
            paths.add(p)
    paths.add(str(source/"raw.json"))
    for suffix in ("verification_2026-10-31", "metrics_2026-10-31", "day_risk_audit_2026-10-31",
                   "pipeline_2026-11-01"):
        p = workspace/f"change_direction_round121_{suffix}.json"
        assert load(p)["status"].startswith("PASS")
        paths.add(str(p))
    hashes = {p: digest(p) for p in paths}
    if not preflight:
        if verify:
            assert receipt is not None and not receipt.exists()
            assert hashes == load(output/"source_hashes.json") and POLICY == load(output/"policy.json")
        else:
            gate = load(workspace/"change_direction_round122_preflight_2026-10-31.json")
            assert gate["status"] == "PASS_PREFLIGHT" and gate["source_hashes"] == hashes
            assert output.parent.is_dir() and not output.exists()
            output.mkdir()
            save(output/"source_hashes.json", hashes)
            save(output/"policy.json", POLICY)
    history = PressureConversionHistory(raw, verify or preflight)
    features = history.build(native)
    assert all(len(q["cp_features"]) == 64 and len(q["conversion_trend_features"]) == 36 for q in features)
    audit, leaves = dependency_audit(history, features)
    stats = {**history.checks, "independent_opponent_states": history.checks["independent_venue_states"],
             "independent_residual_vectors": history.checks["independent_residual_coordinates"],
             "independent_segment_posteriors": 2*len(features), "complete_refits": 0,
             "all_fold_target_pollution": 0, "feature_future_pollution": 0,
             "independent_scalers": 0, "scalar_probabilities": 0, "gradient_coordinates": 0}
    if verify or preflight:
        stats.update(audit_inputs(raw, features, audit, priced, before, hashes))
        stats["independent_nested_dependency_leaves"] = leaves
        assert stats["independent_conversion_qr_fits"] == 7372
        assert stats["independent_team_coordinates"] == 235904
    if preflight:
        assert not output.exists() and receipt is not None and not receipt.exists()
        stats["all_history_label_score_xg_pollution_rows"] = all_history_pollution(raw, features)
        diagnostic = process_diagnostic(history, native, raw, before)
        for p, sha in hashes.items():
            assert digest(p) == sha, p
        save(receipt, {"status": "PASS_PREFLIGHT", **stats, "source_hashes": hashes,
                       "opportunity_diagnostic": diagnostic})
        print("PREFLIGHT_PASS_122", {k: v for k, v in stats.items() if k != "target_gates"},
              "OPPORTUNITY_MSE", diagnostic["groups"], flush=True)
        return
    if verify:
        assert features == load(output/"features.json") and audit == load(output/"causal_history.json")
    else:
        save(output/"features.json", features)
        save(output/"causal_history.json", audit)
    fi = {q["id"]: q for q in features}
    for ident in pri:
        fi[ident] = {**fi[ident], "market_probability": pri[ident]["market_probability"]}
    rows, folds, probed = [], [], set()
    for day in sorted({q["date"] for q in before}):
        for league in sorted({q["league"] for q in before if q["date"] == day}):
            originals = [q for q in before if q["date"] == day and q["league"] == league]
            targets = [fi[q["id"]] for q in originals]
            for q, r in zip(originals, targets):
                assert all(q[k] == r[k] for k in ("id", "date", "league", "label", "goals"))
            past = [q for q in fi.values() if q["date"] < day and q["league"] == league]
            priced_past = [q for q in past if q["id"] in pri]
            results = {}
            for name, spec in SPECS.items():
                training = model_rows(priced_past if spec[1] else past, name)
                target_rows = model_rows(targets, name)
                ps, info = fit(training, target_rows, spec)
                results[name] = ps
                stats["complete_refits"] += 1
                if verify:
                    stats["gradient_coordinates"] += verify_fit(
                        training, target_rows, ps, spec, info, league not in probed)
                    stats["independent_scalers"] += 1
                    stats["scalar_probabilities"] += len(targets)
                    changed = copy.deepcopy(target_rows)
                    for q in changed:
                        q.update(label=2, goals=[99, 88], xg=[77., 66.], process_statistics=[[999.]*8]*2)
                    assert fit(training, changed, spec)[0] == ps
                    stats["all_fold_target_pollution"] += 1
            if verify:
                changed_raw = copy.deepcopy(history.leagues[league])
                for q in changed_raw:
                    if q["date"] >= day:
                        q.update(label=2, goals=[99, 88], xg=[77., 66.], process_statistics=[[999.]*8]*2)
                other = PressureConversionHistory(changed_raw)
                changed = other.build(targets)
                for q, r in zip(targets, changed):
                    assert all(q[k] == r[k] for k in FEATURE_FIELDS)
                for key, (base, deps) in other.states.items():
                    original_base, original_deps = history.states[key]
                    np.testing.assert_array_equal(base, original_base)
                    assert deps == original_deps
                for key, (residual, deps) in other.observations.items():
                    original_residual, original_deps = history.observations[key]
                    np.testing.assert_array_equal(residual, original_residual)
                    assert deps == original_deps
                stats["feature_future_pollution"] += 1
            probed.add(league)
            folds.append({"date": day, "league": league, "training_ids": [q["id"] for q in past],
                          "native_training_ids": [q["id"] for q in past],
                          "priced_training_ids": [q["id"] for q in priced_past],
                          "target_ids": [q["id"] for q in targets],
                          "training_max_date": max(q["date"] for q in past)})
            for j, q in enumerate(originals):
                base = q["arms"]["advantage_ridge3"]
                arms = {"market": pri[q["id"]]["market_probability"],
                        "round22_best": q["arms"]["round22_best"], "round94_best": base}
                arms.update({"round121_"+n: p for n, p in controls[q["id"]]["arms"].items()
                             if n.startswith("pressure_territory")})
                for name, ps in results.items():
                    arms[name] = ps[j]
                    arms[name+"_market25"] = (.25*np.array(ps[j])+.75*np.array(arms["market"])).tolist()
                    arms[name+"_round94_25"] = (.25*np.array(ps[j])+.75*np.array(base)).tolist()
                rows.append({**{k: q[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print("ROUND122", day, len(rows), stats["complete_refits"], "verified" if verify else "trained",
              flush=True)
    summary = summarize(rows, list(rows[0]["arms"]))
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(folds) == 88
    assert stats["complete_refits"] == 264
    if verify:
        assert stats["all_fold_target_pollution"] == 264 and stats["feature_future_pollution"] == 88
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    if verify:
        assert rows == load(output/"predictions.json") and folds == load(output/"folds.json")
        assert summary == load(output/"summary.json")
        save(receipt, {"status": "PASS", "full_target_denominator": 258, **stats,
                       "untouched_holdout": False, "production_activation": False})
    else:
        for name, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(name+".json"), value)
    print("PASS" if verify else [(n, v["hits"]) for n, v in summary["overall"].items()], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve(), args.verify,
            args.receipt.resolve() if args.receipt else None, args.preflight)
