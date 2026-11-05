"""第126轮：仅以历史距离和权重求固定核质量带宽。"""
import math
import numpy as np
from scripts.research_change_group_information import weights
from scripts.research_change_shared_latent import project, standardize, POLICY as PARENT

PARENTS = {
    "latent_mass_outcome_native": "latent_outcome_native",
    "latent_mass_joint_native": "latent_joint_native",
    "latent_mass_joint_offset": "latent_joint_offset",
}
SPECS = {n: ["mass", n.endswith("offset")] for n in PARENTS}
POLICY = {**PARENT, "projection_parents": PARENTS, "prior_mass": .05,
          "offset_bound": .6, "bandwidth": "fixed_historical_kernel_mass",
          "target_kernel_mass": .10, "bandwidth_floor": 1e-8,
          "bracket_doublings": 64, "bisection_steps": 80, "root_tolerance": 1e-10,
          "latent_training_standardization": True, "classifier_fitted": False}


def bandwidth(dist, wn, scott, scalar=False):
    """两条数值路径均仅消费训练权重和赛前特征距离。"""
    def mass(h):
        if scalar:
            return math.fsum(float(w)*math.exp(-float(d)/(2*h*h)) for w, d in zip(wn, dist))
        return float(np.sum(wn*np.exp(-dist/(2*h*h))))
    lo, hi = 1e-8, max(scott, 2e-8)
    initial = hi
    floor_mass = mass(lo)
    doublings = 0
    if floor_mass >= .10:
        h, status = lo, "zero_distance_floor"
        hi = lo
    else:
        while mass(hi) < .10 and doublings < 64:
            hi *= 2
            doublings += 1
        assert mass(hi) >= .10, "blocked_kernel_mass_bracket"
        for _ in range(80):
            mid = (lo+hi)/2
            if mass(mid) < .10:
                lo = mid
            else:
                hi = mid
        h, status = (lo+hi)/2, "root"
        assert abs(mass(h)-.10) <= 1e-10
    return h, {"bandwidth": h, "bandwidth_lower": lo, "bandwidth_upper": hi,
               "initial_upper": initial, "doublings": doublings,
               "floor_mass": floor_mass, "bandwidth_status": status,
               "root_residual": mass(h)-.10}


def scalar_estimate(t, tt, wn, labels, markets, target_markets, offset):
    rank = len(t[0])
    neff = 1/math.fsum(float(w)**2 for w in wn)
    scott = neff**(-1/(rank+4))
    prior = [math.fsum(float(w)*int(y == k) for w, y in zip(wn, labels)) for k in range(3)]
    rho = ([math.fsum(float(w)*float(m[k]) for w, m in zip(wn, markets))
            for k in range(3)] if offset else None)
    ps, records = [], []
    for j, row in enumerate(tt):
        dist = [math.fsum((float(row[k])-float(v[k]))**2 for k in range(rank)) for v in t]
        h, rec = bandwidth(dist, wn, scott, scalar=True)
        local = [float(w)*math.exp(-d/(2*h*h)) for w, d in zip(wn, dist)]
        mass = math.fsum(local)
        a = [(math.fsum(w*int(y == k) for w, y in zip(local, labels))+.05*prior[k])/(mass+.05)
             for k in range(3)]
        b = ([(math.fsum(w*float(m[k]) for w, m in zip(local, markets))+.05*rho[k])/(mass+.05)
              for k in range(3)] if offset else None)
        if offset:
            c = [.6*math.tanh((math.log(a[k])-math.log(b[k]))/.6) for k in range(3)]
            logits = [math.log(target_markets[j][k])+c[k] for k in range(3)]
            exp = [math.exp(v-max(logits)) for v in logits]
            p = [v/math.fsum(exp) for v in exp]
        else:
            c, p = None, a
        records.append({**rec, "kernel_mass": mass,
                        "local_effective_samples": mass*mass/math.fsum(w*w for w in local),
                        "prior_fraction": .05/(mass+.05), "actual_probability": a,
                        "market_expectation": b, "bounded_residual": c})
        ps.append(p)
    return ps, records, neff, scott, prior, rho


def mass_fit(training, targets, name, verify=False):
    past, future, record = project(training, targets, PARENTS[name], verify)
    wn = weights(training)
    wn /= wn.sum()
    t, mean, scale = standardize(np.array([q["cp_features"] for q in past]), wn, verify)
    tt = (np.array([q["cp_features"] for q in future])-mean)/scale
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
    offset = SPECS[name][1]
    markets = np.array([q["market_probability"] for q in training]) if offset else None
    target_markets = np.array([q["market_probability"] for q in targets]) if offset else None
    rho = wn@markets if offset else None
    b = (local@markets+.05*rho)/(mass[:, None]+.05) if offset else None
    if offset:
        assert np.all(b > 0) and np.all(target_markets > 0)
        c = .6*np.tanh((np.log(a)-np.log(b))/.6)
        logits = np.log(target_markets)+c
        exp = np.exp(logits-logits.max(axis=1)[:, None])
        ps = exp/exp.sum(axis=1)[:, None]
    else:
        c, ps = None, a
    diagnostics = []
    for j, (_, root) in enumerate(roots):
        diagnostics.append({**root, "kernel_mass": float(mass[j]),
                            "local_effective_samples": float(mass[j]**2/np.sum(local[j]**2)),
                            "prior_fraction": float(.05/(mass[j]+.05)),
                            "actual_probability": a[j].tolist(),
                            "market_expectation": None if b is None else b[j].tolist(),
                            "bounded_residual": None if c is None else c[j].tolist()})
    assert np.isfinite(ps).all() and np.all(ps > 0)
    np.testing.assert_allclose(ps.sum(axis=1), 1., atol=1e-12, rtol=0)
    if verify:
        other, dr, en, eh, ep, emp = scalar_estimate(t, tt, wn, labels, markets, target_markets, offset)
        np.testing.assert_allclose(ps, other, atol=1e-12, rtol=0)
        np.testing.assert_allclose([neff, scott], [en, eh], atol=1e-10, rtol=0)
        np.testing.assert_allclose(prior, ep, atol=1e-12, rtol=0)
        if offset:
            np.testing.assert_allclose(rho, emp, atol=1e-12, rtol=0)
        for d, s in zip(diagnostics, dr):
            for key in d:
                if d[key] is None or isinstance(d[key], str):
                    assert s[key] == d[key]
                else:
                    np.testing.assert_allclose(d[key], s[key], atol=1e-10, rtol=0)
    record.update(latent_mean=mean.tolist(), latent_scale=scale.tolist(),
                  effective_training_samples=float(neff), scott_bandwidth=float(scott),
                  actual_prior=prior.tolist(), market_prior=None if rho is None else rho.tolist(),
                  target_kernel_diagnostics=diagnostics,
                  scalar_root_solves=len(targets),
                  scalar_distance_coordinates=len(training)*len(targets)*t.shape[1])
    return ps.tolist(), record, 0
