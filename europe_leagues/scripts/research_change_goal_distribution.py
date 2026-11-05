"""用动态变化预测主客进球，验证联合比分及平局相关性修正。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, StandardScaler, summarize
from scripts.research_change_compact import compact
from scripts.research_opponent_direction import poisson
from sklearn.linear_model import PoissonRegressor
from sklearn.ensemble import HistGradientBoostingRegressor

POLICY = {
    "schema": "change_goal_distribution_v1", "league_independent": True,
    "same_beijing_day_exclusive": True, "old_weight": .25,
    "target": "observed_goals_or_xg_only_in_prior_training",
    "production_activation": False, "previously_inspected_cohort": True,
    "untouched_holdout": False, "scope": "posthoc_research",
    "rho_candidates": [-.15, 0., .15], "rho_selection": "prior_training_score_nll",
}
SPECS = {"goal_poisson": ("linear", "goals"),
         "xg_poisson": ("linear", "xg"),
         "goal_boost": ("boost", "goals"),
         "xg_boost": ("boost", "xg")}


def tau(h, a, lh, la, rho):
    if h == 0 and a == 0:
        return max(.01, 1-lh*la*rho)
    if h == 0 and a == 1:
        return max(.01, 1+lh*rho)
    if h == 1 and a == 0:
        return max(.01, 1+la*rho)
    if h == 1 and a == 1:
        return max(.01, 1-rho)
    return 1.


def corrected(lh, la, rho):
    p = np.array(poisson([lh, la]))
    p[1] -= 2*np.exp(-lh-la)*lh*la*rho
    p[0] += np.exp(-lh-la)*lh*la*rho
    p[2] += np.exp(-lh-la)*lh*la*rho
    return (p/p.sum()).tolist()


def fit_predict(past, targets, spec):
    kind, measure = spec
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    X = np.array([compact(r["change_features"]) for r in past])
    T = np.array([compact(r["change_features"]) for r in targets])
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    lambdas, train_lambdas = [], []
    for side in (0, 1):
        model = (PoissonRegressor(alpha=2., max_iter=350) if kind == "linear" else
            HistGradientBoostingRegressor(loss="poisson", max_iter=80, max_leaf_nodes=4,
                min_samples_leaf=25, l2_regularization=15, learning_rate=.04,
                early_stopping=False, random_state=731))
        model.fit(X, [r[measure][side] for r in past], sample_weight=w)
        lambdas.append(np.clip(model.predict(T), .15, 5.))
        train_lambdas.append(np.clip(model.predict(X), .15, 5.))
    def objective(rho):
        return sum(-weight*np.log(tau(*r["goals"], lh, la, rho))
                   for r, weight, lh, la in zip(past, w, *train_lambdas))
    rho = min(POLICY["rho_candidates"], key=objective)
    return [corrected(lh, la, rho) for lh, la in zip(*lambdas)], float(rho)


def run(round5, round2, output):
    round5, round2, output = map(lambda p: Path(p).resolve(), (round5, round2, output))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    paths = [round5/"features.json", round5/"predictions.json", round2/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_compact.py"]
    features, previous, residual = [json.loads(p.read_text()) for p in paths[:3]]
    index, draw = {r["id"]: r for r in features}, {r["id"]: r for r in residual}
    assert len(features) == 1390 and len(previous) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in previous}):
        for league in sorted({r["league"] for r in previous if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in previous if r["league"] == league and r["date"] == day]
            probabilities = {n: fit_predict(past, [index[r["id"]] for r in targets], spec)
                             for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past),
                          "rho": {n: v[1] for n, v in probabilities.items()}})
            for j, r in enumerate(targets):
                arms = {n: r["arms"][n] for n in ("market", "round3_composite")}
                for n, (ps, rho) in probabilities.items():
                    arms[n] = ps[j]
                    for weight in (.25, .5):
                        p = (1-weight)*np.array(arms["market"])+weight*np.array(ps[j])
                        name = n+"_blend"+str(int(weight*100))
                        arms[name] = p.tolist()
                        pd = draw[r["id"]]["arms"]["draw_residual_1.0"][1]
                        conditional = p[[0, 2]]/p[[0, 2]].sum()
                        arms[name+"_draw_residual"] = [(1-pd)*conditional[0], pd, (1-pd)*conditional[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "goal-distribution folds completed", flush=True)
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
