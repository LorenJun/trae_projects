"""Formal prediction market-quality gate shared by single and 14-match flows."""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional

from domain.odds import parse_handicap_value
from domain.market_water import normalize_water_pair


REQUIRED_FINAL_MARKETS = ("欧赔.final", "亚值.final", "大小球.final")


def market_access_requires_verification(block: Any) -> bool:
    """解析失败不冒称访问验证；原文中的访问阻断仍独立生效。"""
    if not isinstance(block, dict):
        return False
    document = block.get("current_quote_document") or {}
    document = document if isinstance(document, dict) else {}
    error = block.get("current_quote_validation_error")
    return bool(block.get("verification_required") or
                document.get("verification_required") or document.get("access_blocked") or
                error == "current_capture_blocked" or
                (block.get("blocked") and not error))


def block_prediction(result: Dict[str, Any], reason: str) -> Dict[str, Any]:
    """清除可发布结论，保留内部影子审计；不伪造抓取错误或质量检查。"""
    from copy import deepcopy
    if not result.get("prediction_blocked"):
        result["blocked_shadow_prediction"] = deepcopy({
            key: result.get(key) for key in (
                "prediction", "predicted_winner", "confidence", "final_probabilities",
                "top_scores", "staking", "recommended_market",
                "score_projection", "score_protection", "score_probability_semantics")
        })
    result.update(
        prediction_blocked=True, blocked_reason=reason, prediction="数据不完整",
        predicted_winner="blocked", confidence=0.0, final_probabilities={},
        all_probabilities={}, top_scores=[], predicted_scores=[], recommended_market="",
        score_projection={}, score_protection={}, score_projection_status="blocked",
        recommended_secondary_markets=[], market_grade="blocked", market_avoid=True,
        market_caution=True, staking={"recommended": {}, "kelly": {"available": False, "reason": reason}},
        important_upset_alert={"available": False, "reason": reason},
        over_under={"available": False, "reason": reason},
    )
    return result

_ASIAN_ROW = re.compile(
    r"(\d+(?:\.\d+)?)\s*([\u4e00-\u9fff/]+)\s*(\d+(?:\.\d+)?)"
    r"\s*(\d+(?:\.\d+)?)\s*([\u4e00-\u9fff/]+)\s*(\d+(?:\.\d+)?)"
)


def asian_source_conflicts(market: Any) -> List[Dict[str, Any]]:
    """仅凭同一原始报价行的明确矛盾阻断；不猜测修补历史符号。"""
    conflicts = []
    if not isinstance(market, dict):
        return conflicts
    for row in market.get("companies") or []:
        if not isinstance(row, dict):
            continue
        text = str(row.get("_matched_line") or "").replace("／", "/")
        match = _ASIAN_ROW.search(text)
        if not match:
            continue
        for phase, group in (("initial", 2), ("final", 5)):
            block = row.get(phase) if isinstance(row.get(phase), dict) else {}
            raw = parse_handicap_value(match.group(group))
            stored = parse_handicap_value(next(
                (block[k] for k in ("handicap_value", "handicap", "handicap_text", "line")
                 if block.get(k) not in (None, "")), None))
            if raw is not None and stored is not None and abs(raw - stored) > 1e-8:
                conflicts.append({"company": row.get("company"), "phase": phase,
                                  "raw_text": match.group(group), "raw_value": raw,
                                  "stored_value": stored})
    return conflicts


