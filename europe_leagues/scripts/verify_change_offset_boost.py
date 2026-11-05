"""市场初值树残差的概率、完整逐日拟合与目标污染复核。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_offset_boost import fit_predict, MarketPrior, SPECS


def read(path):
    return json.loads(path.read_text())


def verify(source, output, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    for path, digest in read(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    features, rows, folds, summary = read(source/"features.json"), read(output/"predictions.json"), read(output/"folds.json"), read(output/"summary.json")
    fi = {r["id"]: r for r in features}
    assert len(fi) == len(features) == 1433 and len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    initial = np.array([r["market_features"][:3] for r in features])
    np.testing.assert_allclose(initial, [r["arms"]["market"] for r in features], atol=1e-12)
    prior = MarketPrior().fit(initial, [r["label"] for r in features])
    np.testing.assert_allclose(prior.predict_proba(initial), initial, atol=1e-12)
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
        past = [r for r in features if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert [r["id"] for r in past] == fold["training_ids"]
        targets = [r for r in rows if r["league"] == fold["league"] and r["date"] == fold["date"]]
        raw_targets = [fi[r["id"]] for r in targets]
        for name, spec in SPECS.items():
            p = fit_predict(past, raw_targets, spec)
            np.testing.assert_allclose(p, [r["arms"][name] for r in targets], atol=1e-12)
            refits += 1
            for j, r in enumerate(targets):
                base, market = np.array(r["arms"]["round22_best"]), np.array(r["arms"]["market"])
                np.testing.assert_allclose((p[j]+base)/2, r["arms"][name+"_incumbent50"], atol=1e-12)
                np.testing.assert_allclose((p[j]+market)/2, r["arms"][name+"_market50"], atol=1e-12)
                cond = p[j, [0, 2]]/sum(p[j, [0, 2]])
                np.testing.assert_allclose([(1-base[1])*cond[0], base[1], (1-base[1])*cond[1]],
                                           r["arms"][name+"_incumbent_draw"], atol=1e-12)
        if fold["league"] not in probes:
            changed = [{**r, "label": (r["label"]+1)%3, "goals": [88, 99], "xg": [77, 66]}
                       for r in raw_targets]
            for scope in ("market", "joint"):
                np.testing.assert_allclose(fit_predict(past, changed, (scope, 2, .04)),
                                           fit_predict(past, raw_targets, (scope, 2, .04)), atol=1e-12)
            probes.append(fold["league"])
        print(fold["date"], fold["league"], "market offset boost refit PASS", flush=True)
    result = {"status": "PASS", "samples": len(rows), "folds": len(folds),
              "arms": len(summary["overall"]), "refits": refits,
              "market_initial_probability_rows": len(initial),
              "target_pollution_leagues": probes, "production_activation": False}
    receipt.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "output", "receipt"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    verify(Path(a.source).resolve(), Path(a.output).resolve(), Path(a.receipt).resolve())
