"""第112轮：固定50%历史均值混合，冻结双过程因果趋势。"""
import argparse
import copy
import hashlib
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_causal_outcome_trend import OutcomeHistory, POLICY as BASE_POLICY
from scripts.research_change_causal_opponent_changepoint import audit_inputs
from scripts.research_change_team_changepoint import fit, verify_fit
from scripts.research_change_three_seasons import load, save
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_direction import summarize

SPECS = {"mean_shrink_native": ["cp", False, .03],
         "mean_shrink_offset": ["cp", True, .3],
         "mean_shrink_joint_offset": ["joint", True, .3]}
POLICY = {**BASE_POLICY, "schema": "causal_goal_npxg_fixed_mean_mixture_v1",
          "specs": SPECS, "trend_weight": .5, "mean_weight": .5,
          "variance": "shared_component_variance_plus_between_mean_variance",
          "innovation": "unchanged_original_filter_diagnostic",
          "distribution": "predictive_mixture_moment_match_not_gaussian_posterior"}


class MeanShrinkHistory(OutcomeHistory):
    def build(self, rows):
        parents = super().build(rows)
        self.parent_features = copy.deepcopy(parents)
        self.checks.setdefault("independent_mixture_moments", 0)
        for r in parents:
            cp = np.array(r["cp_features"])
            sides = []
            for side in (0, 1):
                original = cp[22:]+(1 if side == 0 else -1)*cp[:22]/2
                vector = original.copy()
                vector[:4] -= original[4:8]/2
                vector[4:12] /= 2
                vector[12:16] = np.sqrt(original[12:16]**2+original[4:8]**2/4)
                if self.verify:
                    for c in range(4):
                        a, b = float(original[c]), float(original[c]-original[c+4])
                        variance = float(original[c+12])**2
                        mean = sum(.5*x for x in (a, b))
                        second = sum(.5*(variance+x*x) for x in (a, b))
                        assert abs(vector[c]-mean) < 1e-12
                        assert abs(vector[c+4]-(mean-b)) < 1e-12
                        assert abs(vector[c+8]-.5*original[c+8]) < 1e-12
                        assert abs(vector[c+12]-math.sqrt(second-mean*mean)) < 1e-12
                        self.checks["independent_mixture_moments"] += 1
                    np.testing.assert_array_equal(vector[16:], original[16:])
                sides.append(vector)
            r["cp_features"] = np.r_[sides[0]-sides[1], (sides[0]+sides[1])/2].tolist()
        return parents


def execute(workspace, output, verify, receipt, preflight=False):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    control = workspace/"change_direction_round111_2026-10-31"
    native, raw, before = load(source/"features.json"), load(source/"raw.json"), load(incumbent/"predictions.json")
    prices, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {r["id"]: r for r in prices}
    controls = {r["id"]: r for r in load(control/"predictions.json")}
    paths = {str(Path(__file__)), str(source/"raw.json"), str(source/"features.json"),
             str(priced/"features.json"), str(incumbent/"predictions.json"),
             str(workspace/"change_direction_round112_preregistration_2026-11-01.md"),
             str(control/"predictions.json"), str(control/"features.json")}
    for parent in (source, priced, incumbent, control):
        paths.add(str(parent/"source_hashes.json"))
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
            paths.add(p)
    for suffix in ("verification", "metrics", "day_risk_audit"):
        p = workspace/f"change_direction_round111_{suffix}_2026-10-31.json"
        assert load(p)["status"].startswith("PASS")
        paths.add(str(p))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    assert (len(native), len(raw), len(pri), len(before)) == (3686, 3908, 1433, 258)
    if not preflight:
        if verify:
            assert not receipt.exists() and hashes == load(output/"source_hashes.json")
            assert POLICY == load(output/"policy.json")
        else:
            gate = load(workspace/"change_direction_round112_preflight_2026-10-31.json")
            assert gate["status"] == "PASS_PREFLIGHT" and gate["source_hashes"] == hashes
            assert output.parent.is_dir() and not output.exists()
            output.mkdir()
            save(output/"source_hashes.json", hashes)
            save(output/"policy.json", POLICY)
    history = MeanShrinkHistory(raw, verify or preflight)
    features = history.build(native)
    assert history.parent_features == load(control/"features.json")
    audit = history.audit()
    assert len(features) == 3686 and all(len(r["cp_features"]) == 44 for r in features)
    stats = {**history.checks, "frozen_parent_feature_rows": len(features), "complete_refits": 0,
             "all_fold_target_pollution": 0, "feature_future_pollution": 0,
             "independent_scalers": 0, "scalar_probabilities": 0, "gradient_coordinates": 0}
    if verify or preflight:
        stats.update(audit_inputs(raw, features, audit, priced, before, hashes))
    if preflight:
        assert not output.exists() and receipt is not None and not receipt.exists()
        save(receipt, {"status": "PASS_PREFLIGHT", **stats, "source_hashes": hashes})
        print("PREFLIGHT_PASS", stats, flush=True)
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
                check = MeanShrinkHistory(altered)
                changed = check.build(targets)
                for r, q in zip(targets, changed):
                    for field in ("cp_features", "cp_dependency_ids"):
                        assert r[field] == q[field]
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
                        "outcome_trend_offset_control": controls[r["id"]]["arms"]["outcome_trend_offset"]}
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
