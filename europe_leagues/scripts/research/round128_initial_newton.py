"""第128轮首轮失败实现的优化核心快照；仅保存证据，不作生产入口。"""
import numpy as np

BASIS = np.array([[1., 0.], [0., 1.], [-1., -1.]])


def objective(beta, markets, labels, v):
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
            if objective(trial, markets, labels, v)[0] <= value-1e-4*step*descent:
                beta = trial
                halvings.append(k)
                accepted = True
                break
            step *= .5
        assert accepted, "blocked_local_tilt_line_search"
    raise AssertionError("blocked_local_tilt_newton")
