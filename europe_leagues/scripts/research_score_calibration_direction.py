"""对手校正后学习进球尺度与低比分相关性；不读取目标日赛果。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_opponent_direction import poisson
from scripts.research_market_direction_residual import metrics

POLICY = {"schema": "score_calibration_direction_research_v1",
          "steps": 180, "ridge": .15, "old_weight": .25, "rho_bound": .15,
          "rho_ridge": .2, "same_beijing_day_exclusive": True,
          "league_independent": True, "untouched_holdout": False,
          "previously_inspected_cohort": True, "production_activation": False}


def fit(past):
    weights = [.25 if r["season"] == "2025" else 1. for r in past]
    total = sum(weights)
    # Shared slope shrinks excessive team-strength dispersion, while separate
    # intercepts retain the league's home/away goal scoring baseline.
    parameters = [0., 0., 1.]
    for step in range(POLICY["steps"]):
        gradients = [0., 0., 0.]
        for row, weight in zip(past, weights):
            for side in (0, 1):
                value = math.log(row["lambdas"][side])
                lam = math.exp(parameters[side]+parameters[2]*value)
                error = weight/total*(lam-row["goals"][side])
                gradients[side] += error
                gradients[2] += error*value
        rate = .08/math.sqrt(1+step/60)
        parameters = [p-rate*(g+POLICY["ridge"]*(p-(1. if k == 2 else 0.)))
                      for k, (p, g) in enumerate(zip(parameters, gradients))]
        parameters[2] = max(.3, min(1.5, parameters[2]))
    def rho_objective(rho):
        objective = POLICY["rho_ridge"]*rho*rho
        for row, weight in zip(past, weights):
            lh, la = calibrated_lambdas(parameters, row["lambdas"])
            h, a = row["goals"]
            factor = (1-lh*la*rho if (h, a) == (0, 0) else
                      1+lh*rho if (h, a) == (0, 1) else
                      1+la*rho if (h, a) == (1, 0) else
                      1-rho if (h, a) == (1, 1) else 1.)
            if factor <= 0:
                return float("inf")
            objective -= weight/total*math.log(factor)
        return objective
    # Enforce positivity for every training rate, not just observed low scores.
    ls = [calibrated_lambdas(parameters, r["lambdas"]) for r in past]
    low = max(-POLICY["rho_bound"], max(-.99/max(pair) for pair in ls))
    high = min(POLICY["rho_bound"], min(.99/(pair[0]*pair[1]) for pair in ls))
    for _ in range(55):
        a, b = (2*low+high)/3, (low+2*high)/3
        if rho_objective(a) < rho_objective(b):
            high = b
        else:
            low = a
    return {"parameters": parameters, "rho": (low+high)/2,
            "training_ids": [r["id"] for r in past],
            "maximum_training_date": max(r["date"] for r in past)}


def calibrated_lambdas(parameters, lambdas):
    return [max(.15, min(5., math.exp(parameters[s]+parameters[2]*math.log(v))))
            for s, v in enumerate(lambdas)]


def dc(lambdas, rho):
    h, a = lambdas
    rho = max(-.99/max(lambdas), min(.99/(h*a), rho))
    prob = poisson(lambdas)
    mass = h*a*math.exp(-h-a)*rho
    return [prob[0]+mass, prob[1]-2*mass, prob[2]+mass]


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    for path, expected in json.loads((source/"source_hashes.json").read_text()).items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected:
            raise ValueError("upstream_source_changed:"+path)
    ready = json.loads((source/"features.json").read_text())
    previous = json.loads((source/"predictions.json").read_text())
    indexed = {r["id"]: r for r in ready}
    arms = ("market", "native_model", "opponent_poisson", "goal_calibrated",
            "goal_calibrated_dc", "calibrated_market_blend")
    predictions, packages = [], []
    output.mkdir()
    for day in sorted({r["date"] for r in previous}):
        for league in sorted({r["league"] for r in previous if r["date"] == day}):
            past = [r for r in ready if r["league"] == league and r["date"] < day]
            model = fit(past)
            packages.append({"date": day, "league": league, "model": model})
            for row in (r for r in previous if r["date"] == day and r["league"] == league):
                feature = indexed[row["id"]]
                lambdas = calibrated_lambdas(model["parameters"], feature["lambdas"])
                calibrated, corrected = poisson(lambdas), dc(lambdas, model["rho"])
                mp = row["arms"]["market"]
                predictions.append({**{k: row[k] for k in ("id", "date", "league", "label", "home", "away", "goals")},
                    "lambdas": lambdas, "rho": model["rho"],
                    "arms": dict(zip(arms, (mp, row["arms"]["native_model"], row["arms"]["opponent_poisson"],
                        calibrated, corrected, [.85*m+.15*p for m, p in zip(mp, corrected)])))})
        print(day, len(predictions), "score-calibrated predictions completed", flush=True)
    summary = {"policy": POLICY, "production_activation": False,
        "overall": {arm: metrics(predictions, arm) for arm in arms},
        "by_league": {league: {arm: metrics([r for r in predictions if r["league"] == league], arm)
                              for arm in arms} for league in sorted({r["league"] for r in previous})},
        "by_month": {month: {arm: metrics([r for r in predictions if r["date"][:7] == month], arm)
                            for arm in arms} for month in sorted({r["date"][:7] for r in previous})},
        "scope": "posthoc_score_calibration_prior_day_folds", "time_leakage_violations": 0}
    for name, data in (("policy", POLICY), ("predictions", predictions), ("packages", packages),
                       ("summary", summary)):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
         for p in (source/"features.json", source/"predictions.json", Path(__file__))}, indent=2)+"\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.output)["overall"], ensure_ascii=False, indent=2))
