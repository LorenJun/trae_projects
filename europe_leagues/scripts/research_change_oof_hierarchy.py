"""两季更早OOF分别学习平局与主客方向残差。"""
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
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from scripts.research_change_temporal_stack import vector, POLICY
from scripts.research_change_direction import summarize

SPECS = {f"oof_hierarchy_{scope}_d{dr}_a{ar}": (scope, dr, ar)
         for scope in ("probability", "state") for dr in (.3, 3.) for ar in (.3, 3.)}


def fit_predict(past, targets, spec):
    scope, draw_ridge, away_ridge = spec
    probabilities = []
    for draw, ridge in ((True, draw_ridge), (False, away_ridge)):
        train = past if draw else [r for r in past if r["label"] != 1]
        X, T = [np.array([vector(r, scope) for r in rs]) for rs in (train, targets)]
        w = np.array([.25 if r["season"] == "2025" else 1. for r in train])
        imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
        X, T = imputer.fit_transform(X), imputer.transform(T)
        scaler = StandardScaler().fit(X, sample_weight=w)
        X, T = np.c_[np.ones(len(X)), scaler.transform(X)], np.c_[np.ones(len(T)), scaler.transform(T)]
        w /= w.sum()
        y = np.array([r["label"] == (1 if draw else 2) for r in train], dtype=float)
        def offsets(rows):
            p = np.array([r["probs"]["market"] for r in rows])
            return np.log(p[:, 1]/(p[:, 0]+p[:, 2])) if draw else np.log(p[:, 2]/p[:, 0])
        offset, target_offset = offsets(train), offsets(targets)
        def objective(beta):
            z = offset+X@beta
            return (w@(np.logaddexp(0, z)-y*z)+.5*ridge*(beta@beta),
                    X.T@(w*(expit(z)-y))+ridge*beta)
        model = minimize(objective, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B")
        assert model.success
        probabilities.append(expit(target_offset+np.clip(T@model.x, -.75, .75)))
    pd, pa = probabilities
    return np.c_[(1-pd)*(1-pa), pd, (1-pd)*pa]


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    oof = json.loads((source/"oof.json").read_text())
    new = [r for r in oof if r["season"] != "2025"]
    before = {r["id"]: r for r in json.loads((incumbent/"predictions.json").read_text())}
    assert len(new) == 258 and set(before) == {r["id"] for r in new}
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in new}):
        for league in sorted({r["league"] for r in new if r["date"] == day}):
            past = [r for r in oof if r["league"] == league and r["date"] < day and r["oof_eligible"]]
            targets = [r for r in new if r["league"] == league and r["date"] == day]
            assert len(past) >= 30
            ps = {n: fit_predict(past, targets, spec) for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                base = np.array(before[r["id"]]["arms"]["gate_ridge3.0"])
                arms = {"market": r["probs"]["market"], "round22_best": base.tolist()}
                for n, p in ps.items():
                    arms[n] = p[j].tolist()
                    arms[n+"_incumbent50"] = ((p[j]+base)/2).tolist()
                    cond = p[j, [0, 2]]/p[j, [0, 2]].sum()
                    arms[n+"_incumbent_draw"] = [(1-base[1])*cond[0], base[1], (1-base[1])*cond[1]]
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), "OOF separate draw and direction complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, v in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", SPECS)):
        (output/(n+".json")).write_text(json.dumps(v, ensure_ascii=False, indent=2))
    paths = [source/"oof.json", incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_temporal_stack.py"]
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2))
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"], reverse=True)[:6],
                     indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "incumbent", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(Path(a.source).resolve(), Path(a.incumbent).resolve(), Path(a.output).resolve())
