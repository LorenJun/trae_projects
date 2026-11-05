"""变化模型的跨季权重、训练折筛选与分类间隔目标对照。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, StandardScaler, summarize
from scripts.research_change_compact import compact
from sklearn.svm import SVC
from sklearn.linear_model import LogisticRegression
from sklearn.feature_selection import f_classif

POLICY = {
    "schema": "change_transfer_objective_v1", "league_independent": True,
    "same_beijing_day_exclusive": True, "complete_denominator": 258,
    "previously_inspected_cohort": True, "untouched_holdout": False,
    "scope": "posthoc_research", "production_activation": False,
    "feature_selection": "training_fold_only_unweighted_anova",
    "margin_probabilities": "fixed_softmax_not_calibrated",
    "parameter_selection": "all_fixed_specs_retained_no_league_winner_splicing",
}
SPECS = {
    f"rbf_w{weight}_c{strength}": {
        "kind": "rbf", "weight": weight, "C": strength, "select": None,
    }
    for weight in (.05, .1, .5, 1., 2.)
    for strength in (.3, 1., 3.)
}
SPECS.update({
    f"selected{count}_w{weight}": {
        "kind": "rbf", "weight": weight, "C": 1., "select": count,
    }
    for count in (10, 25)
    for weight in (.1, .25, 1.)
})
SPECS.update({
    f"linear_margin_c{strength}": {
        "kind": "linear", "weight": .25, "C": strength, "select": None,
    } for strength in (.003, .03, .3)
})
SPECS.update({
    f"balanced_logistic_c{strength}": {
        "kind": "balanced", "weight": .25, "C": strength, "select": None,
    } for strength in (.003, .03, .3)
})


def fit_predict(past, targets, spec):
    X = np.array([compact(r["change_features"]) for r in past])
    T = np.array([compact(r["change_features"]) for r in targets])
    y = np.array([r["label"] for r in past])
    w = np.array([spec["weight"] if r["season"] == "2025" else 1. for r in past])
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    selected = list(range(X.shape[1]))
    if spec["select"]:
        scores, _ = f_classif(X, y)
        selected = np.argsort(np.nan_to_num(scores, nan=-1.))[-spec["select"]:].tolist()
        X, T = X[:, selected], T[:, selected]
    if spec["kind"] == "balanced":
        model = LogisticRegression(C=spec["C"], class_weight="balanced",
                                   max_iter=500, random_state=731)
    else:
        model = SVC(C=spec["C"], kernel="linear" if spec["kind"] == "linear" else "rbf",
                    probability=spec["kind"] != "linear", random_state=731)
    model.fit(X, y, sample_weight=w)
    if spec["kind"] == "linear":
        logits = model.decision_function(T)
        p = np.exp(logits-logits.max(axis=1, keepdims=True))
        p /= p.sum(axis=1, keepdims=True)
    else:
        p = model.predict_proba(T)
    result = np.full((len(T), 3), 1e-12)
    result[:, model.classes_] = p
    return (result/result.sum(axis=1, keepdims=True)).tolist(), selected


def run(round5, round2, round6, output):
    round5, round2, round6, output = [
        Path(p).resolve() for p in (round5, round2, round6, output)]
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    paths = [round5/"features.json", round2/"predictions.json", round6/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_compact.py",
             ROOT/"scripts/research_change_direction.py"]
    features, residual, previous = [json.loads(p.read_text()) for p in paths[:3]]
    index, ri = {r["id"]: r for r in features}, {r["id"]: r for r in residual}
    assert len(features) == 1390 and len(previous) == len(residual) == 258
    output.mkdir()
    predictions, folds = [], []
    for day in sorted({r["date"] for r in previous}):
        for league in sorted({r["league"] for r in previous if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in previous if r["league"] == league and r["date"] == day]
            outputs = {n: fit_predict(past, [index[r["id"]] for r in targets], spec)
                       for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past),
                          "selected_features": {n: pair[1] for n, pair in outputs.items()}})
            for j, row in enumerate(targets):
                arms = {"market": row["arms"]["market"],
                        "round6_best": row["arms"]["compact_svc1_blend50_draw_residual"]}
                pd = ri[row["id"]]["arms"]["draw_residual_1.0"][1]
                for n, (ps, _) in outputs.items():
                    arms[n] = ps[j]
                    for weight in (.25, .5, .75):
                        p = (1-weight)*np.array(arms["market"])+weight*np.array(ps[j])
                        name = n+"_blend"+str(int(weight*100))
                        arms[name] = p.tolist()
                        conditional = p[[0, 2]]/p[[0, 2]].sum()
                        arms[name+"_draw"] = [
                            (1-pd)*conditional[0], pd, (1-pd)*conditional[1]]
                predictions.append({**{k: row[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")},
                    "arms": arms})
        print(day, len(predictions), "transfer and objective complete", flush=True)
    summary = {**summarize(predictions, list(predictions[0]["arms"])),
               "policy": POLICY, "feature_rows": len(features), "market_rows": len(predictions)}
    for name, data in (("predictions", predictions), ("folds", folds),
                       ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    best = sorted(summary["overall"].items(), key=lambda x: x[1]["hits"], reverse=True)[:12]
    print(json.dumps(best, ensure_ascii=False, indent=2), flush=True)
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("round5", "round2", "round6", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round5, a.round2, a.round6, a.output)
