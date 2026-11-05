"""独立学习射门机会分布的对称平局信号，不提高固定平局先验。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.svm import SVC
from sklearn.ensemble import HistGradientBoostingClassifier
from scripts.research_change_compact import draw_design
from scripts.research_change_direction import summarize
from scripts.research_change_shots import NAMES

SPECS = {"shot_draw_linear003": ("linear", .003),
         "shot_draw_linear03": ("linear", .03),
         "shot_draw_rbf03": ("rbf", .3),
         "shot_draw_rbf1": ("rbf", 1.),
         "shot_draw_boost": ("boost", 15.)}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "production_activation": False, "scope": "posthoc_research",
          "old_weight": .25, "symmetric_draw_design": True}


def design(r):
    shot = r["shot_features"]
    # Signed paired differences precede the paired match pace fields.
    # No target shots, goals, label or roster enters this design.
    width = 6*len(NAMES)
    return draw_design(r["change_features"])+np.abs(shot[:width]).tolist()+shot[width:]


def fit_predict(past, targets, spec):
    kind, strength = spec
    X, T = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
    y = np.array([int(r["label"] == 1) for r in past])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    scaler = StandardScaler().fit(X, sample_weight=w)
    model = (SVC(C=strength, probability=True, random_state=731) if kind == "rbf" else
             HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=4,
                 min_samples_leaf=25, l2_regularization=strength, learning_rate=.04,
                 early_stopping=False, random_state=731) if kind == "boost" else
             LogisticRegression(C=strength, max_iter=600, random_state=731))
    model.fit(scaler.transform(X), y, sample_weight=w)
    return model.predict_proba(scaler.transform(T))[:, list(model.classes_).index(1)]


def run(current, output, capture=None):
    current, output = Path(current).resolve(), Path(output).resolve()
    assert not output.exists() and output.parent.is_dir()
    paths = [current/"features.json", current/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_compact.py",
             ROOT/"scripts/research_change_shots.py"]
    features, before = [json.loads(p.read_text()) for p in paths[:2]]
    if "shot_features" not in features[0]:
        from scripts.research_change_shots import build_features
        enriched = Path(capture).resolve()/"enriched_raw.json"
        paths.append(enriched)
        features = build_features(json.loads(enriched.read_text()), features)
    fi = {r["id"]: r for r in features}
    assert len(features) == 1867 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            predicted = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                         for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                arms = {"market": r["arms"]["market"], "round13_best": r["arms"].get(
                    "round13_best", r["arms"].get("style_linear03_blend50_draw"))}
                for n, values in predicted.items():
                    for mode in ("native", "blend"):
                        pd = values[j]
                        if mode == "blend":
                            pd = .5*pd+.5*arms["market"][1]
                        for direction in ("market", "round13_best"):
                            cond = np.array(arms[direction])[[0, 2]]
                            cond /= cond.sum()
                            arms[n+"_"+mode+"_"+direction] = [
                                float((1-pd)*cond[0]), float(pd), float((1-pd)*cond[1])]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "symmetric shot draw folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("features", features), ("predictions", rows), ("folds", folds), ("summary", summary),
                    ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:8], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--current", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--capture")
    a = p.parse_args()
    run(a.current, a.output, a.capture)
