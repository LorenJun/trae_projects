"""推理阶段：Score；显式输入与输出，不改变规则顺序。"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from domain.inference_rules.scores import _replace_draw_filler_with_three_plus
from domain.league_strategies import LeagueStrategyRegistry
from domain.league_strategies.types import ScorePreserveContext, ScorePreserveResult
from models import DixonColesModel


@dataclass(frozen=True)
class ScoreInputs:
    actuarial: Dict[str, Any]
    actuarial_cutoff: str
    actuarial_draw_input: Dict[str, float]
    away_lambda: float
    confidence: float
    current_odds: Optional[Dict[str, Any]]
    dc_model: DixonColesModel
    effective_rho: float
    final_prob: Dict[str, float]
    home_lambda: float
    league_code: str
    league_strategy_policy: Dict[str, Any]
    main_prediction: str
    match_intelligence: Dict[str, Any]
    over_under: Dict[str, Any]
    ranked_probabilities: List[Tuple[str, float]]
    realtime: Dict[str, Any]
    review_learning: Dict[str, Any]
    sentiment_adj_diag: Dict[str, Any]
    strength_diff: float
    upset_potential: Dict[str, Any]


@dataclass(frozen=True)
class ScoreResult:
    score_probs: Optional[Dict[str, float]]
    score_result: Dict[str, Any]
    top_scores: List[Tuple[str, float]]


def rank_scores(self, inputs: ScoreInputs) -> ScoreResult:
    actuarial = inputs.actuarial
    actuarial_cutoff = inputs.actuarial_cutoff
    actuarial_draw_input = inputs.actuarial_draw_input
    away_lambda = inputs.away_lambda
    confidence = inputs.confidence
    current_odds = inputs.current_odds
    dc_model = inputs.dc_model
    effective_rho = inputs.effective_rho
    final_prob = inputs.final_prob
    home_lambda = inputs.home_lambda
    league_code = inputs.league_code
    league_strategy_policy = inputs.league_strategy_policy
    main_prediction = inputs.main_prediction
    match_intelligence = inputs.match_intelligence
    over_under = inputs.over_under
    ranked_probabilities = inputs.ranked_probabilities
    realtime = inputs.realtime
    review_learning = inputs.review_learning
    sentiment_adj_diag = inputs.sentiment_adj_diag
    strength_diff = inputs.strength_diff
    upset_potential = inputs.upset_potential
    from domain.actuarial_calibration import SCHEMA, authorized, joint_scores, score_audit
    score_result = dc_model.predict_with_dixon_coles(home_lambda, away_lambda)
    score_probs = score_result.get('score_probs')
    raw_absolute_scores = dict(score_probs or {})
    projected_scores, projection_diag = joint_scores(
        home_lambda, away_lambda, float(over_under.get('total_lambda') or home_lambda + away_lambda),
        final_prob, rho=effective_rho,
    )
    score_gate = authorized(actuarial, 'scores', league=league_code, cutoff=actuarial_cutoff)
    if score_gate and projection_diag['converged']:
        base_mass = sum(raw_absolute_scores.values())
        blend = actuarial['scores']['parameter']
        blended_scores = {
            s: (1-blend)*raw_absolute_scores.get(s, 0)/base_mass + blend*projected_scores.get(s, 0)
            for s in set(raw_absolute_scores) | set(projected_scores)
        }
        calibrated_scores, calibrated_projection = joint_scores(
            home_lambda, away_lambda, over_under['total_lambda'], final_prob,
            seed=blended_scores,
        )
        if calibrated_projection['converged']:
            score_probs = calibrated_scores
            score_result['score_probs'] = score_probs
        else:
            score_gate = False
    score_candidate_audit = {
        'raw_top10': sorted((score_probs or {}).items(), key=lambda item: item[1], reverse=True)[:10],
        'lambda': {'home': home_lambda, 'away': away_lambda},
        'league_code': league_code,
        'feature_version': 'chronological_ewma_v2',
    }
    score_rescale_mode = str((league_strategy_policy or {}).get('score_rescale_mode') or 'current').strip().lower()
    should_rescale_scores = bool(
        score_rescale_mode == 'current' and isinstance(sentiment_adj_diag, dict) and sentiment_adj_diag.get('applied')
    )
    if should_rescale_scores:
        score_probs = self.postprocess_service.rescale_score_probs_to_outcome(
            score_probs, final_prob
        )
        realtime['context_applied']['market_sentiment_score_rescale'] = {
            'applied': True,
            'reason': 'align_scores_to_sentiment_adjusted_1x2',
            'mode': score_rescale_mode,
        }
    else:
        realtime['context_applied']['market_sentiment_score_rescale'] = {
            'applied': False,
            'mode': score_rescale_mode,
            'reason': 'disabled_by_policy' if score_rescale_mode != 'current' else 'sentiment_not_applied',
        }
    score_probs, serie_a_score_rebalance_diag = self.postprocess_service.rebalance_score_probs_before_rerank(
        score_probs,
        league_code=league_code,
        predicted_outcome_label=main_prediction,
        ranked_probabilities=ranked_probabilities,
        home_lambda=home_lambda,
        away_lambda=away_lambda,
        over_under=over_under,
        strength_diff=strength_diff,
        confidence=confidence,
        current_odds=current_odds,
        review_learning=review_learning,
        score_distribution_profile=(league_strategy_policy.get('score_distribution_profile') if isinstance(league_strategy_policy, dict) else None),
        match_intelligence=match_intelligence,
        upset_potential=upset_potential,
    )
    realtime['context_applied']['serie_a_score_pre_rerank_rebalance'] = serie_a_score_rebalance_diag
    top_scores, score_guard_diag = self._rerank_scores_for_under_three(
        score_probs,
        over_under,
        limit=12,
    )
    realtime['context_applied']['score_rerank_guard'] = score_guard_diag
    score_candidate_audit['pre_review_top12'] = list(top_scores)
    top_scores, review_score_diag = self.postprocess_service.rerank_top_scores(
        top_scores,
        main_prediction,
        league_code=league_code,
        ranked_probabilities=ranked_probabilities,
        home_lambda=home_lambda,
        away_lambda=away_lambda,
        over_under=over_under,
        strength_diff=strength_diff,
        confidence=confidence,
        current_odds=current_odds,
        review_learning=review_learning,
        match_intelligence=match_intelligence,
        upset_potential=upset_potential,
        return_diag=True,
        limit=3,
    )
    realtime['context_applied']['review_score_rerank'] = review_score_diag
    score_candidate_audit['review_top3'] = list(top_scores)
    if isinstance(review_score_diag, dict) and isinstance(review_score_diag.get('league_strategy'), dict):
        realtime['context_applied']['league_strategy'] = review_score_diag.get('league_strategy')
    preserve_top_n = 1
    lock_preserved_order = False
    preserve_scores: List[str] = []
    review_score_signals = {
        str(item).strip() for item in (review_score_diag.get('signals') or []) if str(item).strip()
    } if isinstance(review_score_diag, dict) else set()

    if (
        league_code == 'serie_a'
        and main_prediction == '客胜'
        and isinstance(review_score_diag, dict)
        and (
            (
                'score-review-coverage-expansion' in review_score_signals
                and str(review_score_diag.get('coverage_expansion_candidate') or '').strip() in {'0-2', '1-2', '0-3', '1-3'}
            )
            or any(
                str(item).strip() in {'0-2', '1-2', '0-3', '1-3'}
                for item in (review_score_diag.get('tail_rescue_candidates') or [])
            )
        )
    ):
        preserve_top_n = 2
        lock_preserved_order = True
        preserve_scores = self._resolve_serie_a_tail_preserve_scores(
            top_scores,
            review_score_diag,
        )
    elif (
        league_code == 'bundesliga'
        and 'score-bundesliga-deep-favorite-ceiling-relief' in review_score_signals
        and 'score-bundesliga-deep-favorite-under-guard' not in review_score_signals
        and main_prediction == '客胜'
        and 'score-bundesliga-away-tail-relief' in review_score_signals
    ):
        preserve_top_n = 3
        lock_preserved_order = True
        preserve_scores = [str(top_scores[0][0]).strip()] if top_scores else []
        preferred_tail_scores = ['0-3', '1-3', '2-3', '0-4', '1-4', '1-2', '0-2', '0-1']
        directional_ranked = sorted(
            (
                (str(score).strip(), float(prob or 0.0))
                for score, prob in (score_probs or {}).items()
                if str(score).strip() and self.postprocess_service._score_matches_outcome(str(score).strip(), '客胜')
            ),
            key=lambda item: item[1],
            reverse=True,
        )
        directional_map = {score: prob for score, prob in directional_ranked}
        for score in preferred_tail_scores:
            if len(preserve_scores) >= preserve_top_n:
                break
            if score in directional_map and score not in preserve_scores:
                preserve_scores.append(score)
        for score, _prob in directional_ranked:
            if len(preserve_scores) >= preserve_top_n:
                break
            if score not in preserve_scores:
                preserve_scores.append(score)
    elif (
        league_code == 'bundesliga'
        and 'score-bundesliga-deep-favorite-ceiling-relief' in review_score_signals
        and 'score-bundesliga-deep-favorite-under-guard' not in review_score_signals
        and main_prediction == '主胜'
        and len(top_scores) >= 3
    ):
        preserve_top_n = 3
        lock_preserved_order = True
        home_mix_cfg = {}
        try:
            home_mix_cfg = self.postprocess_service.review_bias.section('score', league_code).get('deep_favorite_ceiling_relief', {}).get('home', {}).get('tail_mix_preference', {})
        except Exception:
            home_mix_cfg = {}
        if isinstance(home_mix_cfg, dict) and home_mix_cfg.get('enabled', True):
            score_priority_bonus = {
                str(key).strip(): float(value)
                for key, value in (home_mix_cfg.get('score_priority_bonus') or {}).items()
                if str(key).strip()
            }
            preferred_home_scores = [
                str(score).strip() for score in (home_mix_cfg.get('preferred_scores') or []) if str(score).strip()
            ]
            reranked_names = [str(score).strip() for score, _prob in (top_scores or []) if str(score).strip()]
            adjusted_reranked = []
            for score, prob in (top_scores or []):
                name = str(score).strip()
                adjusted_reranked.append((name, float(prob or 0.0) + float(score_priority_bonus.get(name) or 0.0)))
            ordered_home = [
                score for score, _prob in sorted(
                    adjusted_reranked,
                    key=lambda item: (
                        preferred_home_scores.index(item[0]) if item[0] in preferred_home_scores else len(preferred_home_scores),
                        -float(item[1] or 0.0),
                        reranked_names.index(item[0]) if item[0] in reranked_names else 999,
                    ),
                )
            ]
            preserve_scores = ordered_home[:preserve_top_n]
        else:
            preserve_scores = [
                score
                for score in (
                    str(top_scores[0][0]).strip() if top_scores else '',
                    str(top_scores[1][0]).strip() if len(top_scores) > 1 else '',
                    str(top_scores[2][0]).strip() if len(top_scores) > 2 else '',
                )
                if score
            ]
    strategy = LeagueStrategyRegistry.get(league_code)

    def fallback(ctx: ScorePreserveContext) -> ScorePreserveResult:
        return ScorePreserveResult(
            preserve_top_n=preserve_top_n,
            lock_preserved_order=lock_preserved_order,
            preserve_scores=list(preserve_scores),
            diag={'owner': 'shared', 'phase': 'fallback'},
        )

    preserve_context = ScorePreserveContext(
        league_code=league_code,
        main_prediction=main_prediction,
        top_scores=top_scores,
        review_score_diag=review_score_diag if isinstance(review_score_diag, dict) else {},
        score_probs=score_probs,
    )
    preserve_result = strategy.resolve_preserve_scores(preserve_context, fallback=fallback)
    preserve_top_n = int(preserve_result.preserve_top_n or 0)
    lock_preserved_order = bool(preserve_result.lock_preserved_order)
    preserve_scores = [str(score).strip() for score in (preserve_result.preserve_scores or []) if str(score).strip()]
    if isinstance(preserve_result.diag, dict) and isinstance(preserve_result.diag.get('premier_league_strategy'), dict):
        review_score_diag = dict(review_score_diag or {})
        review_score_diag.setdefault('premier_league_strategy', {})
        review_score_diag['premier_league_strategy'].update(preserve_result.diag.get('premier_league_strategy') or {})
        realtime['context_applied']['review_score_rerank'] = review_score_diag

    top_scores = self._mix_cross_direction_scores(
        top_scores,
        score_probs,
        limit=3,
        preserve_top_n=preserve_top_n,
        lock_preserved_order=lock_preserved_order,
        preserve_scores=preserve_scores,
    )
    top_scores, league_directional_tail_diag = self._restore_league_directional_score_tail(
        top_scores,
        preserve_context.top_scores,
        league_code=league_code,
        score_probs=score_probs,
        over_under=over_under,
        current_odds=current_odds,
        upset_potential=upset_potential if isinstance(upset_potential, dict) else {},
        operation_pattern=realtime['context_applied'].get('market_operation_pattern') if isinstance(realtime.get('context_applied'), dict) else {},
        limit=3,
    )
    realtime['context_applied']['score_cross_direction_mix'] = {
        'applied': True,
        'reason': 'anchor_predicted_direction_then_global_distribution',
        'preserve_top_n': preserve_top_n,
        'lock_preserved_order': lock_preserved_order,
        'preserve_scores': preserve_scores,
    }
    realtime['context_applied']['league_directional_score_tail'] = league_directional_tail_diag
    top_scores, draw_filler_diag = _replace_draw_filler_with_three_plus(top_scores, score_probs, main_prediction)
    realtime['context_applied']['score_draw_filler_three_plus'] = draw_filler_diag
    score_candidate_audit['final_top3'] = list(top_scores)
    score_candidate_audit['raw_high_total_mass'] = sum(
        float(prob) for score, prob in (score_result.get('score_probs') or {}).items()
        if sum(int(part) for part in score.split('-')) >= 4
    )
    score_candidate_audit['final_has_high_total'] = any(
        sum(int(part) for part in score.split('-')) >= 4 for score, _prob in top_scores
    )
    probability_audit = score_audit(
        score_result.get('score_probs') or {}, top_scores, projected_scores, projection_diag,
    )
    probability_audit['candidate_status'] = 'validated' if score_gate and projection_diag['converged'] else 'shadow_only'
    realtime['context_applied']['score_probability_audit'] = probability_audit
    mass = sum(raw_absolute_scores.values())
    realtime['context_applied']['actuarial_inputs'] = {
        'schema': SCHEMA,
        'draw_probabilities': actuarial_draw_input,
        'score_outcome_probabilities': dict(final_prob),
        'score_total_lambda': float(over_under.get('total_lambda') or home_lambda + away_lambda),
        'scores': {s: p/mass for s, p in raw_absolute_scores.items()},
        'joint': projected_scores if projection_diag['converged'] else {},
    }
    realtime['context_applied']['score_candidate_audit'] = score_candidate_audit
    return ScoreResult(
        score_probs=score_probs,
        score_result=score_result,
        top_scores=top_scores,
    )
