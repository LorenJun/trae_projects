"""推理阶段：Calibration；显式输入与输出，不改变规则顺序。"""
from __future__ import annotations
import math
from pathlib import Path
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from domain.adjustment_ledger import AdjustmentLedger
from domain.outcome_calibration import apply_walk_forward_top1_calibration
from models import DixonColesModel
from domain.outcome_arbitration import OutcomeArbitrator


@dataclass(frozen=True)
class CalibrationInputs:
    home_venue_draw_enabled: bool
    home_venue_market_draw_floor: float
    home_venue_gap_threshold: float
    adjustment_ledger: AdjustmentLedger
    analysis_context: Dict[str, Any]
    applied_weights: Dict[str, Any]
    arbitrator: OutcomeArbitrator
    away_team: str
    confidence: float
    current_odds: Optional[Dict[str, Any]]
    european_odds: Optional[Dict[str, Any]]
    execution_stages: Dict[str, Any]
    experience_gate_locked: bool
    final_prob: Dict[str, float]
    historical_odds_reference: Dict[str, Any]
    home_advantage: float
    home_team: str
    league_code: str
    league_final_direction_diag: Dict[str, Any]
    league_strategy_policy: Dict[str, Any]
    match_date: str
    main_prediction: str
    match_intelligence: Dict[str, Any]
    model_fusion_analysis: Dict[str, Any]
    ranked_probabilities: List[Tuple[str, float]]
    realtime: Dict[str, Any]
    review_outcome_diag: Dict[str, Any]
    upset_potential: Dict[str, Any]
    xg_overheat_diag: Dict[str, Any]
    xg_overheat_flag: bool


@dataclass(frozen=True)
class CalibrationResult:
    actuarial: Dict[str, Any]
    actuarial_cutoff: str
    actuarial_draw_input: Dict[str, float]
    confidence: float
    dc_model: DixonColesModel
    effective_rho: float
    final_prob: Dict[str, float]
    main_prediction: str
    match_intelligence: Dict[str, Any]
    ranked_probabilities: List[Tuple[str, float]]


