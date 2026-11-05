"""盘口规则；状态与可覆写回调由 MarketContext 显式声明。"""

from __future__ import annotations
import math
from models import DixonColesModel
from domain.market_water import comparable_water_block
from domain.inference_rules import utils
from typing import Any, Dict, List, Optional, Tuple, Protocol, Callable
from pathlib import Path


OPERATION_WEIGHTS_MAX_AGE_DAYS = 30



class MarketContext(Protocol):
    OPERATION_WEIGHTS_MAX_AGE_DAYS: int
    _apply_draw_proximity_promotion: Callable[..., Any]
    _direction_matrix_bias: Callable[..., Any]
    _euro_movement_evidence: Callable[..., Any]
    _favor_label_from_side: Callable[..., Any]
    _load_operation_weights: Callable[..., Any]
    _market_implied_1x2: Callable[..., Any]
    _parse_handicap_value: Callable[..., Any]
    _promote_runner_up_to_top: Callable[..., Any]
    _resolve_effective_rho: Callable[..., Any]
    _to_float: Callable[..., Any]
    base_dir: Path
    model_fusion: Any
    weight_adjuster: Any


def apply_dynamic_weights(self: MarketContext, league_code: str, match_date: Optional[str] = None) -> Dict[str, Any]:
    try:
        diag = self.weight_adjuster.get_adjustment_diagnostics(league_code, match_date=match_date)
        weights = diag.get('final_weights')
        if weights and hasattr(self.model_fusion, 'set_model_weights'):
            self.model_fusion.set_model_weights(weights)
        return diag
    except Exception as exc:
        # 复用预测器时，验证异常不能沿用上一场已经调整的权重。
        if hasattr(self.model_fusion, 'set_model_weights'):
            self.model_fusion.set_model_weights(
                self.model_fusion.base_weights_for_league(league_code))
        return {'league_code': league_code, 'error': str(exc),
                'final_weights': self.model_fusion.model_weights.copy(),
                'retired_components': ['ensemble', *self.model_fusion.LEAGUE_RETIRED_COMPONENTS.get(league_code, ())],
                'weight_reason': 'league_default_after_validation_error'}


def _market_implied_1x2(self: MarketContext, european_odds: Optional[Dict[str, Any]]) -> Optional[Dict[str, float]]:
    """从欧赔 final 反推归一化市场隐含 1X2 概率；无有效赔率返回 None。"""
    if not isinstance(european_odds, dict):
        return None
    final = european_odds.get('final')
    if not isinstance(final, dict):
        return None
    oh = self._to_float(final.get('home'))
    od = self._to_float(final.get('draw'))
    oa = self._to_float(final.get('away'))
    if not oh or not od or not oa or min(oh, od, oa) <= 1.01:
        return None
    ph, pd, pa = 1.0 / oh, 1.0 / od, 1.0 / oa
    total = ph + pd + pa
    return {'home_win': ph / total, 'draw': pd / total, 'away_win': pa / total}


def _favor_label_from_side(side: Optional[str]) -> str:
    if str(side or '').strip() == 'home':
        return '主胜'
    if str(side or '').strip() == 'away':
        return '客胜'
    return ''


def _promote_runner_up_to_top(
    ranked_probabilities: List[Tuple[str, float]],
) -> List[Tuple[str, float]]:
    """把次高态提为最终方向：不仅换顺序，还交换 top-1/top-2 的概率数值，
    使被提项成为严格的数值 argmax。

    为什么必须换数值：提平后链路下游仍有多处按标签重建 prob_map 再
    rank_outcomes（如 cumulative_stage_cap），若只换顺序不换数值，原首选
    因数值更高会被重新排回 top-1，静默抹掉提平（实测西甲 6 场提平被此路径
    全部翻回）。交换数值后，被提项在整条后处理链里保持首位，且概率总和不变、
    仅在临门差（gap<=0.05）场触发，扰动极小。
    """
    if not ranked_probabilities or len(ranked_probabilities) < 2:
        return ranked_probabilities
    top_label, top_prob = ranked_probabilities[0]
    second_label, second_prob = ranked_probabilities[1]
    promoted = [
        (second_label, float(top_prob)),
        (top_label, float(second_prob)),
    ] + list(ranked_probabilities[2:])
    return promoted


def _finalize_home_venue_draw_decision(
    self: MarketContext, *, ranked_probabilities, european_odds, home_advantage,
    policy, ledger, locked=False, allow_flip=True,
):
    """复查联赛已有门槛；只提交方向，保留校准后的真实概率。"""
    diag = {'applied': False, 'reason': 'league_policy_disabled'}
    if not isinstance(policy, dict) or not policy.get('enabled'):
        return ranked_probabilities, diag
    if locked or not allow_flip:
        diag['reason'] = 'experience_gate_locked' if locked else 'league_flip_disabled'
        return ranked_probabilities, diag
    _candidate, diag = self._apply_draw_proximity_promotion(
        ranked_probabilities=ranked_probabilities,
        european_odds=european_odds, home_advantage=home_advantage,
        home_venue_draw_enabled=True,
        home_venue_gap_threshold=float(policy.get('gap_threshold', 0.05)),
        home_venue_market_draw_floor=float(policy.get('market_draw_floor', 0.27)),
    )
    diag['candidate_qualified'] = bool(diag.get('applied'))
    diag['applied'] = False
    if not diag['candidate_qualified']:
        return ranked_probabilities, diag
    selected, entry = ledger.arbitrate_decision(
        stage='final_draw_proximity_decision', candidate_top='draw',
        source_group='draw_market_confirmation', independent=False,
        evidence=[diag['reason']],
    )
    diag['adjustment_ledger'] = entry
    diag['applied'] = bool(entry['accepted'])
    if selected != 'draw' or not diag['applied']:
        return ranked_probabilities, diag
    # 排序表达最终决策，数值仍是各结果的校准概率，不能交换概率制造 argmax。
    return sorted(ranked_probabilities, key=lambda item: item[0] != '平局'), diag


def _apply_outcome_stability_guard(
    self: MarketContext,
    *,
    ranked_probabilities: List[Tuple[str, float]],
    anchor_ranked_probabilities: Optional[List[Tuple[str, float]]],
    draw_guard_diag: Optional[Dict[str, Any]] = None,
    operation_adj_diag: Optional[Dict[str, Any]] = None,
    review_outcome_diag: Optional[Dict[str, Any]] = None,
    sentiment_adj_diag: Optional[Dict[str, Any]] = None,
    gap_threshold: float = 0.012,
) -> Tuple[List[Tuple[str, float]], Dict[str, Any]]:
    diag: Dict[str, Any] = {'applied': False, 'eligible': False}
    if not ranked_probabilities or len(ranked_probabilities) < 2:
        diag['reason'] = 'insufficient_ranking'
        return ranked_probabilities, diag
    if not anchor_ranked_probabilities or len(anchor_ranked_probabilities) < 1:
        diag['reason'] = 'missing_anchor_ranking'
        return ranked_probabilities, diag

    anchor_top = str(anchor_ranked_probabilities[0][0] or '').strip()
    top_label, top_prob = ranked_probabilities[0]
    second_label, second_prob = ranked_probabilities[1]
    top_label = str(top_label or '').strip()
    second_label = str(second_label or '').strip()
    gap = float(top_prob or 0.0) - float(second_prob or 0.0)
    diag.update({
        'anchor_top': anchor_top,
        'current_top': top_label,
        'runner_up': second_label,
        'gap': round(float(gap), 4),
        'gap_threshold': gap_threshold,
    })
    if not anchor_top:
        diag['reason'] = 'empty_anchor_label'
        return ranked_probabilities, diag
    if gap > gap_threshold + 1e-9:
        diag['reason'] = 'gap_too_large'
        return ranked_probabilities, diag
    if top_label == anchor_top:
        diag['reason'] = 'top_label_unchanged'
        return ranked_probabilities, diag
    if second_label != anchor_top:
        diag['reason'] = 'anchor_not_runner_up'
        return ranked_probabilities, diag

    draw_guard_diag = draw_guard_diag if isinstance(draw_guard_diag, dict) else {}
    operation_adj_diag = operation_adj_diag if isinstance(operation_adj_diag, dict) else {}
    review_outcome_diag = review_outcome_diag if isinstance(review_outcome_diag, dict) else {}
    sentiment_adj_diag = sentiment_adj_diag if isinstance(sentiment_adj_diag, dict) else {}
    favored_label = self._favor_label_from_side(operation_adj_diag.get('favored_side'))
    draw_guard_applied = bool(draw_guard_diag.get('applied'))
    draw_guard_qualified = bool(draw_guard_diag.get('qualified'))
    operation_applied = bool(operation_adj_diag.get('applied'))
    operation_direction = str(operation_adj_diag.get('direction') or '').strip()
    sentiment_applied = bool(sentiment_adj_diag.get('applied'))
    review_applied = bool(review_outcome_diag.get('applied'))
    current_supported = bool(
        (top_label == '平局' and draw_guard_applied)
        or (operation_applied and operation_direction == 'endorse' and favored_label == top_label)
    )
    anchor_supported = bool(
        (anchor_top == '平局' and draw_guard_qualified and not draw_guard_applied)
        or (operation_applied and favored_label == anchor_top and operation_direction in {'endorse', 'deceptive'})
    )
    diag.update({
        'draw_guard_applied': draw_guard_applied,
        'draw_guard_qualified': draw_guard_qualified,
        'operation_applied': operation_applied,
        'operation_direction': operation_direction,
        'favored_label': favored_label,
        'review_applied': review_applied,
        'sentiment_applied': sentiment_applied,
        'current_supported': current_supported,
        'anchor_supported': anchor_supported,
    })
    diag['eligible'] = True
    if current_supported and not anchor_supported:
        diag['reason'] = 'current_top_has_confirming_signal'
        return ranked_probabilities, diag
    if not (anchor_supported or draw_guard_qualified or sentiment_applied or review_applied or operation_applied):
        diag['reason'] = 'no_instability_evidence'
        return ranked_probabilities, diag

    promoted = [item for item in ranked_probabilities if str(item[0] or '').strip() == anchor_top]
    remainder = [item for item in ranked_probabilities if str(item[0] or '').strip() != anchor_top]
    if not promoted:
        diag['reason'] = 'anchor_label_missing_from_current_ranking'
        return ranked_probabilities, diag
    reordered = promoted + remainder
    diag.update({
        'applied': True,
        'reason': 'anchor_top_reinstated_for_near_tie',
        'preferred_direction': anchor_top,
        'preferred_outcomes': [anchor_top, top_label],
    })
    return reordered, diag


