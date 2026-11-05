"""复核联合核模型的时间校准块、全量概率与重拟合。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_joint_kernel import fit_predict, fitted, TEMPERATURES
from scipy.special import logsumexp


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    read = lambda n: json.loads((source/(n+".json")).read_text())
    hashes = read("source_hashes")
    for path, digest in hashes.items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
    feature_path = next(Path(p) for p in hashes if p.endswith("features.json"))
    features = json.loads(feature_path.read_text())
    rows, folds, summary, specs = read("predictions"), read("folds"), read("summary"), read("policy")["specs"]
    assert len(rows) == 258 and len(folds) == 88 and len({r["id"] for r in rows}) == 258
    fi = {r["id"]: r for r in features}
    before_path = feature_path.parent/"predictions.json"
    before = json.loads(before_path.read_text())
    assert {r["id"] for r in rows} == {r["id"] for r in before}
    bi = {r["id"]: r for r in before}
    for row in rows:
        for key in ("league", "date", "label", "goals", "home", "away"):
            assert row[key] == bi[row["id"]][key]
    for name, expected in summary["overall"].items():
        p = np.array([r["arms"][name] for r in rows])
        y = np.array([r["label"] for r in rows])
        assert np.isfinite(p).all() and (p > 0).all()
        np.testing.assert_allclose(p.sum(axis=1), 1., atol=1e-12)
        pred = p.argmax(axis=1)
        matrix = [[int(((y == a)&(pred == b)).sum()) for b in range(3)] for a in range(3)]
        assert matrix == expected["confusion_actual_rows"]
        assert int((y == pred).sum()) == expected["hits"]
        assert round(-np.log(p[np.arange(258), y]).mean(), 6) == expected["nll"]
        assert round(((p-np.eye(3)[y])**2).sum(axis=1).mean(), 6) == expected["brier"]
    refits, probes = 0, []
    for fold in folds:
        day, league = fold["date"], fold["league"]
        past = [r for r in features if r["league"] == league and r["date"] < day]
        assert [r["id"] for r in past] == fold["training_ids"]
        targets = [r for r in rows if r["league"] == league and r["date"] == day]
        ft = [fi[r["id"]] for r in targets]
        for n, spec in specs.items():
            p, info = fit_predict(past, ft, spec)
            refits += 2
            assert info == fold["calibration"][n]
            split = sorted({r["date"] for r in past})[-8]
            inner = [r for r in past if r["date"] < split]
            validation = [r for r in past if r["date"] >= split]
            assert info["training_ids"] == [r["id"] for r in inner]
            assert info["validation_ids"] == [r["id"] for r in validation]
            assert all(r["date"] < day for r in inner+validation)
            scores = fitted(inner, validation, spec)
            refits += 1
            y = np.array([r["label"] for r in validation])
            w = np.array([spec[3] if r["season"] == "2025" else 1. for r in validation])
            losses = {str(t): float(np.average(
                logsumexp(scores/t, axis=1)-(scores/t)[np.arange(len(y)), y],
                weights=w)) for t in TEMPERATURES}
            assert losses == info["losses"]
            assert min(TEMPERATURES, key=lambda t: (losses[str(t)], abs(t-1))) == info["temperature"]
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], atol=1e-11, rtol=0)
            for j, r in enumerate(targets):
                for weight in (.25, .5):
                    q = (1-weight)*np.array(r["arms"]["market"])+weight*np.array(p[j])
                    name = n+"_blend"+str(int(weight*100))
                    np.testing.assert_allclose(q, r["arms"][name], atol=1e-11)
                    cond = q[[0, 2]]/q[[0, 2]].sum()
                    pd = r["arms"]["round13_best"][1]
                    np.testing.assert_allclose([(1-pd)*cond[0], pd, (1-pd)*cond[1]],
                                               r["arms"][name+"_draw"], atol=1e-11)
        if league not in probes:
            spec = next(iter(specs.values()))
            mutated = [{**r, "label": 2-r["label"], "goals": [99, 88]} for r in ft]
            np.testing.assert_allclose(fit_predict(past, ft, spec)[0],
                                       fit_predict(past, mutated, spec)[0], atol=1e-12)
            probes.append(league)
        print(day, league, "kernel calibration refit PASS", flush=True)
    result = {"status": "PASS", "samples": 258, "folds": 88,
              "arms": len(summary["overall"]), "refits": refits,
              "target_score_pollution": probes, "scope": "postmatch_refetch_research"}
    assert not output.exists()
    output.write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.source, a.output)
