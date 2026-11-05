"""第128轮：固定历史核中的逐场盘口凸似然偏移。"""
import numpy as np
from scripts.research_change_group_information import weights
from scripts.research_change_latent_residual import mass_fit as parent_fit, POLICY as PARENT

PARENTS = {
    "latent_tilt_priced_outcome_offset": "latent_priced_outcome_offset",
    "latent_tilt_residual_outcome_offset": "latent_residual_outcome_offset",
    "latent_tilt_residual_joint_offset": "latent_residual_joint_offset",
}
SPECS = {n: ["tilt", True] for n in PARENTS}
POLICY = {**PARENT, "projection_parents": PARENTS, "local_ridge": .1,
    "optimizer": "zero_initialized_two_dimensional_newton",
    "newton_steps": 100, "gradient_tolerance": 1e-10,
    "armijo": 1e-4, "line_search_halvings": 60,
    "classifier_fitted": True, "output_bound_applied_after_convex_fit": True}
BASIS = np.array([[1., 0.], [0., 1.], [-1., -1.]])


def objective(beta, markets, labels, v):
    """精确二维梯度/Hessian；三类偏移之和恒为零。"""
    theta = BASIS@beta
    logits = np.log(markets)+theta
    maximum = logits.max(axis=1)
    exp = np.exp(logits-maximum[:, None])
    prob = exp/exp.sum(axis=1)[:, None]
    loss = np.log(exp.sum(axis=1))+maximum-logits[np.arange(len(labels)), labels]
    value = float(v@loss+.05*(theta@theta))
    residual = v@(prob-np.eye(3)[labels])+.1*theta
    grad = BASIS.T@residual
    full_hessian = np.diag(v@prob)-prob.T@(v[:, None]*prob)+.1*np.eye(3)
    hessian = BASIS.T@full_hessian@BASIS
    return value, grad, hessian


def solve(markets, labels, v):
    beta = np.zeros(2)
    halvings = []
    for iteration in range(101):
        value, grad, hessian = objective(beta, markets, labels, v)
        assert np.isfinite(value) and np.isfinite(grad).all()
        assert np.linalg.eigvalsh(hessian).min() > 0
        if np.max(abs(grad)) <= 1e-10:
            return BASIS@beta, {
                "beta": beta.tolist(), "theta": (BASIS@beta).tolist(), "objective": value,
                "gradient": grad.tolist(), "hessian": hessian.tolist(),
                "gradient_max": float(np.max(abs(grad))), "newton_iterations": iteration,
                "line_search_halvings": halvings}
        assert iteration < 100, "blocked_local_tilt_newton_convergence"
        direction = np.linalg.solve(hessian, grad)
        descent = float(grad@direction)
        assert descent > 0
        step = 1.
        accepted = False
        for k in range(61):
            trial = beta-step*direction
            if objective_change(beta, trial, markets, labels, v) <= -1e-4*step*descent:
                beta = trial
                halvings.append(k)
                accepted = True
                break
            step *= .5
        assert accepted, "blocked_local_tilt_line_search"
    raise AssertionError("blocked_local_tilt_newton")


def objective_change(beta, trial, markets, labels, v):
    """同一Armijo条件的消减稳定形式，避免两个约1的损失相减。"""
    theta = np.asarray(BASIS@beta, dtype=np.longdouble)
    delta = np.asarray(BASIS@(trial-beta), dtype=np.longdouble)
    logits = np.log(np.asarray(markets, dtype=np.longdouble))+theta
    exp = np.exp(logits-logits.max(axis=1)[:, None])
    prob = exp/exp.sum(axis=1)[:, None]
    change = np.log1p(prob@np.expm1(delta))-delta[labels]
    return np.asarray(v, dtype=np.longdouble)@change+.1*(theta@delta)+.05*(delta@delta)


def verify_derivatives(markets, labels, v):
    probe = np.array([.013, -.017])
    _, gradient, hessian = objective(probe, markets, labels, v)
    gradient_error = hessian_error = 0.
    for k in range(2):
        hi, lo = probe.copy(), probe.copy()
        hi[k] += 1e-5
        lo[k] -= 1e-5
        hv, hg, _ = objective(hi, markets, labels, v)
        lv, lg, _ = objective(lo, markets, labels, v)
        gradient_error = max(gradient_error, abs((hv-lv)/2e-5-gradient[k]))
        hessian_error = max(hessian_error, float(np.max(abs((hg-lg)/2e-5-hessian[:, k]))))
    assert gradient_error < 1e-8 and hessian_error < 1e-8
    return gradient_error, hessian_error


def mass_fit(training, targets, name, verify=False):
    _, record, _ = parent_fit(training, targets, PARENTS[name], verify)
    wn = weights(training)
    wn /= wn.sum()
    x = np.array([q["conversion_trend_features"] for q in training])
    xt = np.array([q["conversion_trend_features"] for q in targets])
    p = np.array(record["projection"])
    t = (((x-record["input_mean"])/record["input_scale"])@p-record["latent_mean"])/record["latent_scale"]
    tt = (((xt-record["input_mean"])/record["input_scale"])@p-record["latent_mean"])/record["latent_scale"]
    markets = np.array([q["market_probability"] for q in training])
    labels = np.array([q["label"] for q in training])
    outputs, diagnostics = [], []
    for j, target in enumerate(targets):
        dist = np.sum((t-tt[j])**2, axis=1)
        root = record["target_kernel_diagnostics"][j]
        local = wn*np.exp(-dist/(2*root["bandwidth"]**2))
        mass = float(local.sum())
        np.testing.assert_allclose(mass, root["kernel_mass"], atol=1e-12, rtol=0)
        v = (local+.05*wn)/(mass+.05)
        np.testing.assert_allclose(v.sum(), 1., atol=1e-12, rtol=0)
        theta, solver = solve(markets, labels, v)
        c = .6*np.tanh(theta/.6)
        logits = np.log(target["market_probability"])+c
        exp = np.exp(logits-logits.max())
        prob = exp/exp.sum()
        assert np.isfinite(prob).all() and np.all(prob > 0)
        diagnostics.append({**solver, "weights": v.tolist(),
            "bounded_theta": c.tolist(), "bounded_change_max": float(np.max(abs(theta-c))),
            "theta_above_bound": int(np.sum(abs(theta) > .6)),
            "smoothed_effective_samples": float(1/np.sum(v*v))})
        if verify and j == 0:
            ge, he = verify_derivatives(markets, labels, v)
            diagnostics[-1].update(finite_difference_gradient_error=ge, finite_difference_hessian_error=he)
        outputs.append(prob.tolist())
    # 差分检查属于核验计数，不改变训练保存记录。
    derivative_checks = sum("finite_difference_gradient_error" in d for d in diagnostics)
    max_ge = max((d.pop("finite_difference_gradient_error", 0.) for d in diagnostics), default=0.)
    max_he = max((d.pop("finite_difference_hessian_error", 0.) for d in diagnostics), default=0.)
    record.update(target_tilt_diagnostics=diagnostics, local_optimizer_fits=len(targets))
    if verify:
        assert derivative_checks == 1 and max_ge < 1e-8 and max_he < 1e-8
    return outputs, record, 2*derivative_checks