def _apply_draw_proximity_promotion(
    self: MarketContext,
    *,
    ranked_probabilities: List[Tuple[str, float]],
    european_odds: Optional[Dict[str, Any]],
    home_advantage: float,
    gap_threshold: float = 0.05,
    market_draw_floor: float = 0.27,
    home_venue_draw_enabled: bool = False,
    home_venue_gap_threshold: float = 0.05,
    home_venue_market_draw_floor: float = 0.27,
) -> Tuple[List[Tuple[str, float]], Dict[str, Any]]:
    """平局接近触发：中立场地下，当平局排第 2 且与最高仅差 gap_threshold、
    且市场欧赔隐含平局相对偏高时，把平局提升为 top-1。

    仅在中立场地（home_advantage<=1.0，世界杯非东道主）启用：联赛 1.12 /
    友谊赛 1.03 / 东道主 1.08 均不触发，保证零回归。不改动概率本身，只调整
    最终选边，吃下 argmax 临门差（平局做次高态）的平局场次。

    联赛级例外（home_venue_draw_enabled=True）：个别联赛（如西甲）经实证存在
    「模型几乎从不押平、实际平局却很多」的系统性方向偏差。对这类联赛，即便主场
    非中立（HA>1.0），也允许在「平局排第 2 且 gap<=home_venue_gap_threshold 且
    市场隐含平局>=home_venue_market_draw_floor」时提平。市场平局门槛作为安全阀：
    只吃「市场自己也把平局定价得高」的场次，避免盲目提平误伤其他方向。
    """
    diag: Dict[str, Any] = {'applied': False}
    neutral_venue = home_advantage <= 1.0 + 1e-9
    if not neutral_venue and not home_venue_draw_enabled:
        diag['reason'] = 'venue_not_neutral'
        return ranked_probabilities, diag
    if not ranked_probabilities or len(ranked_probabilities) < 2:
        diag['reason'] = 'insufficient_ranking'
        return ranked_probabilities, diag
    top_label, top_prob = ranked_probabilities[0]
    second_label, second_prob = ranked_probabilities[1]
    if top_label == '平局' or second_label != '平局':
        diag['reason'] = 'draw_not_runner_up'
        return ranked_probabilities, diag
    gap = float(top_prob) - float(second_prob)
    diag['model_gap'] = round(gap, 4)
    market_probs = self._market_implied_1x2(european_odds)
    market_draw = float(market_probs.get('draw')) if isinstance(market_probs, dict) else None
    diag['market_draw'] = round(market_draw, 4) if market_draw is not None else None

    # 联赛级非中立场提平（例：西甲）：走独立、更严的市场平局门槛，不复用中立场的
    # low_confidence_draw_guard，避免影响世界杯/友谊赛既有口径。
    if not neutral_venue:
        diag['home_venue_gate'] = True
        if gap > home_venue_gap_threshold + 1e-9:
            diag['reason'] = 'home_venue_gap_too_large'
            return ranked_probabilities, diag
        if market_draw is None or market_draw < home_venue_market_draw_floor:
            diag['reason'] = 'home_venue_market_draw_not_elevated'
            return ranked_probabilities, diag
        promoted = self._promote_runner_up_to_top(ranked_probabilities)
        diag.update({
            'applied': True,
            'reason': 'home_venue_draw_proximity_promotion',
            'gap_threshold': home_venue_gap_threshold,
            'market_draw_floor': home_venue_market_draw_floor,
            'from_label': top_label,
            'to_label': '平局',
            'top_prob': round(float(top_prob), 4),
            'draw_prob': round(float(second_prob), 4),
        })
        return promoted, diag

    # 低置信防平：世界杯/中立赛程里，首选胜负低于 40% 且平局只落后 6 个百分点内，
    # 本质是三分布均衡盘。若市场隐含平局不低（>=27%），把「防平」提升为主口径，
    # 避免 37%-32% 这类弱客胜/弱主胜被写成单选方向。
    low_conf_draw_guard = bool(
        float(top_prob or 0.0) < 0.40
        and gap <= 0.06 + 1e-9
        and market_draw is not None
        and market_draw >= market_draw_floor
    )
    if low_conf_draw_guard:
        promoted = self._promote_runner_up_to_top(ranked_probabilities)
        diag.update({
            'applied': True,
            'reason': 'low_confidence_draw_guard',
            'gap_threshold': 0.06,
            'market_draw_floor': market_draw_floor,
            'from_label': top_label,
            'to_label': '平局',
            'top_prob': round(float(top_prob), 4),
            'draw_prob': round(float(second_prob), 4),
        })
        return promoted, diag

    if gap > gap_threshold + 1e-9:
        diag['reason'] = 'gap_too_large'
        return ranked_probabilities, diag
    if market_draw is None or market_draw < market_draw_floor:
        diag['reason'] = 'market_draw_not_elevated'
        return ranked_probabilities, diag
    promoted = self._promote_runner_up_to_top(ranked_probabilities)
    diag.update({
        'applied': True,
        'reason': 'draw_proximity_promotion',
        'gap_threshold': gap_threshold,
        'market_draw_floor': market_draw_floor,
        'from_label': top_label,
        'to_label': '平局',
        'top_prob': round(float(top_prob), 4),
        'draw_prob': round(float(second_prob), 4),
    })
    return promoted, diag


def _allow_league_review_cross_side_flip(
    *,
    league_code: str,
    before_prob: Dict[str, Any],
    candidate_prob: Dict[str, Any],
    diagnostic: Optional[Dict[str, Any]],
    policy: Optional[Dict[str, Any]],
) -> Tuple[bool, Dict[str, Any]]:
    """Reject only Ligue 1 review flips contradicted by the stage's own market context."""
    diag: Dict[str, Any] = {'blocked': False, 'reason': 'not_applicable'}
    if league_code != 'ligue_1' or not bool((policy or {}).get('ligue1_review_cross_side_guard_enabled')):
        return True, diag

    before = utils._normalize_prob_dict(before_prob)
    candidate = utils._normalize_prob_dict(candidate_prob)
    before_top = max(before, key=before.get)
    candidate_top = max(candidate, key=candidate.get)
    if {before_top, candidate_top} != {'home_win', 'away_win'}:
        return True, diag

    payload = diagnostic if isinstance(diagnostic, dict) else {}
    signals = {str(item).strip() for item in (payload.get('signals') or []) if str(item).strip()}
    context = payload.get('three_layer_context') if isinstance(payload.get('three_layer_context'), dict) else {}
    depth = str(context.get('handicap_depth_bucket') or '').strip()
    euro_support = str(context.get('euro_support_bucket') or '').strip()

    block_away_to_home = bool(
        before_top == 'away_win'
        and candidate_top == 'home_win'
        and depth == 'level_shallow'
        and euro_support == 'market_opposes'
        and 'review-fragile-away-favorite-correction' in signals
    )
    block_home_to_away = bool(
        before_top == 'home_win'
        and candidate_top == 'away_win'
        and depth == 'level_medium'
        and euro_support == 'strong_support'
        and 'review-fragile-home-favorite-correction' in signals
    )
    if not (block_away_to_home or block_home_to_away):
        return True, diag

    reason = 'ligue1_market_opposed_away_retention' if block_away_to_home else 'ligue1_medium_home_retention'
    return False, {
        'blocked': True,
        'reason': reason,
        'before_top': before_top,
        'candidate_top': candidate_top,
        'handicap_depth_bucket': depth,
        'euro_support_bucket': euro_support,
    }


