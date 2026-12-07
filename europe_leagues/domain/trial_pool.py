"""Budget-aware trial tickets with explicit, limited joint risk coverage."""
from itertools import combinations, product
from math import ceil, isfinite, prod

from domain.football_pool import _portfolio_constraints
from domain.market_quality import assess_full_real_market
from domain.selection_decision import verified
from domain.selection_policy import LABEL_TO_CODE

POLICY = "trial_joint_risk_budget_v1"


def _rows(predictions, *, verified_trial=False):
    rows = []
    for item in predictions:
        result = item.get("result") or {}
        try:
            record = verified(result)
        except (TypeError, ValueError):
            continue
        if ((not record and not verified_trial)
                or (record and record["scope"] != "candidate_observation")
                or result.get("issue_mode") != "market_trial"
                or result.get("production_qualified") is not False
                or result.get("prediction_blocked")
                or not assess_full_real_market(result.get("market_snapshot") or {})["passed"]):
            continue
        # The independent whole-issue verifier binds the complete original
        # result. Legacy trial freezes need no selector seal or policy rebuild.
        policy = record["policy"] if record else result.get("selection_policy") or {}
        codes = policy.get("selection_codes") or []
        if (not policy.get("available") or policy.get("primary") not in LABEL_TO_CODE
                or not codes or len(set(codes)) != len(codes)
                or any(c not in LABEL_TO_CODE.values() for c in codes)
                or not set(policy.get("required_cover_codes") or []).issubset(codes)
                or (policy.get("forbid_single") and len(codes) < 2)):
            continue
        if (policy.get("market_avoid") or result.get("market_avoid")
                or (result.get("betting_decision") or {}).get("market_avoid")
                or policy.get("action") in ("avoid", "blocked")):
            continue
        p = result.get("final_probabilities") or {}
        try:
            p = {code: float(p[key]) for key, code in
                 (("home_win", "3"), ("draw", "1"), ("away_win", "0"))}
            slot = int(item["slot"])
        except (KeyError, TypeError, ValueError):
            continue
        if (not 1 <= slot <= 14 or any(not isfinite(v) or v <= 0 for v in p.values())
                or abs(sum(p.values()) - 1) > 1e-9):
            continue
        rows.append({
            "slot": slot, "league": item.get("league_name") or result.get("league_name"),
            "match": f"{item.get('home_team')} vs {item.get('away_team')}",
            "primary": policy["primary"], "selections": codes,
            "selection_count": len(codes), "required_cover_codes": codes,
            "forbid_single": policy.get("forbid_single", False),
            "risk_index": policy.get("risk_index", 0), "probabilities": p,
            "decision_sha256": record["sha256"] if record else item.get("decision_sha256"),
            "decision_consumption": "selector_seal" if record else "verified_issue_freeze",
            "market_avoid": False})
    # Conflicting duplicated slots cannot be silently deduplicated.
    counts = {slot: sum(r["slot"] == slot for r in rows) for slot in {r["slot"] for r in rows}}
    return [r for r in rows if counts[r["slot"]] == 1]


