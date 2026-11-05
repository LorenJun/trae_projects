"""比分规则；状态与可覆写回调由 ScoresContext 显式声明。"""

from __future__ import annotations
import math
from domain.totals_settlement import totals_pick
from domain.inference_rules import utils
from typing import Any, Dict, List, Optional, Tuple, Protocol, Callable


class ScoresContext(Protocol):
    _cap_all_outcomes_to_anchor: Callable[..., Any]
    _clamp_probability: Callable[..., Any]
    _normalize_outcome_triplet: Callable[..., Any]
    _normalize_prob_dict: Callable[..., Any]
    _to_float: Callable[..., Any]


def _cap_all_outcomes_to_anchor(
    cls: type[ScoresContext], probabilities: Dict[str, float], anchor_key: str, keep_margin: float,
) -> Tuple[Dict[str, float], float]:
    """只从越过锚点的竞争项移出质量，保持三项同时低于锚点。"""
    capped = dict(probabilities)
    margin = max(0.0, min(1.0, float(keep_margin)))
    anchor = float(capped[anchor_key])
    rivals = sorted(
        ((key, value) for key, value in capped.items() if key != anchor_key),
        key=lambda item: item[1], reverse=True,
    )
    active = []
    target = anchor
    for key, value in rivals:
        if value <= target - margin:
            break
        active.append((key, value))
        target = (anchor + sum(v for _, v in active) + len(active) * margin) / (len(active) + 1)
    for key, _ in active:
        capped[key] = target - margin
    capped[anchor_key] = target
    return capped, target - anchor


