"""第130轮冻结的局部仿射盘口凸似然；真实训练须由逐日核验入口守门。"""
import numpy as np
from scripts.research_change_group_information import weights
from scripts.research_change_latent_context import mass_fit as parent_fit, POLICY as PARENT

BASIS = np.array([[1., 0.], [0., 1.], [-1., -1.]])
PARENTS = {
    "latent_affine_priced_outcome_offset": "latent_context_priced_outcome_offset",
    "latent_affine_residual_outcome_offset": "latent_context_residual_outcome_offset",
    "latent_affine_residual_joint_offset": "latent_context_residual_joint_offset",
}
SPECS = {name: ["affine", True] for name in PARENTS}
POLICY = {**PARENT, "projection_parents": PARENTS,
    "ranks": dict(zip(SPECS, (2, 2, 4))),
    "supervision": dict(zip(SPECS, ("onehot", "onehot_minus_market", "onehot_minus_market"))),
    "local_design": "one_plus_radial_bounded_target_centered_latent",
    "intercept_ridge": .1, "slope_ridge": .3,
    "optimizer": "zero_initialized_full_coefficient_newton",
    "coefficient_dimensions": dict(zip(SPECS, (6, 6, 10)))}


def design(latent, target):
    delta = np.asarray(latent)-np.asarray(target)
    assert delta.ndim == 2 and np.isfinite(delta).all()
    radial = np.sqrt(1.+np.sum(delta*delta, axis=1))
    return np.c_[np.ones(len(delta)), delta/radial[:, None]]


def objective(beta, u, markets, labels, v):
    d = u.shape[1]
    coefficients = np.asarray(beta).reshape(d, 2)@BASIS.T
    logits = np.log(markets)+u@coefficients
    maximum = logits.max(axis=1)
    ex = np.exp(logits-maximum[:, None])
    prob = ex/ex.sum(axis=1)[:, None]
    loss = maximum+np.log(ex.sum(axis=1))-logits[np.arange(len(labels)), labels]
    penalty = np.r_[.1, np.full(d-1, .3)]
    value = float(v@loss+.5*np.sum(penalty[:, None]*coefficients**2))
    residual = prob-np.eye(3)[labels]
    gradient = (u.T@(v[:, None]*residual)@BASIS
                +(penalty[:, None]*coefficients)@BASIS).ravel()
    mean = prob@BASIS
    moments = np.einsum("nk,ka,kb->nab", prob, BASIS, BASIS)
    covariance = moments-np.einsum("na,nb->nab", mean, mean)
    hessian = np.einsum("ni,nj,nab,n->iajb", u, u, covariance, v).reshape(2*d, 2*d)
    hessian += np.kron(np.diag(penalty), BASIS.T@BASIS)
    return value, gradient, hessian


def objective_change(beta, trial, u, markets, labels, v):
    d = u.shape[1]
    theta = np.asarray(np.asarray(beta).reshape(d, 2)@BASIS.T, dtype=np.longdouble)
    change = np.asarray((np.asarray(trial)-beta).reshape(d, 2)@BASIS.T, dtype=np.longdouble)
    ul = np.asarray(u, dtype=np.longdouble)
    logits = np.log(np.asarray(markets, dtype=np.longdouble))+ul@theta
    ex = np.exp(logits-logits.max(axis=1)[:, None])
    prob = ex/ex.sum(axis=1)[:, None]
    offset = ul@change
    difference = np.log1p(np.sum(prob*np.expm1(offset), axis=1))
    difference -= offset[np.arange(len(labels)), labels]
    penalty = np.r_[np.longdouble(".1"), np.full(d-1, np.longdouble(".3"))]
    return (np.asarray(v, dtype=np.longdouble)@difference
        +np.sum(penalty[:, None]*theta*change)
        +np.longdouble(".5")*np.sum(penalty[:, None]*change*change))


def solve(u, markets, labels, v):
    beta = np.zeros(2*u.shape[1])
    halvings = []
    for iteration in range(101):
        value, gradient, hessian = objective(beta, u, markets, labels, v)
        assert np.isfinite(value) and np.isfinite(gradient).all()
        assert np.linalg.eigvalsh(hessian).min() > 0
        if np.max(abs(gradient)) <= 1e-10:
            coefficients = beta.reshape(u.shape[1], 2)@BASIS.T
            return coefficients[0], {
                "beta": beta.tolist(), "coefficients": coefficients.tolist(),
                "coefficient_dimension": len(beta), "objective": value,
                "gradient": gradient.tolist(), "gradient_max": float(np.max(abs(gradient))),
                "hessian": hessian.tolist(), "newton_iterations": iteration,
                "line_search_halvings": halvings,
                "slope_norm": float(np.linalg.norm(coefficients[1:])),
                "max_training_offset": float(np.max(abs(u@coefficients)))}
        assert iteration < 100, "blocked_affine_newton_convergence"
        direction = np.linalg.solve(hessian, gradient)
        descent = float(gradient@direction)
        assert descent > 0
        step, accepted = 1., False
        for k in range(61):
            trial = beta-step*direction
            if objective_change(beta, trial, u, markets, labels, v) <= -1e-4*step*descent:
                beta = trial
                halvings.append(k)
                accepted = True
                break
            step *= .5
        assert accepted, "blocked_affine_line_search"
    raise AssertionError("blocked_affine_newton")


