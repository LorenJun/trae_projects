"""平局守护规则；状态与可覆写回调由 DrawGuardContext 显式声明。"""

from __future__ import annotations
from domain.inference_rules import utils
from typing import Any, Dict, Optional, Tuple, Protocol


class DrawGuardContext(Protocol):
    """本组规则无实例状态依赖。"""


def _apply_draw_confirmation_guard(
    final_prob: Dict[str, float],
    current_odds: Optional[Dict[str, Any]],
    over_under: Optional[Dict[str, Any]],
    match_intelligence: Optional[Dict[str, Any]],
    review_outcome_diag: Optional[Dict[str, Any]] = None,
    strategy_policy: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    """Report the net change at the public boundary, including early returns."""
    before = dict(final_prob) if isinstance(final_prob, dict) else final_prob
    after, diag = _evaluate_draw_confirmation_guard(
        final_prob, current_odds, over_under, match_intelligence,
        review_outcome_diag, strategy_policy)
    diag['applied'] = bool(isinstance(before, dict) and isinstance(after, dict)
                           and any(abs(float(after.get(k) or 0) - float(before.get(k) or 0))
                                   > 1e-12 for k in ('home_win', 'draw', 'away_win')))
    if diag['applied']:
        diag['adjusted_probabilities'] = {k: round(float(after[k]), 6) for k in after}
    return after, diag


def _evaluate_draw_confirmation_guard(
    final_prob: Dict[str, float],
    current_odds: Optional[Dict[str, Any]],
    over_under: Optional[Dict[str, Any]],
    match_intelligence: Optional[Dict[str, Any]],
    review_outcome_diag: Optional[Dict[str, Any]] = None,
    strategy_policy: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    diag: Dict[str, Any] = {
        'applied': False,
        'qualified': False,
        'reason': 'not_draw_top1',
        'signals': [],
        'evidence': [],
    }
    policy = strategy_policy if isinstance(strategy_policy, dict) else {}
    if not isinstance(final_prob, dict):
        diag['reason'] = 'invalid_final_prob'
        return final_prob, diag

    p_h = float(final_prob.get('home_win') or 0.0)
    p_d = float(final_prob.get('draw') or 0.0)
    p_a = float(final_prob.get('away_win') or 0.0)
    top_side = max((('home_win', p_h), ('draw', p_d), ('away_win', p_a)), key=lambda item: item[1])[0]
    review_diag = review_outcome_diag if isinstance(review_outcome_diag, dict) else {}
    review_three_layer_context = review_diag.get('three_layer_context') if isinstance(review_diag.get('three_layer_context'), dict) else {}
    review_handicap_depth_bucket = str(review_three_layer_context.get('handicap_depth_bucket') or '').strip()
    review_euro_support_bucket = str(review_three_layer_context.get('euro_support_bucket') or '').strip()
    market_signals = set()
    if isinstance(match_intelligence, dict):
        market_signals.update(
            str(item).strip()
            for item in (match_intelligence.get('market_signals') or [])
            if str(item).strip()
        )
        market_block = match_intelligence.get('market') if isinstance(match_intelligence.get('market'), dict) else {}
        market_signals.update(
            str(item).strip()
            for item in (market_block.get('signals') or [])
            if str(item).strip()
        )
    serie_a_shallow_draw_bridge = bool(
        policy.get('league_code') == 'serie_a'
        and top_side == 'home_win'
        and review_handicap_depth_bucket in {'level_ball', 'level_shallow'}
        and p_d >= 0.30
        and p_a >= 0.28
        and (p_h - p_d) <= (0.035 if review_handicap_depth_bucket == 'level_ball' else 0.03)
        and (
            '三盘口画像:draw_guard' in market_signals
            or '庄家有防平倾向' in market_signals
            or review_euro_support_bucket == 'draw_guarded'
        )
    )
    if top_side != 'draw':
        if not serie_a_shallow_draw_bridge:
            return final_prob, diag
        bridge_shift = min(
            0.032 if review_handicap_depth_bucket == 'level_shallow' else 0.03,
            max(
                0.0,
                max(p_h, p_a) - p_d + 0.0012,
                ((p_h - p_d) / 2.0) + 0.0008,
            ),
            max(0.0, p_h - 0.02),
        )
        if bridge_shift <= 0.0:
            return final_prob, diag
        bridged_h = p_h - bridge_shift
        bridged_d = p_d + bridge_shift
        bridged_a = p_a
        total = bridged_h + bridged_d + bridged_a
        if total > 0:
            bridged_h, bridged_d, bridged_a = bridged_h / total, bridged_d / total, bridged_a / total
        bridged_top_side = max((('home_win', bridged_h), ('draw', bridged_d), ('away_win', bridged_a)), key=lambda item: item[1])[0]
        if bridged_top_side != 'draw':
            return final_prob, diag
        p_h, p_d, p_a = bridged_h, bridged_d, bridged_a
        final_prob = {'home_win': p_h, 'draw': p_d, 'away_win': p_a}
        top_side = bridged_top_side
        diag['signals'].append('serie_a_shallow_draw_bridge')

    diag['reason'] = 'draw_confirmation_evaluated'
    sorted_probs = sorted((p_h, p_a), reverse=True)
    runner_up = sorted_probs[0] if sorted_probs else 0.0
    top_gap = p_d - runner_up
    diag['top_gap'] = round(top_gap, 6)
    if top_gap >= 0.045:
        diag['qualified'] = True
        diag['evidence'].append('draw_prob_clear_lead')
    elif top_gap <= 0.018:
        diag['signals'].append('draw_confirmation_gap_weak')

    euro_final = None
    if isinstance(current_odds, dict):
        euro = current_odds.get('胜平负赔率') or current_odds.get('欧赔')
        if isinstance(euro, dict) and isinstance(euro.get('final'), dict):
            euro_final = euro.get('final')
    draw_odds = home_odds = away_odds = None
    if isinstance(euro_final, dict):
        draw_odds = utils._to_float(euro_final.get('draw') if 'draw' in euro_final else euro_final.get('平'))
        home_odds = utils._to_float(euro_final.get('home') if 'home' in euro_final else euro_final.get('主'))
        away_odds = utils._to_float(euro_final.get('away') if 'away' in euro_final else euro_final.get('客'))
    if draw_odds is not None and home_odds is not None and away_odds is not None:
        market_min = min(home_odds, draw_odds, away_odds)
        draw_market_gap = draw_odds - market_min
        diag['draw_market_gap'] = round(draw_market_gap, 4)
        if draw_market_gap <= 0.18:
            diag['qualified'] = True
            diag['evidence'].append('draw_market_supported')
        elif draw_market_gap >= 0.38:
            diag['signals'].append('draw_market_not_confirmed')

    ou_line = utils._to_float(over_under.get('line')) if isinstance(over_under, dict) else None
    ou_over = utils._to_float(over_under.get('over')) if isinstance(over_under, dict) else None
    ou_under = utils._to_float(over_under.get('under')) if isinstance(over_under, dict) else None
    if ou_line is not None:
        diag['ou_line'] = ou_line
    if ou_under is not None and ou_over is not None:
        ou_under_edge = ou_under - ou_over
        diag['ou_under_edge'] = round(ou_under_edge, 4)
        if ou_line is not None and ou_line <= 2.5 and ou_under > ou_over:
            diag['qualified'] = True
            diag['evidence'].append('under_supports_draw')
        elif ou_under <= ou_over and ou_line is not None and ou_line >= 2.75:
            diag['signals'].append('open_total_not_support_draw')
        if (
            ou_line is not None
            and ou_line >= 3.0
            and ou_under_edge >= 0.45
            and 'draw_market_not_confirmed' in diag['signals']
        ):
            diag['signals'].append('extreme_under_not_draw_confirmed')

    scenario_tags = match_intelligence.get('scenario_tags', []) if isinstance(match_intelligence, dict) else []
    contextual_rules = match_intelligence.get('contextual_rules', {}) if isinstance(match_intelligence, dict) else {}
    contextual_rule_flags = contextual_rules.get('flags', {}) if isinstance(contextual_rules.get('flags'), dict) else {}
    review_diag = review_outcome_diag if isinstance(review_outcome_diag, dict) else {}
    review_signals = set(str(item).strip() for item in (review_diag.get('signals') or []) if str(item).strip())
    review_motivation = review_diag.get('motivation_risk') if isinstance(review_diag.get('motivation_risk'), dict) else {}
    review_home_bias_gate = review_diag.get('home_bias_gate') if isinstance(review_diag.get('home_bias_gate'), dict) else {}
    review_evidence = set(str(item).strip() for item in (review_home_bias_gate.get('evidence') or []) if str(item).strip())
    if 'recent_form_volatility_high' in scenario_tags:
        diag['qualified'] = True
        diag['evidence'].append('double_volatility_supports_draw')
    if 'la_liga_mid_table_home_flat' in scenario_tags:
        diag['qualified'] = True
        diag['evidence'].append('la_liga_mid_table_home_flat')
    if bool(contextual_rule_flags.get('relegation_home_motivation_bonus')) or 'premier_league_relegation_home_motivation_bonus' in scenario_tags:
        diag['signals'].append('relegation_home_motivation_conflicts_draw')
    if 'review-fragile-home-favorite-correction' in review_signals:
        diag['signals'].append('fragile_home_outcome_review_present')
    if review_motivation.get('supports_upset') and str(review_motivation.get('pressure_side') or '').strip() == 'away':
        diag['signals'].append('away_pressure_review_signal')
    volatility = contextual_rules.get('volatility') if isinstance(contextual_rules, dict) else {}
    if isinstance(volatility, dict):
        diag['volatility'] = {
            'home': (volatility.get('home') or {}).get('label'),
            'away': (volatility.get('away') or {}).get('label'),
        }

    review_favored_side = str(review_motivation.get('favored_side') or '').strip()
    review_score = float(review_motivation.get('score') or 0.0) if isinstance(review_motivation, dict) else 0.0
    review_applied_shift = review_diag.get('applied_shift') if isinstance(review_diag.get('applied_shift'), dict) else {}
    away_review_shift = float(review_applied_shift.get('away_shift') or 0.0)
    review_three_layer_context = review_diag.get('three_layer_context') if isinstance(review_diag.get('three_layer_context'), dict) else {}
    review_handicap_depth_bucket = str(review_three_layer_context.get('handicap_depth_bucket') or '').strip()
    review_euro_support_bucket = str(review_three_layer_context.get('euro_support_bucket') or '').strip()
    narrow_away_bump_present = 'review-narrow-away-bump' in review_signals
    away_upset_bucket_ok = bool(
        not review_handicap_depth_bucket
        or review_handicap_depth_bucket in {'level_ball', 'level_shallow', 'level_medium', 'unknown'}
        or away_review_shift >= 0.02
        or narrow_away_bump_present
    )
    soft_draw_context_evidence = {'la_liga_mid_table_home_flat'}
    draw_support_evidence = {
        'draw_market_supported',
        'under_supports_draw',
        'double_volatility_supports_draw',
    }.union(soft_draw_context_evidence)
    home_rebound_blocking_evidence = draw_support_evidence.difference(soft_draw_context_evidence)
    soft_draw_support_evidence = {
        'under_supports_draw',
        'double_volatility_supports_draw',
    }
    extreme_under_unconfirmed_draw = bool(
        'draw_market_not_confirmed' in diag['signals']
        and 'extreme_under_not_draw_confirmed' in diag['signals']
        and 'draw_prob_clear_lead' in diag['evidence']
        and 'draw_market_supported' not in diag['evidence']
        and ou_line is not None
        and ou_line <= 3.25
        and top_gap >= 0.06
        and top_gap <= 0.12
        and p_h >= 0.32
        and (p_h - p_a) >= 0.10
    )
    deep_soft_extreme_under_rebound = bool(
        'draw_market_not_confirmed' in diag['signals']
        and 'extreme_under_not_draw_confirmed' in diag['signals']
        and 'draw_prob_clear_lead' in diag['evidence']
        and 'draw_market_supported' not in diag['evidence']
        and review_handicap_depth_bucket in {'level_deep', 'level_very_deep'}
        and review_euro_support_bucket == 'draw_soft'
        and ou_line is not None
        and (
            ou_line <= 3.25
            or (
                review_handicap_depth_bucket == 'level_very_deep'
                and not bool(review_motivation.get('supports_upset'))
                and ou_line <= 3.5
            )
        )
        and top_gap >= 0.08
        and top_gap <= 0.13
        and p_h >= 0.305
        and (p_h - p_a) >= 0.045
        and (
            not bool(review_motivation.get('supports_upset'))
            or (
                review_handicap_depth_bucket == 'level_very_deep'
                and ou_line >= 3.25
                and top_gap >= 0.12
                and review_favored_side == 'home'
                and str(review_motivation.get('pressure_side') or '').strip() == 'away'
                and review_score >= 14.0
            )
            or (
                review_handicap_depth_bucket == 'level_deep'
                and ou_line <= 3.0
                and top_gap >= 0.12
                and review_favored_side == 'home'
                and str(review_motivation.get('pressure_side') or '').strip() == 'away'
                and review_score >= 14.0
            )
        )
    )
    very_deep_extreme_under_pressure_rebound = bool(
        'draw_market_not_confirmed' in diag['signals']
        and 'extreme_under_not_draw_confirmed' in diag['signals']
        and 'away_pressure_review_signal' in diag['signals']
        and 'draw_prob_clear_lead' in diag['evidence']
        and 'double_volatility_supports_draw' in diag['evidence']
        and 'draw_market_supported' not in diag['evidence']
        and review_handicap_depth_bucket == 'level_very_deep'
        and review_euro_support_bucket == 'draw_soft'
        and ou_line is not None
        and ou_line >= 4.25
        and ou_line <= 5.0
        and ou_under_edge >= 0.44
        and top_gap >= 0.045
        and top_gap <= 0.07
        and p_h >= 0.35
        and (p_h - p_a) >= 0.12
        and bool(review_motivation.get('supports_upset'))
        and review_favored_side == 'home'
        and str(review_motivation.get('pressure_side') or '').strip() == 'away'
        and review_score >= 14.0
        and home_odds is not None
        and home_odds <= 1.5
        and away_odds is not None
        and away_odds >= 6.0
    )
    fragile_home_strong_support_rebound = bool(
        'review-fragile-home-favorite-correction' in review_signals
        and review_handicap_depth_bucket == 'level_medium'
        and review_euro_support_bucket == 'strong_support'
        and review_favored_side == 'home'
        and str(review_motivation.get('pressure_side') or '').strip() == 'away'
        and review_score >= 12.0
        and 'away_motivation_pressure' in review_evidence
        and 'handicap_strength_mismatch' not in review_evidence
        and not home_rebound_blocking_evidence.intersection(diag['evidence'])
        and 'draw_market_not_confirmed' in diag['signals']
        and 'extreme_under_not_draw_confirmed' in diag['signals']
        and 'draw_prob_clear_lead' in diag['evidence']
        and 'draw_market_supported' not in diag['evidence']
        and ou_line is not None
        and ou_line <= 3.0
        and top_gap >= 0.045
        and top_gap <= 0.065
        and p_h >= 0.33
        and p_h > p_a
        and (p_h - p_a) <= 0.06
    )
    fragile_home_unconfirmed_draw = bool(
        'review-fragile-home-favorite-correction' in review_signals
        and not fragile_home_strong_support_rebound
        and not home_rebound_blocking_evidence.intersection(diag['evidence'])
    )
    away_upset_unconfirmed_draw = bool(
        bool(review_motivation.get('supports_upset'))
        and review_favored_side == 'away'
        and review_score >= 12.0
        and not draw_support_evidence.intersection(diag['evidence'])
        and away_upset_bucket_ok
        and ('draw_market_not_confirmed' in diag['signals'] or top_gap <= 0.13)
    )
    serie_a_soft_draw_away_rescue = bool(
        away_upset_bucket_ok
        and 'review-league-serie-a-draw-to-away-relief' in review_signals
        and (
            (
                review_favored_side == 'away'
                and review_score >= 14.0
            )
            or (
                review_favored_side == 'home'
                and review_score <= 3.5
                and away_review_shift >= 0.04
            )
        )
        and 'draw_market_not_confirmed' in diag['signals']
        and set(diag['evidence']).issubset(soft_draw_support_evidence.union({'draw_prob_clear_lead'}))
        and top_gap <= 0.09
        and p_a >= 0.24
    )
    serie_a_soft_blocked_home_rebound = bool(
        'review-league-serie-a-soft-draw-away-blocked-home-top' in review_signals
        and not bool(review_motivation.get('supports_upset'))
        and review_favored_side == 'home'
        and review_score <= 3.5
        and review_handicap_depth_bucket == 'level_medium'
        and review_euro_support_bucket == 'draw_soft'
        and 'draw_market_not_confirmed' in diag['signals']
        and set(diag['evidence']).issubset(soft_draw_support_evidence)
        and ou_line is not None
        and ou_line <= 2.5
        and top_gap <= 0.04
        and p_h >= 0.35
        and (p_h - p_a) >= 0.11
        and home_odds is not None
        and home_odds <= 1.65
        and away_odds is not None
        and away_odds >= 5.0
    )
    serie_a_home_fragility_final_follow_through = bool(
        'review-league-serie-a-home-draw-guard-entry' in review_signals
        and 'review-league-serie-a-home-draw-guard-near-tie' in review_signals
        and review_favored_side == 'away'
        and review_score >= 14.0
        and away_review_shift >= 0.03
        and 'draw_market_not_confirmed' in diag['signals']
        and 'under_supports_draw' in diag['evidence']
        and top_gap <= 0.08
        and p_a >= 0.27
    )
    ligue1_follow_enabled = bool(policy.get('ligue1_draw_follow_enabled', True))
    ligue1_home_edge_final_follow_through = bool(
        ligue1_follow_enabled
        and 'review-league-ligue1-home-edge-trim' in review_signals
        and review_handicap_depth_bucket == 'level_medium'
        and review_euro_support_bucket == 'strong_support'
        and not bool(review_motivation.get('supports_upset'))
        and review_favored_side == 'home'
        and review_score <= 3.5
        and away_review_shift >= float(policy.get('ligue1_draw_follow_away_shift_min') or 0.05)
        and float(review_applied_shift.get('draw_to_away_trim') or 0.0) >= float(policy.get('ligue1_draw_follow_draw_trim_min') or 0.008)
        and 'draw_market_not_confirmed' in diag['signals']
        and 'extreme_under_not_draw_confirmed' in diag['signals']
        and top_gap <= float(policy.get('ligue1_draw_follow_top_gap_max') or 0.05)
        and p_d >= p_a
        and p_a >= float(policy.get('ligue1_draw_follow_away_prob_min') or 0.31)
        and home_odds is not None
        and home_odds <= float(policy.get('ligue1_draw_follow_home_odds_max') or 1.8)
        and draw_odds is not None
        and draw_odds >= float(policy.get('ligue1_draw_follow_draw_odds_min') or 4.0)
        and away_odds is not None
        and away_odds >= float(policy.get('ligue1_draw_follow_away_odds_min') or 4.0)
    )
    serie_a_upset_knowledge_draw_override = bool(
        'review-league-serie-a-upset-knowledge-retry' in review_signals
        and 'review-league-serie-a-draw-to-away-relief' in review_signals
        and 'draw_market_not_confirmed' in diag['signals']
        and 'under_supports_draw' in diag['evidence']
        and 'draw_market_supported' not in diag['evidence']
        and review_handicap_depth_bucket == 'level_medium'
        and review_euro_support_bucket in {'strong_support', 'draw_soft'}
        and away_review_shift >= 0.04
        and top_gap <= 0.1
        and p_a >= 0.3
        and p_h <= 0.31
        and away_odds is not None
        and away_odds >= 5.0
        and home_odds is not None
        and home_odds <= 1.7
    )
    serie_a_shallow_away_follow_through = bool(
        (
            'serie_a_shallow_draw_bridge' in diag['signals']
            or top_side == 'draw'
        )
        and review_handicap_depth_bucket == 'level_shallow'
        and 'draw_market_not_confirmed' in diag['signals']
        and 'under_supports_draw' in diag['evidence']
        and top_gap <= 0.025
        and p_a >= 0.30
        and (
            (
                'review-fragile-home-favorite-correction' in review_signals
                and away_review_shift >= 0.03
                and review_euro_support_bucket == 'draw_guarded'
            )
            or (
                review_favored_side == 'away'
                and review_score >= 8.0
                and p_a >= 0.32
                and p_h <= 0.335
                and review_euro_support_bucket in {'support', 'draw_guarded'}
            )
        )
    )
    home_rebound_unconfirmed_draw = bool(
        not review_signals.intersection({'review-fragile-home-favorite-correction', 'review-narrow-away-bump'})
        and 'draw_prob_clear_lead' in diag['evidence']
        and 'draw_market_not_confirmed' in diag['signals']
        and not home_rebound_blocking_evidence.intersection(diag['evidence'])
        and top_gap <= 0.095
        and p_h >= 0.34
        and (p_h - p_a) >= 0.09
    )
    volatility_only_home_rebound = bool(
        not bool(review_motivation.get('supports_upset'))
        and set(diag['evidence']) == {'double_volatility_supports_draw'}
        and 'draw_market_not_confirmed' in diag['signals']
        and review_handicap_depth_bucket == 'unknown'
        and review_euro_support_bucket == 'market_opposes'
        and ou_line is not None
        and ou_line >= 3.25
        and ou_under_edge >= 0.35
        and top_gap <= 0.018
        and p_h >= 0.34
        and (p_h - p_a) >= 0.05
    )
    deep_soft_home_unconfirmed_draw = bool(
        'draw_market_not_confirmed' in diag['signals']
        and 'double_volatility_supports_draw' in diag['evidence']
        and 'under_supports_draw' not in diag['evidence']
        and review_handicap_depth_bucket in {'level_deep', 'level_very_deep'}
        and review_euro_support_bucket == 'draw_soft'
        and top_gap <= 0.12
        and p_h >= 0.32
        and (p_h - p_a) >= 0.10
    )
    deep_soft_extreme_under_home_unconfirmed_draw = bool(
        'draw_market_not_confirmed' in diag['signals']
        and 'extreme_under_not_draw_confirmed' in diag['signals']
        and 'draw_prob_clear_lead' in diag['evidence']
        and 'double_volatility_supports_draw' in diag['evidence']
        and 'under_supports_draw' not in diag['evidence']
        and 'draw_market_supported' not in diag['evidence']
        and review_handicap_depth_bucket in {'level_deep', 'level_very_deep'}
        and review_euro_support_bucket == 'draw_soft'
        and top_gap >= 0.09
        and top_gap <= 0.125
        and p_h >= 0.32
        and (p_h - p_a) >= 0.07
    )
    market_opposed_home_unconfirmed_draw = bool(
        'draw_market_not_confirmed' in diag['signals']
        and 'draw_prob_clear_lead' in diag['evidence']
        and not draw_support_evidence.intersection(diag['evidence'])
        and review_euro_support_bucket == 'market_opposes'
        and top_gap >= 0.045
        and top_gap <= 0.07
        and p_h >= 0.31
        and abs(p_h - p_a) <= 0.02
    )
    near_tie_draw_away_gap_max = 0.066 if narrow_away_bump_present and away_review_shift >= 0.03 else 0.038
    near_tie_home_gap_max = 0.07 if narrow_away_bump_present and away_review_shift >= 0.03 else 0.05
    near_tie_away_promotion = bool(
        away_upset_unconfirmed_draw
        and away_review_shift >= 0.02
        and (
            'draw_market_not_confirmed' in diag['signals']
            or narrow_away_bump_present
        )
        and 'under_supports_draw' not in diag['evidence']
        and abs(p_d - p_a) <= near_tie_draw_away_gap_max
        and abs(p_d - p_h) <= near_tie_home_gap_max
    )
    narrow_away_strong_redirect = bool(
        away_upset_unconfirmed_draw
        and narrow_away_bump_present
        and away_review_shift >= 0.03
        and 'under_supports_draw' not in diag['evidence']
        and top_gap <= 0.07
    )
    if (fragile_home_strong_support_rebound or fragile_home_unconfirmed_draw or away_upset_unconfirmed_draw or home_rebound_unconfirmed_draw or volatility_only_home_rebound or deep_soft_home_unconfirmed_draw or deep_soft_extreme_under_home_unconfirmed_draw or deep_soft_extreme_under_rebound or very_deep_extreme_under_pressure_rebound or market_opposed_home_unconfirmed_draw or serie_a_soft_draw_away_rescue or serie_a_soft_blocked_home_rebound or serie_a_home_fragility_final_follow_through or ligue1_home_edge_final_follow_through or serie_a_upset_knowledge_draw_override or serie_a_shallow_away_follow_through or extreme_under_unconfirmed_draw) and diag['qualified']:
        removable_evidence = {'draw_prob_clear_lead'}
        if serie_a_soft_draw_away_rescue or serie_a_soft_blocked_home_rebound:
            removable_evidence = removable_evidence.union(soft_draw_support_evidence)
        if serie_a_home_fragility_final_follow_through or ligue1_home_edge_final_follow_through or serie_a_upset_knowledge_draw_override or serie_a_shallow_away_follow_through:
            removable_evidence = removable_evidence.union({'under_supports_draw', 'double_volatility_supports_draw'})
        if deep_soft_home_unconfirmed_draw:
            removable_evidence = removable_evidence.union({'double_volatility_supports_draw'})
        if deep_soft_extreme_under_home_unconfirmed_draw:
            removable_evidence = removable_evidence.union({'double_volatility_supports_draw'})
        if volatility_only_home_rebound:
            removable_evidence = removable_evidence.union({'double_volatility_supports_draw'})
        if home_rebound_unconfirmed_draw or fragile_home_strong_support_rebound or fragile_home_unconfirmed_draw:
            removable_evidence = removable_evidence.union(soft_draw_context_evidence)
        if set(diag['evidence']).issubset(removable_evidence):
            diag['qualified'] = False
            if fragile_home_strong_support_rebound:
                diag['signals'].append('fragile_home_strong_support_rebound_override')
            if volatility_only_home_rebound:
                diag['signals'].append('volatility_only_home_rebound_override')
            if fragile_home_unconfirmed_draw:
                diag['signals'].append('fragile_home_draw_confirmation_override')
            if away_upset_unconfirmed_draw:
                diag['signals'].append('away_upset_draw_confirmation_override')
            if home_rebound_unconfirmed_draw:
                diag['signals'].append('home_rebound_draw_confirmation_override')
            if deep_soft_home_unconfirmed_draw:
                diag['signals'].append('deep_soft_home_draw_confirmation_override')
            if deep_soft_extreme_under_home_unconfirmed_draw:
                diag['signals'].append('deep_soft_extreme_under_draw_confirmation_override')
            if deep_soft_extreme_under_rebound:
                diag['signals'].append('deep_soft_extreme_under_rebound_override')
            if very_deep_extreme_under_pressure_rebound:
                diag['signals'].append('very_deep_extreme_under_pressure_rebound_override')
            if market_opposed_home_unconfirmed_draw:
                diag['signals'].append('market_opposed_home_draw_confirmation_override')
            if serie_a_soft_draw_away_rescue:
                diag['signals'].append('serie_a_soft_draw_confirmation_override')
            if serie_a_soft_blocked_home_rebound:
                diag['signals'].append('serie_a_soft_blocked_home_draw_confirmation_override')
            if serie_a_home_fragility_final_follow_through:
                diag['signals'].append('serie_a_home_fragility_draw_confirmation_override')
            if serie_a_upset_knowledge_draw_override:
                diag['signals'].append('serie_a_upset_knowledge_draw_confirmation_override')
            if extreme_under_unconfirmed_draw:
                diag['signals'].append('extreme_under_draw_confirmation_override')

    la_liga_weak_gap_draw_retention = bool(
        'review-bias-config-floor' in review_signals
        and review_handicap_depth_bucket == 'level_medium'
        and review_euro_support_bucket == 'strong_support'
        and not bool(review_motivation.get('supports_upset'))
        and review_favored_side == 'home'
        and review_score <= 3.5
        and 'draw_confirmation_gap_weak' in diag['signals']
        and 'draw_market_not_confirmed' in diag['signals']
        and not diag['evidence']
        and ou_line is not None
        and ou_line <= 2.75
        and ou_under_edge is not None
        and ou_under_edge <= 0.3
        and top_gap <= 0.008
        and p_h >= 0.35
        and p_d >= p_h
        and str((diag.get('volatility') or {}).get('home') or '').strip() == 'low'
        and str((diag.get('volatility') or {}).get('away') or '').strip() == 'low'
    )
    if la_liga_weak_gap_draw_retention:
        la_liga_guard_top_gap_max = float(policy.get('draw_promote_ha_gap_max') or 0.0) if policy.get('league_code') == 'la_liga' else 0.0
        la_liga_guard_home_prob_min = float(policy.get('draw_promote_prob_min') or 0.0) if policy.get('league_code') == 'la_liga' else 0.0
        if (
            policy.get('league_code') == 'la_liga'
            and ((la_liga_guard_top_gap_max > 0 and top_gap > la_liga_guard_top_gap_max) or (la_liga_guard_home_prob_min > 0 and p_h < la_liga_guard_home_prob_min))
        ):
            diag['signals'].append('la_liga_weak_gap_draw_retention_suppressed')
        else:
            diag['reason'] = 'la_liga_weak_gap_draw_retained'
            diag['signals'].append('la_liga_weak_gap_draw_retention')
            return final_prob, diag

    fragile_false_draw_suppression = bool(
        policy.get('league_code') == 'la_liga'
        and policy.get('fragile_false_draw_suppression_enabled', True)
        and fragile_home_unconfirmed_draw
        and review_handicap_depth_bucket in {'level_ball', 'level_shallow', 'level_medium'}
        and 'draw_market_not_confirmed' in diag['signals']
        and not draw_support_evidence.intersection(diag['evidence'])
        and top_gap <= float(policy.get('fragile_false_draw_gap_max') or 0.015)
        and p_d >= float(policy.get('fragile_false_draw_draw_prob_min') or 0.34)
        and away_review_shift < float(policy.get('fragile_false_draw_away_shift_min') or 0.04)
    )
    if fragile_false_draw_suppression:
        diag['reason'] = 'la_liga_fragile_false_draw_suppressed'
        diag['signals'].append('la_liga_fragile_false_draw_suppression')
        return final_prob, diag

    la_liga_draw_confirmation_override = bool(
        policy.get('league_code') == 'la_liga'
        and review_handicap_depth_bucket in {'level_ball', 'level_shallow', 'level_medium'}
        and 'draw_market_not_confirmed' in diag['signals']
        and not draw_support_evidence.intersection(diag['evidence'])
        and top_gap <= (0.09 if review_handicap_depth_bucket in {'level_ball', 'level_shallow'} else 0.055)
    )
    if diag['qualified'] and la_liga_draw_confirmation_override:
        diag['qualified'] = False
        diag['signals'].append('la_liga_draw_confirmation_override')

    ligue1_draw_top_clear_runner_up = bool(
        policy.get('league_code') == 'ligue_1'
        and policy.get('ligue1_draw_top_clear_runner_up_enabled', True)
        and top_side == 'draw'
        and p_d > max(p_h, p_a)
        and top_gap >= float(policy.get('ligue1_draw_top_clear_draw_runner_gap_min') or 0.03)
        and top_gap <= float(policy.get('ligue1_draw_top_clear_draw_runner_gap_max') or 0.08)
        and runner_up >= float(policy.get('ligue1_draw_top_clear_runner_up_min') or 0.30)
        and not (
            policy.get('ligue1_draw_top_clear_skip_fragile_home', True)
            and 'fragile_home_outcome_review_present' in diag['signals']
        )
    )
    if diag['qualified'] and ligue1_draw_top_clear_runner_up:
        runner_side = 'home_win' if p_h >= p_a else 'away_win'
        runner_shift = min(
            float(policy.get('ligue1_draw_top_clear_runner_up_take') or 0.04),
            max(0.0, p_d - 0.02),
        )
        if runner_shift > 0:
            p_d -= runner_shift
            if runner_side == 'home_win':
                p_h += runner_shift
            else:
                p_a += runner_shift
            total = p_h + p_d + p_a
            if total > 0:
                p_h, p_d, p_a = p_h / total, p_d / total, p_a / total
            diag.update(
                {
                    'applied': True,
                    'reason': 'ligue1_draw_top_clear_runner_up',
                    'favored_side': runner_side,
                    'shift': round(runner_shift, 4),
                    'adjusted_probabilities': {
                        'home_win': round(p_h, 6),
                        'draw': round(p_d, 6),
                        'away_win': round(p_a, 6),
                    },
                }
            )
            diag['signals'].append('ligue1_draw_top_clear_runner_up_rewrite')
            return {'home_win': p_h, 'draw': p_d, 'away_win': p_a}, diag
    if diag['qualified']:
        diag['reason'] = 'draw_confirmation_passed'
        return final_prob, diag

    draw_excess = min(0.026, max(0.0, p_d - runner_up + 0.006))
    if policy.get('league_code') == 'la_liga' and draw_excess > 0:
        boost = 0.0
        if review_handicap_depth_bucket in {'level_ball', 'level_shallow'}:
            boost = float(policy.get('draw_confirmation_shallow_boost') or 0.0)
        elif review_handicap_depth_bucket == 'level_medium':
            boost = float(policy.get('draw_confirmation_medium_boost') or 0.0)
        if boost > 0 and la_liga_draw_confirmation_override:
            draw_excess = min(0.05, draw_excess + boost)
            diag['signals'].append('la_liga_draw_confirmation_dampen')
    if deep_soft_extreme_under_home_unconfirmed_draw and draw_excess > 0:
        draw_excess = min(0.07, draw_excess + 0.04)
        diag['signals'].append('deep_soft_extreme_under_draw_excess_boost')
    elif volatility_only_home_rebound and draw_excess > 0:
        diag['signals'].append('volatility_only_home_rebound_draw_excess_base')
    elif deep_soft_extreme_under_rebound and draw_excess > 0:
        draw_excess = min(0.07, draw_excess + 0.04)
        diag['signals'].append('deep_soft_extreme_under_rebound_draw_excess_boost')
    elif very_deep_extreme_under_pressure_rebound and draw_excess > 0:
        draw_excess = min(0.076, draw_excess + 0.046)
        diag['signals'].append('very_deep_extreme_under_pressure_draw_excess_boost')
    elif fragile_home_strong_support_rebound and draw_excess > 0:
        draw_excess = min(0.05, draw_excess + 0.016)
        diag['signals'].append('fragile_home_strong_support_draw_excess_boost')
    elif deep_soft_home_unconfirmed_draw and draw_excess > 0:
        draw_excess = min(0.072, draw_excess + 0.044)
        diag['signals'].append('deep_soft_home_draw_excess_boost')
    elif market_opposed_home_unconfirmed_draw and draw_excess > 0:
        draw_excess = min(0.052, draw_excess + 0.022)
        diag['signals'].append('market_opposed_home_draw_excess_boost')
    elif home_rebound_unconfirmed_draw and draw_excess > 0:
        draw_excess = min(0.05, draw_excess + 0.022)
        diag['signals'].append('home_rebound_draw_excess_boost')
    elif serie_a_home_fragility_final_follow_through and draw_excess > 0:
        draw_excess = min(0.04, draw_excess + 0.014)
        diag['signals'].append('serie_a_home_fragility_draw_excess_boost')
    elif serie_a_upset_knowledge_draw_override and draw_excess > 0:
        draw_excess = min(0.084, draw_excess + 0.054)
        diag['signals'].append('serie_a_upset_knowledge_draw_excess_boost')
    if 'review-fragile-home-favorite-correction' in review_signals and not fragile_home_strong_support_rebound and not serie_a_shallow_away_follow_through and draw_excess > 0:
        if not fragile_false_draw_suppression:
            draw_excess = min(0.052, draw_excess + 0.014)
            diag['signals'].append('fragile_home_draw_excess_boost')
        else:
            diag['signals'].append('fragile_home_draw_excess_suppressed')
    elif serie_a_shallow_away_follow_through and draw_excess > 0:
        draw_excess = min(0.064, draw_excess + 0.026)
        diag['signals'].append('serie_a_shallow_draw_excess_boost')
    elif away_upset_unconfirmed_draw and draw_excess > 0:
        boost = 0.012 if away_review_shift >= 0.02 else 0.01
        if near_tie_away_promotion:
            boost += 0.008
            diag['signals'].append('near_tie_away_promotion')
        if narrow_away_strong_redirect:
            boost += 0.01
            diag['signals'].append('narrow_away_strong_redirect_boost')
        draw_excess = min(0.052, draw_excess + boost)
        diag['signals'].append('away_upset_draw_excess_boost')
    elif serie_a_soft_draw_away_rescue and draw_excess > 0:
        if review_favored_side == 'home' and review_score <= 3.5 and away_review_shift >= 0.04:
            draw_excess = min(0.084, draw_excess + 0.054)
            diag['signals'].append('serie_a_soft_low_risk_draw_excess_boost')
        else:
            draw_excess = min(0.056, draw_excess + 0.016)
        diag['signals'].append('serie_a_soft_draw_excess_boost')
    if draw_excess <= 0.0:
        diag['reason'] = 'draw_confirmation_no_shift'
        return final_prob, diag
    favored_side = 'home_win' if p_h >= p_a else 'away_win'
    favored_ratio = 0.68 if favored_side == 'home_win' else 0.32
    if deep_soft_extreme_under_home_unconfirmed_draw and favored_side == 'home_win':
        favored_ratio = 0.96
        diag['signals'].append('deep_soft_extreme_under_redirect_draw_to_home')
    elif volatility_only_home_rebound and favored_side == 'home_win':
        favored_ratio = 0.88
        diag['signals'].append('volatility_only_home_rebound_redirect_draw_to_home')
    elif deep_soft_extreme_under_rebound and favored_side == 'home_win':
        favored_ratio = 0.94
        diag['signals'].append('deep_soft_extreme_under_rebound_redirect_draw_to_home')
    elif very_deep_extreme_under_pressure_rebound and favored_side == 'home_win':
        favored_ratio = 0.98
        diag['signals'].append('very_deep_extreme_under_pressure_redirect_draw_to_home')
    elif fragile_home_strong_support_rebound and favored_side == 'home_win':
        favored_ratio = 0.94
        diag['signals'].append('fragile_home_strong_support_redirect_draw_to_home')
    elif deep_soft_home_unconfirmed_draw and favored_side == 'home_win':
        favored_ratio = 0.98
        diag['signals'].append('deep_soft_redirect_draw_to_home')
    elif market_opposed_home_unconfirmed_draw and favored_side == 'home_win':
        favored_ratio = 0.92
        diag['signals'].append('market_opposed_redirect_draw_to_home')
    elif home_rebound_unconfirmed_draw and favored_side == 'home_win':
        favored_ratio = 0.9
        diag['signals'].append('home_rebound_redirect_draw_to_home')
    elif serie_a_soft_blocked_home_rebound and favored_side == 'home_win':
        favored_ratio = 0.94
        diag['signals'].append('serie_a_soft_blocked_home_redirect_draw_to_home')
    if (bool(contextual_rule_flags.get('relegation_home_motivation_bonus')) or 'premier_league_relegation_home_motivation_bonus' in scenario_tags) and favored_side == 'home_win':
        favored_ratio = max(favored_ratio, 0.78)
    if 'review-fragile-home-favorite-correction' in review_signals and not fragile_home_strong_support_rebound and not serie_a_upset_knowledge_draw_override and not serie_a_shallow_away_follow_through and not fragile_false_draw_suppression:
        favored_side = 'away_win'
        favored_ratio = 0.78
        if 'away_motivation_pressure' in review_evidence or 'handicap_strength_mismatch' in review_evidence:
            favored_ratio = 0.86
        diag['signals'].append('fragile_home_redirect_draw_to_away')
    elif away_upset_unconfirmed_draw or serie_a_soft_draw_away_rescue or serie_a_home_fragility_final_follow_through or ligue1_home_edge_final_follow_through or serie_a_shallow_away_follow_through:
        favored_side = 'away_win'
        favored_ratio = 0.72
        if away_review_shift >= 0.02 or review_score >= 15.0:
            favored_ratio = 0.8
        if near_tie_away_promotion:
            favored_ratio = max(favored_ratio, 0.94 if away_review_shift >= 0.024 else 0.9)
            diag['signals'].append('near_tie_redirect_draw_to_away')
        if narrow_away_strong_redirect:
            favored_ratio = max(favored_ratio, 0.96)
            diag['signals'].append('narrow_away_strong_redirect')
        if serie_a_soft_draw_away_rescue:
            if review_favored_side == 'home' and review_score <= 3.5 and away_review_shift >= 0.04:
                favored_ratio = max(favored_ratio, 1.0)
                diag['signals'].append('serie_a_soft_low_risk_full_redirect')
            else:
                favored_ratio = max(favored_ratio, 0.96)
            diag['signals'].append('serie_a_soft_redirect_draw_to_away')
        if serie_a_home_fragility_final_follow_through:
            favored_ratio = max(favored_ratio, 0.94)
            diag['signals'].append('serie_a_home_fragility_redirect_draw_to_away')
        if serie_a_shallow_away_follow_through:
            favored_ratio = max(favored_ratio, 1.0 if review_euro_support_bucket == 'draw_guarded' else 0.9)
            diag['signals'].append('serie_a_shallow_redirect_draw_to_away')
        if ligue1_home_edge_final_follow_through:
            favored_ratio = max(favored_ratio, 0.94)
            diag['signals'].append('ligue1_home_edge_redirect_draw_to_away')
        diag['signals'].append('away_upset_redirect_draw_to_away')
    elif serie_a_upset_knowledge_draw_override:
        favored_side = 'away_win'
        favored_ratio = 1.0
        diag['signals'].append('serie_a_upset_knowledge_redirect_draw_to_away')
    p_d -= draw_excess
    if favored_side == 'home_win':
        p_h += draw_excess * favored_ratio
        p_a += draw_excess * (1.0 - favored_ratio)
    else:
        p_a += draw_excess * favored_ratio
        p_h += draw_excess * (1.0 - favored_ratio)
    total = p_h + p_d + p_a
    if total > 0:
        p_h, p_d, p_a = p_h / total, p_d / total, p_a / total
    if (
        (home_rebound_unconfirmed_draw or fragile_home_strong_support_rebound or volatility_only_home_rebound)
        and favored_side == 'home_win'
        and p_d >= p_h
        and (p_d - p_h) <= 0.002
    ):
        home_rebound_trim = min(0.0022, (p_d - p_h) + 0.0008, max(0.0, p_d - 0.02))
        if home_rebound_trim > 0:
            p_d -= home_rebound_trim
            p_h += home_rebound_trim
            total = p_h + p_d + p_a
            if total > 0:
                p_h, p_d, p_a = p_h / total, p_d / total, p_a / total
            if fragile_home_strong_support_rebound:
                diag['signals'].append('fragile_home_strong_support_near_tie_trim')
            elif volatility_only_home_rebound:
                diag['signals'].append('volatility_only_home_rebound_near_tie_trim')
            else:
                diag['signals'].append('home_rebound_near_tie_trim')
    away_near_tie_trim_limit = (
        0.014 if serie_a_shallow_away_follow_through
        else float(policy.get('ligue1_draw_follow_near_tie_gap_max') or 0.006) if ligue1_home_edge_final_follow_through
        else 0.006 if serie_a_home_fragility_final_follow_through
        else (0.0045 if (narrow_away_strong_redirect or serie_a_soft_draw_away_rescue) else 0.0025)
    )
    if (
        favored_side == 'away_win'
        and (away_upset_unconfirmed_draw or serie_a_soft_draw_away_rescue or serie_a_home_fragility_final_follow_through or ligue1_home_edge_final_follow_through or serie_a_upset_knowledge_draw_override or serie_a_shallow_away_follow_through)
        and p_h >= p_a
        and (p_h - p_a) <= away_near_tie_trim_limit
    ):
        away_rebound_trim = min(
            0.006 if serie_a_shallow_away_follow_through else 0.0028,
            (p_h - p_a) + 0.0008,
            max(0.0, p_h - 0.02),
        )
        if away_rebound_trim > 0:
            p_h -= away_rebound_trim
            p_a += away_rebound_trim
            total = p_h + p_d + p_a
            if total > 0:
                p_h, p_d, p_a = p_h / total, p_d / total, p_a / total
            diag['signals'].append('away_upset_near_tie_trim')
            if serie_a_soft_draw_away_rescue:
                diag['signals'].append('serie_a_soft_near_tie_trim')
            if serie_a_home_fragility_final_follow_through:
                diag['signals'].append('serie_a_home_fragility_near_tie_trim')
            if ligue1_home_edge_final_follow_through:
                diag['signals'].append('ligue1_home_edge_near_tie_trim')
            if serie_a_shallow_away_follow_through:
                diag['signals'].append('serie_a_shallow_near_tie_trim')
    la_liga_shallow_redirect_to_side = bool(
        policy.get('league_code') == 'la_liga'
        and la_liga_draw_confirmation_override
        and review_handicap_depth_bucket in {'level_ball', 'level_shallow'}
        and favored_side == 'home_win'
        and p_d >= p_h
        and p_h >= p_a
        and top_gap <= 0.09
    )
    if la_liga_shallow_redirect_to_side:
        la_liga_home_trim = min(0.012, (p_d - p_h) + 0.001, max(0.0, p_d - 0.02))
        if la_liga_home_trim > 0:
            p_d -= la_liga_home_trim
            p_h += la_liga_home_trim
            total = p_h + p_d + p_a
            if total > 0:
                p_h, p_d, p_a = p_h / total, p_d / total, p_a / total
            diag['signals'].append('la_liga_shallow_redirect_draw_to_home')
    if (
        serie_a_soft_draw_away_rescue
        and review_favored_side == 'home'
        and review_score <= 3.5
        and away_review_shift >= 0.04
        and favored_side == 'away_win'
        and p_h >= p_a
        and (p_h - p_a) <= 0.007
    ):
        serie_a_soft_final_trim = min(0.0038, (p_h - p_a) + 0.0006, max(0.0, p_h - 0.02))
        if serie_a_soft_final_trim > 0:
            p_h -= serie_a_soft_final_trim
            p_a += serie_a_soft_final_trim
            total = p_h + p_d + p_a
            if total > 0:
                p_h, p_d, p_a = p_h / total, p_d / total, p_a / total
            diag['signals'].append('serie_a_soft_final_margin_trim')
    if (
        serie_a_home_fragility_final_follow_through
        and favored_side == 'away_win'
        and p_h >= p_a
        and (p_h - p_a) <= 0.02
    ):
        serie_a_home_fragility_final_trim = min(0.0106, ((p_h - p_a) * 0.5) + 0.0009, max(0.0, p_h - 0.02))
        if serie_a_home_fragility_final_trim > 0:
            p_h -= serie_a_home_fragility_final_trim
            p_a += serie_a_home_fragility_final_trim
            total = p_h + p_d + p_a
            if total > 0:
                p_h, p_d, p_a = p_h / total, p_d / total, p_a / total
            diag['signals'].append('serie_a_home_fragility_final_trim')
    if (
        ligue1_home_edge_final_follow_through
        and favored_side == 'away_win'
        and p_h >= p_a
        and (p_h - p_a) <= float(policy.get('ligue1_draw_follow_final_trim_gap_max') or 0.02)
    ):
        ligue1_home_edge_final_trim = min(0.0106, ((p_h - p_a) * 0.5) + 0.0009, max(0.0, p_h - 0.02))
        if ligue1_home_edge_final_trim > 0:
            p_h -= ligue1_home_edge_final_trim
            p_a += ligue1_home_edge_final_trim
            total = p_h + p_d + p_a
            if total > 0:
                p_h, p_d, p_a = p_h / total, p_d / total, p_a / total
            diag['signals'].append('ligue1_home_edge_final_trim')
    diag.update(
        {
            'applied': True,
            'reason': 'draw_confirmation_failed_shifted',
            'shift': round(draw_excess, 4),
            'favored_side': favored_side,
            'adjusted_probabilities': {
                'home_win': round(p_h, 6),
                'draw': round(p_d, 6),
                'away_win': round(p_a, 6),
            },
        }
    )
    return {'home_win': p_h, 'draw': p_d, 'away_win': p_a}, diag

