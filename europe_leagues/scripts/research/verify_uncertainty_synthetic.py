"""仅合成数值验收：独立矩阵消元及标准正态Legendre积分。"""
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_latent_uncertainty import covariance, expectation, predict, bounded_probabilities


def scalar_inverse(matrix):
    n = len(matrix)
    rows = [[float(v) for v in row]+[float(i == j) for j in range(n)]
            for i, row in enumerate(matrix)]
    for j in range(n):
        pivot = max(range(j, n), key=lambda i: abs(rows[i][j]))
        assert abs(rows[pivot][j]) > 1e-14
        rows[j], rows[pivot] = rows[pivot], rows[j]
        divisor = rows[j][j]
        rows[j] = [a/divisor for a in rows[j]]
        for i in range(n):
            if i != j:
                factor = rows[i][j]
                rows[i] = [a-factor*b for a, b in zip(rows[i], rows[j])]
    return [row[n:] for row in rows]


def scalar_probability(a, b, market):
    logits = [math.log(float(m))+.6*math.tanh(t/.6)
              for m, t in zip(market, (a, b, -a-b))]
    ex = [math.exp(q-max(logits)) for q in logits]
    return [q/math.fsum(ex) for q in ex]


def legendre_expectation(mean, marginal, market):
    a = math.sqrt(float(marginal[0][0]))
    b = float(marginal[1][0])/a
    c = math.sqrt(float(marginal[1][1])-b*b)
    nodes, weights = np.polynomial.legendre.leggauss(160)
    nodes = (9*nodes).tolist()
    weights = [float(9*w)*math.exp(-x*x/2)/math.sqrt(2*math.pi)
               for x, w in zip(nodes, weights)]
    totals = [[], [], []]
    for x, wx in zip(nodes, weights):
        for y, wy in zip(nodes, weights):
            p = scalar_probability(float(mean[0])+a*x, float(mean[1])+b*x+c*y, market)
            for k in range(3):
                totals[k].append(wx*wy*p[k])
    tail = 2*math.erfc(9/math.sqrt(2))
    assert tail < 5e-19
    return [math.fsum(q) for q in totals], tail


def execute(workspace):
    output = workspace/"change_direction_round134_synthetic_2026-11-01.json"
    assert not output.exists() and output.parent.is_dir()
    rng = np.random.default_rng(2026110134)
    records = []
    for dimension in (6, 10):
        for neff in (16., 64., 256.):
            # Cross terms make the marginal/conditional distinction observable.
            a = rng.normal(size=(dimension, dimension))*.2
            h = a.T@a+.3*np.eye(dimension)
            fit = {"beta": rng.normal(size=dimension)*.2,
                   "hessian": h, "weights": np.full(int(neff), 1/neff)}
            mean, marginal, evidence = covariance(fit)
            inverse = scalar_inverse(h.tolist())
            scalar_neff = 1/math.fsum(float(w)**2 for w in fit["weights"])
            full = [[v/scalar_neff for v in row] for row in inverse]
            np.testing.assert_allclose(full, evidence["full_coefficient_covariance"], atol=1e-12, rtol=0)
            conditional = np.linalg.inv(h[:2, :2])/neff
            gap = float(np.max(abs(conditional-marginal)))
            assert gap > 1e-6
            market = [.52, .27, .21]
            p, record = predict(fit, market)
            independent, tail = legendre_expectation(mean, marginal, market)
            error = max(abs(x-y) for x, y in zip(p, independent))
            assert error < 1e-10, "blocked_independent_legendre_convergence"
            zero = expectation(mean, np.zeros((2, 2)), market)
            point = bounded_probabilities(mean, market).tolist()
            assert zero == point
            np.testing.assert_allclose(zero, scalar_probability(*mean, market), atol=1e-15, rtol=0)
            # The new API consumes only fitted beta/H/v and target market.
            dirty = {**fit, "label": 2, "goals": [9, 9], "future_rows": [{"label": 0}],
                     "training_auxiliary": [-999]*6}
            assert predict(dirty, market) == (p, record)
            records.append({"dimension": dimension, "neff": neff, "zero_covariance_exact": True,
                "marginal_conditional_covariance_gap": gap,
                "hermite_order_check_error": record["order128_vs256_probability_error"],
                "independent_legendre_error": error, "normal_tail_bound": tail,
                "target_extra_field_pollution_unchanged": True})
    invalid = 0
    for m in (np.diag([-1., 1.]), np.array([[1., .2], [.1, 1.]]),
              np.array([[float("nan"), 0.], [0., 1.]])):
        try:
            expectation([0., 0.], m, [.5, .3, .2])
        except AssertionError:
            invalid += 1
        else:
            raise AssertionError("invalid covariance accepted")
    assert invalid == 3
    paths = [Path(__file__).resolve(), ROOT/"scripts/research_change_latent_uncertainty.py",
             workspace/"change_direction_round134_preregistration_2026-11-01.md"]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    result = {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "cases": records, "invalid_covariances_rejected": invalid, "source_hashes": hashes,
        "production_activation": False, "real_queue_evaluated": False}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    assert json.loads(output.read_text()) == result
    print("UNCERTAINTY_SYNTHETIC_PASS", len(records),
          max(q["independent_legendre_error"] for q in records), flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
