"""历史真实比分学习共同进球成分，检验独立泊松对平局的压制。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import gammaln, logsumexp
from scipy.stats import skellam
from scripts.research_change_direction import summarize

GRID = [0., .1, .2, .35, .5, .65]
SPECS = {f"shared_{mode}_prior{prior}": (mode, prior)
         for mode in ("league", "pace", "gap") for prior in (10, 40)}
POLICY = {"scope": "postmatch_refetch_research", "production_activation": False,
          "league_independent": True, "same_beijing_day_exclusive": True,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "shared_fraction_grid": GRID, "old_weight": .25,
          "selection": "past_only_score_likelihood_penalized_towards_zero",
          "reprice_after_correlation": False,
          "target_goals_consumed": False,
          "pricing_fit_remains_independence_assumption": True}


def bucket(r, mode):
    x = r["priced_features"]
    if mode == "pace":
        return int(x[2] >= 2.5)+int(x[2] >= 3.2)
    if mode == "gap":
        return int(abs(x[3]) >= .5)+int(abs(x[3]) >= 1.)
    return 0


def rates(r, fraction):
    h, a = r["priced_features"][:2]
    common = fraction*min(h, a)
    return h-common, a-common, common


def score_log_probability(r, fraction):
    h, a, common = rates(r, fraction)
    gh, ga = r["goals"]
    terms = []
    for k in range(min(gh, ga)+1):
        if common == 0 and k:
            continue
        terms.append(-(h+a+common)+(gh-k)*np.log(h)+(ga-k)*np.log(a)
                     +(k*np.log(common) if k else 0)
                     -gammaln(gh-k+1)-gammaln(ga-k+1)-gammaln(k+1))
    return float(logsumexp(terms))


def fit_predict(past, targets, spec):
    mode, prior = spec
    probabilities = []
    for r in targets:
        train = [q for q in past if bucket(q, mode) == bucket(r, mode)]
        if not train:
            fraction = 0.
        else:
            w = np.array([.25 if q["season"] == "2025" else 1. for q in train])
            scores = [sum(weight*score_log_probability(q, fraction)
                          for q, weight in zip(train, w))-prior*fraction*fraction
                      for fraction in GRID]
            fraction = GRID[int(np.argmax(scores))]
        h, a, _ = rates(r, fraction)
        p = np.array([skellam.sf(0, h, a), skellam.pmf(0, h, a), skellam.cdf(-1, h, a)])
        assert np.isfinite(p).all() and (p > 0).all()
        probabilities.append((p/p.sum()).tolist())
    return probabilities


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    features, before = [json.loads((source/(n+".json")).read_text())
                        for n in ("features", "predictions")]
    assert len(features) == 1433 and len(before) == 258
    fi = {r["id"]: r for r in features}
    paths = [source/"features.json", source/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_direction.py"]
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            ps = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                  for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                best = r["arms"]["round13_best"]
                arms = {"market": r["arms"]["market"], "round13_best": best,
                        "pricing_poisson": r["arms"]["pricing_poisson"]}
                for n, p in ps.items():
                    arms[n] = p[j]
                    arms[n+"_blend50"] = (.5*np.array(p[j])+.5*np.array(arms["market"])).tolist()
                    pd = p[j][1]
                    cond = np.array(best)[[0, 2]]/sum(np.array(best)[[0, 2]])
                    arms[n+"_old_direction"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                    cond = np.array(p[j])[[0, 2]]/sum(np.array(p[j])[[0, 2]])
                    arms[n+"_old_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "shared goal component complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "feature_rows": len(features)}
    for n, data in (("predictions", rows), ("folds", folds), ("summary", summary),
                    ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(),
                           key=lambda item: item[1]["hits"], reverse=True)[:5], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.source, a.output)
