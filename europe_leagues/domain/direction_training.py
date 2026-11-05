"""12特征历史窗口与共享L2训练；默认旧版本，新版显式提供市场offset。"""
from datetime import date
import math

FEATURES = ["signed_expected_gap", "expected_total", "absolute_expected_gap",
            "signed_recent_gap_change", "signed_finishing_gap", "mean_log_finishing",
            "recent_low_score_rate", "recent_pace_change", "venue_gap_change",
            "signed_attack_gap", "signed_defense_advantage", "signed_conceding_gap"]
PRODUCER = "independent_league_direction_training_v1"
SETTINGS = {"old_weight": .25, "ridge": .15, "steps": 180, "learning_rate": .15}
INPUT_SCHEMA = "direction_history_window_v1"


def vector(target, history):
    """不消费目标比分；原生ID与旧季本地键均只在自身赛季窗口内匹配。"""
    gap = 2 if target["season"] == "2025" else 1
    target_date = date.fromisoformat(target["date"])
    past = sorted((row for row in history
        if row["league"] == target["league"] and row["season"] == target["season"]
        and (target_date-date.fromisoformat(row["date"])).days >= gap),
        key=lambda row: (row["date"], row.get("kickoff", ""), row["id"]))
    if not past:
        return None
    avg = lambda xs: math.fsum(xs)/len(xs)
    league = [max(.3, avg([row["xg"][s] for row in past])) for s in (0, 1)]
    total = sum(league)
    states, dependencies = [], []
    for venue_side, team in enumerate((target["home_id"], target["away_id"])):
        games = [(row, 0 if row["home_id"] == team else 1) for row in past
                 if team in (row["home_id"], row["away_id"])]
        if len(games) < 3:
            return None
        recent = games[-5:]
        venue = [(row, side) for row, side in games if side == venue_side]
        attack, defense = [avg([row["xg"][side ^ against] for row, side in games])
                           for against in (0, 1)]
        va, vd = [(sum(row["xg"][s ^ against] for row, s in venue)+4*base)/(len(venue)+4)
                  for against, base in enumerate((attack, defense))]
        ra, rd = [(sum(row["xg"][s ^ against] for row, s in recent)+4*base)/(len(recent)+4)
                  for against, base in enumerate((attack, defense))]
        finish, concede = [(sum(row["goals"][s ^ against] for row, s in recent)+8)/
                            (sum(row["xg"][s ^ against] for row, s in recent)+8)
                            for against in (0, 1)]
        low = (sum(sum(row["goals"]) <= 2 for row, _ in recent)+
               4*avg([int(sum(row["goals"]) <= 2) for row in past]))/(len(recent)+4)
        pace = (avg([sum(row["xg"]) for row, _ in recent])-
                avg([sum(row["xg"]) for row, _ in games]))/total
        states.append([attack, defense, va, vd, ra, rd, finish, concede, low, pace])
        dependencies.append([row["id"] for row, _ in games])
    h, a = states
    expected = [max(.15, min(5., h[2]*a[3]/league[0])),
                max(.15, min(5., a[2]*h[3]/league[1]))]
    recent = [max(.15, h[4]*a[5]/league[0]), max(.15, a[4]*h[5]/league[1])]
    signed = math.log(expected[0]/expected[1])
    general = math.log(max(.15, h[0]*a[1]/league[0])/
                       max(.15, a[0]*h[1]/league[1]))
    values = [signed, sum(expected), abs(signed), math.log(recent[0]/recent[1])-signed,
              math.log(h[6]/a[6]), math.log(h[6]*a[6])/2, (h[8]+a[8])/2,
              (h[9]+a[9])/2, signed-general,
              math.log(max(.15, h[0])/max(.15, a[0])),
              math.log(max(.15, a[1])/max(.15, h[1])), math.log(a[7]/h[7])]
    if any(not math.isfinite(value) for value in values):
        raise ValueError("direction_feature_nonfinite")
    return {"direction_features": values, "history_dependencies": dependencies,
            "denominator_ids": [row["id"] for row in past],
            "maximum_dependency_date": past[-1]["date"]}


def probabilities(model, values, market_prior=None):
    if len(values) != len(model["features"]) or any(not math.isfinite(v) for v in values):
        raise ValueError("direction_feature_vector_invalid")
    x = [1.]+[(v-m)/s for v, m, s in zip(values, model["means"], model["scales"])]
    logits = [math.fsum(b*v for b, v in zip(beta, x)) for beta in model["coefficients"]]
    if model["algorithm"] == "multinomial_market_offset_l2_v1":
        validate_prior(market_prior)
        logits = [v+math.log(p) for v, p in zip(logits, market_prior)]
    exps = [math.exp(v-max(logits)) for v in logits]
    return [v/math.fsum(exps) for v in exps]


