"""第119轮4维本场攻防配对投影；完整258场逐日因果研究。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_paired_fixture_projection_history import PairedFixtureProjectionHistory
from scripts.research_change_causal_reference_mean import POLICY as BASE_POLICY
from scripts.research_change_causal_opponent_changepoint import audit_inputs
from scripts.research_change_team_changepoint import fit, verify_fit, vector
from scripts.research_change_three_seasons import load, save
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_direction import summarize

SPECS = {"paired_fixture_native": ["cp", False, .03],
         "paired_fixture_offset": ["cp", True, .3],
         "paired_fixture_joint_offset": ["joint", True, .3]}
POLICY = {**BASE_POLICY, "schema": "causal_paired_fixture_projection_v1", "specs": SPECS,
          "feature_dimension": 4, "joint_dimension": 102,
          "projection": "fixed_equal_pair_log1p_attack_defense_residual_plus_reference_minus_log2",
          "projection_encoding": "goals_npxg_side_differences_then_side_averages",
          "projection_adds_information": False}


def execute(workspace, output, verify, receipt, preflight=False):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    control = workspace/"change_direction_round116_2026-10-31"
    reference_control = workspace/"change_direction_round118_2026-10-31"
    native, raw = load(source/"features.json"), load(source/"raw.json")
    before = load(incumbent/"predictions.json")
    prices, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {r["id"]: r for r in prices}
    controls = {r["id"]: r for r in load(control/"predictions.json")}
    references = {r["id"]: r for r in load(reference_control/"predictions.json")}
    paths = {str(Path(__file__).resolve()), str(source/"raw.json"), str(source/"features.json"),
             str(priced/"features.json"), str(incumbent/"predictions.json"),
             str(ROOT/"scripts/research_change_paired_fixture_projection_history.py"),
             str(ROOT/"scripts/research_change_paired_fixture_projection_pipeline.py"),
             str(workspace/"change_direction_round119_preregistration_2026-11-01.md")}
    prerequisites = [workspace/f"change_direction_round{number}_{suffix}_2026-10-31.json"
                     for number in (116, 117, 118)
                     for suffix in ("verification", "metrics", "day_risk_audit")]
    prerequisites += [workspace/"change_direction_fixture_reference_verification_2026-11-01.json"]
    for number in (116, 117, 118):
        pipeline = workspace/f"change_direction_round{number}_pipeline_2026-11-01.json"
        assert load(pipeline)["status"] == "PASS"
        paths.add(str(pipeline))
    for p in prerequisites:
        evidence = load(p)
        assert evidence["status"].startswith("PASS")
        paths.add(str(p))
        for path, digest in evidence.get("source_hashes", {}).items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
            paths.add(path)
    for parent in (source, priced, incumbent, control, reference_control):
        paths.add(str(parent/"source_hashes.json"))
        for path, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
            paths.add(path)
    parents = {}
    for number in (111, 112, 113, 114, 115, 116, 118):
        parent = workspace/f"change_direction_round{number}_2026-10-31"
        parents[number] = load(parent/"features.json")
        paths.update((str(parent/"features.json"), str(parent/"predictions.json")))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    assert (len(native), len(raw), len(pri), len(before)) == (3686, 3908, 1433, 258)
    if not preflight:
        if verify:
            assert not receipt.exists() and hashes == load(output/"source_hashes.json")
            assert POLICY == load(output/"policy.json")
        else:
            gate = load(workspace/"change_direction_round119_preflight_2026-10-31.json")
            assert gate["status"] == "PASS_PREFLIGHT" and gate["source_hashes"] == hashes
            assert output.parent.is_dir() and not output.exists()
            output.mkdir()
            save(output/"source_hashes.json", hashes)
            save(output/"policy.json", POLICY)
    history = PairedFixtureProjectionHistory(raw, native, verify or preflight)
    features = history.build(native)
    for field, number in (("original_features", 111), ("fixed_features", 112),
                          ("projected_features", 113), ("parent_features", 114),
                          ("mean_features", 115), ("split_features", 116),
                          ("reference_features", 118)):
        assert getattr(history, field) == parents[number], field
    audit = history.audit()
    assert len(features) == 3686
    assert all(len(vector(r, "cp")) == 4 and len(vector(r, "joint")) == 102 for r in features)
    assert len(audit["fixture_references"]) == 3686
    stats = {**history.checks, "frozen_parent_feature_rows": 7*len(features),
             "complete_refits": 0, "all_fold_target_pollution": 0,
             "feature_future_pollution": 0, "monthly_weight_future_pollution": 0,
             "independent_scalers": 0, "scalar_probabilities": 0, "gradient_coordinates": 0}
    if verify or preflight:
        stats.update(audit_inputs(raw, features, audit, priced, before, hashes))
        index = {r["id"]: r for r in history.reference_features}
        final_index = {r["id"]: r for r in features}
        for reference in audit["fixture_references"]:
            r = index[reference["id"]]
            assert r["cp_features"][8:] == reference["reference"]
            assert final_index[r["id"]]["reference_dependency_ids"] == reference["dependency_ids"]
            assert (r["league"], r["date"], r["season"]) == tuple(
                reference[k] for k in ("league", "date", "season"))
    if preflight:
        assert not output.exists() and receipt is not None and not receipt.exists()
        for p, digest in hashes.items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
        save(receipt, {"status": "PASS_PREFLIGHT", **stats, "source_hashes": hashes})
        print("PREFLIGHT_PASS_119", {k: v for k, v in stats.items() if k != "target_gates"}, flush=True)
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
                    stats["gradient_coordinates"] += verify_fit(
                        training, targets, ps, spec, info, league not in probed)
                    stats["independent_scalers"] += 1
                    stats["scalar_probabilities"] += len(targets)
                    changed = copy.deepcopy(targets)
                    for r in changed:
                        r.update(label=2, goals=[99, 88], xg=[77., 66.],
                                 process_statistics=[[999.]*8]*2)
                    assert fit(training, changed, spec)[0] == ps
                    stats["all_fold_target_pollution"] += 1
            if verify:
                altered = copy.deepcopy(history.leagues[league])
                for r in altered:
                    if r["date"] >= day:
                        r.update(goals=[99, 88], xg=[77., 66.], label=2,
                                 process_statistics=[[999.]*8]*2)
                check = PairedFixtureProjectionHistory(altered, native)
                changed = check.build(targets)
                for r, q in zip(targets, changed):
                    for field in ("cp_features", "cp_dependency_ids", "mixture_freeze_key",
                                  "reference_dependency_ids"):
                        assert r[field] == q[field]
                    assert history.references[r["id"]] == check.references[r["id"]]
                for field in ("parent_features", "mean_features", "split_features", "reference_features"):
                    index = {r["id"]: r for r in getattr(history, field)}
                    assert all(r["cp_features"] == index[r["id"]]["cp_features"]
                               for r in getattr(check, field))
                for field in ("weights", "split_weights", "noises"):
                    assert all(value == getattr(history, field)[key]
                               for key, value in getattr(check, field).items())
                stats["monthly_weight_future_pollution"] += 1
                for r in check.original_features:
                    assert r["cp_features"] == history.original_index[r["id"]]["cp_features"]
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
                        "round94_best": base}
                for prefix, control_rows in (("split_mean", controls), ("reference_mean", references)):
                    for suffix in ("native", "offset", "joint_offset", "joint_offset_round94_25"):
                        control_name = prefix+"_"+suffix
                        arms[control_name+"_control"] = control_rows[r["id"]]["arms"][control_name]
                for name, ps in results.items():
                    arms[name] = ps[j]
                    arms[name+"_market25"] = (.25*np.array(ps[j])+.75*np.array(arms["market"])).tolist()
                    arms[name+"_round94_25"] = (.25*np.array(ps[j])+.75*np.array(base)).tolist()
                rows.append({**{k: r[k] for k in
                                 ("id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
        print(day, len(rows), stats["complete_refits"], "verified" if verify else "trained", flush=True)
    summary = summarize(rows, list(rows[0]["arms"]))
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    assert stats["complete_refits"] == 264
    if verify:
        assert stats["all_fold_target_pollution"] == 264
        assert stats["monthly_weight_future_pollution"] == stats["feature_future_pollution"] == 88
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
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
