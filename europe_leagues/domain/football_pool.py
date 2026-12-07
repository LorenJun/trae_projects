"""Budgeted and exposure-aware football pool portfolio generation."""

from __future__ import annotations

from itertools import combinations
from math import isfinite, log, prod
from typing import Any, Dict, Iterable, List

from domain.selection_policy import LABEL_TO_CODE, _probabilities, required_protection, build_selection_policy, build_tail_audit
from domain.selection_solver import SelectionConstraints, enumerate_selections

SCHEMA_VERSION = "2026-10-24.v2"
GRADE_BONUS = {"S": 12.0, "A": 8.0, "B": 3.0, "C": 0.0, "D": -8.0}


def _policy_row(item: Dict[str, Any]) -> Dict[str, Any]:
    result = item.get("result") if isinstance(item.get("result"), dict) else {}
    policy = result.get("selection_policy") if isinstance(result.get("selection_policy"), dict) else {}
    decision = result.get("betting_decision") if isinstance(result.get("betting_decision"), dict) else {}
    alert = result.get("important_upset_alert") if isinstance(result.get("important_upset_alert"), dict) else {}
    selections = [str(code) for code in (policy.get("selection_codes") or []) if str(code) in {"3", "1", "0"}]
    if not selections or result.get("prediction_blocked") or policy.get("available") is False:
        return {}
    gate = result.get("market_quality_gate")
    if isinstance(gate, dict) and gate.get("passed") is not True:
        return {}
    from domain.selection_decision import verified
    try:
        recorded = verified(result)
    except (ValueError, TypeError):
        return {}
    if recorded:
        from domain.market_quality import assess_full_real_market
        if (recorded["scope"] != "formal" or result.get("production_qualified") is False
                or not assess_full_real_market(result.get("market_snapshot") or {})["passed"]):
            return {}
    probabilities = _probabilities(result)
    result = {**result, "league_name": item.get("league_name") or result.get("league_name")}
    current = recorded["policy"] if recorded else build_selection_policy(result) if probabilities else {}
    selections.extend(current.get("selection_codes", []))
    primary = str(current.get("primary") or policy.get("primary") or result.get("prediction") or "")
    ranked = sorted(probabilities, key=probabilities.get, reverse=True)
    secondary = str(policy.get("secondary") or (ranked[1] if len(ranked) > 1 else "平局"))
    if not recorded:
        selections.extend(
            LABEL_TO_CODE[label] for label in required_protection(result, primary, secondary)
            if label in LABEL_TO_CODE)
    forbid_single = bool(policy.get("forbid_single") or policy.get("single_allowed") is False
                         or (not recorded and alert.get("forbid_single")))
    if probabilities and forbid_single and not recorded:
        selections.append(LABEL_TO_CODE[secondary])
    selections.extend(str(code) for code in policy.get("required_cover_codes", []) if str(code) in {"3", "1", "0"})
    if not recorded:
        selections.extend(str(code) for code in alert.get("required_cover_codes", []) if str(code) in {"3", "1", "0"})
    selections = list(dict.fromkeys(selections))
    risk = max(int(policy.get("risk_index") or 0), int(current.get("risk_index") or 0))
    top_probability = float(current.get("top_probability") or policy.get("top_probability") or result.get("confidence") or 0.0)
    grade = str(decision.get("market_grade") or result.get("market_grade") or "").upper()[:1]
    score = top_probability * 100.0 - risk * 0.35 + GRADE_BONUS.get(grade, 0.0)
    if decision.get("market_avoid") or result.get("market_avoid"):
        score -= 15.0
    if policy.get("action") == "exclude_or_cover":
        score -= 12.0
    return {
        "slot": int(item.get("slot") or 0),
        "league": str(item.get("league_name") or result.get("league_name") or ""),
        "match": f"{item.get('home_team') or result.get('home_team')} vs {item.get('away_team') or result.get('away_team')}",
        "primary": primary,
        "selections": selections,
        "selection_text": "/".join(selections),
        "selection_count": len(selections),
        "selection_action": "avoid" if policy.get("action") == "avoid" else str(current.get("action") or policy.get("action") or ""),
        "risk_index": risk,
        "top_probability": round(top_probability, 6),
        "market_avoid": bool(decision.get("market_avoid") or result.get("market_avoid") or policy.get("market_avoid") or alert.get("market_avoid")),
        "required_cover_codes": list(selections),
        "forbid_single": forbid_single or len(selections) > 1,
        "probabilities": {LABEL_TO_CODE[label]: value for label, value in probabilities.items()},
        "tail_audit": policy.get("tail_audit") or {} if recorded else build_tail_audit(
            result, [label for label, code in LABEL_TO_CODE.items() if code in selections]),
        "score": round(score, 4),
        "decision_consumption": "verified_record" if recorded else "legacy_explicit_rebuild",
        "decision_sha256": recorded["sha256"] if recorded else None,
        "decision_rebuild_reason": None if recorded else "legacy_record_without_selection_decision",
    }


