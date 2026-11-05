"""第109轮驱动积分、参数界、长间隔与似然梯度独立数学核验。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_causal_damped_trend import (
    M0, NODES, WEIGHTS, integral, transition, recursive, independent,
    objective, innovation_likelihood)
from scripts.research_change_three_seasons import save


def execute(output):
    assert output.parent.is_dir() and not output.exists()
    cases, worst = [], 0.
    for times in (np.array([0.]), np.array([0., 1/7, 2., 4., 8.]),
                  np.array([0., 10., 30., 52.])):
        values = M0+np.sin(times[:, None]+np.arange(4)[None, :])
        for horizon in (0., 1/7, 4., 60.):
            qs, rs = np.array([1e-5, .02, .2, .02]), np.array([.005, .5, 2., .5])
            a = recursive(values, times, times[-1]+horizon, qs, rs)
            b = independent(values, times, times[-1]+horizon, qs, rs)
            error = float(np.max(np.abs(a-b)))
            worst = max(worst, error)
            np.testing.assert_allclose(a, b, atol=1e-8, rtol=0)
            cases.append({"times": times.tolist(), "horizon": horizon, "posterior_error": error})
    noise_checks = []
    for dt in (0., 1e-6, .001, .01, 1/7, 4., 52., 100.):
        trans, noise = transition(dt)
        u, w = dt*(NODES+1)/2, dt*WEIGHTS/2
        h = np.array([integral(dt-u), np.exp(-np.log(2)/4*(dt-u))])
        direct = (h*w)@h.T
        np.testing.assert_allclose(noise, direct, atol=1e-10, rtol=1e-8)
        assert np.linalg.eigvalsh(noise).min() >= -1e-12
        noise_checks.append({"dt": dt, "max_error": float(np.max(np.abs(noise-direct)))})
    gradient_checks = 0
    sequences = [(np.array([0., 1/7, 2., 10., 52.]),
                  M0[0]+np.sin(np.arange(10).reshape(5, 2)))]
    for qr in ([1e-5, .005], [.02, .5], [.2, 2.]):
        theta = np.log(qr)
        value, grad = objective(theta, sequences)
        np.testing.assert_allclose(value, innovation_likelihood(theta, sequences), atol=1e-8, rtol=0)
        for j in range(2):
            offset = np.eye(2)[j]*1e-5
            numeric = (objective(theta+offset, sequences)[0]-objective(theta-offset, sequences)[0])/2e-5
            np.testing.assert_allclose(grad[j], numeric, atol=2e-5, rtol=1e-5)
            gradient_checks += 1
    paths = [Path(__file__), ROOT/"scripts/research_change_causal_damped_trend.py"]
    save(output, {"status": "PASS", "posterior_cases": cases, "transition_noise_cases": noise_checks,
        "independent_likelihood_cases": 3, "gradient_coordinates": gradient_checks,
        "max_posterior_error": worst,
        "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}})
    print("DAMPED_KERNEL_PASS", len(cases), len(noise_checks), gradient_checks, worst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    execute(parser.parse_args().output.resolve())
