"""真实三盘先验与历史同比分特征；固定候选版本，不授予生产资格。"""
import math

from domain import direction_training as history
from domain.market_devig import power
from domain.market_quality import assess_full_real_market
from domain.market_water import normalize_water_pair
from domain.odds import parse_handicap_value

FEATURES = ["signed_expected_gap", "expected_total", "absolute_expected_gap",
            "signed_recent_gap_change", "signed_finishing_gap", "mean_log_finishing",
            "recent_low_score_rate", "recent_pace_change", "venue_gap_change",
            "signed_attack_gap", "signed_defense_advantage", "signed_conceding_gap",
            "market_home", "market_draw", "market_away", "market_absolute_gap",
            "market_draw_relative", "asian_line", "asian_home_probability",
            "totals_line", "totals_over_probability",
            "score_00_probability", "score_11_probability", "score_22_probability",
            "score_33plus_probability", "score_draw_probability", "total_balance_interaction"]
PRODUCER = "independent_league_market_score_training_v1"
INPUT_SCHEMA = "direction_market_score_window_v1"
SETTINGS = dict(history.SETTINGS)
MINIMUM_ROWS = 20


def score_features(gap, total):
    """独立Poisson同比分质量；只依赖历史估计λ，不读取目标赛果。"""
    if not math.isfinite(gap) or not math.isfinite(total) or total <= 0 or total > 10:
        raise ValueError("direction_score_intensity_invalid")
    home = total/(1+math.exp(-gap))
    away = total-home
    term, diagonal = math.exp(-total), []
    for k in range(80):
        diagonal.append(term)
        term *= home*away/(k+1)**2
    return [*diagonal[:3], math.fsum(diagonal[3:]), math.fsum(diagonal), total*abs(gap)]


def market_features(market):
    if not assess_full_real_market(market)["passed"]:
        raise ValueError("direction_real_three_markets_required")
    euro, asian, totals = [market[k]["final"] for k in ("欧赔", "亚值", "大小球")]
    prior = power([float(euro[k]) for k in ("home", "draw", "away")])
    line = parse_handicap_value(asian.get("handicap_value"))
    text_line = parse_handicap_value(next((asian[k] for k in
        ("handicap", "handicap_text", "盘口值") if asian.get(k) not in (None, "")), None))
    if line is None:
        line = text_line
    elif text_line is not None and abs(line-text_line) > 1e-9:
        raise ValueError("direction_asian_line_conflict")
    asian_price = normalize_water_pair(asian, ("home_water", "away_water"),
        market["亚值"].get("format") or market["亚值"].get("water_format"))
    totals_price = normalize_water_pair(totals, fallback_format=
        market["大小球"].get("format") or market["大小球"].get("water_format"))
    total_line = parse_handicap_value(totals.get("line"))
    if (line is None or total_line is None or total_line <= 0
            or not asian_price["available"] or not totals_price["available"]):
        raise ValueError("direction_market_numeric_fields_invalid")
    return {"market_prior": prior, "market_features": [
        *prior, abs(prior[0]-prior[2]), prior[1]/max(prior[0], prior[2]),
        line, asian_price["home_water_prob"], total_line, totals_price["over_prob"]],
        "water_formats": [asian_price["format"], totals_price["format"]]}


def vector(target, past, market):
    observed = market_features(market)
    feature = history.vector(target, past)
    if feature is None:
        return None
    base = feature["direction_features"]
    return {**feature, **observed, "direction_features":
            base+observed["market_features"]+score_features(base[0], base[1])}


def fit(rows, *, league, cutoff):
    if len(rows) < MINIMUM_ROWS:
        raise ValueError("direction_market_training_cold_start")
    return history.fit(rows, league=league, cutoff=cutoff, feature_names=FEATURES, market_offset=True)


def probabilities(model, values, market_prior):
    return history.probabilities(model, values, market_prior)


def documents(model, *, input_schema):
    result = history.documents(model, input_schema=input_schema)
    result["fusion"] = {"schema": "fusion_candidate_v1", "method": "real_market_log_offset",
                        "devig": "power"}
    for name, spec in result["features"]["features"].items():
        spec["transform_version"] = INPUT_SCHEMA
        spec["source_family"] = ("real_three_markets" if name in FEATURES[12:21]
                                else "season_isolated_history")
    return result
