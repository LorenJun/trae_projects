"""统一比分候选的硬校验与边际投影；是否激活由整包资格决定。"""
import math


def derive_joint(q, *, target_1x2=None, tail_mass=None):
    totals, outcomes = {}, {"home_win": 0.0, "draw": 0.0, "away_win": 0.0}
    errors, mass = [], 0.0
    for score, probability in q.items():
        try:
            home, away = (int(part) for part in score.split("-"))
            if home < 0 or away < 0 or not math.isfinite(probability) or probability < 0:
                raise ValueError()
        except (TypeError, ValueError, AttributeError):
            errors.append("invalid_joint_cell")
            continue
        mass += probability
        totals[home + away] = totals.get(home + away, 0.0) + probability
        key = "home_win" if home > away else "away_win" if home < away else "draw"
        outcomes[key] += probability
    if abs(mass - 1) > 1e-8:
        errors.append("joint_mass_not_conserved")
    if tail_mass is None or not math.isfinite(tail_mass) or not 0 <= tail_mass <= 1e-6:
        errors.append("joint_tail_unverified")
    if target_1x2:
        if any(abs(outcomes[key] - target_1x2.get(key, -1)) > 1e-8 for key in outcomes):
            errors.append("joint_outcome_mismatch")
    return {"passed": not errors, "errors": errors, "mass": mass, "tail_mass": tail_mass,
            "outcomes": outcomes, "totals": totals,
            "probability_top_scores": sorted(q.items(), key=lambda item: (-item[1], item[0]))[:10]}


def project_outcomes(q, target, *, max_reweight):
    """有界结果组重加权；零支持或不可行目标直接失败，不静默造概率。"""
    if not math.isfinite(max_reweight) or max_reweight < 1:
        raise ValueError("invalid_projection_limit")
    base = derive_joint(q, tail_mass=0.0)
    if not base["passed"] or set(target) != set(base["outcomes"]):
        raise ValueError("invalid_projection_input")
    if any(not math.isfinite(p) or p < 0 for p in target.values()) or abs(sum(target.values()) - 1) > 1e-8:
        raise ValueError("invalid_projection_target")
    factors = {}
    for key, value in target.items():
        old = base["outcomes"][key]
        if not old and value:
            raise ValueError("zero_support_group")
        factor = value / old if old else 1
        if factor > max_reweight or factor < 1 / max_reweight:
            raise ValueError("extreme_projection")
        factors[key] = factor
    projected = {}
    for score, probability in q.items():
        home, away = (int(part) for part in score.split("-"))
        key = "home_win" if home > away else "away_win" if home < away else "draw"
        projected[score] = probability * factors[key]
    return projected, {"factors": factors, "method": "bounded_outcome_projection",
                       "changes_totals": True, "qualified": False}


def lambda_joint_candidate(home, away, target, *, max_reweight=3):
    """新增统一底座候选：完整Poisson网格及可计算尾部，保留市场增强λ的来源。"""
    if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v)
           or not 0 < v <= 30 for v in (home, away)):
        raise ValueError("joint_lambda_invalid")
    def mass(mean):
        values = [math.exp(-mean)]
        for n in range(1, 121):
            values.append(values[-1] * mean / n)
        return values
    hp, ap = mass(home), mass(away)
    retained = sum(hp) * sum(ap)
    tail = max(0, 1 - retained) + 1e-14
    raw = {f"{h}-{a}": ph * pa / retained for h, ph in enumerate(hp) for a, pa in enumerate(ap)
           if ph * pa > 0}
    projected, projection = project_outcomes(raw, target, max_reweight=max_reweight)
    tail_bound = min(1, tail * max(projection["factors"].values()))
    audit = derive_joint(projected, target_1x2=target, tail_mass=tail_bound)
    return projected, {**audit, "version": "lambda_joint_projection_v1",
                       "projection": projection, "basis": "market_enhanced_lambda_proxy",
                       "tail_method": "poisson_grid_120_outcome_reweight_upper_bound",
                       "qualified": False, "status": "shadow_candidate"}
