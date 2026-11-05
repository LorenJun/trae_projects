"""用更早OOF直接优化方向效用，保留概率损失约束。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from scripts.research_change_temporal_stack import vector, POLICY
from scripts.research_change_direction import summarize

SPECS = {f"utility_{scope}_t{temperature}_r{ridge}": (scope, temperature, ridge)
         for scope in ("probability", "state") for temperature in (.25, .5)
         for ridge in (.3, 3.)}


def utility_loss(beta, X, offset, y, w, temperature, ridge):
    b = beta.reshape(3, X.shape[1])
    z = offset+X@b.T
    p, q = softmax(z, axis=1), softmax(z/temperature, axis=1)
    truth = np.eye(3)[y]
    correct = q[np.arange(len(y)), y]
    # Smooth expected direction accuracy plus proper NLL anchor, both past only.
    loss = -w@correct+.25*w@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
    delta = correct[:, None]*(q-truth)/temperature+.25*(p-truth)
    gradient = (delta*w[:, None]).T@X+ridge*b
    return loss+.5*ridge*np.sum(b*b), gradient.ravel()


def fit_predict(past, targets, spec):
    scope, temperature, ridge = spec
    X, T = np.array([vector(r, scope) for r in past]), np.array([vector(r, scope) for r in targets])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = np.c_[np.ones(len(X)), scaler.transform(X)], np.c_[np.ones(len(T)), scaler.transform(T)]
    w /= w.sum()
    y = np.array([r["label"] for r in past])
    offsets = np.log([r["probs"]["market"] for r in past])
    target_offsets = np.log([r["probs"]["market"] for r in targets])
    fitted = minimize(utility_loss, np.zeros(3*X.shape[1]),
                      args=(X, offsets, y, w, temperature, ridge), jac=True, method="L-BFGS-B")
    assert fitted.success, fitted.message
    correction = T@fitted.x.reshape(3, X.shape[1]).T
    correction -= correction.mean(axis=1, keepdims=True)
    return softmax(target_offsets+np.clip(correction, -.75, .75), axis=1)


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    oof = json.loads((source/"oof.json").read_text())
    new = [r for r in oof if r["season"] != "2025"]
    before = {r["id"]: r for r in json.loads((incumbent/"predictions.json").read_text())}
    assert len(new) == 258 and set(before) == {r["id"] for r in new}
    rows, folds = [], []
    output.mkdir()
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
        print(day, len(rows), "direction utility folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": {**POLICY, "proper_nll_anchor": .25}}
    for n, value in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", SPECS)):
        (output/(n+".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2))
    paths = [source/"oof.json", incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_temporal_stack.py"]
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2))
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                           reverse=True)[:6], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "incumbent", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(Path(a.source).resolve(), Path(a.incumbent).resolve(), Path(a.output).resolve())
