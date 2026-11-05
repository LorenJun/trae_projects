"""第131轮43维真实三盘位置投影及继承的局部仿射似然。"""
import math
import numpy as np
from scripts.research_change_group_information import weights
from scripts.research_change_shared_latent import standardize
from scripts.research_change_latent_context import context
from scripts.research_change_latent_mass import bandwidth, scalar_estimate
from scripts.research_change_latent_affine import design, solve, derivative_check
from scripts.research.round130_independent_affine import radial_design, scalar_objective, coefficients

PARENTS = {
    "latent_secondary_priced_outcome_offset": "latent_affine_priced_outcome_offset",
    "latent_secondary_residual_outcome_offset": "latent_affine_residual_outcome_offset",
    "latent_secondary_residual_joint_offset": "latent_affine_residual_joint_offset",
}
SPECS = {name: ["secondary", True] for name in PARENTS}
POLICY = {"projection_ridge": .3, "auxiliary_block_weight": .5,
    "ranks": dict(zip(SPECS, (2, 2, 4))), "variance_floor": 1e-12, "constant_scale": 1.,
    "prior_mass": .05, "offset_bound": .6, "target_kernel_mass": .10,
    "bandwidth_floor": 1e-8, "bracket_doublings": 64, "bisection_steps": 80,
    "root_tolerance": 1e-10, "feature_dimension": 43,
    "training_pool": "same_league_prior_beijing_day_priced_history",
    "supervision": dict(zip(SPECS, ("onehot", "onehot_minus_market", "onehot_minus_market"))),
    "projection_parents": PARENTS, "auxiliary_training_only": True,
    "latent_training_standardization": True, "classifier_fitted": True,
    "secondary_market_fields": ["signed_home_handicap", "totals_line",
        "log_away_home_decimal_prices", "log_under_over_decimal_prices"],
    "secondary_price_interpretation": "nonpush_stake_weight_log_ratios_not_win_probabilities",
    "local_design": "one_plus_radial_bounded_target_centered_latent",
    "intercept_ridge": .1, "slope_ridge": .3, "coefficient_dimensions": dict(zip(SPECS, (6, 6, 10))),
    "newton_steps": 100, "gradient_tolerance": 1e-10, "armijo": 1e-4,
    "line_search_halvings": 60, "production_activation": False,
    "output_bound_applied_after_convex_fit": True}


def secondary_context(receipt):
    ah, ou = float(receipt["handicap"]), float(receipt["totals_line"])
    home, away = map(float, receipt["asian_prices"])
    over, under = map(float, receipt["totals_prices"])
    assert all(math.isfinite(a) for a in (ah, ou, home, away, over, under))
    assert min(home, away, over, under) > 1. and ou >= 0
    ap, op = away/(home+away), under/(over+under)
    assert abs(ap-receipt["asian_nonpush_stake_ratio"]) < 1e-12
    assert abs(op-receipt["totals_nonpush_stake_ratio"]) < 1e-12
    return [ah, ou, math.log(away/home), math.log(under/over)]


def inputs(rows):
    x = np.array([list(q["conversion_trend_features"])+context(q["market_probability"])
                  +list(q["secondary_market_context"]) for q in rows])
    assert x.shape == (len(rows), 43) and np.isfinite(x).all()
    return x


def project(training, targets, name, verify=False):
    day, league = targets[0]["date"], targets[0]["league"]
    assert training and all(q["date"] == day and q["league"] == league for q in targets)
    assert all(q["date"] < day and q["league"] == league for q in training)
    ids = [q["id"] for q in training]
    assert len(set(ids)) == len(ids)
    wn = weights(training)
    wn /= wn.sum()
    x, xt = inputs(training), inputs(targets)
    z, mean, scale = standardize(x, wn, verify)
    y0 = np.eye(3)[[q["label"] for q in training]]
    if POLICY["supervision"][name] == "onehot_minus_market":
        y0 = y0-np.array([q["market_probability"] for q in training])
    y, ym, ys = standardize(y0, wn, verify)
    am = ast = None
    if "joint" in name:
        a = np.array([q["training_auxiliary"] for q in training])
        assert a.shape == (len(training), 6) and np.isfinite(a).all()
        za, am, ast = standardize(a, wn, verify)
        y = np.c_[y, .5*za]
    gram = z.T@(wn[:, None]*z)+.3*np.eye(43)
    cross = z.T@(wn[:, None]*y)
    value, vectors = np.linalg.eigh(gram)
    assert value.min() > 0
    inv = (vectors/np.sqrt(value))@vectors.T
    u, singular, _ = np.linalg.svd(inv@cross, full_matrices=False)
    rank = POLICY["ranks"][name]
    p = inv@u[:, :rank]
    if verify:
        np.testing.assert_allclose(p.T@gram@p, np.eye(rank), atol=1e-11, rtol=0)
        chol = np.linalg.cholesky(gram)
        b = np.linalg.solve(chol, cross)
        ev, vv = np.linalg.eigh(b@b.T)
        pc = np.linalg.solve(chol.T, vv[:, np.argsort(ev)[::-1][:rank]])
        np.testing.assert_allclose(p@(p.T@gram), pc@(pc.T@gram), atol=2e-9, rtol=0)
        np.testing.assert_allclose(singular[:rank]**2, np.sort(ev)[::-1][:rank], atol=1e-11, rtol=0)
        independent_cross = sum(float(w)*np.outer(a, b) for w, a, b in zip(wn, z, y))
        np.testing.assert_allclose(cross, independent_cross, atol=1e-12, rtol=0)
    record = {"rank": rank, "training_ids": ids, "training_max_date": max(q["date"] for q in training),
        "supervision_ids": ids, "supervision_kind": POLICY["supervision"][name],
        "supervision_values": y0.tolist(), "input_mean": mean.tolist(), "input_scale": scale.tolist(),
        "training_market_context": x[:, 36:39].tolist(), "target_market_context": xt[:, 36:39].tolist(),
        "training_secondary_market_context": x[:, 39:].tolist(),
        "target_secondary_market_context": xt[:, 39:].tolist(),
        "outcome_mean": ym.tolist(), "outcome_scale": ys.tolist(),
        "auxiliary_training_ids": [] if am is None else ids,
        "auxiliary_training_max_date": None if am is None else max(q["date"] for q in training),
        "auxiliary_mean": None if am is None else am.tolist(),
        "auxiliary_scale": None if ast is None else ast.tolist(),
        "projection": p.tolist(), "singular_values": singular.tolist()}
    return z@p, ((xt-mean)/scale)@p, record