def _apply_league_final_direction_guard(
    *,
    league_code: str,
    final_prob: Dict[str, Any],
    policy: Optional[Dict[str, Any]],
    review_outcome_diag: Optional[Dict[str, Any]],
    match_intel_diag: Optional[Dict[str, Any]],
    market_sentiment_diag: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    """Apply narrow, auditable league direction guards before final calibration."""
    probabilities = utils._normalize_prob_dict(final_prob)
    diag: Dict[str, Any] = {'applied': False, 'reason': 'not_qualified'}
    if not probabilities:
        diag['reason'] = 'invalid_probabilities'
        return probabilities, diag

    current_top = max(probabilities, key=probabilities.get)
    if current_top == 'draw':
        diag['reason'] = 'already_draw'
        return probabilities, diag

    cfg = policy if isinstance(policy, dict) else {}
    review = review_outcome_diag if isinstance(review_outcome_diag, dict) else {}
    match_intel = match_intel_diag if isinstance(match_intel_diag, dict) else {}
    context = review.get('three_layer_context') if isinstance(review.get('three_layer_context'), dict) else {}
    depth = str(context.get('handicap_depth_bucket') or cfg.get('handicap_depth_bucket') or '').strip()
    tie = review.get('tie_bias_detector') if isinstance(review.get('tie_bias_detector'), dict) else {}
    movement = review.get('market_movement_review') if isinstance(review.get('market_movement_review'), dict) else {}
    current_market = movement.get('current_market_review') if isinstance(movement.get('current_market_review'), dict) else {}
    asian = current_market.get('asian') if isinstance(current_market.get('asian'), dict) else {}
    stratified = review.get('stratified_review') if isinstance(review.get('stratified_review'), dict) else {}
    matched = stratified.get('matched') if isinstance(stratified.get('matched'), dict) else {}
    resonance = str(match_intel.get('resonance_label') or '').strip()
    sentiment = market_sentiment_diag if isinstance(market_sentiment_diag, dict) else {}
    sentiment_signals = {
        str(item).strip() for item in (sentiment.get('signals') or []) if str(item).strip()
    }
    p_draw = float(probabilities.get('draw') or 0.0)
    p_top = float(probabilities.get(current_top) or 0.0)

    if league_code == 'ligue_1':
        euro = current_market.get('euro') if isinstance(current_market.get('euro'), dict) else {}
        euro_final = euro.get('final') if isinstance(euro.get('final'), dict) else {}
        euro_delta = euro.get('odds_delta') if isinstance(euro.get('odds_delta'), dict) else {}
        asian_final = asian.get('final') if isinstance(asian.get('final'), dict) else {}
        totals = current_market.get('totals') if isinstance(current_market.get('totals'), dict) else {}
        alignment = str(current_market.get('alignment') or '').strip()
        handicap_move = str(asian.get('handicap_move') or '').strip()
        home_odds_delta = float(euro_delta.get('home') or 0.0)
        away_odds_delta = float(euro_delta.get('away') or 0.0)
        home_water_delta = float(asian.get('home_water_delta') or 0.0)
        final_line = asian_final.get('handicap_value')
        try:
            abs_line = abs(float(final_line))
        except (TypeError, ValueError):
            abs_line = math.inf

        movement_matched = (
            movement.get('matched') if isinstance(movement.get('matched'), dict) else {}
        )
        movement_sample_count = int(movement_matched.get('sample_count') or 0)
        movement_miss_rate = float(movement_matched.get('miss_rate') or 0.0)
        reversal_detected = bool(
            bool(cfg.get('ligue1_home_reversal_guard_enabled'))
            and current_top == 'home_win'
            and home_odds_delta
            >= float(cfg.get('ligue1_home_reversal_home_odds_delta_min') or 0.08)
            and away_odds_delta
            <= float(cfg.get('ligue1_home_reversal_away_odds_delta_max') or -0.30)
            and (
                handicap_move == 'away_deepen'
                or home_water_delta
                >= float(cfg.get('ligue1_home_reversal_home_water_delta_min') or 0.10)
            )
            and resonance in {'divergence', 'tempt_away_resonance'}
        )
        reversal_qualified = bool(
            reversal_detected
            and movement_sample_count
            >= int(cfg.get('ligue1_home_reversal_flip_min_samples') or 3)
            and movement_miss_rate
            >= float(cfg.get('ligue1_home_reversal_flip_min_miss_rate') or 0.45)
        )
        trap_home_detected = bool(
            bool(cfg.get('ligue1_trap_home_guard_enabled'))
            and current_top == 'home_win'
            and {'euro_favorite_pump', 'handicap_up_water_up'}.issubset(sentiment_signals)
            and resonance == 'tempt_home_resonance'
        )

        draw_gap = p_top - p_draw
        draw_evidence: List[str] = []
        if resonance in {'draw_guard', 'divergence', 'home_over_resonance'}:
            draw_evidence.append(f'resonance:{resonance}')
        draw_odds = euro_final.get('draw')
        try:
            if float(draw_odds) <= float(cfg.get('ligue1_strong_draw_odds_max') or 3.75):
                draw_evidence.append('draw_odds_compressed')
        except (TypeError, ValueError):
            pass
        totals_direction = str(totals.get('direction') or '').strip()
        if totals_direction in {'under', 'balanced'}:
            draw_evidence.append(f'totals:{totals_direction}')
        if alignment in {'euro_asian_divergence', 'euro_asian_partial_divergence'}:
            draw_evidence.append(f'alignment:{alignment}')
        if 'euro_favorite_pump' in sentiment_signals:
            draw_evidence.append('euro_favorite_pump')
        if 'handicap_up_water_up' in sentiment_signals:
            draw_evidence.append('handicap_up_water_up')

        high_draw_path = bool(
            p_draw >= float(cfg.get('ligue1_strong_draw_high_prob_min') or 0.35)
            and resonance in {'draw_guard', 'divergence', 'home_over_resonance'}
        )
        trap_draw_path = bool(
            p_draw >= float(cfg.get('ligue1_strong_draw_prob_min') or 0.30)
            and resonance == 'tempt_home_resonance'
            and {'euro_favorite_pump', 'handicap_up_water_up'}.issubset(sentiment_signals)
        )
        strong_draw_qualified = bool(
            bool(cfg.get('ligue1_strong_draw_guard_enabled'))
            and current_top == 'home_win'
            and (high_draw_path or trap_draw_path)
            and draw_gap <= float(cfg.get('ligue1_strong_draw_top_gap_max') or 0.10)
            and p_top < float(cfg.get('ligue1_strong_draw_top_prob_max') or 0.60)
            and abs_line <= float(cfg.get('ligue1_strong_draw_max_abs_line') or 0.75)
            and len(draw_evidence) >= int(cfg.get('ligue1_strong_draw_min_evidence') or 2)
        )
        weak_draw_qualified = bool(
            current_top == 'home_win'
            and abs_line < 1.0
            and p_top < float(cfg.get('ligue1_strong_draw_top_prob_max') or 0.60)
            and (
                float(cfg.get('ligue1_weak_draw_prob_min') or 0.22)
                <= p_draw
                < float(cfg.get('ligue1_weak_draw_prob_max') or 0.30)
                or 0.10
                < draw_gap
                <= float(cfg.get('ligue1_weak_draw_top_gap_max') or 0.20)
            )
            and len(draw_evidence) >= 2
        )
        diag['risk_protection'] = {
            'double_chance': ['draw', 'away_win']
            if reversal_detected or trap_home_detected
            else ['home_win', 'draw']
            if strong_draw_qualified or weak_draw_qualified
            else [],
            'home_reversal_detected': reversal_detected,
            'trap_home_detected': trap_home_detected,
            'strong_draw_qualified': strong_draw_qualified,
            'weak_draw_qualified': weak_draw_qualified,
            'draw_evidence': draw_evidence,
            'direction_flip_gate': {
                'qualified': reversal_qualified,
                'sample_count': movement_sample_count,
                'miss_rate': round(movement_miss_rate, 4),
                'min_sample_count': int(
                    cfg.get('ligue1_home_reversal_flip_min_samples') or 3
                ),
                'min_miss_rate': float(
                    cfg.get('ligue1_home_reversal_flip_min_miss_rate') or 0.45
                ),
                'matched_key': str(movement.get('matched_key') or ''),
            },
        }

        before_ligue1 = dict(probabilities)
        reason = ''
        if reversal_qualified:
            runner_up = max(probabilities['draw'], probabilities['away_win'])
            released = max(0.0, probabilities['home_win'] - (runner_up + 0.015))
            probabilities['home_win'] -= released
            probabilities['away_win'] += released * (2.0 / 3.0)
            probabilities['draw'] += released * (1.0 / 3.0)
            probabilities = utils._normalize_prob_dict(probabilities)
            reason = 'ligue1_mature_home_reversal'
        elif strong_draw_qualified:
            margin = float(cfg.get('ligue1_draw_guard_margin') or 0.001)
            shift = ((probabilities['home_win'] - probabilities['draw']) / 2.0) + margin
            probabilities['home_win'] -= shift
            probabilities['draw'] += shift
            probabilities = utils._normalize_prob_dict(probabilities)
            reason = 'ligue1_strong_draw_guard'
        elif reversal_detected:
            margin = float(cfg.get('ligue1_draw_guard_margin') or 0.001)
            max_shift = min(
                max(0.0, (probabilities['home_win'] - probabilities['away_win'] - margin) / (5.0 / 3.0)),
                max(0.0, (probabilities['home_win'] - probabilities['draw'] - margin) / (4.0 / 3.0)),
            )
            shift = min(
                float(cfg.get('ligue1_home_reversal_shadow_shift') or 0.08),
                max_shift,
            )
            if shift > 0.0:
                probabilities['home_win'] -= shift
                probabilities['away_win'] += shift * (2.0 / 3.0)
                probabilities['draw'] += shift * (1.0 / 3.0)
                probabilities = utils._normalize_prob_dict(probabilities)
                reason = 'ligue1_home_reversal_shadow_x2'

        if reason:
            after_top = max(probabilities, key=probabilities.get)
            diag.update({
                'applied': True,
                'reason': reason,
                'from': current_top,
                'to': after_top,
                'direction_changed': after_top != current_top,
                'handicap_depth_bucket': depth,
                'resonance_label': resonance,
                'before': before_ligue1,
                'after': dict(probabilities),
                'adjustment_ledger': {
                    'stage': 'league_final_direction_guard',
                    'source_group': 'ligue1_market_risk',
                    'before': before_ligue1,
                    'after': dict(probabilities),
                    'direction_changed': after_top != current_top,
                },
            })
            return probabilities, diag

        if trap_home_detected:
            diag['reason'] = 'ligue1_trap_home_x2_only'
        elif weak_draw_qualified:
            diag['reason'] = 'ligue1_weak_draw_double_chance_only'
        elif reversal_detected:
            diag['reason'] = 'ligue1_home_reversal_shadow_no_shift_budget'

    reason = ''
    margin = 0.0005
    max_shift = 0.0
    if (
        league_code == 'ligue_1'
        and bool(cfg.get('ligue1_final_away_draw_retention_enabled'))
        and current_top == 'away_win'
        and depth in {'level_ball', 'level_shallow'}
        and p_top - p_draw <= float(cfg.get('ligue1_final_away_draw_retention_gap_max') or 0.002)
    ):
        reason = 'ligue1_near_tie_away_to_draw'
        margin = float(cfg.get('ligue1_final_away_draw_retention_margin') or margin)
        max_shift = 0.01
    elif (
        league_code == 'premier_league'
        and bool(cfg.get('premier_final_draw_retention_enabled'))
        and current_top == 'home_win'
        and bool(tie.get('forced'))
        and (
            (
                depth == 'level_shallow'
                and resonance == 'draw_guard'
                and float(asian.get('line_delta') or 0.0) >= 0.20
                and p_draw >= 0.29
            )
            or (
                depth == 'level_medium'
                and resonance == 'home_over_resonance'
                and float(asian.get('line_delta') or 0.0) <= -0.20
                and int(matched.get('sample_count') or 0) >= 9
                and float(matched.get('miss_rate') or 0.0) >= 0.65
                and float(matched.get('draw_miss_rate') or 0.0) >= 0.44
                and p_draw >= 0.31
            )
        )
    ):
        reason = 'premier_forced_draw_retention'
        margin = float(cfg.get('premier_final_draw_retention_margin') or margin)
        max_shift = float(cfg.get('premier_final_draw_retention_max_shift') or 0.09)

    if not reason:
        return probabilities, diag

    shift = ((p_top - p_draw) / 2.0) + margin
    if shift <= 0.0 or shift > max_shift:
        diag.update({'reason': 'required_shift_out_of_bounds', 'required_shift': round(shift, 6)})
        return probabilities, diag
    probabilities[current_top] -= shift
    probabilities['draw'] += shift
    probabilities = utils._normalize_prob_dict(probabilities)
    diag.update({
        'applied': True,
        'reason': reason,
        'from': current_top,
        'to': 'draw',
        'direction_changed': current_top != 'draw',
        'shift': round(shift, 6),
        'handicap_depth_bucket': depth,
        'resonance_label': resonance,
        'before': utils._normalize_prob_dict(final_prob),
        'after': dict(probabilities),
        'adjustment_ledger': {
            'stage': 'league_final_direction_guard',
            'source_group': f'{league_code}_draw_retention',
            'before': utils._normalize_prob_dict(final_prob),
            'after': dict(probabilities),
            'direction_changed': current_top != 'draw',
        },
    })
    return probabilities, diag


def _resolve_market_alpha(
    self: MarketContext,
    market_probs: Optional[Dict[str, float]],
    applied_weights: Dict[str, Any],
    expert_signals: Dict[str, Any],
    strength_quality: str = 'real',
    odds_anomaly: Optional[Dict[str, Any]] = None,
    league_code: str = '',
) -> Dict[str, Any]:
    """按实战口径动态选 α：常规 0.35 / 热门强队 0.25 / 小联赛-数据少 0.5 / 伤停换帅 0.65。

    无市场概率时 α=0（等价只用模型）。
    当球队强度无真实数据支撑（national_fallback / flat_default）时，模型硬数据可信度低，
    进一步提高市场权重，避免无数据场景预测趋同。

    热门强队的"防诱盘"降权只在盘口本身可疑时才触发：复用 detect_market_odds_anomaly 的
    可信度（level/trusted），区分"诱盘 vs 真实调整"——多公司一致、亚欧同向的强主/强客
    是真实信号，应继续信任市场而非压低市场权重；只有盘口异常（少公司/亚欧背离）才防诱盘。
    """
    if not isinstance(market_probs, dict):
        return {'alpha': 0.0, 'reason': 'no_market_probs', 'regime': 'model_only',
                'strength_quality': strength_quality}

    alpha = getattr(self.model_fusion, 'DEFAULT_MARKET_ALPHA', 0.35)
    regime = 'normal'
    reason = '常规场景，模型为主市场为辅'

    # 小联赛 / 数据少：市场更可信；但西甲在当前仓内已有完整赛季盘口与赛果回放，
    # 若仍按 data_poor 一律抬到 0.5，会把大量中浅盘压扁成平局，削弱模型可分性。
    has_enough = bool(applied_weights.get('has_enough_samples', False))
    if not has_enough:
        alpha = 0.35 if league_code == 'la_liga' else 0.5
        regime = 'data_poor'
        reason = '联赛样本不足/小联赛，提高市场权重'
        if league_code == 'la_liga':
            regime = 'la_liga_data_poor_capped'
            reason = '西甲按完整赛季回放收缩市场权重，避免中浅盘被高 alpha 压成平局'

    # 球队强度无真实球员数据支撑：模型硬数据不可信，市场主导。
    # 对西甲做上限保护：flat_default 场次很多，若一律抬到 0.6 会继续放大市场平局挤压。
    if strength_quality in ('fallback', 'flat'):
        floor = 0.42 if (league_code == 'la_liga' and strength_quality == 'flat') else 0.5 if (league_code == 'la_liga') else 0.6 if strength_quality == 'flat' else 0.5
        if alpha < floor:
            alpha = floor
        if regime in ('normal', 'data_poor', 'la_liga_data_poor_capped'):
            regime = 'no_strength_data'
            reason = '球队无真实球员数据（国家队兜底/默认值），提高市场权重防趋同'
            if league_code == 'la_liga':
                regime = 'la_liga_no_strength_data_capped'
                reason = '西甲弱强度质量场按收缩 alpha 处理，避免过度市场化压平'

    # 突发消息（核心伤停 / 多伤停 / 换帅）：市场资金已反映消息
    out_gap = abs(int(expert_signals.get('home_suspensions', 0)) + int(expert_signals.get('away_suspensions', 0)))
    heavy_absence = (
        expert_signals.get('home_key_available') is False
        or expert_signals.get('away_key_available') is False
        or bool(expert_signals.get('coach_change'))
        or out_gap >= 2
    )
    if heavy_absence:
        alpha = max(alpha, 0.65)
        regime = 'news_shock'
        reason = '核心伤停/停赛或换帅等突发消息，市场资金已反映'

    # 热门强队（市场强烈看好一方）：只有盘口本身可疑时才降权防诱盘。
    # fav_prob 用 max(home_win, away_win) 不分主客，强主/强客走同一规则。
    # 复用 detect_market_odds_anomaly 的可信度：多公司一致、亚欧同向（level=none/low）
    # 是真实强主/强客调整，应继续信市场；只有盘口异常（level=medium/high，少公司/亚欧
    # 背离）才认定诱盘并压低市场权重。注意 detect 里 trusted 仅在 level=='none' 时为 True，
    # 故判别只按 level（low 也属可信，不降权）。
    fav_prob = max(market_probs.get('home_win', 0.0), market_probs.get('away_win', 0.0))
    anomaly_level = (odds_anomaly or {}).get('level', 'none')
    odds_suspicious = anomaly_level in ('medium', 'high')
    if fav_prob >= 0.60 and regime in ('normal', 'data_poor'):
        if odds_suspicious:
            alpha = min(alpha, 0.25)
            regime = 'hot_favorite'
            reason = '市场强烈看好一方且盘口可疑，降低市场权重防诱盘'
        else:
            regime = 'hot_favorite_trusted'
            reason = '市场强烈看好一方但盘口可信（多公司一致），维持市场权重信任真实调整'

    return {'alpha': round(float(alpha), 4), 'reason': reason, 'regime': regime,
            'policy_evidence': 'heuristic_data_quality_blend',
            'market_decision': 'insufficient_evidence',
            'market_favorite_prob': round(float(fav_prob), 4),
            'odds_anomaly_level': anomaly_level,
            'strength_quality': strength_quality}


def _build_expert_signals(
    self: MarketContext,
    home_strength: Dict[str, Any],
    away_strength: Dict[str, Any],
    home_motivation: float,
    away_motivation: float,
    match_intelligence: Optional[Dict[str, Any]],
    market_probs: Optional[Dict[str, float]],
) -> Dict[str, Any]:
    """组装 expert 模型的真实情报输入。"""
    signals: Dict[str, Any] = {
        'home_suspensions': int(home_strength.get('suspended_count', 0) or 0),
        'away_suspensions': int(away_strength.get('suspended_count', 0) or 0),
        'home_key_available': bool(home_strength.get('key_players_available', True)),
        'away_key_available': bool(away_strength.get('key_players_available', True)),
        'home_motivation': float(home_motivation),
        'away_motivation': float(away_motivation),
    }
    # 情报净倾向：用 quant_adjustment 的 λ 缩放差折算主队净利好（-1~1）
    if isinstance(match_intelligence, dict):
        quant = match_intelligence.get('quant_adjustment') or {}
        try:
            home_scale = float(quant.get('home_lambda_scale') or 1.0)
            away_scale = float(quant.get('away_lambda_scale') or 1.0)
            signals['intel_home_bias'] = max(-1.0, min(1.0, (home_scale - away_scale)))
        except (TypeError, ValueError):
            signals['intel_home_bias'] = 0.0
        if match_intelligence.get('coach_change') or match_intelligence.get('head_coach_change'):
            signals['coach_change'] = True
    # 市场热门方向
    if isinstance(market_probs, dict):
        ph = market_probs.get('home_win', 0.0)
        pa = market_probs.get('away_win', 0.0)
        if ph >= pa:
            signals['market_favorite'] = 'home'
            signals['market_favorite_strength'] = max(0.0, min(1.0, (ph - 0.4) / 0.4))
        else:
            signals['market_favorite'] = 'away'
            signals['market_favorite_strength'] = max(0.0, min(1.0, (pa - 0.4) / 0.4))
    return signals


def detect_market_odds_anomaly(
    self: MarketContext,
    league_code: str,
    european_odds: Optional[Dict[str, Any]],
    asian_handicap: Optional[Dict[str, Any]] = None,
    base_home_lambda: Optional[float] = None,
    base_away_lambda: Optional[float] = None,
) -> Dict[str, Any]:
    diag: Dict[str, Any] = {
        'available': False,
        'trusted': True,
        'score': 0.0,
        'level': 'none',
        'reasons': [],
        'signals': [],
        'calibration_weight': 1.0,
    }
    if not isinstance(european_odds, dict):
        diag['reason'] = 'missing_european_odds'
        return diag
    final = european_odds.get('final')
    if not isinstance(final, dict):
        diag['reason'] = 'missing_euro_final'
        return diag
    oh = self._to_float(final.get('home'))
    od = self._to_float(final.get('draw'))
    oa = self._to_float(final.get('away'))
    if not oh or not od or not oa or min(oh, od, oa) <= 1.01:
        diag['reason'] = 'invalid_euro_final'
        return diag

    diag['available'] = True
    ph = 1.0 / oh
    pd = 1.0 / od
    pa = 1.0 / oa
    total = ph + pd + pa
    ph, pd, pa = ph / total, pd / total, pa / total
    fav_side = 'home' if ph >= pa else 'away'
    fav_prob = ph if fav_side == 'home' else pa
    diag['market_implied_probs'] = {'home': round(ph, 4), 'draw': round(pd, 4), 'away': round(pa, 4)}
    diag['market_favorite'] = fav_side

    score = 0.0
    reasons: List[str] = []
    signals: List[str] = []

    company_mode = str(european_odds.get('company_mode') or '')
    consensus = european_odds.get('consensus') if isinstance(european_odds.get('consensus'), dict) else {}
    filtered_company_count = int(consensus.get('filtered_company_count') or 0)
    company_count = int(consensus.get('company_count') or 0)
    diag['company_mode'] = company_mode or 'unknown'
    diag['filtered_company_count'] = filtered_company_count
    diag['company_count'] = company_count

    if company_mode == 'average_row_fallback':
        score += 0.18
        reasons.append('欧赔仅拿到平均值回退')
        signals.append('average_row_fallback')
    elif filtered_company_count and filtered_company_count < 4:
        score += 0.12
        reasons.append(f'欧赔共识公司过少({filtered_company_count})')
        signals.append('low_company_count')

    if isinstance(asian_handicap, dict):
        fin = asian_handicap.get('final') if isinstance(asian_handicap.get('final'), dict) else {}
        ini = asian_handicap.get('initial') if isinstance(asian_handicap.get('initial'), dict) else {}

        def _resolve_handicap(row: Dict[str, Any]) -> Optional[float]:
            # 按优先级遍历候选字段，跳过值为 None/空的键，
            # 避免快照里 handicap=null 但 handicap_text="三球半" 时漏读文字盘口。
            for key in ('handicap', 'handicap_value', '盘口值', 'handicap_text', '盘口'):
                if key in row and row[key] not in (None, ''):
                    parsed = self._parse_handicap_value(row[key])
                    if parsed is not None:
                        return parsed
            return None

        hcp_final = _resolve_handicap(fin)
        fin = comparable_water_block(asian_handicap).get('final') or {}
        hw_f = self._to_float(fin.get('home_water'))
        aw_f = self._to_float(fin.get('away_water'))
        hcp_initial = _resolve_handicap(ini)
        giver = None
        if hcp_final is not None:
            if hcp_final < -0.06:
                giver = 'home'
            elif hcp_final > 0.06:
                giver = 'away'
        diag['asian_final_handicap'] = hcp_final
        diag['asian_giver'] = giver
        strong_market = fav_prob >= 0.56
        very_strong_market = fav_prob >= 0.62
        hcp_mag = abs(hcp_final) if hcp_final is not None else None
        if strong_market and giver and giver != fav_side:
            score += 0.55
            reasons.append('欧赔强侧与亚值让步方向相反')
            signals.append('favorite_direction_mismatch')
        elif very_strong_market and (giver is None or hcp_mag is None or hcp_mag < 0.75):
            score += 0.42
            reasons.append('欧赔强侧明显但亚值让步不足')
            signals.append('favorite_depth_mismatch')
        elif strong_market and hcp_mag is not None and hcp_mag < 0.25:
            score += 0.22
            reasons.append('欧赔偏强但亚值接近平手')
            signals.append('near_level_handicap')
        if fav_side == 'home' and hw_f and hw_f >= 2.15 and very_strong_market:
            score += 0.18
            reasons.append('主强侧赔率低但主队终水偏高')
            signals.append('home_water_high_vs_low_odds')
        if fav_side == 'away' and aw_f and aw_f >= 2.15 and very_strong_market:
            score += 0.18
            reasons.append('客强侧赔率低但客队终水偏高')
            signals.append('away_water_high_vs_low_odds')
        if hcp_initial is not None and hcp_final is not None and abs(hcp_final) + 0.24 < abs(hcp_initial) and very_strong_market:
            score += 0.12
            reasons.append('亚值明显退盘但欧赔仍保持强侧')
            signals.append('retreat_vs_strong_odds')

    if base_home_lambda and base_away_lambda:
        dc = DixonColesModel(rho=self._resolve_effective_rho(league_code))
        base_probs = dc.predict_with_dixon_coles(max(0.15, float(base_home_lambda)), max(0.15, float(base_away_lambda)))
        base_home = float(base_probs.get('home_win') or 0.0)
        base_away = float(base_probs.get('away_win') or 0.0)
        base_fav_side = 'home' if base_home >= base_away else 'away'
        base_fav_prob = base_home if base_fav_side == 'home' else base_away
        market_base_gap = fav_prob - base_fav_prob if fav_side == base_fav_side else fav_prob + base_fav_prob - 0.5
        diag['base_model_probs'] = {'home': round(base_home, 4), 'draw': round(float(base_probs.get('draw') or 0.0), 4), 'away': round(base_away, 4)}
        diag['base_model_favorite'] = base_fav_side
        if fav_side != base_fav_side and fav_prob >= 0.54:
            score += 0.28
            reasons.append('欧赔强侧与基础模型方向相反')
            signals.append('base_model_direction_mismatch')
        elif market_base_gap >= 0.16 and fav_prob >= 0.58:
            score += 0.22
            reasons.append('欧赔强度显著高于基础模型')
            signals.append('base_model_gap_large')

    level = 'none'
    weight = 1.0
    if score >= 0.72:
        level = 'high'
        weight = 0.0
    elif score >= 0.42:
        level = 'medium'
        weight = 0.35
    elif score >= 0.18:
        level = 'low'
        weight = 0.7
    diag['score'] = round(score, 4)
    diag['level'] = level
    diag['trusted'] = level == 'none'
    diag['reasons'] = reasons
    diag['signals'] = signals
    diag['calibration_weight'] = weight
    return diag


def _euro_movement_evidence(self: MarketContext, european_odds: Dict[str, Any]) -> Dict[str, Any]:
    """去除返还率变化，逐公司比较完整的初终盘；不据此拟合额外权重。"""
    def probabilities(block):
        if not isinstance(block, dict):
            return None
        odds = [self._to_float(block.get(k)) for k in ('home', 'draw', 'away')]
        if not all(v is not None and math.isfinite(v) and v > 1.01 for v in odds):
            return None
        mass = sum(1.0 / v for v in odds)
        return dict(zip(('home', 'draw', 'away'), (1.0 / v / mass for v in odds)))

    initial = probabilities(european_odds.get('initial'))
    final = probabilities(european_odds.get('final'))
    evidence: Dict[str, Any] = {'available': initial is not None and final is not None}
    if not evidence['available']:
        return evidence
    evidence['probability_change'] = {k: final[k] - initial[k] for k in initial}
    panel = {}
    pairs = {}
    duplicates = set()
    for row in european_odds.get('companies') or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get('company') or '').strip()
        pi, pf = probabilities(row.get('initial')), probabilities(row.get('final'))
        if not name or '均' in name or name == 'row' or pi is None or pf is None:
            continue
        signature = (tuple(pi.values()), tuple(pf.values()))
        if name in pairs and pairs[name] != signature:
            duplicates.add(name)
        pairs[name] = signature
        panel[name] = {k: pf[k] - pi[k] for k in pi}
    for name in duplicates:
        panel.pop(name, None)
    evidence['matched_company_count'] = len(panel)
    evidence['ambiguous_companies'] = sorted(duplicates)
    evidence['matched_company_changes'] = panel
    if panel:
        evidence['matched_probability_change'] = {
            k: sum(row[k] for row in panel.values()) / len(panel) for k in initial
        }
    evidence['company_evidence_used_for_weighting'] = False
    return evidence


