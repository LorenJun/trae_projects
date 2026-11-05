"""第141轮固定真实市场clr核权重及独立合成核验。"""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import save
from scripts.research_change_causal_pressure_conversion import digest

WORK = ROOT.parent


def weights(past, target, bandwidth):
    assert bandwidth in (.5, 1.)
    p = np.asarray([r["arms"]["market"] for r in past], dtype=float)
    q = np.asarray(target["arms"]["market"], dtype=float)
    assert p.shape == (len(past), 3) and q.shape == (3,)
    assert np.isfinite(p).all() and np.isfinite(q).all() and (p > 0).all() and (q > 0).all()
    np.testing.assert_allclose(p.sum(axis=1), 1., atol=1e-10, rtol=0)
    assert abs(q.sum()-1) < 1e-10
    lp, lq = np.log(p), np.log(q)
    distance = np.square(lp-lp.mean(axis=1)[:, None]-lq+lq.mean()).sum(axis=1)
    kernel = np.exp(np.maximum(-700., -distance/(2*bandwidth**2)))
    w = kernel*np.asarray([.25 if r["season"] == "2025" else 1. for r in past])
    normalized = w/w.max()
    ess = float(normalized.sum()**2/np.square(normalized).sum())
    return w, distance, kernel, ess


def independent_weights(past, target, bandwidth):
    q = [math.log(v) for v in target["arms"]["market"]]
    q = [v-math.fsum(q)/3 for v in q]
    distances, kernels, result = [], [], []
    for r in past:
        p = [math.log(v) for v in r["arms"]["market"]]
        center = math.fsum(p)/3
        distance = math.fsum((p[c]-center-q[c])**2 for c in range(3))
        kernel = math.exp(max(-700., -distance/(2*bandwidth**2)))
        distances.append(distance)
        kernels.append(kernel)
        result.append(kernel*(.25 if r["season"] == "2025" else 1.))
    normalized = [v/max(result) for v in result]
    ess = math.fsum(normalized)**2/math.fsum(v*v for v in normalized)
    return result, distances, kernels, ess


def eligible(past, w, ess):
    assert len(past) == len(w) and np.isfinite(w).all() and (np.asarray(w) > 0).all()
    classes = {r["label"] for r in past}
    reasons = []
    if len(past) < 30:
        reasons.append("fewer_than30_rows")
    if classes != {0, 1, 2}:
        reasons.append("missing_class")
    if ess < 30:
        reasons.append("effective_sample_size_below30")
    return not reasons, reasons


def synthetic():
    path = WORK/"change_direction_round141_weight_synthetic_2026-11-01.json"
    assert not path.exists()
    rng = np.random.default_rng(141)
    past = [{"label": i % 3, "season": "2025" if i < 20 else "2026",
        "arms": {"market": p.tolist()}}
        for i, p in enumerate(rng.dirichlet([2., 2., 2.], size=40))]
    target = {"arms": {"market": [.5, .3, .2]}}
    errors = []
    for bandwidth in (.5, 1.):
        actual = weights(past, target, bandwidth)
        scalar = independent_weights(past, target, bandwidth)
        for a, b in zip(actual, scalar):
            np.testing.assert_allclose(a, b, atol=1e-12, rtol=1e-12)
        errors.append(max(float(np.max(np.abs(np.asarray(a)-np.asarray(b))))
            for a, b in zip(actual, scalar)))
        poisoned = {**target, "label": 999, "goals": [999, 888], "xg": [999., 888.]}
        for a, b in zip(actual, weights(past, poisoned, bandwidth)):
            np.testing.assert_array_equal(a, b)
        permutation = [2, 0, 1]
        permuted = [{**r, "arms": {"market": [r["arms"]["market"][c]
            for c in permutation]}} for r in past]
        permuted_target = {"arms": {"market": [target["arms"]["market"][c] for c in permutation]}}
        for a, b in zip(actual, weights(permuted, permuted_target, bandwidth)):
            np.testing.assert_allclose(a, b, atol=1e-12, rtol=1e-12)
    identical = [{**r, "season": "2026", "arms": target["arms"]} for r in past]
    w, d, kernel, ess = weights(identical, target, .5)
    assert d.tolist() == [0.]*40 and kernel.tolist() == w.tolist() == [1.]*40 and ess == 40.
    assert eligible(identical, w, ess) == (True, [])
    mixed = [{**r, "arms": target["arms"]} for r in past]
    w, d, kernel, ess = weights(mixed, target, 1.)
    assert w.tolist() == [.25]*20+[1.]*20
    assert abs(ess-25**2/(20*.25**2+20)) < 1e-12
    assert eligible(mixed, w, ess) == (False, ["effective_sample_size_below30"])
    assert "fewer_than30_rows" in eligible(identical[:12], np.ones(12), 12.)[1]
    assert "missing_class" in eligible([{**r, "label": 0} for r in identical], np.ones(40), 40.)[1]
    far = [{"season": "2026", "arms": {"market": [1e-100, .5, .5]}}]
    w, d, kernel, ess = weights(far, target, .5)
    assert kernel[0] == math.exp(-700) and w[0] > 0
    # Normalize before squaring so even the exponent floor has a finite ESS.
    assert ess == 1.
    assert independent_weights(far, target, .5)[3] == 1.
    paths = [Path(__file__).resolve(), WORK/"change_direction_round141_preregistration_2026-11-01.md"]
    save(path, {"status": "PASS_SYNTHETIC_WEIGHTS_ONLY", "no_real_model_fit": True,
        "scalar_max_errors": errors, "target_pollution_checks": 2, "permutation_checks": 2,
        "source_hashes": {str(p): digest(p) for p in paths}})
    print("WEIGHTS141_SYNTHETIC_PASS", flush=True)


if __name__ == "__main__":
    synthetic()
