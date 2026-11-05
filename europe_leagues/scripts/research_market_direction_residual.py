"""真实三盘基线上的联赛独立残差研究；逐日排除、保留盘口独立成绩。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

POLICY = {
    "schema": "market_direction_residual_research_v1",
    "same_beijing_day_exclusive": True, "league_independent": True,
    "minimum_market_training_rows": 20, "minimum_gate_oof_rows": 20,
    "ridge": .5, "steps": 120, "learning_rate": .2,
    "maximum_logit_correction": .25, "maximum_model_blend": .25,
    "fixed_model_blend": .15, "blend_ridge": .1,
    "production_activation": False, "historical_market_scope": "posthoc_research",
    "previously_inspected_cohort": True, "untouched_holdout": False,
    "feature_indices": [0, 1, 2, 3, 4, 6, 8],
}


def softmax(values):
    exps = [math.exp(v-max(values)) for v in values]
    return [v/sum(exps) for v in exps]


def loss(prob, label):
    return -math.log(max(1e-12, prob[label])) + .5*sum(
        (p-int(k == label))**2 for k, p in enumerate(prob))


def blend(market, model, weight):
    return [(1-weight)*m+weight*p for m, p in zip(market, model)]


def values(row):
    market = row["market_binding"]["market_prob"]
    model = row["probabilities"]["stronger_ridge"]
    # Signed discrepancy distinguishes genuine incremental team information
    # from strength already priced by the market.
    return [math.log(model[0]/model[2])-math.log(market[0]/market[2])] + [
        row["direction_features"][i] for i in POLICY["feature_indices"]]


def fit(past):
    xs = [values(row) for row in past]
    width = len(xs[0])
    means = [sum(x[j] for x in xs)/len(xs) for j in range(width)]
    scales = [max(.1, math.sqrt(sum((x[j]-means[j])**2 for x in xs)/len(xs)))
              for j in range(width)]
    design = [[1.]+[(v-m)/s for v, m, s in zip(x, means, scales)] for x in xs]
    beta = [[0.]*(width+1) for _ in range(3)]
    for step in range(POLICY["steps"]):
        gradients = [[0.]*(width+1) for _ in range(3)]
        for row, x in zip(past, design):
            logits = [math.log(p)+sum(b*v for b, v in zip(coef, x))
                      for p, coef in zip(row["market_binding"]["market_prob"], beta)]
            prob = softmax(logits)
            for k in range(3):
                error = (prob[k]-int(row["label"] == k))/len(past)
                for j, v in enumerate(x):
                    gradients[k][j] += error*v
        rate = POLICY["learning_rate"]/math.sqrt(1+step/40)
        beta = [[b-rate*(g+POLICY["ridge"]*b) for b, g in zip(coef, grad)]
                for coef, grad in zip(beta, gradients)]
    return {"means": means, "scales": scales, "coefficients": beta,
            "training_ids": [r["id"] for r in past],
            "maximum_training_date": max(r["date"] for r in past)}


def predict(model, row):
    x = [1.]+[(v-m)/s for v, m, s in zip(values(row), model["means"], model["scales"])]
    raw = [sum(b*v for b, v in zip(coef, x)) for coef in model["coefficients"]]
    center = sum(raw)/3
    bound = POLICY["maximum_logit_correction"]
    correction = [max(-bound, min(bound, value-center)) for value in raw]
    return softmax([math.log(p)+v for p, v in zip(row["market_binding"]["market_prob"], correction)])


def blend_weight(past):
    if len(past) < POLICY["minimum_market_training_rows"]:
        return 0.
    # Convex one-dimensional objective; bounded ternary minimization uses
    # only already finished prior-day league samples, never target labels.
    def objective(weight):
        return sum(loss(blend(r["market_binding"]["market_prob"],
                              r["probabilities"]["stronger_ridge"], weight), r["label"])
                   for r in past)/len(past)+POLICY["blend_ridge"]*weight*weight
    low, high = 0., POLICY["maximum_model_blend"]
    for _ in range(45):
        a, b = (2*low+high)/3, (low+2*high)/3
        if objective(a) <= objective(b):
            high = b
        else:
            low = a
    weight = (low+high)/2
    return weight if objective(weight) < objective(0.) else 0.


def metrics(rows, arm):
    confusion = [[0]*3 for _ in range(3)]
    for row in rows:
        prob = row["arms"][arm]
        confusion[row["label"]][max(range(3), key=prob.__getitem__)] += 1
    n = len(rows)
    return {
        "samples": n, "hits": sum(confusion[k][k] for k in range(3)),
        "accuracy": round(100*sum(confusion[k][k] for k in range(3))/n, 4),
        "nll": round(-sum(math.log(r["arms"][arm][r["label"]]) for r in rows)/n, 6),
        "brier": round(sum(sum((p-int(k == r["label"]))**2 for k, p in
                             enumerate(r["arms"][arm])) for r in rows)/n, 6),
        "confusion_actual_rows": confusion,
        "draw_hits": confusion[1][1],
        "draw_false_positives": confusion[0][1]+confusion[2][1],
        "away_hits": confusion[2][2],
        "away_false_positives": confusion[0][2]+confusion[1][2],
    }


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new_directory")
    # Read-only validation of the frozen cohort and the independently recorded
    # source hashes. Do not regenerate evidence files in the prior experiment.
    for path, expected in json.loads((source/"source_hashes.json").read_text()).items():
        frozen = source/"sources"/(expected+Path(path).suffix)
        for checked in (Path(path), frozen):
            if hashlib.sha256(checked.read_bytes()).hexdigest() != expected:
                raise ValueError("frozen_market_source_changed:"+str(checked))
    raw = json.loads((source/"predictions.json").read_text())
    rows = sorted((r for r in raw if r["market_passed"]), key=lambda r: (r["date"], r["league"], r["id"]))
    if len(rows) != 258 or len({r["id"] for r in rows}) != 258:
        raise ValueError("market_denominator_changed")
    arms = ("market", "native_model", "fixed_blend", "prior_day_blend", "bounded_residual", "gated_residual")
    output.mkdir()
    (output/"policy.json").write_text(json.dumps(POLICY, indent=2)+"\n")
    predictions, packages = [], []
    days = sorted({r["date"] for r in rows})
    for day in days:
        todays = [r for r in rows if r["date"] == day]
        for league in sorted({r["league"] for r in todays}):
            past = [r for r in rows if r["league"] == league and r["date"] < day]
            oof = [r for r in predictions if r["league"] == league and r["date"] < day
                   and r["residual_trained"]]
            trained = len(past) >= POLICY["minimum_market_training_rows"]
            model = fit(past) if trained else None
            weight = blend_weight(past)
            enabled = (len(oof) >= POLICY["minimum_gate_oof_rows"]
                       and sum(loss(r["arms"]["bounded_residual"], r["label"])-
                               loss(r["arms"]["market"], r["label"]) for r in oof) < 0)
            if model and any(r["date"] >= day or r["league"] != league for r in past):
                raise ValueError("residual_training_leakage")
            packages.append({"league": league, "date": day, "model": model,
                             "blend_weight": weight, "gate_enabled": enabled,
                             "gate_oof_ids": [r["id"] for r in oof]})
            for row in (r for r in todays if r["league"] == league):
                market, native = row["market_binding"]["market_prob"], row["probabilities"]["stronger_ridge"]
                residual = predict(model, row) if model else market
                predictions.append({
                    "id": row["id"], "date": day, "league": league, "label": row["label"],
                    "home": row["home"], "away": row["away"], "goals": row["goals"],
                    "residual_trained": trained, "blend_weight": weight,
                    "arms": dict(zip(arms, (market, native, blend(market, native, .15),
                        blend(market, native, weight), residual, residual if enabled else market)))})
        print(day, len(predictions), "samples completed", flush=True)
    summary = {"scope": POLICY["historical_market_scope"], "policy": POLICY,
        "overall": {arm: metrics(predictions, arm) for arm in arms},
        "by_league": {league: {arm: metrics([r for r in predictions if r["league"] == league], arm)
                              for arm in arms} for league in sorted({r["league"] for r in rows})},
        "by_month": {month: {arm: metrics([r for r in predictions if r["date"][:7] == month], arm)
                            for arm in arms} for month in sorted({r["date"][:7] for r in rows})},
        "excluded_ids": [r["id"] for r in raw if not r["market_passed"]],
        "time_leakage_violations": 0, "production_activation": False}
    for name, data in (("predictions", predictions), ("packages", packages), ("summary", summary)):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    paths = [source/"predictions.json", source/"source_hashes.json", Path(__file__)]
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.output)["overall"], ensure_ascii=False, indent=2))
