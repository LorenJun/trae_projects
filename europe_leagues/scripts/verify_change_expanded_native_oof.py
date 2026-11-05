"""全折复核扩展OOF，线性候选另行独立缩放、概率、似然与梯度检查。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import softmax
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from scripts import research_change_expanded_native_oof as run
from scripts.research_change_three_seasons import design, save, load


def linear_objective(beta, X, y, w, c):
    z = X@beta
    truth = np.eye(3)[y]
    p = softmax(z, axis=1)
    ll = np.array([np.log(sum(np.exp(v-max(v))))+max(v)-v[k] for v, k in zip(z, y)])
    penalty = np.r_[np.full(X.shape[1]-1, 1/(c*w.sum())), 0.]
    val = w@ll/w.sum()+.5*np.sum(beta*beta*penalty[:, None])
    grad = X.T@((p-truth)*w[:, None])/w.sum()+penalty[:, None]*beta
    return float(val), grad


def verify(args):
    original = run.fit_predict
    stats = {"linear_fits_checked": 0, "scalar_predictions": 0,
             "likelihood_probes": 0, "gradient_coordinates": 0,
             "max_gradient_error": 0., "max_fitted_gradient": 0.,
             "prior_scaler_checks": 0}
    probed = set()

    def audited(past, targets, spec):
        if spec[0] != "linear":
            return original(past, targets, spec)
        c = spec[1]
        x, t = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
        w = np.array([.25 if r["season"] != "2026" else 1. for r in past])
        y = np.array([r["label"] for r in past])
        scaler = StandardScaler().fit(x, sample_weight=w)
        model = LogisticRegression(C=c, max_iter=600, random_state=731)
        model.fit(scaler.transform(x), y, sample_weight=w)
        assert list(model.classes_) == [0, 1, 2]
        p = model.predict_proba(scaler.transform(t))
        # Independent weighted scaler and scalar logit arithmetic, all linear fits.
        mean = np.array([sum(wi*xi for wi, xi in zip(w, x[:, k]))/sum(w)
                         for k in range(98)])
        var = np.array([sum(wi*(xi-mean[k])**2 for wi, xi in zip(w, x[:, k]))/sum(w)
                        for k in range(98)])
        np.testing.assert_allclose(mean, scaler.mean_, atol=1e-10, rtol=1e-12)
        np.testing.assert_allclose(var, scaler.var_, atol=1e-10, rtol=1e-12)
        scale = np.sqrt(var)
        # sklearn uses its constant-feature numerical error bound.
        n = float(w.sum())
        constant = var <= n*np.finfo(float).eps*var+(n*mean*np.finfo(float).eps)**2
        scale[constant] = 1.
        np.testing.assert_allclose(scale, scaler.scale_, atol=1e-10, rtol=1e-12)
        scalar_p = []
        for row in t:
            v = (row-mean)/scale
            z = [float(model.intercept_[k]+sum(a*b for a, b in zip(v, model.coef_[k])))
                 for k in range(3)]
            ex = np.array([np.exp(a-max(z)) for a in z])
            scalar_p.append((ex/ex.sum()).tolist())
        np.testing.assert_allclose(p, scalar_p, atol=1e-11, rtol=0)
        stats["linear_fits_checked"] += 1
        stats["scalar_predictions"] += len(targets)
        stats["prior_scaler_checks"] += 1
        X = np.c_[scaler.transform(x), np.ones(len(x))]
        beta = np.r_[model.coef_.T, model.intercept_[None, :]]
        _, gradient = linear_objective(beta, X, y, w, c)
        max_fit = float(abs(gradient).max())
        assert max_fit < .002, (past[0]["league"], c, max_fit)
        stats["max_fitted_gradient"] = max(stats["max_fitted_gradient"], max_fit)
        key = (past[0]["league"], c)
        if key not in probed:
            q = np.random.default_rng(731).normal(0, .005, (99, 3))
            val, grad = linear_objective(q, X, y, w, c)
            z = X@q
            probs = softmax(z, axis=1)
            independent = -w@np.log(probs[np.arange(len(y)), y])/w.sum()
            independent += .5*np.square(q[:-1]).sum()/(c*w.sum())
            np.testing.assert_allclose(val, independent, atol=1e-12, rtol=0)
            stats["likelihood_probes"] += 1
            for k in range(99):
                for j in range(3):
                    hi, lo = q.copy(), q.copy()
                    hi[k, j] += 1e-5
                    lo[k, j] -= 1e-5
                    err = abs((linear_objective(hi, X, y, w, c)[0]-
                               linear_objective(lo, X, y, w, c)[0])/2e-5-grad[k, j])
                    assert err < 1e-6
                    stats["max_gradient_error"] = max(stats["max_gradient_error"], err)
                    stats["gradient_coordinates"] += 1
            probed.add(key)
        return p.tolist()

    run.fit_predict = audited
    run.execute(args.source, args.priced, args.incumbent, args.spectral,
                args.spectral_receipt, args.output, True, args.receipt)
    receipt = load(args.receipt)
    receipt["independent_linear_checks"] = stats
    receipt["nonlinear_verification_scope"] = (
        "full_original_refit_probability_equivalence_target_pollution_single_batch_parity")
    receipt["independent_verifier_sha256"] = {
        str(Path(__file__)): hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    save(args.receipt, receipt)
    print("PASS", stats, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "priced", "incumbent", "spectral", "spectral-receipt", "output", "receipt"):
        p.add_argument("--"+n, required=True, type=lambda v: Path(v).resolve())
    verify(p.parse_args())
