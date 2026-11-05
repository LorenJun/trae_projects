"""复核原生分层OOF的完整分母、时间边界和全部折预测。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_native_oof import read
from scripts.research_change_native_hierarchy import fit_predict, SPECS


def verify(source, output, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    for p, digest in read(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    oof, rows, folds = read(source/"joined_oof.json"), read(output/"predictions.json"), read(output/"folds.json")
    oi = {r["id"]: r for r in oof}
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    refits, probes = 0, 0
    probed = set()
    for f in folds:
        past = [r for r in oof if r["league"] == f["league"] and r["date"] < f["date"]]
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        inputs = [oi[r["id"]] for r in targets]
        assert len(past) >= 30 and f["training_ids"] == [r["id"] for r in past]
        for n, spec in SPECS.items():
            p = fit_predict(past, inputs, spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], atol=1e-11, rtol=0)
            for r, q in zip(targets, p):
                np.testing.assert_allclose(.5*q+.5*np.array(r["arms"]["round22_best"]),
                                           r["arms"][n+"_incumbent50"], atol=1e-12, rtol=0)
            refits += 1
            if f["league"] not in probed:
                mutated = [{**r, "label": 0, "goals": [88, 99], "xg": [999, 888],
                            "process_statistics": [[999]*100]*2, "target_roster": ["fake"]}
                           for r in inputs]
                np.testing.assert_allclose(fit_predict(past, mutated, spec), p, atol=1e-11, rtol=0)
                probes += 1
        probed.add(f["league"])
        print(f["date"], refits, "hierarchy refits checked", flush=True)
    assert len(probed) == 5 and probes == 40
    summary = read(output/"summary.json")
    y = np.array([r["label"] for r in rows])
    for n, m in summary["overall"].items():
        p = np.array([r["arms"][n] for r in rows])
        assert np.isfinite(p).all() and (p > 0).all()
        np.testing.assert_allclose(p.sum(axis=1), 1, atol=1e-12)
        pred = p.argmax(axis=1)
        assert int((pred == y).sum()) == m["hits"]
        assert round(float((pred == y).mean())*100, 4) == m["accuracy"]
        assert [[int(((y == a)&(pred == b)).sum()) for b in range(3)] for a in range(3)] == m["confusion_actual_rows"]
        assert round(float(-np.log(p[np.arange(258), y]).mean()), 6) == m["nll"]
        assert round(float(((p-np.eye(3)[y])**2).sum(axis=1).mean()), 6) == m["brier"]
    result = {"status": "PASS", "market_rows": 258, "fold_refits": refits,
              "binary_heads_per_refit": 2, "target_pollution_probes": probes,
              "model_refit_is_not_independent_algorithm": True,
              "production_activation": False}
    receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "output", "receipt"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    verify(Path(a.source).resolve(), Path(a.output).resolve(), Path(a.receipt).resolve())
