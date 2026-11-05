"""逐历史时点冻结非点球xG及纵深对手状态与过程变点。"""
import argparse
import copy
import hashlib
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_direction import summarize
from scripts.research_change_team_changepoint import M0, fit, verify_fit
from scripts.research_change_causal_opponent_changepoint import (
    CausalHistory, age_days, tensor_state, scalar_state, audit_inputs)

SPECS = {
    "process_cp_native": ["cp", False, .03],
    "process_cp_offset": ["cp", True, .3],
    "process_joint_offset": ["joint", True, .3],
}
POLICY = {
    "schema": "causal_process_opponent_changepoint_v1",
    "league_independent": True, "same_beijing_day_exclusive": True,
    "full_target_denominator": 258, "raw_pool": 3908, "native_pool": 3686,
    "priced_pool": 1433, "old_gap_days": 2, "current_gap_days": 1,
    "opponent_window_days": 365, "opponent_half_life_days": 60,
    "opponent_prior_games": 6, "opponent_iterations": 24,
    "opponent_damping": .5, "opponent_bounds": [.4, 2.5],
    "venue_priors": [1.4, 6.], "process_columns": [0, 1, 4, 5],
    "channels": ["npxg_for", "npxg_against", "deep_for", "deep_against"],
    "state": "frozen_before_each_historical_fixture_never_resmoothed",
    "residual": "log1p_actual_minus_log1p_expected_in_original_units_plus_log2",
    "cp_window_days": 365, "cp_max_observations": 24, "cp_hazard": 1/8,
    "cp_prior": {"mean": M0.tolist(), "kappa": 1., "alpha": 3., "beta": .5},
    "feature_dimension": 38, "joint_dimension": 136, "specs": SPECS,
    "old_weight": .25, "offset_bound": .6, "intercept_l2": .1,
    "fixed_blends": [.25], "selection": "none", "untouched_holdout": False,
    "production_activation": False, "scope": "previously_inspected_postmatch_research",
}


class ProcessHistory(CausalHistory):
    def __init__(self, raw, verify=False):
        super().__init__(raw, verify)
        for q in raw:
            p = np.array(q["process_statistics"])
            assert p.shape == (2, 8) and np.isfinite(p).all()
            assert np.all(p[:, [0, 1, 4, 5]] >= 0)
            np.testing.assert_array_equal(p[0, [0, 1, 4, 5]], p[1, [1, 0, 5, 4]])
        self.checks["validated_process_records"] = len(raw)

    def state(self, q):
        key = q["league"], q["date"], q["season"]
        if key not in self.states:
            gap = 1 if q["season"] == "2026" else 2
            past = [p for p in self.leagues[q["league"]]
                    if gap <= age_days(q["date"], p["date"]) <= 365]
            bases, attacks, defenses = [], [], []
            for column, prior in ((0, 1.4), (4, 6.)):
                scale = 1.4/prior
                projected = [{**p, "xg": [p["process_statistics"][s][column]*scale
                                         for s in (0, 1)]} for p in past]
                base, attack, defense = tensor_state(projected, q["date"])
                if self.verify:
                    other = scalar_state(projected, q["date"])
                    np.testing.assert_allclose(base, other[0], atol=1e-12, rtol=0)
                    for actual, expected in ((attack, other[1]), (defense, other[2])):
                        assert actual.keys() == expected.keys()
                        for team in actual:
                            assert abs(actual[team]-expected[team]) < 1e-12
                    self.checks["independent_opponent_states"] += 1
                bases.append(base/scale)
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
            actual = q["process_statistics"][s]
            expected = [base[k, s]*defenses[k].get(opponent, 1.) if side == 0
                        else base[k, 1-s]*attacks[k].get(opponent, 1.)
                        for k in (0, 1) for side in (0, 1)]
            values = [actual[c] for c in (0, 1, 4, 5)]
            result = np.log1p(values)-np.log1p(expected)+M0
            if self.verify:
                scalar = [math.log1p(v)-math.log1p(e)+math.log(2.)
                          for v, e in zip(values, expected)]
                np.testing.assert_allclose(result, scalar, atol=1e-12, rtol=0)
                self.checks["independent_residual_vectors"] += 1
            self.observations[key] = result, deps
        return self.observations[key]


def execute(workspace, output, verify, receipt):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    control = workspace/"change_direction_round103_2026-10-31"
    native, raw = load(source/"features.json"), load(source/"raw.json")
    before = load(incumbent/"predictions.json")
    priced_rows, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {r["id"]: r for r in priced_rows}
    controls = {r["id"]: r for r in load(control/"predictions.json")}
    paths = {str(Path(__file__)), str(source/"raw.json"), str(source/"features.json"),
             str(priced/"features.json"), str(incumbent/"predictions.json"),
             str(control/"predictions.json"),
             str(workspace/"change_direction_round104_preregistration_2026-11-01.md")}
    for parent in (source, priced, incumbent, control):
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
            paths.add(p)
    for number in (66, 39, 94, 101, 103):
        p = workspace/f"change_direction_round{number}_verification_2026-10-31.json"
        assert load(p)["status"] == "PASS"
        paths.add(str(p))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    assert (len(native), len(raw), len(pri), len(before)) == (3686, 3908, 1433, 258)
    if verify:
        assert not receipt.exists() and hashes == load(output/"source_hashes.json")
        assert POLICY == load(output/"policy.json")
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"source_hashes.json", hashes)
        save(output/"policy.json", POLICY)
    history = ProcessHistory(raw, verify)
    features = history.build(native)
    audit = history.audit()
    if verify:
        assert features == load(output/"features.json")
        assert audit == load(output/"causal_history.json")
    else:
        save(output/"features.json", features)
        save(output/"causal_history.json", audit)
    print("process history built", len(audit["states"]), len(audit["observations"]), flush=True)
    fi = {r["id"]: r for r in features}
    for key in pri:
        fi[key] = {**fi[key], "market_probability": pri[key]["market_probability"]}
    stats = {**history.checks, "complete_refits": 0, "all_fold_target_pollution": 0,
             "feature_future_pollution": 0, "independent_scalers": 0,
             "scalar_probabilities": 0, "gradient_coordinates": 0}
    if verify:
        stats.update(audit_inputs(raw, features, audit, priced, before, hashes))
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
                check = ProcessHistory(altered)
                changed = check.build(targets)
                for r, q in zip(targets, changed):
                    assert r["cp_features"] == q["cp_features"]
                    assert r["cp_dependency_ids"] == q["cp_dependency_ids"]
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
                        "causal_xg_cp_offset": controls[r["id"]]["arms"]["causal_cp_offset"]}
                for name, ps in results.items():
                    arms[name] = ps[j]
                    arms[name+"_market25"] = (.25*np.array(ps[j])+.75*np.array(arms["market"])).tolist()
                    arms[name+"_round94_25"] = (.25*np.array(ps[j])+.75*np.array(base)).tolist()
                rows.append({**{k: r[k] for k in
                            ("id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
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
        for n, v in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(n+".json"), v)
    print("PASS" if verify else [(k, v["hits"]) for k, v in summary["overall"].items()], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve(), args.verify,
            args.receipt.resolve() if args.receipt else None)
