"""逐日研究用主客场、节奏、比分及稳定融合数学；不授予生产资格。"""
import math

from domain.research_walkforward import objective, softmax, transformed

FEATURE_NAMES = [
    "home_xg_for_mean", "home_xg_against_mean", "away_xg_for_mean", "away_xg_against_mean",
    "home_venue_intensity", "away_venue_intensity", "recent_total_xg_delta",
    "recent_total_goals", "low_score_rate", "intensity_gap", "opponent_adjusted_gap",
]
RHO_GRID = [i / 100 for i in range(-25, 26, 5)]


def average(values):
    return math.fsum(values) / len(values)


def enrich(row, finished):
    """所有窗口、对手强度、联赛分母均排除目标北京日；按原生球队ID匹配。"""
    past = [old for old in finished if old["date"] < row["date"]]
    if not past or any(old["league"] != row["league"] for old in past):
        raise ValueError("missing_or_cross_league_history")
    league_xg = [average([old["xg"][i] for old in past]) for i in range(2)]
    team_summary = {}
    for old in past:
        for side, team in enumerate((old["home_id"], old["away_id"])):
            team_summary.setdefault(team, []).append(old["xg"][1 - side])
    attacks, defenses, pace_delta, recent_goals, low_rates, adjusted = [], [], [], [], [], []
    history_ids = {}
    for i, side in enumerate(("home", "away")):
        team = row[side + "_id"]
        history = sorted([old for old in past if team in (old["home_id"], old["away_id"])],
                         key=lambda old: (old["date"], old["kickoff"], old["id"]))
        if len(history) < 3:
            raise ValueError("insufficient_team_history")
        venue = [old for old in history if old[side + "_id"] == team]
        recent = history[-5:]
        def values(matches, against=False):
            return [old["xg"][(0 if old["home_id"] == team else 1) ^ int(against)]
                    for old in matches]
        base_attack, base_defense = average(values(history)), average(values(history, True))
        # Venue windows shrink to each team's complete prior history with four pseudo-games.
        attacks.append((math.fsum(values(venue)) + 4 * base_attack) / (len(venue) + 4))
        defenses.append((math.fsum(values(venue, True)) + 4 * base_defense) / (len(venue) + 4))
        pace_delta.append(average([sum(old["xg"]) for old in recent]) -
                          average([sum(old["xg"]) for old in history]))
        recent_goals.append((sum(sum(old["goals"]) for old in recent) +
                             4 * average([sum(old["goals"]) for old in history])) / (len(recent) + 4))
        low_rates.append((sum(sum(old["goals"]) <= 2 for old in recent) +
                          4 * average([int(sum(old["goals"]) <= 2) for old in past])) / (len(recent) + 4))
        adjusted.append(average([old["xg"][0 if old["home_id"] == team else 1] /
            max(.3, average(team_summary[old["away_id"] if old["home_id"] == team else old["home_id"]]))
            for old in history]))
        history_ids[side] = [old["id"] for old in history]
    # League venue denominator avoids treating away defenses as home defenses.
    lambdas = [max(.15, min(5., attacks[0] * defenses[1] / max(.3, league_xg[0]))),
               max(.15, min(5., attacks[1] * defenses[0] / max(.3, league_xg[1])))]
    vector = row["features"] + lambdas + [average(pace_delta), average(recent_goals),
                                         average(low_rates), abs(lambdas[0] - lambdas[1]),
                                         adjusted[0] - adjusted[1]]
    return {**row, "enriched_features": vector, "score_offsets": lambdas,
            "enriched_history_ids": history_ids, "denominator_ids": [old["id"] for old in past],
            "feature_max_day": max(old["date"] for old in past)}


def model_probability(model, values):
    x = [1.] + [(v - mean) / scale for v, mean, scale in
                zip(values, model["means"], model["scales"])]
    return softmax([math.fsum(a * b for a, b in zip(weights, x))
                    for weights in model["coefficients"]])


