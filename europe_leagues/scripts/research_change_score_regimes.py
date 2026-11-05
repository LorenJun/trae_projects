"""学习低中高总进球与胜平负联合状态，再边际化为三分类概率。"""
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
from scripts.research_change_compact import compact
from scripts.research_change_direction import summarize
from scripts.research_change_shots import build_features as shot_features
from scripts.research_change_game_state import build_features as state_features

SPECS = {"regime_linear003": ("linear", .003),
         "regime_linear03": ("linear", .03),
         "regime_rbf1": ("rbf", 1.),
         "regime_boost": ("boost", 15.)}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_weight": .25, "previously_inspected_cohort": True, "untouched_holdout": False,
          "production_activation": False, "scope": "posthoc_research",
          "regimes": ["total_goals_0_to_2", "total_goals_3_to_4", "total_goals_5_plus"],
          "outcome": "joint_9class_then_marginalize", "target_total_goals_consumed": False}


def joint_label(r):
    total = sum(r["goals"])
    regime = 0 if total <= 2 else 1 if total <= 4 else 2
    return 3*regime+r["label"]


def design(r):
    return compact(r["change_features"])+r["game_state_features"]+r["shot_features"]


def fit_predict(past, targets, spec):
    kind, strength = spec
    X, T = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
    y = np.array([joint_label(r) for r in past])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    scaler = StandardScaler().fit(X, sample_weight=w)
    model = (SVC(C=strength, probability=True, random_state=731) if kind == "rbf" else
             HistGradientBoostingClassifier(max_iter=80, max_leaf_nodes=4,
                 min_samples_leaf=25, l2_regularization=strength, learning_rate=.04,
                 early_stopping=False, random_state=731) if kind == "boost" else
             LogisticRegression(C=strength, max_iter=600, random_state=731))
    model.fit(scaler.transform(X), y, sample_weight=w)
    conditional = model.predict_proba(scaler.transform(T))
    joint = np.zeros((len(targets), 9))
    joint[:, model.classes_] = conditional
    marginalized = joint.reshape(-1, 3, 3).sum(axis=1)
    return marginalized.tolist(), joint.tolist()


def run(capture, source, output):
    capture, source, output = map(lambda p: Path(p).resolve(), (capture, source, output))
    assert output.parent.is_dir() and not output.exists()
    paths = [capture/"enriched_raw.json", source/"features.json", source/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_game_state.py",
             ROOT/"scripts/research_change_shots.py", ROOT/"scripts/research_change_compact.py"]
    raw, old, before = [json.loads(p.read_text()) for p in paths[:3]]
    features, _ = state_features(raw, shot_features(raw, old), capture)
    fi = {r["id"]: r for r in features}
    assert len(raw) == 2156 and len(features) == 1867 and len(before) == 258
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
                          "joint_class_counts": {str(c): sum(joint_label(r) == c for r in past)
                                                for c in range(9)}})
            for j, r in enumerate(targets):
                best = r["arms"]["style_linear03_blend50_draw"]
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
                    "id", "league", "date", "label", "home", "away", "goals")},
                    "joint_probabilities": {n: joint[j] for n, (_, joint) in results.items()},
                    "arms": arms})
        print(day, len(rows), "joint goal regime folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("features", features), ("predictions", rows), ("folds", folds),
                    ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:5], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "source", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.output)