def calibrate_outcomes(self, inputs: CalibrationInputs) -> CalibrationResult:
    home_venue_draw_enabled = inputs.home_venue_draw_enabled
    home_venue_market_draw_floor = inputs.home_venue_market_draw_floor
    home_venue_gap_threshold = inputs.home_venue_gap_threshold
    adjustment_ledger = inputs.adjustment_ledger
    analysis_context = inputs.analysis_context
    applied_weights = inputs.applied_weights
    arbitrator = inputs.arbitrator
    away_team = inputs.away_team
    confidence = inputs.confidence
    current_odds = inputs.current_odds
    european_odds = inputs.european_odds
    execution_stages = inputs.execution_stages
    experience_gate_locked = inputs.experience_gate_locked
    final_prob = inputs.final_prob
    historical_odds_reference = inputs.historical_odds_reference
    home_advantage = inputs.home_advantage
    home_team = inputs.home_team
    league_code = inputs.league_code
    league_final_direction_diag = inputs.league_final_direction_diag
    league_strategy_policy = inputs.league_strategy_policy
    match_date = inputs.match_date
    main_prediction = inputs.main_prediction
    match_intelligence = inputs.match_intelligence
    model_fusion_analysis = inputs.model_fusion_analysis
    ranked_probabilities = inputs.ranked_probabilities
    realtime = inputs.realtime
    review_outcome_diag = inputs.review_outcome_diag
    upset_potential = inputs.upset_potential
    xg_overheat_diag = inputs.xg_overheat_diag
    xg_overheat_flag = inputs.xg_overheat_flag
    arbitrate_outcome_stage = arbitrator.apply
    arbitrate_outcome_decision = arbitrator.decide
    policy_temperature = league_strategy_policy.get('outcome_probability_temperature', 1.0)
    calibration_override = (
        analysis_context.get('outcome_probability_calibration')
        if isinstance(analysis_context.get('outcome_probability_calibration'), dict)
        else {}
    )
    override_temperature = self._to_float(calibration_override.get('temperature'))
    walk_forward_enabled = bool(
        league_strategy_policy.get('outcome_walk_forward_calibration_enabled', True)
    )
    override_source = str(calibration_override.get('source') or '')
    walk_forward_blocked = bool(
        calibration_override
        and override_source.startswith('walk_forward_')
        and not walk_forward_enabled
    )
    if (
        override_temperature is not None
        and math.isfinite(override_temperature)
        and override_temperature > 0.0
        and not walk_forward_blocked
    ):
        calibration_temperature = override_temperature
        calibration_metadata = dict(calibration_override)
    else:
        calibration_temperature = policy_temperature
        calibration_metadata = {
            'source': (
                'league_walk_forward_disabled_policy_fallback'
                if walk_forward_blocked
                else
                'invalid_override_policy_fallback'
                if calibration_override
                else 'fixed_policy_fallback'
            ),
            'sample_count': 0,
            'global_sample_count': 0,
            'trained_until': '',
        }
    from storage.frozen_inputs import snapshot_state
    frozen_state = snapshot_state()
    if frozen_state is not None:
        registered = ((frozen_state.get("manifest") or {}).get("parameters") or {}).get(
            "outcome_probability_calibration") or {}
        # 正式run缺登记参数时保持恒等变换，不静默使用联赛固定温度。
        from storage.revisions import digest
        if (not registered or digest(registered) != digest(calibration_override)
                or override_temperature is None or not math.isfinite(override_temperature)
                or override_temperature <= 0):
            calibration_temperature = 1.0
            calibration_metadata = {"source": "unregistered_temperature_disabled"}
    calibrated_candidate, outcome_calibration_diag = self._apply_outcome_temperature_calibration(
        final_prob,
        calibration_temperature,
    )
    final_prob = arbitrate_outcome_stage(
        'temperature_calibration', calibrated_candidate, outcome_calibration_diag,
        source_group='outcome_temperature_calibration', independent=False, allow_flip=False)
    outcome_calibration_diag.update({
        'pipeline_stage': 'after_league_final_direction_guard',
        'source': str(calibration_metadata.get('source') or 'external_override'),
        'sample_count': int(calibration_metadata.get('sample_count') or 0),
        'global_sample_count': int(calibration_metadata.get('global_sample_count') or 0),
        'trained_until': str(calibration_metadata.get('trained_until') or ''),
    })
    for metadata_key in ('league_temperature', 'global_temperature', 'shrinkage_strength'):
        if calibration_metadata.get(metadata_key) is not None:
            outcome_calibration_diag[metadata_key] = calibration_metadata[metadata_key]
    if outcome_calibration_diag.get('applied'):
        probability_by_label = {
            '主胜': float(final_prob.get('home_win') or 0.0),
            '平局': float(final_prob.get('draw') or 0.0),
            '客胜': float(final_prob.get('away_win') or 0.0),
        }
        ranked_probabilities = [
            (label, probability_by_label.get(label, float(probability)))
            for label, probability in ranked_probabilities
        ]
        confidence = ranked_probabilities[0][1] if ranked_probabilities else 0.0
    realtime['context_applied']['outcome_probability_calibration'] = outcome_calibration_diag
    execution_stages['temperature_calibration'] = dict(final_prob)

    top1_calibration_model = (
        analysis_context.get('top1_confidence_calibration')
        if isinstance(analysis_context.get('top1_confidence_calibration'), dict)
        else None
    )
    top1_calibration_enabled = bool(
        league_strategy_policy.get('top1_confidence_calibration_enabled', False)
    )
    if top1_calibration_enabled:
        review_context = (
            review_outcome_diag.get('three_layer_context')
            if isinstance(review_outcome_diag, dict)
            and isinstance(review_outcome_diag.get('three_layer_context'), dict)
            else {}
        )
        handicap_depth_bucket = str(
            league_final_direction_diag.get('handicap_depth_bucket')
            or review_context.get('handicap_depth_bucket')
            or league_strategy_policy.get('handicap_depth_bucket')
            or ''
        )
        calibrated_candidate, top1_calibration_diag = apply_walk_forward_top1_calibration(
            final_prob,
            top1_calibration_model,
            league=league_code,
            guard_reason=str(league_final_direction_diag.get('reason') or ''),
            handicap_depth_bucket=handicap_depth_bucket,
        )
        final_prob = arbitrate_outcome_stage(
            'top1_confidence_calibration', calibrated_candidate, top1_calibration_diag,
            source_group='top1_confidence_calibration', independent=False, allow_flip=False)
    else:
        top1_calibration_diag = {
            'applied': False,
            'reason': 'disabled_by_policy',
            'pipeline_stage': 'after_temperature_and_final_direction_guard',
        }
    if top1_calibration_diag.get('applied'):
        probability_by_label = {
            '主胜': float(final_prob.get('home_win') or 0.0),
            '平局': float(final_prob.get('draw') or 0.0),
            '客胜': float(final_prob.get('away_win') or 0.0),
        }
        ranked_probabilities = [
            (label, probability_by_label.get(label, float(probability)))
            for label, probability in ranked_probabilities
        ]
        confidence = ranked_probabilities[0][1] if ranked_probabilities else 0.0
    realtime['context_applied']['top1_confidence_calibration'] = top1_calibration_diag
    execution_stages['top1_confidence_calibration'] = dict(final_prob)

    shared_shallow_draw_diag: Dict[str, Any] = {'applied': False, 'reason': 'disabled'}
    try:
        if league_strategy_policy.get('shared_shallow_draw_protection_enabled', False) and not experience_gate_locked:
            p_h = float(final_prob.get('home_win') or 0.0)
            p_d = float(final_prob.get('draw') or 0.0)
            p_a = float(final_prob.get('away_win') or 0.0)
            current_side = ranked_probabilities[0][0] if ranked_probabilities else None
            top_prob = max(p_h, p_d, p_a)
            draw_top_gap = max(0.0, top_prob - p_d)
            ha_gap = abs(p_h - p_a)
            euro_block = current_odds.get('欧赔') if isinstance(current_odds, dict) and isinstance(current_odds.get('欧赔'), dict) else {}
            euro_final = euro_block.get('final') if isinstance(euro_block.get('final'), dict) else {}
            draw_odds = self._to_float(euro_final.get('draw') if 'draw' in euro_final else euro_final.get('平'))
            home_odds = self._to_float(euro_final.get('home') if 'home' in euro_final else euro_final.get('主'))
            away_odds = self._to_float(euro_final.get('away') if 'away' in euro_final else euro_final.get('客'))
            draw_market_gap = None
            if draw_odds is not None and home_odds is not None and away_odds is not None:
                draw_market_gap = draw_odds - min(home_odds, away_odds, draw_odds)
            draw_prob_min = float(league_strategy_policy.get('shared_shallow_draw_prob_min') or 0.0)
            top_gap_max = float(league_strategy_policy.get('shared_shallow_draw_top_gap_max') or 0.0)
            side_gap_max = float(league_strategy_policy.get('shared_shallow_draw_side_gap_max') or 0.0)
            market_gap_max = float(league_strategy_policy.get('shared_shallow_draw_market_gap_max') or 0.0)
            confidence_penalty = float(league_strategy_policy.get('shared_shallow_draw_confidence_penalty') or 0.0)
            shared_shallow_draw_diag.update({
                'current_side': current_side,
                'p_draw': round(p_d, 4),
                'draw_top_gap': round(draw_top_gap, 4),
                'ha_gap': round(ha_gap, 4),
                'draw_market_gap': round(draw_market_gap, 4) if draw_market_gap is not None else None,
                'policy': {
                    'draw_prob_min': round(draw_prob_min, 4),
                    'top_gap_max': round(top_gap_max, 4),
                    'side_gap_max': round(side_gap_max, 4),
                    'market_gap_max': round(market_gap_max, 4),
                    'confidence_penalty': round(confidence_penalty, 4),
                },
            })
            if current_side == '平局':
                shared_shallow_draw_diag['reason'] = 'already_draw_top1'
            elif p_d < draw_prob_min:
                shared_shallow_draw_diag['reason'] = 'draw_prob_too_low'
            elif draw_top_gap > top_gap_max:
                shared_shallow_draw_diag['reason'] = 'draw_top_gap_too_wide'
            elif ha_gap > side_gap_max:
                shared_shallow_draw_diag['reason'] = 'home_away_gap_too_wide'
            elif draw_market_gap is None:
                shared_shallow_draw_diag['reason'] = 'missing_draw_market_gap'
            elif draw_market_gap > market_gap_max:
                shared_shallow_draw_diag['reason'] = 'draw_market_gap_too_wide'
            elif confidence_penalty <= 0:
                shared_shallow_draw_diag['reason'] = 'confidence_penalty_zero'
            else:
                confidence_before = float(confidence)
                confidence = max(0.0, float(confidence) - confidence_penalty)
                shared_shallow_draw_diag.update({
                    'applied': True,
                    'reason': 'applied',
                    'confidence_before': round(confidence_before, 4),
                    'confidence_after': round(float(confidence), 4),
                })
    except Exception as exc:
        shared_shallow_draw_diag = {'applied': False, 'reason': f'error:{type(exc).__name__}'}
    realtime['context_applied']['shared_shallow_draw_protection'] = shared_shallow_draw_diag

    shared_deep_favorite_diag: Dict[str, Any] = {'applied': False, 'reason': 'disabled'}
    try:
        if league_strategy_policy.get('shared_deep_favorite_support_enabled', False) and not experience_gate_locked:
            p_h = float(final_prob.get('home_win') or 0.0)
            p_d = float(final_prob.get('draw') or 0.0)
            p_a = float(final_prob.get('away_win') or 0.0)
            current_side = ranked_probabilities[0][0] if ranked_probabilities else None
            top_prob = max(p_h, p_d, p_a)
            runner_up = sorted((p_h, p_d, p_a), reverse=True)[1]
            top_gap = top_prob - runner_up
            euro_block = current_odds.get('欧赔') if isinstance(current_odds, dict) and isinstance(current_odds.get('欧赔'), dict) else {}
            euro_final = euro_block.get('final') if isinstance(euro_block.get('final'), dict) else {}
            draw_odds = self._to_float(euro_final.get('draw') if 'draw' in euro_final else euro_final.get('平'))
            home_odds = self._to_float(euro_final.get('home') if 'home' in euro_final else euro_final.get('主'))
            away_odds = self._to_float(euro_final.get('away') if 'away' in euro_final else euro_final.get('客'))
            market_gap = None
            if draw_odds is not None and home_odds is not None and away_odds is not None:
                market_gap = draw_odds - min(home_odds, away_odds)
            top_prob_min = float(league_strategy_policy.get('shared_deep_favorite_top_prob_min') or 0.0)
            top_gap_min = float(league_strategy_policy.get('shared_deep_favorite_top_gap_min') or 0.0)
            draw_prob_max = float(league_strategy_policy.get('shared_deep_favorite_draw_prob_max') or 1.0)
            market_gap_min = float(league_strategy_policy.get('shared_deep_favorite_market_gap_min') or 0.0)
            confidence_bonus = float(league_strategy_policy.get('shared_deep_favorite_confidence_bonus') or 0.0)
            shared_deep_favorite_diag.update({
                'current_side': current_side,
                'top_prob': round(top_prob, 4),
                'top_gap': round(top_gap, 4),
                'p_draw': round(p_d, 4),
                'market_gap': round(market_gap, 4) if market_gap is not None else None,
                'policy': {
                    'top_prob_min': round(top_prob_min, 4),
                    'top_gap_min': round(top_gap_min, 4),
                    'draw_prob_max': round(draw_prob_max, 4),
                    'market_gap_min': round(market_gap_min, 4),
                    'confidence_bonus': round(confidence_bonus, 4),
                },
            })
            skip_fragile = bool(league_strategy_policy.get('shared_deep_favorite_skip_fragile_home', True)) and isinstance(review_outcome_diag, dict) and 'review-fragile-home-favorite-correction' in {
                str(item).strip() for item in (review_outcome_diag.get('signals') or []) if str(item).strip()
            }
            if current_side not in {'主胜', '客胜'}:
                shared_deep_favorite_diag['reason'] = 'not_side_top1'
            elif skip_fragile:
                shared_deep_favorite_diag['reason'] = 'fragile_home_blocked'
            elif top_prob < top_prob_min:
                shared_deep_favorite_diag['reason'] = 'top_prob_too_low'
            elif top_gap < top_gap_min:
                shared_deep_favorite_diag['reason'] = 'top_gap_too_small'
            elif p_d > draw_prob_max:
                shared_deep_favorite_diag['reason'] = 'draw_prob_too_high'
            elif market_gap is None:
                shared_deep_favorite_diag['reason'] = 'missing_market_gap'
            elif market_gap < market_gap_min:
                shared_deep_favorite_diag['reason'] = 'market_gap_too_small'
            elif confidence_bonus <= 0:
                shared_deep_favorite_diag['reason'] = 'confidence_bonus_zero'
            else:
                confidence_before = float(confidence)
                confidence = min(0.99, float(confidence) + confidence_bonus)
                shared_deep_favorite_diag.update({
                    'applied': True,
                    'reason': 'applied',
                    'confidence_before': round(confidence_before, 4),
                    'confidence_after': round(float(confidence), 4),
                })
    except Exception as exc:
        shared_deep_favorite_diag = {'applied': False, 'reason': f'error:{type(exc).__name__}'}
    realtime['context_applied']['shared_deep_favorite_support'] = shared_deep_favorite_diag

    # xG 过热场降级：对判定为"市场反应过度"的 favorite，压低置信度（不改方向/概率），
    # 使下游出手建议自动降级为观望/轻仓（分层出手，hold-out 验证剔除后 +3.7pp）。
    if xg_overheat_flag:
        penalized = float(confidence) * float(league_strategy_policy.get('xg_overheat_confidence_scale') or self.XG_OVERHEAT_CONFIDENCE_SCALE)
        xg_overheat_diag['confidence_before'] = round(float(confidence), 4)
        xg_overheat_diag['confidence_after'] = round(penalized, 4)
        confidence = penalized

    confidence, confidence_diag = self._calibrate_confidence_with_league_learning(
        confidence=confidence,
        applied_weights=applied_weights,
    )
    realtime['context_applied']['league_confidence_adjustment'] = confidence_diag
    realtime['context_applied']['laliga_model_draw_attribution'] = self._build_laliga_model_draw_attribution_summary(
        league_code=league_code,
        model_fusion_analysis=model_fusion_analysis if isinstance(model_fusion_analysis, dict) else None,
    )

    match_intelligence = self.match_intelligence_engine._finalize_match_intelligence(
        match_intelligence=match_intelligence,
        historical_odds_reference=historical_odds_reference,
        upset_potential=upset_potential,
    )

    from domain.draw_market_model import DrawMarketModel
    from domain.draw_joint_model import version_for_league
    if not hasattr(self, '_draw_market_model'):
        self._draw_market_model = DrawMarketModel(
            self.base_dir or str(Path(__file__).resolve().parents[1]))
    draw_candidate, draw_model_diag = self._draw_market_model.candidate(
        league=league_code,
        home=home_team, away=away_team,
        cutoff=str(analysis_context.get('as_of_date') or match_date)[:10],
        snapshot=current_odds, baseline=[
            final_prob['home_win'], final_prob['draw'], final_prob['away_win']])
    from domain.draw_validation_state import capture as capture_draw_state
    from datetime import datetime
    from domain.prediction_evidence import BEIJING
    draw_state_date = str(analysis_context.get('as_of_date') or match_date)[:10]
    draw_model_diag['validation_state'] = capture_draw_state(
        adjustment_ledger, league=league_code,
        match_id=current_odds.get('match_id'),
        match_date=draw_state_date,
        baseline=[final_prob[k] for k in ('home_win', 'draw', 'away_win')],
        locked=experience_gate_locked,
        flip_permission=(league_strategy_policy.get('outcome_stage_flip_permissions') or {})
            .get('draw_market_model', True),
        source=('dated_reconstruction' if draw_state_date < datetime.now(BEIJING).date().isoformat()
                else 'certified_prematch_freeze'), identity_key='external_id')
    # Bind the state digest into the immutable execution payload, rather than
    # trusting a separately mutable diagnostic to authorize future fitting.
    execution_stages['_draw_validation_state'] = {
        'sha256': draw_model_diag['validation_state']['sha256']}
    execution_stages['draw_market_input'] = dict(final_prob)
    if draw_candidate is not None and not experience_gate_locked:
        final_prob = arbitrate_outcome_stage(
            'draw_market_model', draw_candidate, draw_model_diag,
            source_group='draw_market_model', independent=False,
            allow_flip=draw_model_diag.get('allow_flip', False))
        draw_model_diag['applied'] = draw_model_diag['adjustment_ledger']['accepted']
        draw_model_diag['joint_applied'] = (
            draw_model_diag['applied']
            and draw_model_diag.get('selected_model') == version_for_league(league_code))
        ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
        main_prediction = ranked_probabilities[0][0]
        confidence = ranked_probabilities[0][1]
    elif experience_gate_locked:
        draw_model_diag['reason'] = 'experience_gate_locked'
    realtime['context_applied']['draw_market_model'] = draw_model_diag
    execution_stages['draw_market_model'] = dict(final_prob)

    calibration_rho = self._resolve_effective_rho(league_code, league_strategy_policy, stage='calibration')
    effective_rho = self._resolve_effective_rho(league_code, league_strategy_policy, stage='score')
    realtime['context_applied']['effective_rho'] = round(float(effective_rho), 4)
    realtime['context_applied']['calibration_rho'] = round(float(calibration_rho), 4)
    dc_model = DixonColesModel(rho=effective_rho)
    from domain.actuarial_calibration import (
        SCHEMA, authorized, draw_offset, joint_scores, score_audit,
    )
    actuarial = analysis_context.get('actuarial_calibration') or {}
    actuarial_cutoff = str(analysis_context.get('as_of_date') or match_date)[:10]
    actuarial_draw_input = dict(final_prob)
    draw_gate = authorized(actuarial, 'draw', league=league_code, cutoff=actuarial_cutoff)
    if draw_gate:
        actuarial_draw_diag = {'reason': 'certified_draw_calibration'}
        final_prob = arbitrate_outcome_stage(
            'actuarial_draw_calibration', draw_offset(final_prob, actuarial['draw']['parameter']),
            actuarial_draw_diag, source_group='certified_draw_calibration')
        draw_gate = actuarial_draw_diag['adjustment_ledger']['accepted']
        ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
        main_prediction = ranked_probabilities[0][0]
        confidence = ranked_probabilities[0][1]
    realtime['context_applied']['actuarial_calibration'] = {
        **actuarial, 'draw_applied': draw_gate,
    }
    ranked_probabilities, final_draw_proximity_diag = self._finalize_home_venue_draw_decision(
        ranked_probabilities=ranked_probabilities,
        european_odds=european_odds, home_advantage=home_advantage,
        policy={'enabled': home_venue_draw_enabled, 'gap_threshold': home_venue_gap_threshold,
                'market_draw_floor': home_venue_market_draw_floor},
        ledger=adjustment_ledger,
        locked=experience_gate_locked,
        allow_flip=(league_strategy_policy.get('outcome_stage_flip_permissions') or {})
            .get('final_draw_proximity_decision', True),
    )
    realtime['context_applied']['final_draw_proximity_decision'] = final_draw_proximity_diag
    if final_draw_proximity_diag.get('applied'):
        main_prediction, confidence = ranked_probabilities[0]
    # Only the isolated research worker installs a deferred candidate ledger.
    # Production retains its existing immediate arbitration and certification gates.
    if hasattr(adjustment_ledger, 'finalize_candidates'):
        final_prob, selected_key, candidate_diag = adjustment_ledger.finalize_candidates(
            locked=experience_gate_locked)
        label_by_key = {'home_win': '主胜', 'draw': '平局', 'away_win': '客胜'}
        ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
        ranked_probabilities.sort(key=lambda item: item[0] != label_by_key[selected_key])
        main_prediction, confidence = ranked_probabilities[0]
        realtime['context_applied']['candidate_arbitration'] = candidate_diag
    return CalibrationResult(
        actuarial=actuarial,
        actuarial_cutoff=actuarial_cutoff,
        actuarial_draw_input=actuarial_draw_input,
        confidence=confidence,
        dc_model=dc_model,
        effective_rho=effective_rho,
        final_prob=final_prob,
        main_prediction=main_prediction,
        match_intelligence=match_intelligence,
        ranked_probabilities=ranked_probabilities,
    )
