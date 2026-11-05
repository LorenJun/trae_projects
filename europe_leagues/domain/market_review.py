"""Structured market snapshot extraction for post-match review learning."""

from __future__ import annotations

from typing import Any, Dict, Optional
from copy import deepcopy

from domain.odds import parse_handicap_value

# 热门数据置信度静态先验（2025-26 + 2026-27 五联赛 1433 场残差收缩，K=150）；
# 生产调用经 favorite_confidence_learner.coefficients_for(match_date) 逐日重算覆盖。
# 欧赔热门隐含初→终：回落(未被追热)加分、上升(被追热)减分；亚盘升或降都减分、不动加分。
FAVORITE_BASE_RESIDUAL = 0.0347
FAVORITE_EURO_RESIDUAL = {'down': 0.0242, 'flat': 0.0003, 'up': -0.0201}
FAVORITE_LINE_RESIDUAL = {'deepen': -0.0205, 'flat': 0.0187, 'shallow': -0.0197}
STRONG_SINGLE_CONFIDENCE = 0.62


def _safe_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        return float(text)
    except Exception:
        return None


def _stage(block: Any, name: str) -> Dict[str, Any]:
    if not isinstance(block, dict):
        return {}
    value = block.get(name)
    return value if isinstance(value, dict) else {}


def _first_dict(payload: Dict[str, Any], *keys: str) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    for key in keys:
        value = payload.get(key)
        if isinstance(value, dict):
            return value
    return {}


def _round(value: Optional[float], digits: int = 4) -> Optional[float]:
    return round(float(value), digits) if value is not None else None


def _implied_probs(home: Any, draw: Any, away: Any) -> Dict[str, Optional[float]]:
    h = _safe_float(home)
    d = _safe_float(draw)
    a = _safe_float(away)
    if not h or not d or not a or min(h, d, a) <= 1.01:
        return {"home": None, "draw": None, "away": None}
    raw = {"home": 1.0 / h, "draw": 1.0 / d, "away": 1.0 / a}
    total = sum(raw.values())
    if total <= 0:
        return {"home": None, "draw": None, "away": None}
    return {key: round(value / total, 4) for key, value in raw.items()}


def _dominant_delta(delta: Dict[str, Optional[float]], min_value: float = 0.004, min_gap: float = 0.003) -> str:
    valid = {key: float(value) for key, value in delta.items() if value is not None}
    if len(valid) < 2:
        return "unknown"
    ranked = sorted(valid.items(), key=lambda item: item[1], reverse=True)
    if ranked[0][1] >= min_value and ranked[0][1] - ranked[1][1] >= min_gap:
        return ranked[0][0]
    return "balanced"


def _line_value(stage_payload: Dict[str, Any]) -> Optional[float]:
    for key in ("handicap_value", "handicap", "盘口值", "line"):
        parsed = _safe_float(stage_payload.get(key))
        if parsed is not None:
            return parsed
    for key in ("handicap_text", "handicap"):
        parsed = parse_handicap_value(stage_payload.get(key))
        if parsed is not None:
            return float(parsed)
    return None


