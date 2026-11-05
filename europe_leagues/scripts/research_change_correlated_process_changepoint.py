"""协方差感知的因果过程变点，全队列联赛独立逐日研究。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import gammaln, logsumexp, multigammaln
from scipy.stats import multivariate_t, t
from scripts.research_change_causal_process_changepoint import ProcessHistory
from scripts.research_change_causal_opponent_changepoint import age_days, audit_inputs
from scripts.research_change_team_changepoint import M0, H, fit, verify_fit
from scripts.research_change_three_seasons import load, save
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_direction import summarize

D, NU0 = 4, 9.
SPECS = {"correlated_cp_native": ["cp", False, .03],
         "correlated_cp_offset": ["cp", True, .3],
         "correlated_joint_offset": ["joint", True, .3]}
POLICY = {
    "schema": "causal_correlated_process_changepoint_v1",
    "league_independent": True, "same_beijing_day_exclusive": True,
    "full_target_denominator": 258, "raw_pool": 3908, "native_pool": 3686,
    "priced_pool": 1433, "old_gap_days": 2, "current_gap_days": 1,
    "process_columns": [0, 1, 4, 5],
    "opponent_state": "unchanged_round104_frozen_before_each_historical_fixture",
    "opponent_window_days": 365, "opponent_half_life_days": 60,
    "opponent_prior_games": 6, "opponent_iterations": 24,
    "opponent_damping": .5, "opponent_bounds": [.4, 2.5], "venue_priors": [1.4, 6.],
    "cp_window_days": 365, "cp_max_observations": 24, "cp_hazard": H,
    "cp_prior": {"family": "normal_inverse_wishart", "mean": M0.tolist(),
                 "kappa": 1., "nu": NU0, "psi": np.eye(D).tolist()},
    "prior_channel_marginals": {"predictive_df": 6., "scale_squared": 1/3, "variance": .5},
    "feature_dimension": 38, "joint_dimension": 136, "specs": SPECS,
    "old_weight": .25, "offset_bound": .6, "intercept_l2": .1,
    "fixed_blends": [.25], "selection": "none", "untouched_holdout": False,
    "production_activation": False, "scope": "previously_inspected_postmatch_research",
}


def update(mean, kappa, nu, psi, value):
    difference = value-mean
    newk = kappa+1
    scatter = difference[:, :, None]*difference[:, None, :]
    return ((kappa[:, None]*mean+value)/newk[:, None], newk, nu+1,
            psi+(kappa/newk)[:, None, None]*scatter)


def logpredict(value, mean, kappa, nu, psi):
    df = nu-D+1
    scale = psi*((kappa+1)/(kappa*df))[:, None, None]
    sign, logdet = np.linalg.slogdet(scale)
    assert (sign > 0).all()
    delta = value-mean
    solved = np.linalg.solve(scale, delta[:, :, None])[:, :, 0]
    mahal = np.sum(delta*solved, axis=1)
    return (gammaln((df+D)/2)-gammaln(df/2)-D/2*np.log(df*np.pi)
            -.5*logdet-(df+D)/2*np.log1p(mahal/df))


def moments(prob, mean, kappa, nu, psi):
    level = prob@mean
    variances = np.diagonal(psi, axis1=1, axis2=2)*((kappa+1)/(kappa*(nu-D-1)))[:, None]
    variance = prob@(variances+mean*mean)-level*level
    return level, np.sqrt(np.maximum(variance, 1e-12))


def make_vector(vs, probability, level, std, innovation):
    lengths = np.arange(1, len(vs)+1)
    vector = np.r_[level, level-vs.mean(axis=0), std, innovation,
        probability@lengths/24, probability[lengths <= 3].sum(),
        -sum(p*np.log(max(p, 1e-300)) for p in probability)/np.log(max(2, len(vs)))]
    assert vector.shape == (19,) and np.isfinite(vector).all()
    return vector


def posterior(vs):
    assert vs.shape[1] == D and 1 <= len(vs) <= 24
    mean, kappa, nu, psi = M0[None].copy(), np.ones(1), np.full(1, NU0), np.eye(D)[None].copy()
    probability = np.ones(1)
    for i, value in enumerate(vs):
        level, std = moments(probability, mean, kappa, nu, psi)
        innovation = (value-level)/std
        if i:
            grown = logpredict(value, mean, kappa, nu, psi)
            reset = logpredict(value, M0[None], np.ones(1), np.full(1, NU0), np.eye(D)[None])[0]
            logs = np.r_[np.log(H)+reset, np.log(np.maximum(probability, 1e-300))+np.log1p(-H)+grown]
            probability = np.exp(logs-logsumexp(logs))
            mean = np.vstack([M0, mean])
            kappa, nu = np.r_[1., kappa], np.r_[NU0, nu]
            psi = np.concatenate([np.eye(D)[None], psi])
        mean, kappa, nu, psi = update(mean, kappa, nu, psi, value)
    level, std = moments(probability, mean, kappa, nu, psi)
    return make_vector(vs, probability, level, std, innovation), probability


def independent_posterior(vs):
    """逐段积分边际似然；不复用在线预测密度、更新或矩函数。"""
    prefix = [0.]
    previous_mean, previous_std = M0.copy(), np.sqrt(np.full(D, .5))
    for end in range(1, len(vs)+1):
        logs, means, variances = [], [], []
        for start in range(end):
            segment = vs[start:end]
            count = len(segment)
            average = np.mean(segment, axis=0)
            centered = segment-average
            scatter = centered.T@centered
            shift = average-M0
            psi = np.eye(D)+scatter+count/(1+count)*np.outer(shift, shift)
            sign, determinant = np.linalg.slogdet(psi)
            assert sign > 0
            kappa, nu = 1+count, NU0+count
            marginal = (-count*D/2*np.log(np.pi)-D/2*np.log(kappa)
                -nu/2*determinant+multigammaln(nu/2, D)-multigammaln(NU0/2, D))
            logs.append(prefix[start]+(np.log(H) if start else 0.)+
                        (count-1)*np.log1p(-H)+marginal)
            means.append((M0+sum(segment))/kappa)
            variances.append(np.diag(psi)*(kappa+1)/(kappa*(nu-D-1)))
        prefix.append(float(logsumexp(logs)))
        probability = np.exp(np.array(logs)-prefix[-1])[::-1]
        means, variances = np.array(means)[::-1], np.array(variances)[::-1]
        level = sum(p*m for p, m in zip(probability, means))
        std = np.sqrt(np.maximum(sum(p*(v+m*m) for p, v, m in
                                    zip(probability, variances, means))-level*level, 1e-12))
        innovation = (vs[end-1]-previous_mean)/previous_std
        previous_mean, previous_std = level, std
    return make_vector(vs, probability, level, std, innovation), probability


def verify_prior(values):
    for value in values:
        actual = logpredict(value, M0[None], np.ones(1), np.full(1, NU0), np.eye(D)[None])[0]
        expected = multivariate_t.logpdf(value, loc=M0, shape=np.eye(D)/3, df=6)
        assert abs(actual-expected) < 1e-12
        for v, mean in zip(value, M0):
            scalar = (gammaln(3.5)-gammaln(3.)-.5*np.log(2*np.pi)
                      -3.5*np.log1p((v-mean)**2/2))
            assert abs(scalar-t.logpdf(v, df=6, loc=mean, scale=np.sqrt(1/3))) < 1e-12
    return len(values)*5


class CorrelatedHistory(ProcessHistory):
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
                values = np.array([self.observation(q, s)[0] for q, s in tail])
                vector, probability = posterior(values)
                if self.verify:
                    other, pi = independent_posterior(values)
                    np.testing.assert_allclose(vector, other, atol=1e-9, rtol=0)
                    np.testing.assert_allclose(probability, pi, atol=1e-9, rtol=0)
                    self.checks["independent_segment_posteriors"] += 1
                vectors.append(vector)
                dependencies.append([q["id"] for q, _ in tail])
            out.append({**r, "cp_features": np.r_[vectors[0]-vectors[1],
                (vectors[0]+vectors[1])/2].tolist(), "cp_dependency_ids": dependencies})
        return out


def execute(workspace, output, verify, receipt):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    control = workspace/"change_direction_round104_2026-10-31"
    native, raw, before = load(source/"features.json"), load(source/"raw.json"), load(incumbent/"predictions.json")
    prices, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {r["id"]: r for r in prices}
    controls = {r["id"]: r for r in load(control/"predictions.json")}
    paths = {str(Path(__file__)), str(source/"raw.json"), str(source/"features.json"),
        str(priced/"features.json"), str(incumbent/"predictions.json"), str(control/"predictions.json"),
        str(workspace/"change_direction_round105_preregistration_2026-11-01.md")}
    for parent in (source, priced, incumbent, control):
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
            paths.add(p)
    for number in (66, 39, 94, 101, 103, 104):
        p = workspace/f"change_direction_round{number}_verification_2026-10-31.json"
        assert load(p)["status"] == "PASS"
        paths.add(str(p))
    for suffix in ("original_units", "metrics", "day_risk_audit"):
        p = workspace/f"change_direction_round104_{suffix}_2026-10-31.json"
        assert load(p)["status"].startswith("PASS")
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
    history = CorrelatedHistory(raw, verify)
    features = history.build(native)
    audit = history.audit()
    if verify:
        assert features == load(output/"features.json") and audit == load(output/"causal_history.json")
    else:
        save(output/"features.json", features)
        save(output/"causal_history.json", audit)
    print("correlated history built", len(audit["states"]), len(audit["observations"]), flush=True)
    fi = {r["id"]: r for r in features}
    for key in pri:
        fi[key] = {**fi[key], "market_probability": pri[key]["market_probability"]}
    stats = {**history.checks, "complete_refits": 0, "all_fold_target_pollution": 0,
        "feature_future_pollution": 0, "independent_scalers": 0, "scalar_probabilities": 0,
        "gradient_coordinates": 0}
    if verify:
        stats.update(audit_inputs(raw, features, audit, priced, before, hashes))
        stats["scipy_prior_density_checks"] = verify_prior(
            [v[0] for v in list(history.observations.values())[:32]])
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
                check = CorrelatedHistory(altered)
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
                    "round94_best": base, "independent_process_cp_offset":
                    controls[r["id"]]["arms"]["process_cp_offset"]}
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
        for name, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(name+".json"), value)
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
