"""第115轮冻结过程均值8维投影，完整258场因果核验。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_adaptive_mean_projection_history import AdaptiveMeanProjectionHistory
from scripts.research_change_causal_adaptive_mixture import POLICY as BASE_POLICY
from scripts.research_change_causal_opponent_changepoint import audit_inputs
from scripts.research_change_team_changepoint import fit, verify_fit
from scripts.research_change_three_seasons import load, save
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_direction import summarize

SPECS = {"adaptive_mean_native": ["cp", False, .03],
         "adaptive_mean_offset": ["cp", True, .3],
         "adaptive_mean_joint_offset": ["joint", True, .3]}
POLICY = {**BASE_POLICY, "schema": "causal_adaptive_mean_projection_v1",
          "specs": SPECS, "feature_dimension": 8, "joint_dimension": 106,
          "side_projection_indices": [0, 1, 2, 3],
          "removed": ["predictive_standard_deviation", "original_innovation", "gap", "coverage"],
          "innovation": "retained_in_frozen_parent_audit_not_classifier_input"}


def execute(workspace, output, verify, receipt, preflight=False):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    control = workspace/"change_direction_round114_2026-10-31"
    native, raw = load(source/"features.json"), load(source/"raw.json")
    before = load(incumbent/"predictions.json")
    prices, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {r["id"]: r for r in prices}
    controls = {r["id"]: r for r in load(control/"predictions.json")}
    paths = {str(Path(__file__)), str(source/"raw.json"), str(source/"features.json"),
             str(priced/"features.json"), str(incumbent/"predictions.json"),
             str(workspace/"change_direction_round115_preregistration_2026-11-01.md"),
             str(ROOT/"scripts/research_change_adaptive_mean_projection_history.py")}
    projection_receipt = workspace/"change_direction_round115_projection_math_2026-11-01.json"
    mathematical = load(projection_receipt)
    assert mathematical["status"] == "PASS_PROJECTION_ONLY"
    assert mathematical["frozen_parent_rows"] == mathematical["diagnostic_pollution_invariant_rows"] == 3686
    assert mathematical["checks"]["independent_scalar_mean_projection"] == 29488
    assert mathematical["checks"]["independent_mean_side_reconstruction"] == 29488
    for p, digest in mathematical["source_hashes"].items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
        paths.add(p)
    paths.add(str(projection_receipt))
    for parent in (source, priced, incumbent, control):
        paths.add(str(parent/"source_hashes.json"))
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
            paths.add(p)
    parents = {}
    for number in (111, 112, 113, 114):
        p = workspace/f"change_direction_round{number}_2026-10-31"
        parents[number] = load(p/"features.json")
        paths.update((str(p/"features.json"), str(p/"predictions.json")))
    for suffix in ("verification", "metrics", "day_risk_audit", "process_diagnostic"):
        p = workspace/f"change_direction_round114_{suffix}_2026-10-31.json"
        prerequisite = load(p)
        assert prerequisite["status"].startswith("PASS")
        if suffix == "process_diagnostic":
            assert prerequisite["scored_matches"] == 365
        for path, digest in prerequisite.get("source_hashes", {}).items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
            paths.add(path)
        paths.add(str(p))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    assert (len(native), len(raw), len(pri), len(before)) == (3686, 3908, 1433, 258)
    if not preflight:
        if verify:
            assert not receipt.exists() and hashes == load(output/"source_hashes.json")
            assert POLICY == load(output/"policy.json")
        else:
            gate = load(workspace/"change_direction_round115_preflight_2026-10-31.json")
            assert gate["status"] == "PASS_PREFLIGHT" and gate["source_hashes"] == hashes
            assert output.parent.is_dir() and not output.exists()
            output.mkdir()
            save(output/"source_hashes.json", hashes)
            save(output/"policy.json", POLICY)
    history = AdaptiveMeanProjectionHistory(raw, native, verify or preflight)
    features = history.build(native)
    for actual, number in ((history.original_features, 111), (history.fixed_features, 112),
                           (history.projected_features, 113), (history.parent_features, 114)):
        assert actual == parents[number]
    audit = history.audit()
    assert len(features) == 3686 and all(len(r["cp_features"]) == 8 for r in features)
    stats = {**history.checks, "frozen_parent_feature_rows": 4*len(features),
             "complete_refits": 0, "all_fold_target_pollution": 0,
             "feature_future_pollution": 0, "monthly_weight_future_pollution": 0,
             "independent_scalers": 0, "scalar_probabilities": 0, "gradient_coordinates": 0}
    if verify or preflight:
        stats.update(audit_inputs(raw, features, audit, priced, before, hashes))
    if preflight:
        assert not output.exists() and receipt is not None and not receipt.exists()
        save(receipt, {"status": "PASS_PREFLIGHT", **stats, "source_hashes": hashes})
        print("PREFLIGHT_PASS", {k: v for k, v in stats.items() if k != "target_gates"}, flush=True)
        return
    if verify:
        assert features == load(output/"features.json") and audit == load(output/"causal_history.json")
    else:
        save(output/"features.json", features)
        save(output/"causal_history.json", audit)
    fi = {r["id"]: r for r in features}
    for key in pri:
        fi[key] = {**fi[key], "market_probability": pri[key]["market_probability"]}
    rows, folds, probed = [], [], set()
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            originals = [r for r in before if r["date"] == day and r["league"] == league]
            targets = [fi[r["id"]] for r in originals]
            for r, q in zip(originals, targets):
                assert all(r[k] == q[k] for k in ("id", "date", "league", "label", "goals"))
            past = [r for r in fi.values() if r["date"] < day and r["league"] == league]
            priced_past = [r for r in past if r["id"] in pri]
            results = {}
            for name, spec in SPECS.items():
                training = priced_past if spec[1] else past
                ps, info = fit(training, targets, spec)
                results[name] = ps
                stats["complete_refits"] += 1
                if verify:
                    stats["gradient_coordinates"] += verify_fit(training, targets, ps, spec, info, league not in probed)
                    stats["independent_scalers"] += 1
                    stats["scalar_probabilities"] += len(targets)
                    changed = copy.deepcopy(targets)
                    for r in changed:
                        r.update(label=2, goals=[99, 88], xg=[77., 66.], process_statistics=[[999.]*8]*2)
                    assert fit(training, changed, spec)[0] == ps
                    stats["all_fold_target_pollution"] += 1
            if verify:
                altered = copy.deepcopy(history.leagues[league])
                for r in altered:
                    if r["date"] >= day:
                        r.update(goals=[99, 88], xg=[77., 66.], label=2, process_statistics=[[999.]*8]*2)
                check = AdaptiveMeanProjectionHistory(altered, native)
                changed = check.build(targets)
                for r, q in zip(targets, changed):
                    for field in ("cp_features", "cp_dependency_ids", "mixture_freeze_key"):
                        assert r[field] == q[field]
                frozen_parents = {r["id"]: r for r in history.parent_features}
                assert all(r["cp_features"] == frozen_parents[r["id"]]["cp_features"]
                           for r in check.parent_features)
                for key, value in check.weights.items():
                    assert value == history.weights[key]
                stats["monthly_weight_future_pollution"] += 1
                for r in check.original_features:
                    assert r["cp_features"] == history.original_index[r["id"]]["cp_features"]
                for key, value in check.noises.items():
                    assert value == history.noises[key]
                for key, value in check.states.items():
                    original = history.states[key]
                    assert value[1] == original[1]
                    np.testing.assert_array_equal(value[0][0], original[0][0])
                    assert value[0][1:] == original[0][1:]
                stats["feature_future_pollution"] += 1
            probed.add(league)
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets],
                          "priced_training_ids": [r["id"] for r in priced_past]})
            for j, r in enumerate(originals):
                base = r["arms"]["advantage_ridge3"]
                arms = {"market": r["arms"]["market"], "round22_best": r["arms"]["round22_best"],
                        "round94_best": base,
                        "adaptive_mixture_offset_control": controls[r["id"]]["arms"]["adaptive_mixture_offset"]}
                for name, ps in results.items():
                    arms[name] = ps[j]
                    arms[name+"_market25"] = (.25*np.array(ps[j])+.75*np.array(arms["market"])).tolist()
                    arms[name+"_round94_25"] = (.25*np.array(ps[j])+.75*np.array(base)).tolist()
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
        print(day, len(rows), stats["complete_refits"], "verified" if verify else "trained", flush=True)
    summary = summarize(rows, list(rows[0]["arms"]))
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    if verify:
        assert rows == load(output/"predictions.json")
        assert folds == load(output/"folds.json") and summary == load(output/"summary.json")
        save(receipt, {"status": "PASS", "full_target_denominator": 258, **stats,
                       "untouched_holdout": False, "production_activation": False})
    else:
        for name, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(name+".json"), value)
    print("PASS" if verify else [(k, v["hits"]) for k, v in summary["overall"].items()], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve(), args.verify,
            args.receipt.resolve() if args.receipt else None, args.preflight)