def classify_market_tier(review: Dict[str, Any], coefficients: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """盘口分层（只读标记，不改方向）。

    规则以 2025-26 五联赛 1175 场三盘样本定义，2026-27 258 场外推：
    A 稳胆：终赔热门隐含概率 >=65% 或 |亚盘| >=1 —— 热门命中 68% -> 75%，热门输球 11%；
    C 防冷：终赔热门 <45% 或 平手盘 —— 热门命中 46% -> 41%，热门输球 25.5%，平局 29%。
    """
    if not isinstance(review, dict) or not review.get('available'):
        return {'available': False}
    implied = (review.get('euro') or {}).get('implied_final') or {}
    probs = {key: implied.get(key) for key in ('home', 'draw', 'away') if implied.get(key) is not None}
    line = ((review.get('asian') or {}).get('final') or {}).get('handicap_value')
    if len(probs) < 3 or line is None:
        return {'available': False}
    favorite = max(probs, key=probs.get)
    fav_prob = probs[favorite]
    abs_line = abs(float(line))
    if fav_prob >= 0.65 or abs_line >= 1.0:
        tier, label, strategy = 'A', '稳胆', '跟热门单选'
    elif fav_prob < 0.45 or abs_line < 0.01:
        tier, label, strategy = 'C', '防冷', '热门+平双选，不单博热门'
    else:
        tier, label, strategy = 'B', '常规', '按模型'
    # 单选出手门：终赔热门隐含 >=54%（或 |亚盘|>=1）才单选热门，否则观望。
    # 阈值只在 2025-26 1175 场定：热门单选 66.4%/428 场；2026-27 258 场外推 66.0%/103 场，
    # SoT 394 场 68.0%/153 场。B/C 层没有任何盘口变动/模型分歧子集能把单选拉到 65%。
    single_pick = fav_prob >= 0.54 or abs_line >= 1.0
    # 数据置信度：热门终赔隐含 + 两季残差（实际胜率-隐含）收缩估计（K=150，五联赛 1433 场）。
    # 只用 2025-26 拟合、外推 2026-27：Brier 0.2249->0.2230，NLL 0.6395->0.6356；
    # 置信度>=62% 门 2025 70.3%/310 场、2026 75.0%/76 场（隐含>=54% 门 66.4%/66.0%）。
    # 系数传入时用逐日扩展窗口重算值（只含比赛日之前已回填赛果），否则用上面的静态先验。
    from domain.favorite_confidence_learner import movement_buckets
    coef = coefficients or {'base': FAVORITE_BASE_RESIDUAL, 'euro': FAVORITE_EURO_RESIDUAL,
                            'line': FAVORITE_LINE_RESIDUAL, 'source': 'static'}
    euro_move, line_move = movement_buckets(review, favorite, abs_line)
    adjust = coef['base']
    if euro_move:
        adjust += coef['euro'][euro_move]
    if line_move:
        adjust += coef['line'][line_move]
    data_confidence = round(min(0.95, fav_prob + adjust), 4)
    strong_single = data_confidence >= STRONG_SINGLE_CONFIDENCE
    return {'available': True, 'tier': tier, 'label': label, 'strategy': strategy,
            'favorite': favorite, 'favorite_prob': round(fav_prob, 4), 'abs_handicap': abs_line,
            'single_pick': single_pick, 'data_confidence': data_confidence, 'strong_single': strong_single,
            'confidence_source': coef.get('source'),
            'confidence_samples': coef.get('prior_samples', 0) + coef.get('walk_forward_samples', 0)}


def build_market_review_snapshot(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Build a compact, structured market review snapshot from prediction payload.

    The function is intentionally read-only and derives all fields from an existing
    prediction market snapshot. It never fetches new odds during post-match review.
    """
    if not isinstance(payload, dict):
        return {"available": False, "reason": "invalid_payload"}
    existing = payload.get("market_review_snapshot")
    if isinstance(existing, dict) and existing:
        return existing

    market = payload.get("market_snapshot") if isinstance(payload.get("market_snapshot"), dict) else {}
    if not market and isinstance(payload.get("full_prediction"), dict):
        full_prediction = payload["full_prediction"]
        market = full_prediction.get("market_snapshot") if isinstance(full_prediction.get("market_snapshot"), dict) else {}
    if not market:
        direct_market = {
            key: payload.get(key)
            for key in ("欧赔", "欧值", "euro", "europe", "亚值", "亚盘", "asian", "handicap", "大小球", "大小", "totals", "over_under", "凯利", "kelly")
            if isinstance(payload.get(key), dict)
        }
        if direct_market:
            market = direct_market
    if not market:
        return {"available": False, "reason": "missing_market_snapshot"}
    capture = market.get("market_chain_capture") or {}
    snapshot_mode = market.get("market_capture_mode") == "first_seen_snapshot_v1"
    if snapshot_mode:
        if capture.get("passed") is not True:
            return {"available": False, "reason": "snapshot_comparison_unqualified",
                    "baseline_label": "首次预测盘"}
        market = deepcopy(market)
        from domain.market_water import normalize_market_water
        for key in ("欧赔", "亚值", "大小球"):
            market[key]["initial"] = (deepcopy(market[key].get("first_seen") or {})
                                      if capture.get("comparison_status") == "compared" else {})
            market[key]["final"] = deepcopy(market[key].get("current") or {})
        market = normalize_market_water(market)

    euro = _first_dict(market, "欧赔", "欧值", "euro", "europe")
    euro_i = _stage(euro, "initial")
    euro_f = _stage(euro, "final")
    euro_initial = {key: _round(_safe_float(euro_i.get(key))) for key in ("home", "draw", "away")}
    euro_final = {key: _round(_safe_float(euro_f.get(key))) for key in ("home", "draw", "away")}
    euro_odds_delta = {
        key: _round(
            (_safe_float(euro_f.get(key)) - _safe_float(euro_i.get(key)))
            if _safe_float(euro_i.get(key)) is not None and _safe_float(euro_f.get(key)) is not None
            else None
        )
        for key in ("home", "draw", "away")
    }
    euro_prob_i = _implied_probs(euro_i.get("home"), euro_i.get("draw"), euro_i.get("away"))
    euro_prob_f = _implied_probs(euro_f.get("home"), euro_f.get("draw"), euro_f.get("away"))
    euro_prob_delta = {
        key: _round(
            (euro_prob_f.get(key) - euro_prob_i.get(key))
            if euro_prob_f.get(key) is not None and euro_prob_i.get(key) is not None
            else None
        )
        for key in ("home", "draw", "away")
    }
    euro_direction = _dominant_delta(euro_prob_delta)

    from domain.market_water import comparable_water_block
    asian = comparable_water_block(_first_dict(market, "亚值", "亚盘", "asian", "handicap"))
    asian_i = _stage(asian, "initial")
    asian_f = _stage(asian, "final")
    asian_initial_line = _line_value(asian_i)
    asian_final_line = _line_value(asian_f)
    line_delta = (
        asian_final_line - asian_initial_line
        if asian_initial_line is not None and asian_final_line is not None
        else None
    )
    home_water_initial = _safe_float(asian_i.get("home_water"))
    home_water_final = _safe_float(asian_f.get("home_water"))
    away_water_initial = _safe_float(asian_i.get("away_water"))
    away_water_final = _safe_float(asian_f.get("away_water"))
    home_water_delta = (
        home_water_final - home_water_initial
        if home_water_initial is not None and home_water_final is not None
        else None
    )
    away_water_delta = (
        away_water_final - away_water_initial
        if away_water_initial is not None and away_water_final is not None
        else None
    )
    asian_direction = "unknown"
    handicap_move = "unknown"
    if line_delta is not None:
        if line_delta <= -0.12:
            asian_direction = "home"
            handicap_move = "home_deepen"
        elif line_delta >= 0.12:
            asian_direction = "away"
            handicap_move = "away_deepen"
        elif asian_final_line is not None:
            asian_direction = "home" if asian_final_line < -0.06 else "away" if asian_final_line > 0.06 else "balanced"
            handicap_move = "stable"
    elif asian_final_line is not None:
        asian_direction = "home" if asian_final_line < -0.06 else "away" if asian_final_line > 0.06 else "balanced"
        handicap_move = "final_only"

    totals = _first_dict(market, "大小球", "大小", "totals", "over_under")
    totals_i = _stage(totals, "initial")
    totals_f = _stage(totals, "final")
    totals_initial_line = _safe_float(totals_i.get("line"))
    totals_final_line = _safe_float(totals_f.get("line"))
    totals_line_delta = (
        totals_final_line - totals_initial_line
        if totals_initial_line is not None and totals_final_line is not None
        else None
    )
    totals_direction = "unknown"
    if totals_line_delta is not None:
        if totals_line_delta >= 0.12:
            totals_direction = "over"
        elif totals_line_delta <= -0.12:
            totals_direction = "under"
        else:
            totals_direction = "balanced"

    kelly = _first_dict(market, "凯利", "kelly")
    kelly_f = _stage(kelly, "final")
    kelly_final = {key: _round(_safe_float(kelly_f.get(key))) for key in ("home", "draw", "away")}
    kelly_valid = {key: value for key, value in kelly_final.items() if value is not None}
    kelly_lowest = min(kelly_valid, key=kelly_valid.get) if kelly_valid else "unknown"

    alignment = "unknown"
    if euro_direction in {"home", "away", "draw"} and asian_direction in {"home", "away", "balanced"}:
        if euro_direction == asian_direction:
            alignment = "euro_asian_same_direction"
        elif asian_direction == "balanced" or euro_direction == "draw":
            alignment = "euro_asian_partial_divergence"
        else:
            alignment = "euro_asian_divergence"
    elif euro_direction == "balanced" or asian_direction == "balanced":
        alignment = "balanced"

    available = any(
        value is not None
        for value in list(euro_final.values())
        + [asian_final_line, totals_final_line, home_water_final, away_water_final]
    )
    return {
        "available": bool(available),
        "source": "market_snapshot",
        "comparison_mode": "first_seen_snapshot_v1" if snapshot_mode else "source_initial",
        "baseline_label": "首次预测盘" if snapshot_mode else "来源初盘",
        "comparison_status": capture.get("comparison_status") if snapshot_mode else "source_initial",
        "observation_times": {
            key: {phase: {field: (market[key].get(phase) or {}).get(field)
                          for field in ("captured_at", "quote_at", "source_snapshot_id", "bookmaker")}
                  for phase in ("first_seen", "current")}
            for key in ("欧赔", "亚值", "大小球")} if snapshot_mode else {},
        "euro": {
            "initial": euro_initial,
            "final": euro_final,
            "odds_delta": euro_odds_delta,
            "implied_initial": euro_prob_i,
            "implied_final": euro_prob_f,
            "implied_delta": euro_prob_delta,
            "direction": euro_direction,
        },
        "asian": {
            "same_line_price_comparison": asian_initial_line == asian_final_line
            if asian_initial_line is not None else None,
            "water_format": "decimal",
            "water_comparison": asian.get("water_comparison"),
            "raw_water": {
                "initial": asian_i.get("water_raw"),
                "final": asian_f.get("water_raw"),
            },
            "initial": {
                "handicap_text": asian_i.get("handicap_text") or asian_i.get("handicap"),
                "handicap_value": _round(asian_initial_line),
                "home_water": _round(home_water_initial),
                "away_water": _round(away_water_initial),
            },
            "final": {
                "handicap_text": asian_f.get("handicap_text") or asian_f.get("handicap"),
                "handicap_value": _round(asian_final_line),
                "home_water": _round(home_water_final),
                "away_water": _round(away_water_final),
            },
            "line_delta": _round(line_delta),
            "home_water_delta": _round(home_water_delta),
            "away_water_delta": _round(away_water_delta),
            "direction": asian_direction,
            "handicap_move": handicap_move,
        },
        "totals": {
            "same_line_price_comparison": totals_initial_line == totals_final_line
            if totals_initial_line is not None else None,
            "initial": {
                "line": _round(totals_initial_line),
                "over": _round(_safe_float(totals_i.get("over"))),
                "under": _round(_safe_float(totals_i.get("under"))),
            },
            "final": {
                "line": _round(totals_final_line),
                "over": _round(_safe_float(totals_f.get("over"))),
                "under": _round(_safe_float(totals_f.get("under"))),
            },
            "line_delta": _round(totals_line_delta),
            "direction": totals_direction,
        },
        "kelly": {
            "final": kelly_final,
            "lowest": kelly_lowest,
        },
        "alignment": alignment,
    }