def allocate_joint_tickets(rows, max_lines, *, minimum_mass=0.0):
    """Cover each frozen direction and three designated pair scenarios.

    Floors scale with budget (5% singleton, 10% pair); these are risk allocation
    tolerances, not estimated win probabilities. No all-pair guarantee is made.
    """
    rows = sorted(rows, key=lambda r: r["slot"])
    if not rows or max_lines < 1:
        return None
    weights = {t: prod(r["probabilities"][c] for r, c in zip(rows, t))
               for t in product(*(r["selections"] for r in rows))}
    ranked = sorted(weights, key=lambda t: (-weights[t], t))
    capacity = min(max_lines, len(ranked))
    if sum(weights[t] for t in ranked[:capacity]) <= minimum_mass:
        return None
    single_floor, pair_floor = ceil(capacity * .05), ceil(capacity * .10)
    scenarios = [
        {"assignments": [(i, c)], "minimum": min(single_floor,
            sum(t[i] == c for t in ranked)), "kind": "direction"}
        for i, r in enumerate(rows) for c in r["selections"]]
    # Draws of the strongest covered favourites otherwise disappear under
    # product ranking. For other fixtures use the strongest non-primary risk.
    alternatives = []
    for i, r in enumerate(rows):
        primary = LABEL_TO_CODE[r["primary"]]
        other = [c for c in r["selections"] if c != primary]
        if other:
            code = "1" if "1" in other else max(other, key=r["probabilities"].get)
            alternatives.append((i, code))
    alternatives.sort(key=lambda x: (
        -rows[x[0]]["probabilities"][LABEL_TO_CODE[rows[x[0]]["primary"]]], rows[x[0]]["slot"]))
    for pair in combinations(alternatives[:3], 2):
        scenarios.append({"assignments": list(pair), "minimum": min(pair_floor,
            sum(all(t[i] == c for i, c in pair) for t in ranked)), "kind": "joint"})
    counts = [0] * len(scenarios)
    masks = {t: tuple(j for j, s in enumerate(scenarios)
                     if all(t[i] == c for i, c in s["assignments"])) for t in ranked}
    selected, remaining = [], set(ranked)
    while any(count < s["minimum"] for count, s in zip(counts, scenarios)):
        if len(selected) >= capacity:
            return None
        deficits = {j for j, s in enumerate(scenarios) if counts[j] < s["minimum"]}
        # Maximize unmet scenarios first, then the original probability rank.
        best = max((t for t in ranked if t in remaining),
                   key=lambda t: (sum(j in deficits for j in masks[t]),
                                  weights[t]))
        if not any(j in deficits for j in masks[best]):
            return None
        selected.append(best)
        remaining.remove(best)
        for j in masks[best]:
            counts[j] += 1
    for ticket in ranked:
        if len(selected) == capacity:
            break
        if ticket in remaining:
            selected.append(ticket)
            for j in masks[ticket]:
                counts[j] += 1
    tickets = []
    for ticket in selected:
        full = ["-"] * 14
        for row, code in zip(rows, ticket):
            full[row["slot"] - 1] = code
        tickets.append("".join(full))
    return {
        "tickets": tickets, "lines": len(tickets), "full_pool_lines": len(ranked),
        "joint_combination_coverage": len(tickets) / len(ranked),
        "independent_retained_mass": sum(
            weights[t] for t in selected),
        "scenario_coverage": [{
            "assignments": {str(rows[i]["slot"]): c for i, c in s["assignments"]},
            "kind": s["kind"], "minimum": s["minimum"], "covered_lines": count}
            for s, count in zip(scenarios, counts)],
        "full_protection_available": len(tickets) == len(ranked),
        "coverage_note": "缩水不具备完整保护、不保中九场；仅保护列出的局部情景。"
                         "独立乘积概率未校准，不能视为真实全中概率。",
    }


def build_trial_renjiu_plans(report, *, base_dir, now=None, budgets=(64, 128), target_matches=9):
    """Separate opt-in trial scope; formal portfolio admission stays unchanged."""
    from domain.fourteen_market_trial import verified_delivery_report
    checked = verified_delivery_report(report, base_dir=base_dir, now=now)
    rows = _rows(checked["predictions"], verified_trial=True)
    legal = [sorted(combo, key=lambda r: r["slot"])
             for combo in combinations(rows, target_matches)
             if all(_portfolio_constraints(combo).values())]
    plans = []
    for budget in budgets:
        if not isfinite(budget) or budget < 0:
            raise ValueError("invalid_trial_budget")
        best = None
        for combo in legal:
            penalty = max(.01, 1 - sum(r["risk_index"] for r in combo) * .0005)
            allocation = allocate_joint_tickets(
                combo, int(budget // 2), minimum_mass=best[0] / penalty if best else 0)
            if allocation is None:
                continue
            score = allocation["independent_retained_mass"] * penalty
            if best is None or score > best[0]:
                best = (score, combo, allocation)
        if best is None:
            plans.append({"budget": budget, "available": False,
                          "reason": "预算内未找到满足冻结方向及指定联合保护的方案",
                          "tickets": [], "production_qualified": False})
        else:
            _, picks, allocation = best
            plans.append({**allocation, "budget": budget, "available": True,
                          "cost": allocation["lines"] * 2, "slots": [r["slot"] for r in picks],
                          "picks": picks, "production_qualified": False})
    return {"policy": POLICY, "candidate_count": len(rows),
            "legal_match_combinations": len(legal), "plans": plans,
            "production_qualified": False, "validated_improvement": False}
