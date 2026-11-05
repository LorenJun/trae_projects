"""固定有效样本温度Laplace近似；不读取目标结果或选择积分阶数。"""
import math
import numpy as np
from scipy.special import roots_hermitenorm

ORDER = 128
CHECK_ORDER = 256
BOUND = .6
POLICY = {
    "schema": "effective_sample_tempered_laplace_v1",
    "covariance": "inverse_full_penalized_mean_objective_hessian_divided_by_local_neff",
    "target_marginal": "first_two_coordinates_of_full_covariance",
    "output_order": ORDER,
    "convergence_check_order": CHECK_ORDER,
    "probability_tolerance": 1e-10,
    "approximation_not_exact_bayesian_posterior": True,
    "production_activation": False,
}


def bounded_probabilities(beta0, market):
    beta0 = np.asarray(beta0, dtype=float)
    market = np.asarray(market, dtype=float)
    assert beta0.shape[-1] == 2 and np.isfinite(beta0).all()
    assert market.shape == (3,) and np.isfinite(market).all() and np.all(market > 0)
    np.testing.assert_allclose(market.sum(), 1., atol=1e-12, rtol=0)
    theta = np.concatenate([beta0, -beta0.sum(axis=-1, keepdims=True)], axis=-1)
    logits = np.log(market)+BOUND*np.tanh(theta/BOUND)
    ex = np.exp(logits-logits.max(axis=-1, keepdims=True))
    return ex/ex.sum(axis=-1, keepdims=True)


def covariance(fit):
    beta = np.asarray(fit["beta"], dtype=float)
    h = np.asarray(fit["hessian"], dtype=float)
    v = np.asarray(fit["weights"], dtype=float)
    assert beta.ndim == v.ndim == 1 and len(beta) in (6, 10) and len(v) > 0
    assert h.shape == (len(beta), len(beta))
    assert np.isfinite(beta).all() and np.isfinite(h).all() and np.isfinite(v).all()
    assert np.all(v >= 0)
    np.testing.assert_allclose(v.sum(), 1., atol=1e-12, rtol=0)
    np.testing.assert_allclose(h, h.T, atol=1e-12, rtol=0)
    assert np.linalg.eigvalsh(h).min() > 0, "blocked_nonpositive_full_information"
    neff = 1/float(v@v)
    full = np.linalg.solve(h, np.eye(len(beta)))/neff
    np.testing.assert_allclose(h@full, np.eye(len(beta))/neff, atol=1e-12, rtol=0)
    marginal = (full[:2, :2]+full[:2, :2].T)/2
    assert np.linalg.eigvalsh(marginal).min() > 0
    return beta[:2], marginal, {
        "local_effective_samples": neff,
        "full_coefficient_covariance": full.tolist(),
        "target_marginal_covariance": marginal.tolist(),
        "max_intercept_standard_deviation": float(np.sqrt(np.diag(marginal)).max()),
    }


def expectation(mean, marginal, market, order=ORDER):
    assert order in (ORDER, CHECK_ORDER)
    mean, marginal = np.asarray(mean, float), np.asarray(marginal, float)
    assert mean.shape == (2,) and marginal.shape == (2, 2)
    assert np.isfinite(mean).all() and np.isfinite(marginal).all()
    np.testing.assert_allclose(marginal, marginal.T, atol=1e-12, rtol=0)
    if not np.any(marginal):
        return bounded_probabilities(mean, market).tolist()
    assert np.linalg.eigvalsh(marginal).min() > 0, "blocked_nonpositive_target_covariance"
    chol = np.linalg.cholesky(marginal)
    nodes, weights = roots_hermitenorm(order)
    weights = weights/math.sqrt(2*math.pi)
    np.testing.assert_allclose(weights.sum(), 1., atol=1e-14, rtol=0)
    x, y = np.meshgrid(nodes, nodes, indexing="ij")
    coordinates = np.c_[x.ravel(), y.ravel()]
    p = bounded_probabilities(mean+coordinates@chol.T, market)
    joint_weights = np.outer(weights, weights).ravel()
    result = joint_weights@p
    assert np.isfinite(result).all() and np.all(result > 0)
    np.testing.assert_allclose(result.sum(), 1., atol=1e-12, rtol=0)
    return result.tolist()


def predict(fit, market, verify=True):
    mean, marginal, record = covariance(fit)
    p = expectation(mean, marginal, market)
    if verify:
        checked = expectation(mean, marginal, market, CHECK_ORDER)
        error = max(abs(a-b) for a, b in zip(p, checked))
        assert error < POLICY["probability_tolerance"], "blocked_hermite_convergence"
        record["order128_vs256_probability_error"] = error
    record.update(output_order=ORDER, mean_intercept_free_coordinates=mean.tolist(),
                  approximation=POLICY["schema"])
    return p, record
