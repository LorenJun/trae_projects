"""联赛独立在线攻防变点后验与完整逐日三盘研究。"""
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
from scipy.optimize import minimize
from scipy.special import gammaln, logsumexp, softmax
from sklearn.preprocessing import StandardScaler
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_group_information import prepare_inputs, weights
from scripts.research_change_direction import summarize

H = 1/8
M0 = np.full(4, np.log(2.))
SPECS = {
    "cp_native": ["cp", False, .03],
    "control_offset": ["base", True, .3],
    "cp_offset": ["cp", True, .3],
    "joint_cp_offset": ["joint", True, .3],
}
POLICY = {
    "league_independent": True, "same_beijing_day_exclusive": True,
    "native_pool": 3686, "raw_pool": 3908, "priced_pool": 1433,
    "full_target_denominator": 258, "old_gap_days": 2, "current_gap_days": 1,
    "maximum_history_days": 365, "maximum_team_observations": 24,
    "hazard": H, "prior": {"mean": M0.tolist(), "kappa": 1., "alpha": 3., "beta": .5},
    "channels": ["log1p_goals_for", "log1p_goals_against", "log1p_xg_for", "log1p_xg_against"],
    "boundary": "shared_across_four_channels",
    "change_emission": "fixed_prior_predictive_not_old_segment_predictive",
    "first_observation": "one_segment",
    "feature_dimension": 38, "base_dimension": 98, "joint_dimension": 136,
    "specs": SPECS, "old_weight": .25, "current_weight": 1.,
    "offset_bound": .6, "intercept_l2": .1,
    "fixed_blends": [.25], "selection": "none",
    "untouched_holdout": False, "production_activation": False,
    "scope": "previously_inspected_postmatch_research",
}


def update(mean, kappa, alpha, beta, v):
    newk = kappa+1.
    return ((kappa[:, None]*mean+v)/newk[:, None], newk, alpha+.5,
            beta+.5*kappa[:, None]/newk[:, None]*(v-mean)**2)


def logpredict(v, mean, kappa, alpha, beta):
    df = 2*alpha
    scale2 = beta*(kappa[:, None]+1)/(alpha[:, None]*kappa[:, None])
    z = (v-mean)**2/(df[:, None]*scale2)
    return np.sum(gammaln((df[:, None]+1)/2)-gammaln(df[:, None]/2)
                  -.5*np.log(df[:, None]*np.pi*scale2)
                  -(df[:, None]+1)/2*np.log1p(z), axis=1)


def moments(prob, mean, kappa, alpha, beta):
    level = prob@mean
    variances = beta*(kappa[:, None]+1)/(kappa[:, None]*(alpha[:, None]-1))
    variance = prob@(variances+mean*mean)-level*level
    return level, np.sqrt(np.maximum(variance, 1e-12))


def posterior(vs):
    assert 1 <= len(vs) <= 24 and vs.shape[1] == 4
    mean, kappa, alpha, beta = M0[None].copy(), np.ones(1), np.full(1, 3.), np.full((1, 4), .5)
    prob = np.ones(1)
    innovation = np.zeros(4)
    for i, v in enumerate(vs):
        level, std = moments(prob, mean, kappa, alpha, beta)
        innovation = (v-level)/std
        if i:
            lp = logpredict(v, mean, kappa, alpha, beta)
            reset = logpredict(v, M0[None], np.ones(1), np.full(1, 3.), np.full((1, 4), .5))[0]
            logs = np.r_[np.log(H)+reset, np.log(prob)+np.log1p(-H)+lp]
            prob = np.exp(logs-logsumexp(logs))
            mean = np.vstack([M0, mean])
            kappa, alpha = np.r_[1., kappa], np.r_[3., alpha]
            beta = np.vstack([np.full(4, .5), beta])
        mean, kappa, alpha, beta = update(mean, kappa, alpha, beta, v)
    level, std = moments(prob, mean, kappa, alpha, beta)
    lengths = np.arange(1, len(vs)+1)
    entropy = -float(prob@np.log(np.maximum(prob, 1e-300)))/np.log(max(2, len(prob)))
    vector = np.r_[level, level-vs.mean(axis=0), std, innovation,
                   prob@lengths/24, prob[lengths <= 3].sum(), entropy]
    assert len(vector) == 19 and np.isfinite(vector).all()
    return vector, prob