def _apply_near_tie_stage_cap(
    cls: type[ScoresContext],
    *,
    before_prob: Dict[str, Any],
    after_prob: Dict[str, Any],
    stage_name: str,
    gap_threshold: float = 0.02,
    keep_margin: float = 0.0008,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    diag: Dict[str, Any] = {'applied': False, 'stage': stage_name}
    if not isinstance(before_prob, dict) or not isinstance(after_prob, dict):
        diag['reason'] = 'invalid_inputs'
        return after_prob, diag

    before_norm = cls._normalize_prob_dict(before_prob)
    after_norm = cls._normalize_prob_dict(after_prob)
    before_ranked = sorted(before_norm.items(), key=lambda item: item[1], reverse=True)
    after_ranked = sorted(after_norm.items(), key=lambda item: item[1], reverse=True)
    if len(before_ranked) < 2 or len(after_ranked) < 2:
        diag['reason'] = 'insufficient_mass'
        return after_norm, diag

    before_top, before_second = before_ranked[0], before_ranked[1]
    after_top = after_ranked[0]
    before_gap = float(before_top[1]) - float(before_second[1])
    after_gap = float(after_top[1]) - float(after_ranked[1][1])
    diag.update({
        'before_top': before_top[0],
        'after_top': after_top[0],
        'before_gap': round(float(before_gap), 4),
        'after_gap': round(float(after_gap), 4),
        'gap_threshold': gap_threshold,
    })
    if before_gap > gap_threshold + 1e-9:
        diag['reason'] = 'pre_stage_gap_too_large'
        return after_norm, diag
    if before_top[0] == after_top[0]:
        diag['reason'] = 'top_label_unchanged'
        return after_norm, diag
    # 封顶保护的是调整前后都仍属近平局的翻转；候选优势已拉开时，
    # 保留原候选供账本检查来源、翻转权限和累计迁移预算。
    if after_gap > gap_threshold + 1e-9:
        diag['reason'] = 'post_stage_gap_is_decisive'
        return after_norm, diag

    donor_key = after_top[0]
    anchor_key = before_top[0]
    anchor_prob = float(after_norm.get(anchor_key) or 0.0)
    donor_prob = float(after_norm.get(donor_key) or 0.0)
    if donor_prob <= anchor_prob:
        diag['reason'] = 'after_top_not_ahead'
        return after_norm, diag
    capped, take = cls._cap_all_outcomes_to_anchor(after_norm, anchor_key, keep_margin)
    if take <= 0:
        diag['reason'] = 'take_below_threshold'
        return after_norm, diag
    capped = cls._normalize_prob_dict(capped)
    diag.update({
        'applied': True,
        'reason': 'single_stage_flip_capped',
        'anchor_top': anchor_key,
        'attempted_top': donor_key,
        'take': round(float(take), 6),
        'raw_probabilities': dict(after_norm),
        'accepted_top': max(capped, key=capped.get),
        'capped_probabilities': {
            'home_win': round(float(capped.get('home_win') or 0.0), 6),
            'draw': round(float(capped.get('draw') or 0.0), 6),
            'away_win': round(float(capped.get('away_win') or 0.0), 6),
        },
    })
    return capped, diag


def _apply_cumulative_near_tie_cap(
    cls: type[ScoresContext],
    *,
    anchor_prob: Dict[str, Any],
    current_prob: Dict[str, Any],
    gap_threshold: float = 0.02,
    keep_margin: float = 0.0012,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    diag: Dict[str, Any] = {'applied': False}
    if not isinstance(anchor_prob, dict) or not isinstance(current_prob, dict):
        diag['reason'] = 'invalid_inputs'
        return current_prob, diag

    anchor_norm = cls._normalize_prob_dict(anchor_prob)
    current_norm = cls._normalize_prob_dict(current_prob)
    anchor_ranked = sorted(anchor_norm.items(), key=lambda item: item[1], reverse=True)
    current_ranked = sorted(current_norm.items(), key=lambda item: item[1], reverse=True)
    if len(anchor_ranked) < 2 or len(current_ranked) < 2:
        diag['reason'] = 'insufficient_mass'
        return current_norm, diag

    anchor_top, anchor_second = anchor_ranked[0], anchor_ranked[1]
    current_top = current_ranked[0]
    anchor_gap = float(anchor_top[1]) - float(anchor_second[1])
    diag.update({
        'anchor_top': anchor_top[0],
        'current_top': current_top[0],
        'anchor_gap': round(float(anchor_gap), 4),
        'gap_threshold': gap_threshold,
    })
    if anchor_gap > gap_threshold + 1e-9:
        diag['reason'] = 'anchor_gap_too_large'
        return current_norm, diag
    if anchor_top[0] == current_top[0]:
        diag['reason'] = 'top_label_unchanged'
        return current_norm, diag

    donor_key = current_top[0]
    anchor_key = anchor_top[0]
    anchor_current = float(current_norm.get(anchor_key) or 0.0)
    donor_current = float(current_norm.get(donor_key) or 0.0)
    if donor_current <= anchor_current:
        diag['reason'] = 'current_top_not_ahead'
        return current_norm, diag
    capped, take = cls._cap_all_outcomes_to_anchor(current_norm, anchor_key, keep_margin)
    if take <= 0:
        diag['reason'] = 'take_below_threshold'
        return current_norm, diag
    capped = cls._normalize_prob_dict(capped)
    diag.update({
        'applied': True,
        'reason': 'cumulative_flip_capped',
        'attempted_top': donor_key,
        'take': round(float(take), 6),
        'raw_probabilities': dict(current_norm),
        'accepted_top': max(capped, key=capped.get),
        'capped_probabilities': {
            'home_win': round(float(capped.get('home_win') or 0.0), 6),
            'draw': round(float(capped.get('draw') or 0.0), 6),
            'away_win': round(float(capped.get('away_win') or 0.0), 6),
        },
    })
    return capped, diag


def _build_laliga_model_draw_attribution_summary(
    cls: type[ScoresContext],
    *,
    league_code: str,
    model_fusion_analysis: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    summary: Dict[str, Any] = {'available': False, 'league_code': league_code}
    if league_code != 'la_liga' or not isinstance(model_fusion_analysis, dict):
        return summary
    per_model = model_fusion_analysis.get('per_model_probabilities') if isinstance(model_fusion_analysis.get('per_model_probabilities'), dict) else {}
    ranked_sources = []
    for key, probs in per_model.items():
        normalized = cls._normalize_outcome_triplet(probs)
        if sum(normalized.values()) <= 0:
            continue
        ranked_sources.append((str(key).strip(), round(float(normalized.get('draw') or 0.0), 4)))
    ranked_sources.sort(key=lambda item: item[1])
    if not ranked_sources:
        return summary
    summary.update({
        'available': True,
        'model_only_draw': round(float((model_fusion_analysis.get('stage1_model_only') or {}).get('draw') or 0.0), 4),
        'market_draw': round(float(((model_fusion_analysis.get('stage2_market_fusion') or {}).get('market_probs') or {}).get('draw') or 0.0), 4),
        'fusion_final_draw': round(float((model_fusion_analysis.get('final') or {}).get('draw') or 0.0), 4),
        'lowest_draw_sources': ranked_sources[:3],
        'highest_draw_sources': list(reversed(ranked_sources[-3:])),
        'weakest_draw_source': ranked_sources[0][0],
        'weakest_draw_value': ranked_sources[0][1],
    })
    return summary


def _build_draw_mass_attribution_summary(
    cls: type[ScoresContext],
    *,
    league_code: str,
    model_only_prob: Optional[Dict[str, Any]],
    fusion_prob: Optional[Dict[str, Any]],
    live_diag: Optional[Dict[str, Any]],
    review_diag: Optional[Dict[str, Any]],
    match_intel_diag: Optional[Dict[str, Any]],
    real_ou_diag: Optional[Dict[str, Any]],
    draw_guard_diag: Optional[Dict[str, Any]],
    final_prob: Optional[Dict[str, Any]],
    execution_stages: Optional[Dict[str, Any]] = None,
    adjustment_ledger: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    summary: Dict[str, Any] = {'available': False, 'league_code': league_code}
    if execution_stages:
        stages = {
            name: round(float(cls._normalize_outcome_triplet(p).get('draw') or 0), 6)
            for name, p in execution_stages.items() if isinstance(p, dict)
        }
        entries = (adjustment_ledger or {}).get('entries') or []
        changes = [{
            'stage': e['stage'], 'accepted': bool(e.get('accepted')),
            'reason': e.get('reason'), 'decision_only': bool(e.get('decision_only')),
            'draw_delta': round(float((e.get('after') or {}).get('draw') or 0)
                                - float((e.get('before') or {}).get('draw') or 0), 6),
            'candidate_draw': (e.get('candidate') or {}).get('draw'),
            'top_candidate': e.get('top_candidate'), 'top_after': e.get('top_after'),
        } for e in entries]
        sinks = [e for e in changes if e['accepted'] and e['draw_delta'] < 0]
        summary.update(
            available=True, source='execution_stages_and_adjustment_ledger',
            stages=stages, ledger_changes=changes,
            main_sink=min(sinks, key=lambda e: e['draw_delta'])['stage'] if sinks else None,
            model_only_draw=stages.get('model_only'), fusion_draw=stages.get('market_fused'),
            final_draw=float((final_prob or {}).get('draw') or 0),
        )
        return summary
    if league_code != 'la_liga':
        return summary
    fusion_triplet = cls._normalize_outcome_triplet(fusion_prob)
    if sum(fusion_triplet.values()) <= 0:
        fusion_triplet = cls._normalize_outcome_triplet(model_only_prob)
    model_only_triplet = cls._normalize_outcome_triplet(model_only_prob)
    live_triplet = cls._normalize_outcome_triplet((live_diag or {}).get('adjusted_probabilities') or fusion_triplet)
    review_triplet = cls._normalize_outcome_triplet((review_diag or {}).get('adjusted_probabilities') or live_triplet)
    match_intel_triplet = cls._normalize_outcome_triplet((match_intel_diag or {}).get('adjusted_probabilities') or review_triplet)
    real_ou_triplet = cls._normalize_outcome_triplet((real_ou_diag or {}).get('adjusted_probabilities') or match_intel_triplet)
    draw_guard_triplet = cls._normalize_outcome_triplet((draw_guard_diag or {}).get('adjusted_probabilities') or real_ou_triplet)
    final_triplet = cls._normalize_outcome_triplet(final_prob)

    stage_draws = {
        'model_only_draw': round(float(model_only_triplet.get('draw') or 0.0), 6),
        'fusion_draw': round(float(fusion_triplet.get('draw') or 0.0), 6),
        'live_draw': round(float(live_triplet.get('draw') or 0.0), 6),
        'review_draw': round(float(review_triplet.get('draw') or 0.0), 6),
        'match_intel_draw': round(float(match_intel_triplet.get('draw') or 0.0), 6),
        'real_ou_draw': round(float(real_ou_triplet.get('draw') or 0.0), 6),
        'draw_guard_draw': round(float(draw_guard_triplet.get('draw') or 0.0), 6),
        'final_draw': round(float(final_triplet.get('draw') or 0.0), 6),
    }
    deltas = {
        'live': round(stage_draws['live_draw'] - stage_draws['fusion_draw'], 6),
        'review': round(stage_draws['review_draw'] - stage_draws['live_draw'], 6),
        'match_intel': round(stage_draws['match_intel_draw'] - stage_draws['review_draw'], 6),
        'real_ou': round(stage_draws['real_ou_draw'] - stage_draws['match_intel_draw'], 6),
        'draw_guard': round(stage_draws['draw_guard_draw'] - stage_draws['real_ou_draw'], 6),
        'final': round(stage_draws['final_draw'] - stage_draws['draw_guard_draw'], 6),
    }
    main_sink = min(deltas.items(), key=lambda item: item[1])[0]
    summary.update({
        'available': True,
        'stages': stage_draws,
        'deltas': deltas,
        'main_sink': main_sink,
        'stage_reasons': {
            'live': str((live_diag or {}).get('reason') or ''),
            'review': str((review_diag or {}).get('reason') or ''),
            'draw_guard': str((draw_guard_diag or {}).get('reason') or ''),
        },
    })
    return summary


def _calibrate_confidence_with_league_learning(
    cls: type[ScoresContext],
    confidence: float,
    applied_weights: Optional[Dict[str, Any]],
) -> Tuple[float, Dict[str, Any]]:
    raw_confidence = cls._clamp_probability(cls._to_float(confidence) or 0.0)
    diag: Dict[str, Any] = {
        'applied': False,
        'reason': 'missing_applied_weights',
        'base_confidence': round(raw_confidence, 4),
        'adjusted_confidence': round(raw_confidence, 4),
        'confidence_adjustment': 0.0,
        'league_weight_factor': 1.0,
        'league_total_predictions': 0,
        'weight_reason': '',
    }
    if not isinstance(applied_weights, dict) or not applied_weights:
        return raw_confidence, diag

    league_weight_factor = cls._to_float(applied_weights.get('league_weight_factor'))
    if league_weight_factor is not None:
        diag['league_weight_factor'] = round(league_weight_factor, 4)
    diag['league_total_predictions'] = int(applied_weights.get('league_total_predictions', 0) or 0)
    diag['weight_reason'] = str(applied_weights.get('weight_reason') or '').strip()

    confidence_adjustment = cls._to_float(applied_weights.get('confidence_adjustment'))
    if confidence_adjustment is None:
        diag['reason'] = 'missing_confidence_adjustment'
        return raw_confidence, diag

    confidence_adjustment = cls._clamp_probability(confidence_adjustment, -0.08, 0.08)
    diag['confidence_adjustment'] = round(confidence_adjustment, 4)
    if abs(confidence_adjustment) < 0.0005:
        diag['reason'] = 'neutral_confidence_adjustment'
        return raw_confidence, diag

    adjusted_confidence = cls._clamp_probability(raw_confidence + confidence_adjustment)
    diag['adjusted_confidence'] = round(adjusted_confidence, 4)
    diag['applied'] = True
    diag['reason'] = 'league_confidence_boost' if confidence_adjustment > 0 else 'league_confidence_trim'
    if adjusted_confidence in (0.0, 0.99):
        diag['reason'] += '_clamped'
    return adjusted_confidence, diag


def _mix_cross_direction_scores(
    reranked_scores: Optional[List[Tuple[str, float]]],
    score_probs: Optional[Dict[str, Any]],
    limit: int = 3,
    preserve_top_n: int = 1,
    lock_preserved_order: bool = False,
    preserve_scores: Optional[List[str]] = None,
) -> List[Tuple[str, float]]:
    """以预测方向最可能比分为锚，再按全局比分分布补足，给出跨方向 top-N。

    rerank_top_scores 输出严格限定在预测方向内（可能 3 个同向比分）。
    默认仅保留其首选作为方向锚点（兼容历史行为）；少数已明确触发
    coverage 扩展的场景可提高 preserve_top_n，并在 lock_preserved_order=true
    时固定这些锚点的顺序，避免新增的尾部分数在最后一步又被全局低比分模板挤掉。
    """
    target = max(1, int(limit or 3))
    keep_count = max(1, int(preserve_top_n or 1))
    anchored = [
        (str(score).strip(), float(prob or 0.0))
        for score, prob in (reranked_scores or [])
        if str(score).strip()
    ]
    global_map = {
        str(score).strip(): float(prob or 0.0)
        for score, prob in (score_probs or {}).items()
        if str(score).strip()
    }
    global_ranked = sorted(global_map.items(), key=lambda item: item[1], reverse=True)
    preserve_order = [str(score).strip() for score in (preserve_scores or []) if str(score).strip()]
    preserved_names: List[str] = []
    seen_names = set()
    for score in preserve_order:
        if score in global_map and score not in seen_names:
            preserved_names.append(score)
            seen_names.add(score)
    for score, _prob in anchored:
        if len(preserved_names) >= keep_count:
            break
        if score not in seen_names:
            preserved_names.append(score)
            seen_names.add(score)
    final: List[Tuple[str, float]] = []
    seen = set()
    preserved: List[Tuple[str, float]] = []
    for score in preserved_names:
        anchor_prob = global_map.get(score, next((prob for name, prob in anchored if name == score), 0.0))
        preserved.append((score, anchor_prob))
        seen.add(score)
    final.extend(preserved)
    for score, prob in global_ranked:
        if len(final) >= target:
            break
        if score in seen:
            continue
        final.append((score, prob))
        seen.add(score)
    for score, prob in anchored[keep_count:]:
        if len(final) >= target:
            break
        if score in seen:
            continue
        final.append((score, prob))
        seen.add(score)
    if not final:
        return list(anchored[:target])
    total = sum(prob for _score, prob in final)
    if total > 0:
        final = [(score, prob / total) for score, prob in final]
    if lock_preserved_order:
        return final[:target]
    # 非锁定分支：方向锚点（preserved，与 1X2 预测同向的首选比分）恒居前，
    # 其余跨方向补足分数再按概率排序后接续。防止全局高质量的跨方向比分
    # （典型如平局 1-1）在末次排序中反超方向锚点，令显示 top1 与 1X2 预测
    # 方向矛盾（“1-1 坍缩”的后处理放大器）。纯展示重排，运行在 1X2 定稿之后，
    # 不回流胜平负，零 1X2 回归。
    preserved_set = set(preserved_names)
    anchor_head = [item for item in final if item[0] in preserved_set]
    cross_tail = sorted(
        (item for item in final if item[0] not in preserved_set),
        key=lambda item: item[1],
        reverse=True,
    )
    return (anchor_head + cross_tail)[:target]


def _restore_league_directional_score_tail(
    final_scores: Optional[List[Tuple[str, float]]],
    directional_scores: Optional[List[Tuple[str, float]]],
    *,
    league_code: str,
    score_probs: Optional[Dict[str, Any]] = None,
    over_under: Optional[Dict[str, Any]] = None,
    current_odds: Optional[Dict[str, Any]] = None,
    upset_potential: Optional[Dict[str, Any]] = None,
    operation_pattern: Optional[Dict[str, Any]] = None,
    limit: int = 3,
) -> Tuple[List[Tuple[str, float]], Dict[str, Any]]:
    """Restore league-proven directional tails and protect proven score buckets.

    La Liga and Ligue 1 backtests show that the direction-local score
    reranker carries useful tail candidates, while the final global mix can
    over-insert generic cross-direction templates. Keep the displayed top1
    stable, protect draw tails for draw-prone leagues, and add one gated
    high-total tail when market/league evidence supports it.
    """
    target = max(1, int(limit or 3))
    current = [
        (str(score).strip(), float(prob or 0.0))
        for score, prob in (final_scores or [])
        if str(score).strip()
    ][:target]
    directional = [
        (str(score).strip(), float(prob or 0.0))
        for score, prob in (directional_scores or [])
        if str(score).strip()
    ][:target]
    diag: Dict[str, Any] = {
        'applied': False,
        'reason': 'league_not_enabled',
        'league_code': league_code,
    }
    if league_code not in {'la_liga', 'ligue_1', 'bundesliga', 'premier_league', 'serie_a'}:
        return current, diag
    if not current or len(current) < target or len(directional) < 2:
        diag['reason'] = 'insufficient_scores'
        return current, diag

    if league_code in {'la_liga', 'ligue_1'}:
        merged: List[Tuple[str, float]] = [current[0]]
        seen = {current[0][0]}

        draw_protected = ''
        anchor_winner = _score_winner_label(current[0][0])
        if anchor_winner != 'away':
            for score, _prob in current[1:]:
                if _score_winner_label(score) == 'draw':
                    draw_protected = score
                    break
        if draw_protected:
            for score, prob in current[1:]:
                if score == draw_protected and score not in seen:
                    merged.append((score, prob))
                    seen.add(score)
                    break

        for score, prob in directional:
            if len(merged) >= target:
                break
            if score in seen:
                continue
            merged.append((score, prob))
            seen.add(score)
        for score, prob in current[1:]:
            if len(merged) >= target:
                break
            if score in seen:
                continue
            merged.append((score, prob))
            seen.add(score)
    else:
        merged = list(current)
        draw_protected = ''
    seen = {score for score, _prob in merged}

    high_tail_score, high_tail_reason = _select_high_total_tail_score(
        current_scores=merged,
        directional_scores=directional,
        score_probs=score_probs,
        over_under=over_under,
        league_code=league_code,
    )
    if high_tail_score:
        high_tail_prob = _lookup_score_probability(
            high_tail_score,
            directional_scores=directional,
            final_scores=current,
            score_probs=score_probs,
        )
        insert_at = target - 1
        if len(merged) < target:
            merged.append((high_tail_score, high_tail_prob))
            seen.add(high_tail_score)
        elif high_tail_score not in seen and insert_at > 0:
            merged[insert_at] = (high_tail_score, high_tail_prob)
            seen = {score for score, _prob in merged}

    laliga_away_over_tail_score, laliga_away_over_tail_reason = _select_laliga_away_over_tail_score(
        current_scores=merged,
        score_probs=score_probs,
        current_odds=current_odds,
        upset_potential=upset_potential,
        operation_pattern=operation_pattern,
        league_code=league_code,
    )
    if laliga_away_over_tail_score:
        tail_prob = _lookup_score_probability(
            laliga_away_over_tail_score,
            directional_scores=directional,
            final_scores=current,
            score_probs=score_probs,
        )
        insert_at = target - 1
        if laliga_away_over_tail_score not in seen and insert_at > 0:
            if len(merged) < target:
                merged.append((laliga_away_over_tail_score, tail_prob))
            else:
                merged[insert_at] = (laliga_away_over_tail_score, tail_prob)
            seen = {score for score, _prob in merged}

    if [score for score, _prob in merged] == [score for score, _prob in current]:
        diag['reason'] = 'unchanged'
        return current, diag

    total = sum(prob for _score, prob in merged)
    if total > 0:
        merged = [(score, prob / total) for score, prob in merged]
    diag.update({
        'applied': True,
        'reason': 'restore_directional_tail_after_cross_mix',
        'before': [score for score, _prob in current],
        'directional': [score for score, _prob in directional],
        'after': [score for score, _prob in merged],
        'draw_protected': draw_protected,
        'high_total_tail': high_tail_score,
        'high_total_reason': high_tail_reason,
        'laliga_away_over_tail': laliga_away_over_tail_score,
        'laliga_away_over_tail_reason': laliga_away_over_tail_reason,
    })
    return merged, diag


def _parse_score_name(score: Any) -> Optional[Tuple[int, int]]:
    text = str(score or '').strip()
    if '-' not in text:
        return None
    left, right = text.split('-', 1)
    try:
        return int(left), int(right)
    except Exception:
        return None


def _score_winner_label(score: Any) -> str:
    pair = _parse_score_name(score)
    if not pair:
        return ''
    if pair[0] > pair[1]:
        return 'home'
    if pair[0] < pair[1]:
        return 'away'
    return 'draw'


def _score_total_goals(score: Any) -> Optional[int]:
    pair = _parse_score_name(score)
    if not pair:
        return None
    return int(pair[0]) + int(pair[1])


def _lookup_score_probability(
    score: str,
    *,
    directional_scores: Optional[List[Tuple[str, float]]] = None,
    final_scores: Optional[List[Tuple[str, float]]] = None,
    score_probs: Optional[Dict[str, Any]] = None,
) -> float:
    for source in (directional_scores or [], final_scores or []):
        for name, prob in source:
            if str(name).strip() == score:
                return float(prob or 0.0)
    if isinstance(score_probs, dict):
        try:
            return float(score_probs.get(score) or 0.0)
        except Exception:
            return 0.0
    return 0.0


def _select_high_total_tail_score(
    *,
    current_scores: List[Tuple[str, float]],
    directional_scores: Optional[List[Tuple[str, float]]],
    score_probs: Optional[Dict[str, Any]],
    over_under: Optional[Dict[str, Any]],
    league_code: str,
) -> Tuple[str, str]:
    if not current_scores:
        return '', 'missing_current_scores'
    if any((_score_total_goals(score) or 0) >= 4 for score, _prob in current_scores):
        return '', 'high_total_already_present'

    anchor_winner = _score_winner_label(current_scores[0][0])
    if not anchor_winner:
        return '', 'missing_anchor_direction'

    line = utils._to_float((over_under or {}).get('line')) if isinstance(over_under, dict) else None
    over_prob = utils._to_float((over_under or {}).get('over')) if isinstance(over_under, dict) else None
    under_prob = utils._to_float((over_under or {}).get('under')) if isinstance(over_under, dict) else None
    market_support = (
        line is not None
        and line >= 3.25
        and (over_prob is None or under_prob is None or over_prob >= under_prob)
    )
    league_support = league_code == 'bundesliga'
    if not market_support and not league_support:
        return '', 'missing_high_total_gate'

    candidates: List[Tuple[str, float]] = []
    seen = {score for score, _prob in current_scores}
    for source_score, source_prob in (directional_scores or []):
        score = str(source_score).strip()
        if not score or score in seen:
            continue
        if _score_winner_label(score) != anchor_winner:
            continue
        total = _score_total_goals(score)
        if total is None or total < 4:
            continue
        candidates.append((score, float(source_prob or 0.0) + 0.01))

    if isinstance(score_probs, dict):
        for source_score, source_prob in score_probs.items():
            score = str(source_score).strip()
            if not score or score in seen:
                continue
            if _score_winner_label(score) != anchor_winner:
                continue
            total = _score_total_goals(score)
            if total is None or total < 4:
                continue
            candidates.append((score, float(source_prob or 0.0)))

    if not candidates:
        return '', 'missing_high_total_candidate'

    candidates.sort(
        key=lambda item: (
            -float(item[1] or 0.0),
            abs((_score_total_goals(item[0]) or 4) - 4),
            item[0],
        )
    )
    return candidates[0][0], 'league_or_market_high_total_tail'


def _replace_draw_filler_with_three_plus(
    top_scores: List[Tuple[str, float]],
    score_probs: Optional[Dict[str, Any]],
    main_prediction: str,
) -> Tuple[List[Tuple[str, float]], Dict[str, Any]]:
    """非平局方向 Top3 以 1-1 兜底且无 3 球以上比分时，用同向最高概率的 3 球以上比分替换 1-1。"""
    winner = {'主胜': 'home', '客胜': 'away'}.get(str(main_prediction or '').strip())
    names = [str(score).strip() for score, _prob in top_scores]
    diag: Dict[str, Any] = {'applied': False, 'before': names}
    if not winner:
        diag['reason'] = 'draw_or_unknown_direction'
        return top_scores, diag
    if '1-1' not in names:
        diag['reason'] = 'no_1_1_filler'
        return top_scores, diag
    if any((_score_total_goals(name) or 0) >= 3 for name in names):
        diag['reason'] = 'three_plus_already_present'
        return top_scores, diag
    candidates = sorted(
        (
            (str(score).strip(), float(prob or 0.0))
            for score, prob in (score_probs or {}).items()
            if str(score).strip() not in names
            and _score_winner_label(score) == winner
            and (_score_total_goals(score) or 0) >= 3
        ),
        key=lambda item: (-item[1], item[0]),
    )
    if not candidates:
        diag['reason'] = 'missing_three_plus_candidate'
        return top_scores, diag
    index = names.index('1-1')
    replaced = list(top_scores)
    replaced[index] = candidates[0]
    diag.update({
        'applied': True,
        'reason': 'replace_1_1_with_directional_three_plus',
        'replacement': candidates[0][0],
        'after': [score for score, _prob in replaced],
    })
    return replaced, diag


def _select_laliga_away_over_tail_score(
    *,
    current_scores: List[Tuple[str, float]],
    score_probs: Optional[Dict[str, Any]],
    current_odds: Optional[Dict[str, Any]],
    upset_potential: Optional[Dict[str, Any]],
    operation_pattern: Optional[Dict[str, Any]],
    league_code: str,
) -> Tuple[str, str]:
    if str(league_code or '').strip() != 'la_liga':
        return '', 'league_not_laliga'
    if not current_scores:
        return '', 'missing_current_scores'
    if any(
        _score_winner_label(score) == 'away'
        and (_score_total_goals(score) or 0) >= 4
        for score, _prob in current_scores
    ):
        return '', 'away_over_tail_already_present'

    trap = (
        upset_potential.get('laliga_home_pump_away_over_trap')
        if isinstance(upset_potential, dict) and isinstance(upset_potential.get('laliga_home_pump_away_over_trap'), dict)
        else {}
    )
    op_signals = {
        str(item).strip()
        for item in ((operation_pattern or {}).get('deception_signals') or [])
        if str(item).strip()
    } if isinstance(operation_pattern, dict) else set()
    op_detected = 'laliga_line_up_high_water_euro_down_ou_up_away_over_trap' in op_signals
    if not trap.get('detected') and not op_detected:
        return '', 'missing_laliga_home_pump_away_over_trap'

    totals = current_odds.get('大小球') if isinstance(current_odds, dict) and isinstance(current_odds.get('大小球'), dict) else {}
    final_totals = totals.get('final') if isinstance(totals.get('final'), dict) else {}
    line = utils._to_float(final_totals.get('line'))
    if line is None and isinstance(trap, dict):
        line = utils._to_float(trap.get('ou_final_line'))
    if line is not None and line < 2.75:
        return '', 'ou_line_below_tail_gate'

    candidates: List[Tuple[str, float, int]] = []
    preferred = {'1-3': 0, '2-3': 1, '1-2': 2, '0-3': 3}
    seen = {score for score, _prob in current_scores}
    if isinstance(score_probs, dict):
        for source_score, source_prob in score_probs.items():
            score = str(source_score).strip()
            if not score or score in seen:
                continue
            if _score_winner_label(score) != 'away':
                continue
            total = _score_total_goals(score)
            if total is None or total < 3:
                continue
            if total < 4 and score not in preferred:
                continue
            candidates.append((score, float(source_prob or 0.0), preferred.get(score, 20 + abs(total - 4))))
    if not candidates:
        return '', 'missing_away_over_candidate'
    candidates.sort(key=lambda item: (item[2], -float(item[1] or 0.0), item[0]))
    return candidates[0][0], 'laliga_home_pump_away_over_trap'


def _resolve_serie_a_tail_preserve_scores(
    top_scores: Optional[List[Tuple[str, float]]],
    review_score_diag: Optional[Dict[str, Any]],
) -> List[str]:
    if not isinstance(review_score_diag, dict):
        return []

    coverage_candidate = str(review_score_diag.get('coverage_expansion_candidate') or '').strip()
    tail_rescue_candidates = [
        str(item).strip()
        for item in (review_score_diag.get('tail_rescue_candidates') or [])
        if str(item).strip()
    ]

    rescue_pool = [
        score for score in [coverage_candidate, *tail_rescue_candidates]
        if score in {'0-2', '1-2', '0-3', '1-3'}
    ]

    preserve_scores: List[str] = []
    if top_scores:
        anchor = str(top_scores[0][0]).strip()
        if anchor:
            preserve_scores.append(anchor)

    for score in rescue_pool:
        if score and score not in preserve_scores:
            preserve_scores.append(score)

    return preserve_scores[:2]


def _rerank_scores_for_under_three(
    score_probs: Optional[Dict[str, Any]],
    over_under: Optional[Dict[str, Any]],
    limit: int = 8,
) -> Tuple[List[Tuple[str, float]], Dict[str, Any]]:
    ranked = sorted(
        ((str(score), float(prob or 0.0)) for score, prob in (score_probs or {}).items()),
        key=lambda item: item[1],
        reverse=True,
    )
    target_limit = max(3, int(limit or 8))
    diag: Dict[str, Any] = {
        'applied': False,
        'reason': 'guard_not_triggered',
        'line': None,
        'over': None,
        'under': None,
        'penalties': {},
        'target_limit': target_limit,
    }
    if not ranked or not isinstance(over_under, dict):
        diag['reason'] = 'missing_score_probs_or_over_under'
        return ranked[: target_limit], diag

    line = utils._to_float(over_under.get('line'))
    over_prob = utils._to_float(over_under.get('over'))
    under_prob = utils._to_float(over_under.get('under'))
    diag['line'] = line
    diag['over'] = over_prob
    diag['under'] = under_prob
    if over_under.get('available') is False:
        diag['reason'] = 'over_under_unavailable'
        return ranked[: target_limit], diag
    if over_under.get('ou_neutral') or over_under.get('stakes_neutral'):
        diag['reason'] = 'over_under_neutral'
        return ranked[: target_limit], diag
    conviction = over_under.get('conviction') or {}
    if isinstance(conviction, dict) and conviction.get('commit') is False:
        diag['reason'] = 'over_under_not_committed'
        return ranked[: target_limit], diag
    if line is None or over_prob is None or under_prob is None:
        diag['reason'] = 'invalid_over_under_payload'
        return ranked[: target_limit], diag
    if not all(math.isfinite(p) and 0 <= p <= 1 for p in (over_prob, under_prob)):
        diag['reason'] = 'invalid_over_under_payload'
        return ranked[: target_limit], diag
    pick = totals_pick(over_under)
    if pick is None:
        diag['reason'] = 'invalid_over_under_payload'
        return ranked[: target_limit], diag
    diag['committed_side'] = pick['side']
    if pick['side'] != '小':
        diag['reason'] = 'not_committed_under'
        return ranked[: target_limit], diag
    if line > 3.0 or under_prob <= over_prob:
        diag['reason'] = 'not_under_three'
        return ranked[: target_limit], diag

    league_learning = over_under.get('league_learning') if isinstance(over_under.get('league_learning'), dict) else {}
    market_learning_case = False
    market_payload = over_under.get('market') if isinstance(over_under.get('market'), dict) else {}
    market_initial = market_payload.get('initial') if isinstance(market_payload.get('initial'), dict) else {}
    market_final = market_payload.get('final') if isinstance(market_payload.get('final'), dict) else {}
    initial_line = utils._to_float(market_initial.get('line'))
    final_line = utils._to_float(market_final.get('line'))
    if (
        line <= 2.5
        and float(under_prob - over_prob) <= 0.1
        and float(league_learning.get('recent_avg_goals') or 0.0) >= 2.85
        and float(league_learning.get('over25_rate') or 0.0) >= 0.62
        and float(league_learning.get('over35_rate') or 0.0) >= 0.3
        and float(league_learning.get('btts_rate') or 0.0) >= 0.58
        and initial_line is not None
        and final_line is not None
        and initial_line >= 3.25
        and final_line <= 2.5
        and (initial_line - final_line) >= 0.5
    ):
        market_learning_case = True
        target_limit = max(target_limit, 20)
        diag['target_limit'] = target_limit
        diag['tail_retention'] = 'open_learning'
        diag['market_line_drop'] = round(initial_line - final_line, 4)

    if line <= 2.5:
        factors = {'3-1': 0.64, '2-2': 0.74}
        diag['line_bucket'] = '<=2.5'
    elif line <= 2.75:
        factors = {'3-1': 0.72, '2-2': 0.8}
        diag['line_bucket'] = '<=2.75'
    else:
        factors = {'3-1': 0.72, '2-2': 0.86}
        diag['line_bucket'] = '<=3.0'
    adjusted = dict(ranked)
    penalties: Dict[str, float] = {}
    diag['factors'] = factors
    for score, factor in factors.items():
        if score not in adjusted:
            continue
        original = float(adjusted[score])
        adjusted[score] = original * factor
        penalties[score] = round(original - adjusted[score], 6)

    reranked = sorted(adjusted.items(), key=lambda item: item[1], reverse=True)
    if penalties:
        diag['applied'] = True
        diag['reason'] = 'under_three_score_penalty'
        diag['signals'] = ['under3-score-consistency-guard']
        if diag.get('tail_retention') == 'open_learning':
            diag['signals'].append('under3-open-learning-tail-retention')
        diag['penalties'] = penalties
    else:
        diag['reason'] = 'target_scores_missing'
        if diag.get('tail_retention') == 'open_learning':
            diag['signals'] = ['under3-open-learning-tail-retention']
    return reranked[: target_limit], diag