def _selection_options(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    required = set(row["required_cover_codes"])
    probabilities = row["probabilities"]
    if not probabilities:
        return [{**row, "objective": row["score"] / 100.0, "coverage_probability": None}]
    options = []
    legal = enumerate_selections(SelectionConstraints(
        minimum_count=max(1, len(required)),
        mandatory_labels=tuple(label for label, code in LABEL_TO_CODE.items() if code in required),
        ranking=tuple(LABEL_TO_CODE),
    ))
    for labels in legal.get("candidates", []):
        codes = [LABEL_TO_CODE[label] for label in labels]
        coverage = sum(probabilities[code] for code in codes)
        options.append({
            **row, "selections": codes, "selection_text": "/".join(codes),
            "selection_count": len(codes), "coverage_probability": round(coverage, 6),
            "omitted_probabilities": {code: p for code, p in probabilities.items() if code not in codes},
            "remaining_probability": round(1 - coverage, 6),
            "tail_audit": {
                **row["tail_audit"],
                "remaining_probability": round(1 - coverage, 6),
                "omitted_probabilities": {
                    label: probabilities[code] for label, code in LABEL_TO_CODE.items() if code not in codes
                },
            },
            "objective": log(max(coverage, 1e-12)) - row["risk_index"] * 0.0035,
        })
    return options


def _allocate_selections(rows: Iterable[Dict[str, Any]], max_lines: int) -> tuple[List[Dict[str, Any]], float]:
    states: Dict[int, tuple[float, List[Dict[str, Any]]]] = {1: (0.0, [])}
    for row in rows:
        next_states = {}
        for lines, (score, selected) in states.items():
            for option in _selection_options(row):
                new_lines = lines * option["selection_count"]
                if new_lines > max_lines:
                    continue
                new_score = score + option["objective"]
                if new_lines not in next_states or new_score > next_states[new_lines][0]:
                    next_states[new_lines] = (new_score, [*selected, option])
        states = next_states
        if not states:
            return [], float("-inf")
    score, picks = max(states.values(), key=lambda state: state[0])
    return picks, score


def _portfolio_constraints(rows: Iterable[Dict[str, Any]]) -> Dict[str, bool]:
    rows = list(rows)
    league_counts: Dict[str, int] = {}
    primary_counts: Dict[str, int] = {}
    for row in rows:
        league = str(row.get("league") or "")
        primary = str(row.get("primary") or "")
        league_counts[league] = league_counts.get(league, 0) + 1
        primary_counts[primary] = primary_counts.get(primary, 0) + 1
    return {
        "league_exposure_ok": max(league_counts.values(), default=0) <= 4,
        "primary_direction_exposure_ok": max(primary_counts.values(), default=0) <= 6,
        "high_risk_exposure_ok": sum(int(row.get("risk_index") or 0) >= 70 for row in rows) <= 3,
        "market_avoid_exposure_ok": sum(bool(row.get("market_avoid")) for row in rows) <= 1,
        "mandatory_covers_ok": all(
            set(row.get("required_cover_codes") or []).issubset(row["selections"])
            and (not row.get("forbid_single") or row["selection_count"] >= 2)
            for row in rows
        ),
        "unique_slots_ok": len({row["slot"] for row in rows}) == len(rows),
    }


def build_renjiu_portfolio(
    predictions: List[Dict[str, Any]],
    *,
    budget: float = 64.0,
    unit_price: float = 2.0,
    target_matches: int = 9,
) -> Dict[str, Any]:
    if not isfinite(float(budget)) or not isfinite(float(unit_price)) or budget < 0 or unit_price <= 0:
        raise ValueError("budget must be finite and nonnegative; unit_price must be finite and positive")
    max_lines = int(float(budget) // float(unit_price))
    candidates = [
        row for row in (_policy_row(item) for item in predictions)
        if row and not row["market_avoid"] and row["selection_action"] not in {"avoid", "blocked", "insufficient_probabilities"}
    ]
    best: List[Dict[str, Any]] = []
    best_score = float("-inf")
    minimum_lines = None
    for combo in combinations(candidates, target_matches):
        constraints = _portfolio_constraints(combo)
        if not all(constraints.values()):
            continue
        combo_lines = prod(row["selection_count"] for row in combo)
        minimum_lines = combo_lines if minimum_lines is None else min(minimum_lines, combo_lines)
        allocated, score = _allocate_selections(combo, max_lines)
        if score > best_score:
            best = allocated
            best_score = score

    if not best:
        return {
            "schema_version": SCHEMA_VERSION,
            "available": False,
            "reason": "预算与硬闸门/暴露约束下无法组成9场方案",
            "budget": budget,
            "unit_price": unit_price,
            "max_lines": max_lines,
            "candidate_count": len(candidates),
            "minimum_legal_cost": round(minimum_lines * unit_price, 2) if minimum_lines is not None else None,
            "additional_budget_required": round(max(0, minimum_lines * unit_price - budget), 2) if minimum_lines is not None else None,
            "budget_relaxation_allowed": False,
            "picks": [],
        }
    best.sort(key=lambda row: row["slot"])
    lines = prod(int(row["selection_count"]) for row in best)
    return {
        "schema_version": SCHEMA_VERSION,
        "available": True,
        "budget": budget,
        "unit_price": unit_price,
        "max_lines": max_lines,
        "ticket_lines": lines,
        "cost": round(lines * unit_price, 2),
        "unused_budget": round(budget - lines * unit_price, 2),
        "constraints": _portfolio_constraints(best),
        "objective": "risk_penalized_log_covered_probability",
        "coverage_note": "覆盖概率仅用于预算分配；独立性未验证，不代表九场全中概率",
        "picks": best,
    }


def build_fourteen_portfolio(
    predictions: List[Dict[str, Any]],
    *,
    budget: float = 64.0,
    unit_price: float = 2.0,
) -> Dict[str, Any]:
    if not isfinite(float(budget)) or not isfinite(float(unit_price)) or budget < 0 or unit_price <= 0:
        raise ValueError("budget must be finite and nonnegative; unit_price must be finite and positive")
    rows = [_policy_row(item) for item in predictions]
    blocked_slots = [
        int(item.get("slot") or 0)
        for item, row in zip(predictions, rows)
        if not row
    ]
    valid = [row for row in rows if row]
    if blocked_slots or len(valid) != 14:
        return {
            "schema_version": SCHEMA_VERSION,
            "available": False,
            "reason": "存在阻断或缺少选择策略的场次",
            "blocked_slots": blocked_slots,
            "picks": valid,
        }
    lines = prod(int(row["selection_count"]) for row in valid)
    cost = lines * unit_price
    constraints = _portfolio_constraints(valid)
    return {
        "schema_version": SCHEMA_VERSION,
        "available": cost <= budget and all(constraints.values()),
        "reason": (
            "满足硬闸门的最小复式超出预算，不允许强行降为单选"
            if cost > budget else "" if all(constraints.values()) else "组合暴露或保护约束未通过"
        ),
        "budget": budget,
        "unit_price": unit_price,
        "ticket_lines": lines,
        "cost": round(cost, 2),
        "minimum_legal_cost": round(cost, 2) if all(constraints.values()) else None,
        "additional_budget_required": round(max(0, cost - budget), 2),
        "budget_relaxation_allowed": False,
        "budget_gap": round(budget - cost, 2),
        "constraints": constraints,
        "picks": valid,
    }


def build_pool_portfolios(
    predictions: List[Dict[str, Any]],
    *,
    budget: float = 64.0,
    unit_price: float = 2.0,
) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "renjiu": build_renjiu_portfolio(
            predictions,
            budget=budget,
            unit_price=unit_price,
        ),
        "fourteen": build_fourteen_portfolio(
            predictions,
            budget=budget,
            unit_price=unit_price,
        ),
    }
