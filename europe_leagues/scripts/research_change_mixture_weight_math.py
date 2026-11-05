"""联赛月初过程混合权重的固定闭式与独立标量最优核验。"""
import numpy as np
from scipy.optimize import minimize_scalar

RIDGE = 32.
PRIOR = .5
GROUPS = ((0, 1), (2, 3))


def fit_weights(cells):
    """每条cell含双方之一的四通道；不把相关通道称为独立比赛。"""
    if not cells:
        return [.5, .5]
    target = np.array([r["target"] for r in cells], dtype=float)
    trend = np.array([r["trend"] for r in cells], dtype=float)
    mean = np.array([r["mean"] for r in cells], dtype=float)
    assert target.shape == trend.shape == mean.shape == (len(cells), 4)
    assert all(np.isfinite(v).all() for v in (target, trend, mean))
    d, e = trend-mean, target-mean
    return [float(np.clip((np.sum(d[:, g]*e[:, g])+RIDGE*PRIOR)/
                         (np.sum(d[:, g]**2)+RIDGE), 0., 1.))
            for g in GROUPS]


def verify_weights(cells, actual):
    checks = 0
    for group, weight in zip(GROUPS, actual):
        pairs = [(float(r["trend"][c])-float(r["mean"][c]),
                  float(r["target"][c])-float(r["mean"][c]))
                 for r in cells for c in group]

        def loss(w):
            return sum((e-w*d)**2 for d, e in pairs)+32*(w-.5)**2

        def gradient(w):
            return sum(-2*d*(e-w*d) for d, e in pairs)+64*(w-.5)

        numerator = sum(d*e for d, e in pairs)+16
        denominator = sum(d*d for d, e in pairs)+32
        scalar = min(1., max(0., numerator/denominator))
        assert abs(weight-scalar) < 1e-12
        result = minimize_scalar(loss, bounds=(0., 1.), method="bounded",
                                 options={"xatol": 1e-12})
        assert result.success
        choices = (0., 1., float(result.x))
        numerical = min(choices, key=loss)
        assert abs(weight-numerical) < 2e-7
        assert abs(loss(weight)-loss(numerical)) < 1e-8
        if 0 < weight < 1:
            assert abs(gradient(weight)) < 1e-8
        elif weight == 0:
            assert gradient(weight) >= -1e-8
        else:
            assert gradient(weight) <= 1e-8
        checks += 1
    assert len(actual) == 2
    return checks
