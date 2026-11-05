"""第127轮：同盘口历史池的类别/盘口误差监督共享投影。"""
import numpy as np
from scripts.research_change_group_information import weights
from scripts.research_change_shared_latent import standardize
from scripts.research_change_latent_mass import bandwidth, scalar_estimate

SPECS = {
    "latent_priced_outcome_offset": ["mass", True],
    "latent_residual_outcome_offset": ["mass", True],
    "latent_residual_joint_offset": ["mass", True],
}
POLICY = {
    "projection_ridge": .3, "auxiliary_block_weight": .5,
    "ranks": dict(zip(SPECS, (2, 2, 4))), "variance_floor": 1e-12,
    "constant_scale": 1., "prior_mass": .05, "offset_bound": .6,
    "target_kernel_mass": .10, "bandwidth_floor": 1e-8,
    "bracket_doublings": 64, "bisection_steps": 80, "root_tolerance": 1e-10,
    "training_pool": "same_league_prior_beijing_day_priced_history",
    "supervision": dict(zip(SPECS, ("onehot", "onehot_minus_market", "onehot_minus_market"))),
    "auxiliary_training_only": True, "latent_training_standardization": True,
    "classifier_fitted": False, "production_activation": False,
}


def project(training, targets, name, verify=False):
    day, league = targets[0]["date"], targets[0]["league"]
    assert training and all(q["date"] == day and q["league"] == league for q in targets)
    assert all(q["date"] < day and q["league"] == league for q in training)
    ids = [q["id"] for q in training]
    assert len(set(ids)) == len(ids)
    wn = weights(training)
    wn /= wn.sum()
    x = np.array([q["conversion_trend_features"] for q in training])
    xt = np.array([q["conversion_trend_features"] for q in targets])
    assert x.shape[1] == xt.shape[1] == 36
    z, mean, scale = standardize(x, wn, verify)
    y0 = np.eye(3)[[q["label"] for q in training]]
    markets = np.array([q["market_probability"] for q in training])
    assert markets.shape == y0.shape and np.all(markets > 0)
    np.testing.assert_allclose(markets.sum(axis=1), 1., atol=1e-12, rtol=0)
    if POLICY["supervision"][name] == "onehot_minus_market":
        y0 = y0-markets
    y, ym, ys = standardize(y0, wn, verify)
    am = ast = None
    if name == "latent_residual_joint_offset":
        a = np.array([q["training_auxiliary"] for q in training])
        assert a.shape == (len(training), 6) and np.isfinite(a).all()
        za, am, ast = standardize(a, wn, verify)
        y = np.c_[y, .5*za]
    gram = z.T@(wn[:, None]*z)+.3*np.eye(36)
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
        np.testing.assert_allclose(singular[:rank]**2, np.sort(ev)[::-1][:rank],
                                   atol=1e-11, rtol=0)
        cm = sum(float(w)*np.outer(a, b) for w, a, b in zip(wn, z, y))
        np.testing.assert_allclose(cross, cm, atol=1e-12, rtol=0)
    record = {
        "rank": rank, "training_ids": ids, "training_max_date": max(q["date"] for q in training),
        "supervision_kind": POLICY["supervision"][name], "supervision_ids": ids,
        "supervision_values": y0.tolist(),
        "input_mean": mean.tolist(), "input_scale": scale.tolist(),
        "outcome_mean": ym.tolist(), "outcome_scale": ys.tolist(),
        "auxiliary_training_ids": [] if am is None else ids,
        "auxiliary_training_max_date": None if am is None else max(q["date"] for q in training),
        "auxiliary_mean": None if am is None else am.tolist(),
        "auxiliary_scale": None if ast is None else ast.tolist(),
        "projection": p.tolist(), "singular_values": singular.tolist(),
    }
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
    a = (local@y+.05*prior)/(mass[:, None]+.05)
    markets = np.array([q["market_probability"] for q in training])
    target_markets = np.array([q["market_probability"] for q in targets])
    rho = wn@markets
    b = (local@markets+.05*rho)/(mass[:, None]+.05)
    assert np.all(b > 0) and np.all(target_markets > 0)
    c = .6*np.tanh((np.log(a)-np.log(b))/.6)
    logits = np.log(target_markets)+c
    exp = np.exp(logits-logits.max(axis=1)[:, None])
    ps = exp/exp.sum(axis=1)[:, None]
    diagnostics = []
    for j, (_, root) in enumerate(roots):
        diagnostics.append({**root, "kernel_mass": float(mass[j]),
            "local_effective_samples": float(mass[j]**2/np.sum(local[j]**2)),
            "prior_fraction": float(.05/(mass[j]+.05)), "actual_probability": a[j].tolist(),
            "market_expectation": b[j].tolist(), "bounded_residual": c[j].tolist()})
    assert np.isfinite(ps).all() and np.all(ps > 0)
    np.testing.assert_allclose(ps.sum(axis=1), 1., atol=1e-12, rtol=0)
    if verify:
        other, dr, en, eh, ep, emp = scalar_estimate(t, tt, wn, labels, markets, target_markets, True)
        np.testing.assert_allclose(ps, other, atol=1e-12, rtol=0)
        np.testing.assert_allclose([neff, scott], [en, eh], atol=1e-10, rtol=0)
        np.testing.assert_allclose(prior, ep, atol=1e-12, rtol=0)
        np.testing.assert_allclose(rho, emp, atol=1e-12, rtol=0)
        for d, s in zip(diagnostics, dr):
            for key in d:
                if isinstance(d[key], str):
                    assert s[key] == d[key]
                else:
                    np.testing.assert_allclose(d[key], s[key], atol=1e-10, rtol=0)
    record.update(latent_mean=mean.tolist(), latent_scale=scale.tolist(),
        effective_training_samples=float(neff), scott_bandwidth=float(scott),
        actual_prior=prior.tolist(), market_prior=rho.tolist(),
        target_kernel_diagnostics=diagnostics, scalar_root_solves=len(targets),
        scalar_distance_coordinates=len(training)*len(targets)*t.shape[1])
    return ps.tolist(), record, 0
