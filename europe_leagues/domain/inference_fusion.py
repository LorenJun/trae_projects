"""模型融合阶段：消费显式队力、基线与独立 xG 输入，保留观察消费捕获。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from domain.inference_consumption import capture_fusion_inputs
from domain.inference_preparation import GoalBaseline, MatchStageInputs, TeamPreparation


@dataclass(frozen=True)
class FusionFeatureInputs:
    home_xg: float
    away_xg: float
    h2h_home_wins: int
    h2h_away_wins: int
    h2h_draws: int
    xg_origin: str


def fuse_models(
    service, inputs: MatchStageInputs, teams: TeamPreparation,
    baseline: GoalBaseline, features: FusionFeatureInputs,
) -> Dict[str, Any]:
    realtime = inputs.realtime
    market_probs = service._market_implied_1x2(teams.european_odds)
    expert_signals = service._build_expert_signals(
        home_strength=teams.home_strength,
        away_strength=teams.away_strength,
        home_motivation=teams.home_motivation,
        away_motivation=teams.away_motivation,
        match_intelligence=teams.match_intelligence,
        market_probs=market_probs,
    )
    odds_anomaly_diag = (realtime.get('context_applied', {})
                         .get('lambda_calibration', {})
                         .get('odds_anomaly'))
    alpha_diag = service._resolve_market_alpha(
        market_probs, teams.applied_weights, expert_signals,
        teams.strength_quality, odds_anomaly_diag,
        league_code=inputs.league_code,
    )
    # 准确率只作描述；外层冻结、独立验收后的权重才有学习授权。
    model_accuracy = None
    historical_ratings = service._resolve_historical_ratings(
        inputs.league_code, inputs.home_team, inputs.away_team,
        match_date=inputs.match_date,
    )
    realtime['context_applied']['historical_ratings'] = getattr(
        service, '_historical_ratings_diagnostic', {'source': 'strength_seed'})
    fusion_arguments = dict(
        home_team=inputs.home_team,
        away_team=inputs.away_team,
        home_strength=teams.home_strength['strength'],
        away_strength=teams.away_strength['strength'],
        home_form=teams.home_form,
        away_form=teams.away_form,
        home_injuries=teams.home_strength['injured_count'],
        away_injuries=teams.away_strength['injured_count'],
        h2h_home_wins=features.h2h_home_wins,
        h2h_away_wins=features.h2h_away_wins,
        h2h_draws=features.h2h_draws,
        home_motivation=teams.home_motivation,
        away_motivation=teams.away_motivation,
        home_xg=features.home_xg,
        away_xg=features.away_xg,
        home_attack=teams.home_strength['attack'],
        home_defense=teams.home_strength['defense'],
        away_attack=teams.away_strength['attack'],
        away_defense=teams.away_strength['defense'],
        market_probs=market_probs,
        market_alpha=alpha_diag.get('alpha'),
        expert_signals=expert_signals,
        model_accuracy=model_accuracy,
        historical_ratings=historical_ratings,
        per_team_baseline=baseline.venue_baseline,
        home_advantage=baseline.home_advantage,
        xg_input_origin=features.xg_origin,
        expected_goals=(baseline.base_home_lambda, baseline.base_away_lambda),
    )
    capture_fusion_inputs(fusion_arguments)
    fusion_result = service.model_fusion.predict(**fusion_arguments)
    realtime['context_applied']['applied_weights'] = teams.applied_weights
    realtime['context_applied']['fusion_component_audit'] = fusion_result.get('component_audit') or {}
    realtime['context_applied']['market_fusion'] = fusion_result.get('market_fusion')
    realtime['context_applied']['market_alpha'] = alpha_diag
    realtime['context_applied']['expert_signals'] = expert_signals
    return fusion_result
