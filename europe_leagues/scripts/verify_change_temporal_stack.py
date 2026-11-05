"""逐折复核两季OOF，并用独立组合算式重建预测。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from scripts.research_change_joint_markets import fit_predict
from scripts.research_change_temporal_stack import BASES, stack_predict


def read(path):
    return json.loads(path.read_text())


def independent_meta(past, target, ridge, scope, objective):
    def row(r):
        p = r["probs"]["market"]
        v = list(p)+[max(p), abs(p[0]-p[2])]
        for n in BASES:
            q = r["probs"][n]
            v += [np.log(q[i]/p[i]) for i in range(3)]
            v.append(float(np.argmax(q) != np.argmax(p)))
        if scope == "state":
            v += r["market_features"][3:15]+r["workload_features"][26:39]
        return v
    X, T = np.array([row(r) for r in past]), np.array([row(r) for r in target])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = np.c_[np.ones(len(X)), scaler.transform(X)], np.c_[np.ones(len(T)), scaler.transform(T)]
    w /= sum(w)
    y = np.array([r["label"] for r in past])
    competitors = np.array([[c for c in range(3) if c != label] for label in y])
    indices = np.arange(len(y))
    offset = np.log([r["probs"]["market"] for r in past])
    target_offset = np.log([r["probs"]["market"] for r in target])
    def objective_fn(beta):
        b = beta.reshape(3, X.shape[1])
        z = offset+X@b.T
        truth = np.eye(3)[y]
        if objective == "nll":
            loss = np.dot(w, logsumexp(z, axis=1)-np.sum(truth*z, axis=1))
            derivative = softmax(z, axis=1)-truth
        else:
            # Independent two-competitor construction, rather than masked classes.
            margins = np.c_[np.zeros(len(y)),
                            z[indices[:, None], competitors]-z[indices, y, None]+.2]
            loss = np.dot(w, logsumexp(margins, axis=1))
            probabilities = softmax(margins, axis=1)[:, 1:]
            derivative = np.zeros_like(z)
            derivative[indices[:, None], competitors] = probabilities
            derivative[indices, y] = -probabilities.sum(axis=1)
        gradient = (derivative*w[:, None]).T@X+ridge*b
        return loss+.5*ridge*float(np.sum(b*b)), gradient.ravel()
    fit = minimize(objective_fn, np.zeros(3*X.shape[1]), method="L-BFGS-B", jac=True)
    assert fit.success
    delta = T@fit.x.reshape(3, X.shape[1]).T
    delta -= np.mean(delta, axis=1)[:, None]
    return softmax(target_offset+np.clip(delta, -.75, .75), axis=1)


def verify(source, output, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    for path, digest in read(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    features = read(source/"features.json")
    oof = read(output/"oof.json")
    oi = {r["id"]: r for r in oof}
    assert len(oof) == len(features) == len(oi) == 1433
    base_refits = 0
    for f in read(output/"base_folds.json"):
        past = [r for r in features if r["league"] == f["league"] and r["date"] < f["date"]]
        targets = [r for r in features if r["league"] == f["league"] and r["date"] == f["date"]]
        assert f["training_ids"] == [r["id"] for r in past]
        assert f["target_ids"] == [r["id"] for r in targets]
        ready = len(past) >= 30 and len({r["label"] for r in past}) == 3
        assert ready == f["learned"]
        for r in targets:
            assert oi[r["id"]]["oof_eligible"] == ready
            for k, v in r.items():
                np.testing.assert_equal(oi[r["id"]][k], v)
            if not ready:
                assert list(oi[r["id"]]["probs"]) == ["market"]
        if ready:
            for n, spec in BASES.items():
                p = fit_predict(past, targets, spec)
                np.testing.assert_allclose(p, [oi[r["id"]]["probs"][n] for r in targets],
                                           atol=1e-11, rtol=0)
                base_refits += 1
        if base_refits % 100 == 0:
            print(f["date"], base_refits, "base OOF refits checked", flush=True)
    rows, folds, summary = [read(output/(n+".json")) for n in ("predictions", "folds", "summary")]
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    y = np.array([r["label"] for r in rows])
    for n, metrics in summary["overall"].items():
        p = np.array([r["arms"][n] for r in rows])
        assert np.isfinite(p).all() and (p > 0).all()
        np.testing.assert_allclose(p.sum(axis=1), 1., atol=1e-12)
        prediction = p.argmax(axis=1)
        assert int((prediction == y).sum()) == metrics["hits"]
        assert round(float((prediction == y).mean())*100, 4) == metrics["accuracy"]
        assert [[int(((y == a)&(prediction == b)).sum()) for b in range(3)] for a in range(3)] == metrics["confusion_actual_rows"]
        assert round(float(-np.log(p[np.arange(258), y]).mean()), 6) == metrics["nll"]
        assert round(float(((p-np.eye(3)[y])**2).sum(axis=1).mean()), 6) == metrics["brier"]
    meta_refits, probes = 0, []
    for f in folds:
        past = [r for r in oof if r["league"] == f["league"] and r["date"] < f["date"] and r["oof_eligible"]]
        assert [r["id"] for r in past] == f["training_ids"] and len(past) >= 30
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        target_oof = [oi[r["id"]] for r in targets]
        for name, spec in read(output/"specs.json").items():
            p = independent_meta(past, target_oof, *spec)
            np.testing.assert_allclose(p, [r["arms"][name] for r in targets], atol=1e-9, rtol=0)
            for j, r in enumerate(targets):
                base = np.array(r["arms"]["round22_best"])
                np.testing.assert_allclose((p[j]+base)/2, r["arms"][name+"_incumbent50"], atol=1e-9)
                cond = p[j, [0, 2]]/p[j, [0, 2]].sum()
                np.testing.assert_allclose([(1-base[1])*cond[0], base[1], (1-base[1])*cond[1]],
                                           r["arms"][name+"_incumbent_draw"], atol=1e-9)
            meta_refits += 1
        if f["league"] not in probes:
            changed = [{**r, "label": (r["label"]+1)%3, "goals": [77, 88], "xg": [99, 99]} for r in target_oof]
            for scope in ("probability", "state"):
                np.testing.assert_allclose(stack_predict(past, changed, .3, scope),
                                           stack_predict(past, target_oof, .3, scope), atol=1e-12)
            probes.append(f["league"])
        print(f["date"], f["league"], "independent meta refit PASS", flush=True)
    result = {"status": "PASS", "base_rows": len(oof),
              "eligible_oof_rows": sum(r["oof_eligible"] for r in oof),
              "base_refits": base_refits, "independent_meta_refits": meta_refits,
              "samples": len(rows), "arms": len(summary["overall"]),
              "target_pollution_leagues": probes, "same_day_excluded": True,
              "production_activation": False}
    receipt.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "output", "receipt"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    verify(Path(a.source).resolve(), Path(a.output).resolve(), Path(a.receipt).resolve())
