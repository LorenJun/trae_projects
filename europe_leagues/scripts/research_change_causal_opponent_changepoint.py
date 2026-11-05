"""逐场冻结赛前对手校正残差，再作联赛独立攻防变点研究。"""
import argparse
import copy
from collections import defaultdict
from datetime import date
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_direction import summarize
from scripts.research_change_team_changepoint import (
    M0, posterior, independent_posterior, fit, verify_fit)
from scripts.research_change_market_residual import snapshot_index
from domain.direction_market_cohort import reparse_asian
from domain.market_quality import assess_full_real_market

SPECS = {
    "causal_cp_native": ["cp", False, .03],
    "causal_cp_offset": ["cp", True, .3],
    "causal_joint_offset": ["joint", True, .3],
}
POLICY = {
    "schema": "causal_opponent_residual_changepoint_v1",
    "league_independent": True, "same_beijing_day_exclusive": True,
    "full_target_denominator": 258, "raw_pool": 3908, "native_pool": 3686,
    "priced_pool": 1433, "old_gap_days": 2, "current_gap_days": 1,
    "opponent_state_window_days": 365, "opponent_half_life_days": 60,
    "opponent_state_prior_games": 6, "opponent_state_iterations": 24,
    "opponent_state_damping": .5, "opponent_multiplier_bounds": [.4, 2.5],
    "venue_base_prior_xg": 1.4,
    "opponent_state": "computed_before_each_historical_fixture_and_never_resmoothed",
    "residual": "log1p_observation_minus_log1p_venue_base_times_opponent_multiplier_plus_log2",
    "attack_residual_expected": "venue_base_times_opponent_defense",
    "defense_residual_expected": "opponent_venue_base_times_opponent_attack",
    "unseen_opponent_multiplier": 1.,
    "channels": ["goals_for", "goals_against", "xg_for", "xg_against"],
    "cp_window_days": 365, "cp_max_observations": 24,
    "cp_hazard": 1/8, "cp_prior": {"mean": M0.tolist(), "kappa": 1., "alpha": 3., "beta": .5},
    "feature_dimension": 38, "joint_dimension": 136, "specs": SPECS,
    "old_weight": .25, "offset_bound": .6, "intercept_l2": .1,
    "fixed_blends": [.25], "selection": "none",
    "untouched_holdout": False, "production_activation": False,
    "scope": "previously_inspected_postmatch_research",
}


def age_days(a, b):
    return (date.fromisoformat(a)-date.fromisoformat(b)).days


def scalar_state(past, day):
    """独立字典累加实现，供逐历史联赛日核对张量实现。"""
    observations = []
    for q in past:
        w = 2**(-age_days(day, q["date"])/60)
        for s in (0, 1):
            observations.append((q[("home_id", "away_id")[s]],
                q[("away_id", "home_id")[s]], s, q["xg"][s], w))
    base = [max(.3, (6*1.4+sum(v*w for _, _, s, v, w in observations if s == k))/
                (6+sum(w for _, _, s, _, w in observations if s == k))) for k in (0, 1)]
    teams = {t for t, _, _, _, _ in observations}
    attack = {t: 1. for t in teams}
    defense = dict(attack)
    prior = 6*sum(base)/2
    for _ in range(24):
        af, ad, df, dd = ({t: prior for t in teams} for _ in range(4))
        for team, opponent, side, xg, weight in observations:
            af[team] += weight*xg
            ad[team] += weight*base[side]*defense[opponent]
            df[opponent] += weight*xg
            dd[opponent] += weight*base[side]*attack[team]
        attack = {t: .5*attack[t]+.5*max(.4, min(2.5, af[t]/ad[t])) for t in teams}
        defense = {t: .5*defense[t]+.5*max(.4, min(2.5, df[t]/dd[t])) for t in teams}
    return np.array(base), attack, defense