def derivative_check(u, markets, labels, v):
    probe = np.linspace(-.017, .013, 2*u.shape[1])
    _, gradient, hessian = objective(probe, u, markets, labels, v)
    ge = he = 0.
    for k in range(len(probe)):
        hi, lo = probe.copy(), probe.copy()
        hi[k] += 1e-5
        lo[k] -= 1e-5
        hv, hg, _ = objective(hi, u, markets, labels, v)
        lv, lg, _ = objective(lo, u, markets, labels, v)
        ge = max(ge, abs((hv-lv)/2e-5-gradient[k]))
        he = max(he, float(np.max(abs((hg-lg)/2e-5-hessian[:, k]))))
    assert ge < 1e-8 and he < 1e-8
    return ge, he


def mass_fit(training, targets, name, verify=False):
    _, record, parent_gradients = parent_fit(training, targets, PARENTS[name], verify)
    wn = weights(training)
    wn /= wn.sum()
    from scripts.research_change_latent_context import inputs
    p = np.array(record["projection"])
    t = (((inputs(training)-record["input_mean"])/record["input_scale"])@p
         -record["latent_mean"])/record["latent_scale"]
    tt = (((inputs(targets)-record["input_mean"])/record["input_scale"])@p
          -record["latent_mean"])/record["latent_scale"]
    markets = np.array([q["market_probability"] for q in training])
    labels = np.array([q["label"] for q in training])
    ps, diagnostics = [], []
    for j, target in enumerate(targets):
        dist = np.sum((t-tt[j])**2, axis=1)
        root = record["target_kernel_diagnostics"][j]
        local = wn*np.exp(-dist/(2*root["bandwidth"]**2))
        mass = float(local.sum())
        np.testing.assert_allclose(mass, root["kernel_mass"], atol=1e-12, rtol=0)
        v = (local+.05*wn)/(mass+.05)
        np.testing.assert_allclose(v.sum(), 1., atol=1e-12, rtol=0)
        u = design(t, tt[j])
        theta, fit = solve(u, markets, labels, v)
        bound = .6*np.tanh(theta/.6)
        logits = np.log(target["market_probability"])+bound
        ex = np.exp(logits-logits.max())
        ps.append((ex/ex.sum()).tolist())
        if verify:
            import math
            from scripts.research.round130_independent_affine import radial_design, scalar_objective, coefficients
            other_u = radial_design(t, tt[j])
            np.testing.assert_allclose(u, other_u, atol=1e-14, rtol=0)
            value, gradient, hessian = scalar_objective(
                fit["beta"], other_u, np.log(markets).tolist(), labels, v)
            assert abs(value-fit["objective"]) < 1e-12 and max(abs(gradient)) <= 1.01e-10
            np.testing.assert_allclose(gradient, fit["gradient"], atol=1e-12, rtol=0)
            np.testing.assert_allclose(hessian, fit["hessian"], atol=1e-12, rtol=0)
            scalar_theta = coefficients(fit["beta"])[0]
            scalar_logits = [math.log(float(a))+.6*math.tanh(b/.6)
                             for a, b in zip(target["market_probability"], scalar_theta)]
            scalar_exp = [math.exp(a-max(scalar_logits)) for a in scalar_logits]
            np.testing.assert_allclose(ps[-1], [a/math.fsum(scalar_exp) for a in scalar_exp],
                                       atol=1e-12, rtol=0)
        diagnostics.append({**fit, "weights": v.tolist(), "intercept_theta": theta.tolist(),
            "bounded_theta": bound.tolist(), "bounded_change_max": float(np.max(abs(theta-bound))),
            "theta_above_bound": int(np.sum(abs(theta) > .6)),
            "smoothed_effective_samples": float(1/np.sum(v*v))})
        if verify and j == 0:
            derivative_check(u, markets, labels, v)
    record.update(target_affine_diagnostics=diagnostics, affine_optimizer_fits=len(targets))
    assert parent_gradients == (2 if verify else 0)
    return ps, record, 2*(record["rank"]+1) if verify else 0