def stable_tune(previous):
    """不允许小样本把模型权重调为0；用适当损失调参并向默认值收缩。"""
    if len(previous) < 12:
        return {"weight": 1., "temperature": 1., "count": len(previous), "method": "sparse_defaults"}
    shrink = len(previous) / (len(previous) + 50)
    grid = [.5, .6, .7, .8, .9, 1.]
    selected = min(grid, key=lambda w: (objective([
        (transformed(row, w), row["label"]) for row in previous]), -w))
    weight = 1 - shrink * (1 - selected)
    temperature = min([.8, 1., 1.2, 1.5, 2.], key=lambda t: (
        objective([(transformed(row, weight, t), row["label"]) for row in previous]),
        abs(t - 1)))
    return {"weight": weight, "temperature": 1 + shrink * (temperature - 1),
            "count": len(previous), "method": "past_oof_proper_loss_shrink_50",
            "selected_weight": selected, "selected_temperature": temperature}


def score_inputs(row):
    values = row["enriched_features"]
    return [values[6], values[7], values[8], values[9]]


def fit_score(rows):
    """Poisson回归：主客场xG作offset，过去赛果学习转化率和节奏，L2=1。"""
    xrows = [score_inputs(row) for row in rows]
    means = [average([x[j] for x in xrows]) for j in range(4)]
    scales = [max(.1, math.sqrt(average([(x[j] - means[j]) ** 2 for x in xrows])))
              for j in range(4)]
    xs = [[1.] + [(v - m) / s for v, m, s in zip(x, means, scales)] for x in xrows]
    coefficients = []
    for side in range(2):
        # League-specific, target-independent conversion; mild prior prevents extreme cold start.
        rate = (sum(row["goals"][side] for row in rows) + 8) / (
            sum(row["score_offsets"][side] for row in rows) + 8)
        weights = [math.log(rate)] + [0.] * 4
        for _ in range(250):
            gradient = [0.] * 5
            for row, x in zip(rows, xs):
                eta = math.log(row["score_offsets"][side]) + sum(w * v for w, v in zip(weights, x))
                lam = math.exp(max(-3, min(2.3, eta)))
                for j in range(5):
                    gradient[j] += (lam - row["goals"][side]) * x[j] / len(rows)
            for j in range(5):
                weights[j] -= .03 * (gradient[j] + (weights[j] if j else .1 * (weights[0] - math.log(rate))))
        coefficients.append(weights)
    return {"algorithm": "venue_offset_poisson_ridge_v1", "means": means, "scales": scales,
            "coefficients": coefficients, "training_ids": [row["id"] for row in rows]}


def score_lambdas(model, row):
    x = [1.] + [(v - m) / s for v, m, s in zip(score_inputs(row), model["means"], model["scales"])]
    return [math.exp(max(-3, min(2.3, math.log(row["score_offsets"][side]) +
            sum(w * v for w, v in zip(model["coefficients"][side], x))))) for side in range(2)]


def bounded_rho(lambdas, rho):
    h, a = lambdas
    if not all(math.isfinite(v) and v > 0 for v in lambdas) or not math.isfinite(rho):
        raise ValueError("invalid_score_parameters")
    return max(-.999 / max(h, a), min(.999, .999 / (h * a), rho))


def tau(h, a, lambdas, rho):
    lh, la = lambdas
    if (h, a) == (0, 0):
        return 1 - lh * la * rho
    if (h, a) == (0, 1):
        return 1 + lh * rho
    if (h, a) == (1, 0):
        return 1 + la * rho
    if (h, a) == (1, 1):
        return 1 - rho
    return 1.


def exact_score_probability(lambdas, goals, rho=0.):
    rho = bounded_rho(lambdas, rho)
    return math.exp(sum(-lam + goal * math.log(lam) - math.lgamma(goal + 1)
                        for lam, goal in zip(lambdas, goals))) * tau(*goals, lambdas, rho)


def distribution(lambdas, rho=0.):
    """DC四格修正守恒；自适应扩展至单边尾质量<1e-12，再归一有限格。"""
    rho = bounded_rho(lambdas, rho)
    marginals = []
    for lam in lambdas:
        values = [math.exp(-lam)]
        while 1 - math.fsum(values) > 1e-12 or len(values) < 3:
            values.append(values[-1] * lam / len(values))
            if len(values) > 160:
                raise ValueError("score_tail_not_converged")
        marginals.append(values)
    cells = [[h * a * tau(i, j, lambdas, rho) for j, a in enumerate(marginals[1])]
             for i, h in enumerate(marginals[0])]
    mass = math.fsum(math.fsum(line) for line in cells)
    probabilities = [0., 0., 0.]
    for i, line in enumerate(cells):
        for j, value in enumerate(line):
            probabilities[0 if i > j else 1 if i == j else 2] += value / mass
    return {"prob": probabilities, "rho": rho, "lambdas": lambdas, "mass": mass,
            "tail_mass": max(0., 1 - mass),
            "low_draw_prob": (cells[0][0] + cells[1][1]) / mass,
            "top_score": list(max(((i, j) for i, line in enumerate(cells) for j in range(len(line))),
                                 key=lambda ij: cells[ij[0]][ij[1]])),
            "cells": cells}


