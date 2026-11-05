"""第133轮：冻结三个核质量，各自拟合后逐类平均概率。"""
import math
import numpy as np
from scripts.research_change_group_information import weights
from scripts.research_change_shared_latent import standardize
from scripts.research_change_latent_conversion import project, POLICY as PREVIOUS
from scripts.research_change_latent_affine import design, solve, derivative_check

MASSES = (.05, .10, .20)
PARENTS = {
    "latent_multiscale_priced_outcome_offset": "latent_conversion_priced_outcome_offset",
    "latent_multiscale_residual_outcome_offset": "latent_conversion_residual_outcome_offset",
    "latent_multiscale_residual_joint_offset": "latent_conversion_residual_joint_offset",
}
SPECS = {name: ["multiscale", True] for name in PARENTS}
POLICY = {**PREVIOUS, "projection_parents": PARENTS,
    "ranks": dict(zip(SPECS, (2, 2, 4))),
    "supervision": dict(zip(SPECS, ("onehot", "onehot_minus_market", "onehot_minus_market"))),
    "coefficient_dimensions": dict(zip(SPECS, (6, 6, 10))),
    "target_kernel_masses": list(MASSES),
    "probability_aggregation": "equal_arithmetic_mean_after_per_scale_bound_softmax",
    "component_scale_selection": False,
    "scott_role": "initial_bracket_upper_inherited_from_round132"}


def bandwidth(dist, wn, scott, target_mass):
    assert target_mass in MASSES
    def mass(h):
        return float(np.sum(wn*np.exp(-dist/(2*h*h))))
    lo, hi = 1e-8, max(scott, 2e-8)
    initial, floor_mass, doublings = hi, mass(lo), 0
    if floor_mass >= target_mass:
        h, hi, status = lo, lo, "zero_distance_floor"
    else:
        while mass(hi) < target_mass and doublings < 64:
            hi *= 2
            doublings += 1
        assert mass(hi) >= target_mass, "blocked_kernel_mass_bracket"
        for _ in range(80):
            mid = (lo+hi)/2
            if mass(mid) < target_mass:
                lo = mid
            else:
                hi = mid
        h, status = (lo+hi)/2, "root"
        assert abs(mass(h)-target_mass) <= 1e-10
    return h, {"bandwidth": h, "bandwidth_lower": lo, "bandwidth_upper": hi,
        "initial_upper": initial, "doublings": doublings, "floor_mass": floor_mass,
        "bandwidth_status": status, "root_residual": mass(h)-target_mass}


def parent_invariants(record, previous):
    # Projection and both standardizations are unchanged, not just the prefix.
    excluded = {"target_kernel_diagnostics", "target_affine_diagnostics",
        "scalar_root_solves", "affine_optimizer_fits", "scalar_distance_coordinates",
        "target_scale_diagnostics", "component_probabilities", "fixed_kernel_masses"}
    assert set(previous)-excluded <= set(record)
    for key in set(previous)-excluded:
        assert record[key] == previous[key], key


def mass_fit(training, targets, name, verify=False):
    latent, lt, record = project(training, targets, PARENTS[name], verify)
    wn = weights(training)
    wn /= wn.sum()
    t, mean, scale = standardize(latent, wn, verify)
    tt = (lt-mean)/scale
    labels = np.array([q["label"] for q in training])
    markets = np.asarray([q["market_probability"] for q in training])
    target_markets = np.asarray([q["market_probability"] for q in targets])
    y = np.eye(3)[labels]
    neff = 1/np.sum(wn**2)
    scott = neff**(-1/(t.shape[1]+4))
    prior, rho = wn@y, wn@markets
    assert np.all(prior > 0), "blocked_insufficient_historical_class_support"
    all_ps, scales = [], []
    for target_mass in MASSES:
        distance = np.sum((tt[:, None, :]-t[None, :, :])**2, axis=2)
        roots = [bandwidth(d, wn, scott, target_mass) for d in distance]
        hs = np.asarray([h for h, _ in roots])
        local = np.exp(-distance/(2*hs[:, None]**2))*wn
        mass = local.sum(axis=1)
        actual = (local@y+.05*prior)/(mass[:, None]+.05)
        expected = (local@markets+.05*rho)/(mass[:, None]+.05)
        ps, kernels, fits = [], [], []
        for j, (_, root) in enumerate(roots):
            v = (local[j]+.05*wn)/(mass[j]+.05)
            np.testing.assert_allclose(v.sum(), 1., atol=1e-12, rtol=0)
            u = design(t, tt[j])
            theta, fit = solve(u, markets, labels, v)
            bound = .6*np.tanh(theta/.6)
            logits = np.log(target_markets[j])+bound
            ex = np.exp(logits-logits.max())
            ps.append((ex/ex.sum()).tolist())
            kernels.append({**root, "kernel_mass": float(mass[j]),
                "local_effective_samples": float(mass[j]**2/np.sum(local[j]**2)),
                "prior_fraction": float(.05/(mass[j]+.05)),
                "actual_probability": actual[j].tolist(), "market_expectation": expected[j].tolist(),
                "bounded_residual": (.6*np.tanh((np.log(actual[j])-np.log(expected[j]))/.6)).tolist()})
            fits.append({**fit, "weights": v.tolist(), "intercept_theta": theta.tolist(),
                "bounded_theta": bound.tolist(), "bounded_change_max": float(np.max(abs(theta-bound))),
                "theta_above_bound": int(np.sum(abs(theta) > .6)),
                "smoothed_effective_samples": float(1/np.sum(v*v))})
            if verify and j == 0:
                derivative_check(u, markets, labels, v)
        all_ps.append(ps)
        scales.append({"target_kernel_mass": target_mass, "probabilities": ps,
            "target_kernel_diagnostics": kernels, "target_affine_diagnostics": fits})
    result = np.mean(all_ps, axis=0)
    assert np.isfinite(result).all() and np.all(result > 0)
    np.testing.assert_allclose(result.sum(axis=1), 1., atol=1e-12, rtol=0)
    record.update(latent_mean=mean.tolist(), latent_scale=scale.tolist(),
        effective_training_samples=float(neff), scott_bandwidth=float(scott),
        actual_prior=prior.tolist(), market_prior=rho.tolist(),
        fixed_kernel_masses=list(MASSES), component_probabilities=all_ps,
        target_scale_diagnostics=scales, scalar_root_solves=3*len(targets),
        affine_optimizer_fits=3*len(targets),
        scalar_distance_coordinates=3*len(training)*len(targets)*t.shape[1])
    if verify:
        from scripts.research.round133_independent_multiscale import verify_scales
        verify_scales(t, tt, wn, labels, markets, target_markets, record, result, refit=False)
    return result.tolist(), record, 3*2*(record["rank"]+1) if verify else 0
