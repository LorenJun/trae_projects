"""更早样本外误差训练候选正确率，固定深度树学习独立信号取舍。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import softmax
from sklearn.ensemble import ExtraTreesRegressor
from scripts.research_change_native_oof import read, prepare, meta_vector, POLICY
from scripts.research_change_direction import summarize

SPECS = {f"selector_{scope}_leaf{leaf}": (scope, leaf)
         for scope in ("probability", "state") for leaf in (25, 50)}


def fit_predict(past, targets, spec):
    scope, leaf = spec
    names = sorted(past[0]["probs"])
    assert all(sorted(r["probs"]) == names for r in past+targets)
    X, T, w = prepare(past, targets, lambda r: meta_vector(r, scope))
    y = np.array([[int(np.argmax(r["probs"][n]) == r["label"]) for n in names] for r in past])
    model = ExtraTreesRegressor(n_estimators=100, max_depth=3, min_samples_leaf=leaf,
                                random_state=731, n_jobs=1)
    model.fit(X, y, sample_weight=w)
    estimated = model.predict(T)
    candidates = np.array([[r["probs"][n] for n in names] for r in targets])
    chosen = estimated.argmax(axis=1)
    hard = candidates[np.arange(len(targets)), chosen]
    weights = softmax(estimated/.1, axis=1)
    mixture = np.sum(candidates*weights[:, :, None], axis=1)
    evidence = [{"names": names, "estimated_correctness": e.tolist(),
                 "chosen": names[k], "soft_weights": sw.tolist()}
                for e, k, sw in zip(estimated, chosen, weights)]
    return hard, mixture, evidence


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    oof = read(source/"joined_oof.json")
    before = {r["id"]: r for r in read(incumbent/"predictions.json")}
    new = [r for r in oof if r["id"] in before]
    assert len(new) == 258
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
                choices = {}
                for n, (hard, mixture, evidence) in ps.items():
                    choices[n] = evidence[j]
                    for kind, q in (("hard", hard[j]), ("soft", mixture[j])):
                        arms[n+"_"+kind] = q.tolist()
                        arms[n+"_"+kind+"_incumbent50"] = (.5*q+.5*base).tolist()
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms, "choices": choices})
        print(day, len(rows), "native correctness selection complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "candidate_selection": "past_oof_correctness_only",
               "tie_break": "fixed_lexicographic_candidate_order"}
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
