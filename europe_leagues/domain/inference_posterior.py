"""推理阶段：Posterior；显式输入与输出，不改变规则顺序。"""
from __future__ import annotations
from pathlib import Path
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from domain.adjustment_ledger import AdjustmentLedger
from domain.league_strategies import LeagueStrategyRegistry
from domain.league_strategies.types import RetryReviewContext, RetryReviewResult
from domain.outcome_arbitration import OutcomeArbitrator


@dataclass(frozen=True)
class PosteriorInputs:
    analysis_context: Dict[str, Any]
    asian_handicap: Optional[Dict[str, Any]]
    away_lambda: float
    away_strength: Dict[str, Any]
    away_team: str
    current_odds: Optional[Dict[str, Any]]
    european_odds: Optional[Dict[str, Any]]
    execution_stages: Dict[str, Any]
    final_prob: Dict[str, float]
    fusion_result: Dict[str, Any]
    home_lambda: float
    home_strength: Dict[str, Any]
    home_team: str
    league_code: str
    league_strategy_policy: Dict[str, Any]
    match_date: str
    match_intelligence: Dict[str, Any]
    realtime: Dict[str, Any]
    review_learning: Dict[str, Any]
    strength_diff: float
    suppress_review_over_push: bool


@dataclass(frozen=True)
class PosteriorResult:
    adjustment_ledger: AdjustmentLedger
    anchor_ranked_probabilities: List[Tuple[str, float]]
    arbitrator: OutcomeArbitrator
    confidence: float
    draw_guard_diag: Dict[str, Any]
    experience_gate_locked: bool
    experience_gate_prob: Optional[Dict[str, float]]
    experience_gate_side: Optional[str]
    final_prob: Dict[str, float]
    historical_odds_reference: Dict[str, Any]
    lightweight_rag_decision: Dict[str, Any]
    live_adj_diag: Dict[str, Any]
    main_prediction: str
    market_sentiment: Dict[str, Any]
    match_intel_diag: Dict[str, Any]
    match_intelligence: Dict[str, Any]
    model_fusion_analysis: Dict[str, Any]
    operation_adj_diag: Dict[str, Any]
    over_under: Dict[str, Any]
    ranked_probabilities: List[Tuple[str, float]]
    real_ou_outcome_diag: Dict[str, Any]
    review_outcome_diag: Dict[str, Any]
    sentiment_adj_diag: Dict[str, Any]
    upset_potential: Dict[str, Any]
    xg_overheat_diag: Dict[str, Any]
    xg_overheat_flag: bool