def independent_posterior(vs):
    """段边际似然前向和；不复用在线预测密度或参数更新。"""
    n = len(vs)
    totals = np.vstack([np.zeros(4), np.cumsum(vs, axis=0)])
    squares = np.vstack([np.zeros(4), np.cumsum(vs*vs, axis=0)])
    prefix = [0.]
    final_logs = None
    means, variances = [], []
    for end in range(1, n+1):
        logs = []
        for start in range(end):
            count = end-start
            sm, sq = totals[end]-totals[start], squares[end]-squares[start]
            k = 1.+count
            a = 3.+count/2
            b = .5+.5*(sq+M0*M0-(sm+M0)**2/k)
            assert min(b) > 0
            marginal = np.sum(gammaln(a)-gammaln(3.)+3.*np.log(.5)-a*np.log(b)
                              -.5*np.log(k)-count/2*np.log(2*np.pi))
            logs.append(prefix[start]+(np.log(H) if start else 0.)+
                        (count-1)*np.log1p(-H)+marginal)
            if end == n:
                means.append((sm+M0)/k)
                variances.append(b*(k+1)/(k*(a-1)))
        prefix.append(float(logsumexp(logs)))
        if end == n:
            final_logs = logs
    prob = np.exp(np.array(final_logs)-prefix[-1])[::-1]
    means, variances = np.array(means)[::-1], np.array(variances)[::-1]
    level = prob@means
    std = np.sqrt(np.maximum(prob@(variances+means**2)-level**2, 1e-12))
    if n == 1:
        premean = M0
        prestd = np.sqrt(np.full(4, .5*2/(3.-1)))
    else:
        previous, _ = independent_posterior(vs[:-1])
        premean, prestd = previous[:4], previous[8:12]
    lengths = np.arange(1, n+1)
    vector = np.r_[level, level-vs.mean(axis=0), std, (vs[-1]-premean)/prestd,
                   prob@lengths/24, prob[lengths <= 3].sum(),
                   -sum(p*np.log(max(p, 1e-300)) for p in prob)/np.log(max(2, n))]
    return vector, prob


def build(raw, rows, verify=False):
    history = defaultdict(list)
    for q in sorted(raw, key=lambda r: (r["date"], r["id"])):
        for s, team in enumerate((q["home_id"], q["away_id"])):
            history[q["league"], team].append((q, s))
    out, checks = [], 0
    for r in rows:
        cutoff = date.fromisoformat(r["date"])
        gap = 1 if r["season"] == "2026" else 2
        vectors, dependencies = [], []
        for team in (r["home_id"], r["away_id"]):
            assert team.isdigit()
            tail = [(q, s) for q, s in history[r["league"], team]
                    if gap <= (cutoff-date.fromisoformat(q["date"])).days <= 365][-24:]
            assert tail, (r["id"], team)
            vs = np.array([np.log1p([q["goals"][s], q["goals"][1-s],
                                    q["xg"][s], q["xg"][1-s]]) for q, s in tail])
            v, prob = posterior(vs)
            if verify:
                vi, pi = independent_posterior(vs)
                np.testing.assert_allclose(vi, v, atol=1e-9, rtol=0)
                np.testing.assert_allclose(pi, prob, atol=1e-9, rtol=0)
                checks += 1
            vectors.append(v)
            dependencies.append([q["id"] for q, _ in tail])
        out.append({**r, "cp_features": np.r_[vectors[0]-vectors[1],
                    (vectors[0]+vectors[1])/2].tolist(), "cp_dependency_ids": dependencies})
    return out, checks


def vector(r, kind):
    if kind == "cp":
        return r["cp_features"]
    if kind == "base":
        return design(r)
    return design(r)+r["cp_features"]


