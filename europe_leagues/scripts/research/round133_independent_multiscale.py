"""独立标量重建三个核根、训练权重、仿射目标与概率平均。"""
import math
import numpy as np
from scripts.research.round130_independent_affine import radial_design, scalar_objective, coefficients, bfgs


def scalar_kernel(latent, target, weights, mass_goal):
    rank = len(target)
    neff = 1/math.fsum(float(w)**2 for w in weights)
    initial = max(neff**(-1/(rank+4)), 2e-8)
    distances = [math.fsum((float(a)-float(b))**2 for a, b in zip(target, row)) for row in latent]
    def mass(h):
        return math.fsum(float(w)*math.exp(-d/(2*h*h)) for w, d in zip(weights, distances))
    low, high, doubles = 1e-8, initial, 0
    floor = mass(low)
    if floor >= mass_goal:
        h, high, status = low, low, "zero_distance_floor"
    else:
        while mass(high) < mass_goal and doubles < 64:
            high *= 2
            doubles += 1
        assert mass(high) >= mass_goal
        for _ in range(80):
            middle = (low+high)/2
            if mass(middle) < mass_goal:
                low = middle
            else:
                high = middle
        h, status = (low+high)/2, "root"
        assert abs(mass(h)-mass_goal) <= 1e-10
    local = [float(w)*math.exp(-d/(2*h*h)) for w, d in zip(weights, distances)]
    total = math.fsum(local)
    smoothed = [(a+.05*float(w))/(total+.05) for a, w in zip(local, weights)]
    return local, smoothed, {"bandwidth": h, "bandwidth_lower": low, "bandwidth_upper": high,
        "initial_upper": initial, "doublings": doubles, "floor_mass": floor,
        "bandwidth_status": status, "root_residual": total-mass_goal, "kernel_mass": total,
        "local_effective_samples": total*total/math.fsum(a*a for a in local),
        "prior_fraction": .05/(total+.05)}


def verify_scales(t, tt, wn, labels, markets, targets, record, result, refit=True):
    assert record["fixed_kernel_masses"] == [.05, .10, .20]
    logs = np.log(markets).tolist()
    rebuilt, max_parameter, max_probability, max_objective = [], 0., 0., 0.
    for mass_goal, saved in zip((.05, .10, .20), record["target_scale_diagnostics"]):
        assert saved["target_kernel_mass"] == mass_goal
        probs = []
        for j, target in enumerate(tt):
            local, v, kernel = scalar_kernel(t, target, wn, mass_goal)
            ksave, fsave = saved["target_kernel_diagnostics"][j], saved["target_affine_diagnostics"][j]
            for key, value in kernel.items():
                if isinstance(value, str):
                    assert value == ksave[key]
                else:
                    np.testing.assert_allclose(value, ksave[key], atol=1e-10, rtol=0)
            np.testing.assert_allclose(v, fsave["weights"], atol=1e-12, rtol=0)
            total = math.fsum(local)
            actual, expected = [], []
            for k in range(3):
                prior = math.fsum(float(w)*int(y == k) for w, y in zip(wn, labels))
                rho = math.fsum(float(w)*float(m[k]) for w, m in zip(wn, markets))
                actual.append((math.fsum(w*int(y == k) for w, y in zip(local, labels))+.05*prior)/(total+.05))
                expected.append((math.fsum(w*float(m[k]) for w, m in zip(local, markets))+.05*rho)/(total+.05))
            np.testing.assert_allclose(actual, ksave["actual_probability"], atol=1e-12, rtol=0)
            np.testing.assert_allclose(expected, ksave["market_expectation"], atol=1e-12, rtol=0)
            residual = [.6*math.tanh((math.log(a)-math.log(b))/.6) for a, b in zip(actual, expected)]
            np.testing.assert_allclose(residual, ksave["bounded_residual"], atol=1e-12, rtol=0)
            u = radial_design(t, target)
            beta = fsave["beta"]
            value, gradient, hessian = scalar_objective(beta, u, logs, labels, v)
            assert max(abs(gradient)) < 1.01e-10
            assert abs(value-fsave["objective"]) < 1e-12
            np.testing.assert_allclose(gradient, fsave["gradient"], atol=1e-12, rtol=0)
            np.testing.assert_allclose(hessian, fsave["hessian"], atol=1e-12, rtol=0)
            if refit:
                fit = bfgs(u, logs, labels, v)
                other_value, other_gradient, _ = scalar_objective(fit.x, u, logs, labels, v)
                assert fit.success and max(abs(other_gradient)) < 1e-8
                error = float(np.max(abs(fit.x-beta)))
                assert error < 2e-8 and abs(other_value-value) < 1e-12
                max_parameter = max(max_parameter, error)
                max_objective = max(max_objective, abs(other_value-value))
                beta = fit.x
            theta = coefficients(beta)[0]
            logits = [math.log(float(a))+.6*math.tanh(b/.6) for a, b in zip(targets[j], theta)]
            ex = [math.exp(a-max(logits)) for a in logits]
            p = [a/math.fsum(ex) for a in ex]
            err = float(np.max(abs(np.asarray(p)-saved["probabilities"][j])))
            assert err < (1e-8 if refit else 1e-12)
            max_probability = max(max_probability, err)
            probs.append(p)
        rebuilt.append(probs)
    assert record["component_probabilities"] == [q["probabilities"] for q in record["target_scale_diagnostics"]]
    average = [[math.fsum(rebuilt[s][j][k] for s in range(3))/3 for k in range(3)] for j in range(len(tt))]
    np.testing.assert_allclose(average, result, atol=1e-8 if refit else 1e-12, rtol=0)
    return {"max_parameter_error": max_parameter, "max_probability_error": max_probability,
        "max_objective_error": max_objective, "independent_root_solves": 3*len(tt),
        "independent_bfgs_fits": 3*len(tt) if refit else 0, "probabilities": average}
