"""推理阶段：Direction；显式输入与输出，不改变规则顺序。"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from domain.adjustment_ledger import AdjustmentLedger
from domain.outcome_arbitration import OutcomeArbitrator


@dataclass(frozen=True)
class DirectionInputs:
    adjustment_ledger: AdjustmentLedger
    anchor_ranked_probabilities: List[Tuple[str, float]]
    arbitrator: OutcomeArbitrator
    confidence: float
    current_odds: Optional[Dict[str, Any]]
    draw_guard_diag: Dict[str, Any]
    european_odds: Optional[Dict[str, Any]]
    execution_stages: Dict[str, Any]
    experience_gate_locked: bool
    experience_gate_prob: Optional[Dict[str, float]]
    experience_gate_side: Optional[str]
    final_prob: Dict[str, float]
    home_advantage: float
    league_code: str
    league_strategy_policy: Dict[str, Any]
    main_prediction: str
    market_sentiment: Dict[str, Any]
    match_date: str
    match_intel_diag: Dict[str, Any]
    operation_adj_diag: Dict[str, Any]
    ranked_probabilities: List[Tuple[str, float]]
    realtime: Dict[str, Any]
    review_outcome_diag: Dict[str, Any]
    sentiment_adj_diag: Dict[str, Any]
    upset_potential: Dict[str, Any]


@dataclass(frozen=True)
class DirectionResult:
    home_venue_draw_enabled: bool
    home_venue_market_draw_floor: float
    home_venue_gap_threshold: float
    confidence: float
    final_prob: Dict[str, float]
    league_final_direction_diag: Dict[str, Any]
    main_prediction: str
    ranked_probabilities: List[Tuple[str, float]]


def guard_direction(self, inputs: DirectionInputs) -> DirectionResult:
    adjustment_ledger = inputs.adjustment_ledger
    anchor_ranked_probabilities = inputs.anchor_ranked_probabilities
    arbitrator = inputs.arbitrator
    confidence = inputs.confidence
    current_odds = inputs.current_odds
    draw_guard_diag = inputs.draw_guard_diag
    european_odds = inputs.european_odds
    execution_stages = inputs.execution_stages
    experience_gate_locked = inputs.experience_gate_locked
    experience_gate_prob = inputs.experience_gate_prob
    experience_gate_side = inputs.experience_gate_side
    final_prob = inputs.final_prob
    home_advantage = inputs.home_advantage
    league_code = inputs.league_code
    league_strategy_policy = inputs.league_strategy_policy
    main_prediction = inputs.main_prediction
    market_sentiment = inputs.market_sentiment
    match_date = inputs.match_date
    match_intel_diag = inputs.match_intel_diag
    operation_adj_diag = inputs.operation_adj_diag
    ranked_probabilities = inputs.ranked_probabilities
    realtime = inputs.realtime
    review_outcome_diag = inputs.review_outcome_diag
    sentiment_adj_diag = inputs.sentiment_adj_diag
    upset_potential = inputs.upset_potential
    arbitrate_outcome_stage = arbitrator.apply
    arbitrate_outcome_decision = arbitrator.decide
    # 联赛级浅盘提平配置：个别联赛（西甲）实证存在「几乎不押平、实际平局多」的方向
    # 偏差，画像里显式开启 draw_proximity_home_venue 后，即便主场非中立也按更严的市场
    # 平局门槛提平。默认关闭，其余联赛/世界杯零回归。
    _dp_home_venue_cfg = {}
    try:
        _resolved_profile = self.profile_resolver.resolve(league_code)
        _cfg = _resolved_profile.get('draw_proximity_home_venue')
        if isinstance(_cfg, dict):
            _dp_home_venue_cfg = _cfg
    except Exception:
        _dp_home_venue_cfg = {}
    home_venue_draw_enabled = bool(_dp_home_venue_cfg.get('enabled'))
    try:
        home_venue_gap_threshold = float(_dp_home_venue_cfg.get('gap_threshold', 0.05))
    except (TypeError, ValueError):
        home_venue_gap_threshold = 0.05
    try:
        home_venue_market_draw_floor = float(_dp_home_venue_cfg.get('market_draw_floor', 0.27))
    except (TypeError, ValueError):
        home_venue_market_draw_floor = 0.27
    ranked_probabilities, draw_proximity_diag = self._apply_draw_proximity_promotion(
        ranked_probabilities=ranked_probabilities,
        european_odds=european_odds,
        home_advantage=home_advantage,
        home_venue_draw_enabled=home_venue_draw_enabled,
        home_venue_gap_threshold=home_venue_gap_threshold,
        home_venue_market_draw_floor=home_venue_market_draw_floor,
    )
    realtime['context_applied']['draw_proximity_promotion'] = draw_proximity_diag
    # 提平是「改判最终方向」的决策，不是临时扰动。若不同步锚点，紧随其后的
    # cumulative_near_tie_cap（以 anchor_prob 为对照）与 outcome_stability_guard
    # （gap<=0.012 且当前 top≠anchor_top 时把 anchor 提回）会把提平当噪声翻掉——
    # 实测西甲 6 场提平被 stability_guard 全部翻回、A/B 净变化=0。这里把提平后的
    # 排序回写为新锚点与 final_prob，使下游守护以提平方向为基准，不再翻回。
    # 未提平场次（applied=False）零变化。
    if draw_proximity_diag.get('applied'):
        anchor_ranked_probabilities = list(ranked_probabilities)
        main_prediction = ranked_probabilities[0][0]
        confidence = ranked_probabilities[0][1]
        _dp_synced = {
            'home_win': next((float(p) for lab, p in ranked_probabilities if str(lab).strip() == '主胜'), 0.0),
            'draw': next((float(p) for lab, p in ranked_probabilities if str(lab).strip() == '平局'), 0.0),
            'away_win': next((float(p) for lab, p in ranked_probabilities if str(lab).strip() == '客胜'), 0.0),
        }
        if sum(_dp_synced.values()) > 0:
            final_prob = self._normalize_prob_dict(_dp_synced)
    cumulative_stage_cap_diag: Dict[str, Any] = {'applied': False}
    current_prob_map = {
        'home_win': next((float(prob) for label, prob in ranked_probabilities if label == '主胜'), 0.0),
        'draw': next((float(prob) for label, prob in ranked_probabilities if label == '平局'), 0.0),
        'away_win': next((float(prob) for label, prob in ranked_probabilities if label == '客胜'), 0.0),
    }
    current_prob_map = self._normalize_prob_dict(current_prob_map)
    current_before_cumulative = dict(current_prob_map)
    current_prob_map, cumulative_stage_cap_diag = self._apply_cumulative_near_tie_cap(
        anchor_prob={
            'home_win': next((float(prob) for label, prob in anchor_ranked_probabilities if label == '主胜'), 0.0),
            'draw': next((float(prob) for label, prob in anchor_ranked_probabilities if label == '平局'), 0.0),
            'away_win': next((float(prob) for label, prob in anchor_ranked_probabilities if label == '客胜'), 0.0),
        },
        current_prob=current_prob_map,
    )
    if cumulative_stage_cap_diag.get('applied'):
        ranked_probabilities = self.postprocess_service.rank_outcomes(current_prob_map)
        final_prob = dict(current_prob_map)
    realtime['context_applied']['cumulative_outcome_stage_cap'] = cumulative_stage_cap_diag
    ranked_probabilities, outcome_stability_diag = self._apply_outcome_stability_guard(
        ranked_probabilities=ranked_probabilities,
        anchor_ranked_probabilities=anchor_ranked_probabilities,
        draw_guard_diag=draw_guard_diag,
        operation_adj_diag=operation_adj_diag,
        review_outcome_diag=review_outcome_diag,
        sentiment_adj_diag=sentiment_adj_diag,
    )
    realtime['context_applied']['outcome_stability_guard'] = outcome_stability_diag
    if draw_proximity_diag.get('applied') or cumulative_stage_cap_diag.get('applied') or outcome_stability_diag.get('applied'):
        main_prediction = ranked_probabilities[0][0]
        confidence = ranked_probabilities[0][1]
        # draw_proximity / outcome_stability 是纯重排步骤，只改 ranked 顺序，未回写 final_prob。
        # 若最终方向被这两步翻转却不同步 final_prob，下游比分 rescale、三轴一致性与结果装配
        # (final_probabilities) 会与 main_prediction 方向分裂。这里统一按最终 ranked 回写
        # final_prob，与上方 cumulative_stage_cap 命中时的回写口径保持一致（未翻转场次值不变）。
        synced_prob = {
            'home_win': next((float(prob) for label, prob in ranked_probabilities if str(label).strip() == '主胜'), 0.0),
            'draw': next((float(prob) for label, prob in ranked_probabilities if str(label).strip() == '平局'), 0.0),
            'away_win': next((float(prob) for label, prob in ranked_probabilities if str(label).strip() == '客胜'), 0.0),
        }
        if sum(synced_prob.values()) > 0:
            final_prob = self._normalize_prob_dict(synced_prob)
    final_prob = arbitrate_outcome_stage(
        'final_direction_arbitration',
        final_prob,
        {
            'applied': bool(
                draw_proximity_diag.get('applied')
                or cumulative_stage_cap_diag.get('applied')
                or outcome_stability_diag.get('applied')
            ),
            'signals': [
                name
                for name, payload in (
                    ('draw_proximity_promotion', draw_proximity_diag),
                    ('cumulative_outcome_stage_cap', cumulative_stage_cap_diag),
                    ('outcome_stability_guard', outcome_stability_diag),
                )
                if isinstance(payload, dict) and payload.get('applied')
            ],
        },
        source_group='final_direction_arbitration',
    )
    ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
    main_prediction = ranked_probabilities[0][0]
    confidence = ranked_probabilities[0][1]
    # 经验闸门方向守护：若本场被高置信经验闸门锁定，但下游各阶段把最终方向
    # 翻走了，则恢复到闸门锁定的概率分布（守住 62.5% 命中的经验方向）。
    # 仅当方向确实被翻转时才恢复，未翻转场次零变化。
    gate_restore_diag: Dict[str, Any] = {'applied': False}
    if experience_gate_locked and experience_gate_side and experience_gate_prob:
        current_side = ranked_probabilities[0][0] if ranked_probabilities else None
        if current_side != experience_gate_side:
            final_prob = dict(experience_gate_prob)
            ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
            main_prediction = ranked_probabilities[0][0]
            confidence = ranked_probabilities[0][1]
            gate_restore_diag = {
                'applied': True,
                'restored_side': experience_gate_side,
                'overridden_side': current_side,
            }
    realtime['context_applied']['experience_gate_restore'] = gate_restore_diag

    # 平局扶正：高平局概率 + 主客势均力敌时，把被 argmax 压制的平局扶正为最终方向。
    # 经验闸门锁定场不参与（闸门方向优先）；仅英超开启。
    draw_promote_diag: Dict[str, Any] = {'applied': False}
    pre_draw_promote_ranked = list(ranked_probabilities)
    pre_draw_promote_prediction = main_prediction
    try:
        if (self.DRAW_PROMOTE_ENABLED
                and league_code in self.DRAW_PROMOTE_LEAGUES
                and league_strategy_policy.get('draw_promote_enabled', True)
                and not experience_gate_locked):
            p_h = float(final_prob.get('home_win') or 0.0)
            p_d = float(final_prob.get('draw') or 0.0)
            p_a = float(final_prob.get('away_win') or 0.0)
            current_side = ranked_probabilities[0][0] if ranked_probabilities else None
            draw_promote_prob_min = float(league_strategy_policy.get('draw_promote_prob_min') or self.DRAW_PROMOTE_PROB_MIN)
            draw_promote_ha_gap_max = float(league_strategy_policy.get('draw_promote_ha_gap_max') or self.DRAW_PROMOTE_HA_GAP_MAX)
            if (current_side != '平局'
                    and p_d >= draw_promote_prob_min
                    and abs(p_h - p_a) < draw_promote_ha_gap_max):
                main_prediction = '平局'
                # 方向改判但不改动概率数值：把「平局」提到 ranked 首位，
                # 使下游结果构建（prediction=ranked[0][0]）与 main_prediction 一致。
                reordered = [item for item in ranked_probabilities if item[0] == '平局']
                reordered += [item for item in ranked_probabilities if item[0] != '平局']
                ranked_probabilities = reordered
                confidence = ranked_probabilities[0][1]
                draw_promote_diag = {
                    'applied': True,
                    'overridden_side': current_side,
                    'p_draw': round(p_d, 4),
                    'ha_gap': round(abs(p_h - p_a), 4),
                    'policy': {
                        'draw_promote_prob_min': round(draw_promote_prob_min, 4),
                        'draw_promote_ha_gap_max': round(draw_promote_ha_gap_max, 4),
                    },
                }
    except Exception as exc:
        draw_promote_diag = {'applied': False, 'reason': f'error:{type(exc).__name__}'}
    if draw_promote_diag.get('applied'):
        selected_prediction = arbitrate_outcome_decision(
            'draw_promote',
            main_prediction,
            draw_promote_diag,
            source_group='draw_decision',
        )
        if selected_prediction != main_prediction:
            ranked_probabilities = pre_draw_promote_ranked
            main_prediction = pre_draw_promote_prediction
            confidence = ranked_probabilities[0][1]
    realtime['context_applied']['draw_promote'] = draw_promote_diag

    pre_attribute_ranked = list(ranked_probabilities)
    pre_attribute_prediction = main_prediction
    ranked_probabilities, main_prediction, confidence, market_team_attr_diag = self._apply_market_team_attribute_route(
        league_code=league_code,
        match_date=match_date,
        current_odds=current_odds,
        realtime=realtime,
        ranked_probabilities=ranked_probabilities,
        main_prediction=main_prediction,
        confidence=confidence,
        experience_gate_locked=experience_gate_locked,
    )
    if market_team_attr_diag.get('applied'):
        selected_prediction = arbitrate_outcome_decision(
            'market_team_attribute_route',
            main_prediction,
            market_team_attr_diag,
            source_group='team_attribute_route',
        )
        if selected_prediction != main_prediction:
            ranked_probabilities = pre_attribute_ranked
            main_prediction = pre_attribute_prediction
            confidence = ranked_probabilities[0][1]
    realtime['context_applied']['market_team_attribute_route'] = market_team_attr_diag

    # 双选爆冷改判（DOUBLE_CHANCE，爆冷≥90）：全链爆冷指数≥阈值且盘口/实力错配达
    # 「高」级（机构防范冷门、建议「弱队不败或平局」）时，把强队胜改判为「弱队不败」
    # 双选 {平局, 弱队胜}。落地口径与 draw_promote 一致——只改判方向、重排 ranked、
    # 不改动概率数值：把双选集内概率更高一方提到 ranked 首位（成为 main_prediction），
    # 平局/弱队胜次之，强队胜落末位。经验闸门锁定场不参与（闸门方向优先）。
    double_chance_diag: Dict[str, Any] = {'applied': False}
    try:
        mismatch = (upset_potential.get('handicap_strength_mismatch')
                    if isinstance(upset_potential, dict) else None) or {}
        upset_index = float(upset_potential.get('index') or 0.0) if isinstance(upset_potential, dict) else 0.0
        weak_side = str(mismatch.get('weak_side') or '')
        suggested = str(mismatch.get('suggested_outcome') or '')
        double_chance_min = float(
            league_strategy_policy.get('double_chance_upset_min') or self.DOUBLE_CHANCE_UPSET_MIN
        )
        weak_label = {'home': '主胜', 'away': '客胜'}.get(weak_side)
        if (self.DOUBLE_CHANCE_ENABLED
                and league_code in self.DOUBLE_CHANCE_LEAGUES
                and not experience_gate_locked
                and weak_label is not None
                and upset_index >= double_chance_min
                and mismatch.get('mismatch_detected')
                and str(mismatch.get('mismatch_level') or '') == '高'
                and '防范冷门' in suggested
                and '不败' in suggested):
            current_side = ranked_probabilities[0][0] if ranked_probabilities else None
            # 双选集：{平局, 弱队胜}。只有当前 argmax 落在双选集之外（即押中了强队胜）
            # 才改判——若模型本已选中平局或弱队胜，方向已在双选集内，不动。
            double_set = {'平局', weak_label}
            if current_side not in double_set:
                prob_map = {label: float(prob) for label, prob in ranked_probabilities}
                # 双选集内概率更高的一方作为单一 main_prediction（对外仍是一个方向），
                # 另一双选成员次之，被改判的强队胜落到末位。
                lead_label = max(double_set, key=lambda lab: prob_map.get(lab, 0.0))
                other_label = (double_set - {lead_label}).pop()
                order = [lead_label, other_label]
                reordered = [item for item in ranked_probabilities if item[0] == lead_label]
                reordered += [item for item in ranked_probabilities if item[0] == other_label]
                reordered += [item for item in ranked_probabilities if item[0] not in double_set]
                ranked_probabilities = reordered
                main_prediction = ranked_probabilities[0][0]
                confidence = ranked_probabilities[0][1]
                double_chance_diag = {
                    'applied': True,
                    'overridden_side': current_side,
                    'weak_side': weak_side,
                    'double_chance': order,          # [main_prediction, 次选]
                    'upset_index': round(upset_index, 2),
                    'suggested_outcome': suggested,
                    'policy': {'double_chance_upset_min': round(double_chance_min, 2)},
                }
    except Exception as exc:
        double_chance_diag = {'applied': False, 'reason': f'error:{type(exc).__name__}'}
    realtime['context_applied']['double_chance'] = double_chance_diag
    execution_stages['posterior_ledger_final'] = dict(final_prob)

    guarded_candidate, league_final_direction_diag = self._apply_league_final_direction_guard(
        league_code=league_code,
        final_prob=final_prob,
        policy=league_strategy_policy,
        review_outcome_diag=review_outcome_diag,
        match_intel_diag=match_intel_diag,
        market_sentiment_diag=market_sentiment,
    )
    final_prob = arbitrate_outcome_stage(
        'league_final_direction_guard', guarded_candidate, league_final_direction_diag,
        source_group='league_direction_guard', independent=False,
    )
    realtime['context_applied']['adjustment_ledger'] = adjustment_ledger.snapshot()
    realtime['context_applied']['posterior_outcome_pipeline'] = adjustment_ledger.snapshot()
    if league_final_direction_diag.get('applied'):
        ranked_probabilities = self.postprocess_service.rank_outcomes(final_prob)
        main_prediction = ranked_probabilities[0][0]
        confidence = ranked_probabilities[0][1]
    realtime['context_applied']['league_final_direction_guard'] = league_final_direction_diag
    execution_stages['league_final_direction_guard'] = dict(final_prob)

    return DirectionResult(
        home_venue_draw_enabled=home_venue_draw_enabled,
        home_venue_market_draw_floor=home_venue_market_draw_floor,
        home_venue_gap_threshold=home_venue_gap_threshold,
        confidence=confidence,
        final_prob=final_prob,
        league_final_direction_diag=league_final_direction_diag,
        main_prediction=main_prediction,
        ranked_probabilities=ranked_probabilities,
    )