def objective(flat, x, offset, y, wn, penalty, bounded):
    beta = flat.reshape(x.shape[1], 3)
    c = x@beta
    if bounded:
        c = .6*np.tanh(c/.6)
    z = offset+c
    p = softmax(z, axis=1)
    derivative = p-np.eye(3)[y]
    if bounded:
        derivative *= 1-(c/.6)**2
    loss = wn@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
    loss += .5*np.sum(penalty[:, None]*beta**2)
    gradient = x.T@(wn[:, None]*derivative)+penalty[:, None]*beta
    return float(loss), gradient.ravel()


def infer(rows, spec, info):
    kind, bounded, _ = spec
    scaler, beta, _ = info
    t = np.c_[np.ones(len(rows)), scaler.transform([vector(r, kind) for r in rows])]
    c = t@beta
    if bounded:
        c = .6*np.tanh(c/.6)
    offset = np.log([r["market_probability"] for r in rows]) if bounded else np.zeros_like(c)
    return softmax(offset+c, axis=1).tolist()


def fit(past, targets, spec):
    kind, bounded, ridge = spec
    w = weights(past)
    scaler = StandardScaler().fit([vector(r, kind) for r in past], sample_weight=w)
    x = np.c_[np.ones(len(past)), scaler.transform([vector(r, kind) for r in past])]
    offset = np.log([r["market_probability"] for r in past]) if bounded else np.zeros((len(past), 3))
    penalty = np.r_[.1, np.full(x.shape[1]-1, ridge)]
    args = (x, offset, np.array([r["label"] for r in past]), w/w.sum(), penalty, bounded)
    result = minimize(objective, np.zeros(3*x.shape[1]), args=args, jac=True,
        method="L-BFGS-B", options={"maxiter": 600, "ftol": 1e-12, "gtol": 1e-8})
    assert result.success, result.message
    info = scaler, result.x.reshape(x.shape[1], 3), args
    return infer(targets, spec, info), info


