"""第125轮冻结低维共享空间的局部类别分布。"""
import math
import numpy as np
from scripts.research_change_group_information import weights
from scripts.research_change_shared_latent import project, standardize, POLICY as PARENT

PARENTS = {
    "latent_local_outcome_native": "latent_outcome_native",
    "latent_local_joint_native": "latent_joint_native",
    "latent_local_joint_offset": "latent_joint_offset",
}
SPECS = {n: ["local", n.endswith("offset")] for n in PARENTS}
POLICY = {**PARENT, "projection_parents": PARENTS, "prior_mass": .05,
          "offset_bound": .6, "bandwidth": "scott_neff_power_minus_1_over_rank_plus_4",
          "latent_training_standardization": True, "classifier_fitted": False}


def scalar_estimate(t, tt, wn, labels, markets, target_markets, offset):
    """独立标量核估计；不调用矩阵核路径。"""
    rank = len(t[0])
    neff = 1/sum(float(w)**2 for w in wn)
    h = neff**(-1/(rank+4))
    prior = [sum(float(w)*int(y == k) for w, y in zip(wn, labels)) for k in range(3)]
    market_prior = ([sum(float(w)*float(m[k]) for w, m in zip(wn, markets))
                     for k in range(3)] if offset else None)
    ps, records = [], []
    for j, row in enumerate(tt):
        dist = [sum((float(row[k])-float(v[k]))**2 for k in range(rank)) for v in t]
        kernels = [math.exp(-d/(2*h*h)) for d in dist]
        local = [float(w)*v for w, v in zip(wn, kernels)]
        mass = sum(local)
        a = [(sum(w*int(y == k) for w, y in zip(local, labels))+.05*prior[k])/(mass+.05)
             for k in range(3)]
        b = ([ (sum(w*float(m[k]) for w, m in zip(local, markets))+.05*market_prior[k])/(mass+.05)
               for k in range(3)] if offset else None)
        if offset:
            c = [.6*math.tanh((math.log(a[k])-math.log(b[k]))/.6) for k in range(3)]
            logits = [math.log(target_markets[j][k])+c[k] for k in range(3)]
            exp = [math.exp(v-max(logits)) for v in logits]
            p = [v/sum(exp) for v in exp]
        else:
            c, p = None, a
        records.append({"kernel_mass": mass,
                        "local_effective_samples": mass*mass/sum(w*w for w in local) if mass else 0.,
                        "prior_fraction": .05/(mass+.05), "actual_probability": a,
                        "market_expectation": b, "bounded_residual": c})
        ps.append(p)
    return ps, records, neff, h, prior, market_prior


def local_fit(training, targets, name, verify=False, gradients=False):
    past, future, record = project(training, targets, PARENTS[name], verify)
    wn = weights(training)
    wn /= wn.sum()
    t, mean, scale = standardize(np.array([q["cp_features"] for q in past]), wn, verify)
    tt = (np.array([q["cp_features"] for q in future])-mean)/scale
    labels = np.array([q["label"] for q in training])
    y = np.eye(3)[labels]
    neff = 1/np.sum(wn**2)
    h = neff**(-1/(t.shape[1]+4))
    kernel = np.exp(-np.sum((tt[:, None, :]-t[None, :, :])**2, axis=2)/(2*h*h))
    local = kernel*wn
    mass = local.sum(axis=1)
    prior = wn@y
    assert np.all(prior > 0), "blocked_insufficient_historical_class_support"
    a = (local@y+.05*prior)/(mass[:, None]+.05)
    offset = SPECS[name][1]
    markets = np.array([q["market_probability"] for q in training]) if offset else None
    target_markets = np.array([q["market_probability"] for q in targets]) if offset else None
    market_prior = wn@markets if offset else None
    b = (local@markets+.05*market_prior)/(mass[:, None]+.05) if offset else None
    if offset:
        assert np.all(b > 0) and np.all(target_markets > 0)
        c = .6*np.tanh((np.log(a)-np.log(b))/.6)
        logits = np.log(target_markets)+c
        exp = np.exp(logits-logits.max(axis=1)[:, None])
        ps = exp/exp.sum(axis=1)[:, None]
    else:
        c, ps = None, a
    diagnostics = []
    for j in range(len(targets)):
        diagnostics.append({"kernel_mass": float(mass[j]),
                            "local_effective_samples": float(mass[j]**2/np.sum(local[j]**2)) if mass[j] else 0.,
                            "prior_fraction": float(.05/(mass[j]+.05)),
                            "actual_probability": a[j].tolist(),
                            "market_expectation": None if b is None else b[j].tolist(),
                            "bounded_residual": None if c is None else c[j].tolist()})
    assert np.isfinite(ps).all() and np.all(ps > 0)
    np.testing.assert_allclose(ps.sum(axis=1), 1., atol=1e-12, rtol=0)
    if verify:
        other, dr, en, eh, ep, emp = scalar_estimate(
            t, tt, wn, labels, markets, target_markets, offset)
        np.testing.assert_allclose(ps, other, atol=1e-12, rtol=0)
        np.testing.assert_allclose([neff, h], [en, eh], atol=1e-10, rtol=0)
        np.testing.assert_allclose(prior, ep, atol=1e-12, rtol=0)
        if offset:
            np.testing.assert_allclose(market_prior, emp, atol=1e-12, rtol=0)
        for d, s in zip(diagnostics, dr):
            for key in d:
                if d[key] is None:
                    assert s[key] is None
                else:
                    np.testing.assert_allclose(d[key], s[key], atol=1e-10, rtol=0)
    record.update(latent_mean=mean.tolist(), latent_scale=scale.tolist(),
                  effective_training_samples=float(neff), bandwidth=float(h),
                  actual_prior=prior.tolist(),
                  market_prior=None if market_prior is None else market_prior.tolist(),
                  target_kernel_diagnostics=diagnostics,
                  scalar_distance_coordinates=len(training)*len(targets)*t.shape[1])
    return ps.tolist(), record, 0
