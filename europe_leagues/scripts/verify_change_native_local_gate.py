"""复核新季原生残差门控与显性冷启动。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_native_oof import read
from scripts.research_change_native_local_gate import fit_predict, SPECS


def verify(output, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    hashes = read(output/"source_hashes.json")
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    features, rows, folds = [read(output/(n+".json")) for n in ("features", "predictions", "folds")]
    fi = {r["id"]: r for r in features}
    assert len(features) == len(rows) == len(fi) == 258 and len(folds) == 88
    incumbent_path = next(Path(p) for p in hashes if p.endswith("round22_2026-10-31/predictions.json"))
    incumbent = {r["id"]: r for r in read(incumbent_path)}
    refits, cold, probes = 0, 0, 0
    probed = set()
    for r in features:
        np.testing.assert_equal(r["probs"]["market"], incumbent[r["id"]]["arms"]["gate_ridge3.0"])
        np.testing.assert_equal(r["actual_market"], incumbent[r["id"]]["arms"]["market"])
    for f in folds:
        past = [r for r in features if r["league"] == f["league"] and r["date"] < f["date"]]
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        inputs = [fi[r["id"]] for r in targets]
        assert f["training_ids"] == [r["id"] for r in past]
        assert f["learned"] == (len(past) >= 20)
        for n, spec in SPECS.items():
            p = fit_predict(past, inputs, spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], atol=1e-11, rtol=0)
            for r, q in zip(targets, p):
                np.testing.assert_allclose(.5*np.array(q)+.5*np.array(r["arms"]["round22_best"]),
                                           r["arms"][n+"_incumbent50"], atol=1e-12, rtol=0)
                if not f["learned"]:
                    np.testing.assert_equal(q, r["arms"]["round22_best"])
                    cold += 1
            if f["learned"]:
                refits += 1
                if f["league"] not in probed:
                    changed = [{**r, "label": 0, "goals": [99, 88], "xg": [999, 888],
                                "target_roster": ["fake"]} for r in inputs]
                    np.testing.assert_allclose(fit_predict(past, changed, spec), p, atol=1e-11, rtol=0)
                    probes += 1
        if f["learned"]:
            probed.add(f["league"])
    assert probes == 20
    y = np.array([r["label"] for r in rows])
    for n, m in read(output/"summary.json")["overall"].items():
        p = np.array([r["arms"][n] for r in rows])
        assert np.isfinite(p).all() and (p > 0).all()
        np.testing.assert_allclose(p.sum(axis=1), 1, atol=1e-12)
        pred = p.argmax(axis=1)
        assert int((pred == y).sum()) == m["hits"]
        assert round(float((pred == y).mean())*100, 4) == m["accuracy"]
        assert [[int(((y == a)&(pred == b)).sum()) for b in range(3)] for a in range(3)] == m["confusion_actual_rows"]
        assert round(float(-np.log(p[np.arange(258), y]).mean()), 6) == m["nll"]
        assert round(float(((p-np.eye(3)[y])**2).sum(axis=1).mean()), 6) == m["brier"]
    result = {"status": "PASS", "market_rows": 258, "learned_fold_refits": refits,
              "cold_start_predictions": cold, "target_pollution_probes": probes,
              "offset_slot_incumbent_binding_checked": 258,
              "production_activation": False, "model_refit_is_not_independent_algorithm": True}
    receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True)
    p.add_argument("--receipt", required=True)
    a = p.parse_args()
    verify(Path(a.output).resolve(), Path(a.receipt).resolve())
