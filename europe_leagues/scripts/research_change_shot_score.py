"""从射门量与近期机会变化估计进球分布，检验有限机会比分模型。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.stats import binom, poisson
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import PoissonRegressor
from sklearn.ensemble import HistGradientBoostingRegressor
from scripts.research_change_compact import compact
from scripts.research_change_direction import summarize
from scripts.research_change_goal_distribution import tau

SPECS = {"finite_shot_linear": "linear", "finite_shot_boost": "boost"}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "production_activation": False, "scope": "posthoc_research",
          "old_weight": .25, "rho_selection": "prior_training_score_nll",
          "rho_candidates": [-.15, 0., .15]}


def design(r):
    return compact(r["change_features"])+r["shot_features"]


def finite_pmf(mean, attempts):
    # Fractional expected attempt counts interpolate adjacent integer models.
    # Preserve expected goals; both integer models have exactly that mean.
    attempts = max(mean+1, min(40., attempts))
    n = int(np.floor(attempts))
    mix = attempts-n
    k = np.arange(45)
    return (1-mix)*binom.pmf(k, n, mean/n)+mix*binom.pmf(k, n+1, mean/(n+1))


def score_probs(lambdas, attempts, family, rho):
    ph, pa = [(finite_pmf(mean, n) if family == "finite" else
               poisson.pmf(np.arange(45), mean)) for mean, n in zip(lambdas, attempts)]
    joint = np.outer(ph, pa)
    for h in (0, 1):
        for a in (0, 1):
            joint[h, a] *= tau(h, a, *lambdas, rho)
    p = np.array([np.tril(joint, -1).sum(), np.trace(joint),
                  np.triu(joint, 1).sum()])
    return (p/p.sum()).tolist()


def fit_predict(past, targets, raw_index, kind):
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    X, T = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    expected_goals, expected_attempts, train_goals = [], [], []
    for side in (0, 1):
        for quantity in ("goals", "attempts"):
            y = ([r["goals"][side] for r in past] if quantity == "goals" else
                 [raw_index[r["id"]]["shot_statistics"][side][0] for r in past])
            model = (PoissonRegressor(alpha=2., max_iter=350) if kind == "linear" else
                     HistGradientBoostingRegressor(loss="poisson", max_iter=80,
                         max_leaf_nodes=4, min_samples_leaf=25, l2_regularization=15,
                         learning_rate=.04, early_stopping=False, random_state=731))
            model.fit(X, y, sample_weight=w)
            p = model.predict(T)
            if quantity == "goals":
                expected_goals.append(np.clip(p, .15, 5.))
                train_goals.append(np.clip(model.predict(X), .15, 5.))
            else:
                expected_attempts.append(np.clip(p, 2., 40.))
    def objective(rho):
        return sum(-weight*np.log(tau(*r["goals"], lh, la, rho))
                   for r, weight, lh, la in zip(past, w, *train_goals))
    rho = min(POLICY["rho_candidates"], key=objective)
    return {family: [score_probs(ls, ns, family, rho)
                     for ls, ns in zip(zip(*expected_goals), zip(*expected_attempts))]
            for family in ("finite", "poisson")}, rho


def run(capture, source, output):
    capture, source, output = map(lambda p: Path(p).resolve(), (capture, source, output))
    assert output.parent.is_dir() and (not output.exists() or not any(output.iterdir()))
    paths = [capture/"enriched_raw.json", source/"features.json", source/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_goal_distribution.py",
             ROOT/"scripts/research_change_compact.py"]
    raw, features, before = [json.loads(p.read_text()) for p in paths[:3]]
    if "shot_features" not in features[0]:
        from scripts.research_change_shots import build_features
        features = build_features(raw, features)
        paths.append(ROOT/"scripts/research_change_shots.py")
    ri, fi = ({r["id"]: r for r in records} for records in (raw, features))
    assert len(features) == 1867 and len(before) == 258 and len(raw) == 2156
    output.mkdir(exist_ok=True)
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            probs = {n: fit_predict(past, [fi[r["id"]] for r in targets], ri, kind)
                     for n, kind in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past),
                          "rho": {n: float(v[1]) for n, v in probs.items()}})
            for j, r in enumerate(targets):
                arms = {"market": r["arms"]["market"], "round13_best": r["arms"].get(
                    "round13_best", r["arms"].get("style_linear03_blend50_draw"))}
                for n, (families, rho) in probs.items():
                    for family, ps in families.items():
                        key = n+"_"+family
                        arms[key] = ps[j]
                        for weight in (.25, .5):
                            p = (1-weight)*np.array(arms["market"])+weight*np.array(ps[j])
                            name = key+"_blend"+str(int(weight*100))
                            arms[name] = p.tolist()
                            cond = p[[0, 2]]/p[[0, 2]].sum()
                            pd = arms["round13_best"][1]
                            arms[name+"_draw"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "finite shot score folds complete", flush=True)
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
    for n in ("capture", "source", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.output)