def detect_market_movement_sentiment(
    self: MarketContext,
    european_odds: Optional[Dict[str, Any]],
    asian_handicap: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """识别盘口动态运动中的「虚热诱下」情绪信号（initial→final）。

    两类诱下特征：
    1) 欧赔虚热：热门侧赔率被压低 + 冷门侧赔率被明显抬高 → 公众资金被往热门方向赶。
    2) 盘水背离：亚盘不升盘（甚至退盘）却让热门侧水位大幅走低 → 庄家不愿为"赢球"
       背书、只用低水/低赔制造表面铁热；或升盘同时配高水（抬人气诱下）。

    返回 luring_side（被诱、即应警惕方向）+ strength（0~1）+ reasons/signals。
    仅做检测，不改概率（由 apply_market_sentiment_adjustment 消费）。
    """
    diag: Dict[str, Any] = {
        'available': False,
        'detected': False,
        'luring_side': None,
        'strength': 0.0,
        'reasons': [],
        'signals': [],
    }
    if not isinstance(european_odds, dict):
        diag['reason'] = 'missing_european_odds'
        return diag
    ini = european_odds.get('initial') if isinstance(european_odds.get('initial'), dict) else {}
    fin = european_odds.get('final') if isinstance(european_odds.get('final'), dict) else {}
    oh_i, od_i, oa_i = self._to_float(ini.get('home')), self._to_float(ini.get('draw')), self._to_float(ini.get('away'))
    oh_f, od_f, oa_f = self._to_float(fin.get('home')), self._to_float(fin.get('draw')), self._to_float(fin.get('away'))
    if not all(isinstance(v, float) and math.isfinite(v) and v > 1.01 for v in (oh_i, od_i, oa_i, oh_f, od_f, oa_f)):
        diag['reason'] = 'missing_euro_initial_or_final'
        return diag
    diag['available'] = True

    # 终盘市场强侧
    ph_f, pa_f = 1.0 / oh_f, 1.0 / oa_f
    fav_side = 'home' if ph_f >= pa_f else 'away'
    dog_side = 'away' if fav_side == 'home' else 'home'
    diag['market_favorite'] = fav_side

    # 赔率变动率（正=赔率走高/被看衰，负=赔率走低/被加注）
    fav_odds_move = ((oh_f - oh_i) / oh_i) if fav_side == 'home' else ((oa_f - oa_i) / oa_i)
    dog_odds_move = ((oa_f - oa_i) / oa_i) if fav_side == 'home' else ((oh_f - oh_i) / oh_i)
    diag['fav_odds_move'] = round(fav_odds_move, 4)
    diag['dog_odds_move'] = round(dog_odds_move, 4)
    evidence = self._euro_movement_evidence(european_odds)
    diag['euro_movement_evidence'] = evidence
    favorite_probability_change = evidence['probability_change'][fav_side]
    diag['favorite_probability_change'] = favorite_probability_change

    score = 0.0
    reasons: List[str] = []
    signals: List[str] = []

    # 信号1：欧赔虚热 —— 热门赔率被压低且冷门赔率被明显抬高
    if fav_odds_move <= -0.04 and dog_odds_move >= 0.10 and favorite_probability_change > 1e-9:
        mag = min(0.45, abs(fav_odds_move) * 1.5 + dog_odds_move * 0.9)
        score += mag
        reasons.append(f'欧赔虚热：热门侧赔率降{abs(fav_odds_move)*100:.1f}%、冷门侧涨{dog_odds_move*100:.1f}%')
        signals.append('euro_favorite_pump')

    # 信号2：盘水背离（亚盘 initial→final）
    if isinstance(asian_handicap, dict):
        asian_handicap = comparable_water_block(asian_handicap)
        a_ini = asian_handicap.get('initial') if isinstance(asian_handicap.get('initial'), dict) else {}
        a_fin = asian_handicap.get('final') if isinstance(asian_handicap.get('final'), dict) else {}
        hcp_i = self._parse_handicap_value(
            a_ini.get('handicap') if 'handicap' in a_ini else a_ini.get('handicap_value') if 'handicap_value' in a_ini else a_ini.get('handicap_text')
        )
        hcp_f = self._parse_handicap_value(
            a_fin.get('handicap') if 'handicap' in a_fin else a_fin.get('handicap_value') if 'handicap_value' in a_fin else a_fin.get('handicap_text')
        )
        # 热门侧水位（让球方）
        fav_water_i = self._to_float(a_ini.get('home_water')) if fav_side == 'home' else self._to_float(a_ini.get('away_water'))
        fav_water_f = self._to_float(a_fin.get('home_water')) if fav_side == 'home' else self._to_float(a_fin.get('away_water'))
        diag['handicap_initial'] = hcp_i
        diag['handicap_final'] = hcp_f
        # 主队让球为负；以固定欧赔热门侧衡量支持，不能用绝对深度掩盖换向。
        support_move = (
            (hcp_i - hcp_f) if fav_side == 'home' else (hcp_f - hcp_i)
        ) if hcp_i is not None and hcp_f is not None else None
        diag['favorite_handicap_support_move'] = support_move
        diag['handicap_direction_switched'] = bool(
            hcp_i is not None and hcp_f is not None and hcp_i * hcp_f < 0
        )
        if isinstance(fav_water_i, float) and isinstance(fav_water_f, float):
            water_move = fav_water_f - fav_water_i
            diag['fav_water_move'] = round(water_move, 4)
            hcp_deepened = (
                support_move is not None and support_move > 0.06
            )
            hcp_flat_or_retreat = (
                support_move is not None and support_move <= 0.06
            )
            # 2a：盘不升而热门水大降 —— 庄家不愿为赢球背书的典型诱下
            if hcp_flat_or_retreat and water_move <= -0.20:
                mag = min(0.40, abs(water_move) * 0.9)
                score += mag
                reasons.append(f'盘水背离：盘口未升而热门侧主水大降{abs(water_move):.2f}（不愿为赢球背书）')
                signals.append('handicap_flat_water_drop')
            # 2b：升盘同时配高水 —— 抬人气诱下
            elif hcp_deepened and water_move >= 0.12:
                mag = min(0.32, water_move * 1.2)
                score += mag
                reasons.append(f'升盘配高水：让球加深但热门侧升水{water_move:.2f}（抬人气诱下）')
                signals.append('handicap_up_water_up')

    if not signals:
        diag['reason'] = 'no_luring_signal'
        return diag

    strength = max(0.0, min(1.0, score))
    diag['detected'] = strength >= 0.18
    diag['strength'] = round(strength, 4)
    diag['luring_side'] = fav_side  # 被诱方向=被抬热的热门，应警惕其不胜
    diag['protect_side'] = dog_side
    diag['reasons'] = reasons
    diag['signals'] = signals
    return diag


def apply_market_sentiment_adjustment(
    self: MarketContext,
    *,
    final_prob: Dict[str, float],
    sentiment: Optional[Dict[str, Any]],
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    """情绪识别仅作风险提示；嫌疑强度不能证明反市场调整有收益。"""
    diag: Dict[str, Any] = {'applied': False, 'source': 'market_movement_sentiment'}
    if not isinstance(final_prob, dict) or not isinstance(sentiment, dict):
        diag['reason'] = 'missing_inputs'
        return final_prob, diag
    if not sentiment.get('detected'):
        diag['reason'] = str(sentiment.get('reason') or 'not_detected')
        return final_prob, diag
    luring = sentiment.get('luring_side')
    if luring not in ('home', 'away'):
        diag['reason'] = 'invalid_luring_side'
        return final_prob, diag

    diag.update({
        'reason': 'unvalidated_sentiment_mapping',
        'market_decision': 'insufficient_evidence',
        'luring_side': luring,
        'protect_side': sentiment.get('protect_side'),
        'strength': sentiment.get('strength'),
        'reasons': sentiment.get('reasons'),
        'signals': sentiment.get('signals'),
        'warning': '盘口存在造热嫌疑，反市场收益未验证；保留平局/冷门风险提示，不据此修改胜率',
    })
    return final_prob, diag


def classify_market_operation_pattern(
    self: MarketContext,
    *,
    league_code: Optional[str] = None,
    european_odds: Optional[Dict[str, Any]],
    asian_handicap: Optional[Dict[str, Any]] = None,
    ou_signal: Optional[Dict[str, Any]] = None,
    kelly: Optional[Dict[str, Any]] = None,
    market_sentiment: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """统一识别庄家「盘口×大小球×欧赔×凯利」交叉操盘手法，判别真实/诱导并打警示标签。

    三大交叉场景：
      1) 盘动+球动   2) 盘不动+球动   3) 盘不动+球不动（结合欧赔、凯利静态读盘）

    判别三原则：
      a. 明暗一致性——盘口可见方向与水位暗钱方向相反=诱导；
      b. 背书意愿——升盘=愿为赢球背书(真)，配高水/退水=不愿背书(诱)；
      c. 欧赔↔盘口/凯利同步——欧赔虚热却不被盘口或凯利跟随=人气虚抬。

    仅做判别+给出 verdict/warning_labels/recommended_extra_retreat，
    由 apply_market_operation_adjustment 消费做智能概率调整。
    """
    diag: Dict[str, Any] = {
        'available': False,
        'pattern': None,
        'verdict': 'neutral',
        'strength': 0.0,
        'warning_labels': [],
        'deception_signals': [],
        'corroboration_signals': [],
        'luring_side': None,
        'favored_side': None,
        'recommended_extra_retreat': 0.0,
    }

    asian_handicap = comparable_water_block(asian_handicap)
    sentiment = market_sentiment if isinstance(market_sentiment, dict) else {}
    ou = ou_signal if isinstance(ou_signal, dict) else {}
    senti_signals = sentiment.get('signals') if isinstance(sentiment.get('signals'), list) else []
    ou_signals = ou.get('signals') if isinstance(ou.get('signals'), list) else []

    fav_side = sentiment.get('market_favorite')
    if fav_side not in ('home', 'away'):
        # 欧赔缺失时由亚盘让球方推断强侧
        hcp_f = None
        if isinstance(asian_handicap, dict):
            a_fin = asian_handicap.get('final') if isinstance(asian_handicap.get('final'), dict) else {}
            hcp_f = self._parse_handicap_value(
                a_fin.get('handicap') if 'handicap' in a_fin else a_fin.get('handicap_value') if 'handicap_value' in a_fin else a_fin.get('handicap_text')
            )
        if isinstance(hcp_f, float):
            fav_side = 'home' if hcp_f < 0 else 'away' if hcp_f > 0 else None
    dog_side = 'away' if fav_side == 'home' else 'home' if fav_side == 'away' else None
    diag['favored_side'] = fav_side

    # 有符号盘口变化；同等深度的让球/受让转换也属于盘动。
    handicap_moved = None
    hcp_i = sentiment.get('handicap_initial')
    hcp_f = sentiment.get('handicap_final')
    if not isinstance(hcp_i, (int, float)) or not isinstance(hcp_f, (int, float)):
        if isinstance(asian_handicap, dict):
            a_ini = asian_handicap.get('initial') if isinstance(asian_handicap.get('initial'), dict) else {}
            a_fin = asian_handicap.get('final') if isinstance(asian_handicap.get('final'), dict) else {}
            hcp_i = self._parse_handicap_value(
                a_ini.get('handicap') if 'handicap' in a_ini else a_ini.get('handicap_value') if 'handicap_value' in a_ini else a_ini.get('handicap_text')
            )
            hcp_f = self._parse_handicap_value(
                a_fin.get('handicap') if 'handicap' in a_fin else a_fin.get('handicap_value') if 'handicap_value' in a_fin else a_fin.get('handicap_text')
            )
    if isinstance(hcp_i, (int, float)) and isinstance(hcp_f, (int, float)):
        handicap_moved = abs(float(hcp_f) - float(hcp_i)) > 0.06
    favorite_support_move = (
        (float(hcp_i) - float(hcp_f)) if fav_side == 'home'
        else (float(hcp_f) - float(hcp_i)) if fav_side == 'away' else None
    ) if isinstance(hcp_i, (int, float)) and isinstance(hcp_f, (int, float)) else None
    diag['favorite_handicap_support_move'] = favorite_support_move

    # 球动判定：大小球升降盘，或单侧水位移动
    ou_moved = None
    if ou.get('available'):
        ou_moved = bool(
            ('ou_line_up' in ou_signals)
            or ('ou_line_down' in ou_signals)
            or ('over_water_drop' in ou_signals)
            or ('under_water_drop' in ou_signals)
        )

    if handicap_moved is None and ou_moved is None and not senti_signals:
        diag['reason'] = 'insufficient_market_dynamics'
        return diag
    diag['available'] = True

    # 场景标签
    hm = bool(handicap_moved)
    om = bool(ou_moved)
    if handicap_moved is None and ou_moved is None:
        pattern = 'static_static'
    elif hm and om:
        pattern = 'handicap_move_ou_move'
    elif (not hm) and om:
        pattern = 'handicap_static_ou_move'
    elif hm and (not om):
        pattern = 'handicap_move_ou_static'
    else:
        pattern = 'static_static'
    diag['pattern'] = pattern

    # 方向轴与进球轴分离：方向诱导只由「欧赔深压/亚盘硬背离」驱动，
    # 大小球暗钱仅作进球轴标签（pace_shift 已在 postprocess 生效），不翻转方向判定。
    deception = 0.0
    corroboration = 0.0
    dsig: List[str] = []
    csig: List[str] = []
    labels: List[str] = []

    fav_move = sentiment.get('fav_odds_move')
    dog_move = sentiment.get('dog_odds_move')
    # 欧赔深压：热门侧赔率被压低 ≥7%（普通强队走热通常 <7%，避免误报）
    deep_euro_pump = (
        'euro_favorite_pump' in senti_signals
        and isinstance(fav_move, (int, float))
        and float(fav_move) <= -0.07
    )
    light_euro_pump = ('euro_favorite_pump' in senti_signals) and not deep_euro_pump
    handicap_deepened = (
        hm and favorite_support_move is not None and favorite_support_move > 0.06
    )

    # ——欧赔轴——
    if deep_euro_pump:
        mag = min(0.45, abs(float(fav_move)) * 1.5 + abs(float(dog_move or 0.0)) * 0.9)
        deception += mag
        dsig.append('euro_deep_favorite_pump')
        labels.append('⚠️欧赔深压·热门被人气虚抬')
    elif light_euro_pump:
        # 轻度走热=正常强队被看好，不计方向诱导，仅提示
        labels.append('◽欧赔小幅走热·属强队正常被看好')
    elif (
        isinstance(fav_move, (int, float)) and isinstance(dog_move, (int, float))
        and fav_move <= -0.02 and dog_move <= 0.02
        and float(sentiment.get('favorite_probability_change') or 0.0) > 1e-9
    ):
        corroboration += min(0.18, abs(float(fav_move)) * 1.2)
        csig.append('euro_fav_compressed_consensus')

    # ——亚盘轴——
    if 'handicap_flat_water_drop' in senti_signals:
        deception += min(0.40, abs(float(sentiment.get('fav_water_move') or 0.0)) * 0.9)
        dsig.append('handicap_flat_water_drop')
        labels.append('⚠️盘不升·热门水大降（不愿为赢球背书）')
    if handicap_deepened:
        fav_water_move = sentiment.get('fav_water_move')
        # 升盘=愿为赢球背书。仅当「欧赔深压」同现，升盘配高水才成立诱下；
        # 否则升盘默认背书豁免（升盘配底水更强），避免把正常升盘误判为诱导。
        if 'handicap_up_water_up' in senti_signals and deep_euro_pump:
            deception += min(0.20, abs(float(fav_water_move or 0.0)) * 0.8)
            dsig.append('handicap_up_water_up_with_deep_pump')
            labels.append('⚠️升盘配高水叠加欧赔深压·抬人气诱下')
        elif not deep_euro_pump:
            # 欧赔深压时不给背书印证，避免与诱导判定自相矛盾
            corroboration += 0.16
            csig.append('handicap_up_endorsed')
            labels.append('✅升盘背书·庄家愿为赢球加深让步')

    # ——亚盘升降盘 × 水位档位 × 欧赔方向：让球方向操盘手法矩阵——
    # 用户规则（世界杯无伤病数据，用欧赔主队升/降代理「有无利空」）：
    #   升盘+上盘高水+欧赔主降 → 阻上(主真赢)；+欧赔主升 → 诱上(主难赢)
    #   升盘+上盘低水 → 绝大多数诱上(大热必死)
    #   降盘+下盘低水+欧赔客降 → 防客(客拿分)；+欧赔客升/急降盘 → 诱客(客无分)
    #   降盘+下盘高水 → 阻下(客难打出)
    # 仅当亚盘动(hm)且能取到让球方终盘水位时启用；输出方向标签 + 软性诱/印证分。
    dir_matrix: Optional[Dict[str, Any]] = None
    if hm and fav_side in ('home', 'away') and isinstance(asian_handicap, dict):
        a_fin = asian_handicap.get('final') if isinstance(asian_handicap.get('final'), dict) else {}
        fav_water_f = (
            self._to_float(a_fin.get('home_water')) if fav_side == 'home'
            else self._to_float(a_fin.get('away_water'))
        )
        dog_water_f = (
            self._to_float(a_fin.get('away_water')) if fav_side == 'home'
            else self._to_float(a_fin.get('home_water'))
        )
        line_up = handicap_deepened  # 让球加深=升盘(抬门槛)
        line_down = (
            favorite_support_move is not None and favorite_support_move < -0.06
        )
        # 欧赔方向代理利空：热门赔率降=被加注(无利空/真热)，升=被看衰(有利空嫌疑)
        fav_odds_down = isinstance(fav_move, (int, float)) and float(fav_move) <= -0.02
        fav_odds_up = isinstance(fav_move, (int, float)) and float(fav_move) >= 0.02
        dog_odds_down = isinstance(dog_move, (int, float)) and float(dog_move) <= -0.02
        dog_odds_up = isinstance(dog_move, (int, float)) and float(dog_move) >= 0.08
        sharp_line_move = (
            isinstance(hcp_i, (int, float)) and isinstance(hcp_f, (int, float))
            and abs(float(hcp_i) - float(hcp_f)) >= 0.20
        )
        ou_line_up = 'ou_line_up' in ou_signals
        over_price_supported = 'over_water_drop' in ou_signals
        final_ou_line = self._to_float(ou.get('final_line')) if isinstance(ou, dict) else None
        verdict_dir = None
        water_used = None
        water_tier = None
        # 升盘看上盘(热门)水位。水位字段存小数赔率全值，需转港水(=赔率-1)再判档。
        if line_up and isinstance(fav_water_f, float):
            hk = round(fav_water_f - 1.0, 4)
            water_used = hk
            fav_low = hk <= 0.85
            fav_high = hk >= 0.95
            water_tier = 'low' if fav_low else 'high' if fav_high else 'mid'
            if fav_high:
                laliga_home_over_trap = bool(
                    str(league_code or '').strip() == 'la_liga'
                    and fav_side == 'home'
                    and fav_odds_down
                    and dog_odds_up
                    and ou_line_up
                    and (final_ou_line is None or float(final_ou_line) >= 2.75)
                )
                if laliga_home_over_trap:
                    verdict_dir = 'laliga_home_pump_away_over_trap'
                    deception += 0.28
                    dsig.append('laliga_line_up_high_water_euro_down_ou_up_away_over_trap')
                    if over_price_supported:
                        deception += 0.04
                        dsig.append('laliga_ou_line_up_over_price_supported')
                    labels.append('⚠️西甲升盘高水+欧赔主降+大小球升盘·主热客胜大球尾部')
                # 以下口诀经 2025-26 1175 场 / 2026-27 258 场核验均不成立
                # （热门胜率与全体 55% 无显著差异），只留形态标签，不计诱导/印证分。
                elif fav_odds_down:
                    verdict_dir = 'block_up_home_genuine'
                    labels.append('◽升盘配高水+欧赔热降（历史热门胜56%/44%，不作方向依据）')
                elif fav_odds_up:
                    verdict_dir = 'lure_up_home_fade'
                    labels.append('◽升盘配高水+欧赔热升（样本仅9场，不作方向依据）')
            elif fav_low and not fav_odds_down:
                verdict_dir = 'lure_up_hot_death'
                labels.append('◽升盘配低水（历史热门胜53%，“大热必死”不成立）')
        # 降盘看下盘(客/受让方)水位。水位字段存小数赔率全值，需转港水(=赔率-1)再判档。
        elif line_down and isinstance(dog_water_f, float):
            hk = round(dog_water_f - 1.0, 4)
            water_used = hk
            dog_low = hk <= 0.85
            dog_high = hk >= 0.95
            water_tier = 'low' if dog_low else 'high' if dog_high else 'mid'
            # 降盘整体：热门胜 50%（全体 55%）、平局 28%，两季同向；
            # 细分水位/欧赔口诀（“主稳/客拿分”）不成立，只提示降盘防平。
            if dog_low:
                if fav_odds_up or dog_odds_down:
                    verdict_dir = 'protect_dog_genuine'
                    labels.append('◽降盘配下盘低水+热看衰/冷加注（样本24场，不作方向依据）')
                elif fav_odds_down or sharp_line_move:
                    verdict_dir = 'lure_dog_no_point'
                    labels.append('⚠️降盘配下盘低水+热加注（历史热门胜45%、平40%，“主稳”不成立）')
            elif dog_high:
                verdict_dir = 'block_down_dog_hard'
                labels.append('⚠️降盘配下盘高水（历史热门胜48%、平29%，“主稳”不成立）')
        if verdict_dir is not None:
            dir_matrix = {
                'verdict_dir': verdict_dir,
                'fav_side': fav_side,
                'line_move': 'up' if line_up else 'down' if line_down else 'flat',
                'water_side': 'favorite' if line_up else 'underdog',
                'water_final': round(water_used, 4) if isinstance(water_used, float) else None,
                'water_tier': water_tier,
                'fav_odds_move': round(float(fav_move), 4) if isinstance(fav_move, (int, float)) else None,
                'dog_odds_move': round(float(dog_move), 4) if isinstance(dog_move, (int, float)) else None,
            }

    # ——大小球轴（进球轴，独立于方向判定）——
    goal_labels: List[str] = []
    div = ou.get('ou_line_water_divergence') if isinstance(ou.get('ou_line_water_divergence'), dict) else None
    if div:
        side = div.get('side')
        if side == 'over':
            goal_labels.append('⚠️降盘底水给大·暗钱买大球')
        else:
            goal_labels.append('⚠️升盘压小水·暗钱买小球')
    nudge = ou.get('ou_flat_water_nudge') if isinstance(ou.get('ou_flat_water_nudge'), dict) else None
    if nudge:
        side = nudge.get('side')
        goal_labels.append(f'✅盘锁·{"大" if side == "over" else "小"}球底水真买（弱）')
    labels.extend(goal_labels)

    # ——凯利轴（仅放大方向诱导，不单独触发）——
    kd = None
    if isinstance(kelly, dict):
        kfin = kelly.get('final') if isinstance(kelly.get('final'), dict) else kelly
        kd = self._to_float(kfin.get('draw') if isinstance(kfin, dict) else None)
    if isinstance(kd, float):
        if kd <= 0.95 and dsig:
            deception += 0.06
            dsig.append('kelly_draw_low_amplifier')
            labels.append('⚠️凯利平局偏低·放大诱下嫌疑')
        elif 0.97 <= kd <= 1.03 and not dsig:
            corroboration += 0.10
            csig.append('kelly_consensus_stable')

    deception = max(0.0, min(1.0, deception))
    corroboration = max(0.0, min(1.0, corroboration))
    net = deception - corroboration
    if net >= 0.18:
        verdict = 'deceptive'
        strength = deception
    elif net <= -0.12 and not dsig:
        verdict = 'genuine'
        strength = corroboration
    else:
        verdict = 'neutral'
        strength = max(deception, corroboration)

    # 警示标签兜底（全场景打标）
    pattern_cn = {
        'handicap_move_ou_move': '盘动+球动',
        'handicap_static_ou_move': '盘不动+球动',
        'handicap_move_ou_static': '盘动+球不动',
        'static_static': '盘不动+球不动',
    }.get(pattern, pattern)
    if verdict == 'genuine' and not any(lbl.startswith('✅') for lbl in labels):
        labels.append(f'✅{pattern_cn}·盘水欧凯同向（真实）')
    elif verdict == 'neutral':
        labels.append(f'◽{pattern_cn}·信号不足/中性')

    # 标准力度：诱导额外回撤最多 +0.05
    extra_retreat = 0.0
    if verdict == 'deceptive' and dog_side is not None:
        extra_retreat = round(min(0.05, strength * 0.07), 4)

    diag.update({
        'pattern_cn': pattern_cn,
        'handicap_moved': handicap_moved,
        'ou_moved': ou_moved,
        'verdict': verdict,
        'strength': round(strength, 4),
        'deception_score': round(deception, 4),
        'corroboration_score': round(corroboration, 4),
        'deception_signals': dsig,
        'corroboration_signals': csig,
        'warning_labels': labels,
        'luring_side': fav_side if verdict == 'deceptive' else None,
        'recommended_extra_retreat': extra_retreat,
        'direction_handicap_matrix': dir_matrix,
        'evidence_status': 'heuristic_unvalidated',
        'market_decision': 'insufficient_evidence',
    })
    return diag


def _load_operation_weights(self: MarketContext, league_code: str = '', match_date: Optional[str] = None) -> Dict[str, Any]:
    """惰性加载已学习的操盘信号可靠度系数（runtime/operation_weights.json）。

    文件不存在或过期时从归档自动重训并原子写回；训练失败或样本不足时返回 {}，
    调权自动退化为「仅提示不改概率」。
    """
    weights: Dict[str, Any] = {}
    try:
        from domain.operation_weight_learner import refresh_operation_weights
        from runtime.paths import EuropeLeaguesPaths

        payload = refresh_operation_weights(
            EuropeLeaguesPaths.from_base_dir(getattr(self, 'base_dir', None)),
            max_age_days=self.OPERATION_WEIGHTS_MAX_AGE_DAYS,
            league_code=league_code,
            before_date=match_date,
        )
        if isinstance(payload, dict):
            learned = payload.get('weights')
            weights = learned if isinstance(learned, dict) else {}
    except Exception:
        weights = {}
    return weights


def _direction_matrix_bias(cls: type[MarketContext], pattern_diag: Optional[Dict[str, Any]]) -> Tuple[float, Optional[str]]:
    """口诀仅输出诊断；没有逐日留出验证，不授权概率偏置。

    返回 (bias, verdict_dir)；bias 为强侧视角有符号量，无口诀时返回 (0.0, None)。
    """
    if not isinstance(pattern_diag, dict):
        return 0.0, None
    dh = pattern_diag.get('direction_handicap_matrix')
    if not isinstance(dh, dict):
        return 0.0, None
    verdict_dir = dh.get('verdict_dir')
    return 0.0, verdict_dir


def apply_market_operation_adjustment(
    self: MarketContext,
    *,
    final_prob: Dict[str, float],
    pattern_diag: Optional[Dict[str, Any]],
    delta_vector: Optional[Dict[str, Any]] = None,
    weights: Optional[Dict[str, Any]] = None,
    league_code: str = '',
    match_date: Optional[str] = None,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    """输出操盘诊断；当前学习器尚无逐日留出联合验收，不授权概率修改。

    外部传入非零 legacy 系数也只用于诊断，不能绕过验证门。
    风险标签与“已验证信市场/反市场”结论分开，避免把嫌疑当收益证明。
    """
    from domain.operation_weight_learner import score_delta

    diag: Dict[str, Any] = {'applied': False, 'source': 'market_operation_pattern'}
    if not isinstance(final_prob, dict) or not isinstance(pattern_diag, dict):
        diag['reason'] = 'missing_inputs'
        return final_prob, diag
    diag['verdict'] = pattern_diag.get('verdict')
    diag['pattern'] = pattern_diag.get('pattern')
    diag['warning_labels'] = pattern_diag.get('warning_labels')

    if weights is None:
        weights = self._load_operation_weights(league_code, match_date)
    fav_side = pattern_diag.get('favored_side')
    if fav_side not in ('home', 'away'):
        diag['reason'] = 'missing_favorite'
        return final_prob, diag

    # 旧系数的候选分数只用于审计，不是生产调权的授权依据。
    score, active = score_delta(delta_vector, weights) if isinstance(delta_vector, dict) else (0.0, [])
    diag['candidate_score'] = round(score, 4)
    diag['candidate_signals'] = active
    diag['score'] = 0.0
    diag['active_signals'] = []
    diag['market_decision'] = 'insufficient_evidence'
    diag['evidence_status'] = 'no_validated_walk_forward_rule'

    # 经验矩阵仍透传标签，不能绕过学习证据门。
    _, matrix_verdict_dir = self._direction_matrix_bias(pattern_diag)
    diag['matrix_verdict_dir'] = matrix_verdict_dir
    diag.update({
        'reason': 'no_signal_label_only',
        'favored_side': fav_side,
        'delta_learned': 0.0,
        'delta_matrix': 0.0,
        'delta_total': 0.0,
    })
    return final_prob, diag