def tune_rho(previous):
    if len(previous) < 24:
        return {"rho": 0., "count": len(previous), "method": "sparse_independence"}
    def loss(rho):
        return average([-math.log(max(1e-15, exact_score_probability(
            row["lambdas"], row["goals"], rho))) for row in previous]) + .1 * rho * rho
    selected = min(RHO_GRID, key=lambda rho: (loss(rho), abs(rho)))
    return {"rho": selected * len(previous) / (len(previous) + 80),
            "selected_rho": selected, "count": len(previous), "method": "past_oof_score_nll_shrink_80"}


def blend(a, b, weight):
    return [weight * x + (1 - weight) * y for x, y in zip(a, b)]


def tune_full(previous):
    if len(previous) < 24:
        return .5
    selected = min([0., .25, .5, .75, 1.], key=lambda w: (objective([
        (blend(row["dc_prob"], row["feature_prob"], w), row["label"]) for row in previous]),
        abs(w - .5)))
    return .5 + len(previous) / (len(previous) + 80) * (selected - .5)


def auc(rows, key, event):
    pairs = [(row[key], int(event(row))) for row in rows]
    positives, negatives = sum(y for _, y in pairs), sum(1 - y for _, y in pairs)
    if not positives or not negatives:
        return None
    ordered = sorted(pairs)
    rank_sum, start = 0., 0
    while start < len(ordered):
        end = start + 1
        while end < len(ordered) and ordered[end][0] == ordered[start][0]:
            end += 1
        rank_sum += (start + 1 + end) / 2 * sum(y for _, y in ordered[start:end])
        start = end
    return (rank_sum - positives * (positives + 1) / 2) / (positives * negatives)


def describe_arm(rows, arm):
    from domain.research_walkforward import describe
    selected = [{**row, "prob": row["arms"][arm]["prob"]} for row in rows]
    result = describe(selected)
    if not selected:
        return result
    matrix = result["confusion_actual_rows_predicted_columns"]
    tp, fp, fn = matrix[1][1], matrix[0][1] + matrix[2][1], matrix[1][0] + matrix[1][2]
    draw_rows = [{**row, "pdraw": row["prob"][1]} for row in selected]
    result.update(draw_precision=tp / (tp + fp) if tp + fp else None,
                  draw_tp=tp, draw_fp=fp, draw_fn=fn, predicted_draws=tp + fp,
                  draw_auc=auc(draw_rows, "pdraw", lambda r: r["label"] == 1),
                  draw_brier=average([(row["prob"][1] - int(row["label"] == 1)) ** 2 for row in selected]),
                  mean_draw_probability=average([row["prob"][1] for row in selected]))
    # Average precision uses complete tied groups, so ordering cannot bias the answer.
    ranked = sorted(draw_rows, key=lambda r: -r["pdraw"])
    total, cumulative, hits, start, ap = sum(r["label"] == 1 for r in ranked), 0, 0, 0, 0.
    while start < len(ranked):
        end = start + 1
        while end < len(ranked) and ranked[end]["pdraw"] == ranked[start]["pdraw"]:
            end += 1
        new_hits = sum(r["label"] == 1 for r in ranked[start:end])
        hits += new_hits
        cumulative += end - start
        ap += hits / cumulative * new_hits / total if total else 0
        start = end
    result["draw_average_precision"] = ap if total else None
    if all("lambdas" in row["arms"][arm] for row in selected):
        result["score_nll"] = average([-math.log(max(1e-15, exact_score_probability(
            row["arms"][arm]["lambdas"], row["goals"], row["arms"][arm]["rho"]))) for row in selected])
        result["low_draw_brier"] = average([(row["arms"][arm]["low_draw_prob"] -
            int(row["goals"] in ([0, 0], [1, 1]))) ** 2 for row in selected])
    return result
