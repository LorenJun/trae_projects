"""核对有序净胜球概率/梯度与全量隔离折重拟合。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import check_grad
from scipy.special import expit
from scripts.research_change_ordinal_margin import fit_predict, probabilities, SPECS
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize


def boundary_checks():
    X = np.array([[-2., 1.], [0., 0.], [2., -1.]])
    beta, thresholds = np.array([.7, -.1]), np.linspace(-2, 2, 6)
    p = probabilities(X, beta, thresholds)
    independent = []
    for x in X:
        center = sum(a*b for a, b in zip(x, beta))
        c = [0.]+[1/(1+np.exp(center-t)) for t in thresholds]+[1.]
        independent.append([max(1e-12, c[k+1]-c[k]) for k in range(7)])
    np.testing.assert_allclose(p, independent, atol=1e-12, rtol=0)
    np.testing.assert_allclose(p.sum(axis=1), 1., atol=1e-12, rtol=0)
    assert p[0, :3].sum() > p[2, :3].sum()
    # Independent finite-difference check for ordered-logistic likelihood gradient.
    rng = np.random.default_rng(731)
    A, y = rng.normal(size=(28, 2)), np.tile(np.arange(7), 4)
    w = np.full(len(y), 1/len(y))
    initial = np.r_[beta, thresholds]
    def value(z):
        p = probabilities(A, z[:2], z[2:])
        return -w@np.log(p[np.arange(len(y)), y])+.05*np.sum(z[:2]**2)
    def gradient(z):
        c = expit(z[2:][None, :]-A@z[:2, None])
        d = c*(1-c)
        p = probabilities(A, z[:2], z[2:])[np.arange(len(y)), y]
        upper = np.array([d[i, k] if k < 6 else 0 for i, k in enumerate(y)])
        lower = np.array([d[i, k-1] if k > 0 else 0 for i, k in enumerate(y)])
        gb = A.T@(w*(upper-lower)/p)+.1*z[:2]
        gt = np.array([np.sum(w*((y == k+1)-(y == k).astype(float))*d[:, k]/p) for k in range(6)])
        return np.r_[gb, gt]
    error = check_grad(value, gradient, initial)
    assert error < 1e-6, error
    return float(error)


def verify(source, incumbent, output, window_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(window_receipt)["status"] == "PASS"
    error = boundary_checks()
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    features, predictions = load(source/"features.json"), load(output/"predictions.json")
    fi, pi = {r["id"]: r for r in features}, {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before)
    refits, probes, blends = 0, 0, 0
    probed = set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in features if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past, targets = [fi[id_] for id_ in ids], [fi[id_] for id_ in fold["target_ids"]]
        for n, spec in SPECS.items():
            ps = fit_predict(past, targets, spec)
            refits += 1
            for r, p in zip(targets, ps):
                saved = pi[r["id"]]
                assert all(saved[k] == before[r["id"]][k] for k in ("label", "date", "league", "goals"))
                np.testing.assert_allclose(saved["arms"][n], p, atol=1e-9, rtol=0)
                best = np.array(before[r["id"]]["arms"]["gate_ridge3.0"])
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                for w in (.25, .5):
                    q = w*np.array(p)+(1-w)*best
                    arm = n+"_incumbent"+str(int(100*w))
                    np.testing.assert_allclose(saved["arms"][arm], q, atol=1e-12, rtol=0)
                    cond = q[[0, 2]]/q[[0, 2]].sum()
                    np.testing.assert_allclose(saved["arms"][arm+"_draw"],
                        [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]], atol=1e-12, rtol=0)
                    blends += 2
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[80, 90], xg=[30., 40.], process_statistics=[[99.]*8]*2)
                np.testing.assert_allclose(fit_predict(past, changed, spec), ps, atol=1e-9, rtol=0)
                probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "ordinal refits verified", flush=True)
    summary = load(output/"summary.json")
    for k, v in summarize(predictions, list(predictions[0]["arms"])).items():
        assert v == summary[k]
    save(receipt, {"status": "PASS", "finite_difference_gradient_error": error,
        "independent_ordinal_probability_boundary": True, "complete_model_refits": refits,
        "target_inference_probes": probes, "independent_blend_checks": blends,
        "source_window_verification": str(window_receipt), "full_market_denominator": 258,
        "untouched_holdout": False, "production_activation": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--boundary-only", action="store_true")
    for n in ("source", "incumbent", "output", "window-receipt", "receipt"):
        p.add_argument("--"+n)
    a = p.parse_args()
    if a.boundary_only:
        print("PASS finite-difference error", boundary_checks())
    else:
        verify(*[Path(x).resolve() for x in (a.source, a.incumbent,
               a.output, a.window_receipt, a.receipt)])
