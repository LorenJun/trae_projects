"""动态Davidson设计独立标量、参数梯度、完整重拟合和目标污染。"""
import argparse
import copy
from datetime import date
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import check_grad
from scipy.special import softmax, logsumexp
from scripts.research_change_davidson_drift import load, save, matrices, fit_predict, SPECS
from scripts.research_change_direction import summarize


def verify(source, incumbent, output, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    raw = load(source/"raw.json")
    ri = {r["id"]: r for r in raw}
    predictions = load(output/"predictions.json")
    pi = {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before)
    refits, scalar, probes, blends, gradient_checks = 0, 0, 0, 0, 0
    probed = set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in raw if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past, targets = [ri[id_] for id_ in ids], [ri[id_] for id_ in fold["target_ids"]]
        for name, spec in SPECS.items():
            half, drift = spec
            ps, fit = fit_predict(past, targets, spec)
            refits += 1
            assert fit == fold["fits"][name]
            teams, beta = fit["teams"], fit["parameters"]
            ix = {t: j for j, t in enumerate(teams)}
            n = len(teams)
            independent = []
            for r in targets:
                def strength(team):
                    if team not in ix:
                        return 0.
                    i = ix[team]
                    age = (date.fromisoformat(r["date"])-date.fromisoformat(fold["date"])).days/365
                    return beta[i]+(beta[2*n+i]*age if drift else 0.)
                tie = beta[-1]+sum(beta[n+ix[t]]/2 for t in (r["home_id"], r["away_id"]) if t in ix)
                gap = strength(r["home_id"])-strength(r["away_id"])+beta[-2]
                independent.append(softmax([gap/2, tie, -gap/2]).tolist())
                scalar += 1
            np.testing.assert_allclose(ps, independent, atol=1e-10, rtol=0)
            for r, p in zip(targets, ps):
                saved = pi[r["id"]]
                assert all(saved[k] == before[r["id"]][k] for k in ("label", "date", "league", "goals"))
                np.testing.assert_allclose(saved["arms"][name], p, atol=1e-10, rtol=0)
                best = np.array(before[r["id"]]["arms"]["gate_ridge3.0"])
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                for w in (.25, .5):
                    q = w*np.array(p)+(1-w)*best
                    arm = name+"_incumbent"+str(int(100*w))
                    np.testing.assert_allclose(saved["arms"][arm], q, atol=1e-12, rtol=0)
                    cond = q[[0, 2]]/q[[0, 2]].sum()
                    np.testing.assert_allclose(saved["arms"][arm+"_draw"],
                        [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]], atol=1e-12, rtol=0)
                    blends += 2
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[80, 90], xg=[30., 40.], process_statistics=[[99.]*8]*2)
                polluted, _ = fit_predict(past, changed, spec)
                np.testing.assert_allclose(polluted, ps, atol=1e-10, rtol=0)
                probes += 1
                X, T, _ = matrices(past, targets, fold["date"], drift)
                assert T.shape[1] == 3 and T.shape[2] == len(beta)
                ages = np.array([(date.fromisoformat(fold["date"])-date.fromisoformat(r["date"])).days for r in past])
                w = np.array([.25 if r["season"] != "2026" else 1. for r in past])*2**(-ages/half)
                w /= w.sum()
                y = np.array([r["label"] for r in past])
                penalty = np.r_[np.full(n, .015), np.full(n, .03),
                                np.full(n, .1) if drift else np.empty(0), .001, .001]
                def value(b):
                    z = np.einsum("ncf,f->nc", X, b)
                    return w@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])+.5*np.sum(penalty*b*b)
                def gradient(b):
                    z = np.einsum("ncf,f->nc", X, b)
                    return np.einsum("nc,ncf->f", (softmax(z, axis=1)-np.eye(3)[y])*w[:, None], X)+penalty*b
                error = check_grad(value, gradient, np.zeros(len(beta)))
                assert error < 1e-6, error
                gradient_checks += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "Davidson fits verified", flush=True)
    summary = load(output/"summary.json")
    for k, v in summarize(predictions, list(predictions[0]["arms"])).items():
        assert v == summary[k]
    save(receipt, {"status": "PASS", "complete_model_refits": refits,
        "independent_scalar_predictions": scalar, "gradient_finite_difference_checks": gradient_checks,
        "target_pollution_probes": probes, "independent_blend_checks": blends,
        "full_market_denominator": 258, "untouched_holdout": False, "production_activation": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "incumbent", "output", "receipt"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    verify(*[Path(x).resolve() for x in (a.source, a.incumbent, a.output, a.receipt)])
