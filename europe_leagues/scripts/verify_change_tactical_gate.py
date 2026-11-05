"""战术分歧门控的逐日模型、冷启动及完整概率指标复核。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_tactical_gate import fit_predict, SPECS


def read(path):
    return json.loads(path.read_text())


def verify(output, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    for path, digest in read(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    features, rows, folds, summary = [read(output/(n+".json")) for n in ("features", "predictions", "folds", "summary")]
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(features) == 258 and len(folds) == 88
    fi = {r["id"]: r for r in features}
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
    refits, cold, probes = 0, 0, []
    for f in folds:
        past = [r for r in features if r["league"] == f["league"] and r["date"] < f["date"]]
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        assert [r["id"] for r in past] == f["training_ids"] and f["learned"] == (len(past) >= 20)
        ft = [fi[r["id"]] for r in targets]
        for name, spec in SPECS.items():
            p = fit_predict(past, ft, spec)
            np.testing.assert_allclose(p, [r["arms"][name] for r in targets], atol=1e-12)
            for j, r in enumerate(targets):
                base = np.array(r["arms"]["round22_best"])
                np.testing.assert_allclose((p[j]+base)/2, r["arms"][name+"_blend50"], atol=1e-12)
                if not f["learned"]:
                    np.testing.assert_array_equal(p[j], base)
            refits += int(f["learned"])
        if not f["learned"]:
            cold += len(targets)
        if f["league"] not in probes:
            changed = [{**r, "label": (r["label"]+1)%3, "goals": [77, 88], "xg": [99, 66]} for r in ft]
            for spec in SPECS.values():
                np.testing.assert_allclose(fit_predict(past, ft, spec), fit_predict(past, changed, spec), atol=1e-12)
            probes.append(f["league"])
        print(f["date"], f["league"], "tactical gate refit PASS", flush=True)
    result = {"status": "PASS", "samples": 258, "folds": 88, "arms": len(summary["overall"]),
              "refits": refits, "unchanged_cold_start_rows": cold,
              "target_score_pollution": probes, "production_activation": False}
    receipt.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True)
    p.add_argument("--receipt", required=True)
    a = p.parse_args()
    verify(Path(a.output).resolve(), Path(a.receipt).resolve())
