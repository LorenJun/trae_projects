"""比分模板偏置、比分重排（含 legacy）、意甲零封尾部上下文与覆盖扩展候选。"""

from __future__ import annotations
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from domain.draw_risk import assess_draw_risk
from domain.odds import (
    classify_handicap_depth_bucket,
    normalize_handicap_quarter_bucket,
    format_handicap_bucket_label,
)
from domain.review_bias import ReviewBiasService
from domain.review_learning import PredictionReviewLearningService
from domain.league_strategies import LeagueStrategyRegistry
from domain.league_strategies.types import (
    OutcomeAdjustmentContext,
    OutcomeAdjustmentPlanResult,
    ScoreRerankContext,
    ScoreRerankResult,
)


class _ScoreRerankMixin:

    @staticmethod
    def _parse_score_components(score: str) -> Optional[Dict[str, int]]:
        match = re.match(r'^(\d+)\s*-\s*(\d+)$', str(score).strip())
        if not match:
            return None
        home_goals = int(match.group(1))
        away_goals = int(match.group(2))
        return {
            'home_goals': home_goals,
            'away_goals': away_goals,
            'total_goals': home_goals + away_goals,
            'goal_diff': home_goals - away_goals,
        }

    @staticmethod
    def _clamp_score_factor(factor: float) -> float:
        return max(0.82, min(1.18, float(factor or 1.0)))

    @classmethod
    def _score_matches_outcome(cls, score: str, predicted_outcome_label: str) -> bool:
        components = cls._parse_score_components(score)
        if not components:
            return False
        goal_diff = int(components['goal_diff'])
        if predicted_outcome_label == '主胜':
            return goal_diff > 0
        if predicted_outcome_label == '客胜':
            return goal_diff < 0
        if predicted_outcome_label == '平局':
            return goal_diff == 0
        return True

    @classmethod
    def _resolve_runtime_handicap_bucket_label(
        cls,
        *,
        current_odds: Optional[Dict[str, Any]],
        context: Optional[Dict[str, Any]],
    ) -> str:
        asian = current_odds.get('亚值') if isinstance(current_odds, dict) and isinstance(current_odds.get('亚值'), dict) else {}
        asian_final = asian.get('final') if isinstance(asian.get('final'), dict) else {}
        asian_line = (
            asian_final.get('handicap_value')
            if 'handicap_value' in asian_final
            else asian_final.get('handicap')
            if 'handicap' in asian_final
            else asian_final.get('盘口值')
        )
        label = format_handicap_bucket_label(asian_line)
        if label and label != '缺失':
            return label
        if isinstance(context, dict):
            line_bucket = context.get('handicap_line_bucket')
            if line_bucket is not None:
                return format_handicap_bucket_label(line_bucket)
        return '缺失'

    @classmethod
    def _resolve_score_template_bias_cfg(
        cls,
        *,
        score_bias_cfg: Dict[str, Any],
        league_code: Optional[str],
        handicap_bucket_label: str,
        predicted_outcome_label: str,
    ) -> Dict[str, Any]:
        template_bias = score_bias_cfg.get('template_bias_by_league') if isinstance(score_bias_cfg.get('template_bias_by_league'), dict) else {}
        league_cfg = template_bias.get(str(league_code or '').strip()) if isinstance(template_bias, dict) else {}
        if not isinstance(league_cfg, dict):
            return {}
        bucket_cfg = league_cfg.get(str(handicap_bucket_label or '').strip())
        if not isinstance(bucket_cfg, dict):
            return {}
        outcome_cfg = bucket_cfg.get(str(predicted_outcome_label or '').strip())
        return outcome_cfg if isinstance(outcome_cfg, dict) else {}

    @classmethod
    def _apply_score_template_bias_cfg(
        cls,
        adjusted: Dict[str, float],
        *,
        cfg: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not isinstance(cfg, dict):
            return {'applied': False, 'preferred_scores': [], 'deprioritized_scores': []}

        changed = False
        for score, factor in (cfg.get('template_factors') or {}).items():
            score_key = str(score).strip()
            if score_key in adjusted:
                adjusted[score_key] *= cls._clamp_score_factor(float(factor))
                changed = True

        preferred_scores = [
            str(score).strip()
            for score in (cfg.get('preferred_scores') or [])
            if str(score).strip()
        ]
        deprioritized_scores = [
            str(score).strip()
            for score in (cfg.get('deprioritized_scores') or [])
            if str(score).strip()
        ]
        return {
            'applied': changed,
            'preferred_scores': preferred_scores,
            'deprioritized_scores': deprioritized_scores,
        }

    @classmethod
    def _is_low_conservative_template(cls, score: str, predicted_outcome_label: str) -> bool:
        components = cls._parse_score_components(score)
        if not components:
            return False
        total_goals = int(components['total_goals'])
        if predicted_outcome_label == '平局':
            return total_goals <= 2
        winner_goals = int(components['home_goals']) if predicted_outcome_label == '主胜' else int(components['away_goals'])
        return winner_goals <= 2 and total_goals <= 3

    @classmethod
    def _apply_review_score_correction(
        cls,
        adjusted: Dict[str, float],
        *,
        predicted_outcome_label: str,
        score_bias: Dict[str, Any],
        open_match: bool,
    ) -> bool:
        conservative_home = float(score_bias.get('conservative_home_win_rate') or 0.0)
        conservative_away = float(score_bias.get('conservative_away_win_rate') or 0.0)
        low_total = float(score_bias.get('low_total_underestimate_rate') or 0.0)
        home_ceiling = float(score_bias.get('home_goal_ceiling_underestimate_rate') or 0.0)
        away_ceiling = float(score_bias.get('away_goal_ceiling_underestimate_rate') or 0.0)
        home_boost = float(score_bias.get('recommended_home_goal_boost') or 0.0)
        away_boost = float(score_bias.get('recommended_away_goal_boost') or 0.0)
        changed = False

        for score, base_prob in list(adjusted.items()):
            components = cls._parse_score_components(score)
            if not components or float(base_prob or 0.0) <= 0:
                continue
            factor = 1.0
            home_goals = int(components['home_goals'])
            away_goals = int(components['away_goals'])
            total_goals = int(components['total_goals'])

            if predicted_outcome_label == '主胜':
                signal_strength = max(conservative_home, home_ceiling, low_total)
                if signal_strength >= 0.18 or home_boost >= 0.03:
                    if score == '1-0':
                        factor *= 1.0 - min(0.18, 0.05 + conservative_home * 0.16 + low_total * 0.08)
                    elif score == '2-0':
                        factor *= 1.0 - min(0.14, 0.03 + max(conservative_home, home_ceiling) * 0.12)
                    elif score == '2-1':
                        factor *= 1.0 + min(0.18, 0.04 + max(conservative_home, low_total) * 0.12 + home_boost * 0.7)
                    elif score == '3-0':
                        factor *= 1.0 + min(0.18, 0.03 + max(home_ceiling, home_boost) * 0.14)
                    elif score == '3-1':
                        factor *= 1.0 + min(0.18, 0.04 + max(conservative_home, home_ceiling, low_total) * 0.14 + home_boost * 0.6)
                    elif home_goals >= 3 and total_goals >= 4:
                        factor *= 1.0 + min(0.12, 0.02 + home_ceiling * 0.08 + low_total * 0.05)
            elif predicted_outcome_label == '客胜':
                signal_strength = max(conservative_away, away_ceiling, low_total)
                if signal_strength >= 0.18 or away_boost >= 0.03:
                    if score == '0-1':
                        factor *= 1.0 - min(0.18, 0.05 + conservative_away * 0.16 + low_total * 0.08)
                    elif score == '0-2':
                        factor *= 1.0 + min(0.16, 0.04 + max(conservative_away, away_ceiling) * 0.12 + away_boost * 0.7)
                    elif score == '1-2':
                        factor *= 1.0 + min(0.18, 0.05 + max(conservative_away, low_total) * 0.12 + away_boost * 0.7)
                    elif score == '0-3':
                        factor *= 1.0 + min(0.18, 0.04 + max(away_ceiling, away_boost) * 0.16)
                    elif away_goals >= 3 and total_goals >= 3:
                        factor *= 1.0 + min(0.12, 0.02 + away_ceiling * 0.08 + low_total * 0.05)
            elif predicted_outcome_label == '平局' and open_match and low_total >= 0.2:
                if score == '0-0':
                    factor *= 1.0 - min(0.16, 0.04 + low_total * 0.12)
                elif score == '1-1':
                    factor *= 1.0 - min(0.1, 0.02 + low_total * 0.06)
                elif score == '2-2':
                    factor *= 1.0 + min(0.18, 0.05 + low_total * 0.12)
                elif total_goals >= 5:
                    factor *= 1.0 + min(0.12, 0.02 + low_total * 0.08)

            factor = cls._clamp_score_factor(factor)
            if abs(factor - 1.0) > 1e-9:
                adjusted[score] = float(base_prob or 0.0) * factor
                changed = True
        return changed

    @classmethod
    def _build_score_selection_profile(
        cls,
        scores: List[Tuple[str, float]],
        *,
        predicted_outcome_label: str,
    ) -> Dict[str, Any]:
        totals = set()
        goal_diffs = set()
        low_template_count = 0
        winner_goals = []
        total_goal_values = []
        for score, _prob in scores:
            components = cls._parse_score_components(score)
            if not components:
                continue
            total_goals = int(components['total_goals'])
            totals.add(total_goals)
            goal_diffs.add(abs(int(components['goal_diff'])))
            total_goal_values.append(total_goals)
            if predicted_outcome_label == '主胜':
                winner_goals.append(int(components['home_goals']))
            elif predicted_outcome_label == '客胜':
                winner_goals.append(int(components['away_goals']))
            else:
                winner_goals.append(int(components['home_goals']))
            if cls._is_low_conservative_template(score, predicted_outcome_label):
                low_template_count += 1
        score_count = len(scores)
        all_low_templates = bool(score_count and low_template_count == score_count)
        same_total_layer = len(totals) <= 1 if score_count else False
        same_goal_margin = len(goal_diffs) <= 1 if score_count else False
        return {
            'score_count': score_count,
            'totals': totals,
            'goal_diffs': goal_diffs,
            'all_low_templates': all_low_templates,
            'same_total_layer': same_total_layer,
            'same_goal_margin': same_goal_margin,
            'needs_expansion': bool(score_count >= 2 and (same_total_layer or same_goal_margin or all_low_templates)),
            'max_winner_goals': max(winner_goals) if winner_goals else 0,
            'max_total_goals': max(total_goal_values) if total_goal_values else 0,
            'avg_total_goals': (sum(total_goal_values) / len(total_goal_values)) if total_goal_values else 0.0,
        }

    @classmethod
    def _pick_coverage_expansion_candidate(
        cls,
        ranked_scores: List[Tuple[str, float]],
        selected_scores: List[Tuple[str, float]],
        *,
        predicted_outcome_label: str,
        expansion_strength: float,
        preferred_scores: Optional[List[str]] = None,
    ) -> Tuple[Optional[Tuple[str, float]], Dict[str, Any]]:
        profile = cls._build_score_selection_profile(selected_scores, predicted_outcome_label=predicted_outcome_label)
        if not profile.get('needs_expansion'):
            return None, profile
        selected_names = {score for score, _prob in selected_scores}
        min_selected_prob = min((float(prob or 0.0) for _score, prob in selected_scores), default=0.0)
        threshold_ratio = max(0.42, 0.62 - float(expansion_strength or 0.0) * 2.5)
        threshold = min_selected_prob * threshold_ratio
        best_candidate: Optional[Tuple[str, float]] = None
        best_value = -1.0
        preferred_order = {
            str(score).strip(): index
            for index, score in enumerate(preferred_scores or [])
            if str(score).strip()
        }

        for index, (score, prob) in enumerate(ranked_scores):
            if score in selected_names or float(prob or 0.0) < threshold:
                continue
            components = cls._parse_score_components(score)
            if not components:
                continue
            total_goals = int(components['total_goals'])
            goal_diff = abs(int(components['goal_diff']))
            winner_goals = int(components['home_goals']) if predicted_outcome_label == '主胜' else int(components['away_goals']) if predicted_outcome_label == '客胜' else int(components['home_goals'])
            bonus = 0.0
            if total_goals not in profile['totals']:
                bonus += 1.4
            if goal_diff not in profile['goal_diffs']:
                bonus += 1.1
            if profile['all_low_templates'] and not cls._is_low_conservative_template(score, predicted_outcome_label):
                bonus += 1.6
            if winner_goals > int(profile['max_winner_goals'] or 0):
                bonus += 1.1
            if total_goals > int(profile['max_total_goals'] or 0):
                bonus += 0.8
            if abs(total_goals - float(profile['avg_total_goals'] or 0.0)) <= 2:
                bonus += 0.4
            elif abs(total_goals - float(profile['avg_total_goals'] or 0.0)) >= 4:
                bonus -= 0.25
            if score in preferred_order:
                bonus += max(0.9, 1.6 - preferred_order[score] * 0.22)
            candidate_value = bonus + float(prob or 0.0) * 8.0 - index * 0.01
            if bonus >= 1.5 and candidate_value > best_value:
                best_candidate = (score, float(prob or 0.0))
                best_value = candidate_value
        return best_candidate, profile

    def build_serie_a_clean_sheet_tail_context(
        self,
        *,
        league_code: Optional[str],
        predicted_outcome_label: str,
        home_lambda: float,
        away_lambda: float,
        over_under: Optional[Dict[str, Any]],
        motivation_risk: Optional[Dict[str, Any]],
        double_pick: bool,
    ) -> Dict[str, Any]:
        motivation = motivation_risk if isinstance(motivation_risk, dict) else {}
        line = self._safe_float((over_under or {}).get('line')) if isinstance(over_under, dict) else None
        over_prob = self._safe_float((over_under or {}).get('over')) if isinstance(over_under, dict) else None
        under_prob = self._safe_float((over_under or {}).get('under')) if isinstance(over_under, dict) else None
        conviction_payload = (over_under or {}).get('conviction') if isinstance(over_under, dict) and isinstance((over_under or {}).get('conviction'), dict) else {}
        conviction_reason = str(conviction_payload.get('reason') or '').strip()
        triggered = bool(
            league_code == 'serie_a'
            and predicted_outcome_label == '客胜'
            and bool(motivation.get('supports_upset'))
            and str(motivation.get('favored_side') or '').strip() == 'away'
            and str(motivation.get('pressure_side') or '').strip() == 'home'
            and home_lambda + away_lambda <= 2.45
            and (
                (over_prob is not None and under_prob is not None and under_prob >= over_prob)
                or bool((over_under or {}).get('ou_neutral'))
            )
        )
        strong_clean_sheet_tail_case = bool(
            triggered
            and home_lambda <= 0.95
            and away_lambda >= 1.35
            and not double_pick
            and over_prob is not None
            and under_prob is not None
            and under_prob > over_prob
        )
        promote_zero_three = bool(
            triggered
            and away_lambda >= 1.35
            and home_lambda <= 1.15
            and line is not None
            and line <= 2.5
            and (
                (over_prob is not None and under_prob is not None and (under_prob - over_prob) >= 0.08)
                or conviction_reason == 'committed'
            )
        )
        return {
            'triggered': triggered,
            'strong_clean_sheet_tail_case': strong_clean_sheet_tail_case,
            'promote_zero_three': promote_zero_three,
            'line': line,
            'over_prob': over_prob,
            'under_prob': under_prob,
            'conviction_reason': conviction_reason,
        }

    def rerank_top_scores(
        self,
        top_scores: List[Tuple[str, float]],
        predicted_outcome_label: str,
        *,
        league_code: Optional[str] = None,
        ranked_probabilities: Optional[List[Tuple[str, float]]] = None,
        home_lambda: float,
        away_lambda: float,
        over_under: Optional[Dict[str, Any]],
        strength_diff: Any,
        confidence: float,
        current_odds: Optional[Dict[str, Any]],
        review_learning: Optional[Dict[str, Any]],
        match_intelligence: Optional[Dict[str, Any]] = None,
        upset_potential: Optional[Dict[str, Any]] = None,
        return_diag: bool = False,
        limit: int = 3,
    ) -> Any:
        strategy = self.strategy_registry.get(league_code)
        if hasattr(strategy, 'review_bias_service') and getattr(strategy, 'review_bias_service', None) is None:
            strategy.review_bias_service = self.review_bias
            if hasattr(strategy, 'config_loader') and getattr(strategy, 'config_loader', None) is not None:
                strategy.config_loader.review_bias_service = self.review_bias

        context = ScoreRerankContext(
            league_code=str(league_code or '').strip(),
            predicted_outcome_label=predicted_outcome_label,
            ranked_probabilities=ranked_probabilities or [],
            home_lambda=home_lambda,
            away_lambda=away_lambda,
            over_under=over_under,
            strength_diff=strength_diff,
            confidence=confidence,
            current_odds=current_odds,
            review_learning=review_learning,
            match_intelligence=match_intelligence,
            upset_potential=upset_potential,
            runtime_context={},
            limit=limit,
        )

        def fallback(ctx: ScoreRerankContext) -> ScoreRerankResult:
            reranked, diag = self._rerank_top_scores_legacy(
                top_scores,
                predicted_outcome_label,
                league_code=ctx.league_code,
                ranked_probabilities=ctx.ranked_probabilities,
                home_lambda=ctx.home_lambda,
                away_lambda=ctx.away_lambda,
                over_under=ctx.over_under,
                strength_diff=ctx.strength_diff,
                confidence=ctx.confidence,
                current_odds=ctx.current_odds,
                review_learning=ctx.review_learning,
                match_intelligence=ctx.match_intelligence,
                upset_potential=ctx.upset_potential,
                return_diag=True,
                limit=ctx.limit,
            )
            return ScoreRerankResult(top_scores=reranked, diag=diag)

        result = strategy.rerank_scores(context, fallback=fallback)

        diag = dict(result.diag or {})
        diag.setdefault('league_strategy', strategy.metadata())

        if return_diag:
            return result.top_scores, diag
        return result.top_scores

    def _rerank_top_scores_legacy(
        self,
        top_scores: List[Tuple[str, float]],
        predicted_outcome_label: str,
        *,
        league_code: Optional[str] = None,
        ranked_probabilities: Optional[List[Tuple[str, float]]] = None,
        home_lambda: float,
        away_lambda: float,
        over_under: Optional[Dict[str, Any]],
        strength_diff: Any,
        confidence: float,
        current_odds: Optional[Dict[str, Any]],
        review_learning: Optional[Dict[str, Any]],
        match_intelligence: Optional[Dict[str, Any]] = None,
        upset_potential: Optional[Dict[str, Any]] = None,
        return_diag: bool = False,
        limit: int = 3,
    ) -> Any:
        scores = [(str(score), float(prob or 0.0)) for score, prob in (top_scores or []) if str(score).strip()]
        ranked_outcomes = [
            (str(label), float(prob or 0.0))
            for label, prob in (ranked_probabilities or [])
            if str(label).strip()
        ]
        primary_probability = 0.0
        secondary_probability = 0.0
        secondary_gap = 1.0
        secondary_label = ''
        if ranked_outcomes:
            primary_probability = float(ranked_outcomes[0][1] or 0.0)
            if len(ranked_outcomes) > 1:
                secondary_label = str(ranked_outcomes[1][0]).strip()
                secondary_probability = float(ranked_outcomes[1][1] or 0.0)
                secondary_gap = max(0.0, primary_probability - secondary_probability)
        double_pick = bool(
            ranked_outcomes
            and len(ranked_outcomes) > 1
            and secondary_probability >= 0.28
            and secondary_gap <= 0.06
        )
        bundesliga_high_variance_cover = bool(
            league_code == 'bundesliga'
            and ranked_outcomes
            and len(ranked_outcomes) > 1
            and secondary_probability >= 0.25
            and secondary_gap <= 0.12
        )
        double_pick = bool(double_pick or bundesliga_high_variance_cover)
        allowed_outcomes = [predicted_outcome_label]
        motivation_risk: Dict[str, Any] = {}
        if isinstance(upset_potential, dict) and isinstance(upset_potential.get('motivation_risk'), dict):
            motivation_risk = upset_potential.get('motivation_risk') or {}
        elif isinstance(match_intelligence, dict):
            motivation = match_intelligence.get('motivation') if isinstance(match_intelligence.get('motivation'), dict) else {}
            if isinstance(motivation.get('risk_signal'), dict):
                motivation_risk = motivation.get('risk_signal') or {}
        context = self.build_three_layer_runtime_context(
            predicted_outcome_label=predicted_outcome_label,
            strength_diff=strength_diff,
            current_odds=current_odds,
            review_learning=review_learning,
        )
        learning = review_learning if isinstance(review_learning, dict) else {}
        score_bias_cfg = self.review_bias.section('score', league_code)
        score_bias = learning.get('score_bias') if isinstance(learning.get('score_bias'), dict) else {}
        fallback_score_bias = score_bias_cfg.get('fallback_score_bias') if isinstance(score_bias_cfg.get('fallback_score_bias'), dict) else {}
        if not bool(score_bias.get('available')) and fallback_score_bias:
            score_bias = dict(fallback_score_bias)
            score_bias.setdefault('available', True)
        motivation_side_map = {'home': '主胜', 'away': '客胜'}
        motivation_pressure_label = motivation_side_map.get(str(motivation_risk.get('pressure_side') or '').strip(), '')
        motivation_min_score = float(score_bias_cfg.get('motivation_risk_min_score') or 8.0)
        away_upset_score_guard = bool(
            predicted_outcome_label == '客胜'
            and bool(motivation_risk.get('supports_upset'))
            and str(motivation_risk.get('favored_side') or '').strip() == 'away'
            and str(motivation_risk.get('pressure_side') or '').strip() == 'home'
            and float(motivation_risk.get('score') or 0.0) >= motivation_min_score
        )
        line = self._safe_float((over_under or {}).get('line')) if isinstance(over_under, dict) else None
        over_prob = self._safe_float((over_under or {}).get('over')) if isinstance(over_under, dict) else None
        under_prob = self._safe_float((over_under or {}).get('under')) if isinstance(over_under, dict) else None
        if double_pick:
            secondary_label = str(ranked_outcomes[1][0]).strip()
            if secondary_label and secondary_label not in allowed_outcomes:
                if not (away_upset_score_guard and secondary_label == '主胜'):
                    allowed_outcomes.append(secondary_label)
        home_price = self._safe_float((((current_odds or {}).get('欧赔') or {}).get('final') or {}).get('home')) if isinstance(current_odds, dict) else None
        away_price = self._safe_float((((current_odds or {}).get('欧赔') or {}).get('final') or {}).get('away')) if isinstance(current_odds, dict) else None
        deep_home_draw_relief = bool(
            predicted_outcome_label == '平局'
            and context.get('handicap_depth_bucket') == 'level_very_deep'
            and motivation_pressure_label == '主胜'
            and bool(motivation_risk.get('supports_upset'))
            and float(motivation_risk.get('score') or 0.0) >= motivation_min_score
            and home_price is not None
            and home_price <= 1.8
            and float(confidence or 0.0) <= 0.47
        )
        open_match_total_threshold = float(score_bias_cfg.get('open_match_total_threshold') or 2.8)
        strong_open_match_total_threshold = float(score_bias_cfg.get('strong_open_match_total_threshold') or max(3.0, open_match_total_threshold))
        open_match = bool(
            (line is not None and line >= 2.75)
            or (over_prob is not None and under_prob is not None and over_prob > under_prob)
            or (home_lambda + away_lambda >= open_match_total_threshold)
        )
        low_tempo_guard = bool(
            line is not None and line <= 2.75 and over_prob is not None and under_prob is not None and under_prob - over_prob >= 0.06
        )
        ou_market_signal = self.extract_over_under_market_signal(current_odds) if isinstance(current_odds, dict) else {'available': False}
        ou_signal_names = {
            str(item).strip()
            for item in (ou_market_signal.get('signals') or [])
            if str(item).strip()
        }
        model_draw_attribution = match_intelligence.get('model_draw_attribution') if isinstance(match_intelligence, dict) and isinstance(match_intelligence.get('model_draw_attribution'), dict) else {}
        score_serie_a_away_relief_cfg = score_bias_cfg.get('serie_a_away_relief') if isinstance(score_bias_cfg.get('serie_a_away_relief'), dict) else {}
        conviction_payload = (over_under or {}).get('conviction') if isinstance(over_under, dict) and isinstance((over_under or {}).get('conviction'), dict) else {}
        conviction_reason = str(conviction_payload.get('reason') or '').strip()
        serie_a_clean_sheet_tail_context = self.build_serie_a_clean_sheet_tail_context(
            league_code=league_code,
            predicted_outcome_label=predicted_outcome_label,
            home_lambda=home_lambda,
            away_lambda=away_lambda,
            over_under=over_under,
            motivation_risk=motivation_risk,
            double_pick=double_pick,
        )
        serie_a_away_relief_score_case = bool(
            predicted_outcome_label == '客胜'
            and league_code == 'serie_a'
            and score_serie_a_away_relief_cfg.get('enabled', True)
            and bool(motivation_risk.get('supports_upset'))
            and str(motivation_risk.get('favored_side') or '').strip() == 'away'
            and str(motivation_risk.get('pressure_side') or '').strip() == 'home'
            and float(motivation_risk.get('score') or 0.0) >= float(score_serie_a_away_relief_cfg.get('min_risk_score') or 14.0)
            and context.get('handicap_depth_bucket') in {
                str(item).strip()
                for item in (score_serie_a_away_relief_cfg.get('allowed_buckets') or ['level_medium'])
                if str(item).strip()
            }
            and str(context.get('euro_support_bucket') or '').strip() in {
                str(item).strip()
                for item in (score_serie_a_away_relief_cfg.get('allowed_euro_support_buckets') or ['draw_guarded'])
                if str(item).strip()
            }
            and str(ou_market_signal.get('goal_pressure') or '').strip() in {
                str(item).strip()
                for item in (score_serie_a_away_relief_cfg.get('allowed_goal_pressures') or ['under'])
                if str(item).strip()
            }
        )
        serie_a_soft_away_template_case = bool(
            predicted_outcome_label == '客胜'
            and league_code == 'serie_a'
            and not bool(motivation_risk.get('supports_upset'))
            and double_pick
            and secondary_label == '主胜'
            and secondary_gap <= 0.012
            and float(confidence or 0.0) <= 0.37
            and not open_match
            and context.get('handicap_depth_bucket') == 'level_medium'
            and str(context.get('euro_support_bucket') or '').strip() == 'market_opposes'
            and line is not None
            and line <= 2.5
            and over_prob is not None
            and under_prob is not None
            and under_prob > over_prob
        )
        serie_a_away_tail_coverage_case = bool(
            predicted_outcome_label == '客胜'
            and league_code == 'serie_a'
            and away_upset_score_guard
            and float(confidence or 0.0) <= 0.44
            and not open_match
            and line is not None
            and line <= 2.5
            and over_prob is not None
            and under_prob is not None
            and under_prob >= over_prob
            and context.get('handicap_depth_bucket') in {'level_medium', 'level_deep', 'level_very_deep'}
        )
        serie_a_soft_draw_coverage_case = bool(
            predicted_outcome_label == '平局'
            and league_code == 'serie_a'
            and not bool(motivation_risk.get('supports_upset'))
            and double_pick
            and secondary_label == '主胜'
            and secondary_gap <= 0.04
            and float(confidence or 0.0) <= 0.41
            and not open_match
            and context.get('handicap_depth_bucket') == 'level_medium'
            and str(context.get('euro_support_bucket') or '').strip() == 'draw_soft'
            and line is not None
            and line <= 2.5
            and over_prob is not None
            and under_prob is not None
            and under_prob > over_prob
            and home_price is not None
            and away_price is not None
            and away_price < home_price
        )
        shallow_market_guard = bool(
            context.get('handicap_depth_bucket') in {'level_ball', 'level_shallow'}
            and float(confidence or 0.0) <= 0.52
            and primary_probability <= 0.52
            and secondary_gap <= 0.08
        )
        fragile_euro_support = str(context.get('euro_support_bucket') or '').strip() in {
            'market_opposes', 'draw_guarded', 'draw_live', 'draw_soft', 'unknown'
        }
        fragile_home_score_guard = bool(
            predicted_outcome_label == '主胜'
            and sum(
                int(flag)
                for flag in (
                    secondary_gap <= 0.08,
                    open_match,
                    context.get('scenario_name') == 'strong_home_shallow_line',
                    bool(motivation_risk.get('supports_upset')) and motivation_pressure_label == '客胜',
                    shallow_market_guard,
                    fragile_euro_support,
                )
            ) >= 2
            and not (
                double_pick
                and low_tempo_guard
                and not open_match
                and motivation_pressure_label != '客胜'
            )
        )
        if bool(motivation_risk.get('supports_upset')) and float(motivation_risk.get('score') or 0.0) >= motivation_min_score:
            if predicted_outcome_label != '平局' and '平局' not in allowed_outcomes:
                allowed_outcomes.append('平局')
            if (
                predicted_outcome_label != '平局'
                and motivation_pressure_label
                and motivation_pressure_label not in allowed_outcomes
                and not (away_upset_score_guard and motivation_pressure_label == '主胜')
            ):
                allowed_outcomes.append(motivation_pressure_label)
            if deep_home_draw_relief and motivation_pressure_label not in allowed_outcomes:
                allowed_outcomes.append(motivation_pressure_label)
        if serie_a_away_relief_score_case:
            allowed_outcomes = ['客胜'] + (['平局'] if score_serie_a_away_relief_cfg.get('draw_as_coverage_only', True) else [])
        elif serie_a_soft_away_template_case:
            allowed_outcomes = ['客胜', '平局']
        elif serie_a_away_tail_coverage_case:
            allowed_outcomes = ['客胜', '平局']
        elif serie_a_soft_draw_coverage_case:
            allowed_outcomes = ['平局', '客胜']
        directional_scores = [
            (score, prob)
            for score, prob in scores
            if any(self._score_matches_outcome(score, outcome) for outcome in allowed_outcomes)
        ]
        adjusted = dict(directional_scores)
        signals: List[str] = []
        filtered_out_count = len(scores) - len(directional_scores)
        if filtered_out_count > 0:
            signals.append('score-direction-filter')
        if double_pick:
            signals.append('score-double-pick')
        if bundesliga_high_variance_cover:
            signals.append('score-bundesliga-high-variance-cover')
        if context.get('scenario_name') == 'strong_home_shallow_line' and predicted_outcome_label == '主胜':
            for score, factor in {'1-0': 0.92, '2-0': 0.88, '3-0': 0.8, '2-1': 1.16, '3-1': 1.08}.items():
                if score in adjusted:
                    adjusted[score] *= factor
            signals.append('score-three-layer-strong_home_shallow_line')
        if fragile_home_score_guard:
            for score, factor in {'1-0': 0.72, '2-0': 0.82, '2-1': 1.16, '1-1': 1.14, '1-2': 1.16, '0-1': 1.08}.items():
                if score in adjusted:
                    adjusted[score] *= factor
            if low_tempo_guard:
                for score, factor in {'1-0': 1.03, '1-1': 1.06, '1-2': 0.96, '2-1': 0.98}.items():
                    if score in adjusted:
                        adjusted[score] *= factor
            signals.append('score-fragile-home-template-rebalance')
        low_total_penalty = float(score_bias.get('recommended_low_total_penalty') or 0.0)
        home_open_template = score_bias_cfg.get('home_open_template') if isinstance(score_bias_cfg.get('home_open_template'), dict) else {}
        away_open_template = score_bias_cfg.get('away_open_template') if isinstance(score_bias_cfg.get('away_open_template'), dict) else {}
        draw_open_template = score_bias_cfg.get('draw_open_template') if isinstance(score_bias_cfg.get('draw_open_template'), dict) else {}
        if predicted_outcome_label == '主胜' and open_match:
            home_template = {
                '1-0': max(0.72, float(home_open_template.get('1-0') or 0.88) - low_total_penalty),
                '2-0': max(0.8, float(home_open_template.get('2-0') or 0.94) - low_total_penalty * 0.5),
                '2-1': float(home_open_template.get('2-1') or 1.07) + low_total_penalty,
                '3-1': float(home_open_template.get('3-1') or 1.05) + low_total_penalty * 0.7,
                '3-0': float(home_open_template.get('3-0') or 0.94),
            }
            if fragile_home_score_guard:
                home_template['1-0'] = min(home_template['1-0'], 0.7)
                home_template['2-0'] = min(home_template['2-0'], 0.78)
                home_template['2-1'] = max(home_template['2-1'], 1.18)
                home_template['3-1'] = max(home_template['3-1'], 1.16)
                if '1-1' in adjusted:
                    adjusted['1-1'] *= 1.08
                if '1-2' in adjusted:
                    adjusted['1-2'] *= 1.12
            if home_lambda + away_lambda >= strong_open_match_total_threshold:
                home_template['3-0'] = max(home_template['3-0'], 1.04)
                home_template['3-1'] = max(home_template['3-1'], 1.14)
            for score, factor in home_template.items():
                if score in adjusted:
                    adjusted[score] *= factor
            signals.append('score-template-cap')
        if predicted_outcome_label == '客胜' and open_match:
            away_template = {
                '0-1': max(0.76, float(away_open_template.get('0-1') or 0.88) - low_total_penalty),
                '0-2': max(0.84, float(away_open_template.get('0-2') or 0.95) - low_total_penalty * 0.4),
                '1-2': float(away_open_template.get('1-2') or 1.07) + low_total_penalty,
                '1-3': float(away_open_template.get('1-3') or 1.05) + low_total_penalty * 0.7,
                '0-3': float(away_open_template.get('0-3') or 0.96),
            }
            if home_lambda + away_lambda >= strong_open_match_total_threshold:
                away_template['0-3'] = max(away_template['0-3'], 1.04)
                away_template['1-3'] = max(away_template['1-3'], 1.14)
            for score, factor in away_template.items():
                if score in adjusted:
                    adjusted[score] *= factor
            signals.append('score-template-cap')
        if predicted_outcome_label == '平局' and open_match:
            for score, factor in {
                '0-0': float(draw_open_template.get('0-0') or 0.82),
                '1-1': float(draw_open_template.get('1-1') or 0.9),
                '2-2': float(draw_open_template.get('2-2') or 1.14),
                '3-3': float(draw_open_template.get('3-3') or 1.04),
            }.items():
                if score in adjusted:
                    adjusted[score] *= factor
            if deep_home_draw_relief:
                for score, factor in {
                    '0-0': 0.8,
                    '1-1': 0.88,
                    '1-0': 1.16,
                    '2-0': 1.18,
                    '2-1': 1.12,
                }.items():
                    if score in adjusted:
                        adjusted[score] *= factor
                signals.append('score-deep-home-draw-relief')
            signals.append('score-template-cap')
        if low_tempo_guard:
            if predicted_outcome_label == '主胜':
                for score, factor in {'3-1': 0.86, '3-0': 0.9, '2-1': 0.96, '1-0': 1.04}.items():
                    if score in adjusted:
                        adjusted[score] *= factor
            elif predicted_outcome_label == '客胜':
                for score, factor in {'1-3': 0.86, '0-3': 0.9, '1-2': 0.96, '0-1': 1.04}.items():
                    if score in adjusted:
                        adjusted[score] *= factor
            elif predicted_outcome_label == '平局' and not open_match:
                for score, factor in {'2-2': 0.84, '3-3': 0.76, '1-1': 1.04, '0-0': 1.03}.items():
                    if score in adjusted:
                        adjusted[score] *= factor
            signals.append('score-market-low-tempo-guard')
        la_liga_shallow_draw_template_case = bool(
            league_code == 'la_liga'
            and predicted_outcome_label == '平局'
            and context.get('handicap_depth_bucket') in {'level_ball', 'level_shallow', 'level_medium'}
            and not open_match
            and low_tempo_guard
            and float(confidence or 0.0) <= 0.46
        )
        la_liga_side_template_lean = ''
        if la_liga_shallow_draw_template_case:
            if double_pick and secondary_label in {'主胜', '客胜'}:
                la_liga_side_template_lean = secondary_label
            elif home_price is not None and away_price is not None and abs(home_price - away_price) >= 0.12:
                la_liga_side_template_lean = '主胜' if home_price < away_price else '客胜'
            for score, factor in {
                '0-0': 0.72,
                '1-1': 0.82,
                '2-2': 0.9,
            }.items():
                if score in adjusted:
                    adjusted[score] *= factor
            if la_liga_side_template_lean == '主胜':
                for score, factor in {'1-0': 1.18, '2-1': 1.12, '2-0': 1.05, '0-1': 0.94}.items():
                    if score in adjusted:
                        adjusted[score] *= factor
            elif la_liga_side_template_lean == '客胜':
                for score, factor in {'0-1': 1.18, '1-2': 1.12, '0-2': 1.05, '1-0': 0.94}.items():
                    if score in adjusted:
                        adjusted[score] *= factor
            else:
                for score, factor in {'1-0': 1.08, '0-1': 1.08, '2-1': 1.04, '1-2': 1.04}.items():
                    if score in adjusted:
                        adjusted[score] *= factor
            signals.append('score-la-liga-shallow-draw-template-rebalance')
        if shallow_market_guard:
            if predicted_outcome_label == '主胜':
                for score, factor in {'3-0': 0.84, '3-1': 0.88, '2-0': 0.95, '2-1': 1.03, '1-0': 1.04}.items():
                    if score in adjusted:
                        adjusted[score] *= factor
            elif predicted_outcome_label == '客胜':
                for score, factor in {'0-3': 0.84, '1-3': 0.88, '0-2': 0.95, '1-2': 1.03, '0-1': 1.04}.items():
                    if score in adjusted:
                        adjusted[score] *= factor
            signals.append('score-market-shallow-cap')
        bundesliga_deep_favorite_cfg = score_bias_cfg.get('deep_favorite_ceiling_relief') if isinstance(score_bias_cfg.get('deep_favorite_ceiling_relief'), dict) else {}
        bundesliga_deep_direction_cfg = (
            bundesliga_deep_favorite_cfg.get('home')
            if predicted_outcome_label == '主胜'
            else bundesliga_deep_favorite_cfg.get('away')
            if predicted_outcome_label == '客胜'
            else {}
        ) if isinstance(bundesliga_deep_favorite_cfg, dict) else {}
        bundesliga_tail_relief_cfg = (
            bundesliga_deep_direction_cfg.get('tail_relief')
            if isinstance(bundesliga_deep_direction_cfg, dict) and isinstance(bundesliga_deep_direction_cfg.get('tail_relief'), dict)
            else {}
        )
        bundesliga_under_guard_cfg = bundesliga_deep_favorite_cfg.get('under_guard') if isinstance(bundesliga_deep_favorite_cfg.get('under_guard'), dict) else {}
        bundesliga_under_guard_direction_cfg = (
            bundesliga_under_guard_cfg.get('home')
            if predicted_outcome_label == '主胜'
            else bundesliga_under_guard_cfg.get('away')
            if predicted_outcome_label == '客胜'
            else {}
        ) if isinstance(bundesliga_under_guard_cfg, dict) else {}
        bundesliga_deep_allowed_buckets = {
            str(item).strip()
            for item in (bundesliga_deep_favorite_cfg.get('allowed_buckets') or [])
            if str(item).strip()
        }
        under_edge = (
            float(under_prob or 0.0) - float(over_prob or 0.0)
            if over_prob is not None and under_prob is not None
            else None
        )
        bundesliga_direction_min_confidence = float(
            bundesliga_deep_direction_cfg.get('min_confidence')
            if isinstance(bundesliga_deep_direction_cfg, dict) and bundesliga_deep_direction_cfg.get('min_confidence') is not None
            else bundesliga_deep_favorite_cfg.get('min_confidence') or 0.44
        )
        bundesliga_direction_max_under_edge = float(
            bundesliga_deep_direction_cfg.get('max_under_edge')
            if isinstance(bundesliga_deep_direction_cfg, dict) and bundesliga_deep_direction_cfg.get('max_under_edge') is not None
            else bundesliga_deep_favorite_cfg.get('max_under_edge') or 0.03
        )
        bundesliga_deep_favorite_case = bool(
            league_code == 'bundesliga'
            and predicted_outcome_label in {'主胜', '客胜'}
            and bundesliga_deep_favorite_cfg.get('enabled', True)
            and isinstance(bundesliga_deep_direction_cfg, dict)
            and context.get('handicap_depth_bucket') in bundesliga_deep_allowed_buckets
            and not double_pick
            and float(confidence or 0.0) >= bundesliga_direction_min_confidence
            and secondary_gap >= float(bundesliga_deep_favorite_cfg.get('min_secondary_gap') or 0.075)
            and home_lambda + away_lambda >= float(bundesliga_deep_favorite_cfg.get('min_total_lambda') or 2.75)
            and line is not None
            and line >= float(bundesliga_deep_favorite_cfg.get('min_line') or 2.75)
            and not low_tempo_guard
            and (under_edge is None or under_edge <= bundesliga_direction_max_under_edge)
        )
        bundesliga_deep_under_guard_case = bool(
            league_code == 'bundesliga'
            and predicted_outcome_label in {'主胜', '客胜'}
            and bundesliga_under_guard_cfg.get('enabled', True)
            and isinstance(bundesliga_under_guard_direction_cfg, dict)
            and context.get('handicap_depth_bucket') in bundesliga_deep_allowed_buckets
            and not double_pick
            and line is not None
            and line >= float(bundesliga_under_guard_cfg.get('min_line') or 3.0)
            and line <= float(bundesliga_under_guard_cfg.get('max_line') or 99.0)
            and under_edge is not None
            and under_edge >= float(bundesliga_under_guard_cfg.get('min_under_edge') or 0.08)
        )
        preferred_coverage_scores = None
        if serie_a_away_relief_score_case or serie_a_soft_away_template_case or serie_a_away_tail_coverage_case or serie_a_soft_draw_coverage_case:
            preferred_coverage_scores = score_serie_a_away_relief_cfg.get('preferred_coverage_scores')
        if bundesliga_deep_under_guard_case:
            for score, factor in {
                str(name).strip(): float(value)
                for name, value in (bundesliga_under_guard_direction_cfg.get('template_factors') or {}).items()
                if str(name).strip()
            }.items():
                if score in adjusted:
                    adjusted[score] *= factor
            signals.append('score-bundesliga-deep-favorite-under-guard')
        elif bundesliga_deep_favorite_case:
            for score, factor in {
                str(name).strip(): float(value)
                for name, value in (bundesliga_deep_direction_cfg.get('template_factors') or {}).items()
                if str(name).strip()
            }.items():
                if score in adjusted:
                    adjusted[score] *= factor
            if (
                predicted_outcome_label == '客胜'
                and bundesliga_tail_relief_cfg.get('enabled', True)
                and line is not None
                and line >= float(bundesliga_tail_relief_cfg.get('min_line') or 3.25)
            ):
                for score, factor in {
                    str(name).strip(): float(value)
                    for name, value in (bundesliga_tail_relief_cfg.get('template_factors') or {}).items()
                    if str(name).strip()
                }.items():
                    if score in adjusted:
                        adjusted[score] *= factor
                signals.append('score-bundesliga-away-tail-relief')
                preferred_coverage_scores = bundesliga_tail_relief_cfg.get('preferred_coverage_scores') or bundesliga_deep_direction_cfg.get('preferred_coverage_scores') or preferred_coverage_scores
            else:
                preferred_coverage_scores = bundesliga_deep_direction_cfg.get('preferred_coverage_scores') or preferred_coverage_scores
            signals.append('score-bundesliga-deep-favorite-ceiling-relief')
        if serie_a_away_relief_score_case:
            for score, factor in {
                str(name).strip(): float(value)
                for name, value in (score_serie_a_away_relief_cfg.get('template_factors') or {}).items()
                if str(name).strip()
            }.items():
                if score in adjusted:
                    adjusted[score] *= factor
            signals.append('score-serie-a-away-relief-template-rebalance')
        elif serie_a_soft_away_template_case:
            for score, factor in {
                '0-0': 0.66,
                '1-1': 0.8,
                '0-1': 1.14,
                '0-2': 1.24,
                '1-2': 1.3,
            }.items():
                if score in adjusted:
                    adjusted[score] *= factor
            signals.append('score-serie-a-soft-away-template-rebalance')
        elif serie_a_soft_draw_coverage_case:
            for score, factor in {
                '0-0': 0.82,
                '1-1': 0.9,
                '0-1': 1.12,
                '0-2': 1.18,
                '1-2': 1.24,
                '1-0': 0.8,
                '2-0': 0.74,
                '2-1': 0.86,
            }.items():
                if score in adjusted:
                    adjusted[score] *= factor
            signals.append('score-serie-a-soft-draw-coverage-rebalance')
        serie_a_clean_sheet_tail_case = bool(
            serie_a_clean_sheet_tail_context.get('triggered')
            and '1-2' in adjusted
        )
        if serie_a_clean_sheet_tail_case:
            strong_clean_sheet_tail_case = bool(serie_a_clean_sheet_tail_context.get('strong_clean_sheet_tail_case'))
            clean_sheet_factors = {
                '1-1': 0.84 if strong_clean_sheet_tail_case else 0.88,
                '0-0': 0.9 if strong_clean_sheet_tail_case else 0.92,
                '1-2': 0.86 if strong_clean_sheet_tail_case else 0.9,
                '0-2': 1.24 if strong_clean_sheet_tail_case else 1.18,
                '0-1': 1.06 if strong_clean_sheet_tail_case else 1.04,
            }
            promote_zero_three = bool(serie_a_clean_sheet_tail_context.get('promote_zero_three'))
            if promote_zero_three:
                clean_sheet_factors.update({
                    '0-3': 1.2 if strong_clean_sheet_tail_case else 1.16,
                    '1-3': 0.92 if strong_clean_sheet_tail_case else 0.96,
                    '0-2': 1.18 if strong_clean_sheet_tail_case else 1.12,
                })
            for score, factor in clean_sheet_factors.items():
                if score in adjusted:
                    adjusted[score] *= factor
            signals.append('score-serie-a-clean-sheet-tail-rebalance')
            if strong_clean_sheet_tail_case:
                signals.append('score-serie-a-strong-clean-sheet-tail-rebalance')
            if promote_zero_three:
                signals.append('score-serie-a-zero-three-tail-push')
        if self._apply_review_score_correction(
            adjusted,
            predicted_outcome_label=predicted_outcome_label,
            score_bias=score_bias,
            open_match=open_match,
        ):
            signals.append('score-review-conservative-correction')
        handicap_bucket_label = self._resolve_runtime_handicap_bucket_label(
            current_odds=current_odds,
            context=context,
        )
        template_bias_cfg = self._resolve_score_template_bias_cfg(
            score_bias_cfg=score_bias_cfg,
            league_code=league_code,
            handicap_bucket_label=handicap_bucket_label,
            predicted_outcome_label=predicted_outcome_label,
        )
        template_bias_diag = self._apply_score_template_bias_cfg(
            adjusted,
            cfg=template_bias_cfg,
        )
        if template_bias_diag.get('applied'):
            signals.append(
                f"score-template-bias:{league_code}:{handicap_bucket_label}:{predicted_outcome_label}"
            )
        template_bias_preferred_scores = [
            str(score).strip()
            for score in (template_bias_diag.get('preferred_scores') or [])
            if str(score).strip()
        ]
        template_bias_deprioritized_scores = {
            str(score).strip()
            for score in (template_bias_diag.get('deprioritized_scores') or [])
            if str(score).strip()
        }
        if template_bias_preferred_scores:
            preferred_coverage_scores = template_bias_preferred_scores
        ranked_adjusted = sorted(self._rescale_score_list(list(adjusted.items())), key=lambda item: item[1], reverse=True)
        league_ou_learning = {}
        if isinstance(over_under, dict) and isinstance(over_under.get('league_learning'), dict):
            league_ou_learning = over_under.get('league_learning') or {}
        market_payload = over_under.get('market') if isinstance(over_under, dict) and isinstance(over_under.get('market'), dict) else {}
        market_initial = market_payload.get('initial') if isinstance(market_payload.get('initial'), dict) else {}
        market_final = market_payload.get('final') if isinstance(market_payload.get('final'), dict) else {}
        market_initial_line = self._safe_float(market_initial.get('line'))
        market_final_line = self._safe_float(market_final.get('line'))
        target_limit = max(2 if double_pick else 1, int(limit or 3))
        reranked = list(ranked_adjusted[:target_limit])
        coverage_profile = self._build_score_selection_profile(reranked, predicted_outcome_label=predicted_outcome_label)
        coverage_expansion_strength = float(score_bias.get('recommended_score_coverage_expansion') or 0.0)
        coverage_expansion_rate = float(score_bias.get('coverage_expansion_rate') or 0.0)
        if serie_a_soft_away_template_case:
            coverage_expansion_strength = max(coverage_expansion_strength, 0.08)
        elif serie_a_away_tail_coverage_case:
            coverage_expansion_strength = max(coverage_expansion_strength, 0.08)
        elif serie_a_soft_draw_coverage_case:
            coverage_expansion_strength = max(coverage_expansion_strength, 0.06)
        coverage_expansion_applied = False
        coverage_candidate = None
        if bundesliga_deep_favorite_case:
            coverage_expansion_strength = max(
                coverage_expansion_strength,
                float(bundesliga_deep_favorite_cfg.get('coverage_expansion_strength') or 0.08),
            )
        if (
            target_limit >= 3
            and coverage_profile.get('needs_expansion')
            and (
                coverage_expansion_rate >= 0.18
                or coverage_expansion_strength >= 0.03
                or serie_a_soft_away_template_case
                or serie_a_away_tail_coverage_case
                or serie_a_soft_draw_coverage_case
                or bundesliga_deep_favorite_case
            )
        ):
            coverage_candidate, coverage_profile = self._pick_coverage_expansion_candidate(
                ranked_adjusted,
                reranked,
                predicted_outcome_label=predicted_outcome_label,
                expansion_strength=coverage_expansion_strength,
                preferred_scores=preferred_coverage_scores,
            )
            if coverage_candidate:
                if len(reranked) >= target_limit:
                    reranked = reranked[:-1]
                reranked.append(coverage_candidate)
                reranked = sorted(self._rescale_score_list(reranked), key=lambda item: item[1], reverse=True)[:target_limit]
                if (
                    (serie_a_soft_away_template_case or serie_a_away_tail_coverage_case)
                    and coverage_candidate[0] in {'1-2', '0-2'}
                    and any(score == '0-0' for score, _prob in reranked)
                    and any(score == '0-1' for score, _prob in reranked)
                ):
                    reranked = sorted(
                        reranked,
                        key=lambda item: (
                            0 if item[0] == '0-1' else 1 if item[0] == coverage_candidate[0] else 2,
                            -float(item[1] or 0.0),
                        ),
                    )[:target_limit]
                    signals.append('score-serie-a-soft-away-coverage-priority')
                if (
                    serie_a_soft_draw_coverage_case
                    and coverage_candidate[0] in {'1-2', '0-2', '0-1'}
                    and any(score == '0-0' for score, _prob in reranked)
                ):
                    reranked = sorted(
                        reranked,
                        key=lambda item: (
                            0 if item[0] == '0-0' else 1 if item[0] == coverage_candidate[0] else 2 if item[0] == '1-1' else 3,
                            -float(item[1] or 0.0),
                        ),
                    )[:target_limit]
                    signals.append('score-serie-a-soft-draw-coverage-priority')
                if (
                    bundesliga_deep_favorite_case
                    and coverage_candidate[0] in {
                        str(item).strip()
                        for item in (preferred_coverage_scores or [])
                        if str(item).strip()
                    }
                ):
                    conservative_scores = {
                        str(item).strip()
                        for item in (bundesliga_deep_direction_cfg.get('conservative_scores') or [])
                        if str(item).strip()
                    }
                    lead_score = next(
                        (
                            score for score, _prob in reranked
                            if score not in conservative_scores and score != coverage_candidate[0]
                        ),
                        coverage_candidate[0],
                    )
                    reranked = sorted(
                        reranked,
                        key=lambda item: (
                            0 if item[0] == lead_score else 1 if item[0] == coverage_candidate[0] else 2 if item[0] in conservative_scores else 3,
                            -float(item[1] or 0.0),
                        ),
                    )[:target_limit]
                    signals.append('score-bundesliga-deep-favorite-coverage-priority')
                if template_bias_preferred_scores:
                    promoted = next(
                        ((score, prob) for score, prob in ranked_adjusted if score in template_bias_preferred_scores),
                        None,
                    )
                    if promoted and promoted[0] not in {score for score, _prob in reranked}:
                        replacement_target = next(
                            (score for score, _prob in reranked if score in template_bias_deprioritized_scores),
                            reranked[-1][0] if reranked else '',
                        )
                        replaced = False
                        reordered = []
                        for score, prob in reranked:
                            if not replaced and replacement_target and score == replacement_target:
                                reordered.append((promoted[0], float(promoted[1] or 0.0)))
                                replaced = True
                                continue
                            if score != promoted[0]:
                                reordered.append((score, prob))
                        if not replaced:
                            reordered.append((promoted[0], float(promoted[1] or 0.0)))
                        reranked = self._rescale_score_list(reordered)
                coverage_expansion_applied = True
                signals.append('score-review-coverage-expansion')
        if template_bias_preferred_scores and reranked:
            preferred_order = {
                score: index for index, score in enumerate(template_bias_preferred_scores)
            }
            if any(score in preferred_order for score, _prob in reranked):
                reranked = sorted(
                    self._rescale_score_list(reranked),
                    key=lambda item: (
                        0 if item[0] in preferred_order else 2 if item[0] in template_bias_deprioritized_scores else 1,
                        preferred_order.get(item[0], 999),
                        -float(item[1] or 0.0),
                    ),
                )[:target_limit]
                signals.append('score-template-bias-coverage-priority')
        tail_rescue_candidates = [
            score for score in template_bias_preferred_scores
            if score in {str(name).strip() for name, _prob in reranked}
        ]
        diag = {
            'applied': reranked != scores[: len(reranked)],
            'signals': list(dict.fromkeys(signals)),
            'scenario_name': context.get('scenario_name'),
            'handicap_depth_bucket': context.get('handicap_depth_bucket'),
            'open_match': open_match,
            'low_tempo_guard': low_tempo_guard,
            'confidence': float(confidence or 0.0),
            'filtered_out_count': filtered_out_count,
            'allowed_outcomes': allowed_outcomes,
            'double_pick': double_pick,
            'tail_rescue_candidates': tail_rescue_candidates,
            'motivation_risk': {
                'available': bool(isinstance(motivation_risk, dict) and motivation_risk.get('available')),
                'supports_upset': bool(isinstance(motivation_risk, dict) and motivation_risk.get('supports_upset')),
                'pressure_side': str(motivation_risk.get('pressure_side') or '') if isinstance(motivation_risk, dict) else '',
                'score': float(motivation_risk.get('score') or 0.0) if isinstance(motivation_risk, dict) else 0.0,
            },
            'secondary_gap': secondary_gap,
            'secondary_label': secondary_label,
            'secondary_probability': secondary_probability,
            'line': line,
            'over_prob': over_prob,
            'under_prob': under_prob,
            'market_initial_line': market_initial_line,
            'market_final_line': market_final_line,
            'league_ou_learning': dict(league_ou_learning or {}),
            'ranked_adjusted': list(ranked_adjusted),
            'coverage_profile': {
                'same_total_layer': bool(coverage_profile.get('same_total_layer')),
                'same_goal_margin': bool(coverage_profile.get('same_goal_margin')),
                'all_low_templates': bool(coverage_profile.get('all_low_templates')),
                'needs_expansion': bool(coverage_profile.get('needs_expansion')),
            },
            'coverage_expansion_applied': coverage_expansion_applied,
            'coverage_expansion_candidate': coverage_candidate[0] if coverage_candidate else None,
        }
        if return_diag:
            return reranked, diag
        return reranked
