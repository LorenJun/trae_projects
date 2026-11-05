"""Conservative betting decision layer built on immutable prediction outputs."""

from __future__ import annotations

import json
from storage.frozen_inputs import read_text
from pathlib import Path
from typing import Any, Dict, List, Optional

from domain.market_quality import assess_full_real_market
from domain.selection_policy import build_selection_policy


SCHEMA_VERSION = "2026-10-15.v1"
MARKET_ALIASES = {
    "1x2": "1x2",
    "ah": "ah",
    "asian_handicap": "ah",
    "over_under": "over_under",
    "ou": "over_under",
}
DEFAULT_POLICY = {
    "policy_id": "league-market-routing-default",
    "policy_version": 1,
    "default": {
        "mode": "shadow",
        "minimum_sample": 30,
        "evidence_sample": 0,
        "allowed_markets": ["1x2"],
        "preferred_markets": ["1x2"],
        "prohibited_markets": [],
        "downgraded_markets": ["over_under"],
        "stake_cap": 0.01,
    },
    "leagues": {},
}


def _load_policy(base_dir: Optional[str] = None) -> Dict[str, Any]:
    root = Path(base_dir).resolve() if base_dir else Path(__file__).resolve().parent.parent
    path = root / "config" / "betting_policy.json"
    try:
        payload = json.loads(read_text(path, encoding="utf-8"))
    except Exception:
        return dict(DEFAULT_POLICY)
    return payload if isinstance(payload, dict) else dict(DEFAULT_POLICY)


def _market_name(value: Any) -> str:
    return MARKET_ALIASES.get(str(value or "").strip().lower(), "")


def _market_list(value: Any) -> List[str]:
    normalized: List[str] = []
    for item in value if isinstance(value, list) else []:
        market = _market_name(item)
        if market and market not in normalized:
            normalized.append(market)
    return normalized


def _market_meta(result: Dict[str, Any]) -> Dict[str, Any]:
    specialization = result.get("market_specialization")
    if not isinstance(specialization, dict):
        specialization = {}
    nested = specialization.get("market_specialization")
    if isinstance(nested, dict):
        return nested
    return {
        "primary_market": result.get("recommended_market"),
        "secondary_markets": result.get("recommended_secondary_markets"),
        "grade": result.get("market_grade"),
        "caution": result.get("market_caution"),
        "avoid": result.get("market_avoid"),
    }


def _dynamic_evidence_quality(result: Dict[str, Any]) -> Dict[str, Any]:
    intelligence = result.get("match_intelligence")
    if not isinstance(intelligence, dict):
        intelligence = {}
    profile = intelligence.get("new_season_dynamic_profile")
    if not isinstance(profile, dict):
        profile = {}
    freshness = profile.get("roster_freshness")
    load = profile.get("competition_load")
    available = int(bool(freshness)) + int(bool(load))
    return {
        "available_groups": available,
        "roster_freshness_available": bool(freshness),
        "competition_load_available": bool(load),
        "quality": "complete" if available == 2 else "partial" if available == 1 else "missing",
        "missing_is_neutral": True,
    }


def _market_trajectory_quality(result: Dict[str, Any]) -> Dict[str, Any]:
    snapshot = result.get("market_snapshot") if isinstance(result.get("market_snapshot"), dict) else {}
    groups: Dict[str, Dict[str, bool]] = {}
    for name in ("欧赔", "亚值", "大小球"):
        block = snapshot.get(name) if isinstance(snapshot.get(name), dict) else {}
        groups[name] = {
            "initial": bool(block.get("initial")),
            "final": bool(block.get("final")),
        }
    complete_groups = sum(
        state["initial"] and state["final"]
        for state in groups.values()
    )
    return {
        "groups": groups,
        "complete_groups": complete_groups,
        "quality": "complete" if complete_groups == 3 else "partial" if complete_groups else "missing",
        "movement_inference_allowed": complete_groups == 3,
        "missing_is_neutral": True,
    }


