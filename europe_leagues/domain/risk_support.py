"""样本支持、冷门定义、估计分歧与模拟暴露；不凭高概率认证可靠性。"""
import math
from domain.prediction_evidence import probabilities


ALGORITHMS = {
    "poisson": {"algorithm": "Poisson score distribution", "family": "goal_model"},
    "dixon_coles": {"algorithm": "Dixon-Coles low-score correction", "family": "goal_model"},
    "bayesian": {"algorithm": "shared Poisson prior adjustment", "family": "goal_model"},
    "logistic_regression": {"algorithm": "fixed-coefficient logistic baseline", "family": "handcrafted"},
    "random_forest": {"algorithm": "handcrafted sigmoid score; no trained forest", "family": "handcrafted"},
    "xg": {"algorithm": "shot-weight xG proxy with Poisson probability mapping", "family": "goal_proxy"},
    "expert": {"algorithm": "handcrafted expert score", "family": "handcrafted"},
    "ensemble": {"algorithm": "fusion of existing component predictions", "family": "derived"},
    "elo": {"algorithm": "Elo rating probability mapping", "family": "rating"},
    "glicko": {"algorithm": "Glicko rating probability mapping", "family": "rating"},
}


def similarity_support(rows, *, league, rules, phase, cutoff_date, as_of, policy):
    from domain.evidence_records import evidence_eligible
    selected = [row for row in rows if row.get("league") == league
                and row.get("rules") == rules and row.get("phase") == phase
                and evidence_eligible(row, as_of=as_of, cutoff_date=cutoff_date)]
    weights = [float(row.get("weight", 0)) for row in selected]
    if any(not math.isfinite(w) or w < 0 for w in weights):
        raise ValueError("similarity_weight_invalid")
    total, squares = sum(weights), sum(w * w for w in weights)
    ess = total * total / squares if squares else 0
    from domain.uncertainty import time_block_interval
    interval_rows = [{"match_date": row["match_date"], "value": float(row["outcome"]), "weight": weight}
                     for row, weight in zip(selected, weights)
                     if isinstance(row.get("outcome"), (bool, int, float)) and row["outcome"] in (0, 1)]
    interval = time_block_interval(interval_rows) if len(interval_rows) == len(selected) else {
        "available": False, "reason": "outcome_labels_missing"}
    qualified = (isinstance(policy, dict) and policy.get("qualified") is True
                 and len(selected) >= policy.get("minimum_n", float("inf"))
                 and ess >= policy.get("minimum_ess", float("inf"))
                 and interval.get("available") is True
                 and interval.get("block_count", 0) >= policy.get("minimum_blocks", float("inf")))
    return {"n": len(selected), "ess": ess, "weight_sum": total,
            "relaxations": [], "probability_adjustment_authorized": qualified,
            "interval_method": "time_block_percentile", "estimation_interval": interval}


def js_disagreement(models):
    values = [p for model in models if (p := probabilities(model)) is not None]
    if len(values) < 2:
        return None
    mean = [sum(p[i] for p in values) / len(values) for i in range(3)]
    return sum(sum(p[i] * math.log(p[i] / mean[i]) for i in range(3) if p[i])
               for p in values) / len(values)


def governance_audit(result):
    manifest = result.get("model_manifest") or {}
    support = manifest.get("acceptance") or {}
    models = result.get("model_predictions") or {}
    market = (result.get("market_snapshot") or {}).get("欧赔") or {}
    quote = market.get("latest_as_of") or {}
    market_prob = None
    try:
        raw = [1 / float(quote[name]) for name in ("home", "draw", "away")]
        market_prob = [p / sum(raw) for p in raw]
    except (ValueError, TypeError, KeyError, ZeroDivisionError):
        pass
    favorite = ("home", "draw", "away")[max(range(3), key=market_prob.__getitem__)] if market_prob else None
    probability = probabilities(result.get("final_probabilities"))
    upset = {"market_favorite": favorite, "definition": "frozen_market_favorite_not_win",
             "heat": "HEAT_UNKNOWN", "heat_reason": "price_and_kelly_do_not_prove_traded_flow",
             "draw_component": probability[1] if probability else None,
             "other_win_component": (probability[2] if favorite == "home" else probability[0])
             if probability and favorite in ("home", "away") else None,
             "counterevidence": [], "action": "await_qualified_signal",
             "release_condition": "verified_independent_evidence"}
    qualified = support.get("passed") is True and support.get("mode") == "LIVE_FROZEN"
    if market_prob and probability and favorite in ("home", "away"):
        favorite_index = 0 if favorite == "home" else 2
        if probability[favorite_index] >= market_prob[favorite_index]:
            upset["counterevidence"].append("model_favorite_probability_not_below_market")
        upset["market_probability"] = 1 - market_prob[favorite_index]
        upset["model_probability"] = 1 - probability[favorite_index]
        upset["label"] = ("DIVERGENCE" if probability[favorite_index] < market_prob[favorite_index]
                          else "SUPPORT")
    reliability = {"grade": "C", "probability_is_reliability": False,
                   "calibration_support": support.get("sample_count"),
                   "real_qualification": qualified, "estimation_interval": None,
                   "interval_reason": "no_qualified_time_block_interval_artifact",
                   "model_js": js_disagreement(models.values()) if isinstance(models, dict) else None}
    from domain.evidence_dependencies import dependency_audit, candidate_evidence_audit
    graph = ((manifest.get("parameters") or {}).get("evidence_dependencies") or
             {name: {"depends_on": [], "evidence_ids": []} for name in models})
    try:
        dependencies = dependency_audit(graph)
    except (ValueError, TypeError, AttributeError):
        dependencies = {"passed": False, "reason": "dependency_graph_invalid",
                        "probability_adjustment_authorized": False}
    ledger = result.get("adjustment_ledger") or (
        (result.get("realtime") or {}).get("context_applied") or {}).get("adjustment_ledger") or {}
    candidates = candidate_evidence_audit(
        ledger.get("entries") or [], baseline=ledger.get("baseline") or result.get("final_probabilities"),
        manifest=manifest, evidence_bindings=result.get("evidence_bindings") or {})
    return {"model_components": {name: ALGORITHMS.get(name, {"algorithm": "unregistered"})
                                  for name in models} if isinstance(models, dict) else {},
            "market_baseline": market_prob, "upset_signal": upset, "reliability": reliability,
            "dependency_audit": dependencies, "candidate_evidence_audit": candidates,
            "simulation": {"enabled": False, "stake_fraction": 0.0,
                           "reason": "simulation_policy_and_daily_exposure_not_qualified"}}


def optimal_simulation_fraction(returns, *, single_cap, remaining_day_cap, enabled=False):
    """真实五态收益的log效用最大化，默认关闭且不会执行投注。"""
    if not enabled:
        return 0.0
    if not returns or not all(math.isfinite(p) and math.isfinite(r) and p >= 0 and r >= -1
                              for p, r in returns) or abs(sum(p for p, _ in returns) - 1) > 1e-8:
        raise ValueError("return_distribution_invalid")
    cap = min(single_cap, remaining_day_cap)
    if not math.isfinite(cap) or not 0 <= cap < 1:
        raise ValueError("simulation_cap_invalid")
    if sum(p * r for p, r in returns) <= 0:
        return 0.0
    lower, upper = 0.0, cap
    for _ in range(60):
        midpoint = (lower + upper) / 2
        derivative = sum(p * r / (1 + midpoint * r) for p, r in returns)
        if derivative > 0:
            lower = midpoint
        else:
            upper = midpoint
    return (lower + upper) / 2
