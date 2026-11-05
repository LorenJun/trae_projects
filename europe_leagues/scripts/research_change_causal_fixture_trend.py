"""冻结第109轮趋势，增加当前对阵的16个过程条件位置特征。"""
import argparse
import copy
import hashlib
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_causal_damped_trend import DampedHistory, POLICY as BASE_POLICY
from scripts.research_change_causal_opponent_changepoint import audit_inputs
from scripts.research_change_team_changepoint import fit, verify_fit
from scripts.research_change_three_seasons import load, save
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_direction import summarize

SPECS = {"fixture_trend_native": ["cp", False, .03],
         "fixture_trend_offset": ["cp", True, .3],
         "fixture_trend_joint_offset": ["joint", True, .3]}
POLICY = {**BASE_POLICY, "schema": "causal_fixture_projected_damped_trend_v1",
          "feature_dimension": 60, "joint_dimension": 158, "specs": SPECS,
          "projection": "log1p_expected_plus_frozen_level_minus_log2",
          "projection_extra_dimension": 16,
          "projection_units": "conditional_log1p_median_position_not_goal_intensity"}


def projection(cp, state, row):
    cp = np.asarray(cp)
    assert cp.shape == (44,)
    teams = np.array([cp[22:]+cp[:22]/2, cp[22:]-cp[:22]/2])
    base, attacks, defenses = state
    expected = np.array([[base[k, s]*defenses[k].get(row[("away_id", "home_id")[s]], 1.)
                          if direction == 0 else
                          base[k, 1-s]*attacks[k].get(row[("away_id", "home_id")[s]], 1.)
                          for k in (0, 1) for direction in (0, 1)] for s in (0, 1)])
    z = np.log1p(expected)+teams[:, :4]-np.log(2.)
    same = np.array([(z[0, 2*k]+z[1, 2*k+1])/2 for k in (0, 1)] +
                    [(z[1, 2*k]+z[0, 2*k+1])/2 for k in (0, 1)]).reshape(2, 2).T
    result = np.r_[z.ravel(), same.ravel(), same[:, 0]-same[:, 1],
                   np.logaddexp(same[:, 0], same[:, 1])]
    assert result.shape == (16,) and np.isfinite(result).all()
    return result


def scalar_projection(cp, state, row):
    """独立索引及标量运算，不调用批量投影。"""
    base, attacks, defenses = state
    z = []
    for side in (0, 1):
        opponent = row["away_id"] if side == 0 else row["home_id"]
        channels = []
        for channel in range(4):
            process, direction = divmod(channel, 2)
            level = cp[22+channel]+(1 if side == 0 else -1)*cp[channel]/2
            expected = (float(base[process][side])*defenses[process].get(opponent, 1.)
                        if direction == 0 else
                        float(base[process][1-side])*attacks[process].get(opponent, 1.))
            channels.append(math.log1p(expected)+level-math.log(2.))
        z.append(channels)
    pairs = [((z[0][0]+z[1][1])/2, (z[1][0]+z[0][1])/2),
             ((z[0][2]+z[1][3])/2, (z[1][2]+z[0][3])/2)]
    totals = [max(a, b)+math.log(math.exp(a-max(a, b))+math.exp(b-max(a, b)))
              for a, b in pairs]
    return z[0]+z[1]+[v for pair in pairs for v in pair]+[a-b for a, b in pairs]+totals


class FixtureHistory(DampedHistory):
    def __init__(self, raw, verify=False):
        super().__init__(raw, verify)
        self.checks["independent_fixture_projection_vectors"] = 0

    def build(self, rows):
        out = []
        for r in super().build(rows):
            state, dependencies = self.state(r)
            extra = projection(r["cp_features"], state, r)
            if self.verify:
                np.testing.assert_allclose(extra, scalar_projection(r["cp_features"], state, r),
                                           atol=1e-12, rtol=0)
                self.checks["independent_fixture_projection_vectors"] += 1
            out.append({**r, "cp_features": r["cp_features"]+extra.tolist(),
                        "fixture_state_dependency_ids": dependencies})
        return out


def execute(workspace, output, verify, receipt, preflight=False):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    control = workspace/"change_direction_round109_2026-10-31"
    native, raw, before = load(source/"features.json"), load(source/"raw.json"), load(incumbent/"predictions.json")
    prices, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {r["id"]: r for r in prices}
    controls = {r["id"]: r for r in load(control/"predictions.json")}
    paths = {str(Path(__file__)), str(source/"raw.json"), str(source/"features.json"),
             str(priced/"features.json"), str(incumbent/"predictions.json"),
             str(control/"predictions.json"), str(control/"features.json"),
             str(workspace/"change_direction_round110_preregistration_2026-11-01.md")}
    for parent in (source, priced, incumbent, control):
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
            paths.add(p)
    for suffix in ("verification", "metrics", "day_risk_audit"):
        p = workspace/f"change_direction_round109_{suffix}_2026-10-31.json"
        assert load(p)["status"].startswith("PASS")
        paths.add(str(p))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    assert (len(native), len(raw), len(pri), len(before)) == (3686, 3908, 1433, 258)
    if not preflight:
        if verify:
            assert not receipt.exists() and hashes == load(output/"source_hashes.json")
            assert POLICY == load(output/"policy.json")
        else:
            assert output.parent.is_dir() and not output.exists()
            output.mkdir()
            save(output/"source_hashes.json", hashes)
            save(output/"policy.json", POLICY)
    history = FixtureHistory(raw, verify or preflight)
    features = history.build(native)
    audit = history.audit()
    frozen = load(control/"features.json")
    assert len(frozen) == len(features)
    for r, q in zip(features, frozen):
        assert r["id"] == q["id"] and r["cp_features"][:44] == q["cp_features"]
        key = r["league"], r["date"], r["season"]
        assert r["fixture_state_dependency_ids"] == history.states[key][1]
    stats = {**history.checks, "complete_refits": 0, "all_fold_target_pollution": 0,
             "feature_future_pollution": 0, "independent_scalers": 0,
             "scalar_probabilities": 0, "gradient_coordinates": 0}
    if verify or preflight:
        stats.update(audit_inputs(raw, features, audit, priced, before, hashes))
    if preflight:
        print("PREFLIGHT_PASS", stats["independent_fixture_projection_vectors"],
              len(audit["states"]), stats["full_raw_three_market_targets"], flush=True)
        return
    if verify:
        assert features == load(output/"features.json") and audit == load(output/"causal_history.json")
    else:
        save(output/"features.json", features)
        save(output/"causal_history.json", audit)
    print("fixture trend history built", len(audit["states"]), len(audit["monthly_noises"]), flush=True)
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
                    stats["gradient_coordinates"] += verify_fit(training, targets, ps, spec, info,
                                                               league not in probed)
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
                check = FixtureHistory(altered)
                changed = check.build(targets)
                for r, q in zip(targets, changed):
                    for field in ("cp_features", "cp_dependency_ids", "fixture_state_dependency_ids"):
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
                        "damped_trend_offset_control": controls[r["id"]]["arms"]["damped_trend_offset"]}
                for name, ps in results.items():
                    arms[name] = ps[j]
                    arms[name+"_market25"] = (.25*np.array(ps[j])+.75*np.array(arms["market"])).tolist()
                    arms[name+"_round94_25"] = (.25*np.array(ps[j])+.75*np.array(base)).tolist()
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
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
