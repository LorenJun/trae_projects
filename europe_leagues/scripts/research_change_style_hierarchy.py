"""对位变化特征分别学习非平局方向与平局概率。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, StandardScaler, summarize
from scripts.research_change_compact import compact, draw_design
from sklearn.linear_model import LogisticRegression
from sklearn.svm import SVC
from sklearn.ensemble import HistGradientBoostingClassifier

SPECS = {
    "conditional_linear003": ("linear", .003, .25),
    "conditional_linear03": ("linear", .03, .25),
    "conditional_linear3": ("linear", .3, .25),
    "conditional_rbf03": ("rbf", .3, .25),
    "conditional_rbf1": ("rbf", 1., .25),
    "conditional_rbf1_fullold": ("rbf", 1., 1.),
    "conditional_boost": ("boost", 15., .25),
}
POLICY = {
    "schema": "opponent_style_hierarchical_v1", "league_independent": True,
    "same_beijing_day_exclusive": True, "complete_market_denominator": 258,
    "draw_estimator": "symmetric_logistic_C0.003",
    "non_draw_training": "only_prior_non_draw_results",
    "fixed_market_conditional_blends": [.25, .5, .75],
    "previously_inspected_cohort": True, "untouched_holdout": False,
    "production_activation": False, "scope": "posthoc_research",
}


def fit_predict(past, targets, spec):
    kind, strength, old_weight = spec
    y = np.array([r["label"] for r in past])
    w = np.array([old_weight if r["season"] == "2025" else 1. for r in past])
    def design(r):
        return compact(r["change_features"])+r["style_features"]
    def symmetric(r):
        s = r["style_features"]
        return [*draw_design(r["change_features"]), *np.abs(s[:27]), *s[27:]]
    X, T = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
    non = y != 1
    scaler = StandardScaler().fit(X[non], sample_weight=w[non])
    X, T = scaler.transform(X), scaler.transform(T)
    if kind == "rbf":
        model = SVC(C=strength, probability=True, random_state=731)
    elif kind == "boost":
        model = HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=4,
            min_samples_leaf=25, l2_regularization=strength, learning_rate=.04,
            early_stopping=False, random_state=731)
    else:
        model = LogisticRegression(C=strength, max_iter=600, random_state=731)
    model.fit(X[non], y[non] == 2, sample_weight=w[non])
    pa = model.predict_proba(T)[:, list(model.classes_).index(True)]
    DX, DT = np.array([symmetric(r) for r in past]), np.array([symmetric(r) for r in targets])
    ds = StandardScaler().fit(DX, sample_weight=w)
    dm = LogisticRegression(C=.003, max_iter=600, random_state=731)
    dm.fit(ds.transform(DX), y == 1, sample_weight=w)
    pd = dm.predict_proba(ds.transform(DT))[:, list(dm.classes_).index(True)]
    return np.column_stack([(1-pd)*(1-pa), pd, (1-pd)*pa]).tolist()


def run(round13, output):
    round13, output = [Path(p).resolve() for p in (round13, output)]
    assert not output.exists() and output.parent.is_dir()
    paths = [round13/"features.json", round13/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_compact.py", ROOT/"scripts/research_change_direction.py"]
    features, previous = [json.loads(p.read_text()) for p in paths[:2]]
    index = {r["id"]: r for r in features}
    assert len(features) == 1867 and len(previous) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in previous}):
        for league in sorted({r["league"] for r in previous if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in previous if r["league"] == league and r["date"] == day]
            probs = {n: fit_predict(past, [index[r["id"]] for r in targets], spec)
                     for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "non_draw_training_ids": [r["id"] for r in past if r["label"] != 1],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                best = r["arms"]["style_linear03_blend50_draw"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                market = np.array(arms["market"])
                mc = market[[0, 2]]/market[[0, 2]].sum()
                for n, ps in probs.items():
                    arms[n] = ps[j]
                    p = np.array(ps[j])
                    pc = p[[0, 2]]/p[[0, 2]].sum()
                    for w in POLICY["fixed_market_conditional_blends"]:
                        c = (1-w)*mc+w*pc
                        name = n+"_blend"+str(int(w*100))
                        for suffix, pd in (("_old_draw", best[1]), ("_own_draw", p[1])):
                            arms[name+suffix] = [(1-pd)*c[0], pd, (1-pd)*c[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "conditional models complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("predictions", rows), ("folds", folds), ("summary", summary),
                    ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:8], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("round13", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round13, a.output)
