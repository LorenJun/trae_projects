"""直接比较最大间隔方向与只用过去日期校准的概率转换。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import softmax, logsumexp
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from scripts.research_change_compact import compact
from scripts.research_change_direction import summarize

SPECS = {"margin_linear003": ("linear", .003),
         "margin_linear03": ("linear", .03),
         "margin_rbf03": ("rbf", .3), "margin_rbf1": ("rbf", 1.)}
TEMPERATURES = (.5, 1., 2., 4.)
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_weight": .25, "probability_crossvalidation": False,
          "calibration": "last_8_past_dates_temporal_block_temperature",
          "temperature_candidates": TEMPERATURES, "preserve_native_margin_top1": True,
          "target_label_consumed": False, "production_activation": False,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "scope": "posthoc_research_not_online_acceptance"}


def design(r):
    return compact(r["change_features"])+r["style_features"]+r["contribution_features"]


def fitted(past, targets, spec):
    X = np.array([design(r) for r in past])
    T = np.array([design(r) for r in targets])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    y = np.array([r["label"] for r in past])
    scaler = StandardScaler().fit(X, sample_weight=w)
    model = SVC(kernel=spec[0], C=spec[1], probability=False,
                decision_function_shape="ovr", break_ties=True)
    model.fit(scaler.transform(X), y, sample_weight=w)
    assert model.classes_.tolist() == [0, 1, 2]
    scores = model.decision_function(scaler.transform(T))
    assert np.argmax(scores, axis=1).tolist() == model.predict(scaler.transform(T)).tolist()
    return scores


def fit_predict(past, targets, spec):
    dates = sorted({r["date"] for r in past})
    split = dates[-8]
    inner = [r for r in past if r["date"] < split]
    validation = [r for r in past if r["date"] >= split]
    assert len(inner) >= 20 and len({r["label"] for r in inner}) == 3
    inner_scores = fitted(inner, validation, spec)
    y = np.array([r["label"] for r in validation])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in validation])
    losses = {}
    for temp in TEMPERATURES:
        scores = inner_scores/temp
        losses[str(temp)] = float(np.average(
            logsumexp(scores, axis=1)-scores[np.arange(len(y)), y], weights=w))
    temperature = min(TEMPERATURES, key=lambda t: (losses[str(t)], abs(t-1)))
    scores = fitted(past, targets, spec)
    info = {"split_date": split, "training_ids": [r["id"] for r in inner],
            "validation_ids": [r["id"] for r in validation],
            "validation_nll": losses, "temperature": temperature}
    return softmax(scores/temperature, axis=1).tolist(), scores.tolist(), info


def run(source, output):
    source, output = map(lambda p: Path(p).resolve(), (source, output))
    assert output.parent.is_dir() and not output.exists()
    paths = [source/"features.json", source/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_compact.py", ROOT/"scripts/research_change_direction.py"]
    features, before = [json.loads(p.read_text()) for p in paths[:2]]
    fi = {r["id"]: r for r in features}
    assert len(features) == 1867 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            results = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                       for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past),
                          "calibration": {n: info for n, (_, _, info) in results.items()}})
            for j, r in enumerate(targets):
                best = r["arms"]["round13_best"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                for n, (p, _, _) in results.items():
                    arms[n] = p[j]
                    for weight in (.25, .5):
                        q = (1-weight)*np.array(arms["market"])+weight*np.array(p[j])
                        name = n+"_blend"+str(int(weight*100))
                        arms[name] = q.tolist()
                        cond = q[[0, 2]]/q[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")},
                    "margin_scores": {n: scores[j] for n, (_, scores, _) in results.items()},
                    "arms": arms})
        print(day, len(rows), "temporal margin folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("features", features), ("predictions", rows), ("folds", folds),
                    ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                           reverse=True)[:5], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.source, a.output)
