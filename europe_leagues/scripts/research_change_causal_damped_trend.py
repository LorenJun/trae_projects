"""固定四周斜率半衰期、联赛月初冻结Q/R；完整因果研究。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.optimize import minimize
from scripts.research_change_causal_learned_trend import POLICY as PREVIOUS_POLICY
from scripts.research_change_causal_process_changepoint import ProcessHistory
from scripts.research_change_causal_opponent_changepoint import age_days, audit_inputs
from scripts.research_change_team_changepoint import M0, fit, verify_fit
from scripts.research_change_three_seasons import load, save
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_direction import summarize
from scripts.research_change_causal_linear_trend import PLEVEL, PSLOPE

RATE = np.log(2.)/4
NODES, WEIGHTS = np.polynomial.legendre.leggauss(64)
SPECS = {"damped_trend_native": ["cp", False, .03],
         "damped_trend_offset": ["cp", True, .3],
         "damped_trend_joint_offset": ["joint", True, .3]}
POLICY = {**PREVIOUS_POLICY, "schema": "causal_month_frozen_integrated_ou_trend_v1",
          "slope_half_life_weeks": 4., "slope_decay_rate": RATE,
          "level_pullback": False, "specs": SPECS,
          "kernel_verification": "closed_form_vs_64_node_direct_driving_integrals"}


def integral(t):
    return -np.expm1(-RATE*np.asarray(t))/RATE


def transition(dt):
    assert dt >= 0
    z = RATE*dt
    e, f = np.exp(-z), integral(dt)
    # The expansion avoids cancellation in the integrated driving variance.
    n00 = (z**3/3-z**4/4+7*z**5/60-z**6/24+31*z**7/2520)/RATE**3 if z < .01 else (
        dt-2*f+integral(2*dt)/2)/RATE**2
    return np.array([[1., f], [0., e]]), np.array([
        [n00, f*f/2], [f*f/2, integral(2*dt)/2]])


def kernels(a, b, quadrature=False):
    a, b = np.broadcast_arrays(np.asarray(a), np.asarray(b))
    m = np.minimum(a, b)
    if quadrature:
        u = m[..., None]*(NODES+1)/2
        w = m[..., None]*WEIGHTS/2
        noise = np.sum(w*integral(a[..., None]-u)*integral(b[..., None]-u), axis=-1)
    else:
        ea, eb = np.exp(-RATE*(a-m)), np.exp(-RATE*(b-m))
        noise = (m-(ea+eb)*integral(m)+ea*eb*integral(2*m)/2)/RATE**2
    return PLEVEL+PSLOPE*integral(a)*integral(b), noise


def slope_kernel(target, times, quadrature=False):
    m = np.minimum(target, times)
    if quadrature:
        u, w = m[:, None]*(NODES+1)/2, m[:, None]*WEIGHTS/2
        noise = np.sum(w*np.exp(-RATE*(target-u))*integral(times[:, None]-u), axis=1)
    else:
        noise = (np.exp(-RATE*(target-m))*integral(m)-
            np.exp(-RATE*(target+times-2*m))*integral(2*m)/2)/RATE
    return PSLOPE*np.exp(-RATE*target)*integral(times), noise


def objective(theta, sequences):
    q, r = np.exp(theta)
    penalty = theta-np.log(POLICY["prior_qr"])
    value, gradient = 4*np.dot(penalty, penalty), 8*penalty
    for times, values in sequences:
        base, noise = kernels(times[:, None], times[None, :])
        identity = np.eye(len(times))
        covariance = base+q*noise+r*identity
        factor = cho_factor(covariance, lower=True)
        centered = values-M0[0]
        coeff = cho_solve(factor, centered)
        inverse = cho_solve(factor, identity)
        value += .5*(values.size*np.log(2*np.pi)+
            4*np.log(np.diag(factor[0])).sum()+np.sum(centered*coeff))
        derivative = 2*inverse-coeff@coeff.T
        gradient += [.5*np.sum(derivative*(q*noise)), .5*r*np.trace(derivative)]
    return float(value), gradient


def recursive(values, times, target, qs, rs):
    mean = np.vstack([M0, np.zeros(4)])
    covariance = np.repeat(np.diag([PLEVEL, PSLOPE])[None, :, :], 4, axis=0)
    previous = 0.
    for value, time in zip(values, times):
        trans, noise = transition(time-previous)
        mean = trans@mean
        covariance = trans@covariance@trans.T+qs[:, None, None]*noise
        variance = covariance[:, 0, 0]+rs
        innovation = (value-mean[0])/np.sqrt(variance)
        gain = covariance[:, :, 0]/variance[:, None]
        mean += gain.T*(value-mean[0])
        covariance -= gain[:, :, None]*covariance[:, None, 0, :]
        covariance = (covariance+covariance.transpose(0, 2, 1))/2
        assert np.linalg.eigvalsh(covariance).min() > 0
        previous = time
    trans, noise = transition(target-previous)
    mean = trans@mean
    covariance = trans@covariance@trans.T+qs[:, None, None]*noise
    return np.r_[mean[0], mean[0]-values.mean(axis=0), mean[1],
        np.sqrt(covariance[:, 0, 0]+rs), innovation,
        (target-times[-1])*7/60, len(values)/24]


def independent(values, times, target, qs, rs):
    # Direct driving-function quadrature is independent of analytic transition.
    base, noise = kernels(times[:, None], times[None, :], True)
    closed = kernels(times[:, None], times[None, :])
    np.testing.assert_allclose(base, closed[0], atol=1e-10, rtol=0)
    np.testing.assert_allclose(noise, closed[1], atol=1e-10, rtol=0)
    cb, cn = kernels(target, times, True)
    sb, sn = slope_kernel(target, times, True)
    for actual, expected in ((cn, kernels(target, times)[1]),
                             (sn, slope_kernel(target, times)[1])):
        np.testing.assert_allclose(actual, expected, atol=1e-10, rtol=0)
    vb, vn = kernels(target, target, True)
    levels, slopes, deviations, innovations = [], [], [], []
    for c in range(4):
        q, r = qs[c], rs[c]
        covariance = base+q*noise+r*np.eye(len(times))
        cross = cb+q*cn
        coeff = np.linalg.solve(covariance, values[:, c]-M0[c])
        levels.append(M0[c]+cross@coeff)
        slopes.append((sb+q*sn)@coeff)
        deviations.append(np.sqrt(vb+q*vn+r-cross@np.linalg.solve(covariance, cross)))
        if len(times) == 1:
            pre, var = M0[c], covariance[0, 0]
        else:
            last = covariance[-1, :-1]
            pre = M0[c]+last@np.linalg.solve(covariance[:-1, :-1], values[:-1, c]-M0[c])
            var = covariance[-1, -1]-last@np.linalg.solve(covariance[:-1, :-1], last)
        innovations.append((values[-1, c]-pre)/np.sqrt(var))
    return np.r_[levels, np.array(levels)-values.mean(axis=0), slopes,
        deviations, innovations, (target-times[-1])*7/60, len(values)/24]


def innovation_likelihood(theta, sequences):
    """独立标量递推；不调用矩阵核、transition或批量objective。"""
    q, r = np.exp(theta)
    delta = theta-np.log(POLICY["prior_qr"])
    loss = 4*float(delta@delta)
    for times, values in sequences:
        for c in range(2):
            level, slope, p00, p01, p11, previous = M0[0], 0., PLEVEL, 0., PSLOPE, 0.
            for t, v in zip(times, values[:, c]):
                dt = t-previous
                u, w = dt*(NODES+1)/2, dt*WEIGHTS/2
                e = np.exp(-RATE*dt)
                f = (1-e)/RATE
                driving_level = (1-np.exp(-RATE*(dt-u)))/RATE
                driving_slope = np.exp(-RATE*(dt-u))
                n00, n01, n11 = (np.sum(w*driving_level**2),
                    np.sum(w*driving_level*driving_slope), np.sum(w*driving_slope**2))
                level += f*slope
                slope *= e
                p00, p01, p11 = (p00+2*f*p01+f*f*p11+q*n00,
                    e*(p01+f*p11)+q*n01, e*e*p11+q*n11)
                variance, residual = p00+r, v-level
                loss += .5*(np.log(2*np.pi*variance)+residual**2/variance)
                k0, k1 = p00/variance, p01/variance
                level, slope = level+k0*residual, slope+k1*residual
                p00, p01, p11 = p00-k0*p00, p01-k0*p01, p11-k1*p01
                previous = t
    return loss


class DampedHistory(ProcessHistory):
    def __init__(self, raw, verify=False):
        super().__init__(raw, verify)
        self.noises = {}
        self.checks.update(noise_gradient_coordinates=0, independent_noise_likelihoods=0,
                           noise_dependency_records=0, quadrature_gaussian_windows=0)

    def noise(self, league, month):
        key = league, month
        if key in self.noises:
            return self.noises[key]
        windows = []
        for (lg, team), entries in sorted(self.teams.items()):
            if lg != league:
                continue
            tail = [(q, s) for q, s in entries if 2 <= age_days(month, q["date"]) <= 120][-16:]
            if tail:
                times = np.array([age_days(q["date"], tail[0][0]["date"])/7 for q, _ in tail])
                values = np.array([self.observation(q, s)[0] for q, s in tail])
                windows.append((team, tail, times, values))
        n = sum(len(w[1]) for w in windows)
        parameters, diagnostics = [], []
        for columns in POLICY["groups"]:
            sequences = [(w[2], w[3][:, columns]) for w in windows]
            theta = np.log(POLICY["prior_qr"])
            if n >= 64:
                result = minimize(objective, theta, args=(sequences,), jac=True,
                    method="L-BFGS-B", bounds=np.log(POLICY["bounds"]),
                    options={"maxiter": 100, "ftol": 1e-10, "gtol": 1e-6})
                assert result.success, result.message
                theta = result.x
            loss, grad = objective(theta, sequences)
            parameters.append(np.exp(theta).tolist())
            diagnostics.append({"loss": loss, "gradient": grad.tolist(), "fallback": n < 64})
            if self.verify:
                np.testing.assert_allclose(loss, innovation_likelihood(theta, sequences),
                                           atol=1e-7, rtol=0)
                for j in range(2):
                    offset = np.eye(2)[j]*1e-5
                    numerical = (objective(theta+offset, sequences)[0]-
                                 objective(theta-offset, sequences)[0])/2e-5
                    np.testing.assert_allclose(grad[j], numerical, atol=2e-5, rtol=1e-5)
                    self.checks["noise_gradient_coordinates"] += 1
                self.checks["independent_noise_likelihoods"] += 1
        dependencies = [{"team": team, "ids": [q["id"] for q, _ in tail]}
                        for team, tail, _, _ in windows]
        if self.verify:
            for dep in dependencies:
                expected = [q["id"] for q in self.leagues[league]
                    if dep["team"] in (q["home_id"], q["away_id"]) and
                    2 <= age_days(month, q["date"]) <= 120][-16:]
                assert dep["ids"] == expected
            self.checks["noise_dependency_records"] += n
        self.noises[key] = {"league": league, "month": month, "parameters": parameters,
            "diagnostics": diagnostics, "observations": n, "dependencies": dependencies}
        print("damped noise frozen", league, month, n, parameters, flush=True)
        return self.noises[key]

    def build(self, rows):
        out = []
        for r in rows:
            month = r["date"][:7]+"-01"
            qs, rs = np.array(self.noise(r["league"], month)["parameters"]).repeat(2, axis=0).T
            gap = 1 if r["season"] == "2026" else 2
            vectors, dependencies = [], []
            for team in (r["home_id"], r["away_id"]):
                tail = [(q, s) for q, s in self.teams[r["league"], team]
                    if gap <= age_days(r["date"], q["date"]) <= 365][-24:]
                assert tail
                values = np.array([self.observation(q, s)[0] for q, s in tail])
                times = np.array([age_days(q["date"], tail[0][0]["date"])/7 for q, _ in tail])
                target = age_days(r["date"], tail[0][0]["date"])/7
                vector = recursive(values, times, target, qs, rs)
                if self.verify:
                    np.testing.assert_allclose(vector, independent(values, times, target, qs, rs),
                                               atol=1e-8, rtol=0)
                    self.checks["independent_segment_posteriors"] += 1
                    self.checks["quadrature_gaussian_windows"] += 1
                assert vector.shape == (22,) and np.isfinite(vector).all()
                vectors.append(vector)
                dependencies.append([q["id"] for q, _ in tail])
            out.append({**r, "cp_features": np.r_[vectors[0]-vectors[1],
                (vectors[0]+vectors[1])/2].tolist(), "cp_dependency_ids": dependencies,
                "noise_freeze_key": [r["league"], month]})
        return out

    def audit(self):
        return {**super().audit(), "monthly_noises": [v for _, v in sorted(self.noises.items())]}


def execute(workspace, output, verify, receipt):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    controls_paths = [workspace/f"change_direction_round{n}_2026-10-31" for n in (107, 108)]
    native, raw = load(source/"features.json"), load(source/"raw.json")
    before = load(incumbent/"predictions.json")
    prices, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {r["id"]: r for r in prices}
    controls = [{r["id"]: r for r in load(p/"predictions.json")} for p in controls_paths]
    paths = {str(Path(__file__)), str(source/"raw.json"), str(source/"features.json"),
        str(priced/"features.json"), str(incumbent/"predictions.json"),
        str(workspace/"change_direction_round109_preregistration_2026-11-01.md")}
    for parent in (source, priced, incumbent, *controls_paths):
        paths.add(str(parent/"predictions.json") if parent in controls_paths else str(parent/"source_hashes.json"))
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
            paths.add(p)
    for number in (66, 39, 94, 101, 103, 104, 105, 106, 107, 108):
        p = workspace/f"change_direction_round{number}_verification_2026-10-31.json"
        assert load(p)["status"] == "PASS"
        paths.add(str(p))
    for suffix in ("metrics", "day_risk_audit"):
        p = workspace/f"change_direction_round108_{suffix}_2026-10-31.json"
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
    history = DampedHistory(raw, verify)
    features = history.build(native)
    audit = history.audit()
    if verify:
        assert features == load(output/"features.json") and audit == load(output/"causal_history.json")
    else:
        save(output/"features.json", features)
        save(output/"causal_history.json", audit)
    print("damped trend history built", len(audit["states"]), len(audit["monthly_noises"]), flush=True)
    fi = {r["id"]: r for r in features}
    for key in pri:
        fi[key] = {**fi[key], "market_probability": pri[key]["market_probability"]}
    stats = {**history.checks, "complete_refits": 0, "all_fold_target_pollution": 0,
        "feature_future_pollution": 0, "independent_scalers": 0, "scalar_probabilities": 0,
        "gradient_coordinates": 0}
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
                check = DampedHistory(altered)
                changed = check.build(targets)
                for r, q in zip(targets, changed):
                    assert r["cp_features"] == q["cp_features"]
                    assert r["cp_dependency_ids"] == q["cp_dependency_ids"]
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
                    "fixed_linear_trend_offset": controls[0][r["id"]]["arms"]["linear_trend_offset"],
                    "learned_linear_trend_offset": controls[1][r["id"]]["arms"]["learned_trend_offset"]}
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
