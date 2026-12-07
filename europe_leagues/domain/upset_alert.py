"""Unified pre-match upset alert rendering."""

from __future__ import annotations

from typing import Any, Dict, List, Optional


UPSET_ALERT_SCHEMA_VERSION = "2026-09-19.v1"
UPSET_ALERT_REQUIRED_KEYS = (
    "schema_version",
    "available",
    "severity",
    "title",
    "reasons",
    "strategy",
    "recommended_cover",
    "display",
)


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _label_prediction(result: Dict[str, Any], prediction: Optional[str] = None) -> str:
    text = str(prediction or result.get("prediction") or "").strip()
    return text or "当前首选"


def _ranked_labels(result: Dict[str, Any]) -> List[str]:
    probs = result.get("final_probabilities") if isinstance(result.get("final_probabilities"), dict) else {}
    if probs:
        mapping = {"home_win": "主胜", "draw": "平局", "away_win": "客胜"}
        rows = [(mapping.get(key, key), _as_float(value)) for key, value in probs.items()]
        return [label for label, _ in sorted(rows, key=lambda item: item[1], reverse=True)]
    all_probs = result.get("all_probabilities") if isinstance(result.get("all_probabilities"), dict) else {}
    rows = [(str(key), _as_float(value)) for key, value in all_probs.items()]
    return [label for label, _ in sorted(rows, key=lambda item: item[1], reverse=True)]


def _protection_from_prediction(result: Dict[str, Any], prediction: str) -> str:
    policy = result.get("selection_policy") if isinstance(result.get("selection_policy"), dict) else {}
    policy_advice = str(policy.get("advice") or "").strip()
    if policy_advice and not policy.get("single_allowed", True):
        return policy_advice
    ranked = _ranked_labels(result)
    second = ranked[1] if len(ranked) > 1 else "平局"
    third = ranked[2] if len(ranked) > 2 else "客胜"
    if prediction == "主胜":
        return f"主胜降胆，优先防{second}，大复式带{third}"
    if prediction == "客胜":
        return f"客胜降胆，优先防{second}，大复式带{third}"
    if prediction == "平局":
        return "平局按冷门核心处理，胜负两端按赔率热度补防"
    return "数据不足，建议回避或全包"


