"""真实三盘与变化状态的非线性分类，概率只由过去时间块校准。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import softmax, logsumexp
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from scripts.research_change_joint_markets import design
from scripts.research_change_direction import summarize

SPECS = {f"kernel_{scope}_c{c}_w{w}": ("rbf", scope, c, w)
         for scope in ("market", "joint") for c in (.3, 1., 3.) for w in (.25, 1.)}
TEMPERATURES = (.5, 1., 2., 4.)
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "probability_crossvalidation": False, "temperature_candidates": TEMPERATURES,
          "calibration": "last_8_past_dates_temporal_block_temperature",
          "missing_policy": "past_only_median_and_indicator",
          "target_label_consumed": False, "production_activation": False,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "scope": "postmatch_refetch_research"}


def fitted(past, targets, spec):
    kernel, scope, c, weight = spec
    X = np.array([design(r, scope) for r in past])
    T = np.array([design(r, scope) for r in targets])
    w = np.array([weight if r["season"] == "2025" else 1. for r in past])
    y = np.array([r["label"] for r in past])
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    scaler = StandardScaler().fit(X, sample_weight=w)
    model = SVC(kernel=kernel, C=c, probability=False,
                decision_function_shape="ovr", break_ties=True)
    model.fit(scaler.transform(X), y, sample_weight=w)
    assert model.classes_.tolist() == [0, 1, 2]
    scores = model.decision_function(scaler.transform(T))
    assert scores.argmax(axis=1).tolist() == model.predict(scaler.transform(T)).tolist()
    return scores


def fit_predict(past, targets, spec):
    dates = sorted({r["date"] for r in past})
    split = dates[-8]
    inner = [r for r in past if r["date"] < split]
    validation = [r for r in past if r["date"] >= split]
    assert len(inner) >= 20 and len({r["label"] for r in inner}) == 3
    scores = fitted(inner, validation, spec)
    y = np.array([r["label"] for r in validation])
    w = np.array([spec[3] if r["season"] == "2025" else 1. for r in validation])
    losses = {}
    for t in TEMPERATURES:
        z = scores/t
        losses[str(t)] = float(np.average(
            logsumexp(z, axis=1)-z[np.arange(len(y)), y], weights=w))
    temperature = min(TEMPERATURES, key=lambda t: (losses[str(t)], abs(t-1)))
    scores = fitted(past, targets, spec)
    info = {"split_date": split, "training_ids": [r["id"] for r in inner],
            "validation_ids": [r["id"] for r in validation], "losses": losses,
            "temperature": temperature}
    return softmax(scores/temperature, axis=1).tolist(), info


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    assert not output.exists() and output.parent.is_dir()
    paths = [source/"features.json", source/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_joint_markets.py",
             ROOT/"scripts/research_change_compact.py"]
    features, before = [json.loads(p.read_text()) for p in paths[:2]]
    index = {r["id"]: r for r in features}
    assert len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            results = {n: fit_predict(past, [index[r["id"]] for r in targets], s)
                       for n, s in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "calibration": {n: info for n, (_, info) in results.items()}})
            for j, r in enumerate(targets):
                best = r["arms"]["round13_best"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                for n, (p, _) in results.items():
                    arms[n] = p[j]
                    for weight in (.25, .5):
                        q = (1-weight)*np.array(arms["market"])+weight*np.array(p[j])
                        name = n+"_blend"+str(int(weight*100))
                        arms[name] = q.tolist()
                        cond = q[[0, 2]]/q[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "joint kernel temporal calibration complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("predictions", rows), ("folds", folds), ("summary", summary),
                    ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(),
                           key=lambda v: v[1]["hits"], reverse=True)[:6], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.source, a.output)
