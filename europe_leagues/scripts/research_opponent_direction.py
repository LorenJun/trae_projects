"""按同赛季历史迭代校正对手xG；比分与方向残差均排除目标北京日。"""
import argparse
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_market_direction_residual import metrics, softmax

POLICY = {"schema": "opponent_adjusted_direction_research_v1", "iterations": 24,
          "prior_games": 6, "half_life_days": 60, "old_weight": .25,
          "outcome_ridge": .5, "outcome_steps": 100,
          "same_beijing_day_exclusive": True, "league_independent": True,
          "old_minimum_gap_days": 2, "minimum_team_games": 3,
          "production_activation": False, "untouched_holdout": False,
          "previously_inspected_cohort": True}


def strengths(past, day):
    clock = date.fromisoformat(day)
    observations = []
    for row in past:
        weight = 2**(-(clock-date.fromisoformat(row["date"])).days/POLICY["half_life_days"])
        for side in (0, 1):
            observations.append((row[("home_id", "away_id")[side]],
                row[("away_id", "home_id")[side]], side, row["xg"][side], weight))
    base = [max(.3, sum(xg*w for _, _, s, xg, w in observations if s == side)/
                sum(w for _, _, s, _, w in observations if s == side)) for side in (0, 1)]
    teams = {team for team, _, _, _, _ in observations}
    attack, defense = {t: 1. for t in teams}, {t: 1. for t in teams}
    prior = POLICY["prior_games"]*sum(base)/2
    for _ in range(POLICY["iterations"]):
        af, ad, df, dd = ({t: prior for t in teams} for _ in range(4))
        for team, opponent, side, xg, weight in observations:
            af[team] += weight*xg
            ad[team] += weight*base[side]*defense[opponent]
            df[opponent] += weight*xg
            dd[opponent] += weight*base[side]*attack[team]
        attack = {t: .5*attack[t]+.5*max(.4, min(2.5, af[t]/ad[t])) for t in teams}
        defense = {t: .5*defense[t]+.5*max(.4, min(2.5, df[t]/dd[t])) for t in teams}
    return base, attack, defense


def poisson(lambdas):
    arrays = []
    for value in lambdas:
        ps = [math.exp(-value)]
        for goals in range(1, 31):
            ps.append(ps[-1]*value/goals)
        arrays.append(ps)
    prob = [0., 0., 0.]
    for h, hp in enumerate(arrays[0]):
        for a, ap in enumerate(arrays[1]):
            prob[0 if h > a else 1 if h == a else 2] += hp*ap
    return [p/sum(prob) for p in prob]


def feature_rows(raw):
    result, cache = [], {}
    for row in sorted(raw, key=lambda r: (r["date"], r["league"], r["id"])):
        key = row["league"], row["season"], row["date"]
        if key not in cache:
            minimum = 2 if row["season"] == "2025" else 1
            past = [r for r in raw if r["league"] == row["league"] and r["season"] == row["season"]
                    and (date.fromisoformat(row["date"])-date.fromisoformat(r["date"])).days >= minimum]
            cache[key] = (past, strengths(past, row["date"]) if past else None)
        past, state = cache[key]
        if not state or any(sum(t in (r["home_id"], r["away_id"]) for r in past) < 3
                            for t in (row["home_id"], row["away_id"])):
            continue
        base, attack, defense = state
        h, a = row["home_id"], row["away_id"]
        lambdas = [max(.15, min(5., base[0]*attack[h]*defense[a])),
                   max(.15, min(5., base[1]*attack[a]*defense[h]))]
        gap = math.log(lambdas[0]/lambdas[1])
        features = [gap, sum(lambdas), abs(gap), math.exp(-sum(lambdas))]
        result.append({**row, "opponent_features": features, "lambdas": lambdas,
                       "offset": poisson(lambdas), "opponent_dependency_ids": [r["id"] for r in past],
                       "maximum_dependency_date": max(r["date"] for r in past)})
    return result


