"""第116轮攻防分离权重；原每过程惩罚32均分为每通道16。"""
import math

import numpy as np
from scipy.optimize import minimize_scalar

RIDGE = 16.
PRIOR = .5


def fit_weights(cells):
    if not cells:
        return [PRIOR]*4
    arrays = [np.asarray([r[name] for r in cells], dtype=float)
              for name in ("target", "trend", "mean")]
    assert all(a.shape == (len(cells), 4) and np.isfinite(a).all() for a in arrays)
    target, trend, mean = arrays
    d, e = trend-mean, target-mean
    return np.clip((np.sum(d*e, axis=0)+RIDGE*PRIOR)/
                   (np.sum(d*d, axis=0)+RIDGE), 0., 1.).tolist()


def verify_weights(cells, actual, shared):
    assert len(actual) == 4 and len(shared) == 2
    channels = []
    for c, weight in enumerate(actual):
        pairs = [(float(r["trend"][c])-float(r["mean"][c]),
                  float(r["target"][c])-float(r["mean"][c])) for r in cells]

        def loss(w, pairs=pairs):
            return math.fsum((e-w*d)**2 for d, e in pairs)+16*(w-.5)**2

        def gradient(w, pairs=pairs):
            return math.fsum(-2*d*(e-w*d) for d, e in pairs)+32*(w-.5)

        scalar = min(1., max(0., (math.fsum(d*e for d, e in pairs)+8)/
                            (math.fsum(d*d for d, _ in pairs)+16)))
        assert abs(weight-scalar) < 1e-12
        result = minimize_scalar(loss, bounds=(0., 1.), method="bounded",
                                 options={"xatol": 1e-12})
        assert result.success
        best = min((0., 1., float(result.x)), key=loss)
        assert abs(weight-best) < 2e-7 and abs(loss(weight)-loss(best)) < 1e-8
        g = gradient(weight)
        assert ((0 < weight < 1 and abs(g) < 1e-8) or
                (weight == 0 and g >= -1e-8) or
                (weight == 1 and g <= 1e-8))
        # Existing shared optimum is a feasible point in the split objective.
        assert loss(weight) <= loss(shared[c//2])+1e-10
        channels.append((pairs, loss))
    for group, old_weight in enumerate(shared):
        left, right = channels[2*group:2*group+2]
        summed = left[1](old_weight)+right[1](old_weight)
        original = math.fsum((e-old_weight*d)**2 for pairs, _ in (left, right)
                             for d, e in pairs)+32*(old_weight-.5)**2
        assert abs(summed-original) < 1e-10
    return {"independent_split_channel_optima": 4,
            "independent_shared_constraint_equalities": 2}