def tensor_state(past, day):
    teams = sorted({t for q in past for t in (q["home_id"], q["away_id"])})
    index = {t: i for i, t in enumerate(teams)}
    ti, oi, sides, xgs, ws = [], [], [], [], []
    for q in past:
        w = 2**(-age_days(day, q["date"])/60)
        for s in (0, 1):
            ti.append(index[q[("home_id", "away_id")[s]]])
            oi.append(index[q[("away_id", "home_id")[s]]])
            sides.append(s)
            xgs.append(q["xg"][s])
            ws.append(w)
    ti, oi, sides = [np.array(v, dtype=int) for v in (ti, oi, sides)]
    xgs, ws = np.array(xgs), np.array(ws)
    base = np.maximum(.3, (6*1.4+np.bincount(sides, weights=ws*xgs, minlength=2))/
                      (6+np.bincount(sides, weights=ws, minlength=2)))
    attack, defense = np.ones(len(teams)), np.ones(len(teams))
    prior = 6*sum(base)/2
    af = prior+np.bincount(ti, weights=ws*xgs, minlength=len(teams))
    df = prior+np.bincount(oi, weights=ws*xgs, minlength=len(teams))
    for _ in range(24):
        ad = prior+np.bincount(ti, weights=ws*base[sides]*defense[oi], minlength=len(teams))
        dd = prior+np.bincount(oi, weights=ws*base[sides]*attack[ti], minlength=len(teams))
        attack = .5*attack+.5*np.clip(af/ad, .4, 2.5)
        defense = .5*defense+.5*np.clip(df/dd, .4, 2.5)
    return base, dict(zip(teams, attack)), dict(zip(teams, defense))


class CausalHistory:
    def __init__(self, raw, verify=False):
        self.raw = raw
        self.leagues = defaultdict(list)
        self.teams = defaultdict(list)
        for q in sorted(raw, key=lambda r: (r["date"], r["id"])):
            self.leagues[q["league"]].append(q)
            for s, team in enumerate((q["home_id"], q["away_id"])):
                self.teams[q["league"], team].append((q, s))
        self.states, self.observations = {}, {}
        self.verify = verify
        self.checks = {"independent_opponent_states": 0, "independent_segment_posteriors": 0,
                       "independent_residual_vectors": 0, "state_dependency_leaves": 0}

    def state(self, q):
        key = q["league"], q["date"], q["season"]
        if key not in self.states:
            gap = 1 if q["season"] == "2026" else 2
            past = [p for p in self.leagues[q["league"]]
                    if gap <= age_days(q["date"], p["date"]) <= 365]
            value = tensor_state(past, q["date"])
            if self.verify:
                other = scalar_state(past, q["date"])
                np.testing.assert_allclose(value[0], other[0], atol=1e-12, rtol=0)
                for j in (1, 2):
                    assert value[j].keys() == other[j].keys()
                    for t in value[j]:
                        assert abs(value[j][t]-other[j][t]) < 1e-12
                self.checks["independent_opponent_states"] += 1
            self.checks["state_dependency_leaves"] += len(past)
            self.states[key] = value, [p["id"] for p in past]
        return self.states[key]

    def observation(self, q, s):
        key = q["id"], s
        if key not in self.observations:
            (base, attack, defense), deps = self.state(q)
            opponent = q[("away_id", "home_id")[s]]
            expected = [base[s]*defense.get(opponent, 1.),
                        base[1-s]*attack.get(opponent, 1.)]
            actual = [q["goals"][s], q["goals"][1-s], q["xg"][s], q["xg"][1-s]]
            result = np.log1p(actual)-np.log1p(expected*2)+M0
            if self.verify:
                import math
                other = [math.log1p(v)-math.log1p(expected[i % 2])+math.log(2.)
                         for i, v in enumerate(actual)]
                np.testing.assert_allclose(result, other, atol=1e-12, rtol=0)
                self.checks["independent_residual_vectors"] += 1
            self.observations[key] = result, deps
        return self.observations[key]

    def build(self, rows):
        out = []
        for r in rows:
            gap = 1 if r["season"] == "2026" else 2
            vectors, dependencies = [], []
            for team in (r["home_id"], r["away_id"]):
                assert team.isdigit()
                tail = [(q, s) for q, s in self.teams[r["league"], team]
                        if gap <= age_days(r["date"], q["date"]) <= 365][-24:]
                assert tail
                vs = np.array([self.observation(q, s)[0] for q, s in tail])
                vector, prob = posterior(vs)
                if self.verify:
                    vi, pi = independent_posterior(vs)
                    np.testing.assert_allclose(vi, vector, atol=1e-9, rtol=0)
                    np.testing.assert_allclose(pi, prob, atol=1e-9, rtol=0)
                    self.checks["independent_segment_posteriors"] += 1
                vectors.append(vector)
                dependencies.append([q["id"] for q, _ in tail])
            out.append({**r, "cp_features": np.r_[vectors[0]-vectors[1],
                        (vectors[0]+vectors[1])/2].tolist(), "cp_dependency_ids": dependencies})
        return out

    def audit(self):
        return {
            "states": [{"league": key[0], "date": key[1], "season": key[2],
                        "base": value[0][0].tolist(), "attack": value[0][1],
                        "defense": value[0][2], "dependency_ids": value[1]}
                       for key, value in sorted(self.states.items())],
            "observations": [{"id": key[0], "side": key[1], "residual": value[0].tolist()}
                             for key, value in sorted(self.observations.items())]}