def fit(rows):
    weights = [POLICY["old_weight"] if r["season"] == "2025" else 1. for r in rows]
    total = sum(weights)
    means = [sum(w*r["opponent_features"][j] for w, r in zip(weights, rows))/total for j in range(4)]
    scales = [max(.1, math.sqrt(sum(w*(r["opponent_features"][j]-means[j])**2
                                  for w, r in zip(weights, rows))/total)) for j in range(4)]
    xs = [[1.]+[(v-m)/s for v, m, s in zip(r["opponent_features"], means, scales)] for r in rows]
    beta = [[0.]*5 for _ in range(3)]
    offsets = [[math.log(p) for p in r["offset"]] for r in rows]
    for step in range(POLICY["outcome_steps"]):
        gradients = [[0.]*5 for _ in range(3)]
        for row, x, offset, w in zip(rows, xs, offsets, weights):
            prob = softmax([o+sum(b*v for b, v in zip(coef, x)) for o, coef in zip(offset, beta)])
            for k in range(3):
                error = w/total*(prob[k]-int(row["label"] == k))
                for j, value in enumerate(x):
                    gradients[k][j] += error*value
        rate = .2/math.sqrt(1+step/40)
        beta = [[b-rate*(g+POLICY["outcome_ridge"]*b) for b, g in zip(coef, grad)]
                for coef, grad in zip(beta, gradients)]
    return {"means": means, "scales": scales, "coefficients": beta,
            "training_ids": [r["id"] for r in rows],
            "maximum_training_date": max(r["date"] for r in rows)}


def predict(model, row):
    x = [1.]+[(v-m)/s for v, m, s in zip(row["opponent_features"], model["means"], model["scales"])]
    return softmax([math.log(p)+sum(b*v for b, v in zip(coef, x))
                    for p, coef in zip(row["offset"], model["coefficients"])])


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    raw_path = source/"training/raw_rows.json"
    market_path = source/"verified/predictions.json"
    ready = feature_rows(json.loads(raw_path.read_text()))
    index = {r["id"]: r for r in ready}
    market = [r for r in json.loads(market_path.read_text()) if r["market_passed"]]
    if len(ready) != 1390 or len(market) != 258 or any(r["id"] not in index for r in market):
        raise ValueError("feature_or_market_denominator_changed")
    output.mkdir()
    predictions, packages = [], []
    arms = ("market", "native_model", "opponent_poisson", "opponent_outcome", "opponent_market_blend")
    for day in sorted({r["date"] for r in market}):
        todays = [r for r in market if r["date"] == day]
        for league in sorted({r["league"] for r in todays}):
            past = [r for r in ready if r["league"] == league and r["date"] < day]
            model = fit(past)
            packages.append({"league": league, "date": day, "model": model})
            for row in (r for r in todays if r["league"] == league):
                features = index[row["id"]]
                prob = predict(model, features)
                mp = row["market_binding"]["market_prob"]
                predictions.append({"id": row["id"], "league": league, "date": day, "label": row["label"],
                    "home": row["home"], "away": row["away"], "goals": row["goals"],
                    "arms": dict(zip(arms, (mp, row["probabilities"]["stronger_ridge"],
                        features["offset"], prob, [.85*m+.15*p for m, p in zip(mp, prob)])))})
        print(day, len(predictions), "opponent-adjusted predictions completed", flush=True)
    summary = {"policy": POLICY, "feature_rows": len(ready),
        "overall": {arm: metrics(predictions, arm) for arm in arms},
        "by_league": {league: {arm: metrics([r for r in predictions if r["league"] == league], arm)
                              for arm in arms} for league in sorted({r["league"] for r in market})},
        "by_month": {month: {arm: metrics([r for r in predictions if r["date"][:7] == month], arm)
                            for arm in arms} for month in sorted({r["date"][:7] for r in market})},
        "production_activation": False, "time_leakage_violations": 0,
        "scope": "posthoc_real_markets_prior_day_opponent_adjustment"}
    for name, data in (("policy", POLICY), ("features", ready), ("packages", packages),
                       ("predictions", predictions), ("summary", summary)):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
         for p in (raw_path, market_path, Path(__file__))}, indent=2)+"\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.output)["overall"], ensure_ascii=False, indent=2))