def _number(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _final_block(snapshot: Dict[str, Any], *keys: str) -> Dict[str, Any]:
    for key in keys:
        block = snapshot.get(key) if isinstance(snapshot.get(key), dict) else {}
        if block.get("blocked") or block.get("verification_required"):
            return {}
        final = block.get("final") if isinstance(block.get("final"), dict) else {}
        if final.get("blocked") or final.get("verification_required"):
            continue
        if final:
            return final
    return {}


def assess_full_real_market(snapshot: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Require valid closing 1X2, Asian handicap and totals markets."""
    source = snapshot if isinstance(snapshot, dict) else {}
    gaps: List[str] = []

    euro = _final_block(source, "欧赔", "胜平负赔率")
    euro_ok = all((_number(euro.get(key)) or 0.0) > 1.0 for key in ("home", "draw", "away"))
    if not euro_ok:
        gaps.append("欧赔")

    asian = _final_block(source, "亚值")
    handicap_raw = next(
        (
            asian.get(key)
            for key in ("handicap_value", "handicap", "盘口值", "handicap_text")
            if asian.get(key) not in (None, "")
        ),
        None,
    )
    handicap = parse_handicap_value(handicap_raw)
    home_water = _number(asian.get("home_water"))
    away_water = _number(asian.get("away_water"))
    asian_conflicts = asian_source_conflicts(source.get("亚值"))
    asian_market = source.get("亚值") if isinstance(source.get("亚值"), dict) else {}
    asian_prices = normalize_water_pair(asian, ("home_water", "away_water"),
                                        asian_market.get("format") or asian_market.get("water_format"))
    asian_ok = (
        handicap is not None and math.isfinite(handicap)
        and abs(handicap) <= 20
        and abs(handicap * 4 - round(handicap * 4)) < 1e-8
        and (home_water or 0.0) > 0.0 and (away_water or 0.0) > 0.0
        and not asian_conflicts
        and asian_prices["available"]
    )
    if not asian_ok:
        gaps.append("亚值")

    totals = _final_block(source, "大小球")
    totals_line = _number(totals.get("line") if totals.get("line") is not None else totals.get("盘口"))
    over_water = _number(totals.get("over"))
    under_water = _number(totals.get("under"))
    totals_market = source.get("大小球") if isinstance(source.get("大小球"), dict) else {}
    totals_prices = normalize_water_pair(totals, fallback_format=totals_market.get("format") or totals_market.get("water_format"))
    totals_ok = (
        (totals_line or 0.0) > 0.0
        and totals_line <= 20.0
        and abs(totals_line * 4 - round(totals_line * 4)) < 1e-8
        and (over_water or 0.0) > 0.0
        and (under_water or 0.0) > 0.0
        and totals_prices["available"]
    )
    if not totals_ok:
        gaps.append("大小球")

    return {
        "passed": not gaps,
        "required": list(REQUIRED_FINAL_MARKETS),
        "missing_markets": gaps,
        "asian_source_conflicts": asian_conflicts,
        "checks": {
            "euro_final": euro_ok,
            "asian_final": asian_ok,
            "asian_source_consistent": not asian_conflicts,
            "totals_final": totals_ok,
        },
    }


def enforce_full_real_market_gate(
    result: Dict[str, Any],
    *,
    market_snapshot: Optional[Dict[str, Any]] = None,
    gate_key: str = "market_quality_gate",
    require_live_refresh: bool = False,
    live_refresh_ok: Optional[bool] = None,
) -> Dict[str, Any]:
    """Keep model output as shadow evidence, but remove every formal conclusion."""
    snapshot = market_snapshot
    if snapshot is None:
        snapshot = result.get("market_snapshot") if isinstance(result.get("market_snapshot"), dict) else {}
    gate = assess_full_real_market(snapshot)
    if require_live_refresh and live_refresh_ok is not True:
        gate["passed"] = False
        gate["missing_markets"].append("实时盘口刷新")
        gate["checks"]["live_refresh"] = False
    elif require_live_refresh:
        gate["checks"]["live_refresh"] = True
    result["market_quality_gate"] = gate
    if gate_key != "market_quality_gate":
        result[gate_key] = gate
    if gate["passed"]:
        return result

    original_prediction = str(result.get("prediction") or "").strip()
    if original_prediction and original_prediction != "数据不完整":
        result["blocked_shadow_prediction"] = {
            "prediction": original_prediction,
            "predicted_winner": result.get("predicted_winner"),
            "confidence": result.get("confidence"),
            "final_probabilities": result.get("final_probabilities") or result.get("all_probabilities"),
            "top_scores": result.get("top_scores") or result.get("predicted_scores"),
            "score_projection": result.get("score_projection"),
            "score_protection": result.get("score_protection"),
            "staking": result.get("staking"),
            "recommended_market": result.get("recommended_market"),
            "recommended_secondary_markets": result.get("recommended_secondary_markets"),
            "note": "未满足真实终盘完整性门槛，仅保留审计，不作为正式预测。",
        }

    realtime = result.get("realtime") if isinstance(result.get("realtime"), dict) else {}
    access = realtime.get("okooo") if isinstance(realtime.get("okooo"), dict) else {}
    verification = bool(access.get("verification_required")) or any(
        market_access_requires_verification(snapshot.get(key))
        for key in ("欧赔", "亚值", "大小球")
    )
    prefix = (
        "market_access_verification_required" if verification else
        "market_refresh_failed" if access.get("attempted") and not access.get("refreshed") else
        "missing_full_real_market"
    )
    reason = prefix + ":" + ",".join(gate["missing_markets"])
    result["market_fetch_failure"] = {
        "status": "verification_required" if verification else "incomplete_market",
        "retryable": bool(access.get("attempted")) and not verification
                     and access.get("retryable") is not False,
        "message": (
            "盘口抓取遇访问验证或熔断，需恢复访问后重新抓取；不代表比赛无盘口"
            if verification else "未获取完整真实盘口，需重新抓取；不代表比赛无盘口"
        ),
        "missing_markets": list(gate["missing_markets"]),
        "errors": list(access.get("errors") or []),
    }
    result["prediction_blocked"] = True
    result["blocked_reason"] = reason
    result["prediction"] = "数据不完整"
    result["predicted_winner"] = "blocked"
    result["confidence"] = 0.0
    result["final_probabilities"] = {}
    result["all_probabilities"] = {}
    result["top_scores"] = []
    result["predicted_scores"] = []
    result["score_projection"] = {}
    result["score_protection"] = {}
    result["score_projection_status"] = "blocked"
    result["staking"] = {
        "kelly": {
            "available": False,
            "reason": reason,
            "recommended": {},
        },
        "recommended": {},
    }
    result["recommended_market"] = ""
    result["recommended_secondary_markets"] = []
    result["market_grade"] = "blocked"
    result["market_caution"] = True
    result["market_avoid"] = True
    result["important_upset_alert"] = {"available": False, "reason": reason}
    result["over_under"] = {
        "available": False,
        "reason": reason,
        "requires_full_real_market": True,
        "missing_markets": gate["missing_markets"],
    }
    result["live_betting_advice"] = (
        f"临场建议: {'、'.join(gate['missing_markets'])}未通过真实终盘质量门，禁止下注。"
    )
    return result