def audit_inputs(raw, features, audit, priced, before, hashes):
    """另按记录枚举依赖，并从冻结原文重新通过全部目标三盘。"""
    dependency_count = 0
    for state in audit["states"]:
        gap = 1 if state["season"] == "2026" else 2
        expected = sorted([q for q in raw if q["league"] == state["league"]
                          and gap <= age_days(state["date"], q["date"]) <= 365],
                          key=lambda q: (q["date"], q["id"]))
        assert state["dependency_ids"] == [q["id"] for q in expected]
        dependency_count += len(expected)
    for r in features:
        gap = 1 if r["season"] == "2026" else 2
        for side, team in enumerate((r["home_id"], r["away_id"])):
            expected = sorted([q for q in raw if q["league"] == r["league"]
                              and team in (q["home_id"], q["away_id"])
                              and gap <= age_days(r["date"], q["date"]) <= 365],
                              key=lambda q: (q["date"], q["id"]))[-24:]
            assert r["cp_dependency_ids"][side] == [q["id"] for q in expected]
    archives = [Path(p) for p in hashes if p.endswith(".gz")]
    assert len(archives) == 1
    snapshots = snapshot_index(archives[0])
    pri = {r["id"]: r for r in load(priced/"features.json")}
    gates = []
    for r in before:
        evidence = pri[r["id"]]["market_evidence"]
        if "path" in evidence:
            p = Path(evidence["path"])
            assert hashlib.sha256(p.read_bytes()).hexdigest() == evidence["sha256"]
            snapshot = load(p)
        else:
            snapshot = snapshots[evidence["canonical_snapshot_sha256"]]
        gate = assess_full_real_market(reparse_asian(snapshot)[0])
        assert gate["passed"], (r["id"], gate)
        inv = np.array([1/float(snapshot["欧赔"]["final"][k]) for k in ("home", "draw", "away")])
        np.testing.assert_allclose(inv/inv.sum(), r["arms"]["market"], atol=1e-10, rtol=0)
        assert snapshot.get("match_id") and snapshot.get("captured_at")
        gates.append({"id": r["id"], "match_id": snapshot["match_id"],
                      "captured_at": snapshot["captured_at"], "gate": gate})
    assert len(gates) == 258
    return {"independent_nested_dependency_leaves": dependency_count,
            "independent_team_windows": 2*len(features),
            "full_raw_three_market_targets": len(gates), "target_gates": gates}


def execute(workspace, output, verify, receipt):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    control = workspace/"change_direction_round101_2026-10-31"
    native, raw, before = load(source/"features.json"), load(source/"raw.json"), load(incumbent/"predictions.json")
    priced_rows, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {r["id"]: r for r in priced_rows}
    controls = {r["id"]: r for r in load(control/"predictions.json")}
    paths = {str(Path(__file__)), str(source/"raw.json"), str(source/"features.json"),
             str(priced/"features.json"), str(incumbent/"predictions.json"),
             str(control/"predictions.json"), str(ROOT/"scripts/research_change_team_changepoint.py")}
    for parent in (source, priced, incumbent, control):
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
            paths.add(p)
    for number in (66, 39, 94, 101):
        p = workspace/f"change_direction_round{number}_verification_2026-10-31.json"
        assert load(p)["status"] == "PASS"
        paths.add(str(p))
    input_audit = workspace/"change_direction_round101_input_audit_2026-10-31.json"
    assert load(input_audit)["status"] == "PASS"
    paths.add(str(input_audit))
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
    history = CausalHistory(raw, verify)
    features = history.build(native)
    audit = history.audit()
    if verify:
        assert features == load(output/"features.json")
        assert audit == load(output/"causal_history.json")
    else:
        save(output/"features.json", features)
        save(output/"causal_history.json", audit)
    print("causal history built", len(audit["states"]), len(audit["observations"]), flush=True)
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
                check = CausalHistory(altered)
                changed = check.build(targets)
                for r, q in zip(targets, changed):
                    assert r["cp_features"] == q["cp_features"]
                    assert r["cp_dependency_ids"] == q["cp_dependency_ids"]
                # Nested opponent states are checked as well as the final vector.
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
                        "raw_cp_offset": controls[r["id"]]["arms"]["cp_offset"]}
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
            "input_three_market_receipt": str(input_audit), "untouched_holdout": False,
            "production_activation": False})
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
    a = parser.parse_args()
    execute(a.workspace.resolve(), a.output.resolve(), a.verify,
            a.receipt.resolve() if a.receipt else None)
