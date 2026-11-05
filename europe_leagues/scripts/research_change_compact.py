"""紧凑变化特征、核分类与平局对称特征的联赛独立研究。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, StandardScaler, LogisticRegression, summarize
from sklearn.svm import SVC
from sklearn.ensemble import HistGradientBoostingClassifier

POLICY = {
    "schema": "compact_process_change_v1", "league_independent": True,
    "same_beijing_day_exclusive": True, "old_weight": .25,
    "production_activation": False, "previously_inspected_cohort": True,
    "untouched_holdout": False, "scope": "posthoc_research",
    "compact_features": "signed_state_differences_and_matchup_process",
    "draw_features": "symmetric_gap_pace_process_not_target_outcome",
    "svc_calibration": "training_fold_only",
}
SPECS = {
    "compact_linear003": ("linear", .003),
    "compact_linear03": ("linear", .03),
    "compact_svc1": ("svc", 1.),
    "compact_svc10": ("svc", 10.),
    "compact_boost": ("boost", 10.),
    "hierarchical_linear": ("hierarchical", .03),
    "hierarchical_boost": ("hierarchical_boost", 10.),
}


def compact(x):
    # 60 adjusted-state fields plus 72 process fields: retain paired contrasts
    # and expected match pace, rather than duplicating home/away/difference.
    return [*x[32:60], *x[108:132],
            (x[60]+x[85])/2, (x[84]+x[61])/2,
            (x[64]+x[89])/2, (x[88]+x[65])/2,
            x[68]+x[92], x[69]+x[93]]


def draw_design(x):
    return [abs(x[50]), x[51], abs(x[54]), x[55], abs(x[56]), abs(x[57]),
            x[60]+x[84], x[61]+x[85], abs(x[108]), abs(x[109]),
            x[64]+x[88], x[65]+x[89], abs(x[114]),
            x[67]+x[91], x[75]+x[99], x[68]+x[92], x[69]+x[93],
            abs(x[110]), abs(x[111]), abs(x[112]), abs(x[113])]


def fit_predict(past, targets, spec):
    kind, strength = spec
    y = np.array([r["label"] for r in past])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    X = np.array([compact(r["change_features"]) for r in past])
    T = np.array([compact(r["change_features"]) for r in targets])
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    def estimator(binary=False):
        if kind == "svc":
            return SVC(C=strength, kernel="rbf", gamma="scale", probability=True, random_state=731)
        if kind in ("boost", "hierarchical_boost"):
            return HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=4,
                min_samples_leaf=25, l2_regularization=strength, learning_rate=.04,
                early_stopping=False, random_state=731)
        return LogisticRegression(C=strength, max_iter=400, random_state=731)
    model = estimator()
    if not kind.startswith("hierarchical"):
        model.fit(X, y, sample_weight=w)
        p = np.full((len(T), 3), 1e-12)
        p[:, model.classes_] = model.predict_proba(T)
        return (p/p.sum(axis=1, keepdims=True)).tolist()
    drawX = np.array([draw_design(r["change_features"]) for r in past])
    drawT = np.array([draw_design(r["change_features"]) for r in targets])
    dscaler = StandardScaler().fit(drawX, sample_weight=w)
    dm = estimator(True)
    dm.fit(dscaler.transform(drawX), (y == 1).astype(int), sample_weight=w)
    pd = dm.predict_proba(dscaler.transform(drawT))[:, list(dm.classes_).index(1)]
    nondraw = y != 1
    model.fit(X[nondraw], (y[nondraw] == 2).astype(int), sample_weight=w[nondraw])
    pa = model.predict_proba(T)[:, list(model.classes_).index(1)]
    return np.column_stack([(1-pd)*(1-pa), pd, (1-pd)*pa]).tolist()


def run(round5, round2, output):
    round5, round2, output = map(lambda p: Path(p).resolve(), (round5, round2, output))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    paths = [round5/"features.json", round5/"predictions.json", round2/"predictions.json",
             Path(__file__)]
    features, previous, residual = [json.loads(p.read_text()) for p in paths[:3]]
    index = {r["id"]: r for r in features}
    draw_index = {r["id"]: r for r in residual}
    assert len(features) == 1390 and len(previous) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in previous}):
        for league in sorted({r["league"] for r in previous if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in previous if r["league"] == league and r["date"] == day]
            probs = {n: fit_predict(past, [index[r["id"]] for r in targets], spec)
                     for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                arms = {n: r["arms"][n] for n in ("market", "round3_composite")}
                for n, ps in probs.items():
                    arms[n] = ps[j]
                    for weight in (.25, .5):
                        p = (1-weight)*np.array(arms["market"])+weight*np.array(ps[j])
                        name = n+"_blend"+str(int(weight*100))
                        arms[name] = p.tolist()
                        pd = draw_index[r["id"]]["arms"]["draw_residual_1.0"][1]
                        conditional = p[[0, 2]]/p[[0, 2]].sum()
                        arms[name+"_draw_residual"] = [(1-pd)*conditional[0], pd, (1-pd)*conditional[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "compact and symmetric models completed", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "feature_rows": len(features), "market_rows": len(rows)}
    for name, data in (("predictions", rows), ("folds", folds), ("summary", summary),
                       ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(summary["overall"], indent=2))
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--round5", required=True)
    p.add_argument("--round2", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.round5, a.round2, a.output)
