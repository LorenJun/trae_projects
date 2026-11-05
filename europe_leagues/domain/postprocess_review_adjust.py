"""复盘结果调整主链：胜平负偏置平移、平局偏置探测器。"""

from __future__ import annotations
import math
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from domain.draw_risk import assess_draw_risk
from domain.odds import (
    classify_handicap_depth_bucket,
    normalize_handicap_quarter_bucket,
    format_handicap_bucket_label,
)
from domain.market_review import build_market_review_snapshot
from domain.review_bias import ReviewBiasService
from domain.review_learning import PredictionReviewLearningService
from domain.league_strategies import LeagueStrategyRegistry
from domain.league_strategies.types import (
    OutcomeAdjustmentContext,
    OutcomeAdjustmentPlanResult,
    ScoreRerankContext,
    ScoreRerankResult,
)


class _ReviewAdjustMixin:

    @staticmethod
    def _outcome_shift_value(block: Optional[Dict[str, Any]], key: str) -> float:
        if not isinstance(block, dict):
            return 0.0
        try:
            return max(0.0, float(block.get(key) or 0.0))
        except Exception:
            return 0.0

    @staticmethod
    def _review_wilson_lower(successes: int, sample_count: int, z: float = 1.96) -> float:
        if sample_count <= 0:
            return 0.0
        observed = max(0.0, min(1.0, float(successes) / float(sample_count)))
        z2 = z * z
        denominator = 1.0 + z2 / sample_count
        centre = observed + z2 / (2.0 * sample_count)
        margin = z * math.sqrt(
            (observed * (1.0 - observed) + z2 / (4.0 * sample_count)) / sample_count
        )
        return max(0.0, (centre - margin) / denominator)

    def apply_review_outcome_adjustment(
        self,
        *,
        final_probabilities: Dict[str, float],
        league_code: Optional[str],
        strength_diff: Any,
        asian_handicap: Optional[Dict[str, Any]],
        current_odds: Optional[Dict[str, Any]],
        review_learning: Optional[Dict[str, Any]],
        match_intelligence: Optional[Dict[str, Any]] = None,
        upset_potential: Optional[Dict[str, Any]] = None,
        strategy_policy: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, float], Dict[str, Any]]:
        probabilities = self._normalize_prob_triplet(final_probabilities or {})
        ranked = sorted(probabilities.items(), key=lambda item: item[1], reverse=True)
        top_key = ranked[0][0] if ranked else 'draw'
        label_map = {'home_win': '主胜', 'draw': '平局', 'away_win': '客胜'}
        predicted_outcome_label = label_map.get(top_key, '平局')
        odds_payload = dict(current_odds or {})
        if isinstance(asian_handicap, dict) and '亚值' not in odds_payload:
            odds_payload['亚值'] = asian_handicap
        context = self.build_three_layer_runtime_context(
            predicted_outcome_label=predicted_outcome_label,
            strength_diff=strength_diff,
            current_odds=odds_payload,
            review_learning=review_learning,
        )
        euro_final = {}
        if isinstance(odds_payload, dict):
            euro_block = odds_payload.get('欧赔') or odds_payload.get('胜平负赔率')
            if isinstance(euro_block, dict) and isinstance(euro_block.get('final'), dict):
                euro_final = euro_block.get('final') or {}
        home_price = self._safe_float(euro_final.get('home') if 'home' in euro_final else euro_final.get('主')) if isinstance(euro_final, dict) else None
        draw_price = self._safe_float(euro_final.get('draw') if 'draw' in euro_final else euro_final.get('平')) if isinstance(euro_final, dict) else None
        away_price = self._safe_float(euro_final.get('away') if 'away' in euro_final else euro_final.get('客')) if isinstance(euro_final, dict) else None
        learning = review_learning if isinstance(review_learning, dict) else {}
        league_review = learning.get('league_review') if isinstance(learning.get('league_review'), dict) else {}
        stratified_review = learning.get('outcome_stratified_review') if isinstance(learning.get('outcome_stratified_review'), dict) else {}
        three_layer_review = learning.get('three_layer_outcome_review') if isinstance(learning.get('three_layer_outcome_review'), dict) else {}
        market_movement_review = learning.get('market_movement_outcome_review') if isinstance(learning.get('market_movement_outcome_review'), dict) else {}
        matched_stratified = stratified_review.get(context.get('stratified_key')) if isinstance(stratified_review.get(context.get('stratified_key')), dict) else {}
        matched_three_layer = three_layer_review.get(context.get('three_layer_key')) if isinstance(three_layer_review.get(context.get('three_layer_key')), dict) else {}
        winner_key_map = {'home_win': 'home', 'draw': 'draw', 'away_win': 'away'}
        current_market_review = build_market_review_snapshot({'market_snapshot': odds_payload})
        current_market_key = ''
        matched_market_movement = {}
        if current_market_review.get('available'):
            euro_direction = str(((current_market_review.get('euro') or {}).get('direction')) or 'unknown').strip() or 'unknown'
            asian_direction = str(((current_market_review.get('asian') or {}).get('direction')) or 'unknown').strip() or 'unknown'
            handicap_move = str(((current_market_review.get('asian') or {}).get('handicap_move')) or 'unknown').strip() or 'unknown'
            alignment = str(current_market_review.get('alignment') or 'unknown').strip() or 'unknown'
            current_market_key = f"{winner_key_map.get(top_key, 'draw')}:{euro_direction}:{asian_direction}:{handicap_move}:{alignment}"
            matched_market_movement = (
                market_movement_review.get(current_market_key)
                if isinstance(market_movement_review.get(current_market_key), dict)
                else {}
            )
        outcome_bias = self.review_bias.section('outcome', league_code)
        context_floors = outcome_bias.get('context_floors') if isinstance(outcome_bias.get('context_floors'), dict) else {}
        league_tag_bias = outcome_bias.get('league_tag_bias') if isinstance(outcome_bias.get('league_tag_bias'), dict) else {}
        scenario_shifts = outcome_bias.get('scenario_shifts') if isinstance(outcome_bias.get('scenario_shifts'), dict) else {}
        signals: List[str] = []
        draw_shift = 0.0
        away_shift = 0.0
        home_shift = 0.0
        policy = strategy_policy if isinstance(strategy_policy, dict) else {}
        top_prob = float(probabilities.get(top_key) or 0.0)
        runner_up = float(sorted((value for key, value in probabilities.items() if key != top_key), reverse=True)[0] if len(probabilities) > 1 else 0.0)
        top_lead = top_prob - runner_up
        home_bias_gate = {'qualified': False, 'evidence': []}
        league_tags_text = ' '.join(str(item) for item in (league_review.get('league_tags') or []))
        home_bias_cfg = league_tag_bias.get('home_bias') if isinstance(league_tag_bias.get('home_bias'), dict) else {}
        draw_bias_cfg = league_tag_bias.get('draw_bias') if isinstance(league_tag_bias.get('draw_bias'), dict) else {}
        away_upset_bias_cfg = league_tag_bias.get('away_upset_bias') if isinstance(league_tag_bias.get('away_upset_bias'), dict) else {}
        if top_key == 'home_win' and '主胜偏置' in league_tags_text:
            if top_lead < 0.14:
                home_bias_gate['evidence'].append('limited_probability_edge')
            if context.get('strength_diff') is None or abs(float(context.get('strength_diff') or 0.0)) < 14:
                home_bias_gate['evidence'].append('limited_strength_gap')
            if context.get('handicap_depth_bucket') in {'level_ball', 'level_shallow'}:
                home_bias_gate['evidence'].append('shallow_market')
            if top_lead >= 0.18:
                home_bias_gate['qualified'] = True
            if home_bias_gate['qualified']:
                draw_shift = max(draw_shift, self._outcome_shift_value(home_bias_cfg, 'draw_shift'))
                away_shift = max(away_shift, self._outcome_shift_value(home_bias_cfg, 'upset_shift'))
                signals.append('review-home-bias-correction')
        if '平局防守不足' in league_tags_text and top_key in {'home_win', 'away_win'}:
            draw_shift = max(draw_shift, self._outcome_shift_value(draw_bias_cfg, 'draw_shift'))
            signals.append('review-draw-gap-correction')
        la_liga_draw_bias_dampen = float(policy.get('draw_bias_dampen') or 0.0) if league_code == 'la_liga' else 0.0
        if la_liga_draw_bias_dampen > 0 and top_key in {'home_win', 'away_win'} and draw_shift > 0:
            draw_shift = max(0.0, draw_shift - la_liga_draw_bias_dampen)
            signals.append('review-league-la-liga-draw-bias-dampen')
        if '客胜冷门敏感度不足' in league_tags_text and top_key == 'home_win':
            away_shift = max(away_shift, self._outcome_shift_value(away_upset_bias_cfg, 'upset_shift'))
            signals.append('review-away-upset-correction')
        if matched_stratified:
            draw_shift = max(draw_shift, float(matched_stratified.get('recommended_draw_shift') or 0.0))
            if top_key == 'home_win':
                away_shift = max(away_shift, float(matched_stratified.get('recommended_upset_shift') or 0.0))
            elif top_key == 'away_win':
                home_shift = max(home_shift, float(matched_stratified.get('recommended_upset_shift') or 0.0))
            if float(matched_stratified.get('recommended_draw_shift') or 0.0) > 0 or float(matched_stratified.get('recommended_upset_shift') or 0.0) > 0:
                signals.append('review-stratified-handicap-strength-correction')
        if matched_three_layer:
            draw_shift = max(draw_shift, float(matched_three_layer.get('recommended_draw_shift') or 0.0))
            if top_key == 'home_win':
                away_shift = max(away_shift, float(matched_three_layer.get('recommended_upset_shift') or 0.0))
            elif top_key == 'away_win':
                home_shift = max(home_shift, float(matched_three_layer.get('recommended_upset_shift') or 0.0))
        movement_sample_count = int(matched_market_movement.get('sample_count') or 0) if matched_market_movement else 0
        movement_posterior = matched_market_movement.get('posterior_rates') if isinstance(matched_market_movement.get('posterior_rates'), dict) else {}
        movement_wilson = matched_market_movement.get('wilson_lower_bounds') if isinstance(matched_market_movement.get('wilson_lower_bounds'), dict) else {}
        movement_miss_rate = float(
            movement_posterior.get('miss_rate')
            if movement_posterior.get('miss_rate') is not None
            else matched_market_movement.get('miss_rate') or 0.0
        ) if matched_market_movement else 0.0
        movement_miss_wilson = float(
            movement_wilson.get('miss_rate')
            if movement_wilson.get('miss_rate') is not None
            else self._review_wilson_lower(
                int(matched_market_movement.get('miss_count') or round(movement_miss_rate * movement_sample_count)),
                movement_sample_count,
            )
        ) if matched_market_movement else 0.0
        market_movement_qualified = bool(
            matched_market_movement
            and movement_sample_count >= 5
            and movement_miss_rate >= 0.45
            and matched_market_movement.get('allow_probability_adjustment', True)
        )
        market_movement_flip_qualified = bool(
            matched_market_movement
            and movement_sample_count >= 8
            and movement_miss_wilson >= 0.45
            and matched_market_movement.get('allow_direction_flip', True)
        )
        if market_movement_qualified:
            draw_shift = max(draw_shift, float(matched_market_movement.get('recommended_draw_shift') or 0.0))
            if top_key == 'home_win':
                away_shift = max(away_shift, float(matched_market_movement.get('recommended_upset_shift') or 0.0))
            elif top_key == 'away_win':
                home_shift = max(home_shift, float(matched_market_movement.get('recommended_upset_shift') or 0.0))
            if (
                float(matched_market_movement.get('recommended_draw_shift') or 0.0) > 0
                or float(matched_market_movement.get('recommended_upset_shift') or 0.0) > 0
            ):
                signals.append('review-market-movement-correction')
        matched_floor = context_floors.get(context.get('stratified_key')) if isinstance(context_floors.get(context.get('stratified_key')), dict) else {}
        matched_three_layer_floor = context_floors.get(context.get('three_layer_key')) if isinstance(context_floors.get(context.get('three_layer_key')), dict) else {}
        for floor in (matched_floor, matched_three_layer_floor):
            if not floor:
                continue
            draw_shift = max(draw_shift, float(floor.get('draw_shift') or 0.0))
            if top_key == 'home_win':
                away_shift = max(away_shift, float(floor.get('upset_shift') or 0.0))
            elif top_key == 'away_win':
                home_shift = max(home_shift, float(floor.get('upset_shift') or 0.0))
            if float(floor.get('draw_shift') or 0.0) > 0 or float(floor.get('upset_shift') or 0.0) > 0:
                signals.append('review-bias-config-floor')
        scenario_name = context.get('scenario_name')
        if scenario_name:
            signals.append(f"review-scenario-{scenario_name}")
        heuristic_applied = False
        scenario_cfg = scenario_shifts.get(scenario_name) if isinstance(scenario_shifts.get(scenario_name), dict) else {}
        if scenario_name == 'strong_home_shallow_line' and top_key == 'home_win':
            draw_shift = max(draw_shift, self._outcome_shift_value(scenario_cfg, 'draw_shift'))
            away_shift = max(away_shift, self._outcome_shift_value(scenario_cfg, 'upset_shift'))
            heuristic_applied = not bool(matched_three_layer)
        elif scenario_name == 'away_shallow_market_doubt' and top_key == 'away_win':
            draw_shift = max(draw_shift, self._outcome_shift_value(scenario_cfg, 'draw_shift'))
            home_shift = max(home_shift, self._outcome_shift_value(scenario_cfg, 'home_shift'))
            heuristic_applied = not bool(matched_three_layer)
        elif scenario_name == 'balanced_draw_guard' and top_key in {'home_win', 'away_win'}:
            draw_shift = max(draw_shift, self._outcome_shift_value(scenario_cfg, 'draw_shift'))
            heuristic_applied = not bool(matched_three_layer)
        if heuristic_applied:
            signals.append('review-three-layer-heuristic')

        motivation_risk = self.review_bias.extract_motivation_risk(
            upset_potential=upset_potential,
            match_intelligence=match_intelligence,
        )
        motivation_bias_cfg = outcome_bias.get('motivation_risk') if isinstance(outcome_bias.get('motivation_risk'), dict) else {}
        risk_score = 0.0
        supports_upset = False
        pressure_side = ''
        favored_side = ''
        if motivation_bias_cfg.get('enabled', True) and isinstance(motivation_risk, dict) and motivation_risk.get('available'):
            risk_score = float(motivation_risk.get('score') or 0.0)
            supports_upset = bool(motivation_risk.get('supports_upset'))
            pressure_side = str(motivation_risk.get('pressure_side') or '').strip()
            favored_side = str(motivation_risk.get('favored_side') or '').strip()
            min_score = float(motivation_bias_cfg.get('min_score') or 8.0)
            side_key_map = {'home': 'home_win', 'away': 'away_win'}
            if supports_upset and risk_score >= min_score and side_key_map.get(favored_side) == top_key:
                draw_shift = max(
                    draw_shift,
                    min(
                        float(motivation_bias_cfg.get('max_draw_shift') or 0.02),
                        float(motivation_bias_cfg.get('base_draw_shift') or 0.006) + risk_score * 0.0005,
                    ),
                )
                side_shift = min(
                    float(motivation_bias_cfg.get('max_side_shift') or 0.024),
                    float(motivation_bias_cfg.get('base_side_shift') or 0.008) + risk_score * 0.0008,
                )
                if pressure_side == 'away':
                    away_shift = max(away_shift, side_shift)
                elif pressure_side == 'home':
                    home_shift = max(home_shift, side_shift)
                signals.append('review-motivation-risk-correction')
        fragile_home_cfg = outcome_bias.get('fragile_home_favorite') if isinstance(outcome_bias.get('fragile_home_favorite'), dict) else {}
        handicap_mismatch = upset_potential.get('handicap_strength_mismatch') if isinstance(upset_potential, dict) and isinstance(upset_potential.get('handicap_strength_mismatch'), dict) else {}
        if fragile_home_cfg.get('enabled', True) and top_key == 'home_win':
            evidence: List[str] = []
            lead_max = float(fragile_home_cfg.get('lead_max') or 0.12)
            euro_support_buckets = {
                str(item).strip()
                for item in (fragile_home_cfg.get('euro_support_buckets') or [])
                if str(item).strip()
            }
            if top_lead <= lead_max:
                evidence.append('limited_probability_edge')
            if context.get('handicap_depth_bucket') in {'level_ball', 'level_shallow'}:
                evidence.append('shallow_market')
            if str(context.get('euro_support_bucket') or '').strip() in euro_support_buckets:
                evidence.append('fragile_euro_support')
            if supports_upset and pressure_side == 'away' and risk_score >= float(motivation_bias_cfg.get('min_score') or 8.0):
                evidence.append('away_motivation_pressure')
            elif (
                league_code == 'serie_a'
                and supports_upset
                and favored_side == 'away'
                and pressure_side == 'home'
                and risk_score >= max(12.0, float(motivation_bias_cfg.get('min_score') or 8.0))
                and top_prob <= 0.4
                and top_lead <= 0.07
                and context.get('handicap_depth_bucket') in {'level_ball', 'level_shallow'}
                and str(context.get('euro_support_bucket') or '').strip() in {'soft_support', 'fragile_support', 'market_opposes', 'unknown'}
            ):
                evidence.append('away_motivation_pressure')
            if handicap_mismatch.get('mismatch_detected'):
                evidence.append('handicap_strength_mismatch')
            if runner_up >= max(0.24, top_prob - 0.06):
                evidence.append('runner_up_close')
            pressure_evidence = {'away_motivation_pressure', 'handicap_strength_mismatch', 'runner_up_close'}
            if len(evidence) >= int(fragile_home_cfg.get('min_evidence') or 2) and any(item in pressure_evidence for item in evidence):
                base_draw_shift = float(fragile_home_cfg.get('draw_shift') or 0.012)
                base_away_shift = float(fragile_home_cfg.get('upset_shift') or 0.022)
                strong_away_shift = float(fragile_home_cfg.get('strong_away_shift') or base_away_shift)
                draw_shift = max(draw_shift, float(fragile_home_cfg.get('draw_shift_floor') or 0.008), base_draw_shift)
                away_shift = max(away_shift, base_away_shift)
                if 'away_motivation_pressure' in evidence:
                    away_shift = max(away_shift, strong_away_shift, away_shift + float(fragile_home_cfg.get('motivation_bonus') or 0.0))
                if 'handicap_strength_mismatch' in evidence:
                    away_shift = max(away_shift, away_shift + float(fragile_home_cfg.get('mismatch_bonus') or 0.0))
                max_draw_ratio = float(fragile_home_cfg.get('max_draw_ratio_vs_away') or 0.58)
                if away_shift > 0 and draw_shift > away_shift * max_draw_ratio:
                    draw_shift = away_shift * max_draw_ratio
                signals.append('review-fragile-home-favorite-correction')
                home_bias_gate['qualified'] = True
                for item in evidence:
                    if item not in home_bias_gate['evidence']:
                        home_bias_gate['evidence'].append(item)
        # 对称版：脆弱客队热门。预测客胜(top=away_win)但实力-盘口错配指向主队(弱队)不败/平局
        # 时，把概率从客胜平移到平局/主胜——让冷门预警方向进入最终胜平负权重。
        fragile_away_cfg = outcome_bias.get('fragile_away_favorite') if isinstance(outcome_bias.get('fragile_away_favorite'), dict) else {}
        if fragile_away_cfg.get('enabled', True) and top_key == 'away_win':
            away_fav_evidence: List[str] = []
            away_lead_max = float(fragile_away_cfg.get('lead_max') or 0.12)
            away_euro_support_buckets = {
                str(item).strip()
                for item in (fragile_away_cfg.get('euro_support_buckets') or [])
                if str(item).strip()
            }
            mismatch_points_home = (
                bool(handicap_mismatch.get('mismatch_detected'))
                and str(handicap_mismatch.get('weak_side') or '').strip() == 'home'
            )
            if top_lead <= away_lead_max:
                away_fav_evidence.append('limited_probability_edge')
            if context.get('handicap_depth_bucket') in {'level_ball', 'level_shallow'}:
                away_fav_evidence.append('shallow_market')
            if str(context.get('euro_support_bucket') or '').strip() in away_euro_support_buckets:
                away_fav_evidence.append('fragile_euro_support')
            if supports_upset and pressure_side == 'home' and risk_score >= float(motivation_bias_cfg.get('min_score') or 8.0):
                away_fav_evidence.append('home_motivation_pressure')
            if mismatch_points_home:
                away_fav_evidence.append('handicap_strength_mismatch')
            if runner_up >= max(0.24, top_prob - 0.06):
                away_fav_evidence.append('runner_up_close')
            # 方向触发集只含"错配指向主队/主队动机承压"这类真正的方向信号；
            # runner_up_close/limited_probability_edge 仅作辅助上下文，不单独触发，
            # 避免纯接近盘（无冷门方向）被误修正。
            away_pressure_evidence = {'home_motivation_pressure', 'handicap_strength_mismatch'}
            if len(away_fav_evidence) >= int(fragile_away_cfg.get('min_evidence') or 2) and any(item in away_pressure_evidence for item in away_fav_evidence):
                base_draw_shift = float(fragile_away_cfg.get('draw_shift') or 0.012)
                base_home_shift = float(fragile_away_cfg.get('home_shift') or 0.022)
                strong_home_shift = float(fragile_away_cfg.get('strong_home_shift') or base_home_shift)
                draw_shift = max(draw_shift, float(fragile_away_cfg.get('draw_shift_floor') or 0.008), base_draw_shift)
                home_shift = max(home_shift, base_home_shift)
                if 'home_motivation_pressure' in away_fav_evidence:
                    home_shift = max(home_shift, strong_home_shift, home_shift + float(fragile_away_cfg.get('motivation_bonus') or 0.0))
                if 'handicap_strength_mismatch' in away_fav_evidence:
                    home_shift = max(home_shift, home_shift + float(fragile_away_cfg.get('mismatch_bonus') or 0.0))
                max_draw_ratio_home = float(fragile_away_cfg.get('max_draw_ratio_vs_home') or 0.58)
                if home_shift > 0 and draw_shift > home_shift * max_draw_ratio_home:
                    draw_shift = home_shift * max_draw_ratio_home
                signals.append('review-fragile-away-favorite-correction')
        narrow_away_cfg = fragile_home_cfg.get('narrow_away_bump') if isinstance(fragile_home_cfg.get('narrow_away_bump'), dict) else {}
        target_buckets = {str(item).strip() for item in (narrow_away_cfg.get('target_buckets') or []) if str(item).strip()}
        blocked_euro_support = {
            str(item).strip() for item in (narrow_away_cfg.get('blocked_euro_support_buckets') or []) if str(item).strip()
        }
        blocked_scenarios = {str(item).strip() for item in (narrow_away_cfg.get('blocked_scenarios') or []) if str(item).strip()}
        narrow_bucket_hit = context.get('stratified_key') in target_buckets if target_buckets else False
        narrow_support_ok = bool(top_key == 'home_win' and supports_upset and favored_side == 'away')
        narrow_market_blocked = str(context.get('euro_support_bucket') or '').strip() in blocked_euro_support
        narrow_scenario_blocked = str(context.get('scenario_name') or '').strip() in blocked_scenarios
        if (
            narrow_away_cfg.get('enabled', True)
            and narrow_bucket_hit
            and narrow_support_ok
            and away_shift >= float(narrow_away_cfg.get('min_away_shift') or 0.02)
            and not narrow_market_blocked
            and not narrow_scenario_blocked
        ):
            away_shift = min(
                float(narrow_away_cfg.get('max_away_shift') or 0.034),
                away_shift + float(narrow_away_cfg.get('bump') or 0.005),
            )
            signals.append('review-narrow-away-bump')
            if away_shift > 0 and draw_shift > away_shift * float(fragile_home_cfg.get('max_draw_ratio_vs_away') or 0.58):
                draw_shift = away_shift * float(fragile_home_cfg.get('max_draw_ratio_vs_away') or 0.58)

        if (
            league_code == 'premier_league'
            and top_key == 'home_win'
            and context.get('handicap_depth_bucket') == 'level_ball'
            and 'review-fragile-home-favorite-correction' in signals
        ):
            conflict_cap_applied = False
            if 'review-motivation-risk-correction' in signals and away_shift > 0:
                away_shift = min(away_shift, 0.02)
                conflict_cap_applied = True
            if 'review-narrow-away-bump' in signals and away_shift > 0:
                away_shift = min(away_shift, 0.022)
                conflict_cap_applied = True
            if conflict_cap_applied:
                draw_cap_base = max(0.012, away_shift * 0.72)
                if draw_shift > draw_cap_base:
                    draw_shift = draw_cap_base
                signals.append('review-premier-level-ball-conflict-cap')

        premier_home_draw_relief = outcome_bias.get('home_draw_relief') if isinstance(outcome_bias.get('home_draw_relief'), dict) else {}
        premier_follow_through_cfg = (
            premier_home_draw_relief.get('follow_through')
            if isinstance(premier_home_draw_relief.get('follow_through'), dict)
            else {}
        )
        model_draw_attribution = match_intelligence.get('model_draw_attribution') if isinstance(match_intelligence, dict) and isinstance(match_intelligence.get('model_draw_attribution'), dict) else {}
        ou_market_signal = self.extract_over_under_market_signal(current_odds) if isinstance(current_odds, dict) else {'available': False}
        ou_signal_names = {
            str(item).strip()
            for item in (ou_market_signal.get('signals') or [])
            if str(item).strip()
        }
        goal_pressure = str(ou_market_signal.get('goal_pressure') or '').strip()
        strategy = self.strategy_registry.get(league_code)
        runtime_context = {
            'top_prob': top_prob,
            'top_lead': top_lead,
            'supports_upset': supports_upset,
            'pressure_side': pressure_side,
            'favored_side': favored_side,
            'risk_score': risk_score,
            'motivation_min_score': float(motivation_bias_cfg.get('min_score') or 8.0),
            'handicap_depth_bucket': context.get('handicap_depth_bucket'),
            'euro_support_bucket': context.get('euro_support_bucket'),
            'scenario_name': context.get('scenario_name'),
            'premier_home_draw_relief': dict(premier_home_draw_relief or {}),
            'strength_gap_bucket': context.get('strength_gap_bucket'),
            'stratified_key': context.get('stratified_key'),
            'goal_pressure': goal_pressure,
            'ou_signal_names': sorted(ou_signal_names),
            'model_draw_attribution': dict(model_draw_attribution or {}),
            'current_market_review': dict(current_market_review or {}),
            'home_bias_qualified': bool(home_bias_gate.get('qualified')),
            'home_price': home_price,
            'draw_price': draw_price,
            'away_price': away_price,
        }

        def outcome_plan_fallback(_ctx: OutcomeAdjustmentContext) -> OutcomeAdjustmentPlanResult:
            return OutcomeAdjustmentPlanResult(
                plan={
                    'draw_shift': draw_shift,
                    'away_shift': away_shift,
                    'home_shift': home_shift,
                },
                diag={
                    'owner': 'shared',
                    'phase': 'fallback',
                    'signals': list(signals),
                },
            )

        outcome_plan_context = OutcomeAdjustmentContext(
            league_code=str(league_code or '').strip(),
            probabilities=dict(probabilities),
            top_key=top_key,
            strength_diff=strength_diff,
            current_odds=current_odds,
            asian_handicap=asian_handicap,
            review_learning=review_learning,
            match_intelligence=match_intelligence,
            upset_potential=upset_potential,
            runtime_context=runtime_context,
            strategy_policy=policy,
            call_reason='primary',
        )
        outcome_plan = strategy.build_outcome_adjustment_plan(outcome_plan_context, fallback=outcome_plan_fallback)
        plan = outcome_plan.plan if isinstance(outcome_plan, OutcomeAdjustmentPlanResult) else {}
        draw_shift = float(plan.get('draw_shift') or 0.0)
        away_shift = float(plan.get('away_shift') or 0.0)
        home_shift = float(plan.get('home_shift') or 0.0)
        la_liga_strategy_owned = bool(plan.get('la_liga_strategy_owned'))
        if isinstance(outcome_plan, OutcomeAdjustmentPlanResult) and isinstance(outcome_plan.diag, dict):
            signals = list(dict.fromkeys(outcome_plan.diag.get('signals') or signals))

        ligue_home_away_relief = outcome_bias.get('home_away_relief') if isinstance(outcome_bias.get('home_away_relief'), dict) else {}
        ligue_relief_home_prob_max = float(
            policy.get('ligue1_home_away_relief_home_prob_max')
            if league_code == 'ligue_1' and policy.get('ligue1_home_away_relief_home_prob_max') is not None
            else (ligue_home_away_relief.get('home_prob_max') or 0.41)
        )
        ligue_relief_draw_prob_min = float(
            policy.get('ligue1_home_away_relief_draw_prob_min')
            if league_code == 'ligue_1' and policy.get('ligue1_home_away_relief_draw_prob_min') is not None
            else (ligue_home_away_relief.get('draw_prob_min') or 0.32)
        )
        ligue_relief_away_prob_min = float(
            policy.get('ligue1_home_away_relief_away_prob_min')
            if league_code == 'ligue_1' and policy.get('ligue1_home_away_relief_away_prob_min') is not None
            else (ligue_home_away_relief.get('away_prob_min') or 0.24)
        )
        ligue_relief_lead_max = float(
            policy.get('ligue1_home_away_relief_lead_max')
            if league_code == 'ligue_1' and policy.get('ligue1_home_away_relief_lead_max') is not None
            else (ligue_home_away_relief.get('lead_max') or 0.08)
        )
        ligue_balanced_home_case = bool(
            top_key == 'home_win'
            and league_code == 'ligue_1'
            and float(probabilities.get('home_win', 0.0)) <= ligue_relief_home_prob_max
            and float(probabilities.get('draw', 0.0)) >= ligue_relief_draw_prob_min
            and float(probabilities.get('away_win', 0.0)) >= ligue_relief_away_prob_min
            and top_lead <= ligue_relief_lead_max
            and context.get('handicap_depth_bucket') in {
                str(item).strip() for item in (ligue_home_away_relief.get('allowed_buckets') or []) if str(item).strip()
            }
            and (
                'review-away-upset-correction' in signals
                or 'review-fragile-home-favorite-correction' in signals
                or context.get('stratified_key') == 'home:level_medium'
            )
        )
        if ligue_home_away_relief.get('enabled', True) and ligue_balanced_home_case:
            away_shift = max(away_shift, float(ligue_home_away_relief.get('away_shift') or 0.021), away_shift)
            draw_shift = max(draw_shift, float(ligue_home_away_relief.get('draw_shift_floor') or 0.012), draw_shift)
            max_draw_ratio = float(ligue_home_away_relief.get('max_draw_ratio_vs_away') or 0.72)
            if away_shift > 0 and draw_shift > away_shift * max_draw_ratio:
                draw_shift = away_shift * max_draw_ratio
            signals.append('review-league-ligue1-home-away-relief')

        draw_to_away_relief = 0.0
        draw_to_away_trim = 0.0
        near_tie_trim_cfg = narrow_away_cfg.get('near_tie_draw_trim') if isinstance(narrow_away_cfg.get('near_tie_draw_trim'), dict) else {}
        serie_a_home_draw_guard_relief = outcome_bias.get('home_draw_guard_relief') if isinstance(outcome_bias.get('home_draw_guard_relief'), dict) else {}
        projected_home_guard_probabilities = dict(probabilities)
        if top_key == 'home_win' and league_code == 'serie_a' and (draw_shift > 0 or away_shift > 0):
            projected_home_guard_probabilities = self._shift_from_side_to_targets(
                probabilities,
                from_key='home_win',
                draw_shift=draw_shift,
                away_shift=away_shift,
            )
        projected_home_guard_ranked = sorted(projected_home_guard_probabilities.items(), key=lambda item: item[1], reverse=True)
        projected_home_guard_top_key = projected_home_guard_ranked[0][0] if projected_home_guard_ranked else ''
        projected_home_guard_runner_up = float(projected_home_guard_ranked[1][1] if len(projected_home_guard_ranked) > 1 else 0.0)
        projected_home_guard_top_lead = float(projected_home_guard_ranked[0][1] if projected_home_guard_ranked else 0.0) - projected_home_guard_runner_up
        other_side_key = 'away_win' if top_key == 'home_win' else 'home_win' if top_key == 'away_win' else ''
        other_side_prob = float(probabilities.get(other_side_key, 0.0)) if other_side_key else 0.0
        draw_prob = float(probabilities.get('draw', 0.0))
        la_liga_near_draw_lift = bool(
            not la_liga_strategy_owned
            and
            top_key in {'home_win', 'away_win'}
            and league_code == 'la_liga'
            and not supports_upset
            and str(context.get('strength_gap_bucket') or '').strip() == 'balanced'
            and context.get('handicap_depth_bucket') in {'level_ball', 'level_shallow', 'level_medium'}
            and str(context.get('euro_support_bucket') or '').strip() in {'strong_support', 'soft_support', 'draw_guarded', 'market_opposes'}
            and goal_pressure in {'under', 'balanced', ''}
            and (
                (
                    context.get('handicap_depth_bucket') in {'level_ball', 'level_shallow'}
                    and draw_prob >= 0.32
                    and other_side_prob >= 0.30
                    and top_prob <= 0.37
                    and top_lead <= 0.05
                )
                or (
                    context.get('handicap_depth_bucket') == 'level_medium'
                    and draw_prob >= 0.31
                    and other_side_prob >= 0.28
                    and top_prob <= 0.38
                    and top_lead <= 0.03
                )
            )
        )
        if la_liga_near_draw_lift:
            la_liga_pre_draw_shift = min(
                0.05 if context.get('handicap_depth_bucket') in {'level_ball', 'level_shallow'} else 0.03,
                max(0.0, top_lead + 0.0012),
                max(0.0, top_prob - 0.02),
            )
            if la_liga_pre_draw_shift > 0:
                draw_shift = max(draw_shift, la_liga_pre_draw_shift)
                signals.append('review-league-la-liga-near-draw-lift')
        competing_side_shift = away_shift if top_key == 'home_win' else home_shift if top_key == 'away_win' else 0.0
        la_liga_medium_gap_draw_lift = bool(
            not la_liga_strategy_owned
            and
            not la_liga_near_draw_lift
            and top_key in {'home_win', 'away_win'}
            and league_code == 'la_liga'
            and not supports_upset
            and str(context.get('strength_gap_bucket') or '').strip() == 'balanced'
            and context.get('handicap_depth_bucket') in {'level_shallow', 'level_medium'}
            and str(context.get('euro_support_bucket') or '').strip() in {'strong_support', 'soft_support', 'draw_guarded', 'market_opposes'}
            and goal_pressure in {'under', 'balanced', ''}
            and (
                (
                    context.get('handicap_depth_bucket') == 'level_shallow'
                    and float(probabilities.get('draw', 0.0)) >= 0.29
                    and other_side_prob >= 0.29
                    and top_prob <= (
                        0.41 if str(context.get('euro_support_bucket') or '').strip() == 'market_opposes' else 0.375
                    )
                    and top_lead <= (
                        0.09 if str(context.get('euro_support_bucket') or '').strip() == 'market_opposes' else 0.06
                    )
                )
                or (
                    context.get('handicap_depth_bucket') == 'level_medium'
                    and float(probabilities.get('draw', 0.0)) >= 0.30
                    and other_side_prob >= 0.27
                    and top_prob <= 0.395
                    and top_lead <= 0.06
                )
            )
        )
        if la_liga_medium_gap_draw_lift:
            la_liga_pre_draw_shift = min(
                0.06 if context.get('handicap_depth_bucket') == 'level_shallow' else 0.04,
                max(
                    0.018 if context.get('handicap_depth_bucket') == 'level_shallow' else 0.014,
                    max(0.0, top_lead + 0.0012),
                    max(0.0, competing_side_shift + max(0.0, other_side_prob - float(probabilities.get('draw', 0.0))) + 0.0008),
                ),
                max(0.0, top_prob - 0.02),
            )
            if la_liga_pre_draw_shift > 0:
                draw_shift = max(draw_shift, la_liga_pre_draw_shift)
                signals.append('review-league-la-liga-medium-gap-draw-lift')
        weakest_draw_source = str(model_draw_attribution.get('weakest_draw_source') or '').strip()
        weakest_draw_value = float(model_draw_attribution.get('weakest_draw_value') or 0.0) if model_draw_attribution.get('weakest_draw_value') not in (None, '') else 0.0
        market_draw_support = float(model_draw_attribution.get('market_draw') or 0.0) if model_draw_attribution.get('market_draw') not in (None, '') else 0.0
        model_only_draw_support = float(model_draw_attribution.get('model_only_draw') or 0.0) if model_draw_attribution.get('model_only_draw') not in (None, '') else 0.0
        fusion_final_draw_support = float(model_draw_attribution.get('fusion_final_draw') or 0.0) if model_draw_attribution.get('fusion_final_draw') not in (None, '') else 0.0
        la_liga_source_aware_draw_lift = bool(
            not la_liga_strategy_owned
            and
            top_key in {'home_win', 'away_win'}
            and league_code == 'la_liga'
            and not supports_upset
            and str(context.get('strength_gap_bucket') or '').strip() == 'balanced'
            and context.get('handicap_depth_bucket') in {'level_shallow', 'level_medium'}
            and str(context.get('euro_support_bucket') or '').strip() in {'strong_support', 'soft_support', 'draw_guarded', 'market_opposes'}
            and goal_pressure in {'under', 'balanced', ''}
            and float(probabilities.get('draw', 0.0)) >= 0.28
            and top_lead <= 0.08
            and weakest_draw_source in {'elo', 'glicko'}
            and weakest_draw_value <= 0.19
            and market_draw_support >= 0.27
            and model_only_draw_support >= 0.19
            and market_draw_support - fusion_final_draw_support >= 0.005
            and model_only_draw_support - weakest_draw_value >= 0.04
        )
        if la_liga_source_aware_draw_lift:
            la_liga_source_draw_shift = min(
                0.032,
                max(0.012, top_lead + 0.001),
                max(0.0, top_prob - 0.02),
            )
            if la_liga_source_draw_shift > 0:
                draw_shift = max(draw_shift, la_liga_source_draw_shift)
                signals.append('review-league-la-liga-source-aware-draw-lift')
        la_liga_micro_gap_draw_lift = bool(
            not la_liga_strategy_owned
            and
            top_key == 'home_win'
            and league_code == 'la_liga'
            and not supports_upset
            and str(context.get('strength_gap_bucket') or '').strip() == 'balanced'
            and context.get('handicap_depth_bucket') in {'level_ball', 'level_medium'}
            and str(context.get('euro_support_bucket') or '').strip() in {'strong_support', 'soft_support', 'draw_guarded'}
            and goal_pressure in {'under', 'balanced', ''}
            and float(probabilities.get('draw', 0.0)) >= (0.29 if context.get('handicap_depth_bucket') == 'level_ball' else 0.3)
            and float(probabilities.get('away_win', 0.0)) >= (0.24 if context.get('handicap_depth_bucket') == 'level_ball' else 0.27)
            and top_prob <= (0.39 if context.get('handicap_depth_bucket') == 'level_ball' else 0.38)
            and top_lead <= (0.03 if context.get('handicap_depth_bucket') == 'level_ball' else 0.035)
        )
        if la_liga_micro_gap_draw_lift:
            la_liga_pre_draw_shift = 0.008 if context.get('handicap_depth_bucket') == 'level_ball' else 0.006
            draw_shift = max(draw_shift, la_liga_pre_draw_shift)
            signals.append('review-league-la-liga-micro-gap-draw-lift')
        serie_a_home_draw_guard_near_tie_case = bool(
            top_key == 'home_win'
            and league_code == 'serie_a'
            and supports_upset
            and favored_side == 'away'
            and pressure_side == 'home'
            and risk_score >= float(serie_a_home_draw_guard_relief.get('min_risk_score') or 14.0)
            and context.get('handicap_depth_bucket') == 'level_medium'
            and str(context.get('euro_support_bucket') or '').strip() == 'draw_guarded'
            and str(ou_market_signal.get('goal_pressure') or '').strip() == 'under'
            and (
                (
                    float(probabilities.get('home_win', 0.0)) <= 0.395
                    and float(probabilities.get('draw', 0.0)) >= 0.34
                    and float(probabilities.get('away_win', 0.0)) >= 0.255
                    and top_lead <= 0.045
                )
                or (
                    float(projected_home_guard_probabilities.get('home_win', 0.0)) <= 0.395
                    and float(projected_home_guard_probabilities.get('draw', 0.0)) >= 0.32
                    and float(projected_home_guard_probabilities.get('away_win', 0.0)) >= 0.28
                    and projected_home_guard_top_key in {'home_win', 'draw'}
                    and projected_home_guard_top_lead <= 0.06
                )
            )
        )
        if (
            top_key == 'home_win'
            and league_code == 'serie_a'
            and serie_a_home_draw_guard_relief.get('enabled', True)
            and serie_a_home_draw_guard_near_tie_case
        ):
            away_shift = max(away_shift, float(serie_a_home_draw_guard_relief.get('away_shift') or 0.03), 0.03)
            draw_shift = max(draw_shift, 0.012)
            draw_shift = min(
                draw_shift,
                away_shift * float(serie_a_home_draw_guard_relief.get('max_draw_ratio_vs_away') or 0.75),
            )
            signals.append('review-league-serie-a-home-draw-guard-entry')
            signals.append('review-league-serie-a-home-draw-guard-near-tie')
        adjusted = dict(probabilities)
        if top_key == 'home_win':
            adjusted = self._shift_from_side_to_targets(adjusted, from_key='home_win', draw_shift=draw_shift, away_shift=away_shift)
        elif top_key == 'away_win':
            adjusted = self._shift_from_side_to_targets(adjusted, from_key='away_win', draw_shift=draw_shift, home_shift=home_shift)
        la_liga_retention_mode = str(plan.get('draw_retention_mode') or '') if la_liga_strategy_owned else ''
        la_liga_low_tempo_draw_retention = bool(
            (la_liga_strategy_owned and la_liga_retention_mode == 'low_tempo')
            or (
            league_code == 'la_liga'
            and not la_liga_strategy_owned
            and top_key == 'home_win'
            and context.get('handicap_depth_bucket') == 'level_ball'
            and str(context.get('strength_gap_bucket') or '').strip() == 'balanced'
            and 'review-fragile-home-favorite-correction' in signals
            and goal_pressure == 'under'
            and 'ou_line_down' in ou_signal_names
            and float(adjusted.get('draw', 0.0)) >= 0.36
            and float(adjusted.get('away_win', 0.0)) >= 0.255
            and float(adjusted.get('home_win', 0.0)) > float(adjusted.get('draw', 0.0))
            and float(adjusted.get('home_win', 0.0)) - float(adjusted.get('draw', 0.0)) <= 0.012
            )
        )
        la_liga_medium_home_draw_retention = bool(
            (la_liga_strategy_owned and la_liga_retention_mode == 'medium_home')
            or (
            league_code == 'la_liga'
            and not la_liga_strategy_owned
            and top_key == 'home_win'
            and context.get('handicap_depth_bucket') == 'level_medium'
            and str(context.get('strength_gap_bucket') or '').strip() == 'balanced'
            and str(context.get('euro_support_bucket') or '').strip() == 'strong_support'
            and 'review-bias-config-floor' in signals
            and not home_bias_gate.get('qualified')
            and goal_pressure in {'balanced', ''}
            and float(adjusted.get('home_win', 0.0)) <= 0.37
            and float(adjusted.get('draw', 0.0)) >= 0.34
            and float(adjusted.get('away_win', 0.0)) >= 0.29
            and float(adjusted.get('home_win', 0.0)) > float(adjusted.get('draw', 0.0))
            and float(adjusted.get('home_win', 0.0)) - float(adjusted.get('draw', 0.0)) <= 0.03
            )
        )
        if la_liga_low_tempo_draw_retention or la_liga_medium_home_draw_retention:
            base_target_margin = 0.0015 if la_liga_low_tempo_draw_retention else 0.0012
            draw_retention_cap = float(policy.get('draw_retention_cap') or 0.0) if league_code == 'la_liga' else 0.0
            draw_retention_trim_max = float(policy.get('draw_retention_trim_max') or 0.0) if league_code == 'la_liga' else 0.0
            draw_retention_trim = min(
                max(0.0, float(adjusted.get('home_win', 0.0)) - float(adjusted.get('draw', 0.0)) + base_target_margin),
                max(0.0, float(adjusted.get('home_win', 0.0)) - 0.02),
                draw_retention_cap if draw_retention_cap > 0 else (0.018 if la_liga_low_tempo_draw_retention else 0.02),
                draw_retention_trim_max if draw_retention_trim_max > 0 else (0.018 if la_liga_low_tempo_draw_retention else 0.02),
            )
            if draw_retention_trim > 0:
                adjusted['home_win'] = max(0.0, float(adjusted.get('home_win', 0.0)) - draw_retention_trim)
                adjusted['draw'] = float(adjusted.get('draw', 0.0)) + draw_retention_trim
                adjusted = self._normalize_prob_triplet(adjusted)
                if la_liga_low_tempo_draw_retention:
                    signals.append('review-league-la-liga-low-tempo-draw-retention')
                if la_liga_medium_home_draw_retention:
                    signals.append('review-league-la-liga-medium-home-draw-retention')
        ligue_edge_trim_home_prob_max = float(
            policy.get('ligue1_home_edge_trim_home_prob_max')
            if league_code == 'ligue_1' and policy.get('ligue1_home_edge_trim_home_prob_max') is not None
            else 0.372
        )
        ligue_edge_trim_draw_prob_min = float(
            policy.get('ligue1_home_edge_trim_draw_prob_min')
            if league_code == 'ligue_1' and policy.get('ligue1_home_edge_trim_draw_prob_min') is not None
            else 0.34
        )
        ligue_edge_trim_away_prob_min = float(
            policy.get('ligue1_home_edge_trim_away_prob_min')
            if league_code == 'ligue_1' and policy.get('ligue1_home_edge_trim_away_prob_min') is not None
            else 0.285
        )
        ligue_edge_trim_gap_max = float(
            policy.get('ligue1_home_edge_trim_gap_max')
            if league_code == 'ligue_1' and policy.get('ligue1_home_edge_trim_gap_max') is not None
            else 0.024
        )
        ligue_home_edge_trim_case = bool(
            league_code == 'ligue_1'
            and top_key == 'home_win'
            and 'review-league-ligue1-home-away-relief' in signals
            and context.get('handicap_depth_bucket') == 'level_medium'
            and str(context.get('euro_support_bucket') or '').strip() == 'strong_support'
            and not supports_upset
            and goal_pressure in {'balanced', ''}
            and float(adjusted.get('home_win', 0.0)) <= ligue_edge_trim_home_prob_max
            and float(adjusted.get('draw', 0.0)) >= ligue_edge_trim_draw_prob_min
            and float(adjusted.get('away_win', 0.0)) >= ligue_edge_trim_away_prob_min
            and float(adjusted.get('home_win', 0.0)) > float(adjusted.get('draw', 0.0))
            and float(adjusted.get('home_win', 0.0)) - float(adjusted.get('draw', 0.0)) <= ligue_edge_trim_gap_max
        )
        if ligue_home_edge_trim_case:
            ligue_home_edge_trim = min(
                0.024,
                max(0.0, float(adjusted.get('home_win', 0.0)) - float(adjusted.get('draw', 0.0)) + 0.0015),
                max(0.0, float(adjusted.get('home_win', 0.0)) - 0.02),
            )
            if ligue_home_edge_trim > 0:
                adjusted['home_win'] = max(0.0, float(adjusted.get('home_win', 0.0)) - ligue_home_edge_trim)
                adjusted['away_win'] = float(adjusted.get('away_win', 0.0)) + ligue_home_edge_trim
                adjusted = self._normalize_prob_triplet(adjusted)
                away_shift = max(away_shift, 0.03)
                signals.append('review-league-ligue1-home-edge-trim')
                ligue_home_edge_pivot_case = bool(
                    float(adjusted.get('home_win', 0.0)) <= 0.361
                    and float(adjusted.get('draw', 0.0)) >= 0.345
                    and float(adjusted.get('away_win', 0.0)) >= 0.294
                    and max(float(adjusted.get('home_win', 0.0)), float(adjusted.get('draw', 0.0))) - float(adjusted.get('away_win', 0.0)) <= 0.055
                    and abs(float(adjusted.get('home_win', 0.0)) - float(adjusted.get('draw', 0.0))) <= 0.016
                    and home_price is not None
                    and home_price <= 1.8
                    and draw_price is not None
                    and draw_price >= 4.0
                    and away_price is not None
                    and away_price >= 4.0
                )
                if ligue_home_edge_pivot_case:
                    draw_to_away_trim = min(
                        0.014,
                        max(0.0, (float(adjusted.get('draw', 0.0)) - float(adjusted.get('away_win', 0.0))) * 0.25),
                        max(0.0, float(adjusted.get('draw', 0.0)) - 0.02),
                    )
                    if draw_to_away_trim > 0:
                        adjusted['draw'] = max(0.0, float(adjusted.get('draw', 0.0)) - draw_to_away_trim)
                        adjusted['away_win'] = float(adjusted.get('away_win', 0.0)) + draw_to_away_trim
                        adjusted = self._normalize_prob_triplet(adjusted)
                    ligue_follow_through_trim = min(
                        0.028,
                        max(
                            0.0,
                            max(float(adjusted.get('home_win', 0.0)), float(adjusted.get('draw', 0.0)))
                            - float(adjusted.get('away_win', 0.0))
                            + 0.0008,
                        ),
                        max(0.0, float(adjusted.get('home_win', 0.0)) - 0.02),
                    )
                    if ligue_follow_through_trim > 0:
                        adjusted['home_win'] = max(0.0, float(adjusted.get('home_win', 0.0)) - ligue_follow_through_trim)
                        adjusted['away_win'] = float(adjusted.get('away_win', 0.0)) + ligue_follow_through_trim
                        adjusted = self._normalize_prob_triplet(adjusted)
                        away_shift = max(away_shift, 0.056)
        blocked_goal_pressures = {
            str(item).strip()
            for item in (near_tie_trim_cfg.get('blocked_goal_pressures') or [])
            if str(item).strip()
        }
        blocked_ou_signals = {
            str(item).strip()
            for item in (near_tie_trim_cfg.get('blocked_ou_signals') or [])
            if str(item).strip()
        }
        serie_a_draw_relief = outcome_bias.get('draw_to_away_relief') if isinstance(outcome_bias.get('draw_to_away_relief'), dict) else {}
        serie_a_soft_draw_away_case = bool(
            not supports_upset
            and league_code == 'serie_a'
            and context.get('handicap_depth_bucket') == 'level_medium'
            and str(context.get('euro_support_bucket') or '').strip() == 'draw_soft'
            and float(probabilities.get('home_win', 0.0)) <= 0.362
            and float(probabilities.get('away_win', 0.0)) >= 0.24
            and top_prob <= 0.405
            and top_lead <= 0.06
            and 'ou_line_down' not in ou_signal_names
        )
        la_liga_draw_to_side_target = str(plan.get('draw_to_side_target') or '') if la_liga_strategy_owned else ''
        la_liga_draw_to_side_relief = bool(
            (la_liga_strategy_owned and la_liga_draw_to_side_target in {'home_win', 'away_win'})
            or (
            top_key == 'draw'
            and league_code == 'la_liga'
            and not la_liga_strategy_owned
            and context.get('handicap_depth_bucket') in {'level_ball', 'level_shallow', 'level_medium'}
            and float(adjusted.get('draw', 0.0)) <= float(policy.get('draw_to_side_draw_prob_max') or 0.43)
            and max(float(adjusted.get('home_win', 0.0)), float(adjusted.get('away_win', 0.0))) >= float(policy.get('draw_to_side_side_prob_min') or 0.28)
            and abs(float(adjusted.get('home_win', 0.0)) - float(adjusted.get('away_win', 0.0))) <= float(policy.get('draw_to_side_gap_max') or 0.08)
            and draw_price is not None
            and home_price is not None
            and away_price is not None
            and (draw_price - min(home_price, away_price)) >= float(policy.get('draw_to_side_market_gap_min') or 0.45)
            and goal_pressure in {'balanced', '', 'under'}
            )
        )
        if la_liga_draw_to_side_relief:
            favored_draw_side = (
                la_liga_draw_to_side_target
                or ('home_win' if (home_price is not None and away_price is not None and home_price <= away_price) else 'away_win')
            )
            relief_shift = float(plan.get('draw_to_side_relief_shift') or policy.get('draw_to_side_relief_shift') or 0.024)
            draw_to_away_relief = min(
                relief_shift,
                max(0.0, float(adjusted.get('draw', 0.0)) - 0.24),
                max(relief_shift * 0.66, abs(float(adjusted.get('draw', 0.0)) - float(adjusted.get(favored_draw_side, 0.0))) * 0.9),
            )
            if draw_to_away_relief > 0:
                adjusted['draw'] = max(0.0, float(adjusted.get('draw', 0.0)) - draw_to_away_relief)
                adjusted[favored_draw_side] = float(adjusted.get(favored_draw_side, 0.0)) + draw_to_away_relief
                adjusted = self._normalize_prob_triplet(adjusted)
                signals.append('review-league-la-liga-draw-to-side-relief')
                if favored_draw_side == 'home_win':
                    home_shift = max(home_shift, relief_shift)
                else:
                    away_shift = max(away_shift, relief_shift)
        if (
            top_key == 'draw'
            and league_code == 'serie_a'
            and serie_a_draw_relief.get('enabled', True)
            and (
                (
                    supports_upset
                    and favored_side == 'away'
                    and pressure_side == 'home'
                    and risk_score >= max(12.0, float(motivation_bias_cfg.get('min_score') or 8.0))
                )
                or (
                    not supports_upset
                    and float(probabilities.get('home_win', 0.0)) <= 0.356
                    and float(probabilities.get('away_win', 0.0)) >= 0.24
                    and top_prob <= 0.405
                    and 'under_water_drop' in ou_signal_names
                )
                or serie_a_soft_draw_away_case
            )
            and (
                serie_a_soft_draw_away_case
                or float(adjusted.get('draw', 0.0)) <= float(serie_a_draw_relief.get('draw_prob_max') or 0.385)
            )
            and (
                serie_a_soft_draw_away_case
                or float(adjusted.get('home_win', 0.0)) <= float(serie_a_draw_relief.get('home_prob_max') or 0.34)
            )
            and (
                serie_a_soft_draw_away_case
                or float(adjusted.get('away_win', 0.0)) >= float(serie_a_draw_relief.get('away_prob_min') or 0.29)
            )
            and (
                serie_a_soft_draw_away_case
                or float(adjusted.get('draw', 0.0)) - float(adjusted.get('away_win', 0.0)) <= float(serie_a_draw_relief.get('gap_max') or 0.085)
            )
            and (
                serie_a_soft_draw_away_case
                or context.get('handicap_depth_bucket') in {
                    str(item).strip() for item in (serie_a_draw_relief.get('allowed_buckets') or []) if str(item).strip()
                }
            )
            and (
                serie_a_soft_draw_away_case
                or goal_pressure not in blocked_goal_pressures
            )
            and (
                serie_a_soft_draw_away_case
                or not ou_signal_names.intersection(blocked_ou_signals)
                or (
                    not supports_upset
                    and 'under_water_drop' in ou_signal_names
                    and 'ou_line_down' not in ou_signal_names
                )
            )
        ):
            draw_gap = max(0.0, float(adjusted.get('draw', 0.0)) - float(adjusted.get('away_win', 0.0)))
            if serie_a_soft_draw_away_case:
                draw_to_away_relief = min(
                    float(serie_a_draw_relief.get('shift') or 0.046),
                    max(0.0, float(adjusted.get('draw', 0.0)) - 0.28),
                    max(0.03, draw_gap * 0.58),
                )
            else:
                draw_to_away_relief = min(
                    float(serie_a_draw_relief.get('shift') or 0.046),
                    max(0.0, float(adjusted.get('draw', 0.0)) - 0.26),
                    max(float(serie_a_draw_relief.get('shift') or 0.046) * 0.75, draw_gap * 0.8),
                )
            if draw_to_away_relief > 0:
                if serie_a_soft_draw_away_case:
                    projected_draw = max(0.0, float(adjusted.get('draw', 0.0)) - draw_to_away_relief)
                    projected_home = float(adjusted.get('home_win', 0.0))
                    projected_away = float(adjusted.get('away_win', 0.0)) + draw_to_away_relief
                    if projected_home > max(projected_draw, projected_away):
                        draw_to_away_relief = 0.0
                        signals.append('review-league-serie-a-soft-draw-away-blocked-home-top')
                if draw_to_away_relief > 0:
                    adjusted['draw'] = max(0.0, float(adjusted.get('draw', 0.0)) - draw_to_away_relief)
                    adjusted['away_win'] = float(adjusted.get('away_win', 0.0)) + draw_to_away_relief
                    adjusted = self._normalize_prob_triplet(adjusted)
                    away_shift = max(away_shift, float(serie_a_draw_relief.get('shift') or 0.046))
                    signals.append('review-league-serie-a-draw-to-away-relief')
                    if serie_a_soft_draw_away_case:
                        signals.append('review-league-serie-a-soft-draw-away-entry')
        follow_through_active = bool(
            plan.get('follow_through_active')
            if league_code == 'premier_league'
            else False
        )
        if (
            (
                'review-narrow-away-bump' in signals
                or follow_through_active
            )
            and near_tie_trim_cfg.get('enabled', True)
            and adjusted.get('draw', 0.0) >= adjusted.get('away_win', 0.0)
            and float(adjusted.get('draw', 0.0) - adjusted.get('away_win', 0.0)) <= (
                float(plan.get('follow_through_draw_away_gap_max') or 0.04)
                if follow_through_active
                else float(near_tie_trim_cfg.get('draw_away_gap_max') or 0.004)
            )
            and goal_pressure not in blocked_goal_pressures
            and not ou_signal_names.intersection(blocked_ou_signals)
            and not (
                league_code == 'premier_league'
                and context.get('handicap_depth_bucket') == 'unknown'
                and 'review-league-premier-home-draw-relief' in signals
            )
        ):
            draw_gap = max(0.0, float(adjusted.get('draw', 0.0)) - float(adjusted.get('away_win', 0.0)))
            draw_to_away_trim = min(
                float(plan.get('follow_through_max_trim') or 0.02)
                if follow_through_active
                else float(near_tie_trim_cfg.get('max_trim') or 0.003),
                draw_gap / 2.0 + (
                    float(plan.get('follow_through_target_margin') or 0.001)
                    if follow_through_active
                    else float(near_tie_trim_cfg.get('target_margin') or 0.0006)
                ),
                max(0.0, float(adjusted.get('draw', 0.0)) - 0.02),
            )
            if draw_to_away_trim > 0:
                adjusted['draw'] = max(0.0, float(adjusted.get('draw', 0.0)) - draw_to_away_trim)
                adjusted['away_win'] = float(adjusted.get('away_win', 0.0)) + draw_to_away_trim
                adjusted = self._normalize_prob_triplet(adjusted)
                signals.append('review-narrow-away-near-tie-trim')
                if follow_through_active:
                    signals.append('review-league-premier-away-follow-through')
        premier_home_stable_draw_rebound = bool(
            league_code == 'premier_league'
            and top_key == 'home_win'
            and market_movement_flip_qualified
            and current_market_key == 'home:home:home:stable:euro_asian_same_direction'
            and float(
                movement_wilson.get('draw_miss_rate')
                if movement_wilson.get('draw_miss_rate') is not None
                else self._review_wilson_lower(
                    int(matched_market_movement.get('draw_miss_count') or 0),
                    movement_sample_count,
                )
            ) >= 0.45
            and str(((current_market_review.get('totals') or {}).get('direction')) or '').strip() in {'over', 'balanced'}
            and float(probabilities.get('draw', 0.0)) >= 0.30
            and float(probabilities.get('home_win', 0.0)) - max(float(probabilities.get('draw', 0.0)), float(probabilities.get('away_win', 0.0))) <= 0.055
            and float(probabilities.get('away_win', 0.0)) >= 0.28
        )
        if premier_home_stable_draw_rebound:
            current_top = max(adjusted.items(), key=lambda item: item[1])[0]
            source_key = current_top if current_top in {'home_win', 'away_win'} else 'home_win'
            source_value = float(adjusted.get(source_key, 0.0))
            home_to_draw = min(
                0.036,
                max(0.0, source_value - float(adjusted.get('draw', 0.0)) + 0.0012),
                max(0.0, source_value - 0.02),
            )
            if home_to_draw > 0:
                adjusted[source_key] = max(0.0, source_value - home_to_draw)
                adjusted['draw'] = float(adjusted.get('draw', 0.0)) + home_to_draw
                adjusted = self._normalize_prob_triplet(adjusted)
                draw_shift = max(draw_shift, home_to_draw)
                signals.append('review-league-premier-home-stable-draw-rebound')
        bundesliga_away_market_home_rebound = bool(
            league_code == 'bundesliga'
            and top_key == 'away_win'
            and market_movement_flip_qualified
            and current_market_key == 'away:home:home:stable:euro_asian_same_direction'
            and float(
                movement_wilson.get('opposite_miss_rate')
                if movement_wilson.get('opposite_miss_rate') is not None
                else self._review_wilson_lower(
                    int(matched_market_movement.get('opposite_miss_count') or 0),
                    movement_sample_count,
                )
            ) >= 0.67
            and float(probabilities.get('home_win', 0.0)) >= 0.32
            and float(probabilities.get('away_win', 0.0)) > float(probabilities.get('home_win', 0.0))
            and float(probabilities.get('away_win', 0.0)) - float(probabilities.get('home_win', 0.0)) <= 0.035
        )
        if bundesliga_away_market_home_rebound:
            away_to_home = min(
                0.036,
                max(0.0, float(adjusted.get('away_win', 0.0)) - float(adjusted.get('home_win', 0.0)) + 0.0012),
                max(0.0, float(adjusted.get('away_win', 0.0)) - 0.02),
            )
            if away_to_home > 0:
                adjusted['away_win'] = max(0.0, float(adjusted.get('away_win', 0.0)) - away_to_home)
                adjusted['home_win'] = float(adjusted.get('home_win', 0.0)) + away_to_home
                adjusted = self._normalize_prob_triplet(adjusted)
                home_shift = max(home_shift, away_to_home)
            signals.append('review-league-bundesliga-away-market-home-rebound')
        skip_tie_force = bool(plan.get('suppress_tie_force')) if league_code == 'premier_league' else False
        if 'review-league-bundesliga-away-market-home-rebound' in signals:
            skip_tie_force = True
        if (
            'review-league-serie-a-draw-to-away-relief' in signals
            and float(adjusted.get('away_win', 0.0)) >= float(adjusted.get('draw', 0.0))
        ):
            skip_tie_force = True
        if (
            league_code == 'ligue_1'
            and top_key == 'home_win'
            and 'review-away-upset-correction' in signals
            and float(adjusted.get('away_win', 0.0)) >= float(probabilities.get('away_win', 0.0))
        ):
            skip_tie_force = True
        if (
            league_code == 'ligue_1'
            and 'review-league-ligue1-home-edge-trim' in signals
            and float(adjusted.get('away_win', 0.0)) >= float(adjusted.get('draw', 0.0))
        ):
            skip_tie_force = True
        tie_bias_diag = self._apply_tie_bias_detector(
            adjusted=adjusted,
            outcome_bias=outcome_bias,
            league_code=league_code,
            odds_payload=odds_payload,
            probabilities_before=probabilities,
            suppress_force=skip_tie_force,
        )
        if skip_tie_force:
            tie_bias_diag['suppressed_by_conflict_cap'] = True
            signals.append('review-premier-level-ball-tie-suppressed')
        if tie_bias_diag.get('forced'):
            signals.append('tie-bias-detector-force-draw')
        diag = {
            'applied': adjusted != probabilities,
            'signals': list(dict.fromkeys(signals)),
            'reason': 'applied' if adjusted != probabilities else 'three_layer_evaluated_no_adjustment',
            'three_layer_evaluated': True,
            'home_bias_gate': home_bias_gate,
            'tie_bias_detector': tie_bias_diag,
            'applied_shift': {
                'draw_shift': round(float(draw_shift), 4),
                'away_shift': round(float(away_shift), 4),
                'home_shift': round(float(home_shift), 4),
                'draw_to_away_relief': round(float(draw_to_away_relief), 4),
                'draw_to_away_trim': round(float(draw_to_away_trim), 4),
            },
            'stratified_review': {
                'handicap_depth_bucket': context.get('handicap_depth_bucket'),
                'strength_gap_bucket': context.get('strength_gap_bucket'),
                'matched_key': context.get('stratified_key'),
                'matched': matched_stratified,
            },
            'three_layer_context': context,
            'market_movement_review': {
                'matched_key': current_market_key,
                'matched': matched_market_movement,
                'qualified': market_movement_qualified,
                'flip_qualified': market_movement_flip_qualified,
                'qualification': {
                    'min_sample_count': 5,
                    'flip_min_sample_count': 8,
                    'min_miss_rate': 0.45,
                    'sample_count': movement_sample_count,
                    'miss_rate': round(movement_miss_rate, 4),
                    'miss_wilson_lower': round(movement_miss_wilson, 4),
                    'adjustment_tier': str(matched_market_movement.get('adjustment_tier') or ''),
                },
                'current_market_review': current_market_review if current_market_review.get('available') else {},
            },
            'motivation_risk': {
                'available': bool(isinstance(motivation_risk, dict) and motivation_risk.get('available')),
                'supports_upset': bool(isinstance(motivation_risk, dict) and motivation_risk.get('supports_upset')),
                'pressure_side': str(motivation_risk.get('pressure_side') or '') if isinstance(motivation_risk, dict) else '',
                'favored_side': str(motivation_risk.get('favored_side') or '') if isinstance(motivation_risk, dict) else '',
                'score': float(motivation_risk.get('score') or 0.0) if isinstance(motivation_risk, dict) else 0.0,
            },
            'outcome_policy_owner': str(
                plan.get('outcome_policy_owner')
                or (league_code if plan.get('la_liga_strategy_owned') else 'shared')
            ),
            'strategy_allow_flip': plan.get('review_flip_policy', True),
        }
        return adjusted, diag

    def _apply_tie_bias_detector(
        self,
        *,
        adjusted: Dict[str, float],
        outcome_bias: Dict[str, Any],
        league_code: Optional[str],
        odds_payload: Optional[Dict[str, Any]],
        probabilities_before: Dict[str, float],
        suppress_force: bool = False,
    ) -> Dict[str, Any]:
        """Data-driven tie-bias detector. When enabled for the given league and the
        aggregated signal score reaches the configured threshold, force argmax to draw
        by giving `adjusted['draw']` a minimum lift over the current top outcome. All
        original probability mass is preserved in shape; only the ordering changes.

        Config lives at outcome_bias.tie_bias_detector; see review_bias_config.json.
        Diagnostics returned unconditionally, keyed by which signals fired.
        """
        cfg = outcome_bias.get('tie_bias_detector') if isinstance(outcome_bias, dict) else None
        base_diag = {'enabled': False, 'forced': False, 'signals': {}, 'score': 0.0, 'reason': 'disabled'}
        if not isinstance(cfg, dict) or not cfg.get('enabled', False):
            return base_diag
        by_league = cfg.get('by_league') or {}
        league_cfg = by_league.get(str(league_code or '')) or {}
        mode = str(league_cfg.get('mode') or 'disabled')
        if mode == 'disabled':
            base_diag['reason'] = f'league_disabled:{league_code or "unknown"}'
            return base_diag
        params = cfg.get('params') or {}
        weights = cfg.get('signal_weights') or {}

        from domain.market_water import comparable_water_block
        yz_block = comparable_water_block((odds_payload or {}).get('亚值'))
        yz_final = yz_block.get('final') or yz_block.get('initial') or {}
        yz_init = yz_block.get('initial') or {}
        yz_cons = yz_block.get('consensus') or {}
        yz_line_text = yz_cons.get('final_handicap_text') or yz_final.get('handicap_text')
        hw = self._safe_float(yz_final.get('home_water'))
        aw = self._safe_float(yz_final.get('away_water'))
        hv = self._safe_float(yz_final.get('handicap_value'))
        hw_i = self._safe_float(yz_init.get('home_water'))
        aw_i = self._safe_float(yz_init.get('away_water'))

        ep_block = (odds_payload or {}).get('欧赔') or {}
        ep_final = ep_block.get('final') or ep_block.get('initial') or {}
        draw_odds = self._safe_float(ep_final.get('draw') if 'draw' in ep_final else ep_final.get('平'))

        p_draw = float(adjusted.get('draw') or 0.0)
        top_prob = max(float(adjusted.get('home_win') or 0.0),
                       float(adjusted.get('away_win') or 0.0),
                       p_draw)
        prob_gap = max(0.0, top_prob - p_draw)

        signals: Dict[str, bool] = {}
        balanced_labels = params.get('balanced_line_labels') or ["平手", "平/半"]
        water_gap = abs((hw or 0.0) - (aw or 0.0)) if (hw is not None and aw is not None) else None
        signals['balanced_line'] = bool(
            yz_line_text in balanced_labels
            and water_gap is not None
            and water_gap < float(params.get('balanced_water_gap_max') or 0.10)
        )
        signals['low_line'] = bool(
            hv is not None and abs(hv) <= float(params.get('low_line_abs_max') or 0.25)
        )
        signals['draw_odds_low'] = bool(
            draw_odds is not None and draw_odds <= float(params.get('draw_odds_low_max') or 3.5)
        )
        signals['prob_gap_small'] = bool(
            prob_gap <= float(params.get('prob_gap_small_max') or 0.05)
            and p_draw > float(params.get('prob_gap_draw_min') or 0.30)
        )
        dhw = (hw - hw_i) if (hw is not None and hw_i is not None) else None
        daw = (aw - aw_i) if (aw is not None and aw_i is not None) else None
        swing_min = float(params.get('water_swing_abs_min') or 0.15)
        signals['water_swing'] = bool(
            (dhw is not None and abs(dhw) > swing_min)
            or (daw is not None and abs(daw) > swing_min)
        )

        score = sum(float(weights.get(k) or 0.0) for k, fired in signals.items() if fired)
        should_force = False
        if mode == 'weighted_threshold':
            threshold = float(league_cfg.get('threshold') or 2)
            should_force = score >= threshold
        elif mode == 'conjunction':
            required = league_cfg.get('signals') or []
            should_force = bool(required) and all(signals.get(k) for k in required)
        elif mode == 'any':
            required = league_cfg.get('signals') or []
            should_force = bool(required) and any(signals.get(k) for k in required)

        if suppress_force:
            should_force = False

        diag = {
            'enabled': True,
            'mode': mode,
            'signals': signals,
            'score': round(score, 2),
            'forced': False,
            'reason': 'signals_below_threshold',
        }
        if should_force and 'draw' in adjusted:
            if p_draw >= top_prob:
                diag['forced'] = True
                diag['reason'] = 'already_top'
            else:
                lift = (top_prob - p_draw) + 1e-4
                new_draw = p_draw + lift
                new_home = float(adjusted.get('home_win') or 0.0) - lift / 2.0
                new_away = float(adjusted.get('away_win') or 0.0) - lift / 2.0
                adjusted['draw'] = new_draw
                adjusted['home_win'] = max(0.0, new_home)
                adjusted['away_win'] = max(0.0, new_away)
                normalized = self._normalize_prob_triplet(adjusted)
                adjusted['draw'] = normalized.get('draw', new_draw)
                adjusted['home_win'] = normalized.get('home_win', new_home)
                adjusted['away_win'] = normalized.get('away_win', new_away)
                diag['forced'] = True
                diag['reason'] = 'forced_to_draw'
                diag['prob_before'] = {
                    'draw': round(float(probabilities_before.get('draw') or 0.0), 4),
                    'home_win': round(float(probabilities_before.get('home_win') or 0.0), 4),
                    'away_win': round(float(probabilities_before.get('away_win') or 0.0), 4),
                }
                diag['prob_after'] = {
                    'draw': round(adjusted.get('draw', 0.0), 4),
                    'home_win': round(adjusted.get('home_win', 0.0), 4),
                    'away_win': round(adjusted.get('away_win', 0.0), 4),
                }
        return diag
