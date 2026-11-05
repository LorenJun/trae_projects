"""第130轮独立逐行仿射似然与多维BFGS，不调用候选目标或Newton。"""
import math
from types import SimpleNamespace
import numpy as np


def coefficients(beta):
    return [(float(beta[j]), float(beta[j+1]), -float(beta[j])-float(beta[j+1]))
            for j in range(0, len(beta), 2)]


def radial_design(latent, target):
    rows = []
    for row in latent:
        delta = [float(a)-float(b) for a, b in zip(row, target)]
        scale = math.sqrt(1.+math.fsum(a*a for a in delta))
        rows.append([1.]+[a/scale for a in delta])
    return rows


def scalar_objective(beta, u, logs, labels, weights, with_hessian=True):
    co = coefficients(beta)
    dimension = len(beta)
    losses, gradients = [], [[] for _ in range(dimension)]
    hessian = np.zeros((dimension, dimension)) if with_hessian else None
    for row, market, label, w in zip(u, logs, labels, weights):
        logits = [float(market[k])+math.fsum(float(a)*c[k] for a, c in zip(row, co))
                  for k in range(3)]
        mx = max(logits)
        ex = [math.exp(a-mx) for a in logits]
        total = math.fsum(ex)
        prob = [a/total for a in ex]
        losses.append(float(w)*(mx+math.log(total)-logits[label]))
        basis = [
            [v for a in row for v in (float(a), 0.)],
            [v for a in row for v in (0., float(a))],
            [v for a in row for v in (-float(a), -float(a))]]
        mean = [math.fsum(prob[k]*basis[k][j] for k in range(3)) for j in range(dimension)]
        for j in range(dimension):
            gradients[j].append(float(w)*(mean[j]-basis[label][j]))
        if with_hessian:
            moment = sum(prob[k]*np.outer(basis[k], basis[k]) for k in range(3))
            hessian += float(w)*(moment-np.outer(mean, mean))
    value = math.fsum(losses)
    gradient = np.array([math.fsum(a) for a in gradients])
    for d, c in enumerate(co):
        penalty = .1 if d == 0 else .3
        value += .5*penalty*math.fsum(a*a for a in c)
        gradient[2*d] += penalty*(c[0]-c[2])
        gradient[2*d+1] += penalty*(c[1]-c[2])
        if with_hessian:
            hessian[2*d, 2*d] += 2*penalty
            hessian[2*d+1, 2*d+1] += 2*penalty
            hessian[2*d, 2*d+1] += penalty
            hessian[2*d+1, 2*d] += penalty
    return value, gradient, hessian


def scalar_change(beta, trial, u, logs, labels, weights):
    current = coefficients(beta)
    delta = coefficients(np.asarray(trial)-beta)
    changes = []
    for row, market, label, weight in zip(u, logs, labels, weights):
        logits = [np.longdouble(market[k])+sum(
            (np.longdouble(a)*np.longdouble(c[k]) for a, c in zip(row, current)), np.longdouble(0))
            for k in range(3)]
        offset = [sum((np.longdouble(a)*np.longdouble(c[k]) for a, c in zip(row, delta)),
                      np.longdouble(0)) for k in range(3)]
        mx = max(logits)
        ex = [np.exp(a-mx) for a in logits]
        total = sum(ex, np.longdouble(0))
        ratio = sum((a/total*np.expm1(b) for a, b in zip(ex, offset)), np.longdouble(0))
        changes.append(np.longdouble(weight)*(np.log1p(ratio)-offset[label]))
    value = sum(changes, np.longdouble(0))
    for d, (c, dc) in enumerate(zip(current, delta)):
        penalty = np.longdouble(".1" if d == 0 else ".3")
        value += penalty*sum((np.longdouble(a)*np.longdouble(b) for a, b in zip(c, dc)),
                             np.longdouble(0))
        value += penalty/2*sum((np.longdouble(a)**2 for a in dc), np.longdouble(0))
    return value


def bfgs(u, logs, labels, weights):
    dimension = 2*len(u[0])
    beta, inverse = np.zeros(dimension), np.eye(dimension)
    for iteration in range(1001):
        value, gradient, _ = scalar_objective(beta, u, logs, labels, weights, False)
        assert math.isfinite(value) and np.isfinite(gradient).all()
        if max(abs(gradient)) <= 1e-11:
            return SimpleNamespace(x=beta, nit=iteration, success=True,
                message="independent_affine_bfgs_gradient_converged")
        assert iteration < 1000, "blocked_affine_independent_bfgs_convergence"
        direction = -inverse@gradient
        descent = float(gradient@direction)
        assert descent < 0, "blocked_affine_independent_bfgs_descent"
        step, accepted = 1., False
        for _ in range(61):
            trial = beta+step*direction
            if scalar_change(beta, trial, u, logs, labels, weights) <= 1e-4*step*descent:
                accepted = True
                break
            step *= .5
        assert accepted, "blocked_affine_independent_bfgs_line_search"
        _, new_gradient, _ = scalar_objective(trial, u, logs, labels, weights, False)
        s, y = trial-beta, new_gradient-gradient
        beta = trial
        if max(abs(new_gradient)) <= 1e-11:
            return SimpleNamespace(x=beta, nit=iteration+1, success=True,
                message="independent_affine_bfgs_gradient_converged")
        curvature = float(s@y)
        assert curvature > 0, "blocked_affine_independent_bfgs_curvature"
        rho = 1/curvature
        left = np.eye(dimension)-rho*np.outer(s, y)
        inverse = left@inverse@left.T+rho*np.outer(s, s)
        assert np.isfinite(inverse).all() and np.linalg.eigvalsh(inverse).min() > 0
    raise AssertionError("blocked_affine_independent_bfgs")