def build_betting_decision(
    result: Dict[str, Any],
    *,
    base_dir: Optional[str] = None,
    evaluation_mode: str = "live",
    evidence_sample_override: Optional[int] = None,
) -> Dict[str, Any]:
    policy = _load_policy(base_dir)
    default = policy.get("default") if isinstance(policy.get("default"), dict) else {}
    leagues = policy.get("leagues") if isinstance(policy.get("leagues"), dict) else {}
    league_code = str(result.get("league_code") or result.get("league") or "").strip()
    league = dict(default)
    if isinstance(leagues.get(league_code), dict):
        league.update(leagues[league_code])

    selection = result.get("selection_policy")
    if not isinstance(selection, dict) or not selection:
        selection = build_selection_policy(result)
    market_meta = _market_meta(result)
    market_gate = result.get("market_quality_gate")
    if not isinstance(market_gate, dict):
        market_gate = assess_full_real_market(result.get("market_snapshot"))

    primary_market = _market_name(market_meta.get("primary_market")) or "1x2"
    allowed = _market_list(league.get("allowed_markets"))
    preferred = _market_list(league.get("preferred_markets"))
    prohibited = _market_list(league.get("prohibited_markets"))
    downgraded = _market_list(league.get("downgraded_markets"))
    evidence_sample = (
        max(0, int(evidence_sample_override))
        if evidence_sample_override is not None
        else int(league.get("evidence_sample") or 0)
    )
    minimum_sample = max(1, int(league.get("minimum_sample") or 1))
    evidence_ready = evidence_sample >= minimum_sample

    recommended_market = primary_market
    if recommended_market in prohibited or recommended_market not in allowed:
        recommended_market = next(
            (market for market in preferred if market in allowed and market not in prohibited),
            "",
        )

    reasons: List[str] = []
    action = "bet"
    if result.get("prediction_blocked") or not market_gate.get("passed"):
        action = "no_bet"
        reasons.append("真实欧赔/亚盘/大小球未通过完整性门槛")
    if not selection.get("available") or selection.get("action") in {
        "blocked",
        "insufficient_probabilities",
        "avoid",
        "exclude_or_cover",
        "double_required",
        "triple_required",
    }:
        action = "no_bet"
        reasons.append("赛果选择层未给出可单选方向")
    if bool(market_meta.get("avoid")):
        action = "no_bet"
        reasons.append("联赛盘口细分规则标记为回避")
    if primary_market in prohibited:
        reasons.append(f"{primary_market}属于该联赛禁投市场")
    if not recommended_market:
        action = "no_bet"
        reasons.append("没有可执行的推荐市场")

    mode = str(league.get("mode") or "shadow").strip()
    if action == "bet" and (mode == "shadow" or not evidence_ready):
        action = "shadow"
        reasons.append(f"有效样本{evidence_sample}场，低于执行门槛{minimum_sample}场")
    if action == "bet" and recommended_market != primary_market:
        action = "shadow"
        reasons.append("路由市场与模型原生主市场不同，仅做影子观察")
    if action == "bet" and recommended_market in downgraded:
        action = "shadow"
        reasons.append(f"{recommended_market}在该联赛处于降级观察")
    if action == "bet" and bool(market_meta.get("caution")):
        action = "shadow"
        reasons.append("盘口细分规则要求谨慎观察")
    if action == "bet" and recommended_market != "1x2":
        action = "shadow"
        reasons.append("尚无独立于1X2方向的可结算市场信号")
    selected_value = None
    if result.get("q_final"):
        winner = {"主胜": "home", "平局": "draw", "客胜": "away",
                  "home": "home", "draw": "draw", "away": "away"}.get(
                      result.get("prediction") or result.get("predicted_winner"))
        market = {"1x2": "1X2", "ah": "AH", "over_under": "OU"}.get(recommended_market)
        selected_value = next((item for item in result.get("market_values") or []
                               if item.get("market") == market and item.get("side") == winner), None)
        if action == "bet" and (selected_value is None or selected_value.get("ev", 0) <= 0):
            action = "no_bet"
            reasons.append("统一比分分布下真实报价净EV缺失或不为正")

    grade = str(market_meta.get("matched_rule_grade") or market_meta.get("grade") or "standard").upper()
    configured_cap = max(0.0, min(0.05, float(league.get("stake_cap") or 0.0)))
    grade_cap = 0.03 if grade.startswith("S") else 0.02 if grade.startswith("A") else 0.01
    stake_cap = min(configured_cap, grade_cap) if action == "bet" else 0.0
    if action == "bet" and not reasons:
        reasons.append("完整盘口、低风险单选与联赛路由同时通过")

    return {
        "schema_version": SCHEMA_VERSION,
        "policy_id": str(policy.get("policy_id") or DEFAULT_POLICY["policy_id"]),
        "policy_version": int(policy.get("policy_version") or 1),
        "evaluation_mode": str(evaluation_mode or "live"),
        "action": action,
        "bet_allowed": action == "bet",
        "recommended_market": recommended_market or primary_market,
        "source_market": primary_market,
        "stake_cap": round(stake_cap, 4),
        "league_route": {
            "league_code": league_code,
            "mode": mode,
            "evidence_sample": evidence_sample,
            "minimum_sample": minimum_sample,
            "evidence_ready": evidence_ready,
            "allowed_markets": allowed,
            "preferred_markets": preferred,
            "prohibited_markets": prohibited,
            "downgraded_markets": downgraded,
        },
        "selection_action": str(selection.get("action") or "unknown"),
        "selection_codes": list(selection.get("selection_codes") or []),
        "market_grade": grade,
        "market_caution": bool(market_meta.get("caution")),
        "market_avoid": bool(market_meta.get("avoid")),
        "market_quality_passed": bool(market_gate.get("passed")),
        "market_trajectory": _market_trajectory_quality(result),
        "dynamic_evidence": _dynamic_evidence_quality(result),
        "probability_policy": {
            "mode": "league_diagnostic_only",
            "adjustment_applied": False,
            "reason": "联赛样本仅用于路由与校准诊断，不改写底层1X2概率",
        },
        "reasons": list(dict.fromkeys(reasons)),
        "net_ev": selected_value.get("ev") if selected_value else None,
        "simulation": {"enabled": False, "stake_fraction": 0.0,
                       "reason": "simulation_policy_and_daily_exposure_not_qualified"},
    }