def build_important_upset_alert(
    result: Dict[str, Any],
    *,
    prediction: Optional[str] = None,
    confidence: Optional[float] = None,
) -> Dict[str, Any]:
    """Build a single user-facing upset warning and response strategy.

    The alert is intentionally conservative: it does not create risk from thin air,
    but when the analyzer or market modules already detected a cold signal, every
    downstream surface can display the same warning and action plan.
    """
    upset = result.get("upset_potential") if isinstance(result.get("upset_potential"), dict) else {}
    selection_policy = result.get("selection_policy") if isinstance(result.get("selection_policy"), dict) else {}
    pred = _label_prediction(result, prediction)
    conf = _as_float(confidence if confidence is not None else result.get("confidence"))
    index = max(_as_float(upset.get("index")), _as_float(selection_policy.get("risk_index")))
    level = "高" if index >= 70 else "中高" if index >= 45 else (str(upset.get("level") or "").strip() or "低")
    factors = [str(item).strip() for item in (upset.get("factors") or []) if str(item).strip()]
    for item in selection_policy.get("reasons") or []:
        text = str(item).strip()
        if text and text not in factors:
            factors.append(text)
    tail_audit = selection_policy.get("tail_audit") or {}
    reasons: List[str] = list(tail_audit.get("mandatory_reasons") or [])
    strategies: List[str] = []

    euro_similarity = result.get("euro_upset_similarity")
    if not isinstance(euro_similarity, dict):
        euro_similarity = upset.get("euro_upset_similarity") if isinstance(upset.get("euro_upset_similarity"), dict) else {}
    if isinstance(euro_similarity, dict) and euro_similarity.get("available"):
        action = str(euro_similarity.get("recommended_action") or "").strip()
        dominant = str(euro_similarity.get("dominant_outcome") or "").strip()
        sample_size = int(euro_similarity.get("sample_size") or 0)
        dominant_rate = _as_float(euro_similarity.get("dominant_rate"))
        if action == "hedge":
            reasons.append(f"欧赔相似盘反向：历史更偏{dominant}({dominant_rate:.0%}, n={sample_size})")
            strategies.append(f"必须防{dominant}，当前{pred}不可做强胆")
        elif action == "follow" and sample_size >= 2:
            reasons.append(f"欧赔相似盘顺方向：历史支持{dominant}({dominant_rate:.0%}, n={sample_size})")

    trap = upset.get("laliga_home_pump_away_over_trap") if isinstance(upset.get("laliga_home_pump_away_over_trap"), dict) else {}
    if trap.get("detected"):
        reasons.append("西甲主热反打盘：主赔深压、升盘高水、大小球升盘")
        strategies.append("主胜降胆，必须防平/客，比分补客胜大球尾部")

    operation = result.get("dealer_operation_pattern") if isinstance(result.get("dealer_operation_pattern"), dict) else {}
    if not operation:
        realtime = result.get("realtime") if isinstance(result.get("realtime"), dict) else {}
        ctx = realtime.get("context_applied") if isinstance(realtime.get("context_applied"), dict) else {}
        operation = ctx.get("market_operation_pattern") if isinstance(ctx.get("market_operation_pattern"), dict) else {}
    op_verdict = str(operation.get("verdict") or "").strip()
    op_labels = [str(item).strip() for item in (operation.get("warning_labels") or []) if str(item).strip()]
    if op_verdict == "deceptive":
        if op_labels:
            reasons.append(op_labels[0])
        else:
            reasons.append("盘口操作判定偏诱导，方向需打折")
        strategies.append(_protection_from_prediction(result, pred))

    euro_adj = result.get("euro_upset_similarity_adjustment") if isinstance(result.get("euro_upset_similarity_adjustment"), dict) else {}
    laliga_adj = result.get("laliga_home_pump_trap_adjustment") if isinstance(result.get("laliga_home_pump_trap_adjustment"), dict) else {}
    if euro_adj.get("applied") or laliga_adj.get("applied"):
        reasons.append("胜平负概率已因冷门信号执行赛前校准")

    if index >= 70:
        reasons.append(f"爆冷指数高({index:.0f})")
    elif index >= 45:
        reasons.append(f"爆冷指数中高({index:.0f})")
    for factor in factors:
        if len(reasons) >= 4:
            break
        if factor not in reasons:
            reasons.append(factor)

    if selection_policy.get("available") and selection_policy.get("forbid_single"):
        strategies.insert(0, str(selection_policy.get("advice") or _protection_from_prediction(result, pred)))
    if not strategies:
        if selection_policy.get("available") and not selection_policy.get("single_allowed", True):
            strategies.append(str(selection_policy.get("advice") or _protection_from_prediction(result, pred)))
        elif index >= 70:
            strategies.append(_protection_from_prediction(result, pred))
        elif index >= 45:
            strategies.append(f"{pred}可保留但降仓，复式优先防第二概率方向")
        elif conf < 0.45:
            strategies.append("首选置信不足，建议复选或回避单选")

    available = bool(reasons) and (
        index >= 45
        or any(key in " ".join(reasons) for key in ("反向", "反打", "诱导", "高水", "概率已因冷门"))
        or conf < 0.45
        or selection_policy.get("forbid_single")
    )
    severity = "高" if index >= 70 or any("反打" in item for item in reasons) else "中" if available else "低"
    title = f"重要爆冷提示：{severity}风险({index:.0f})" if available else ""
    return normalize_important_upset_alert({
        "available": available,
        "severity": severity,
        "title": title,
        "reasons": reasons[:4],
        "strategy": "；".join(dict.fromkeys(strategies)) if strategies else "",
        "recommended_cover": strategies[0] if strategies else "",
        "forbid_single": bool(selection_policy.get("forbid_single")),
        "required_cover_codes": selection_policy.get("required_cover_codes") or [],
        "market_avoid": bool(selection_policy.get("market_avoid")),
    })


def normalize_important_upset_alert(alert: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    source = alert if isinstance(alert, dict) else {}
    available = bool(source.get("available"))
    severity = str(source.get("severity") or ("中" if available else "低")).strip()
    if severity not in ("低", "中", "高"):
        severity = "中" if available else "低"
    title = str(source.get("title") or "").strip() if available else ""
    reasons = [str(item).strip() for item in (source.get("reasons") or []) if str(item).strip()]
    strategy = str(source.get("strategy") or "").strip()
    recommended_cover = str(source.get("recommended_cover") or strategy).strip()
    normalized = {
        "schema_version": UPSET_ALERT_SCHEMA_VERSION,
        "available": available,
        "severity": severity,
        "title": title,
        "reasons": reasons[:4],
        "strategy": strategy,
        "recommended_cover": recommended_cover,
        "forbid_single": bool(source.get("forbid_single")),
        "required_cover_codes": [
            str(code) for code in source.get("required_cover_codes", []) if str(code) in {"3", "1", "0"}
        ],
        "market_avoid": bool(source.get("market_avoid")),
    }
    normalized["display"] = render_important_upset_alert(normalized)
    return normalized


def render_important_upset_alert(alert: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(alert, dict) or not alert.get("available"):
        return {"note": "", "advice": "", "block_lines": []}
    title = str(alert.get("title") or "重要爆冷提示").strip()
    reasons = [str(item).strip() for item in (alert.get("reasons") or []) if str(item).strip()]
    strategy = str(alert.get("strategy") or alert.get("recommended_cover") or "").strip()
    reason_text = " / ".join(reasons[:2])
    note = f"{title}: {reason_text}" if reason_text else title
    advice = f"冷门应对: {strategy}" if strategy else ""
    block_lines = [title]
    if reasons:
        block_lines.append("冷门信号: " + "；".join(reasons[:3]))
    if strategy:
        block_lines.append("应对策略: " + strategy)
    return {
        "note": note.replace("|", "/"),
        "advice": advice.replace("|", "/"),
        "block_lines": [line.replace("|", "/") for line in block_lines],
    }
