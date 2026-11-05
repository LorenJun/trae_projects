"""模块说明：负责胜平负概率后处理、比分分布、大小球和凯利结果装配。"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from domain.draw_risk import assess_draw_risk
from domain.draw_research import draw_observation
from domain.market_quality import assess_full_real_market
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


from domain.postprocess_common import OUTCOME_LABELS


from domain.postprocess_utils import _PostprocessUtilsMixin
from domain.postprocess_score_fusion import _ScoreFusionMixin
from domain.postprocess_market import _MarketAnalysisMixin
from domain.postprocess_kelly import _KellyMixin
from domain.postprocess_ou_signal import _OverUnderSignalMixin
from domain.postprocess_memory import _MemoryExplanationMixin
from domain.postprocess_review_adjust import _ReviewAdjustMixin
from domain.postprocess_score_rerank import _ScoreRerankMixin
from domain.betting_decision import apply_betting_decision
from domain.selection_policy import apply_selection_policy
from domain.score_bucket import build_score_bucket
from domain.upset_alert import build_important_upset_alert


class PredictionPostprocessService(_PostprocessUtilsMixin, _ScoreFusionMixin, _MarketAnalysisMixin, _KellyMixin, _OverUnderSignalMixin, _MemoryExplanationMixin, _ReviewAdjustMixin, _ScoreRerankMixin):
    def __init__(self, league_config: Dict[str, Dict[str, Any]], base_dir: Optional[str] = None):
        self.league_config = league_config
        self.base_dir = base_dir
        self.review_bias = ReviewBiasService(league_config, base_dir)
        self.strategy_registry = LeagueStrategyRegistry

    def build_prediction_result(
        self,
        *,
        match_id: str,
        home_team: str,
        away_team: str,
        league_code: str,
        match_date: str,
        match_time: str,
        ranked_probabilities: List[Tuple[str, float]],
        confidence: float,
        top_scores: List[Tuple[str, float]],
        total_goals: Dict[str, Any],
        home_lambda: float,
        away_lambda: float,
        over_under: Dict[str, Any],
        staking: Dict[str, Any],
        strength_diff: float,
        home_strength: Dict[str, Any],
        away_strength: Dict[str, Any],
        upset_potential: Dict[str, Any],
        match_intelligence: Dict[str, Any],
        historical_odds_reference: Dict[str, Any],
        fusion_result: Dict[str, Any],
        final_probabilities: Dict[str, float],
        applied_model_weights: Dict[str, Any],
        realtime: Dict[str, Any],
        analysis_context: Dict[str, Any],
        runtime_profile: Dict[str, Any],
        league_model_profile: Optional[Dict[str, Any]] = None,
        league_strategy: Optional[Dict[str, Any]] = None,
        market_specialization: Optional[Dict[str, Any]] = None,
        retrieved_memory: Optional[Dict[str, Any]] = None,
        current_odds: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        league_name = self.league_config[league_code]['name']
        memory_explanation = self.build_retrieved_memory_explanation(retrieved_memory)
        live_betting_advice = ''
        if isinstance(retrieved_memory, dict):
            summary = retrieved_memory.get('summary') if isinstance(retrieved_memory.get('summary'), dict) else {}
            live_market_followup = summary.get('live_market_followup') if isinstance(summary.get('live_market_followup'), dict) else {}
            live_betting_advice = str(live_market_followup.get('advice') or '').strip()
        if not live_betting_advice:
            market_gate = assess_full_real_market(current_odds)
            if not market_gate.get('passed'):
                missing = '、'.join(market_gate.get('missing_markets') or []) or '真实盘口'
                live_betting_advice = f'临场建议: {missing}未完整确认，禁止形成正式投注结论。'
            else:
                live_betting_advice = (
                    '临场建议: 暂无达到历史样本门槛的同向变盘信号，维持低仓观察；'
                    '若欧赔、亚值与大小球出现反向背离则回避。'
                )
        resolved_market_specialization = (
            market_specialization
            if isinstance(market_specialization, dict)
            else analysis_context.get('market_specialization')
            if isinstance(analysis_context.get('market_specialization'), dict)
            else realtime.get('context_applied', {}).get('market_specialization')
            if isinstance(realtime.get('context_applied', {}).get('market_specialization'), dict)
            else {}
        )
        market_specialization_meta = (
            resolved_market_specialization.get('market_specialization')
            if isinstance(resolved_market_specialization.get('market_specialization'), dict)
            else {}
        )
        market_grade = str(market_specialization_meta.get('matched_rule_grade') or market_specialization_meta.get('grade') or '').strip()
        recommended_market = str(market_specialization_meta.get('primary_market') or '').strip()
        market_secondary = [
            str(item).strip()
            for item in (market_specialization_meta.get('secondary_markets') or [])
            if str(item).strip()
        ]
        market_note = str(
            market_specialization_meta.get('matched_rule_note')
            or market_specialization_meta.get('downgrade_note')
            or market_specialization_meta.get('summary')
            or ''
        ).strip()
        prediction = ranked_probabilities[0][0] if ranked_probabilities else '平局'
        probability_key = {'主胜': 'home_win', '平局': 'draw', '客胜': 'away_win'}.get(prediction)
        probability_confidence = (
            float(final_probabilities.get(probability_key) or 0.0)
            if probability_key and isinstance(final_probabilities, dict)
            else 0.0
        )
        result = {
            'match_id': str(match_id or ''),
            'home_team': home_team,
            'away_team': away_team,
            'league_code': league_code,
            'league_name': league_name,
            'match_date': match_date,
            'match_time': match_time,
            'prediction': prediction,
            'confidence': confidence,
            'probability_confidence': probability_confidence,
            'decision_confidence': confidence,
            'all_probabilities': dict(ranked_probabilities),
            'top_scores': top_scores,
            'total_goals': total_goals,
            'score_bucket': build_score_bucket(league_code, total_goals),
            'expected_goals': {
                'home': home_lambda,
                'away': away_lambda,
                'total': home_lambda + away_lambda,
            },
            'over_under': over_under,
            'score_probability_audit': realtime.get('context_applied', {}).get('score_probability_audit'),
            'actuarial_calibration': realtime.get('context_applied', {}).get('actuarial_calibration'),
            'actuarial_inputs': realtime.get('context_applied', {}).get('actuarial_inputs'),
            'ou_ev_signal': over_under.get('actuarial_value') or {'available': False},
            'staking': staking,
            'league_over_under_learning': realtime.get('context_applied', {}).get('league_over_under_learning'),
            'strength_diff': strength_diff,
            'home_strength': home_strength,
            'away_strength': away_strength,
            'upset_potential': upset_potential,
            'euro_upset_similarity': (
                upset_potential.get('euro_upset_similarity')
                if isinstance(upset_potential, dict) and isinstance(upset_potential.get('euro_upset_similarity'), dict)
                else {}
            ),
            'euro_upset_similarity_adjustment': (
                realtime.get('context_applied', {}).get('euro_upset_similarity_adjustment')
                if isinstance(realtime.get('context_applied', {}).get('euro_upset_similarity_adjustment'), dict)
                else {'applied': False}
            ),
            'laliga_home_pump_trap_adjustment': (
                realtime.get('context_applied', {}).get('laliga_home_pump_trap_adjustment')
                if isinstance(realtime.get('context_applied', {}).get('laliga_home_pump_trap_adjustment'), dict)
                else {'applied': False}
            ),
            'double_chance': (
                realtime.get('context_applied', {}).get('double_chance')
                if isinstance(realtime.get('context_applied', {}).get('double_chance'), dict)
                else {'applied': False}
            ),
            'match_intelligence': match_intelligence,
            'historical_odds_reference': historical_odds_reference,
            'model_predictions': fusion_result['all_models'],
            'final_probabilities': final_probabilities,
            'applied_model_weights': applied_model_weights,
            'model_fusion_analysis': self.build_model_fusion_analysis(fusion_result, realtime),
            'realtime': realtime,
            'analysis_context': analysis_context,
            'retrieved_memory': retrieved_memory or {},
            'retrieved_memory_explanation': memory_explanation,
            'market_change_narrative': self.build_market_change_narrative(current_odds, realtime, top_scores),
            'dealer_operation_pattern': realtime.get('context_applied', {}).get('market_operation_pattern'),
            'dealer_warning_labels': (
                (realtime.get('context_applied', {}).get('market_operation_pattern') or {}).get('warning_labels')
                if isinstance(realtime.get('context_applied', {}).get('market_operation_pattern'), dict)
                else None
            ),
            'live_betting_advice': live_betting_advice,
            'market_snapshot': self.build_market_snapshot(current_odds),
            'market_specialization': resolved_market_specialization,
            'market_grade': market_grade,
            'recommended_market': recommended_market,
            'recommended_secondary_markets': market_secondary,
            'market_caution': bool(market_specialization_meta.get('caution')),
            'market_avoid': bool(market_specialization_meta.get('avoid')),
            'market_note': market_note,
            'competition_stage_name': str(analysis_context.get('competition_stage_name') or ''),
            'world_cup_stage_bucket': str(analysis_context.get('world_cup_stage_bucket') or ''),
            'draw_risk_assessment': assess_draw_risk(
                current_odds=current_odds,
                final_probabilities=final_probabilities,
                base_dir=self.base_dir,
                league_code=league_code,
                cutoff=str(analysis_context.get('as_of_date') or match_date)[:10],
            ),
            'draw_condition_observation': draw_observation(current_odds, league_code=league_code),
            'draw_market_model': (realtime.get('context_applied') or {}).get('draw_market_model') or {},
            'runtime_profile': runtime_profile,
            'league_model_profile': league_model_profile or {},
            'league_strategy': league_strategy or {},
            'timestamp': datetime.now().isoformat(),
        }
        apply_selection_policy(result)
        apply_betting_decision(result, base_dir=self.base_dir)
        result['important_upset_alert'] = build_important_upset_alert(
            result,
            prediction=result.get('prediction'),
            confidence=result.get('confidence'),
        )
        return result
