"""用原生与市场两季OOF分别学习平局和非平局方向。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scripts.research_change_native_oof import read, prepare, meta_vector, POLICY
from scripts.research_change_direction import summarize

SPECS = {f"native_hierarchy_{scope}_d{dr}_a{ar}": (scope, dr, ar)
         for scope in ("probability", "state") for dr in (.3, 3.) for ar in (.3, 3.)}


def fit_predict(past, targets, spec):
    scope, draw_ridge, away_ridge = spec
    result = []
    for draw, ridge in ((True, draw_ridge), (False, away_ridge)):
        train = past if draw else [r for r in past if r["label"] != 1]
        X, T, w = prepare(train, targets, lambda r: meta_vector(r, scope))
        X, T = np.c_[np.ones(len(X)), X], np.c_[np.ones(len(T)), T]
        w /= w.sum()
        y = np.array([r["label"] == (1 if draw else 2) for r in train], dtype=float)
        def offset(rows):
            p = np.array([r["probs"]["market"] for r in rows])
            return np.log(p[:, 1]/(p[:, 0]+p[:, 2])) if draw else np.log(p[:, 2]/p[:, 0])
        base, target_base = offset(train), offset(targets)
        def loss(beta):
            z = base+X@beta
            return w@(np.logaddexp(0, z)-y*z)+.5*ridge*(beta@beta), X.T@(w*(expit(z)-y))+ridge*beta
        model = minimize(loss, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B")
        assert model.success, model.message
        result.append(expit(target_base+np.clip(T@model.x, -.75, .75)))
    pd, pa = result
    return np.c_[(1-pd)*(1-pa), pd, (1-pd)*pa]


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    oof = read(source/"joined_oof.json")
    previous = read(source/"predictions.json")
    before = {r["id"]: r for r in read(incumbent/"predictions.json")}
    new = [r for r in oof if r["id"] in before]
    assert len(new) == len(previous) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in new}):
        for league in sorted({r["league"] for r in new if r["date"] == day}):
            past = [r for r in oof if r["league"] == league and r["date"] < day]
            targets = [r for r in new if r["league"] == league and r["date"] == day]
            assert len(past) >= 30
            ps = {n: fit_predict(past, targets, spec) for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                base = np.array(before[r["id"]]["arms"]["gate_ridge3.0"])
                arms = {"market": r["probs"]["market"], "round22_best": base.tolist()}
                for n, p in ps.items():
                    arms[n] = p[j].tolist()
                    arms[n+"_incumbent50"] = (.5*p[j]+.5*base).tolist()
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), "native hierarchy complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, v in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", SPECS)):
        (output/(n+".json")).write_text(json.dumps(v, ensure_ascii=False, indent=2))
    paths = [source/"joined_oof.json", incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_native_oof.py"]
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2))
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"], reverse=True)[:6],
                     indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "incumbent", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(Path(a.source).resolve(), Path(a.incumbent).resolve(), Path(a.output).resolve())
