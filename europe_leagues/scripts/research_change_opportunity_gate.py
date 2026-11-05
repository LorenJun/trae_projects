"""仅凭更早逐日预测学习机会模型与盘口的分歧残差。"""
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
from sklearn.preprocessing import StandardScaler
from scripts.research_change_direction import summarize

POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "production_activation": False, "scope": "posthoc_research",
          "minimum_prior_oof_rows": 20, "maximum_logit_correction": .6,
          "base": "round13_best", "ridge": [.3, 1., 3.]}
CANDIDATES = [
    ("round13_best", "16", "round13_best"),
    ("shots", "16", "shots_boost_only_blend50_draw"),
    ("roster", "19", "roster_linear03_blend25_draw"),
    ("compact", "20", "compact_shot_linear003_blend25_draw"),
    ("graph", "21", "graph_mixed180_blend25_draw")]


def design(r):
    base = np.array(r["probs"]["round13_best"])
    vectors = []
    for name, _, _ in CANDIDATES[1:]:
        p = np.array(r["probs"][name])
        vectors.extend((np.log(p)-np.log(base)).tolist())
        vectors.append(float(p.argmax() != base.argmax()))
    vectors.extend(base.tolist())
    vectors.extend([max(base), abs(base[0]-base[2])])
    return vectors


def fit_predict(past, targets, ridge):
    X, T = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
    scaler = StandardScaler().fit(X)
    X = np.c_[np.ones(len(X)), scaler.transform(X)]
    T = np.c_[np.ones(len(T)), scaler.transform(T)]
    y = np.array([r["label"] for r in past])
    offset = np.log([r["probs"]["round13_best"] for r in past])
    target_offset = np.log([r["probs"]["round13_best"] for r in targets])
    def objective(flat):
        b = flat.reshape(3, X.shape[1])
        logits = offset+X@b.T
        truth = np.eye(3)[y]
        grad = (softmax(logits, axis=1)-truth).T@X/len(X)+ridge*b
        loss = np.mean(logsumexp(logits, axis=1)-logits[np.arange(len(y)), y])
        return loss+.5*ridge*np.sum(b*b), grad.ravel()
    result = minimize(objective, np.zeros(3*X.shape[1]), method="L-BFGS-B", jac=True)
    assert result.success
    correction = T@result.x.reshape(3, X.shape[1]).T
    correction -= correction.mean(axis=1, keepdims=True)
    correction = np.clip(correction, -POLICY["maximum_logit_correction"],
                         POLICY["maximum_logit_correction"])
    return softmax(target_offset+correction, axis=1).tolist()


def run(root, output):
    root, output = Path(root).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    paths = {n: root/("change_direction_round"+n+"_2026-10-31")/"predictions.json"
             for n in ("16", "19", "20", "21")}
    indexed = {n: {r["id"]: r for r in json.loads(p.read_text())} for n, p in paths.items()}
    assert all(len(v) == 258 and set(v) == set(indexed["16"]) for v in indexed.values())
    rows = []
    for r in indexed["16"].values():
        for ix in indexed.values():
            assert all(r[k] == ix[r["id"]][k] for k in ("date", "league", "goals", "label"))
        rows.append({**r, "probs": {name: indexed[n][r["id"]]["arms"][arm]
                                  for name, n, arm in CANDIDATES}})
    output.mkdir()
    results, folds = [], []
    for day in sorted({r["date"] for r in rows}):
        for league in sorted({r["league"] for r in rows if r["date"] == day}):
            past = [r for r in rows if r["league"] == league and r["date"] < day]
            targets = [r for r in rows if r["league"] == league and r["date"] == day]
            ps = {str(ridge): (fit_predict(past, targets, ridge) if len(past) >= 20 else
                              [r["probs"]["round13_best"] for r in targets])
                  for ridge in POLICY["ridge"]}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "fit": len(past) >= 20})
            for j, r in enumerate(targets):
                arms = {"market": r["arms"]["market"], **r["probs"]}
                for name, p in ps.items():
                    arms["gate_ridge"+name] = p[j]
                for weight in (.25, .5, .75):
                    arms["shots_best_mix"+str(weight)] = (
                        (1-weight)*np.array(r["probs"]["round13_best"])+
                        weight*np.array(r["probs"]["shots"])).tolist()
                arms["opportunity_average"] = np.mean(
                    [r["probs"][name] for name, _, _ in CANDIDATES], axis=0).tolist()
                results.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")},
                    "probs": r["probs"], "arms": arms})
    summary = {**summarize(results, list(results[0]["arms"])), "policy": POLICY}
    for n, data in (("predictions", results), ("folds", folds), ("summary", summary),
                    ("policy", POLICY)):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    paths["source"] = Path(__file__)
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths.values()}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:6], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.root, a.output)
