"""方向效用：独立标量损失、数值梯度、完整逐日重拟合。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import logsumexp
from scripts.research_change_top1_utility import fit_predict, utility_loss, SPECS


def read(path):
    return json.loads(path.read_text())


def check_gradient():
    rng = np.random.default_rng(731)
    X, offset = rng.normal(size=(11, 5)), rng.normal(size=(11, 3))
    y = rng.integers(0, 3, 11)
    w = rng.random(11)
    w /= w.sum()
    beta = rng.normal(size=15)*.08
    checks = 0
    for temperature in (.25, .5):
        for ridge in (.3, 3.):
            def independent_loss(b):
                result = .5*ridge*sum(float(v)**2 for v in b)
                matrix = b.reshape(3, 5)
                for j in range(len(y)):
                    z = [offset[j, c]+sum(X[j, k]*matrix[c, k] for k in range(5)) for c in range(3)]
                    scaled = [v/temperature for v in z]
                    correct = np.exp(scaled[y[j]]-logsumexp(scaled))
                    result += w[j]*(-correct+.25*(logsumexp(z)-z[y[j]]))
                return result
            value, grad = utility_loss(beta, X, offset, y, w, temperature, ridge)
            np.testing.assert_allclose(value, independent_loss(beta), atol=1e-12)
            numeric = []
            for k in range(len(beta)):
                delta = np.zeros(len(beta))
                delta[k] = 1e-6
                numeric.append((independent_loss(beta+delta)-independent_loss(beta-delta))/2e-6)
            np.testing.assert_allclose(grad, numeric, atol=1e-8)
            checks += len(beta)
    return checks


def verify(source, output, receipt, hierarchy=False):
    assert receipt.parent.is_dir() and not receipt.exists()
    gradients = check_gradient() if not hierarchy else 0
    predictor, specs = fit_predict, SPECS
    if hierarchy:
        from scripts.research_change_oof_hierarchy import fit_predict as predictor, SPECS as specs
    for path, digest in read(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    oof, rows, folds, summary = read(source/"oof.json"), read(output/"predictions.json"), read(output/"folds.json"), read(output/"summary.json")
    oi = {r["id"]: r for r in oof}
    assert len(oof) == 1433 and len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    y = np.array([r["label"] for r in rows])
    for name, metrics in summary["overall"].items():
        p = np.array([r["arms"][name] for r in rows])
        assert np.isfinite(p).all() and (p > 0).all()
        np.testing.assert_allclose(p.sum(axis=1), 1., atol=1e-12)
        pred = p.argmax(axis=1)
        assert int((pred == y).sum()) == metrics["hits"]
        assert round(float((pred == y).mean())*100, 4) == metrics["accuracy"]
        assert [[int(((y == a)&(pred == b)).sum()) for b in range(3)] for a in range(3)] == metrics["confusion_actual_rows"]
        assert round(float(-np.log(p[np.arange(258), y]).mean()), 6) == metrics["nll"]
        assert round(float(((p-np.eye(3)[y])**2).sum(axis=1).mean()), 6) == metrics["brier"]
    refits, probes = 0, []
    for fold in folds:
        past = [r for r in oof if r["league"] == fold["league"] and r["date"] < fold["date"] and r["oof_eligible"]]
        assert [r["id"] for r in past] == fold["training_ids"]
        targets = [r for r in rows if r["league"] == fold["league"] and r["date"] == fold["date"]]
        raw_targets = [oi[r["id"]] for r in targets]
        for name, spec in specs.items():
            p = predictor(past, raw_targets, spec)
            np.testing.assert_allclose(p, [r["arms"][name] for r in targets], atol=1e-12)
            refits += 1
            for j, r in enumerate(targets):
                base = np.array(r["arms"]["round22_best"])
                np.testing.assert_allclose((p[j]+base)/2, r["arms"][name+"_incumbent50"], atol=1e-12)
                cond = p[j, [0, 2]]/sum(p[j, [0, 2]])
                np.testing.assert_allclose([(1-base[1])*cond[0], base[1], (1-base[1])*cond[1]],
                                           r["arms"][name+"_incumbent_draw"], atol=1e-12)
        if fold["league"] not in probes:
            changed = [{**r, "label": (r["label"]+1)%3, "goals": [88, 99], "xg": [77, 66]}
                       for r in raw_targets]
            probe_specs = (("state", .3, 3.), ("probability", 3., .3)) if hierarchy else (
                ("state", .25, .3), ("probability", .5, 3.))
            for spec in probe_specs:
                np.testing.assert_allclose(predictor(past, changed, spec),
                                           predictor(past, raw_targets, spec), atol=1e-12)
            probes.append(fold["league"])
        print(fold["date"], fold["league"], "direction utility refit PASS", flush=True)
    result = {"status": "PASS", "samples": len(rows), "folds": len(folds),
              "arms": len(summary["overall"]), "refits": refits,
              "independent_numeric_gradient_components": gradients,
              "target_pollution_leagues": probes, "production_activation": False}
    receipt.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "output", "receipt"):
        p.add_argument("--"+n, required=True)
    p.add_argument("--hierarchy", action="store_true")
    a = p.parse_args()
    verify(Path(a.source).resolve(), Path(a.output).resolve(), Path(a.receipt).resolve(), a.hierarchy)
