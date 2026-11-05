"""Additional exploratory draw hurdle candidate, designed after first ablation."""
import json
import math
from pathlib import Path
from analyze import OUT, SOURCE, LEAGUES, queue, diagnostic, save


def draw_features(row, finished):
    past = [r for r in finished if r["date"] < row["date"]]
    prior = (sum(r["label"] == 1 for r in past) + 1) / (len(past) + 3)
    rates = []
    for side in ("home", "away"):
        ids = set(row["history_ids"][side])
        history = [r for r in past if r["id"] in ids]
        assert len(history) == len(ids)
        rates.append((sum(r["label"] == 1 for r in history) + 5 * prior) / (len(history) + 5))
    hf, ha, af, aa = row["features"]
    lh, la = (hf + aa) / 2, (af + ha) / 2
    return [abs(lh - la), lh + la, (lh - la) ** 2, sum(rates) / 2]


def sigmoid(value):
    return 1 / (1 + math.exp(-max(-50, min(50, value))))


def fit_binary(training, finished):
    features = [draw_features(r, finished) for r in training]
    means = [sum(x[j] for x in features) / len(features) for j in range(4)]
    scales = [max(.1, math.sqrt(sum((x[j] - means[j]) ** 2 for x in features) / len(features)))
              for j in range(4)]
    draw_n = sum(r["label"] == 1 for r in training)
    prior = (draw_n + 1) / (len(training) + 2)
    weights = [math.log(prior / (1 - prior))] + [0.] * 4
    standardized = [([1.] + [(x[j] - means[j]) / scales[j] for j in range(4)], r["label"] == 1)
                    for x, r in zip(features, training)]
    for _ in range(400):
        gradient = [0.] * 5
        for x, y in standardized:
            residual = (sigmoid(sum(w * v for w, v in zip(weights, x))) - y) / len(training)
            for j in range(5):
                gradient[j] += residual * x[j]
        for j in range(5):
            weights[j] -= .06 * (gradient[j] + (.5 * weights[j] if j else 0.))
    return {"means": means, "scales": scales, "weights": weights,
            "training_ids": [r["id"] for r in training],
            "training_max_day": max(r["date"] for r in training)}


def main():
    rows = json.loads((OUT / "paired_predictions.json").read_text())
    finished, usable = {}, {}
    for code, league in LEAGUES.items():
        finished[league], usable[league], _ = queue(json.loads((SOURCE / (code + ".raw")).read_text()),
                                                  league=league, cutoff="2026-10-31")
    models = []
    for league, day in sorted({(r["league"], r["date"]) for r in rows}):
        train = [r for r in usable[league] if r["date"] < day]
        model = fit_binary(train, finished[league])
        assert model["training_max_day"] < day
        models.append({"league": league, "date": day, **model})
        for r in rows:
            if r["league"] != league or r["date"] != day:
                continue
            features = draw_features(r, finished[league])
            x = [1.] + [(v - m) / s for v, m, s in zip(features, model["means"], model["scales"])]
            draw = sigmoid(sum(w * v for w, v in zip(model["weights"], x)))
            h, _, a = r["poisson_xg"]
            r["hurdle_draw"] = [(1 - draw) * h / (h + a), draw, (1 - draw) * a / (h + a)]
            r["hurdle_features"] = features
            assert abs(sum(r["hurdle_draw"]) - 1) < 1e-12
    eligible = [r for r in rows if r["market_binding"]["passed"]]
    summary = {"mode": "SECOND_STAGE_EXPLORATORY_NOT_UNTOUCHED_VALIDATION",
               "candidate": "League-independent binary draw logistic L2=.5 400 steps lr .06; four strictly prior nonlinear/draw-rate features; Poisson conditional home-away split.",
               "designed_after_first_ablation": True, "activation": False,
               "summary": diagnostic(eligible, "hurdle_draw"),
               "by_league": {l: diagnostic([r for r in eligible if r["league"] == l], "hurdle_draw")
                             for l in LEAGUES.values()},
               "temporal_blocks": {
                   "before_2026_10_15": diagnostic([r for r in eligible if r["date"] < "2026-10-15"], "hurdle_draw"),
                   "from_2026_10_15": diagnostic([r for r in eligible if r["date"] >= "2026-10-15"], "hurdle_draw")},
               "same_day_leakage": 0}
    save("hurdle_diagnosis.json", summary)
    save("hurdle_predictions.json", rows)
    save("hurdle_packages.json", models)
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
