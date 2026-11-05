"""第129轮：用已知盘口位置条件化趋势相似空间；训练须由正式核验入口守门。"""
import numpy as np
from scripts.research_change_group_information import weights
from scripts.research_change_shared_latent import standardize
from scripts.research_change_latent_mass import bandwidth, scalar_estimate
from scripts.research_change_latent_tilt import solve, verify_derivatives

PARENTS = {
    "latent_context_priced_outcome_offset": "latent_tilt_priced_outcome_offset",
    "latent_context_residual_outcome_offset": "latent_tilt_residual_outcome_offset",
    "latent_context_residual_joint_offset": "latent_tilt_residual_joint_offset",
}
SPECS = {name: ["context", True] for name in PARENTS}
POLICY = {"projection_ridge": .3, "auxiliary_block_weight": .5,
    "ranks": dict(zip(SPECS, (2, 2, 4))), "variance_floor": 1e-12,
    "constant_scale": 1., "prior_mass": .05, "offset_bound": .6,
    "target_kernel_mass": .10, "bandwidth_floor": 1e-8,
    "bracket_doublings": 64, "bisection_steps": 80, "root_tolerance": 1e-10,
    "training_pool": "same_league_prior_beijing_day_priced_history",
    "supervision": dict(zip(SPECS, ("onehot", "onehot_minus_market", "onehot_minus_market"))),
    "auxiliary_training_only": True, "latent_training_standardization": True,
    "classifier_fitted": True, "local_ridge": .1, "newton_steps": 100,
    "gradient_tolerance": 1e-10, "armijo": 1e-4, "line_search_halvings": 60,
    "projection_parents": PARENTS, "feature_dimension": 39,
    "market_context": ["log_home_away", "log_draw_geometric_home_away", "entropy"],
    "production_activation": False, "output_bound_applied_after_convex_fit": True}


def context(market):
    m = np.asarray(market, dtype=float)
    assert m.shape == (3,) and np.isfinite(m).all() and np.all(m > 0)
    np.testing.assert_allclose(m.sum(), 1., atol=1e-12, rtol=0)
    lm = np.log(m)
    return [float(lm[0]-lm[2]), float(lm[1]-.5*(lm[0]+lm[2])), float(-m@lm)]


def inputs(rows):
    x = np.array([list(q["conversion_trend_features"])+context(q["market_probability"]) for q in rows])
    assert x.shape == (len(rows), 39) and np.isfinite(x).all()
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
    markets = np.array([q["market_probability"] for q in training])
    if POLICY["supervision"][name] == "onehot_minus_market":
        y0 = y0-markets
    y, ym, ys = standardize(y0, wn, verify)
    am = ast = None
    if "joint" in name:
        a = np.array([q["training_auxiliary"] for q in training])
        assert a.shape == (len(training), 6) and np.isfinite(a).all()
        za, am, ast = standardize(a, wn, verify)
        y = np.c_[y, .5*za]
    gram = z.T@(wn[:, None]*z)+.3*np.eye(39)
    cross = z.T@(wn[:, None]*y)
    val, vec = np.linalg.eigh(gram)
    assert val.min() > 0
    inv = (vec/np.sqrt(val))@vec.T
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
        cm = sum(float(w)*np.outer(a, b) for w, a, b in zip(wn, z, y))
        np.testing.assert_allclose(cross, cm, atol=1e-12, rtol=0)
    record = {"rank": rank, "training_ids": ids, "training_max_date": max(q["date"] for q in training),
        "supervision_kind": POLICY["supervision"][name], "supervision_ids": ids,
        "supervision_values": y0.tolist(), "input_mean": mean.tolist(), "input_scale": scale.tolist(),
        "training_market_context": x[:, 36:].tolist(), "target_market_context": xt[:, 36:].tolist(),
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
    y = np.eye(3)[labels]
    neff = 1/np.sum(wn**2)
    scott = neff**(-1/(t.shape[1]+4))
    distances = np.sum((tt[:, None, :]-t[None, :, :])**2, axis=2)
    roots = [bandwidth(d, wn, scott) for d in distances]
    hs = np.array([h for h, _ in roots])
    local = np.exp(-distances/(2*hs[:, None]**2))*wn
    mass = local.sum(axis=1)
    prior = wn@y
    assert np.all(prior > 0), "blocked_insufficient_historical_class_support"
    markets = np.array([q["market_probability"] for q in training])
    target_markets = np.array([q["market_probability"] for q in targets])
    rho = wn@markets
    actual = (local@y+.05*prior)/(mass[:, None]+.05)
    expected = (local@markets+.05*rho)/(mass[:, None]+.05)
    ps, kernel_diagnostics, tilt_diagnostics = [], [], []
    for j, (_, root) in enumerate(roots):
        v = (local[j]+.05*wn)/(mass[j]+.05)
        np.testing.assert_allclose(v.sum(), 1., atol=1e-12, rtol=0)
        theta, solver = solve(markets, labels, v)
        c = .6*np.tanh(theta/.6)
        logits = np.log(target_markets[j])+c
        ex = np.exp(logits-logits.max())
        ps.append((ex/ex.sum()).tolist())
        ratio_c = .6*np.tanh((np.log(actual[j])-np.log(expected[j]))/.6)
        kernel_diagnostics.append({**root, "kernel_mass": float(mass[j]),
            "local_effective_samples": float(mass[j]**2/np.sum(local[j]**2)),
            "prior_fraction": float(.05/(mass[j]+.05)), "actual_probability": actual[j].tolist(),
            "market_expectation": expected[j].tolist(), "bounded_residual": ratio_c.tolist()})
        tilt_diagnostics.append({**solver, "weights": v.tolist(), "bounded_theta": c.tolist(),
            "bounded_change_max": float(np.max(abs(theta-c))), "theta_above_bound": int(np.sum(abs(theta) > .6)),
            "smoothed_effective_samples": float(1/np.sum(v*v))})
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
        ge, he = verify_derivatives(markets, labels,
                                    np.array(tilt_diagnostics[0]["weights"]))
        assert ge < 1e-8 and he < 1e-8
    record.update(latent_mean=mean.tolist(), latent_scale=scale.tolist(),
        effective_training_samples=float(neff), scott_bandwidth=float(scott),
        actual_prior=prior.tolist(), market_prior=rho.tolist(),
        target_kernel_diagnostics=kernel_diagnostics, target_tilt_diagnostics=tilt_diagnostics,
        scalar_root_solves=len(targets), local_optimizer_fits=len(targets),
        scalar_distance_coordinates=len(training)*len(targets)*t.shape[1])
    return ps, record, 2 if verify else 0