def apply_betting_decision(
    result: Dict[str, Any],
    *,
    base_dir: Optional[str] = None,
    evaluation_mode: str = "live",
) -> Dict[str, Any]:
    result["selection_policy"] = build_selection_policy(result)
    decision = build_betting_decision(
        result,
        base_dir=base_dir,
        evaluation_mode=evaluation_mode,
    )
    result["betting_decision"] = decision
    # 路由可能在选择层之后才识别回避；同步一次，保证票面与警报读取同一约束。
    result["selection_policy"] = build_selection_policy(result)
    decision["selection_action"] = result["selection_policy"].get("action", "unknown")
    decision["selection_codes"] = list(result["selection_policy"].get("selection_codes") or [])
    from domain.upset_alert import build_important_upset_alert
    result["important_upset_alert"] = build_important_upset_alert(result)
    staking = result.get("staking")
    if isinstance(staking, dict):
        staking = dict(staking)
        recommended = staking.get("recommended")
        if isinstance(recommended, dict) and recommended:
            if decision["action"] == "bet":
                recommended = dict(recommended)
                fraction = float(recommended.get("fraction") or 0.0)
                recommended["fraction"] = round(min(fraction, float(decision["stake_cap"])), 6)
                recommended["betting_decision_capped"] = True
                staking["recommended"] = recommended
            else:
                staking["shadow_recommended"] = dict(recommended)
                staking["recommended"] = {}
        staking["betting_decision_overlay"] = {
            "action": decision["action"],
            "stake_cap": decision["stake_cap"],
            "policy_id": decision["policy_id"],
        }
        result["staking"] = staking
    return result
