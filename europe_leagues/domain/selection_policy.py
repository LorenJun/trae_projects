"""Unified 1X2 selection gates and scenario-aware cover selection."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple
from math import isfinite
from domain.selection_solver import SelectionConstraints, solve_selection


SCHEMA_VERSION = "2026-10-24.v2"
TAIL_LIMITS = {
    "single_min_probability": 0.60,
    "max_omitted_outcome_probability": 0.25,
    "high_variance_opposite_min_probability": 0.20,
}
LABEL_TO_CODE = {"主胜": "3", "平局": "1", "客胜": "0"}
PROBABILITY_KEYS = {
    "home_win": "主胜",
    "draw": "平局",
    "away_win": "客胜",
    "主胜": "主胜",
    "平局": "平局",
    "客胜": "客胜",
}
HIGH_VARIANCE_LEAGUES = {
    "瑞超",
    "挪超",
    "芬超",
    "英冠",
    "葡超",
    "土超",
    "美职",
    "美职联",
}

POST_REVIEW_TRIAL_PROFILE = "post_review_market_trial_v1"
LEAGUE_DRAW_COVER_SCHEMA = "league_draw_cover_20261123_v1"
LEAGUE_DRAW_LIMITS = {"premier_league": 0.22, "ligue_1": 0.20}


def _league_draw_limit(result: Dict[str, Any]) -> Optional[float]:
    """Candidate risk tolerance, not an estimated draw rate or probability uplift."""
    semantics = (result.get("selection_context") or {}).get("semantics") or {}
    if (result.get("production_qualified") is not False
            or semantics.get("schema") != "candidate_selection_context_v1"):
        return None
    return LEAGUE_DRAW_LIMITS.get(result.get("league_code"))


def _tail_limits(result: Dict[str, Any]) -> Dict[str, float]:
    limits = dict(TAIL_LIMITS)
    if (result.get("selection_risk_profile") == POST_REVIEW_TRIAL_PROFILE
            and result.get("issue_mode") == "market_trial"
            and result.get("production_qualified") is False):
        limits["max_omitted_outcome_probability"] = 0.20
    return limits


def _as_float(value: Any) -> Optional[float]:
    try:
        if value in (None, ""):
            return None
        number = float(value)
        return number if isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _probabilities(result: Dict[str, Any]) -> Dict[str, float]:
    source = result.get("final_probabilities")
    if not isinstance(source, dict) or not source:
        source = result.get("all_probabilities")
    normalized: Dict[str, float] = {}
    for key, value in source.items() if isinstance(source, dict) else []:
        label = PROBABILITY_KEYS.get(str(key))
        probability = _as_float(value)
        if label and probability is not None:
            normalized[label] = max(0.0, probability)
    total = sum(normalized.values())
    if len(normalized) != 3 or total <= 0 or not isfinite(total):
        return {}
    return {label: value / total for label, value in normalized.items()}


def _market_block(result: Dict[str, Any], key: str) -> Dict[str, Any]:
    snapshot = result.get("market_snapshot") if isinstance(result.get("market_snapshot"), dict) else {}
    block = snapshot.get(key)
    return block if isinstance(block, dict) else {}


def _market_final(result: Dict[str, Any], key: str) -> Dict[str, Any]:
    block = _market_block(result, key)
    final = block.get("final")
    return final if isinstance(final, dict) else {}


def _asian_line(result: Dict[str, Any]) -> Optional[float]:
    final = _market_final(result, "亚值")
    return _as_float(final.get("handicap_value") if "handicap_value" in final else final.get("handicap"))


def _totals_context(result: Dict[str, Any]) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    context = result.get("selection_context") or {}
    if (context.get("semantics") or {}).get("schema") == "candidate_selection_context_v1":
        totals = context["totals"]
        return tuple(_as_float(totals.get(k)) for k in ("line", "over", "under"))
    over_under = result.get("over_under") if isinstance(result.get("over_under"), dict) else {}
    line = _as_float(over_under.get("line"))
    over = _as_float(over_under.get("over"))
    under = _as_float(over_under.get("under"))
    if line is None:
        totals = _market_final(result, "大小球")
        from domain.market_water import normalize_water_pair
        market = _market_block(result, "大小球")
        prices = normalize_water_pair(totals, fallback_format=market.get("format") or market.get("water_format"))
        line = _as_float(totals.get("line"))
        over_odds = prices.get("over_decimal")
        under_odds = prices.get("under_decimal")
        if over is None and under is None and over_odds and under_odds and min(over_odds, under_odds) > 1.0:
            over_raw, under_raw = 1.0 / over_odds, 1.0 / under_odds
            total = over_raw + under_raw
            over, under = over_raw / total, under_raw / total
    return line, over, under


def _nested_dicts(value: Any) -> Iterable[Dict[str, Any]]:
    if not isinstance(value, dict):
        return
    yield value
    for nested in value.values():
        if isinstance(nested, dict):
            yield from _nested_dicts(nested)


def _draw_rate_and_short_rest(result: Dict[str, Any]) -> Tuple[Optional[float], bool]:
    draw_rates: List[float] = []
    short_rest = False
    roots = [
        result.get("analysis_context"),
        result.get("match_intelligence"),
        result.get("historical_odds_reference"),
    ]
    context = result.get("selection_context") or {}
    if (context.get("semantics") or {}).get("schema") == "candidate_selection_context_v1":
        roots.append(context.get("state"))
    for root in roots:
        for block in _nested_dicts(root):
            for key in ("draw_rate", "平局率", "recent_draw_rate", "away_draw_rate"):
                value = _as_float(block.get(key))
                if value is not None:
                    draw_rates.append(value / 100.0 if value > 1.0 else value)
            for key in ("rest_days", "days_rest", "days_since_europe", "days_since_continental"):
                value = _as_float(block.get(key))
                if value is not None and value <= 4:
                    short_rest = True
            value = _as_float(block.get("rest_days_league_only"))
            if root is context.get("state") and value is not None and 0 <= value <= 4:
                short_rest = True
            if block.get("played_midweek") or block.get("fixture_congestion"):
                short_rest = True
    return (max(draw_rates) if draw_rates else None), short_rest


def _favorite_overheat(result: Dict[str, Any], primary: str, shallow: bool) -> Tuple[bool, float]:
    euro = _market_block(result, "欧赔")
    initial = euro.get("initial") if isinstance(euro.get("initial"), dict) else {}
    final = euro.get("final") if isinstance(euro.get("final"), dict) else {}
    key = {"主胜": "home", "客胜": "away"}.get(primary)
    if not key or not shallow:
        return False, 0.0
    opening = _as_float(initial.get(key))
    closing = _as_float(final.get(key))
    if not opening or not closing or opening <= 0:
        return False, 0.0
    drop = max(0.0, (opening - closing) / opening)
    return drop > 0.15, drop


def _derived_risk(
    result: Dict[str, Any],
    *,
    top_probability: float,
    gap: float,
    shallow: bool,
    overheat: bool,
    totals_line: Optional[float],
) -> Tuple[int, List[str]]:
    score = 10
    reasons: List[str] = []
    league_name = str(result.get("league_name") or "")
    if league_name in HIGH_VARIANCE_LEAGUES:
        score += 6
        reasons.append("高波动联赛")
    if gap < 0.06:
        score += 24
        reasons.append("概率差极小")
    elif gap < 0.10:
        score += 18
        reasons.append("概率差偏小")
    elif gap < 0.15:
        score += 10
        reasons.append("首选优势不厚")
    if top_probability < 0.45:
        score += 14
        reasons.append("首选概率低于45%")
    elif top_probability < 0.55:
        score += 8
        reasons.append("首选置信一般")
    if overheat:
        score += 14
        reasons.append("欧赔降幅超15%但仍为浅盘")
    if shallow and top_probability < 0.45:
        score += 5
        reasons.append("低置信浅盘")
    if totals_line is not None and totals_line >= 3.0:
        score += 3
        reasons.append("高进球线增加离散")
    return max(0, min(100, score)), reasons


def _market_primary(result: Dict[str, Any]) -> Optional[str]:
    euro = _market_final(result, "欧赔")
    prices = [_as_float(euro.get(key)) for key in ("home", "draw", "away")]
    if all(price is not None and price > 1 for price in prices):
        return ("主胜", "平局", "客胜")[min(range(3), key=lambda i: prices[i])]
    return None


def build_tail_audit(result: Dict[str, Any], selections: Iterable[str] = ()) -> Dict[str, Any]:
    """Audit only pre-match probabilities; limits are risk tolerances, not fitted rates."""
    probabilities = _probabilities(result)
    ranked = sorted(probabilities, key=probabilities.get, reverse=True)
    if len(ranked) != 3:
        return {"available": False, "schema_version": SCHEMA_VERSION}
    primary, second, _ = ranked
    limits = _tail_limits(result)
    omission_limit = limits["max_omitted_outcome_probability"]
    top = probabilities[primary]
    required = [primary]
    reasons: List[str] = []
    squad = result.get("squad_context") or {}
    trial_without_lineup = (
        omission_limit == 0.20
        and not (squad.get("lineup_quality") or {}).get("allowed")
    )
    if trial_without_lineup:
        required.append(second)
        reasons.append("盘口试运行缺少已确认阵容，禁止单胆，至少保护第二概率方向")
    if top < TAIL_LIMITS["single_min_probability"] - 1e-12:
        required.append(second)
        reasons.append(f"单胆遗漏概率{1 - top:.1%}超过40%，禁止单选")
    for label in ranked[1:]:
        if probabilities[label] > omission_limit + 1e-12:
            required.append(label)
            reasons.append(f"{label}概率{probabilities[label]:.1%}超过{omission_limit:.0%}，不得遗漏")
    opposite = {"主胜": "客胜", "客胜": "主胜"}.get(primary)
    variance_cover = (
        opposite is not None
        and str(result.get("league_name") or "") in HIGH_VARIANCE_LEAGUES
        and top < TAIL_LIMITS["single_min_probability"] - 1e-12
        and probabilities[opposite] >= TAIL_LIMITS["high_variance_opposite_min_probability"] - 1e-12
    )
    if variance_cover:
        # A modest draw may be replaced, but a draw above the omission limit stays mandatory.
        if (not trial_without_lineup and second == "平局"
                and probabilities[second] <= omission_limit + 1e-12):
            required = [label for label in required if label != second]
        required.append(opposite)
        reasons.insert(0, f"高波动联赛反向{opposite}{probabilities[opposite]:.1%}，保护胜负两端")

    fusion = result.get("model_fusion_analysis")
    fusion = fusion if isinstance(fusion, dict) else {}
    stage2 = fusion.get("stage2_market_fusion")
    stage2 = stage2 if isinstance(stage2, dict) else {}
    from domain.prediction_evidence import probabilities as verified_probabilities
    model_values = verified_probabilities(fusion.get("stage1_model_only"))
    market_values = verified_probabilities(stage2.get("market_probs"))
    model = dict(zip(("主胜", "平局", "客胜"), model_values)) if (
        fusion.get("two_stage") is True and stage2.get("applied") is True
        and model_values is not None and market_values is not None
    ) else {}
    model_second = sorted(model, key=model.get, reverse=True)[1] if model else None
    model_cover = bool(
        model_second and model_second not in (primary, second)
        and model[model_second] >= probabilities[second] - 1e-12
    )
    if model_cover:
        required.append(model_second)
        reasons.insert(0, f"独立模型第二方向{model_second}{model[model_second]:.1%}被融合降序，必须补防")

    review = result.get("market_review_snapshot")
    review = review if isinstance(review, dict) else {}
    asian = _asian_line(result)
    divergence_draw = primary != "平局" and asian is not None and abs(asian) <= .25 and review.get("alignment") in {
        "euro_asian_divergence", "euro_asian_partial_divergence",
    }
    if divergence_draw:
        required.append("平局")
        reasons.insert(0, "欧亚背离且为浅盘，必须保留防平")
    euro = _market_final(result, "欧赔")
    market_draw = None
    try:
        prices = [float(euro[k]) for k in ("home", "draw", "away")]
        if all(isfinite(p) and p > 1 for p in prices):
            market_draw = (1/prices[1])/sum(1/p for p in prices)
    except (KeyError, TypeError, ValueError):
        pass
    market_draw_cover = primary != "平局" and market_draw is not None and market_draw > omission_limit + 1e-12
    if market_draw_cover:
        required.append("平局")
        reasons.insert(0, f"市场平局概率{market_draw:.1%}超过{omission_limit:.0%}遗漏限额，必须防平")
    league_draw_limit = _league_draw_limit(result)
    league_draw_cover = (
        primary != "平局" and league_draw_limit is not None
        and max(probabilities["平局"], market_draw or 0.) >= league_draw_limit - 1e-12
    )
    if league_draw_cover:
        required.append("平局")
        reasons.insert(0, f"联赛防平门：模型{probabilities['平局']:.1%}/市场{market_draw:.1%}"
                       f"达到{league_draw_limit:.0%}风险限额，必须防平" if market_draw is not None
                       else f"联赛防平门：模型平局{probabilities['平局']:.1%}达到"
                       f"{league_draw_limit:.0%}风险限额，必须防平")
    required = list(dict.fromkeys(required))
    selected = set(selections or required)
    omitted = {label: p for label, p in probabilities.items() if label not in selected}
    return {
        "available": True,
        "schema_version": SCHEMA_VERSION,
        "limits": limits,
        "selection_risk_profile": result.get("selection_risk_profile", "default"),
        "unconfirmed_lineup_single_forbidden": trial_without_lineup,
        "single_remaining_probability": round(1 - top, 6),
        "remaining_probability": round(sum(omitted.values()), 6),
        "omitted_probabilities": omitted,
        "draw_probability": probabilities["平局"],
        "market_draw_probability": market_draw,
        "draw_omitted": "平局" not in selected,
        "market_draw_protection": market_draw_cover,
        **({"league_draw_protection": league_draw_cover,
            "league_draw_cover_policy": {
                "schema": LEAGUE_DRAW_COVER_SCHEMA, "draw_omission_limit": league_draw_limit,
                "probability_uplift": False, "production_qualified": False}}
           if league_draw_limit is not None else {}),
        "mandatory_labels": required,
        "mandatory_reasons": reasons,
        "model_only_probabilities": model,
        "model_only_source": "model_fusion_analysis.stage1_model_only" if model else None,
        "model_runner_up_protection": model_cover,
        "high_variance_two_ends": bool(variance_cover),
        "divergence_draw_protection": divergence_draw,
        "mandatory_covers_passed": set(required).issubset(selected),
        "budget_relaxation_allowed": False,
    }


def required_protection(result: Dict[str, Any], primary: str, secondary: str) -> List[str]:
    """Structured mandatory covers shared by selection, alerts and pool tickets."""
    required = [primary]
    # 实测冻结样本尚未证明模型稳定优于欧赔：反向场至少覆盖盘口首选。
    market_primary = _market_primary(result)
    if market_primary and market_primary != primary:
        required.append(market_primary)
    upset = result.get("upset_potential") or {}
    similarity = result.get("euro_upset_similarity") or upset.get("euro_upset_similarity") or {}
    if similarity.get("available") and similarity.get("recommended_action") == "hedge":
        dominant = similarity.get("dominant_outcome")
        dominant = {"home": "主胜", "draw": "平局", "away": "客胜"}.get(dominant, dominant)
        if dominant in LABEL_TO_CODE:
            required.append(dominant)
    trap = upset.get("laliga_home_pump_away_over_trap") or {}
    if trap.get("detected"):
        required.extend(["平局", "客胜"])
    operation = result.get("dealer_operation_pattern") or {}
    if not operation:
        operation = ((result.get("realtime") or {}).get("context_applied") or {}).get("market_operation_pattern") or {}
    if operation.get("verdict") == "deceptive":
        required.append(secondary)
    required.extend(build_tail_audit(result).get("mandatory_labels", []))
    return list(dict.fromkeys(required))


def build_selection_policy(result: Dict[str, Any]) -> Dict[str, Any]:
    if result.get("prediction_blocked"):
        return {
            "schema_version": SCHEMA_VERSION,
            "available": False,
            "action": "blocked",
            "single_allowed": False,
            "minimum_selection_count": 0,
            "selections": [],
            "selection_codes": [],
            "reasons": [str(result.get("blocked_reason") or "prediction_blocked")],
            "advice": "数据不完整，暂停选择",
        }

    probabilities = _probabilities(result)
    ranked = sorted(probabilities.items(), key=lambda item: item[1], reverse=True)
    if len(ranked) < 3:
        return {
            "schema_version": SCHEMA_VERSION,
            "available": False,
            "action": "insufficient_probabilities",
            "single_allowed": False,
            "minimum_selection_count": 0,
            "selections": [],
            "selection_codes": [],
            "reasons": ["缺少完整胜平负概率"],
            "advice": "数据不足，不建议选择",
        }

    primary, top_probability = ranked[0]
    probability_second = ranked[1][0]
    gap = top_probability - ranked[1][1]
    asian_line = _asian_line(result)
    shallow = asian_line is not None and abs(asian_line) <= 0.25
    totals_line, over_probability, under_probability = _totals_context(result)
    draw_rate, short_rest = _draw_rate_and_short_rest(result)
    overheat, euro_drop = _favorite_overheat(result, primary, shallow)
    under_lean = under_probability is not None and over_probability is not None and under_probability >= over_probability
    high_scoring = (
        totals_line is not None
        and totals_line >= 3.0
        and over_probability is not None
        and under_probability is not None
        and over_probability >= under_probability + 0.05
    )

    upset = result.get("upset_potential") if isinstance(result.get("upset_potential"), dict) else {}
    source_risk = _as_float(upset.get("index")) or 0.0
    derived_risk, derived_reasons = _derived_risk(
        result,
        top_probability=top_probability,
        gap=gap,
        shallow=shallow,
        overheat=overheat,
        totals_line=totals_line,
    )
    risk_index = int(round(max(source_risk, derived_risk)))

    draw_scenario_signals: List[str] = []
    if shallow:
        draw_scenario_signals.append("浅盘")
    if under_lean:
        draw_scenario_signals.append("小球倾向")
    if draw_rate is not None and draw_rate >= 0.35:
        draw_scenario_signals.append(f"高平局率{draw_rate:.0%}")
    if short_rest:
        draw_scenario_signals.append("四天内双赛/短休")
    if overheat:
        draw_scenario_signals.append(f"欧赔热门降幅{euro_drop:.1%}但未脱离浅盘")

    draw_protection = primary != "平局" and shallow and (
        overheat
        or sum(
            (
                bool(under_lean),
                draw_rate is not None and draw_rate >= 0.35,
                short_rest,
            )
        ) >= 2
        or (top_probability < 0.45 and bool(draw_scenario_signals))
    )
    opposite = "客胜" if primary == "主胜" else "主胜"
    if draw_protection:
        secondary = "平局"
        scenario = "draw_protection"
        scenario_reasons = draw_scenario_signals
    elif build_tail_audit(result).get("high_variance_two_ends"):
        secondary = opposite
        scenario = "high_variance_two_ends"
        scenario_reasons = ["高波动联赛优先保护反向胜负"]
    elif (high_scoring and primary != "平局"
          and not (_league_draw_limit(result) is not None and probability_second == "平局")):
        secondary = opposite
        scenario = "high_scoring_two_ends"
        scenario_reasons = [f"高进球线{totals_line:g}", "大球概率显著占优"]
    else:
        secondary = probability_second
        scenario = "probability_rank"
        scenario_reasons = ["按后验概率选择第二方向"]

    no_direction = top_probability < 0.38
    if no_direction:
        action = "avoid"
        minimum = 3
        selections = [label for label, _ in ranked]
        single_allowed = False
    elif risk_index >= 70:
        action = "exclude_or_cover"
        minimum = 2
        selections = list(dict.fromkeys([primary, secondary]))
        single_allowed = False
    elif risk_index >= 45:
        action = "double_required"
        minimum = 2
        selections = list(dict.fromkeys([primary, secondary]))
        single_allowed = False
    else:
        action = "single_allowed"
        minimum = 1
        selections = [primary]
        single_allowed = True

    required = required_protection(result, primary, secondary)
    if top_probability < 0.45 or draw_protection:
        required.append(secondary)
    # Counts, hard covers and preference order remain distinct. Legacy runner-up
    # protections stay hard until a separately accepted experiment changes them.
    constraints = SelectionConstraints(
        minimum_count=minimum,
        mandatory_labels=tuple(dict.fromkeys(required)),
        ranking=tuple(dict.fromkeys([*selections, *required, *probabilities])),
    )
    solved = solve_selection(constraints)
    if solved["status"] != "complete":
        return {
            "schema_version": SCHEMA_VERSION, "available": False,
            "action": "constraint_conflict", "single_allowed": False,
            "minimum_selection_count": 0, "selections": [], "selection_codes": [],
            "reasons": [solved["reason"]], "advice": "保护方向与预算冲突，暂停选择",
            "selection_solver": solved,
        }
    selections = solved["selections"]
    minimum = max(minimum, len(selections))
    if len(selections) > 1 and action == "single_allowed":
        action = "double_required"
        single_allowed = False
    if len(selections) == 3 and action == "double_required":
        action = "triple_required"
    market_avoid = bool(result.get("market_avoid") or (result.get("betting_decision") or {}).get("market_avoid"))
    if market_avoid:
        action = "avoid"
        single_allowed = False
    single_allowed = single_allowed and len(selections) == 1

    if action == "avoid":
        advice = (
            "盘口标记回避，任九剔除"
            if market_avoid else f"最高概率仅{top_probability:.1%}，无明确方向，任九剔除；14场需全包"
        )
    elif action == "exclude_or_cover":
        advice = f"冷门指数{risk_index}，禁止单选；优先剔除，保留时选{'/'.join(LABEL_TO_CODE[item] for item in selections)}"
    elif action in {"double_required", "triple_required"}:
        advice = f"保护要求：至少选{'/'.join(LABEL_TO_CODE[item] for item in selections)}（风险指数{risk_index}）"
    else:
        advice = f"{primary}可单选"

    tail_audit = build_tail_audit(result, selections)
    reasons = list(dict.fromkeys([*tail_audit["mandatory_reasons"], *derived_reasons, *scenario_reasons]))
    market_primary = _market_primary(result)
    if market_primary and market_primary != primary:
        reasons.insert(0, f"模型首选{primary}与欧赔首选{market_primary}背离，覆盖盘口方向")
    return {
        "schema_version": SCHEMA_VERSION,
        "available": True,
        "action": action,
        "single_allowed": single_allowed,
        "forbid_single": not single_allowed,
        "market_avoid": market_avoid,
        "required_cover_codes": [LABEL_TO_CODE[item] for item in selections],
        "minimum_selection_count": minimum,
        "primary": primary,
        "market_primary": market_primary,
        "model_market_disagreement": bool(market_primary and market_primary != primary),
        "secondary": secondary,
        "selections": selections,
        "selection_codes": [LABEL_TO_CODE[label] for label in selections],
        "scenario": scenario,
        "risk_index": risk_index,
        "source_upset_index": round(source_risk, 2),
        "derived_risk_index": derived_risk,
        "top_probability": round(top_probability, 6),
        "probability_gap": round(gap, 6),
        "asian_line": asian_line,
        "totals_line": totals_line,
        "draw_rate": round(draw_rate, 4) if draw_rate is not None else None,
        "short_rest": short_rest,
        "favorite_overheat": overheat,
        "tail_audit": tail_audit,
        "selection_constraints": {
            "minimum_count": constraints.minimum_count,
            "maximum_count": constraints.maximum_count,
            "mandatory_labels": list(constraints.mandatory_labels),
            "ranking": list(constraints.ranking),
            "budget_relaxation_allowed": False,
        },
        "selection_solver": solved,
        "reasons": reasons[:6],
        "advice": advice,
    }


def apply_selection_policy(result: Dict[str, Any]) -> Dict[str, Any]:
    result["selection_policy"] = build_selection_policy(result)
    return result
