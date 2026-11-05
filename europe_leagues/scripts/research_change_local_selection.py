"""基于更早OOF的局部状态非线性残差与方向正确率选择。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from scripts.research_change_temporal_stack import vector, BASES, POLICY
from scripts.research_change_direction import summarize

SPECS = {f"local_{scope}_{kind}_{size}": (scope, kind, size)
         for scope in ("probability", "state")
         for kind, sizes in (("boost", (3, 7)), ("extra", (30, 60)), ("selector", (3, 7)))
         for size in sizes}


def fit_predict(past, targets, spec):
    scope, kind, size = spec
    X, T = np.array([vector(r, scope) for r in past]), np.array([vector(r, scope) for r in targets])
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    y = np.array([r["label"] for r in past])
    if kind == "extra":
        model = ExtraTreesClassifier(n_estimators=160, min_samples_leaf=size,
                                     max_features=.7, n_jobs=1, random_state=731)
    else:
        model = HistGradientBoostingClassifier(max_iter=100, learning_rate=.04,
                    max_leaf_nodes=size, min_samples_leaf=25, l2_regularization=10.,
                    early_stopping=False, random_state=731)
    if kind != "selector":
        model.fit(X, y, sample_weight=w)
        learned = model.predict_proba(T)
        p = np.full((len(T), 3), 1e-8)
        p[:, model.classes_] = learned
        p /= p.sum(axis=1, keepdims=True)
        return p, {}
    names = ["market"]+list(BASES)
    indices = np.eye(len(names))
    candidate_X, candidate_y, candidate_w = [], [], []
    for i, r in enumerate(past):
        for n, name in enumerate(names):
            probability = np.array(r["probs"][name])
            # Action and its forecast are observable before kickoff.
            candidate_X.append(np.r_[X[i], indices[n], probability])
            candidate_y.append(int(probability.argmax() == y[i]))
            candidate_w.append(w[i]/len(names))
    model.fit(candidate_X, candidate_y, sample_weight=candidate_w)
    tx = [np.r_[T[i], indices[n], r["probs"][name]]
          for i, r in enumerate(targets) for n, name in enumerate(names)]
    success = model.predict_proba(tx)[:, list(model.classes_).index(1)].reshape(len(T), len(names))
    chosen = success.argmax(axis=1)
    p = np.array([r["probs"][names[i]] for r, i in zip(targets, chosen)])
    return p, {"candidates": names, "estimated_correctness": success.tolist(),
               "chosen": [names[i] for i in chosen]}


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
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "selection": {n: info for n, (_, info) in ps.items() if info}})
            for j, r in enumerate(targets):
                base = np.array(before[r["id"]]["arms"]["gate_ridge3.0"])
                market = np.array(r["probs"]["market"])
                arms = {"market": market.tolist(), "round22_best": base.tolist()}
                for name, (p, _) in ps.items():
                    arms[name] = p[j].tolist()
                    arms[name+"_market50"] = ((p[j]+market)/2).tolist()
                    arms[name+"_incumbent50"] = ((p[j]+base)/2).tolist()
                    cond = p[j, [0, 2]]/p[j, [0, 2]].sum()
                    arms[name+"_incumbent_draw"] = [(1-base[1])*cond[0], base[1], (1-base[1])*cond[1]]
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), "local-state selector evaluated", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, value in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", SPECS)):
        (output/(n+".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2))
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