def verify_fit(past, targets, ps, spec, info, gradients):
    kind, bounded, _ = spec
    scaler, beta, args = info
    raw = np.array([vector(r, kind) for r in past])
    wn = weights(past)/weights(past).sum()
    mean = sum(w*v for w, v in zip(wn, raw))
    variance = sum(w*(v-mean)**2 for w, v in zip(wn, raw))
    np.testing.assert_allclose(mean, scaler.mean_, atol=1e-10, rtol=0)
    np.testing.assert_allclose(variance, scaler.var_, atol=1e-10, rtol=0)
    for r, p in zip(targets, ps):
        v = np.r_[1., (np.array(vector(r, kind))-mean)/scaler.scale_]
        z = np.array([sum(a*b for a, b in zip(v, beta[:, k])) for k in range(3)])
        if bounded:
            z = np.log(r["market_probability"])+.6*np.tanh(z/.6)
        ex = np.exp(z-max(z))
        np.testing.assert_allclose(ex/ex.sum(), p, atol=1e-11, rtol=0)
    probe = np.random.default_rng(101731).normal(0., .005, beta.size)
    value, grad = objective(probe, *args)
    independent_ps = infer(past, spec, (scaler, probe.reshape(beta.shape), args))
    independent_loss = sum(-w*np.log(p[r["label"]]) for w, p, r in zip(wn, independent_ps, past))
    independent_loss += .5*np.sum(args[4][:, None]*probe.reshape(beta.shape)**2)
    assert abs(value-independent_loss) < 1e-11
    count = 0
    if gradients:
        for k in range(probe.size):
            hi, lo = probe.copy(), probe.copy()
            hi[k] += 1e-5
            lo[k] -= 1e-5
            finite = (objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5
            assert abs(finite-grad[k]) < 1e-6
            count += 1
    return count


def execute(workspace, output, verify, receipt):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    original_features = load(source/"features.json")
    raw = load(source/"raw.json")
    before = load(incumbent/"predictions.json")
    priced_rows, _ = prepare_inputs(source, priced, workspace/"change_direction_round22_2026-10-31")
    pri = {r["id"]: r for r in priced_rows}
    paths = {str(Path(__file__)), str(source/"raw.json"), str(source/"features.json"),
             str(priced/"features.json"), str(incumbent/"predictions.json"),
             str(ROOT/"scripts/research_change_group_information.py")}
    for parent in (source, priced, incumbent):
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
            paths.add(p)
    for number in (66, 39, 94):
        p = workspace/f"change_direction_round{number}_verification_2026-10-31.json"
        assert load(p)["status"] == "PASS"
        paths.add(str(p))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    assert len(original_features) == 3686 and len(raw) == 3908 and len(pri) == 1433 and len(before) == 258
    if verify:
        assert not receipt.exists() and hashes == load(output/"source_hashes.json")
        assert POLICY == load(output/"policy.json")
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"source_hashes.json", hashes)
        save(output/"policy.json", POLICY)
    features, cpchecks = build(raw, original_features, verify)
    fi = {r["id"]: r for r in features}
    for k in pri:
        fi[k] = {**fi[k], "market_probability": pri[k]["market_probability"]}
    if verify:
        saved_features = load(output/"features.json")
        assert features == saved_features
        # The merged dictionary modifies only fi; saved feature rows remain native.
    else:
        save(output/"features.json", features)
    stats = {"independent_segment_posteriors": cpchecks, "complete_refits": 0,
             "all_fold_target_pollution": 0, "feature_future_pollution": 0,
             "independent_scalers": 0, "scalar_probabilities": 0, "gradient_coordinates": 0}
    rows, folds, probed = [], [], set()
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            originals = [r for r in before if r["date"] == day and r["league"] == league]
            targets = [fi[r["id"]] for r in originals]
            for r in originals:
                assert all(fi[r["id"]][k] == r[k] for k in ("id", "date", "league", "label", "goals"))
            past = [r for r in fi.values() if r["date"] < day and r["league"] == league]
            priced_past = [r for r in past if r["id"] in pri]
            fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in targets],
                    "priced_training_ids": [r["id"] for r in priced_past]}
            results = {}
            for name, spec in SPECS.items():
                prior = priced_past if spec[1] else past
                ps, info = fit(prior, targets, spec)
                results[name] = ps
                stats["complete_refits"] += 1
                if verify:
                    stats["gradient_coordinates"] += verify_fit(
                        prior, targets, ps, spec, info, league not in probed)
                    stats["independent_scalers"] += 1
                    stats["scalar_probabilities"] += len(targets)
                    changed = copy.deepcopy(targets)
                    for r in changed:
                        r.update(label=2, goals=[99, 88], xg=[77., 66.],
                                 process_statistics=[[999.]*8]*2)
                    assert fit(prior, changed, spec)[0] == ps
                    stats["all_fold_target_pollution"] += 1
            if verify:
                altered = copy.deepcopy([r for r in raw if r["league"] == league])
                for r in altered:
                    if r["date"] >= day:
                        r.update(goals=[99, 88], xg=[77., 66.], label=2)
                changed, _ = build(altered, targets)
                for r, q in zip(targets, changed):
                    assert r["cp_features"] == q["cp_features"]
                    assert r["cp_dependency_ids"] == q["cp_dependency_ids"]
                stats["feature_future_pollution"] += 1
            probed.add(league)
            folds.append(fold)
            for j, r in enumerate(originals):
                base = r["arms"]["advantage_ridge3"]
                arms = {"market": r["arms"]["market"], "round22_best": r["arms"]["round22_best"],
                        "round94_best": base}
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
        save(receipt, {"status": "PASS", "full_target_denominator": 258,
            **stats, "untouched_holdout": False, "production_activation": False})
    else:
        for n, v in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(n+".json"), v)
    print("PASS" if verify else [(k, v["hits"]) for k, v in summary["overall"].items()], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace", type=Path, default=ROOT.parent)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--verify", action="store_true")
    p.add_argument("--receipt", type=Path)
    a = p.parse_args()
    execute(a.workspace.resolve(), a.output.resolve(), a.verify,
            a.receipt.resolve() if a.receipt else None)