def mass_fit(training, targets, name, verify=False):
    latent, lt, record = project(training, targets, name, verify)
    wn = weights(training)
    wn /= wn.sum()
    t, mean, scale = standardize(latent, wn, verify)
    tt = (lt-mean)/scale
    labels = np.array([q["label"] for q in training])
    markets = np.array([q["market_probability"] for q in training])
    target_markets = np.array([q["market_probability"] for q in targets])
    y = np.eye(3)[labels]
    neff = 1/np.sum(wn**2)
    scott = neff**(-1/(t.shape[1]+4))
    distances = np.sum((tt[:, None, :]-t[None, :, :])**2, axis=2)
    roots = [bandwidth(d, wn, scott) for d in distances]
    hs = np.array([h for h, _ in roots])
    local = np.exp(-distances/(2*hs[:, None]**2))*wn
    mass = local.sum(axis=1)
    prior, rho = wn@y, wn@markets
    assert np.all(prior > 0), "blocked_insufficient_historical_class_support"
    actual = (local@y+.05*prior)/(mass[:, None]+.05)
    expected = (local@markets+.05*rho)/(mass[:, None]+.05)
    ps, kernel_diagnostics, fit_diagnostics = [], [], []
    for j, (_, root) in enumerate(roots):
        v = (local[j]+.05*wn)/(mass[j]+.05)
        np.testing.assert_allclose(v.sum(), 1., atol=1e-12, rtol=0)
        u = design(t, tt[j])
        theta, fit = solve(u, markets, labels, v)
        bound = .6*np.tanh(theta/.6)
        logits = np.log(target_markets[j])+bound
        ex = np.exp(logits-logits.max())
        ps.append((ex/ex.sum()).tolist())
        ratio_bound = .6*np.tanh((np.log(actual[j])-np.log(expected[j]))/.6)
        kernel_diagnostics.append({**root, "kernel_mass": float(mass[j]),
            "local_effective_samples": float(mass[j]**2/np.sum(local[j]**2)),
            "prior_fraction": float(.05/(mass[j]+.05)), "actual_probability": actual[j].tolist(),
            "market_expectation": expected[j].tolist(), "bounded_residual": ratio_bound.tolist()})
        fit_diagnostics.append({**fit, "weights": v.tolist(), "intercept_theta": theta.tolist(),
            "bounded_theta": bound.tolist(), "bounded_change_max": float(np.max(abs(theta-bound))),
            "theta_above_bound": int(np.sum(abs(theta) > .6)),
            "smoothed_effective_samples": float(1/np.sum(v*v))})
        if verify:
            scalar_u = radial_design(t, tt[j])
            np.testing.assert_allclose(u, scalar_u, atol=1e-14, rtol=0)
            value, gradient, hessian = scalar_objective(fit["beta"], scalar_u, np.log(markets).tolist(), labels, v)
            assert abs(value-fit["objective"]) < 1e-12 and max(abs(gradient)) <= 1.01e-10
            np.testing.assert_allclose(gradient, fit["gradient"], atol=1e-12, rtol=0)
            np.testing.assert_allclose(hessian, fit["hessian"], atol=1e-12, rtol=0)
            scalar_theta = coefficients(fit["beta"])[0]
            scalar_logits = [math.log(float(a))+.6*math.tanh(b/.6) for a, b in zip(target_markets[j], scalar_theta)]
            scalar_ex = [math.exp(a-max(scalar_logits)) for a in scalar_logits]
            np.testing.assert_allclose(ps[-1], [a/math.fsum(scalar_ex) for a in scalar_ex], atol=1e-12, rtol=0)
            if j == 0:
                derivative_check(u, markets, labels, v)
    if verify:
        _, dr, en, eh, ep, emp = scalar_estimate(t, tt, wn, labels, markets, target_markets, True)
        np.testing.assert_allclose([neff, scott], [en, eh], atol=1e-10, rtol=0)
        np.testing.assert_allclose(prior, ep, atol=1e-12, rtol=0)
        np.testing.assert_allclose(rho, emp, atol=1e-12, rtol=0)
        for d, s in zip(kernel_diagnostics, dr):
            for key in d:
                if isinstance(d[key], str):
                    assert s[key] == d[key]
                else:
                    np.testing.assert_allclose(d[key], s[key], atol=1e-10, rtol=0)
    record.update(latent_mean=mean.tolist(), latent_scale=scale.tolist(),
        effective_training_samples=float(neff), scott_bandwidth=float(scott),
        actual_prior=prior.tolist(), market_prior=rho.tolist(),
        target_kernel_diagnostics=kernel_diagnostics, target_affine_diagnostics=fit_diagnostics,
        scalar_root_solves=len(targets), affine_optimizer_fits=len(targets),
        scalar_distance_coordinates=len(training)*len(targets)*t.shape[1])
    return ps, record, 2*(record["rank"]+1) if verify else 0
