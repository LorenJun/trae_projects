"""第111轮：进球与非点球xG双过程，冻结四周因果趋势。"""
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
from scripts.research_change_causal_opponent_changepoint import (
    age_days, tensor_state, scalar_state, audit_inputs)
from scripts.research_change_team_changepoint import M0, fit, verify_fit
from scripts.research_change_three_seasons import load, save
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_direction import summarize

SPECS = {"outcome_trend_native": ["cp", False, .03],
         "outcome_trend_offset": ["cp", True, .3],
         "outcome_trend_joint_offset": ["joint", True, .3]}
POLICY = {**BASE_POLICY, "schema": "causal_goal_npxg_damped_trend_v1",
          "channels": ["goals_for", "goals_against", "npxg_for", "npxg_against"],
          "process_columns": ["goals", 0], "venue_priors": [1.4, 1.4],
          "feature_dimension": 44, "joint_dimension": 142, "specs": SPECS,
          "goal_observation": "log1p_gaussian_approximation_not_poisson_intensity",
          "score_period": "provider_unspecified"}


class OutcomeHistory(DampedHistory):
    def __init__(self, raw, verify=False):
        super().__init__(raw, verify)
        for q in raw:
            assert len(q["goals"]) == 2
            assert all(float(g).is_integer() and g >= 0 for g in q["goals"])
        self.checks["validated_goal_records"] = len(raw)

    def state(self, q):
        key = q["league"], q["date"], q["season"]
        if key not in self.states:
            gap = 1 if q["season"] == "2026" else 2
            past = [p for p in self.leagues[q["league"]]
                    if gap <= age_days(q["date"], p["date"]) <= 365]
            bases, attacks, defenses = [], [], []
            for process in (0, 1):
                projected = [{**p, "xg": list(p["goals"]) if process == 0 else
                              [p["process_statistics"][s][0] for s in (0, 1)]} for p in past]
                base, attack, defense = tensor_state(projected, q["date"])
                if self.verify:
                    # Separate projection reads the raw side and source explicitly.
                    independent_rows = []
                    for p in past:
                        a = float(p["goals"][0]) if process == 0 else float(p["process_statistics"][0][0])
                        b = float(p["goals"][1]) if process == 0 else float(p["process_statistics"][1][0])
                        independent_rows.append({**p, "xg": [a, b]})
                    other = scalar_state(independent_rows, q["date"])
                    np.testing.assert_allclose(base, other[0], atol=1e-12, rtol=0)
                    for actual, expected in ((attack, other[1]), (defense, other[2])):
                        assert actual.keys() == expected.keys()
                        for team in actual:
                            assert abs(actual[team]-expected[team]) < 1e-12
                    self.checks["independent_opponent_states"] += 1
                bases.append(base)
                attacks.append(attack)
                defenses.append(defense)
            self.checks["state_dependency_leaves"] += len(past)
            self.states[key] = (np.array(bases), attacks, defenses), [p["id"] for p in past]
        return self.states[key]

    def observation(self, q, s):
        key = q["id"], s
        if key not in self.observations:
            (base, attacks, defenses), deps = self.state(q)
            opponent = q[("away_id", "home_id")[s]]
            expected = [base[k, s]*defenses[k].get(opponent, 1.) if direction == 0
                        else base[k, 1-s]*attacks[k].get(opponent, 1.)
                        for k in (0, 1) for direction in (0, 1)]
            values = [q["goals"][s], q["goals"][1-s],
                      q["process_statistics"][s][0], q["process_statistics"][s][1]]
            result = np.log1p(values)-np.log1p(expected)+M0
            if self.verify:
                scalar = []
                for channel in range(4):
                    process, direction = divmod(channel, 2)
                    side = s if direction == 0 else 1-s
                    actual = float(q["goals"][side]) if process == 0 else float(q["process_statistics"][side][0])
                    factor = defenses[process].get(opponent, 1.) if direction == 0 else attacks[process].get(opponent, 1.)
                    exp = float(base[process][side])*factor
                    scalar.append(math.log1p(actual)-math.log1p(exp)+math.log(2.))
                np.testing.assert_allclose(result, scalar, atol=1e-12, rtol=0)
                self.checks["independent_residual_vectors"] += 1
            self.observations[key] = result, deps
        return self.observations[key]


def execute(workspace, output, verify, receipt, preflight=False):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    control_paths = [workspace/f"change_direction_round{n}_2026-10-31" for n in (109, 110)]
    native, raw, before = load(source/"features.json"), load(source/"raw.json"), load(incumbent/"predictions.json")
    prices, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {r["id"]: r for r in prices}
    controls = [{r["id"]: r for r in load(p/"predictions.json")} for p in control_paths]
    paths = {str(Path(__file__)), str(source/"raw.json"), str(source/"features.json"),
             str(priced/"features.json"), str(incumbent/"predictions.json"),
             str(workspace/"change_direction_round111_preregistration_2026-11-01.md")}
    for parent in (source, priced, incumbent, *control_paths):
        paths.add(str(parent/"source_hashes.json"))
        if parent in control_paths:
            paths.update((str(parent/"predictions.json"), str(parent/"features.json")))
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
            paths.add(p)
    for number in (109, 110):
        for suffix in ("verification", "metrics", "day_risk_audit"):
            p = workspace/f"change_direction_round{number}_{suffix}_2026-10-31.json"
            assert load(p)["status"].startswith("PASS")
            paths.add(str(p))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    assert (len(native), len(raw), len(pri), len(before)) == (3686, 3908, 1433, 258)
    if not preflight:
        if verify:
            assert not receipt.exists() and hashes == load(output/"source_hashes.json")
            assert POLICY == load(output/"policy.json")
        else:
            gate = load(workspace/"change_direction_round111_preflight_2026-10-31.json")
            assert gate["status"] == "PASS_PREFLIGHT" and gate["source_hashes"] == hashes
            assert output.parent.is_dir() and not output.exists()
            output.mkdir()
            save(output/"source_hashes.json", hashes)
            save(output/"policy.json", POLICY)
    history = OutcomeHistory(raw, verify or preflight)
    features = history.build(native)
    audit = history.audit()
    assert len(features) == 3686 and all(len(r["cp_features"]) == 44 for r in features)
    stats = {**history.checks, "complete_refits": 0, "all_fold_target_pollution": 0,
             "feature_future_pollution": 0, "independent_scalers": 0,
             "scalar_probabilities": 0, "gradient_coordinates": 0}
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
    print("outcome trend history built", len(audit["states"]), len(audit["monthly_noises"]), flush=True)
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
                check = OutcomeHistory(altered)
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
                        "damped_trend_offset_control": controls[0][r["id"]]["arms"]["damped_trend_offset"],
                        "fixture_trend_offset_control": controls[1][r["id"]]["arms"]["fixture_trend_offset"]}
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
