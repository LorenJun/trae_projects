"""独立二维BFGS：逐行标量的稳定似然差，不调用候选Newton或其似然差。"""
import math
from types import SimpleNamespace
import numpy as np


def scalar_change(beta, trial, logs, labels, weights):
    theta = [float(beta[0]), float(beta[1]), -float(beta[0])-float(beta[1])]
    db = trial-beta
    delta = [np.longdouble(db[0]), np.longdouble(db[1]),
             -np.longdouble(db[0])-np.longdouble(db[1])]
    changes = []
    for row, label, weight in zip(logs, labels, weights):
        logits = [np.longdouble(a)+np.longdouble(b) for a, b in zip(row, theta)]
        mx = max(logits)
        ex = [np.exp(a-mx) for a in logits]
        total = sum(ex, np.longdouble(0))
        ratio = sum((a/total*np.expm1(d) for a, d in zip(ex, delta)), np.longdouble(0))
        changes.append(np.longdouble(weight)*(np.log1p(ratio)-delta[label]))
    penalty = np.longdouble(".1")*sum((np.longdouble(a)*b for a, b in zip(theta, delta)),
                                      np.longdouble(0))
    penalty += np.longdouble(".05")*sum((d*d for d in delta), np.longdouble(0))
    return sum(changes, np.longdouble(0))+penalty


def bfgs(objective, logs, labels, weights):
    beta, inverse = np.zeros(2), np.eye(2)
    for iteration in range(1001):
        value, gradient, _ = objective(beta)
        assert math.isfinite(value) and np.isfinite(gradient).all()
        if max(abs(gradient)) <= 1e-11:
            return SimpleNamespace(x=beta, nit=iteration, success=True,
                message="stable_scalar_armijo_bfgs_gradient_converged")
        assert iteration < 1000, "blocked_independent_bfgs_convergence"
        direction = -inverse@gradient
        descent = float(gradient@direction)
        assert descent < 0, "blocked_independent_bfgs_not_descent"
        accepted = False
        step = 1.
        for _ in range(61):
            trial = beta+step*direction
            if scalar_change(beta, trial, logs, labels, weights) <= 1e-4*step*descent:
                accepted = True
                break
            step *= .5
        assert accepted, "blocked_independent_bfgs_line_search"
        _, new_gradient, _ = objective(trial)
        s, y = trial-beta, new_gradient-gradient
        beta = trial
        if max(abs(new_gradient)) <= 1e-11:
            return SimpleNamespace(x=beta, nit=iteration+1, success=True,
                message="stable_scalar_armijo_bfgs_gradient_converged")
        curvature = float(s@y)
        assert curvature > 0, "blocked_independent_bfgs_curvature"
        rho = 1/curvature
        left = np.eye(2)-rho*np.outer(s, y)
        inverse = left@inverse@left.T+rho*np.outer(s, s)
        assert np.isfinite(inverse).all() and np.linalg.eigvalsh(inverse).min() > 0
    raise AssertionError("blocked_independent_bfgs")