def validate_prior(prior):
    if (not isinstance(prior, list) or len(prior) != 3
            or any(not math.isfinite(p) or p <= 0 for p in prior)
            or not math.isclose(sum(prior), 1., abs_tol=1e-12)):
        raise ValueError("direction_real_market_prior_invalid")


def fit(rows, *, league, cutoff, feature_names=None, market_offset=False):
    """固定超参；标签、标准化与梯度全部限于cutoff北京日前本联赛样本。"""
    date.fromisoformat(cutoff)
    names = list(FEATURES if feature_names is None else feature_names)
    if market_offset:
        for row in rows:
            validate_prior(row.get("market_prior"))
    if (len(rows) < 12 or len({r["id"] for r in rows}) != len(rows)
            or any(r["league"] != league or r["date"] >= cutoff
                   or r["season"] not in ("2025", "2026")
                   or r["label"] not in (0, 1, 2)
                   or len(r["direction_features"]) != len(names)
                   or any(not math.isfinite(v) for v in r["direction_features"]) for r in rows)):
        raise ValueError("direction_training_rows_invalid")
    weights = [SETTINGS["old_weight"] if r["season"] == "2025" else 1. for r in rows]
    total = sum(weights)
    means = [sum(w*r["direction_features"][i] for w, r in zip(weights, rows))/total
             for i in range(len(names))]
    scales = [max(.1, math.sqrt(sum(w*(r["direction_features"][i]-m)**2
              for w, r in zip(weights, rows))/total)) for i, m in enumerate(means)]
    xs = [[1.]+[(v-m)/s for v, m, s in zip(r["direction_features"], means, scales)] for r in rows]
    counts = [sum(w*(r["label"] == k) for w, r in zip(weights, rows)) for k in range(3)]
    beta = [[0. if market_offset else math.log((n+1)/(total+3))]+[0.]*len(names) for n in counts]
    trace = []
    for step in range(SETTINGS["steps"]):
        gradients = [[0.]*len(xs[0]) for _ in range(3)]
        loss = 0.
        for x, row, weight in zip(xs, rows, weights):
            logits = [sum(b*v for b, v in zip(coef, x)) for coef in beta]
            if market_offset:
                logits = [v+math.log(p) for v, p in zip(logits, row["market_prior"])]
            exps = [math.exp(v-max(logits)) for v in logits]
            p = [v/sum(exps) for v in exps]
            loss -= weight/total*math.log(p[row["label"]])
            for k in range(3):
                error = weight/total*(p[k]-int(k == row["label"]))
                for j, value in enumerate(x):
                    gradients[k][j] += error*value
        penalty = SETTINGS["ridge"]/2*sum(b*b for coef in beta for b in coef[1:])
        if step % 30 == 0 or step == SETTINGS["steps"]-1:
            trace.append({"step": step, "weighted_nll_before_step": loss,
                          "penalized_objective_before_step": loss+penalty})
        rate = SETTINGS["learning_rate"]/math.sqrt(1+step/60)
        beta = [[b-rate*(g+(SETTINGS["ridge"]*b if j else 0.))
                 for j, (b, g) in enumerate(zip(coef, grad))] for coef, grad in zip(beta, gradients)]
    return {"algorithm": "multinomial_market_offset_l2_v1" if market_offset else "multinomial_softmax_l2_v1",
            "features": names, "indices": list(range(len(names))), "means": means, "scales": scales, "coefficients": beta,
            "settings": dict(SETTINGS), "training_ids": [r["id"] for r in rows],
            "effective_rows": total, "weighted_label_counts": counts,
            "maximum_training_date": max(r["date"] for r in rows),
            "label_cutoff_exclusive": cutoff, "trace": trace}


def documents(model, *, input_schema):
    """现有固定执行器已经支持任意维度标准化softmax；融合恒等、校准恒等。"""
    return {
        "model": {"schema": "model_candidate_v1", "algorithm": model["algorithm"],
                  "features": list(model["features"]), "means": model["means"], "scales": model["scales"],
                  "intercept": [r[0] for r in model["coefficients"]],
                  "coefficients": [r[1:] for r in model["coefficients"]]},
        "features": {"schema": "features_candidate_v1", "input_schema": input_schema,
                     "features": {name: {"unit": "dimensionless" if name != "expected_total"
                                         else "expected_goals_per_match",
                                         "transform_version": INPUT_SCHEMA,
                                         "source_family": "season_isolated_history"}
                                  for name in model["features"]}},
        "fusion": {"schema": "fusion_candidate_v1", "method": "empirical_league_prior_not_market",
                   "weight": 1., "prior": [1/3, 1/3, 1/3]},
        "calibration": {"schema": "calibration_candidate_v1", "method": "identity"},
        "similarity": {"schema": "similarity_candidate_v1", "method": "disabled"},
        "risk": {"schema": "risk_candidate_v1", "method": "internal_only", "stake_fraction": 0},
    }
