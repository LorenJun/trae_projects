"""爆冷规则；状态与可覆写回调由 UpsetContext 显式声明。"""

from __future__ import annotations
from typing import Any, Dict, Optional, Tuple, Protocol


class UpsetContext(Protocol):
    upset_analyzer: Any


def _apply_euro_upset_similarity_adjustment(
    final_prob: Dict[str, float],
    *,
    upset_potential: Optional[Dict[str, Any]],
    current_prediction: str,
    experience_gate_locked: bool = False,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    """Use structured upset-case euro-odds similarity as a conservative 1X2 calibrator."""
    diag: Dict[str, Any] = {
        'applied': False,
        'reason': 'not_evaluated',
    }
    if experience_gate_locked:
        diag['reason'] = 'experience_gate_locked'
        return final_prob, diag
    if not isinstance(final_prob, dict):
        diag['reason'] = 'invalid_final_prob'
        return final_prob, diag
    similarity = (
        upset_potential.get('euro_upset_similarity')
        if isinstance(upset_potential, dict) and isinstance(upset_potential.get('euro_upset_similarity'), dict)
        else {}
    )
    if not similarity.get('available'):
        diag['reason'] = str(similarity.get('reason') or 'no_similarity_signal')
        return final_prob, diag

    label_to_key = {'主胜': 'home_win', '平局': 'draw', '客胜': 'away_win'}
    predicted_label = str(current_prediction or '').strip()
    predicted_key = label_to_key.get(predicted_label)
    dominant_label = str(similarity.get('dominant_outcome') or '').strip()
    dominant_key = label_to_key.get(dominant_label)
    if not predicted_key or not dominant_key:
        diag['reason'] = 'unsupported_outcome_label'
        return final_prob, diag

    try:
        sample_size = int(similarity.get('sample_size') or 0)
        dominant_rate = float(similarity.get('dominant_rate') or 0.0)
        support_rate = float(similarity.get('prediction_support_rate') or 0.0)
        avg_similarity = float(similarity.get('avg_similarity') or 0.0)
    except Exception:
        diag['reason'] = 'invalid_similarity_payload'
        return final_prob, diag
    if sample_size < 2 or avg_similarity < 0.72:
        diag.update({
            'reason': 'signal_too_weak',
            'sample_size': sample_size,
            'avg_similarity': round(avg_similarity, 4),
        })
        return final_prob, diag

    adjusted = {
        'home_win': float(final_prob.get('home_win') or 0.0),
        'draw': float(final_prob.get('draw') or 0.0),
        'away_win': float(final_prob.get('away_win') or 0.0),
    }
    before = dict(adjusted)
    action = str(similarity.get('recommended_action') or '')
    shift = 0.0
    if action == 'hedge' and dominant_key != predicted_key and dominant_rate >= 0.60:
        shift = min(0.035, 0.012 + (dominant_rate - 0.60) * 0.04 + min(sample_size, 5) * 0.003)
        shift = min(shift, max(0.0, adjusted[predicted_key] - 0.05))
        if shift <= 0:
            diag['reason'] = 'no_shift_budget'
            return final_prob, diag
        adjusted[predicted_key] -= shift
        adjusted[dominant_key] += shift
    elif action == 'follow' and support_rate >= 0.60:
        weakest_key = min(adjusted, key=lambda key: adjusted.get(key, 0.0))
        if weakest_key == predicted_key:
            diag['reason'] = 'follow_target_already_weakest'
            return final_prob, diag
        shift = min(0.018, 0.006 + (support_rate - 0.60) * 0.025 + min(sample_size, 5) * 0.0015)
        shift = min(shift, max(0.0, adjusted[weakest_key] - 0.05))
        if shift <= 0:
            diag['reason'] = 'no_shift_budget'
            return final_prob, diag
        adjusted[weakest_key] -= shift
        adjusted[predicted_key] += shift
    else:
        diag.update({
            'reason': 'observe_only',
            'recommended_action': action,
            'sample_size': sample_size,
            'dominant_outcome': dominant_label,
            'dominant_rate': round(dominant_rate, 4),
            'prediction_support_rate': round(support_rate, 4),
        })
        return final_prob, diag

    total = sum(adjusted.values())
    if total > 0:
        adjusted = {key: value / total for key, value in adjusted.items()}
    diag.update({
        'applied': True,
        'reason': 'applied',
        'recommended_action': action,
        'sample_size': sample_size,
        'avg_similarity': round(avg_similarity, 4),
        'dominant_outcome': dominant_label,
        'dominant_rate': round(dominant_rate, 4),
        'prediction_support_rate': round(support_rate, 4),
        'shift': round(float(shift), 4),
        'before': {key: round(value, 4) for key, value in before.items()},
        'after': {key: round(value, 4) for key, value in adjusted.items()},
        'hint': similarity.get('hint') or '',
        'top_cases': similarity.get('top_cases') or [],
    })
    return adjusted, diag


def _apply_laliga_home_pump_trap_adjustment(
    final_prob: Dict[str, float],
    *,
    upset_potential: Optional[Dict[str, Any]],
    current_prediction: str,
    experience_gate_locked: bool = False,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    diag: Dict[str, Any] = {'applied': False, 'reason': 'not_evaluated'}
    if experience_gate_locked:
        diag['reason'] = 'experience_gate_locked'
        return final_prob, diag
    if str(current_prediction or '').strip() != '主胜':
        diag['reason'] = 'prediction_not_home'
        return final_prob, diag
    trap = (
        upset_potential.get('laliga_home_pump_away_over_trap')
        if isinstance(upset_potential, dict) and isinstance(upset_potential.get('laliga_home_pump_away_over_trap'), dict)
        else {}
    )
    if not trap.get('detected'):
        diag['reason'] = str(trap.get('reason') or 'trap_not_detected')
        return final_prob, diag
    adjusted = {
        'home_win': float(final_prob.get('home_win') or 0.0),
        'draw': float(final_prob.get('draw') or 0.0),
        'away_win': float(final_prob.get('away_win') or 0.0),
    }
    total = sum(adjusted.values())
    if total <= 0:
        diag['reason'] = 'invalid_probability_mass'
        return final_prob, diag
    adjusted = {key: value / total for key, value in adjusted.items()}
    before = dict(adjusted)
    base_shift = 0.042
    if trap.get('over_supported'):
        base_shift += 0.008
    try:
        away_move = float(trap.get('away_odds_move') or 0.0)
        if away_move >= 0.12:
            base_shift += 0.006
    except Exception:
        pass
    shift = min(0.06, base_shift, max(0.0, adjusted['home_win'] - 0.05))
    if shift <= 0:
        diag['reason'] = 'no_shift_budget'
        return final_prob, diag
    adjusted['home_win'] -= shift
    adjusted['away_win'] += shift * 0.62
    adjusted['draw'] += shift * 0.38
    total = sum(adjusted.values())
    adjusted = {key: value / total for key, value in adjusted.items()}
    diag.update({
        'applied': True,
        'reason': 'laliga_home_pump_away_over_trap',
        'shift': round(float(shift), 4),
        'before': {key: round(value, 4) for key, value in before.items()},
        'after': {key: round(value, 4) for key, value in adjusted.items()},
        'trap': trap,
    })
    return adjusted, diag


def _qualify_laliga_home_pump_trap_flip(
    review_outcome_diag: Optional[Dict[str, Any]],
    *,
    min_sample_count: int = 3,
    min_miss_rate: float = 0.45,
) -> Dict[str, Any]:
    market_review = (
        review_outcome_diag.get('market_movement_review')
        if isinstance(review_outcome_diag, dict)
        and isinstance(review_outcome_diag.get('market_movement_review'), dict)
        else {}
    )
    matched = market_review.get('matched') if isinstance(market_review.get('matched'), dict) else {}
    sample_count = int(matched.get('sample_count') or 0)
    miss_rate = float(matched.get('miss_rate') or 0.0)
    qualified = bool(
        matched
        and sample_count >= max(1, int(min_sample_count))
        and miss_rate >= max(0.0, float(min_miss_rate))
    )
    return {
        'qualified': qualified,
        'sample_count': sample_count,
        'miss_rate': round(miss_rate, 4),
        'min_sample_count': max(1, int(min_sample_count)),
        'min_miss_rate': round(max(0.0, float(min_miss_rate)), 4),
        'reason': 'qualified' if qualified else 'insufficient_historical_miss_evidence',
        'matched_key': str(market_review.get('matched_key') or ''),
    }


def _parse_handicap_value(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        numeric = float(value)
        return numeric if abs(numeric) > 1e-9 else 0.0
    raw = str(value).strip()
    if not raw:
        return None
    try:
        if '/' in raw and not any(ch in raw for ch in '球平受让'):
            parts = [float(item) for item in raw.split('/') if item]
            if parts:
                return sum(parts) / len(parts)
        return float(raw)
    except Exception:
        pass
    mapping = {
        '平手': 0.0,
        '平手/半球': -0.25,
        '平/半': -0.25,
        '半球': -0.5,
        '半球/一球': -0.75,
        '半/一': -0.75,
        '一球': -1.0,
        '一球/球半': -1.25,
        '一/球半': -1.25,
        '球半': -1.5,
        '球半/两球': -1.75,
        '两球': -2.0,
        '两球/两球半': -2.25,
        '两球半': -2.5,
        '两球半/三球': -2.75,
        '三球': -3.0,
        '三球/三球半': -3.25,
        '三球半': -3.5,
        '三球半/四球': -3.75,
        '四球': -4.0,
        '四球/四球半': -4.25,
        '四球半': -4.5,
        '四球半/五球': -4.75,
        '五球': -5.0,
        '受让平手': 0.0,
        '受让平手/半球': 0.25,
        '受让平/半': 0.25,
        '受让半球': 0.5,
        '受让半球/一球': 0.75,
        '受让半/一': 0.75,
        '受让一球': 1.0,
        '受让一球/球半': 1.25,
        '受让一/球半': 1.25,
        '受让球半': 1.5,
        '受让球半/两球': 1.75,
        '受让两球': 2.0,
        '受让两球/两球半': 2.25,
        '受让两球半': 2.5,
        '受让两球半/三球': 2.75,
        '受让三球': 3.0,
        '受让三球/三球半': 3.25,
        '受让三球半': 3.5,
        '受让三球半/四球': 3.75,
        '受让四球': 4.0,
        '受平手': 0.0,
        '受平手/半球': 0.25,
        '受平/半': 0.25,
        '受半球': 0.5,
        '受半': 0.5,
        '受半球/一球': 0.75,
        '受半/一': 0.75,
        '受一球': 1.0,
        '受一球/球半': 1.25,
        '受一/球半': 1.25,
        '受球半': 1.5,
        '受球半/两球': 1.75,
        '受两球': 2.0,
        '受两球/两球半': 2.25,
        '受两球半': 2.5,
        '受两球半/三球': 2.75,
        '受三球': 3.0,
        '受三球/三球半': 3.25,
        '受三球半': 3.5,
        '受三球半/四球': 3.75,
        '受四球': 4.0,
    }
    return mapping.get(raw.replace(' ', ''))


def _build_preliminary_upset_potential(
    self: UpsetContext,
    *,
    home_team: str,
    away_team: str,
    league_code: str,
    strength_diff: float,
    predicted_outcome: str,
    asian_handicap: Optional[Dict[str, Any]],
    european_odds: Optional[Dict[str, Any]],
    match_intelligence: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    preliminary: Dict[str, Any] = {
        'available': False,
        'motivation_risk': {},
        'handicap_strength_mismatch': {},
    }
    analyzer = self.upset_analyzer
    if analyzer is None:
        return preliminary
    try:
        if hasattr(analyzer, '_score_motivation_risk'):
            motivation_risk = analyzer._score_motivation_risk(
                match_intelligence=match_intelligence,
                strength_diff=strength_diff,
                predicted_outcome=predicted_outcome,
            )
            if isinstance(motivation_risk, dict):
                preliminary['motivation_risk'] = motivation_risk
    except Exception:
        preliminary['motivation_risk'] = {}
    try:
        if hasattr(analyzer, 'analyze_handicap_vs_strength'):
            mismatch = analyzer.analyze_handicap_vs_strength(
                home_team=home_team,
                away_team=away_team,
                strength_diff=strength_diff,
                asian_handicap=asian_handicap,
                european_odds=european_odds,
            )
            if isinstance(mismatch, dict):
                preliminary['handicap_strength_mismatch'] = mismatch
    except Exception:
        preliminary['handicap_strength_mismatch'] = {}
    preliminary['available'] = bool(
        (isinstance(preliminary.get('motivation_risk'), dict) and preliminary['motivation_risk'].get('available'))
        or (
            isinstance(preliminary.get('handicap_strength_mismatch'), dict)
            and preliminary['handicap_strength_mismatch'].get('mismatch_detected')
        )
    )
    return preliminary


def _build_serie_a_upset_knowledge_retry_gate(
    *,
    final_prob: Dict[str, float],
    review_outcome_diag: Optional[Dict[str, Any]],
    draw_guard_diag: Optional[Dict[str, Any]],
    upset_potential: Optional[Dict[str, Any]],
    main_prediction: str,
    league_code: str,
) -> Dict[str, Any]:
    gate: Dict[str, Any] = {
        'eligible': False,
        'reason': 'not_serie_a',
        'knowledge_score': 0.0,
        'similar_cases_count': 0,
        'case_knowledge_available': False,
        'reverse_rate': 0.0,
        'cold_rate': 0.0,
        'draw_shift': 0.0,
        'away_shift': 0.0,
    }
    if league_code != 'serie_a':
        return gate
    if not isinstance(final_prob, dict):
        gate['reason'] = 'invalid_final_prob'
        return gate

    review_diag = review_outcome_diag if isinstance(review_outcome_diag, dict) else {}

    if main_prediction not in {'主胜', '平局'}:
        gate['reason'] = 'not_home_or_draw_top'
        return gate
    review_signals = {
        str(item).strip()
        for item in (review_diag.get('signals') or [])
        if str(item).strip()
    }
    if 'review-league-serie-a-soft-draw-away-blocked-home-top' not in review_signals:
        gate['reason'] = 'blocked_soft_draw_signal_missing'
        return gate

    draw_diag = draw_guard_diag if isinstance(draw_guard_diag, dict) else {}
    draw_guard_signals = {
        str(item).strip()
        for item in (draw_diag.get('signals') or [])
        if str(item).strip()
    }
    draw_guard_evidence = {
        str(item).strip()
        for item in (draw_diag.get('evidence') or [])
        if str(item).strip()
    }
    three_layer_context = review_diag.get('three_layer_context') if isinstance(review_diag.get('three_layer_context'), dict) else {}
    retryable_blocked_soft_draw = bool(
        'draw_market_not_confirmed' in draw_guard_signals
        and 'under_supports_draw' in draw_guard_evidence
        and str(three_layer_context.get('handicap_depth_bucket') or '').strip() == 'level_medium'
        and str(three_layer_context.get('euro_support_bucket') or '').strip() == 'draw_soft'
    )
    if (
        'serie_a_soft_blocked_home_redirect_draw_to_home' not in draw_guard_signals
        and not retryable_blocked_soft_draw
    ):
        gate['reason'] = 'blocked_home_rebound_missing'
        return gate

    p_h = float(final_prob.get('home_win') or 0.0)
    p_d = float(final_prob.get('draw') or 0.0)
    p_a = float(final_prob.get('away_win') or 0.0)
    if p_d < 0.36 or p_a < 0.22 or (p_h - p_d) > 0.025:
        gate['reason'] = 'probability_shape_not_retryable'
        return gate

    knowledge = upset_potential if isinstance(upset_potential, dict) else {}
    risk_score_detail = knowledge.get('risk_score_detail') if isinstance(knowledge.get('risk_score_detail'), dict) else {}
    knowledge_score = float(risk_score_detail.get('knowledge_score') or 0.0)
    similar_cases_count = int(knowledge.get('similar_cases_count') or 0)
    case_knowledge = knowledge.get('case_knowledge') if isinstance(knowledge.get('case_knowledge'), dict) else {}
    case_knowledge_available = bool(case_knowledge.get('available'))
    historical_reference = knowledge.get('historical_odds_reference') if isinstance(knowledge.get('historical_odds_reference'), dict) else {}
    if historical_reference and (historical_reference.get('support') or {}).get(
            'probability_adjustment_authorized') is not True:
        gate['reason'] = 'historical_similarity_support_unqualified'
        return gate
    historical_summary = historical_reference.get('summary') if isinstance(historical_reference.get('summary'), dict) else {}
    result_rates = historical_summary.get('result_rates') if isinstance(historical_summary.get('result_rates'), dict) else {}
    reverse_rate = 1.0 - float(result_rates.get('主胜') or 0.0) if result_rates else 0.0
    cold_rate = float(historical_summary.get('cold_result_rate') or 0.0)
    gate.update(
        {
            'knowledge_score': round(knowledge_score, 4),
            'similar_cases_count': similar_cases_count,
            'case_knowledge_available': case_knowledge_available,
            'reverse_rate': round(reverse_rate, 4),
            'cold_rate': round(cold_rate, 4),
        }
    )
    if knowledge_score < 16.0 and not (similar_cases_count >= 1 and case_knowledge_available):
        gate['reason'] = 'knowledge_signal_weak'
        return gate
    if reverse_rate > 0 and reverse_rate < 0.55 and cold_rate < 0.35 and knowledge_score < 18.0:
        gate['reason'] = 'historical_reverse_rate_weak'
        return gate

    gate.update(
        {
            'eligible': True,
            'reason': 'eligible',
            'draw_shift': 0.012,
            'away_shift': 0.046,
        }
    )
    return gate

