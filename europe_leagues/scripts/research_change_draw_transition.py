"""完整历史的低比分与赛果转移特征，独立平局分类研究。"""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, StandardScaler, summarize
from scripts.research_change_compact import draw_design
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier, ExtraTreesClassifier

POLICY = {
    "schema": "draw_transition_complete_history_v1", "league_independent": True,
    "same_beijing_day_exclusive": True, "old_gap_days": 2, "new_gap_days": 1,
    "old_weight": .25, "complete_market_denominator": 258,
    "previously_inspected_cohort": True, "untouched_holdout": False,
    "scope": "posthoc_research", "production_activation": False,
    "fixed_draw_probability_blends": [.5, 1.],
}
SPECS = {
    "linear003": ("linear", .003, False), "linear03": ("linear", .03, False),
    "linear3": ("linear", .3, False), "balanced003": ("linear", .003, True),
    "balanced03": ("linear", .03, True), "boost4": ("boost", 4, False),
    "boost8": ("boost", 8, False), "extra": ("extra", 20, False),
}


def state(past, team):
    rows = sorted([r for r in past if team in (r["home_id"], r["away_id"])],
                  key=lambda r: (r["date"], r["id"]))
    values = []
    for r in rows:
        side = int(r["away_id"] == team)
        g, ga, x, xa = r["goals"][side], r["goals"][1-side], r["xg"][side], r["xg"][1-side]
        values.append([g == ga, g == ga and g <= 1, g == ga and g >= 2,
                       g+ga <= 2, g == 0, ga == 0, g > ga, g < ga,
                       g+ga, abs(g-ga), x+xa, abs(x-xa),
                       (g+ga)-(x+xa), (g-ga)-(x-xa)])
    v = np.array(values, dtype=float)
    base = v.mean(axis=0)
    recent = (v[-3:].sum(axis=0)+3*base)/6
    transitions = [float(v[-1, 0]), float(np.mean(v[-3:, 0])),
                   float(np.mean(np.abs(np.diff(v[-6:, 6])))),
                   float(v[-6:, 8].std()), float(v[-6:, 9].std()),
                   float(np.mean(v[-6:, 12]**2))]
    return [*base, *(recent-base), *transitions]


def build_features(raw, ready):
    result, cache = [], {}
    for r in ready:
        key = r["league"], r["season"], r["date"]
        if key not in cache:
            gap = 2 if r["season"] == "2025" else 1
            cache[key] = [q for q in raw if q["league"] == r["league"]
                          and q["season"] == r["season"]
                          and (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap]
        h, a = [state(cache[key], r[k]) for k in ("home_id", "away_id")]
        result.append({**r, "draw_transition_features": [
            *draw_design(r["change_features"]), *[(x+y)/2 for x, y in zip(h, a)],
            *[abs(x-y) for x, y in zip(h, a)]],
            "transition_dependency_ids": [q["id"] for q in cache[key]
                if r["home_id"] in (q["home_id"], q["away_id"])
                or r["away_id"] in (q["home_id"], q["away_id"])]})
    return result


def fit_predict(past, targets, spec):
    kind, strength, balance = spec
    X = np.array([r["draw_transition_features"] for r in past])
    T = np.array([r["draw_transition_features"] for r in targets])
    y = np.array([int(r["label"] == 1) for r in past])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    if kind == "linear":
        scaler = StandardScaler().fit(X, sample_weight=w)
        X, T = scaler.transform(X), scaler.transform(T)
        model = LogisticRegression(C=strength, max_iter=500,
                                   class_weight="balanced" if balance else None, random_state=731)
    elif kind == "boost":
        model = HistGradientBoostingClassifier(max_iter=120, max_leaf_nodes=strength,
            min_samples_leaf=25, l2_regularization=10., learning_rate=.04,
            early_stopping=False, random_state=731)
    else:
        model = ExtraTreesClassifier(n_estimators=160, min_samples_leaf=strength,
                                     max_depth=5, n_jobs=1, random_state=731)
    model.fit(X, y, sample_weight=w)
    return model.predict_proba(T)[:, list(model.classes_).index(1)]


def run(round10, round9, output):
    round10, round9, output = [Path(p).resolve() for p in (round10, round9, output)]
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    paths = [round10/"raw.json", round10/"features.json", round9/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_compact.py"]
    raw, ready, previous = [json.loads(p.read_text()) for p in paths[:3]]
    features = build_features(raw, ready)
    index = {r["id"]: r for r in features}
    assert len(previous) == 258 and len(features) == 1867
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in previous}):
        for league in sorted({r["league"] for r in previous if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in previous if r["league"] == league and r["date"] == day]
            probabilities = {n: fit_predict(past, [index[r["id"]] for r in targets], spec)
                             for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                arms = {"market": r["arms"]["market"],
                        "round9_best": r["arms"]["rbf_w2.0_c3.0_blend25_draw"]}
                for direction in ("market", "round9_best"):
                    original = np.array(arms[direction])
                    conditional = original[[0, 2]]/original[[0, 2]].sum()
                    for n, probabilities_for_targets in probabilities.items():
                        for w in (.5, 1.):
                            pd = (1-w)*original[1]+w*probabilities_for_targets[j]
                            arms[direction+"_"+n+"_draw"+str(int(w*100))] = [
                                (1-pd)*conditional[0], pd, (1-pd)*conditional[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "draw transition complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "feature_rows": len(features), "market_rows": len(rows)}
    for n, data in (("features", features), ("predictions", rows), ("folds", folds),
                    ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:8], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("round10", "round9", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round10, a.round9, a.output)
