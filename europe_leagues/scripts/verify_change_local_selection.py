"""局部选择器：更早OOF、方向正确标签、概率输出与完整重拟合复核。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_local_selection import fit_predict, SPECS


def read(path):
    return json.loads(path.read_text())


def verify(source, output, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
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
    refits, probes, selector_checks = 0, [], 0
    for fold in folds:
        past = [r for r in oof if r["league"] == fold["league"] and r["date"] < fold["date"] and r["oof_eligible"]]
        assert [r["id"] for r in past] == fold["training_ids"]
        targets = [r for r in rows if r["league"] == fold["league"] and r["date"] == fold["date"]]
        raw_targets = [oi[r["id"]] for r in targets]
        for n, spec in SPECS.items():
            p, info = fit_predict(past, raw_targets, spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], atol=1e-12)
            refits += 1
            if info:
                assert info == fold["selection"][n]
                success = np.array(info["estimated_correctness"])
                assert ((success >= 0)&(success <= 1)).all()
                chosen = [info["candidates"][i] for i in success.argmax(axis=1)]
                assert chosen == info["chosen"]
                for j, r in enumerate(raw_targets):
                    np.testing.assert_allclose(p[j], r["probs"][chosen[j]], atol=1e-12)
                    selector_checks += 1
            for j, r in enumerate(targets):
                market, base = np.array(r["arms"]["market"]), np.array(r["arms"]["round22_best"])
                np.testing.assert_allclose((market+p[j])/2, r["arms"][n+"_market50"], atol=1e-12)
                np.testing.assert_allclose((base+p[j])/2, r["arms"][n+"_incumbent50"], atol=1e-12)
                cond = p[j, [0, 2]]/sum(p[j, [0, 2]])
                np.testing.assert_allclose([(1-base[1])*cond[0], base[1], (1-base[1])*cond[1]],
                                           r["arms"][n+"_incumbent_draw"], atol=1e-12)
        if fold["league"] not in probes:
            changed = [{**r, "label": (r["label"]+1)%3, "goals": [88, 99], "xg": [77, 66]}
                       for r in raw_targets]
            for kind, size in (("boost", 3), ("extra", 30), ("selector", 3)):
                np.testing.assert_allclose(fit_predict(past, changed, ("state", kind, size))[0],
                                           fit_predict(past, raw_targets, ("state", kind, size))[0], atol=1e-12)
            probes.append(fold["league"])
        print(fold["date"], fold["league"], "local selection refit PASS", flush=True)
    result = {"status": "PASS", "samples": len(rows), "folds": len(folds),
              "arms": len(summary["overall"]), "refits": refits,
              "independent_selector_choice_checks": selector_checks,
              "target_pollution_leagues": probes, "production_activation": False}
    receipt.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "output", "receipt"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    verify(Path(a.source).resolve(), Path(a.output).resolve(), Path(a.receipt).resolve())
