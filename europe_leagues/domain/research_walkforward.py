"""按北京比赛日扩展窗口研究；使用当前命名数学包，不授予线上资格。"""
from collections import Counter
import math

from domain.candidate_execution import calculate_candidate, validate_documents
from domain.prediction_evidence import metrics

FEATURES = ["home_xg_for_mean", "home_xg_against_mean",
            "away_xg_for_mean", "away_xg_against_mean"]
TEMPERATURES = [.6, .8, 1., 1.2, 1.5, 2., 3.]
MIN_TRAINING = 12
MIN_TUNING = 12


def softmax(values):
    maximum = max(values)
    exp = [math.exp(value - maximum) for value in values]
    return [value / math.fsum(exp) for value in exp]


def fit(rows):
    """与已登记研究生产者相同：400步、L2=.1、学习率=.06。"""
    dimensions = len(rows[0]["features"])
    means = [math.fsum(row["features"][i] for row in rows) / len(rows) for i in range(dimensions)]
    scales = [max(.1, math.sqrt(math.fsum((row["features"][i] - means[i]) ** 2
                                        for row in rows) / len(rows))) for i in range(dimensions)]
    counts = Counter(row["label"] for row in rows)
    prior = [(counts[i] + 1) / (len(rows) + 3) for i in range(3)]
    coefficients = [[math.log(prior[i])] + [0.] * dimensions for i in range(3)]
    # Cache only deterministic row standardization; gradients keep producer order.
    standardized = [([1.] + [(row["features"][i] - means[i]) / scales[i]
                            for i in range(dimensions)], row["label"]) for row in rows]
    for _ in range(400):
        gradient = [[0.] * (dimensions + 1) for _ in range(3)]
        for values, label in standardized:
            probability = softmax([math.fsum(w * v for w, v in zip(weights, values))
                                   for weights in coefficients])
            for i in range(3):
                residual = probability[i] - int(label == i)
                for j in range(dimensions + 1):
                    gradient[i][j] += residual * values[j] / len(rows)
        for i in range(3):
            for j in range(dimensions + 1):
                coefficients[i][j] -= .06 * (gradient[i][j] + (.1 * coefficients[i][j] if j else 0.))
    return {"algorithm": "multinomial_softmax_l2_v1", "means": means, "scales": scales,
            "coefficients": coefficients, "prior": prior,
            "training_ids": [row["id"] for row in rows]}


def documents(model, weight, temperature):
    return {
        "model": {"schema": "model_candidate_v1", "algorithm": model["algorithm"],
                  "features": FEATURES, "means": model["means"], "scales": model["scales"],
                  "intercept": [row[0] for row in model["coefficients"]],
                  "coefficients": [row[1:] for row in model["coefficients"]]},
        "features": {"schema": "features_candidate_v1", "input_schema": "research-native-v1",
                     "features": {name: {"unit": "expected_goals_per_match",
                                         "transform_version": "native_history_mean_v1",
                                         "source_family": "native_team_history"} for name in FEATURES}},
        "fusion": {"schema": "fusion_candidate_v1", "method": "empirical_league_prior_not_market",
                   "weight": weight, "prior": model["prior"]},
        "calibration": {"schema": "calibration_candidate_v1", "method": "temperature",
                        "temperature": temperature},
        "similarity": {"schema": "similarity_candidate_v1", "method": "disabled"},
        "risk": {"schema": "risk_candidate_v1", "method": "internal_only", "stake_fraction": 0},
    }


def infer(package, row):
    snapshot = {"passed": True, "features": {
        name: {"value": value} for name, value in zip(FEATURES, row["features"])}}
    # This numerical snapshot is research only, never a native evidence receipt.
    return calculate_candidate(package, [1 / 3] * 3, snapshot)["candidate"]


def transformed(row, weight, temperature=1.):
    blended = [weight * p + (1 - weight) * prior
               for p, prior in zip(row["model_prob"], row["prior"])]
    return softmax([math.log(max(value, 1e-12)) / temperature for value in blended])


def objective(pairs):
    scores = metrics(pairs)
    return scores["nll"] + scores["brier"]


def tune(previous, pooled, *, league):
    if len(previous) < MIN_TUNING:
        return 1., 1., "fixed_defaults_insufficient_past_oof"
    weight = min([i / 20 for i in range(21)],
                 key=lambda w: objective([(transformed(row, w), row["label"]) for row in previous]))
    local = min(TEMPERATURES, key=lambda t: objective([
        (transformed(row, weight, t), row["label"]) for row in previous]))
    if league == "ligue_1":
        # Pool only observations from days strictly before the target day.
        global_t = min(TEMPERATURES, key=lambda t: objective([
            (transformed(row, row["fitted_weight"], t), row["label"]) for row in pooled]))
        shrink = len(previous) / (len(previous) + 50)
        local = global_t + shrink * (local - global_t)
    return weight, local, "past_oof_nll_plus_brier"


def describe(rows, probability="prob"):
    scores = metrics([(row[probability], row["label"]) for row in rows])
    if not rows:
        return scores
    matrix = [[0] * 3 for _ in range(3)]
    for row in rows:
        matrix[row["label"]][max(range(3), key=lambda i: row[probability][i])] += 1
    n, hits = len(rows), scores["top1_hits"]
    p, z = hits / n, 1.959963984540054
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    scores.update(confusion_actual_rows_predicted_columns=matrix,
                  outcome_order=["home", "draw", "away"],
                  wilson95_percent=[round((center - spread) * 100, 2),
                                    round((center + spread) * 100, 2)],
                  draw_recall=round(matrix[1][1] / sum(matrix[1]), 6) if sum(matrix[1]) else None)
    return scores
