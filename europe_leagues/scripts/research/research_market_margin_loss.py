"""第140轮固定多类平方间隔损失；合成标量与全坐标梯度核验。"""
import argparse
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import save
from scripts.research_change_causal_pressure_conversion import digest

WORK = ROOT.parent


def objective(beta, x, y, w, penalty, offset):
    b = np.asarray(beta).reshape(x.shape[1], 3)
    z = offset+x@b
    gap = np.maximum(0., 1+z-z[np.arange(len(y)), y, None])
    gap[np.arange(len(y)), y] = 0.
    loss = np.average(.5*np.sum(gap*gap, axis=1), weights=w)
    derivative = gap.copy()
    derivative[np.arange(len(y)), y] = -gap.sum(axis=1)
    g = x.T@(derivative*w[:, None])/w.sum()+penalty[:, None]*b
    loss += .5*np.sum(penalty[:, None]*b*b)
    return float(loss), g.ravel()


def independent_objective(beta, x, y, w, penalty, offset):
    b = np.asarray(beta).reshape(-1, 3)
    derivatives, losses = [], []
    for row, label, off in zip(x, y, offset):
        z = [float(off[c])+math.fsum(float(a)*float(bb[c]) for a, bb in zip(row, b))
            for c in range(3)]
        residual = [max(0., 1+z[c]-z[label]) if c != label else 0. for c in range(3)]
        losses.append(.5*math.fsum(v*v for v in residual))
        derivative = list(residual)
        derivative[label] = -math.fsum(residual)
        derivatives.append(derivative)
    loss = math.fsum(float(ww)*v for ww, v in zip(w, losses))/math.fsum(w)
    loss += .5*math.fsum(float(p)*float(v)**2 for p, row in zip(penalty, b) for v in row)
    gradient = [math.fsum(float(row[j])*float(ww)*dd[c]
        for row, ww, dd in zip(x, w, derivatives))/math.fsum(w)+penalty[j]*b[j, c]
        for j in range(len(b)) for c in range(3)]
    return loss, np.asarray(gradient)


def synthetic():
    path = WORK/"change_direction_round140_loss_synthetic_2026-11-01.json"
    assert not path.exists()
    # Exactly zero, one, and two competing active margins, independently hand calculated.
    hand = [
        ([2., 0., -2.], 0, 0., [0., 0., 0.]),
        ([0., .5, -2.], 0, 1.125, [-1.5, 1.5, 0.]),
        ([0., .5, -.5], 0, 1.25, [-2., 1.5, .5]),
        ([0., -1., -3.], 0, 0., [0., 0., 0.])]
    for offset, label, loss, gradient in hand:
        args = np.ones((1, 1)), np.array([label]), np.ones(1), np.zeros(1), np.array([offset])
        v, g = objective(np.zeros(3), *args)
        sv, sg = independent_objective(np.zeros(3), *args)
        assert v == sv == loss and g.tolist() == sg.tolist() == gradient
    rng = np.random.default_rng(140)
    checks = []
    for width in (58, 122):
        x = np.c_[np.ones(36), rng.normal(size=(36, width))]
        x[:, 2] = 0.
        y, w = np.arange(36) % 3, np.r_[np.full(20, .25), np.ones(16)]
        offset = np.log(rng.dirichlet([2., 2., 2.], size=36))
        for ridge in (.3, 3.):
            args = x, y, w, np.r_[.1, np.full(width, ridge)], offset
            beta = np.linspace(-.004, .005, 3*(width+1))
            v, g = objective(beta, *args)
            sv, sg = independent_objective(beta, *args)
            assert abs(v-sv) < 1e-11 and max(abs(g-sg)) < 1e-10
            error = 0.
            for k in range(len(beta)):
                hi, lo = beta.copy(), beta.copy()
                hi[k] += 1e-6
                lo[k] -= 1e-6
                e = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-6-g[k])
                assert e < 1e-6
                error = max(error, e)
            checks.append({"width": width, "ridge": ridge, "gradient_coordinates": len(beta),
                "max_numeric_error": error, "max_scalar_error": float(max(abs(g-sg)))})
    paths = [Path(__file__).resolve(), WORK/"change_direction_round140_preregistration_2026-11-01.md"]
    save(path, {"status": "PASS_SYNTHETIC_LOSS_ONLY", "no_real_model_fit": True,
        "hand_cases": len(hand), "checks": checks,
        "source_hashes": {str(p): digest(p) for p in paths}})
    print("LOSS140_SYNTHETIC_PASS", sum(q["gradient_coordinates"] for q in checks), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--synthetic", action="store_true", required=True)
    p.parse_args()
    synthetic()
