"""检验机会变化的精简设计和加权收缩判别，保留完整逐日分母。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import softmax
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.svm import SVC
from scripts.research_change_compact import compact
from scripts.research_change_shots import NAMES, build_features
from scripts.research_change_direction import summarize

KEEP = ["shots", "big_chances", "openplay_xg", "box_shots", "zero_goal_probability"]
SPECS = {"compact_shot_linear003": ("linear", .003),
         "compact_shot_linear03": ("linear", .03),
         "compact_shot_rbf1": ("rbf", 1.),
         "compact_shot_lda50": ("lda", .5),
         "compact_shot_lda90": ("lda", .9)}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_weight": .25, "previously_inspected_cohort": True, "untouched_holdout": False,
          "production_activation": False, "scope": "posthoc_research",
          "feature_selection": "fixed_interpretable_shot_fields_not_target_labels",
          "discriminant_covariance": "weighted_training_only_diagonal_shrink"}


def design(r):
    width = len(NAMES)
    cols = [block*width+NAMES.index(name) for block in range(8) for name in KEEP]
    return compact(r["change_features"])+[r["shot_features"][j] for j in cols]


def fit_predict(past, targets, spec):
    kind, strength = spec
    X, T = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
    y = np.array([r["label"] for r in past])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    if kind != "lda":
        model = (SVC(C=strength, probability=True, random_state=731) if kind == "rbf" else
                 LogisticRegression(C=strength, max_iter=600, random_state=731))
        model.fit(X, y, sample_weight=w)
        return model.predict_proba(T).tolist()
    means = np.array([np.average(X[y == c], axis=0, weights=w[y == c]) for c in range(3)])
    centered = X-means[y]
    cov = (centered*w[:, None]).T@centered/w.sum()
    cov = (1-strength)*cov+strength*np.diag(np.diag(cov))+np.eye(X.shape[1])*.02
    inv_means = np.linalg.solve(cov, means.T)
    priors = np.array([w[y == c].sum()/w.sum() for c in range(3)])
    logits = T@inv_means-.5*np.sum(means*inv_means.T, axis=1)+np.log(priors)
    return softmax(logits, axis=1).tolist()


def run(capture, source, output):
    capture, source, output = map(lambda p: Path(p).resolve(), (capture, source, output))
    assert output.parent.is_dir() and not output.exists()
    paths = [capture/"enriched_raw.json", source/"features.json", source/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_shots.py",
             ROOT/"scripts/research_change_compact.py"]
    raw, old, before = [json.loads(p.read_text()) for p in paths[:3]]
    features = build_features(raw, old)
    fi = {r["id"]: r for r in features}
    assert len(raw) == 2156 and len(features) == 1867 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            probs = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                     for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                arms = {"market": r["arms"]["market"],
                        "round13_best": r["arms"]["style_linear03_blend50_draw"]}
                for n, ps in probs.items():
                    arms[n] = ps[j]
                    for weight in (.25, .5):
                        p = (1-weight)*np.array(arms["market"])+weight*np.array(ps[j])
                        name = n+"_blend"+str(int(weight*100))
                        arms[name] = p.tolist()
                        pd = arms["round13_best"][1]
                        cond = p[[0, 2]]/p[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "compact opportunity folds complete", flush=True)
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
