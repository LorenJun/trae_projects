"""按赛前对手风格重加权历史表现，检验变化状态的对位信息。"""
import argparse
from collections import defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, StandardScaler, summarize
from scripts.research_change_compact import compact
from sklearn.linear_model import LogisticRegression
from sklearn.svm import SVC
from sklearn.ensemble import HistGradientBoostingClassifier

POLICY = {
    "schema": "prematch_opponent_style_change_v1",
    "league_independent": True, "same_beijing_day_exclusive": True,
    "old_gap_days": 2, "new_gap_days": 1, "native_numeric_ids_only": True,
    "historical_opponent_style": "computed_before_each_historical_fixture",
    "current_state": "continuous_native_id_history",
    "previously_inspected_cohort": True, "untouched_holdout": False,
    "production_activation": False, "scope": "posthoc_research",
}
SPECS = {
    "style_linear003": ("linear", .003, .25),
    "style_linear03": ("linear", .03, .25),
    "style_rbf03": ("rbf", .3, .25),
    "style_rbf1": ("rbf", 1., .25),
    "style_rbf1_fullold": ("rbf", 1., 1.),
    "style_boost": ("boost", 15., .25),
}
# Natural units fixed before fitting; no full-cohort scale estimation.
STYLE_SCALE = np.array([.7, .7, .8, .8, 5., 5.])
DEFAULT_STYLE = np.array([1.4, 1.4, 2.7, 2.7, 7., 7.])


def team_state(history):
    if not history:
        return DEFAULT_STYLE.copy()
    v = np.array([q["process_statistics"][s][:6] for q, s in history[-8:]])
    return (v.sum(axis=0)+3*DEFAULT_STYLE)/(len(v)+3)


def values(q, side):
    p = q["process_statistics"][side]
    g, ga = q["goals"][side], q["goals"][1-side]
    return np.array([p[0], p[1], p[4], p[5], g, ga, g == ga,
                     g+ga <= 2, q["xg"][side]-q["xg"][1-side]], dtype=float)


def build_features(raw, existing):
    # All dependency graphs are forward-only and include the historical
    # opponent's state dependencies as well as the performance observations.
    history = defaultdict(list)
    styles, style_deps = {}, {}
    for day in sorted({q["date"] for q in raw}):
        today = [q for q in raw if q["date"] == day]
        for q in today:
            for side, team in enumerate((q["home_id"], q["away_id"])):
                gap = 2 if q["season"] == "2025" else 1
                eligible = [(r, s) for r, s in history[q["league"], team]
                            if (date.fromisoformat(day)-date.fromisoformat(r["date"])).days >= gap]
                styles[q["id"], side] = team_state(eligible)
                style_deps[q["id"], side] = [r["id"] for r, _ in eligible[-8:]]
        for q in today:
            history[q["league"], q["home_id"]].append((q, 0))
            history[q["league"], q["away_id"]].append((q, 1))
    out = []
    for r in existing:
        gap = 2 if r["season"] == "2025" else 1
        cutoff = date.fromisoformat(r["date"])
        parts, dependencies = [], set()
        for side, team in enumerate((r["home_id"], r["away_id"])):
            target_opponent = styles[r["id"], 1-side]
            dependencies.update(style_deps[r["id"], 1-side])
            eligible = [(q, s) for q, s in history[r["league"], team]
                        if (cutoff-date.fromisoformat(q["date"])).days >= gap]
            tail = eligible[-20:]
            v = np.array([values(q, s) for q, s in tail])
            os = np.array([styles[q["id"], 1-s] for q, s in tail])
            distance = np.mean(((os-target_opponent)/STYLE_SCALE)**2, axis=1)
            affinity = np.exp(-.5*np.minimum(distance, 20))
            age_weight = np.power(.94, np.arange(len(tail)-1, -1, -1))
            base = np.average(v, axis=0, weights=age_weight)
            weights = affinity*age_weight
            conditional = (weights@v+3*base)/(weights.sum()+3)
            recent_v, recent_w = v[-3:], weights[-3:]
            recent = (recent_w@recent_v+3*conditional)/(recent_w.sum()+3)
            parts.append(np.r_[conditional, conditional-base, recent-conditional])
            for q, s in tail:
                dependencies.add(q["id"])
                dependencies.update(style_deps[q["id"], 1-s])
        h, a = parts
        extra = np.r_[h-a, (h[:9]+a[:9])/2,
                      abs(h[0]-a[1]), abs(a[0]-h[1]),
                      h[0]+a[0], h[1]+a[1]]
        assert np.isfinite(extra).all()
        out.append({**r, "style_features": extra.tolist(),
                    "style_dependency_ids": sorted(dependencies)})
    return out


def fit_predict(past, targets, spec):
    kind, strength, old_weight = spec
    def design(r):
        return compact(r["change_features"])+r["style_features"]
    X, T = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
    y = np.array([r["label"] for r in past])
    w = np.array([old_weight if r["season"] == "2025" else 1. for r in past])
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    if kind == "rbf":
        model = SVC(C=strength, probability=True, random_state=731)
    elif kind == "boost":
        model = HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=4,
            min_samples_leaf=25, l2_regularization=strength, learning_rate=.04,
            early_stopping=False, random_state=731)
    else:
        model = LogisticRegression(C=strength, max_iter=600, random_state=731)
    model.fit(X, y, sample_weight=w)
    p = np.full((len(T), 3), 1e-12)
    p[:, model.classes_] = model.predict_proba(T)
    return (p/p.sum(axis=1, keepdims=True)).tolist()


def run(round10, round12, output):
    round10, round12, output = [Path(p).resolve() for p in (round10, round12, output)]
    assert not output.exists() and output.parent.is_dir()
    paths = [round10/"raw.json", round12/"features.json", round12/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_compact.py",
             ROOT/"scripts/research_change_direction.py"]
    raw, existing, previous = [json.loads(p.read_text()) for p in paths[:3]]
    features = build_features(raw, existing)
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
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                best = r["arms"]["carry_w1.0_c0.3_blend25_draw"]
                arms = {"market": r["arms"]["market"], "round12_best": best}
                for n, ps in probs.items():
                    arms[n] = ps[j]
                    for w in (.25, .5):
                        p = (1-w)*np.array(arms["market"])+w*np.array(ps[j])
                        name = n+"_blend"+str(int(w*100))
                        arms[name] = p.tolist()
                        conditional = p[[0, 2]]/p[[0, 2]].sum()
                        pd = best[1]
                        arms[name+"_draw"] = [(1-pd)*conditional[0], pd, (1-pd)*conditional[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "opponent style folds complete", flush=True)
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
    for n in ("round10", "round12", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round10, a.round12, a.output)