def arbitrate_posterior(
    self, inputs: PosteriorInputs, *, ledger_factory=AdjustmentLedger,
) -> PosteriorResult:
    analysis_context = inputs.analysis_context
    asian_handicap = inputs.asian_handicap
    away_lambda = inputs.away_lambda
    away_strength = inputs.away_strength
    away_team = inputs.away_team
    current_odds = inputs.current_odds
    european_odds = inputs.european_odds
    execution_stages = inputs.execution_stages
    final_prob = inputs.final_prob
    fusion_result = inputs.fusion_result
    home_lambda = inputs.home_lambda
    home_strength = inputs.home_strength
    home_team = inputs.home_team
    league_code = inputs.league_code
    league_strategy_policy = inputs.league_strategy_policy
    match_date = inputs.match_date
    match_intelligence = inputs.match_intelligence
    realtime = inputs.realtime
    review_learning = inputs.review_learning
    strength_diff = inputs.strength_diff
    suppress_review_over_push = inputs.suppress_review_over_push
    adjustment_ledger = ledger_factory(
        final_prob,
        migration_budget=float(league_strategy_policy.get('outcome_migration_budget') or 0.10),
    )
    arbitrator = OutcomeArbitrator(self, league_code, league_strategy_policy, adjustment_ledger, execution_stages)
    arbitrate_outcome_stage = arbitrator.apply
    arbitrate_outcome_decision = arbitrator.decide
    if league_code in self.MARKET_TEAM_ATTRIBUTE_ROUTE_LEAGUES:
        from domain.conditional_outcome import ConditionalOutcomeService
        if not hasattr(self, '_conditional_outcome_service'):
            self._conditional_outcome_service = ConditionalOutcomeService(
                self.base_dir or str(Path(__file__).resolve().parents[1]))
        candidate, conditional_diag = self._conditional_outcome_service.candidate(
            league_code, home_team, away_team, str(match_date)[:10])
        # Collect the independently fitted class probabilities before promotion.
        # A retrospective gain never serves as prospective authorization.
        realtime['context_applied']['conditional_outcome'] = conditional_diag


    if league_code in self.MARKET_TEAM_ATTRIBUTE_ROUTE_LEAGUES and candidate is not None:
        from domain.conditional_outcome import authorize, VERSION as CONDITIONAL_VERSION
        from storage.frozen_inputs import snapshot_state
        from storage import PredictionArchiveStore
        frozen = snapshot_state()
        if frozen is not None:
            manifest = frozen.get("manifest") or {}
            gate_diag = ((manifest.get("parameters") or {}).get(
                "conditional_outcome_authorization") or {})
            enabled = (gate_diag.get("qualified") is True
                       and gate_diag.get("candidate_version") == CONDITIONAL_VERSION
                       and gate_diag.get("evaluation_plan_id") ==
                       (manifest.get("acceptance") or {}).get("evaluation_plan_id")
                       and bool(gate_diag.get("evaluation_plan_id")))
            gate_diag = {**gate_diag, "enabled": enabled,
                         "reason": "frozen_candidate_qualification" if enabled
                         else "frozen_candidate_qualification_missing"}
        else:
            enabled, gate_diag = authorize(
                PredictionArchiveStore(self.base_dir).load(), league=league_code,
                cutoff=str(match_date)[:10],
                version_hash=getattr(self, '_execution_manifest', {}).get('version_hash'))
        conditional_diag['authorization'] = gate_diag
        if enabled:
            final_prob = arbitrate_outcome_stage(
                'conditional_outcome', candidate, conditional_diag,
                source_group='dated_goal_xg_three_class')
            conditional_diag['applied'] = bool(
                conditional_diag.get('adjustment_ledger', {}).get('accepted'))


    model_fusion_analysis = self.postprocess_service.build_model_fusion_analysis(fusion_result, realtime)
    if league_code == 'la_liga':
        model_draw_attribution = self._build_laliga_model_draw_attribution_summary(
            league_code=league_code,
            model_fusion_analysis=model_fusion_analysis,
        )
        if model_draw_attribution.get('available'):
            match_intelligence = dict(match_intelligence or {})
            match_intelligence['model_draw_attribution'] = model_draw_attribution
    ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)

    if isinstance(current_odds, dict) and current_odds:
        exclude_match_id = current_odds.get('match_id')
        historical_odds_reference = self.odds_reference.find_similar_matches(
            league_code=league_code,
            current_odds=current_odds,
            top_k=5,
            exclude_match_id=exclude_match_id,
            as_of_date=match_date,
        )
    else:
        historical_odds_reference = {
            'available': False,
            'league_history_count': self.odds_reference.get_league_record_count(league_code),
            'matched_feature_count': 0,
            'similar_matches': [],
            'summary': {'sample_size': 0, 'result_counts': {'主胜': 0, '平局': 0, '客胜': 0}, 'result_rates': {'主胜': 0.0, '平局': 0.0, '客胜': 0.0}, 'cold_result_count': 0, 'cold_result_rate': 0.0},
            'insights': ['当前未传入赔率快照，历史赔率参考已就绪但未参与匹配'],
        }

    from domain.paired_odds import evaluate as evaluate_paired, record_actual as record_paired_actual
    from domain.prediction_evidence import BEIJING
    from storage.frozen_inputs import snapshot_state
    from datetime import datetime
    frozen_state = snapshot_state()
    paired_as_of = ((frozen_state or {}).get("run_as_of") or datetime.now(BEIJING).isoformat())
    paired_prob, paired_diag = evaluate_paired(
        self.base_dir or str(Path(__file__).resolve().parents[1]), final_prob,
        current_odds or {}, league_code, str(match_date)[:10], paired_as_of)
    if paired_diag.get("applied"):
        final_prob = arbitrate_outcome_stage(
            "paired_odds_adjustment", paired_prob, paired_diag,
            source_group="paired_company_price_prior_residual")
        record_paired_actual(paired_diag, final_prob,
                            accepted=bool(paired_diag.get("adjustment_ledger", {}).get("accepted")))
        ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
    realtime["context_applied"]["paired_odds_adjustment"] = paired_diag

    adjusted_prob, live_adj_diag = self.apply_live_outcome_adjustment(
        league_code=league_code,
        final_prob=final_prob,
        current_odds=current_odds,
        historical_odds_reference=historical_odds_reference,
        policy=league_strategy_policy,
        match_date=match_date,
    )
    if isinstance(live_adj_diag, dict) and live_adj_diag.get('applied'):
        final_prob = arbitrate_outcome_stage(
            'live_outcome_adjustment',
            adjusted_prob,
            live_adj_diag,
            source_group='historical_market_similarity',
        )
        ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
    realtime['context_applied']['live_outcome_adjustment'] = live_adj_diag
    # 经验闸门高置信锁定：本场方向已由大样本相似盘口经验分布强采信，
    # 下游 review / 情报微调不得再翻转该方向（诊断显示它们把 62.5% 的经验
    # 方向改回到 50%）。锁定仅在闸门 applied 时为真，其余场次行为零变化。
    experience_gate_locked = bool(
        isinstance(live_adj_diag, dict)
        and (live_adj_diag.get('experience_gate') or {}).get('applied')
    )
    realtime['context_applied']['experience_gate_locked'] = experience_gate_locked
    # 记录闸门锁定的概率分布与方向，供下游翻转后恢复
    experience_gate_prob = dict(final_prob) if experience_gate_locked else None
    experience_gate_side = (
        (self.postprocess_service.rank_outcomes(final_prob)[0][0]
         if experience_gate_locked else None)
    )
    # ── xG「过热」降级标记 ────────────────────────────────────────────
    # 独立于盘口：近期净 xG 强烈支持当前 favorite 时判定市场"反应过度"，
    # 该子集实测命中率更低（hold-out 剔除后 +3.7pp）。只打低置信标记、
    # 不改方向/概率，供下游与网页据此降级出手（分层出手）。经验闸门已锁定
    # 的高置信场不参与降级（两套信号互不覆盖）。
    xg_overheat_diag = self._detect_xg_overheat(
        league_code=league_code,
        home_team=home_team,
        away_team=away_team,
        match_date=match_date,
        final_prob=final_prob,
        policy=league_strategy_policy,
    )
    xg_overheat_flag = bool(xg_overheat_diag.get('applied')) and not experience_gate_locked
    xg_overheat_diag['effective'] = xg_overheat_flag
    realtime['context_applied']['xg_overheat'] = xg_overheat_diag

    anchor_ranked_probabilities = list(ranked_probabilities)
    preliminary_upset_potential = self._build_preliminary_upset_potential(
        home_team=home_team,
        away_team=away_team,
        league_code=league_code,
        strength_diff=strength_diff,
        predicted_outcome=ranked_probabilities[0][0] if ranked_probabilities else '平局',
        asian_handicap=asian_handicap,
        european_odds=european_odds,
        match_intelligence=match_intelligence,
    )
    realtime['context_applied']['preliminary_upset_signal'] = {
        'available': bool(preliminary_upset_potential.get('available')),
        'motivation_risk': preliminary_upset_potential.get('motivation_risk') or {},
        'handicap_strength_mismatch': preliminary_upset_potential.get('handicap_strength_mismatch') or {},
    }
    review_stage_input = dict(final_prob)
    final_prob, review_outcome_diag = self.postprocess_service.apply_review_outcome_adjustment(
        final_probabilities=final_prob,
        league_code=league_code,
        strength_diff=strength_diff,
        asian_handicap=asian_handicap,
        current_odds=current_odds,
        review_learning=review_learning,
        match_intelligence=match_intelligence,
        upset_potential=preliminary_upset_potential,
        strategy_policy=league_strategy_policy,
    )
    review_stage_cap_diag: Dict[str, Any] = {'applied': False, 'stage': 'review_outcome_adjustment'}
    if isinstance(review_outcome_diag, dict) and review_outcome_diag.get('applied'):
        final_prob, review_stage_cap_diag = self._apply_near_tie_stage_cap(
            before_prob=review_stage_input,
            after_prob=final_prob,
            stage_name='review_outcome_adjustment',
        )
        final_prob = arbitrate_outcome_stage(
            'review_outcome_adjustment',
            final_prob,
            review_outcome_diag,
            source_group='review_learning',
        )
        ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
    else:
        final_prob = dict(review_stage_input)
        arbitrate_outcome_stage(
            'review_outcome_adjustment',
            final_prob,
            review_outcome_diag,
            source_group='review_learning',
        )
    realtime['context_applied']['review_outcome_adjustment'] = review_outcome_diag
    realtime['context_applied']['review_outcome_stage_cap'] = review_stage_cap_diag
    match_intel_stage_input = dict(final_prob)
    final_prob, match_intel_diag = self.match_intelligence_engine._apply_match_intelligence_adjustment(final_prob=final_prob, match_intelligence=match_intelligence)
    match_intel_stage_cap_diag: Dict[str, Any] = {'applied': False, 'stage': 'match_intelligence_adjustment'}
    if isinstance(match_intel_diag, dict):
        if match_intel_diag.get('applied'):
            final_prob, match_intel_stage_cap_diag = self._apply_near_tie_stage_cap(
                before_prob=match_intel_stage_input,
                after_prob=final_prob,
                stage_name='match_intelligence_adjustment',
            )
            final_prob = arbitrate_outcome_stage(
                'match_intelligence_adjustment',
                final_prob,
                match_intel_diag,
                source_group='match_intelligence',
            )
        else:
            final_prob = dict(match_intel_stage_input)
            arbitrate_outcome_stage(
                'match_intelligence_adjustment',
                final_prob,
                match_intel_diag,
                source_group='match_intelligence',
            )
        realtime['context_applied']['match_intelligence_adjustment'] = match_intel_diag
        realtime['context_applied']['match_intelligence_stage_cap'] = match_intel_stage_cap_diag
        retry_motivation = preliminary_upset_potential.get('motivation_risk') if isinstance(preliminary_upset_potential, dict) and isinstance(preliminary_upset_potential.get('motivation_risk'), dict) else {}
        retry_ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
        retry_top_label = retry_ranked_probabilities[0][0] if retry_ranked_probabilities else ''
        retry_home = float(final_prob.get('home_win', 0.0))
        retry_draw = float(final_prob.get('draw', 0.0))
        retry_away = float(final_prob.get('away_win', 0.0))
        retry_top_lead = retry_home - max(retry_draw, retry_away) if retry_top_label == '主胜' else 0.0
        retry_signals = [
            str(item).strip()
            for item in ((review_outcome_diag or {}).get('signals') or [])
            if str(item).strip()
        ]
        retry_strategy = LeagueStrategyRegistry.get(league_code)

        def retry_fallback(_ctx: RetryReviewContext) -> RetryReviewResult:
            return RetryReviewResult(
                eligible=False,
                retry_upset_signal=None,
                diag={
                    'league_code': league_code,
                    'top_label': retry_top_label,
                    'motivation_risk': retry_motivation,
                    'strong_away_motivation': False,
                    'balanced_home_top_case': False,
                    'top_lead': round(float(retry_top_lead), 4),
                    'has_premier_away_support': False,
                },
            )

        retry_context = RetryReviewContext(
            league_code=league_code,
            final_probabilities=dict(final_prob),
            review_outcome_signals=retry_signals,
            motivation_risk=retry_motivation,
            preliminary_upset_potential=preliminary_upset_potential,
            top_label=retry_top_label,
            top_lead=retry_top_lead,
            home_prob=retry_home,
            draw_prob=retry_draw,
            away_prob=retry_away,
        )
        retry_result = retry_strategy.resolve_retry_review(retry_context, fallback=retry_fallback)
        should_retry_review_after_match_intelligence = bool(retry_result.eligible)
        retry_diag = dict(retry_result.diag or {})
        realtime['context_applied']['review_outcome_retry_gate'] = {
            'eligible': should_retry_review_after_match_intelligence,
            'league_code': league_code,
            'top_label': retry_diag.get('top_label', retry_top_label),
            'motivation_risk': retry_diag.get('motivation_risk', retry_motivation),
            'strong_away_motivation': bool(retry_diag.get('strong_away_motivation')),
            'balanced_home_top_case': bool(retry_diag.get('balanced_home_top_case')),
            'top_lead': retry_diag.get('top_lead', round(float(retry_top_lead), 4)),
            'has_premier_away_support': bool(retry_diag.get('has_premier_away_support')),
        }
        if should_retry_review_after_match_intelligence:
            review_retry_upset_signal = retry_result.retry_upset_signal or {}
            review_retry_prob, review_retry_diag = self.postprocess_service.apply_review_outcome_adjustment(
                final_probabilities=final_prob,
                league_code=league_code,
                strength_diff=strength_diff,
                asian_handicap=asian_handicap,
                current_odds=current_odds,
                review_learning=review_learning,
                match_intelligence=match_intelligence,
                upset_potential=review_retry_upset_signal,
                strategy_policy=league_strategy_policy,
            )
            if isinstance(review_retry_diag, dict):
                review_retry_diag = dict(review_retry_diag)
                review_retry_diag['retry_after_match_intelligence'] = True
                realtime['context_applied']['review_outcome_adjustment_retry'] = review_retry_diag
                if review_retry_diag.get('applied'):
                    final_prob = arbitrate_outcome_stage(
                        'review_outcome_adjustment_retry',
                        review_retry_prob,
                        review_retry_diag,
                        source_group='review_learning',
                        independent=False,
                    )
                    review_outcome_diag = review_retry_diag
                    realtime['context_applied']['review_outcome_adjustment'] = review_retry_diag
                    ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
    over_under, over_under_diag = self.build_real_market_over_under(
        home_lambda=home_lambda,
        away_lambda=away_lambda,
        current_odds=current_odds,
        analysis_context=analysis_context,
        match_intelligence=match_intelligence,
        realtime_context_applied=realtime['context_applied'],
        league_code=league_code,
    )
    realtime['context_applied']['over_under_guard'] = over_under_diag
    over_under, review_ou_diag = self.postprocess_service.apply_review_over_under_adjustment(
        over_under=over_under,
        league_code=league_code,
        review_learning=review_learning,
        match_intelligence=match_intelligence,
        suppress_over_shift=suppress_review_over_push,
    )
    realtime['context_applied']['review_over_under_adjustment'] = review_ou_diag
    over_under, final_ou_diag = self.finalize_over_under_decision(
        over_under=over_under,
        current_odds=current_odds,
        league_code=league_code,
    )
    realtime['context_applied']['over_under_final_guard'] = final_ou_diag
    real_ou_stage_input = dict(final_prob)
    final_prob, real_ou_outcome_diag = self.apply_real_totals_outcome_adjustment(
        final_prob=final_prob,
        current_odds=current_odds,
        over_under=over_under,
    )
    real_ou_stage_cap_diag: Dict[str, Any] = {'applied': False, 'stage': 'real_market_over_under_outcome_adjustment'}
    if isinstance(real_ou_outcome_diag, dict) and real_ou_outcome_diag.get('applied'):
        final_prob, real_ou_stage_cap_diag = self._apply_near_tie_stage_cap(
            before_prob=real_ou_stage_input,
            after_prob=final_prob,
            stage_name='real_market_over_under_outcome_adjustment',
        )
        final_prob = arbitrate_outcome_stage(
            'real_market_over_under_outcome_adjustment',
            final_prob,
            real_ou_outcome_diag,
            source_group='totals_market',
        )
    else:
        final_prob = dict(real_ou_stage_input)
        arbitrate_outcome_stage(
            'real_market_over_under_outcome_adjustment',
            final_prob,
            real_ou_outcome_diag,
            source_group='totals_market',
        )
    realtime['context_applied']['real_market_over_under_outcome_adjustment'] = real_ou_outcome_diag
    realtime['context_applied']['real_market_over_under_stage_cap'] = real_ou_stage_cap_diag
    draw_guard_stage_input = dict(final_prob)
    final_prob, draw_guard_diag = self._apply_draw_confirmation_guard(
        final_prob=final_prob,
        current_odds=current_odds,
        over_under=over_under,
        match_intelligence=match_intelligence,
        review_outcome_diag=review_outcome_diag,
        strategy_policy=league_strategy_policy,
    )
    draw_guard_stage_cap_diag: Dict[str, Any] = {'applied': False, 'stage': 'draw_confirmation_guard'}
    if isinstance(draw_guard_diag, dict) and draw_guard_diag.get('applied'):
        final_prob, draw_guard_stage_cap_diag = self._apply_near_tie_stage_cap(
            before_prob=draw_guard_stage_input,
            after_prob=final_prob,
            stage_name='draw_confirmation_guard',
        )
        final_prob = arbitrate_outcome_stage(
            'draw_confirmation_guard',
            final_prob,
            draw_guard_diag,
            source_group='draw_market_confirmation',
        )
    else:
        final_prob = dict(draw_guard_stage_input)
        arbitrate_outcome_stage(
            'draw_confirmation_guard',
            final_prob,
            draw_guard_diag,
            source_group='draw_market_confirmation',
        )
    realtime['context_applied']['draw_confirmation_guard'] = draw_guard_diag
    realtime['context_applied']['draw_confirmation_stage_cap'] = draw_guard_stage_cap_diag
    sentiment_adj_diag: Dict[str, Any] = {'applied': False}
    market_sentiment: Dict[str, Any] = {}
    try:
        market_sentiment = self.detect_market_movement_sentiment(
            european_odds=european_odds,
            asian_handicap=asian_handicap,
        )
        realtime['context_applied']['market_movement_sentiment'] = market_sentiment
        sentiment_stage_input = dict(final_prob)
        final_prob, sentiment_adj_diag = self.apply_market_sentiment_adjustment(
            final_prob=final_prob,
            sentiment=market_sentiment,
        )
        sentiment_stage_cap_diag: Dict[str, Any] = {'applied': False, 'stage': 'market_sentiment_adjustment'}
        if isinstance(sentiment_adj_diag, dict) and sentiment_adj_diag.get('applied'):
            final_prob, sentiment_stage_cap_diag = self._apply_near_tie_stage_cap(
                before_prob=sentiment_stage_input,
                after_prob=final_prob,
                stage_name='market_sentiment_adjustment',
            )
            final_prob = arbitrate_outcome_stage(
                'market_sentiment_adjustment',
                final_prob,
                sentiment_adj_diag,
                source_group='market_movement',
            )
        else:
            final_prob = dict(sentiment_stage_input)
            arbitrate_outcome_stage(
                'market_sentiment_adjustment',
                final_prob,
                sentiment_adj_diag,
                source_group='market_movement',
            )
        realtime['context_applied']['market_sentiment_adjustment'] = sentiment_adj_diag
        realtime['context_applied']['market_sentiment_stage_cap'] = sentiment_stage_cap_diag
    except Exception as exc:
        realtime['context_applied']['market_sentiment_adjustment'] = {'applied': False, 'error': str(exc)}
    operation_adj_diag: Dict[str, Any] = {'applied': False}
    try:
        ou_market_signal = self.postprocess_service.extract_over_under_market_signal(current_odds)
        operation_pattern = self.classify_market_operation_pattern(
            league_code=league_code,
            european_odds=european_odds,
            asian_handicap=asian_handicap,
            ou_signal=ou_market_signal,
            kelly=current_odds.get('凯利') if isinstance(current_odds, dict) else None,
            market_sentiment=realtime['context_applied'].get('market_movement_sentiment'),
        )
        realtime['context_applied']['market_operation_pattern'] = operation_pattern
        from domain.operation_weight_learner import extract_delta_vector
        operation_delta_vector = extract_delta_vector(
            european_odds,
            asian_handicap,
            current_odds.get('凯利') if isinstance(current_odds, dict) else None,
            self._parse_handicap_value,
        )
        realtime['context_applied']['market_operation_delta_vector'] = operation_delta_vector
        operation_stage_input = dict(final_prob)
        final_prob, operation_adj_diag = self.apply_market_operation_adjustment(
            final_prob=final_prob,
            pattern_diag=operation_pattern,
            delta_vector=operation_delta_vector,
            league_code=league_code,
            match_date=match_date,
        )
        operation_stage_cap_diag: Dict[str, Any] = {'applied': False, 'stage': 'market_operation_adjustment'}
        if isinstance(operation_adj_diag, dict) and operation_adj_diag.get('applied'):
            final_prob, operation_stage_cap_diag = self._apply_near_tie_stage_cap(
                before_prob=operation_stage_input,
                after_prob=final_prob,
                stage_name='market_operation_adjustment',
            )
            final_prob = arbitrate_outcome_stage(
                'market_operation_adjustment',
                final_prob,
                operation_adj_diag,
                source_group='market_movement',
                independent=False,
            )
        else:
            final_prob = dict(operation_stage_input)
            arbitrate_outcome_stage(
                'market_operation_adjustment',
                final_prob,
                operation_adj_diag,
                source_group='market_movement',
                independent=False,
            )
        realtime['context_applied']['market_operation_adjustment'] = operation_adj_diag
        realtime['context_applied']['market_operation_stage_cap'] = operation_stage_cap_diag
    except Exception as exc:
        realtime['context_applied']['market_operation_adjustment'] = {'applied': False, 'error': str(exc)}
    operation_adj_diag = realtime['context_applied'].get('market_operation_adjustment') if isinstance(realtime['context_applied'].get('market_operation_adjustment'), dict) else operation_adj_diag
    anchor_ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
    ranked_probabilities = list(anchor_ranked_probabilities)
    main_prediction = ranked_probabilities[0][0]
    confidence = ranked_probabilities[0][1]

    lightweight_rag_decision = {}
    upset_potential = self.upset_analyzer.assess_upset_potential(
        home_team=home_team,
        away_team=away_team,
        league_code=league_code,
        strength_diff=strength_diff,
        home_strength=home_strength,
        away_strength=away_strength,
        predicted_outcome=main_prediction,
        confidence=confidence,
        historical_odds_reference=historical_odds_reference,
        asian_handicap=asian_handicap,
        european_odds=european_odds,
        over_under_odds=current_odds.get('大小球') if isinstance(current_odds, dict) else None,
        match_intelligence=match_intelligence,
    )
    realtime['context_applied']['full_upset_signal'] = {
        'available': bool(isinstance(upset_potential, dict) and upset_potential),
        'level': upset_potential.get('level') if isinstance(upset_potential, dict) else None,
        'similar_cases_count': int(upset_potential.get('similar_cases_count') or 0) if isinstance(upset_potential, dict) else 0,
        'risk_score_detail': upset_potential.get('risk_score_detail') if isinstance(upset_potential, dict) else {},
        'case_knowledge': upset_potential.get('case_knowledge') if isinstance(upset_potential, dict) else {},
        'euro_upset_similarity': upset_potential.get('euro_upset_similarity') if isinstance(upset_potential, dict) else {},
    }
    euro_candidate_prob, euro_upset_similarity_adjustment = self._apply_euro_upset_similarity_adjustment(
        final_prob,
        upset_potential=upset_potential,
        current_prediction=main_prediction,
        experience_gate_locked=experience_gate_locked,
    )
    realtime['context_applied']['euro_upset_similarity_adjustment'] = euro_upset_similarity_adjustment
    if euro_upset_similarity_adjustment.get('applied'):
        final_prob = arbitrate_outcome_stage(
            'euro_upset_similarity_adjustment',
            euro_candidate_prob,
            euro_upset_similarity_adjustment,
            source_group='historical_market_similarity',
            independent=False,
        )
        ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
        main_prediction = ranked_probabilities[0][0]
        confidence = ranked_probabilities[0][1]
    else:
        arbitrate_outcome_stage(
            'euro_upset_similarity_adjustment',
            final_prob,
            euro_upset_similarity_adjustment,
            source_group='historical_market_similarity',
            independent=False,
        )
    laliga_candidate_prob, laliga_home_pump_trap_adjustment = self._apply_laliga_home_pump_trap_adjustment(
        final_prob,
        upset_potential=upset_potential,
        current_prediction=main_prediction,
        experience_gate_locked=experience_gate_locked,
    )
    if league_code == 'la_liga' and laliga_home_pump_trap_adjustment.get('applied'):
        trap_flip_gate = self._qualify_laliga_home_pump_trap_flip(
            review_outcome_diag,
            min_sample_count=int(league_strategy_policy.get('laliga_home_pump_trap_flip_min_samples') or 3),
            min_miss_rate=float(league_strategy_policy.get('laliga_home_pump_trap_flip_min_miss_rate') or 0.45),
        )
        laliga_home_pump_trap_adjustment['direction_flip_gate'] = trap_flip_gate
        laliga_home_pump_trap_adjustment['strategy_allow_flip'] = bool(trap_flip_gate['qualified'])
    realtime['context_applied']['laliga_home_pump_trap_adjustment'] = laliga_home_pump_trap_adjustment
    if laliga_home_pump_trap_adjustment.get('applied'):
        final_prob = arbitrate_outcome_stage(
            'laliga_home_pump_trap_adjustment',
            laliga_candidate_prob,
            laliga_home_pump_trap_adjustment,
            source_group='market_movement',
            independent=False,
        )
        ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
        main_prediction = ranked_probabilities[0][0]
        confidence = ranked_probabilities[0][1]
    else:
        arbitrate_outcome_stage(
            'laliga_home_pump_trap_adjustment',
            final_prob,
            laliga_home_pump_trap_adjustment,
            source_group='market_movement',
            independent=False,
        )
    serie_a_upset_knowledge_retry_gate = self._build_serie_a_upset_knowledge_retry_gate(
        final_prob=final_prob,
        review_outcome_diag=review_outcome_diag,
        draw_guard_diag=draw_guard_diag,
        upset_potential=upset_potential,
        main_prediction=main_prediction,
        league_code=league_code,
    )
    realtime['context_applied']['serie_a_upset_knowledge_retry_gate'] = serie_a_upset_knowledge_retry_gate
    if serie_a_upset_knowledge_retry_gate.get('eligible'):
        review_retry_signal = {
            'available': True,
            'motivation_risk': review_outcome_diag.get('motivation_risk') if isinstance(review_outcome_diag, dict) and isinstance(review_outcome_diag.get('motivation_risk'), dict) else {},
            'handicap_strength_mismatch': review_outcome_diag.get('handicap_strength_mismatch') if isinstance(review_outcome_diag, dict) and isinstance(review_outcome_diag.get('handicap_strength_mismatch'), dict) else {},
            'risk_score_detail': upset_potential.get('risk_score_detail') if isinstance(upset_potential, dict) else {},
            'historical_odds_reference': upset_potential.get('historical_odds_reference') if isinstance(upset_potential, dict) else {},
            'case_knowledge': upset_potential.get('case_knowledge') if isinstance(upset_potential, dict) else {},
            'similar_cases_count': int(upset_potential.get('similar_cases_count') or 0) if isinstance(upset_potential, dict) else 0,
        }
        review_retry_prob, review_retry_diag = self.postprocess_service.apply_review_outcome_adjustment(
            final_probabilities=final_prob,
            league_code=league_code,
            strength_diff=strength_diff,
            asian_handicap=asian_handicap,
            current_odds=current_odds,
            review_learning=review_learning,
            match_intelligence=match_intelligence,
            upset_potential=review_retry_signal,
            strategy_policy=league_strategy_policy,
        )
        if isinstance(review_retry_diag, dict):
            review_retry_diag = dict(review_retry_diag)
            review_retry_diag['retry_from_full_upset_knowledge'] = True
            retry_shift = review_retry_diag.get('applied_shift') if isinstance(review_retry_diag.get('applied_shift'), dict) else {}
            retry_shift['draw_shift'] = max(
                float(retry_shift.get('draw_shift') or 0.0),
                float(serie_a_upset_knowledge_retry_gate.get('draw_shift') or 0.0),
            )
            retry_shift['away_shift'] = max(
                float(retry_shift.get('away_shift') or 0.0),
                float(serie_a_upset_knowledge_retry_gate.get('away_shift') or 0.0),
            )
            review_retry_diag['applied_shift'] = retry_shift
            retry_signals = [str(item).strip() for item in (review_retry_diag.get('signals') or []) if str(item).strip()]
            for signal_name in (
                'review-league-serie-a-draw-to-away-relief',
                'review-league-serie-a-soft-draw-away-entry',
                'review-league-serie-a-upset-knowledge-retry',
            ):
                if signal_name not in retry_signals:
                    retry_signals.append(signal_name)
            review_retry_diag['signals'] = retry_signals
            realtime['context_applied']['review_outcome_adjustment_full_upset_retry'] = review_retry_diag
            knowledge_draw_shift = float(serie_a_upset_knowledge_retry_gate.get('draw_shift') or 0.0)
            knowledge_away_shift = float(serie_a_upset_knowledge_retry_gate.get('away_shift') or 0.0)
            retry_candidate_prob = self.postprocess_service._shift_from_side_to_targets(
                review_retry_prob,
                from_key='home_win',
                draw_shift=knowledge_draw_shift,
                away_shift=knowledge_away_shift,
            )
            final_prob = arbitrate_outcome_stage(
                'review_outcome_adjustment_full_upset_retry',
                retry_candidate_prob,
                review_retry_diag,
                source_group='review_learning',
                independent=False,
            )
            retry_draw_guard_prob, draw_guard_diag = self._apply_draw_confirmation_guard(
                final_prob=final_prob,
                current_odds=current_odds,
                over_under=over_under,
                match_intelligence=match_intelligence,
                review_outcome_diag=review_retry_diag,
            )
            final_prob = arbitrate_outcome_stage(
                'draw_confirmation_guard_retry',
                retry_draw_guard_prob,
                draw_guard_diag,
                source_group='draw_market_confirmation',
                independent=False,
            )
            realtime['context_applied']['draw_confirmation_guard'] = draw_guard_diag
            review_outcome_diag = review_retry_diag
            realtime['context_applied']['review_outcome_adjustment'] = review_retry_diag
            ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
            main_prediction = ranked_probabilities[0][0]
            confidence = ranked_probabilities[0][1]
    return PosteriorResult(
        adjustment_ledger=adjustment_ledger,
        anchor_ranked_probabilities=anchor_ranked_probabilities,
        arbitrator=arbitrator,
        confidence=confidence,
        draw_guard_diag=draw_guard_diag,
        experience_gate_locked=experience_gate_locked,
        experience_gate_prob=experience_gate_prob,
        experience_gate_side=experience_gate_side,
        final_prob=final_prob,
        historical_odds_reference=historical_odds_reference,
        lightweight_rag_decision=lightweight_rag_decision,
        live_adj_diag=live_adj_diag,
        main_prediction=main_prediction,
        market_sentiment=market_sentiment,
        match_intel_diag=match_intel_diag,
        match_intelligence=match_intelligence,
        model_fusion_analysis=model_fusion_analysis,
        operation_adj_diag=operation_adj_diag,
        over_under=over_under,
        ranked_probabilities=ranked_probabilities,
        real_ou_outcome_diag=real_ou_outcome_diag,
        review_outcome_diag=review_outcome_diag,
        sentiment_adj_diag=sentiment_adj_diag,
        upset_potential=upset_potential,
        xg_overheat_diag=xg_overheat_diag,
        xg_overheat_flag=xg_overheat_flag,
    )
