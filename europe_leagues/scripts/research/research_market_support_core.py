"""第156轮本季监督量惩罚的凸分支收缩；不变更第155轮模型。"""
import math

import numpy as np
from scipy.optimize import brentq

from scripts.research.research_market_recent_core import weight
from scripts.research.research_market_separate_core import head_probability


def optimum(rows, probabilities, head):
    assert head in (0, 1) and rows and len(rows) == len(probabilities)
    assert all(r["label"] in (0, 1, 2) for r in rows)
    assert all(r["season"] in ("2025", "2026") for r in rows)
    keep = [i for i, r in enumerate(rows) if head == 0 or r["label"] != 1]
    assert keep, "no_conditional_supervision"
    current = sum(rows[i]["season"] == "2026" for i in keep)
    rho = 1. / (current + 8)
    base = np.asarray([head_probability(rows[i]["arms"]["market"], head) for i in keep])
    candidate = np.asarray([head_probability(probabilities[i], head) for i in keep])
    assert all(math.isfinite(p) and 0 < p < 1 for p in np.concatenate((base, candidate)))
    delta = candidate-base
    y = np.asarray([rows[i]["label"] == (1 if head == 0 else 0) for i in keep])
    w = np.asarray([weight(rows[i]) for i in keep])

    def derivative(alpha):
        p = base+alpha*delta
        return float(np.sum(w*delta*(p-y)/(p*(1-p)))/w.sum())+2*rho*alpha

    d0, d1 = derivative(0.), derivative(1.)
    alpha = 0. if d0 >= 0 else (
        1. if d1 <= 0 else float(brentq(derivative, 0, 1, xtol=1e-14)))
    p = base+alpha*delta
    nll = float(np.sum(w*-np.where(y, np.log(p), np.log1p(-p)))/w.sum())
    return {
        "lambda": alpha, "binary_nll": nll, "penalized_objective": nll+rho*alpha*alpha,
        "rho": rho, "current_supervision_rows": current, "supervision_rows": len(keep),
        "effective_weight": float(w.sum()), "derivative_zero": d0, "derivative_one": d1}


def choose(checkpoints):
    assert checkpoints
    return min(checkpoints, key=lambda p: (
        p["shrink"]["penalized_objective"], p["steps"], p["shrink"]["lambda"]))
