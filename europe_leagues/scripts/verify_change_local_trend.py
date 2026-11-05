"""以独立标量滤波复算局部变化预测，核对历史窗口与全部折。"""
import argparse
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_local_trend import build, SPECS
from scripts.research_change_joint_markets import fit_predict


def read(path):
    return json.loads(path.read_text())


def scalar(history, cutoff, q):
    if not history:
        return [np.nan]*40+[0.]
    columns = []
    for k in range(8):
        def value(r, side):
            x = r["process_statistics"][side][k] if k < 6 else r["goals"][side if k == 6 else 1-side]
            return math.log1p(x)
        level = initial = value(*history[0])
        slope, p00, p01, p10, p11, innovation = 0., 1., 0., 0., 1., 0.
        previous = date.fromisoformat(history[0][0]["date"])
        for r, side in history[1:]:
            current = date.fromisoformat(r["date"])
            step = min(12., max(1/7, (current-previous).days/7))
            level += step*slope
            a = p00+step*(p01+p10)+step*step*p11+q*step
            b, c, d = p01+step*p11, p10+step*p11, p11+q*step/10
            innovation = value(r, side)-level
            g0, g1 = a/(a+1), c/(a+1)
            level += g0*innovation
            slope = max(-.25, min(.25, slope+g1*innovation))
            p00, p01, p10, p11 = a-g0*a, b-g0*b, c-g1*a, d-g1*b
            previous = current
        step = min(12., max(1/7, (date.fromisoformat(cutoff)-previous).days/7))
        prediction = level+step*slope
        variance = p00+step*(p01+p10)+step*step*p11+q*step
        columns.append([prediction, slope, prediction-initial, innovation, math.sqrt(max(0, variance))])
    return [v[k] for k in range(5) for v in columns]+[len(history)/14]


def verify(raw_source, source, output, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    for p, digest in read(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    raw, original = read(raw_source/"raw.json"), read(source/"features.json")
    features = read(output/"features_by_q.json")
    original_index = {r["id"]: r for r in original}
    scalar_checks, probes = 0, 0
    for qtext, data in features.items():
        q = float(qtext)
        assert len(data) == 1433
        probed = set()
        for r in data:
            vectors, dependencies = [], []
            gap = 2 if r["season"] == "2025" else 1
            for team in (r["home_id"], r["away_id"]):
                history = [(a, int(a["away_id"] == team)) for a in raw if
                    a["league"] == r["league"] and team in (a["home_id"], a["away_id"]) and
                    (date.fromisoformat(r["date"])-date.fromisoformat(a["date"])).days >= gap]
                history.sort(key=lambda a: (a[0]["date"], a[0]["id"]))
                history = history[-14:]
                vectors.append(scalar(history, r["date"], q))
                dependencies.append([a["id"] for a, _ in history])
            extra = [a-b for a, b in zip(*vectors)]+[(a+b)/2 for a, b in zip(*vectors)]
            np.testing.assert_allclose(extra, r["trend_features"], atol=1e-11, rtol=0, equal_nan=True)
            assert dependencies == r["trend_dependency_ids"]
            np.testing.assert_equal(r["style_features"][:40], original_index[r["id"]]["style_features"])
            np.testing.assert_equal(r["style_features"][40:], r["trend_features"])
            scalar_checks += 1
            if r["season"] == "2026" and r["league"] not in probed:
                changed = [{**a, "process_statistics": [[999]*8]*2, "goals": [99, 88]}
                           if a["date"] >= r["date"] else a for a in raw]
                rebuilt = build(changed, [original_index[r["id"]]], q)[0]
                np.testing.assert_equal(rebuilt["trend_features"], r["trend_features"])
                probes += 1
                probed.add(r["league"])
    assert probes == 10
    rows, folds, summary = [read(output/(n+".json")) for n in ("predictions", "folds", "summary")]
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    refits = 0
    for f in folds:
        targets = [r for r in rows if r["id"] in f["target_ids"]]
        assert [r["id"] for r in targets] == f["target_ids"]
        for n, (q, ridge) in SPECS.items():
            data = features[str(q)]
            past = [r for r in data if r["league"] == f["league"] and r["date"] < f["date"]]
            inputs = [r for r in data if r["id"] in f["target_ids"]]
            assert f["training_ids"] == [r["id"] for r in past]
            p = fit_predict(past, inputs, ("offset", "joint", ridge, .25))
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], atol=1e-11, rtol=0)
            for r, prediction in zip(targets, p):
                np.testing.assert_allclose(.5*np.array(prediction)+.5*np.array(r["arms"]["round22_best"]),
                                           r["arms"][n+"_incumbent50"], atol=1e-12, rtol=0)
            refits += 1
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
    result = {"status": "PASS", "scalar_state_checks": scalar_checks, "future_raw_pollution_probes": probes,
              "fold_refits": refits, "market_rows": 258, "production_activation": False,
              "model_refit_is_not_independent_algorithm": True}
    receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("raw-source", "source", "output", "receipt"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    verify(Path(a.raw_source).resolve(), Path(a.source).resolve(),
           Path(a.output).resolve(), Path(a.receipt).resolve())
