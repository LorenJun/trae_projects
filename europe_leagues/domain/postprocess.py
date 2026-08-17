"""模块说明：负责胜平负概率后处理、比分分布、大小球和凯利结果装配。"""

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


OUTCOME_LABELS = (
    ('主胜', 'home_win', 'home'),
    ('平局', 'draw', 'draw'),
    ('客胜', 'away_win', 'away'),
)


class PredictionPostprocessService:
    def __init__(self, league_config: Dict[str, Dict[str, Any]], base_dir: Optional[str] = None):
        self.league_config = league_config
        self.base_dir = base_dir
        self.review_bias = ReviewBiasService(league_config, base_dir)
        self.strategy_registry = LeagueStrategyRegistry

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        try:
            if value in (None, ''):
                return None
            return float(value)
        except Exception:
            return None

    @staticmethod
    def _normalize_prob_triplet(final_probabilities: Dict[str, float]) -> Dict[str, float]:
        home = float(final_probabilities.get('home_win') or 0.0)
        draw = float(final_probabilities.get('draw') or 0.0)
        away = float(final_probabilities.get('away_win') or 0.0)
        total = home + draw + away
        if total <= 0:
            return {'home_win': 0.0, 'draw': 0.0, 'away_win': 0.0}
        return {
            'home_win': home / total,
            'draw': draw / total,
            'away_win': away / total,
        }

    @staticmethod
    def _shift_from_side_to_targets(
        probabilities: Dict[str, float],
        *,
        from_key: str,
        draw_shift: float = 0.0,
        away_shift: float = 0.0,
        home_shift: float = 0.0,
    ) -> Dict[str, float]:
        updated = dict(probabilities)
        total_shift = max(0.0, draw_shift) + max(0.0, away_shift) + max(0.0, home_shift)
        available = max(0.0, float(updated.get(from_key) or 0.0) - 0.02)
        actual_shift = min(total_shift, available)
        if actual_shift <= 0:
            return PredictionPostprocessService._normalize_prob_triplet(updated)
        scale = actual_shift / total_shift if total_shift > 0 else 0.0
        draw_take = max(0.0, draw_shift) * scale
        away_take = max(0.0, away_shift) * scale
        home_take = max(0.0, home_shift) * scale
        updated[from_key] = max(0.0, float(updated.get(from_key) or 0.0) - actual_shift)
        updated['draw'] = float(updated.get('draw') or 0.0) + draw_take
        updated['away_win'] = float(updated.get('away_win') or 0.0) + away_take
        updated['home_win'] = float(updated.get('home_win') or 0.0) + home_take
        return PredictionPostprocessService._normalize_prob_triplet(updated)

    @staticmethod
    def _rescale_score_list(scores: List[Tuple[str, float]]) -> List[Tuple[str, float]]:
        total = sum(max(0.0, float(prob or 0.0)) for _, prob in scores)
        if total <= 0:
            return [(score, float(prob or 0.0)) for score, prob in scores]
        return [(score, float(prob or 0.0) / total) for score, prob in scores]

    @staticmethod
    def fuse_scores_with_rag_empirical(
        top_scores: Optional[List[Tuple[str, float]]],
        score_probs: Optional[Dict[str, float]],
        retrieved_memory: Optional[Dict[str, Any]],
        *,
        limit: int = 3,
        beta_total_goals: float = 0.5,
        beta_margin: float = 0.5,
        min_sample: int = 5,
        competition_stage_name: str = '',
        world_cup_stage_bucket: str = '',
    ) -> Tuple[List[Tuple[str, float]], Dict[str, Any]]:
        """用 RAG 召回的"总进球档/净胜球档"经验分布 tilt 泊松全网格，修正"方向准但比分偏低"。

        诊断：泊松/Dixon-Coles 系统性低估进球量级——模型 top-1 几乎全押总进球 1~2，
        而实际近半场次 ≥3 球、主胜净胜球普遍 2~3。用"精确比分"经验分布融合无增益
        （样本太稀、粒度太细），改用"总进球档 + 净胜球档"乘性 tilt。

        样本来源仅限相似度门控的 RAG 召回（窄、贴脸、同方向）。曾尝试用"广义同方向已完赛池"
        作回退源以提高触发率，但 47 场完赛回测显示：按预测方向（线上唯一可得口径）聚合的池子
        是负增益（top-3 34%→21.3%），之前看到的 59.6% 增益实为按真实赛果方向聚合的数据泄漏。
        故只用相似召回，样本不足（赛事早期常见）时直接安全降级、不 tilt。
        """
        diag: Dict[str, Any] = {
            'applied': False,
            'reason': 'not_triggered',
            'sample_count': 0,
            'sample_source': None,
            'beta_total_goals': beta_total_goals,
            'beta_margin': beta_margin,
            'promoted_scores': [],
            'competition_stage_name': str(competition_stage_name or '').strip(),
            'world_cup_stage_bucket': str(world_cup_stage_bucket or '').strip(),
            'stage_filter_applied': False,
            'stage_filter_target': None,
            'stage_compatible_sample_count': 0,
        }
        base = [
            (str(score).strip(), float(prob or 0.0))
            for score, prob in (top_scores or [])
            if str(score).strip()
        ]
        target = max(1, int(limit or 3))
        if not isinstance(score_probs, dict) or not score_probs:
            diag['reason'] = 'missing_score_probs'
            return base[:target], diag
        summary = {}
        if isinstance(retrieved_memory, dict):
            summary = retrieved_memory.get('summary') if isinstance(retrieved_memory.get('summary'), dict) else {}
        direction_ou = summary.get('direction_ou_priority') if isinstance(summary.get('direction_ou_priority'), dict) else {}
        stage_bucket = str(world_cup_stage_bucket or '').strip()
        stage_empirical = direction_ou.get('empirical_by_stage') if isinstance(direction_ou.get('empirical_by_stage'), dict) else {}
        if stage_bucket:
            diag['stage_filter_applied'] = True
            diag['stage_filter_target'] = stage_bucket
            stage_payload = stage_empirical.get(stage_bucket) if isinstance(stage_empirical.get(stage_bucket), dict) else None
            if isinstance(stage_payload, dict):
                rag_sample_count = int(stage_payload.get('empirical_sample_count') or 0)
                rag_tg = stage_payload.get('total_goals_distribution') if isinstance(stage_payload.get('total_goals_distribution'), dict) else {}
                rag_mg = stage_payload.get('margin_distribution') if isinstance(stage_payload.get('margin_distribution'), dict) else {}
                diag['stage_compatible_sample_count'] = rag_sample_count
            else:
                rag_sample_count = 0
                rag_tg = {}
                rag_mg = {}
        else:
            rag_sample_count = int(direction_ou.get('empirical_sample_count') or 0)
            rag_tg = direction_ou.get('total_goals_distribution') if isinstance(direction_ou.get('total_goals_distribution'), dict) else {}
            rag_mg = direction_ou.get('margin_distribution') if isinstance(direction_ou.get('margin_distribution'), dict) else {}

        if rag_sample_count >= int(min_sample) and (rag_tg or rag_mg):
            emp_tg, emp_mg, sample_count, source = rag_tg, rag_mg, rag_sample_count, 'rag_similar'
        else:
            diag['sample_count'] = rag_sample_count
            diag['reason'] = 'insufficient_stage_rag_samples' if diag['stage_filter_applied'] else 'insufficient_rag_samples'
            return base[:target], diag
        diag['sample_count'] = sample_count
        diag['sample_source'] = source

        def parse(score: str) -> Optional[Tuple[int, int]]:
            try:
                h, a = (int(x) for x in str(score).split('-'))
                return h, a
            except Exception:
                return None

        poisson_total = sum(max(0.0, float(p or 0.0)) for p in score_probs.values())
        if poisson_total <= 0:
            diag['reason'] = 'invalid_poisson_total'
            return base[:target], diag
        grid = {
            str(score).strip(): max(0.0, float(prob or 0.0)) / poisson_total
            for score, prob in score_probs.items()
            if str(score).strip() and parse(score)
        }
        # 模型隐含的总进球档/净胜球档
        base_tg: Dict[int, float] = {}
        base_mg: Dict[int, float] = {}
        for score, prob in grid.items():
            hg, ag = parse(score)
            base_tg[hg + ag] = base_tg.get(hg + ag, 0.0) + prob
            base_mg[hg - ag] = base_mg.get(hg - ag, 0.0) + prob

        def to_int_map(raw: Dict[str, Any]) -> Dict[int, float]:
            out: Dict[int, float] = {}
            for k, v in (raw or {}).items():
                try:
                    out[int(k)] = float(v or 0.0)
                except Exception:
                    continue
            return out

        emp_tg_i = to_int_map(emp_tg)
        emp_mg_i = to_int_map(emp_mg)
        # 平滑下限，避免某档经验为 0 时把整列乘没
        n_cells = max(1, len(grid))
        floor = 1.0 / (2.0 * n_cells)

        tilted: Dict[str, float] = {}
        for score, prob in grid.items():
            hg, ag = parse(score)
            tg, mg = hg + ag, hg - ag
            et = emp_tg_i.get(tg, floor) or floor
            bt = base_tg.get(tg, floor) or floor
            em = emp_mg_i.get(mg, floor) or floor
            bm = base_mg.get(mg, floor) or floor
            factor = (et / bt) ** float(beta_total_goals) * (em / bm) ** float(beta_margin)
            tilted[score] = prob * factor
        tilted_total = sum(tilted.values())
        if tilted_total <= 0:
            diag['reason'] = 'empty_tilted'
            return base[:target], diag
        tilted = {score: prob / tilted_total for score, prob in tilted.items()}

        ranked = sorted(tilted.items(), key=lambda item: item[1], reverse=True)[:target]
        ranked = PredictionPostprocessService._rescale_score_list(ranked)
        ranked = sorted(ranked, key=lambda item: item[1], reverse=True)

        base_names = {score for score, _ in base[:target]}
        diag['promoted_scores'] = [score for score, _ in ranked if score not in base_names]
        diag['applied'] = True
        diag['reason'] = 'rag_goal_band_tilt'
        return ranked, diag



    @staticmethod
    def rescale_score_probs_to_outcome(
        score_probs: Optional[Dict[str, float]],
        final_probabilities: Optional[Dict[str, float]],
    ) -> Dict[str, float]:
        """按修正后的胜平负边际重标定比分分布。

        比分由 λ 派生，与胜平负概率独立；当市场情绪等修正改变了 1x2 方向后，
        若不同步比分，会出现"方向=平局、比分=1-0"的口径冲突。此方法保留各方向内部
        的比分相对排序（λ 信息），仅把主/平/客三个方向的总质量重标定到目标边际。
        """
        if not isinstance(score_probs, dict) or not score_probs:
            return score_probs or {}
        if not isinstance(final_probabilities, dict) or not final_probabilities:
            return dict(score_probs)
        tgt_h = float(final_probabilities.get('home_win') or 0.0)
        tgt_d = float(final_probabilities.get('draw') or 0.0)
        tgt_a = float(final_probabilities.get('away_win') or 0.0)
        tgt_total = tgt_h + tgt_d + tgt_a
        if tgt_total <= 0:
            return dict(score_probs)
        tgt_h, tgt_d, tgt_a = tgt_h / tgt_total, tgt_d / tgt_total, tgt_a / tgt_total

        def outcome_of(score: str) -> Optional[str]:
            try:
                h, a = (int(x) for x in str(score).split('-'))
            except Exception:
                return None
            if h > a:
                return 'home_win'
            if h < a:
                return 'away_win'
            return 'draw'

        cur = {'home_win': 0.0, 'draw': 0.0, 'away_win': 0.0}
        for score, prob in score_probs.items():
            oc = outcome_of(score)
            if oc:
                cur[oc] += max(0.0, float(prob or 0.0))
        scale = {
            'home_win': (tgt_h / cur['home_win']) if cur['home_win'] > 1e-12 else 0.0,
            'draw': (tgt_d / cur['draw']) if cur['draw'] > 1e-12 else 0.0,
            'away_win': (tgt_a / cur['away_win']) if cur['away_win'] > 1e-12 else 0.0,
        }
        rescaled: Dict[str, float] = {}
        for score, prob in score_probs.items():
            oc = outcome_of(score)
            rescaled[score] = max(0.0, float(prob or 0.0)) * scale.get(oc, 1.0) if oc else max(0.0, float(prob or 0.0))
        norm = sum(rescaled.values())
        if norm > 0:
            for score in rescaled:
                rescaled[score] /= norm
        return rescaled


    def rebalance_score_probs_before_rerank(
        self,
        score_probs: Optional[Dict[str, float]],
        *,
        league_code: Optional[str],
        predicted_outcome_label: str,
        ranked_probabilities: Optional[List[Tuple[str, float]]] = None,
        home_lambda: float,
        away_lambda: float,
        over_under: Optional[Dict[str, Any]],
        strength_diff: Any,
        confidence: float,
        current_odds: Optional[Dict[str, Any]],
        review_learning: Optional[Dict[str, Any]],
        score_distribution_profile: Optional[Dict[str, Any]] = None,
        match_intelligence: Optional[Dict[str, Any]] = None,
        upset_potential: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, float], Dict[str, Any]]:
        diag: Dict[str, Any] = {"applied": False, "reason": "not_triggered", "signals": []}
        if not isinstance(score_probs, dict) or not score_probs:
            diag["reason"] = "missing_score_probs"
            return score_probs or {}, diag
        if league_code != 'serie_a' or predicted_outcome_label != '客胜':
            diag["reason"] = "league_or_outcome_not_supported"
            return dict(score_probs), diag
        profile = score_distribution_profile if isinstance(score_distribution_profile, dict) else {}
        away_shape_profile = profile.get('away_shape') if isinstance(profile.get('away_shape'), dict) else {}
        if not profile.get('enabled', False) or not away_shape_profile:
            diag['reason'] = 'score_distribution_profile_disabled'
            return dict(score_probs), diag

        context = self.build_three_layer_runtime_context(
            predicted_outcome_label=predicted_outcome_label,
            strength_diff=strength_diff,
            current_odds=current_odds,
            review_learning=review_learning,
        )
        motivation_risk: Dict[str, Any] = {}
        if isinstance(upset_potential, dict) and isinstance(upset_potential.get('motivation_risk'), dict):
            motivation_risk = upset_potential.get('motivation_risk') or {}
        elif isinstance(match_intelligence, dict):
            motivation = match_intelligence.get('motivation') if isinstance(match_intelligence.get('motivation'), dict) else {}
            if isinstance(motivation.get('risk_signal'), dict):
                motivation_risk = motivation.get('risk_signal') or {}

        line = self._safe_float((over_under or {}).get('line')) if isinstance(over_under, dict) else None
        over_prob = self._safe_float((over_under or {}).get('over')) if isinstance(over_under, dict) else None
        under_prob = self._safe_float((over_under or {}).get('under')) if isinstance(over_under, dict) else None
        open_match_total_threshold = float((self.review_bias.section('score', league_code) or {}).get('open_match_total_threshold') or 2.8)
        open_match = bool(
            (line is not None and line >= 2.75)
            or (over_prob is not None and under_prob is not None and over_prob > under_prob)
            or (home_lambda + away_lambda >= open_match_total_threshold)
        )
        low_tempo_guard = bool(
            line is not None and line <= 2.75 and over_prob is not None and under_prob is not None and under_prob - over_prob >= 0.06
        )
        strength_value = self._safe_float(strength_diff)
        handicap_depth_bucket = str(context.get('handicap_depth_bucket') or '').strip()
        allowed_buckets = {
            str(item).strip()
            for item in (away_shape_profile.get('allowed_buckets') or [])
            if str(item).strip()
        }
        min_strength_diff = self._safe_float(away_shape_profile.get('min_strength_diff'))
        strong_away_shape = bool(
            strength_value is not None
            and (min_strength_diff is None or strength_value <= min_strength_diff)
            and handicap_depth_bucket in allowed_buckets
        )
        away_support = bool(
            (
                bool(motivation_risk.get('supports_upset'))
                and str(motivation_risk.get('favored_side') or '').strip() == 'away'
                and str(motivation_risk.get('pressure_side') or '').strip() == 'home'
                and float(motivation_risk.get('score') or 0.0) >= 8.0
            )
            or (strength_value is not None and strength_value <= -10)
        )
        if not away_support:
            diag["reason"] = "away_support_missing"
            return dict(score_probs), diag

        away_scores = {
            str(score).strip(): float(prob or 0.0)
            for score, prob in score_probs.items()
            if self._score_matches_outcome(str(score).strip(), '客胜')
        }
        if len(away_scores) < 3:
            diag["reason"] = "insufficient_away_scores"
            return dict(score_probs), diag
        away_ranked = sorted(away_scores.items(), key=lambda item: item[1], reverse=True)
        away_profile = self._build_score_selection_profile(away_ranked[:4], predicted_outcome_label='客胜')
        top_away_scores = [score for score, _prob in away_ranked[:4]]
        tail_scores = {
            str(item).strip()
            for item in (away_shape_profile.get('tail_scores') or ['0-2', '1-2', '0-3', '1-3'])
            if str(item).strip()
        }
        tail_share = sum(float(away_scores.get(score) or 0.0) for score in tail_scores) / max(sum(away_scores.values()), 1e-9)
        anchor_scores = {
            str(item).strip()
            for item in (away_shape_profile.get('anchor_scores') or ['0-1', '1-2'])
            if str(item).strip()
        }
        conservative_anchor = bool(away_ranked and away_ranked[0][0] in anchor_scores)
        if not away_ranked:
            diag["reason"] = "insufficient_away_scores"
            return dict(score_probs), diag
        line_max = self._safe_float(away_shape_profile.get('line_max'))
        require_under_lean = bool(away_shape_profile.get('require_under_lean', False))
        min_tail_share = self._safe_float(away_shape_profile.get('min_tail_share'))
        soft_under_lean = bool(
            line is not None
            and line <= (line_max if line_max is not None else 2.5)
            and over_prob is not None
            and under_prob is not None
            and under_prob >= over_prob
        )
        under_tail_guard = bool(not require_under_lean or low_tempo_guard or soft_under_lean)
        away_low_template_hits = sum(
            1 for score, _prob in away_ranked[:4]
            if self._is_low_conservative_template(score, '客胜')
        )
        proactive_away_tail_case = bool(
            strong_away_shape
            and conservative_anchor
            and (line_max is None or (line is not None and line <= line_max))
            and under_tail_guard
            and (min_tail_share is None or tail_share < min_tail_share)
        )
        near_crowded_away_shape = bool(
            conservative_anchor
            and away_low_template_hits >= 3
            and (line_max is None or (line is not None and line <= line_max))
            and under_tail_guard
            and (min_tail_share is None or tail_share < (min_tail_share + 0.08))
        )
        if not proactive_away_tail_case:
            if not conservative_anchor:
                diag["reason"] = "away_shape_not_conservative"
                return dict(score_probs), diag
            if not (away_profile.get('all_low_templates') or int(away_profile.get('max_winner_goals') or 0) <= 2 or near_crowded_away_shape):
                diag["reason"] = "away_shape_not_crowded"
                return dict(score_probs), diag

        factors: Dict[str, float]
        if proactive_away_tail_case:
            factors = {
                str(score).strip(): float(value)
                for score, value in (away_shape_profile.get('template_factors') or {}).items()
                if str(score).strip()
            }
            diag['signals'].append('serie_a_pre_rerank_proactive_away_tail')
        elif near_crowded_away_shape:
            factors = {'0-1': 0.9, '0-2': 1.16, '1-2': 1.08, '0-3': 1.10, '1-3': 1.12}
            diag['signals'].append('serie_a_pre_rerank_near_crowded_away_tail')
        elif low_tempo_guard or (line is not None and line <= 2.25):
            factors = {'0-1': 0.88, '0-2': 1.18, '1-2': 1.06, '0-3': 1.10}
            diag['signals'].append('serie_a_pre_rerank_low_line_away_rebalance')
        elif open_match:
            factors = {'0-1': 0.9, '0-2': 1.12, '1-2': 1.06, '1-3': 1.18, '0-3': 1.12}
            diag['signals'].append('serie_a_pre_rerank_open_away_rebalance')
        else:
            diag['reason'] = 'no_rebalance_context'
            return dict(score_probs), diag

        adjusted = dict(score_probs)
        away_total_before = sum(away_scores.values())
        changed_scores = []
        for score, factor in factors.items():
            if score in adjusted and score in away_scores:
                adjusted[score] = max(0.0, float(adjusted.get(score) or 0.0) * float(factor))
                changed_scores.append(score)
        if not changed_scores:
            diag['reason'] = 'target_scores_missing'
            return dict(score_probs), diag
        away_total_after = sum(float(adjusted.get(score) or 0.0) for score in away_scores.keys())
        if away_total_after > 0:
            rescale = away_total_before / away_total_after
            for score in away_scores.keys():
                adjusted[score] = float(adjusted.get(score) or 0.0) * rescale
        norm = sum(max(0.0, float(prob or 0.0)) for prob in adjusted.values())
        if norm > 0:
            for score in list(adjusted.keys()):
                adjusted[score] = max(0.0, float(adjusted.get(score) or 0.0)) / norm
        diag.update({
            'applied': True,
            'reason': 'serie_a_pre_rerank_away_rebalance',
            'changed_scores': changed_scores,
            'away_top_before': top_away_scores,
            'tail_share_before': round(tail_share, 6),
            'proactive_away_tail_case': proactive_away_tail_case,
            'away_total_preserved': round(away_total_before, 6),
        })
        return adjusted, diag

    @staticmethod
    def build_market_snapshot(current_odds: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        if not isinstance(current_odds, dict):
            return {}
        snapshot: Dict[str, Any] = {}
        for key in ('欧赔', '亚值', '大小球', '凯利', '阵容'):
            value = current_odds.get(key)
            if isinstance(value, dict):
                snapshot[key] = value
        return snapshot

    @staticmethod
    def build_model_fusion_analysis(
        fusion_result: Dict[str, Any],
        realtime: Dict[str, Any],
    ) -> Dict[str, Any]:
        """暴露两阶段融合的可解释性：模型概率、市场概率、α 与各模型对比。"""
        market_fusion = fusion_result.get('market_fusion') if isinstance(fusion_result, dict) else None
        market_fusion = market_fusion if isinstance(market_fusion, dict) else {}
        model_only = fusion_result.get('model_only') if isinstance(fusion_result, dict) else None
        model_only = model_only if isinstance(model_only, dict) else {}
        final = fusion_result.get('final') if isinstance(fusion_result, dict) else None
        final = final if isinstance(final, dict) else {}
        all_models = fusion_result.get('all_models') if isinstance(fusion_result, dict) else {}
        all_models = all_models if isinstance(all_models, dict) else {}

        context = realtime.get('context_applied', {}) if isinstance(realtime, dict) else {}
        alpha_diag = context.get('market_alpha') if isinstance(context.get('market_alpha'), dict) else {}
        expert_signals = context.get('expert_signals') if isinstance(context.get('expert_signals'), dict) else {}

        def _round(p: Dict[str, Any]) -> Dict[str, float]:
            return {
                'home_win': round(float(p.get('home_win') or 0.0), 4),
                'draw': round(float(p.get('draw') or 0.0), 4),
                'away_win': round(float(p.get('away_win') or 0.0), 4),
            }

        market_probs = market_fusion.get('market_probs') if isinstance(market_fusion.get('market_probs'), dict) else None

        per_model = {}
        for name, pred in all_models.items():
            if isinstance(pred, dict):
                per_model[name] = _round(pred)

        expert_pred = all_models.get('expert') if isinstance(all_models.get('expert'), dict) else {}
        ensemble_pred = all_models.get('ensemble') if isinstance(all_models.get('ensemble'), dict) else {}

        return {
            'two_stage': True,
            'stage1_model_only': _round(model_only),
            'stage2_market_fusion': {
                'applied': bool(market_fusion.get('applied')),
                'alpha': market_fusion.get('alpha'),
                'reason': alpha_diag.get('reason') or market_fusion.get('reason'),
                'regime': alpha_diag.get('regime'),
                'market_probs': _round(market_probs) if market_probs else None,
                'market_favorite_prob': alpha_diag.get('market_favorite_prob'),
            },
            'data_quality': {
                'strength_quality': context.get('strength_quality'),
                'home_advantage_factor': context.get('home_advantage_factor'),
            },
            'final': _round(final),
            'expert': {
                'probs': _round(expert_pred) if expert_pred else None,
                'expert_score': expert_pred.get('expert_score'),
                'factors': expert_pred.get('expert_factors'),
                'signals': expert_signals or None,
            },
            'ensemble': {
                'probs': _round(ensemble_pred) if ensemble_pred else None,
                'stacking_weighted': ensemble_pred.get('stacking_weighted'),
            },
            'per_model_probabilities': per_model,
        }

    @staticmethod
    def normalize_probs(p: Dict[str, float]) -> Dict[str, float]:
        h = float(p.get('home_win') or 0.0)
        d = float(p.get('draw') or 0.0)
        a = float(p.get('away_win') or 0.0)
        total = h + d + a
        if total <= 0:
            return {'home_win': 0.0, 'draw': 0.0, 'away_win': 0.0}
        return {'home_win': h / total, 'draw': d / total, 'away_win': a / total}

    @staticmethod
    def rank_outcomes(final_probabilities: Dict[str, float]) -> List[Tuple[str, float]]:
        ranked = [
            ('主胜', float(final_probabilities.get('home_win') or 0.0)),
            ('平局', float(final_probabilities.get('draw') or 0.0)),
            ('客胜', float(final_probabilities.get('away_win') or 0.0)),
        ]
        ranked.sort(key=lambda item: item[1], reverse=True)
        return ranked

    @staticmethod
    def compute_total_goals_distribution(score_probs: Dict[str, float], max_bucket: int = 7) -> Dict[str, Any]:
        if not isinstance(score_probs, dict) or not score_probs:
            return {'available': False, 'reason': 'no_score_probs'}
        buckets = {str(i): 0.0 for i in range(max_bucket + 1)}
        buckets[f'{max_bucket}+'] = 0.0
        for score, prob in score_probs.items():
            if not isinstance(prob, (int, float)):
                continue
            match = re.match(r'^(\d+)\s*-\s*(\d+)$', str(score).strip())
            if not match:
                continue
            total_goals = int(match.group(1)) + int(match.group(2))
            if total_goals >= max_bucket:
                buckets[f'{max_bucket}+'] += float(prob)
            else:
                buckets[str(total_goals)] += float(prob)

        total_prob = sum(buckets.values())
        if total_prob > 0:
            for key in list(buckets.keys()):
                buckets[key] = buckets[key] / total_prob

        top = sorted(((key, buckets[key]) for key in buckets.keys()), key=lambda item: item[1], reverse=True)[:3]
        return {
            'available': True,
            'buckets': {key: round(float(value), 6) for key, value in buckets.items()},
            'top_totals': [{'total': key, 'prob': round(float(value), 4)} for key, value in top],
            'tail_bucket': f'{max_bucket}+',
        }

    @staticmethod
    def extract_decimal_odds_1x2(current_odds: Optional[Dict[str, Any]]) -> Dict[str, Optional[float]]:
        if not isinstance(current_odds, dict):
            return {'home': None, 'draw': None, 'away': None, 'source': 'none'}

        def pick_final(block_name: str) -> Optional[Dict[str, Any]]:
            block = current_odds.get(block_name)
            if isinstance(block, dict):
                final = block.get('final')
                if isinstance(final, dict):
                    return final
            return None

        def parse(value: Any) -> Optional[float]:
            try:
                if value is None:
                    return None
                numeric = float(str(value).strip())
                return numeric if numeric > 1.01 else None
            except Exception:
                return None

        final = pick_final('胜平负赔率')
        if final:
            return {
                'home': parse(final.get('home') if 'home' in final else final.get('主')),
                'draw': parse(final.get('draw') if 'draw' in final else final.get('平')),
                'away': parse(final.get('away') if 'away' in final else final.get('客')),
                'source': '胜平负赔率.final',
            }

        final = pick_final('欧赔')
        if final:
            return {
                'home': parse(final.get('home') if 'home' in final else final.get('主')),
                'draw': parse(final.get('draw') if 'draw' in final else final.get('平')),
                'away': parse(final.get('away') if 'away' in final else final.get('客')),
                'source': '欧赔.final',
            }

        return {'home': None, 'draw': None, 'away': None, 'source': 'none'}

    @staticmethod
    def kelly_fraction(probability: float, odds: float) -> Optional[float]:
        try:
            probability = float(probability)
            odds = float(odds)
            if odds <= 1.01:
                return None
            b = odds - 1.0
            q = 1.0 - probability
            fraction = (b * probability - q) / b
            return max(0.0, min(1.0, float(fraction)))
        except Exception:
            return None

    def build_kelly_staking(
        self,
        final_probabilities: Dict[str, float],
        current_odds: Optional[Dict[str, Any]],
        predicted_outcome: Optional[str] = None,
        cap_half: float = 0.05,
        cap_quarter: float = 0.03,
    ) -> Dict[str, Any]:
        probabilities = self.normalize_probs(final_probabilities or {})
        odds = self.extract_decimal_odds_1x2(current_odds)
        result: Dict[str, Any] = {
            'available': False,
            'odds_source': odds.get('source'),
            'odds': {'home': odds.get('home'), 'draw': odds.get('draw'), 'away': odds.get('away')},
            'probabilities': probabilities,
            'by_outcome': {},
            'recommended': {},
        }
        if not (odds.get('home') and odds.get('draw') and odds.get('away')):
            result['reason'] = 'missing_odds'
            return result

        by_outcome: Dict[str, Dict[str, Optional[float]]] = {}
        for label, prob_key, odds_key in OUTCOME_LABELS:
            full = self.kelly_fraction(probabilities.get(prob_key, 0.0), odds.get(odds_key) or 0.0)
            if full is None:
                by_outcome[label] = {'full': None, 'half_cap5': None, 'quarter_cap3': None}
                continue
            half = min(float(cap_half), 0.5 * full)
            quarter = min(float(cap_quarter), 0.25 * full)
            by_outcome[label] = {
                'full': round(float(full), 6),
                'half_cap5': round(float(half), 6),
                'quarter_cap3': round(float(quarter), 6),
            }

        result['by_outcome'] = by_outcome
        result['available'] = True
        if predicted_outcome and predicted_outcome in by_outcome:
            slot = by_outcome.get(predicted_outcome) or {}
            candidates = []
            if isinstance(slot.get('half_cap5'), (int, float)):
                candidates.append(('half_cap5', float(slot['half_cap5'])))
            if isinstance(slot.get('quarter_cap3'), (int, float)):
                candidates.append(('quarter_cap3', float(slot['quarter_cap3'])))
            if candidates:
                method, fraction = sorted(candidates, key=lambda item: item[1])[0]
                result['recommended'] = {
                    'outcome': predicted_outcome,
                    'method': method,
                    'fraction': round(float(fraction), 6),
                }
        return result

    @staticmethod
    def apply_market_staking_overlay(
        staking: Dict[str, Any],
        *,
        recommended_market: str = '',
        market_caution: bool = False,
        market_avoid: bool = False,
    ) -> Dict[str, Any]:
        updated = dict(staking) if isinstance(staking, dict) else {}
        kelly = dict(updated.get('kelly') or {}) if isinstance(updated.get('kelly'), dict) else {}
        recommended = dict(updated.get('recommended') or {}) if isinstance(updated.get('recommended'), dict) else {}
        if market_avoid:
            if kelly:
                kelly['available'] = False
                kelly['reason'] = 'market_avoid'
                kelly['recommended'] = {}
                for slot in (kelly.get('by_outcome') or {}).values():
                    if isinstance(slot, dict):
                        slot['half_cap5'] = 0.0 if isinstance(slot.get('half_cap5'), (int, float)) else slot.get('half_cap5')
                        slot['quarter_cap3'] = 0.0 if isinstance(slot.get('quarter_cap3'), (int, float)) else slot.get('quarter_cap3')
                        slot['full'] = 0.0 if isinstance(slot.get('full'), (int, float)) else slot.get('full')
            updated['kelly'] = kelly
            updated['recommended'] = {}
            updated['market_staking_overlay'] = {'applied': True, 'mode': 'avoid'}
            return updated
        if market_caution and recommended and isinstance(recommended.get('fraction'), (int, float)):
            recommended['fraction'] = round(float(recommended['fraction']) * 0.5, 6)
            recommended['market_caution_scaled'] = 0.5
        updated['kelly'] = kelly
        updated['recommended'] = recommended
        updated['market_staking_overlay'] = {
            'applied': bool(market_caution or (recommended_market and recommended_market != '1x2')),
            'mode': 'caution' if market_caution else 'reference_only' if recommended_market and recommended_market != '1x2' else 'none',
        }
        return updated

    @staticmethod
    def _parse_snapshot_ts(raw: Any) -> Optional[datetime]:
        if raw is None:
            return None
        s = str(raw).strip()
        if not s:
            return None
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None

    @staticmethod
    def _snapshot_window_delta(
        parsed: List[Tuple[datetime, Dict[str, Any]]],
        window_hours: float,
    ) -> Optional[Dict[str, Any]]:
        """在 parsed（升序）中取「最新点」与「不晚于 ref-window」的最近旧点做差值。

        若窗口外无点则回退最早点；仍无有效基线返回 None。
        """
        if len(parsed) < 2:
            return None
        ref_t, ref_pt = parsed[-1]
        cutoff = ref_t - timedelta(hours=window_hours)
        baseline: Optional[Tuple[datetime, Dict[str, Any]]] = None
        for entry in parsed[:-1]:
            if entry[0] <= cutoff:
                baseline = entry
        if baseline is None:
            baseline = parsed[0]
            if baseline[0] >= ref_t:
                return None
        base_t, base_pt = baseline

        def _f(v: Any) -> Optional[float]:
            try:
                return float(v) if v is not None else None
            except (TypeError, ValueError):
                return None

        rl, bl = _f(ref_pt.get("line")), _f(base_pt.get("line"))
        ro, bo = _f(ref_pt.get("over")), _f(base_pt.get("over"))
        ru, bu = _f(ref_pt.get("under")), _f(base_pt.get("under"))
        return {
            "window_hours": window_hours,
            "elapsed_hours": round((ref_t - base_t).total_seconds() / 3600.0, 3),
            "line_delta": round(rl - bl, 3) if (rl is not None and bl is not None) else None,
            "over_water_delta": round(ro - bo, 3) if (ro is not None and bo is not None) else None,
            "under_water_delta": round(ru - bu, 3) if (ru is not None and bu is not None) else None,
            "baseline_captured_at": base_pt.get("captured_at"),
            "ref_captured_at": ref_pt.get("captured_at"),
        }

    @staticmethod
    def _derive_live_series(snapshots: Any) -> Optional[Dict[str, Any]]:
        """从 `大小球.snapshots[]` 时序点派生 1h/3h/6h 窗口的 line/水位变化。

        - 仅做诊断字段输出（不改任何概率）。
        - 上游 `okooo_save_snapshot._merge_totals_snapshots` 累积存储时序。
        - 派生窗口便于下游 archive 复盘「暗钱临场变化 vs 结果」的相关性。
        """
        if not isinstance(snapshots, list) or len(snapshots) < 2:
            return None
        parsed: List[Tuple[datetime, Dict[str, Any]]] = []
        for pt in snapshots:
            if not isinstance(pt, dict):
                continue
            t = PredictionPostprocessService._parse_snapshot_ts(pt.get("captured_at"))
            if t is None:
                continue
            parsed.append((t, pt))
        if len(parsed) < 2:
            return None
        parsed.sort(key=lambda x: x[0])
        first_t, _ = parsed[0]
        last_t, _ = parsed[-1]
        return {
            "snapshots_count": len(parsed),
            "span_hours": round((last_t - first_t).total_seconds() / 3600.0, 3),
            "first_captured_at": parsed[0][1].get("captured_at"),
            "last_captured_at": parsed[-1][1].get("captured_at"),
            "last_1h": PredictionPostprocessService._snapshot_window_delta(parsed, 1.0),
            "last_3h": PredictionPostprocessService._snapshot_window_delta(parsed, 3.0),
            "last_6h": PredictionPostprocessService._snapshot_window_delta(parsed, 6.0),
        }

    @staticmethod
    def attach_over_under_context(
        over_under: Dict[str, Any],
        current_odds: Optional[Dict[str, Any]],
        learning_diag: Optional[Dict[str, Any]],
        ou_line_source: str,
        realtime_context_applied: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not isinstance(over_under, dict):
            return over_under
        over_under['line_source'] = ou_line_source
        if isinstance(learning_diag, dict) and learning_diag.get('applied'):
            over_under['league_learning'] = {
                'sample_size': learning_diag.get('sample_size'),
                'signals': learning_diag.get('signals', []),
                'recent_avg_goals': learning_diag.get('recent_avg_goals'),
                'over25_rate': learning_diag.get('over25_rate'),
                'over35_rate': learning_diag.get('over35_rate'),
                'btts_rate': learning_diag.get('btts_rate'),
                'clean_sheet_rate': learning_diag.get('clean_sheet_rate'),
            }
        try:
            market_ou = None
            if isinstance(current_odds, dict):
                block = current_odds.get('大小球')
                if isinstance(block, dict):
                    final = block.get('final') if isinstance(block.get('final'), dict) else {}
                    initial = block.get('initial') if isinstance(block.get('initial'), dict) else {}
                    market_ou = {'final': final or {}, 'initial': initial or {}}
                    if isinstance(block.get('consensus'), dict):
                        market_ou['consensus'] = block.get('consensus') or {}
                    if isinstance(block.get('companies'), list):
                        market_ou['companies'] = block.get('companies') or []
                    if block.get('company_mode'):
                        market_ou['company_mode'] = block.get('company_mode')
                    if isinstance(block.get('snapshots'), list):
                        market_ou['snapshots'] = block.get('snapshots') or []
            if market_ou:
                over_under['market'] = market_ou
                live_series = PredictionPostprocessService._derive_live_series(
                    market_ou.get('snapshots')
                )
                if live_series:
                    over_under['live_series'] = live_series
                if isinstance(realtime_context_applied, dict):
                    realtime_context_applied['ou_market'] = market_ou
                    if live_series:
                        realtime_context_applied['ou_live_series'] = live_series
        except Exception:
            pass
        return over_under

    def apply_review_over_under_adjustment(
        self,
        *,
        over_under: Dict[str, Any],
        league_code: Optional[str],
        review_learning: Optional[Dict[str, Any]],
        match_intelligence: Optional[Dict[str, Any]] = None,
        suppress_over_shift: bool = False,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        return self.review_bias.apply_review_over_under_adjustment(
            over_under=over_under,
            league_code=league_code,
            review_learning=review_learning,
            match_intelligence=match_intelligence,
            suppress_over_shift=suppress_over_shift,
        )

    @staticmethod
    def build_retrieved_memory_explanation(retrieved_memory: Optional[Dict[str, Any]]) -> str:
        memory = retrieved_memory if isinstance(retrieved_memory, dict) else {}
        summary = memory.get('summary') if isinstance(memory.get('summary'), dict) else {}
        similar_cases = memory.get('similar_cases') if isinstance(memory.get('similar_cases'), list) else []
        market_cases = memory.get('market_cases') if isinstance(memory.get('market_cases'), list) else []
        upset_cases = memory.get('upset_cases') if isinstance(memory.get('upset_cases'), list) else []
        if not similar_cases and not market_cases and not upset_cases:
            return 'RAG记忆暂未召回足够高质量样本，当前结论主要依赖模型推理、实时盘口与球队上下文。'

        def normalize_risk_label(text: str) -> str:
            risk = str(text or '').strip()
            if not risk:
                return ''
            if risk.startswith('控球倾向 '):
                return '控球倾向差异'
            if risk.startswith('资金流向代理偏'):
                return '资金流向偏移'
            if risk.startswith('三盘口整体偏'):
                return '三盘口共振'
            if risk.startswith('三盘口画像:'):
                return '三盘口画像共振'
            if '平局凯利偏低' in risk:
                return '平局凯利偏低'
            if '诱盘风险' in risk:
                return '诱盘风险'
            if '历史同向反打' in risk:
                return '历史同向反打'
            if '历史超级冷门' in risk:
                return '历史超级冷门'
            if '伤病严重' in risk:
                return '伤病风险'
            if '深让>=' in risk or risk.startswith('深让'):
                return '深盘风险'
            return risk

        def summarize_upset_risks(items: List[Dict[str, Any]]) -> List[str]:
            counts: Dict[str, int] = {}
            order: List[str] = []
            for item in items:
                for raw in item.get('risk_points') or []:
                    label = normalize_risk_label(str(raw or ''))
                    if not label:
                        continue
                    counts[label] = counts.get(label, 0) + 1
                    if label not in order:
                        order.append(label)
            return sorted(order, key=lambda key: (-counts.get(key, 0), order.index(key)))[:2]

        fragments: List[str] = []
        completed_count = summary.get('completed_similar_case_count')
        direction_priority = summary.get('direction_priority') if isinstance(summary.get('direction_priority'), dict) else {}
        ou_priority = summary.get('ou_priority') if isinstance(summary.get('ou_priority'), dict) else {}
        direction_ou_priority = summary.get('direction_ou_priority') if isinstance(summary.get('direction_ou_priority'), dict) else {}
        live_market_followup = summary.get('live_market_followup') if isinstance(summary.get('live_market_followup'), dict) else {}
        predicted_outcome = str(direction_priority.get('predicted_outcome') or '').strip()
        current_ou_direction = str(ou_priority.get('current_ou_direction') or '').strip()
        direction_case_count = direction_priority.get('matched_case_count')
        direction_ou_case_count = direction_ou_priority.get('matched_case_count')
        preferred_scores = [str(item) for item in (direction_ou_priority.get('preferred_scores') or []) if str(item).strip()]
        if predicted_outcome:
            fragment = f"历史复盘先按{predicted_outcome}方向匹配"
            if isinstance(direction_case_count, int):
                fragment += f"{direction_case_count}场"
            if current_ou_direction:
                fragment += f"，再按{current_ou_direction}方向筛选"
                if isinstance(direction_ou_case_count, int):
                    fragment += f"{direction_ou_case_count}场"
            if preferred_scores:
                fragment += f"，对应高频比分为{'/'.join(preferred_scores[:3])}"
            fragments.append(fragment)
        if live_market_followup.get('applied'):
            eligible_count = int(live_market_followup.get('eligible_count') or 0)
            recommended_action = str(live_market_followup.get('recommended_action') or '').strip()
            advice = str(live_market_followup.get('advice') or '').strip()
            fragment = f"临场赔率轨迹门槛命中{eligible_count}场"
            if recommended_action:
                fragment += f"，操作建议为{recommended_action}"
            if advice:
                fragment += f"，{advice}"
            fragments.append(fragment)
        if similar_cases:
            fragment = f"RAG召回{len(similar_cases)}场相似比赛"
            if isinstance(completed_count, int) and completed_count > 0:
                rates = []
                for label, key in (('主胜', 'home_win_rate'), ('平局', 'draw_rate'), ('客胜', 'away_win_rate')):
                    value = summary.get(key)
                    if isinstance(value, (int, float)):
                        rates.append(f"{label}{float(value):.0%}")
                if rates:
                    fragment += f"，其中已完赛{completed_count}场，结果分布为{'/'.join(rates)}"
            fragments.append(fragment)
        if market_cases:
            avg_total = summary.get('avg_market_total_goals')
            fragment = f"盘口相似案例{len(market_cases)}场"
            if isinstance(avg_total, (int, float)):
                fragment += f"，历史平均总进球约{float(avg_total):.2f}"
            top_market = market_cases[0]
            if top_market.get('actual_score'):
                fragment += f"，最相近盘口样本赛果为{top_market.get('actual_result') or ''} {top_market.get('actual_score')}".strip()
            fragments.append(fragment)
        if upset_cases:
            fragment = f"爆冷风险参考{len(upset_cases)}场"
            risk_bits = summarize_upset_risks(upset_cases)
            if risk_bits:
                fragment += f"，高频风险包括{'、'.join(risk_bits[:2])}"
            fragments.append(fragment)
        return '；'.join(fragments) + '。'

    def normalize_ou_market_prices(self, prices: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        source = prices if isinstance(prices, dict) else {}
        over_raw = self._safe_float(source.get('over'))
        under_raw = self._safe_float(source.get('under'))
        if over_raw is None or under_raw is None:
            return {'available': False, 'reason': 'missing_prices'}
        if over_raw <= 0 or under_raw <= 0:
            return {'available': False, 'reason': 'invalid_prices'}
        if max(over_raw, under_raw) <= 1.2:
            fmt = 'hong_kong'
            over_decimal = round(over_raw + 1.0, 6)
            under_decimal = round(under_raw + 1.0, 6)
        else:
            fmt = 'decimal'
            over_decimal = round(over_raw, 6)
            under_decimal = round(under_raw, 6)
        implied_over = 1.0 / over_decimal if over_decimal > 1.01 else 0.0
        implied_under = 1.0 / under_decimal if under_decimal > 1.01 else 0.0
        total = implied_over + implied_under
        return {
            'available': total > 0,
            'format': fmt,
            'over_raw': over_raw,
            'under_raw': under_raw,
            'over_decimal': over_decimal,
            'under_decimal': under_decimal,
            'over_prob': round(implied_over / total, 6) if total > 0 else None,
            'under_prob': round(implied_under / total, 6) if total > 0 else None,
        }

    def classify_water_tier(self, decimal_odds: Optional[float]) -> Dict[str, Any]:
        """按香港水位口径分档：港水 = 小数赔率 − 1。
        0.85 以下=低水(底水)、0.86–0.95=中水、0.96 以上=高水。
        """
        if not isinstance(decimal_odds, (int, float)) or decimal_odds <= 1.0:
            return {'available': False, 'tier': None, 'hk_water': None}
        hk = round(float(decimal_odds) - 1.0, 4)
        if hk <= 0.85:
            tier = 'low'
        elif hk <= 0.95:
            tier = 'mid'
        else:
            tier = 'high'
        return {'available': True, 'tier': tier, 'hk_water': hk}

    def extract_over_under_market_signal(self, current_odds: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        totals = current_odds.get('大小球') if isinstance(current_odds, dict) and isinstance(current_odds.get('大小球'), dict) else {}
        initial = totals.get('initial') if isinstance(totals.get('initial'), dict) else {}
        final = totals.get('final') if isinstance(totals.get('final'), dict) else {}
        initial_line = self._safe_float(initial.get('line'))
        final_line = self._safe_float(final.get('line'))
        initial_prices = self.normalize_ou_market_prices(initial)
        final_prices = self.normalize_ou_market_prices(final)
        if initial_line is None or final_line is None or not initial_prices.get('available') or not final_prices.get('available'):
            return {'available': False, 'reason': 'missing_ou_market'}
        bias_initial = float(initial_prices.get('over_prob') or 0.0) - float(initial_prices.get('under_prob') or 0.0)
        bias_final = float(final_prices.get('over_prob') or 0.0) - float(final_prices.get('under_prob') or 0.0)
        line_delta = final_line - initial_line
        bias_delta = bias_final - bias_initial
        signals: List[str] = []
        if line_delta >= 0.24:
            signals.append('ou_line_up')
        elif line_delta <= -0.24:
            signals.append('ou_line_down')
        over_raw_initial = self._safe_float(initial.get('over'))
        over_raw_final = self._safe_float(final.get('over'))
        under_raw_initial = self._safe_float(initial.get('under'))
        under_raw_final = self._safe_float(final.get('under'))
        if over_raw_initial is not None and over_raw_final is not None and over_raw_final + 1e-9 < over_raw_initial:
            signals.append('over_water_drop')
        if under_raw_initial is not None and under_raw_final is not None and under_raw_final + 1e-9 < under_raw_initial:
            signals.append('under_water_drop')
        goal_pressure = 'balanced'
        if bias_final >= 0.03:
            goal_pressure = 'over'
        elif bias_final <= -0.03:
            goal_pressure = 'under'
        direction = 1.0 if goal_pressure == 'over' else -1.0 if goal_pressure == 'under' else 0.0
        pace_shift = direction * (abs(line_delta) * 0.12 + abs(bias_delta) * 0.36 + abs(bias_final) * 0.10)
        # 欧赔终盘强弱差：用于大小球结构修正（强队大胜倾向走大、势均才偏小）。
        # fav_prob = 去水归一后强侧（主/客取高者）获胜隐含概率；mismatch = 主客胜率差。
        fav_prob = None
        mismatch = 0.0
        euro = current_odds.get('欧赔') if isinstance(current_odds, dict) else None
        euro_final = euro.get('final') if isinstance(euro, dict) and isinstance(euro.get('final'), dict) else {}
        euro_home = self._safe_float(euro_final.get('home'))
        euro_draw = self._safe_float(euro_final.get('draw'))
        euro_away = self._safe_float(euro_final.get('away'))
        if (
            euro_home and euro_draw and euro_away
            and euro_home > 1.01 and euro_draw > 1.01 and euro_away > 1.01
        ):
            inv_sum = 1.0 / euro_home + 1.0 / euro_draw + 1.0 / euro_away
            if inv_sum > 0:
                prob_home = (1.0 / euro_home) / inv_sum
                prob_away = (1.0 / euro_away) / inv_sum
                fav_prob = max(prob_home, prob_away)
                mismatch = abs(prob_home - prob_away)
        # 盘水背离：降盘却把大球水位压低（暗钱买大），或升盘却把小球水位压低。
        # 明面盘口与暗钱方向相反 → 视为诱导信号，给被加注一侧额外加成。
        # 加成强度按香港水位档位缩放：底水(低水)最强、中水折半、高水基本忽略。
        tier_weight = {'low': 1.0, 'mid': 0.65, 'high': 0.25}
        over_water_tier = self.classify_water_tier(final_prices.get('over_decimal'))
        under_water_tier = self.classify_water_tier(final_prices.get('under_decimal'))
        ou_line_water_divergence = None
        if 'ou_line_down' in signals and 'over_water_drop' in signals and goal_pressure == 'over':
            weight = tier_weight.get(over_water_tier.get('tier'), 0.5)
            boost = min(0.14, abs(line_delta) * 0.14 + abs(bias_delta) * 0.28) * weight
            pace_shift += boost
            signals.append('ou_line_down_over_backed_divergence')
            ou_line_water_divergence = {
                'side': 'over', 'boost': round(boost, 6),
                'water_tier': over_water_tier.get('tier'), 'hk_water': over_water_tier.get('hk_water'),
            }
        elif 'ou_line_up' in signals and 'under_water_drop' in signals and goal_pressure == 'under':
            weight = tier_weight.get(under_water_tier.get('tier'), 0.5)
            boost = min(0.14, abs(line_delta) * 0.14 + abs(bias_delta) * 0.28) * weight
            pace_shift -= boost
            signals.append('ou_line_up_under_backed_divergence')
            ou_line_water_divergence = {
                'side': 'under', 'boost': round(boost, 6),
                'water_tier': under_water_tier.get('tier'), 'hk_water': under_water_tier.get('hk_water'),
            }
        # 临场压盘诱多识别：赛前格局被压（降盘）但大球静态处在中低水位，
        # 庄家压低大小球盘面、却不肯为大球开出高赔付（中低水=不鼓励买大），
        # 是典型「压盘诱小、暗里防大」的操盘手法 → 给 over 侧加成，把比分推向大格局。
        # 与上面的「背离加成」互斥（背离要求水位还在下降；此处只看静态中低水）。
        ou_line_down_low_water_trap = None
        if (
            'ou_line_down' in signals
            and ou_line_water_divergence is None
            and over_water_tier.get('available')
            and over_water_tier.get('tier') in ('low', 'mid')
            and goal_pressure != 'under'
        ):
            weight = tier_weight.get(over_water_tier.get('tier'), 0.5)
            boost = min(0.10, abs(line_delta) * 0.12 + max(0.0, bias_delta) * 0.18 + 0.03) * weight
            if boost > 1e-6:
                pace_shift += boost
                signals.append('ou_line_down_low_water_over_trap')
                ou_line_down_low_water_trap = {
                    'side': 'over', 'boost': round(boost, 6),
                    'water_tier': over_water_tier.get('tier'), 'hk_water': over_water_tier.get('hk_water'),
                }
        # 弱加成：盘口未移动（无升降盘），但单侧水位下降=暗钱进场。
        # 强度低于背离加成（封顶 0.05），且按水位档位缩放——只有底水才算真买。
        ou_flat_water_nudge = None
        line_static = ('ou_line_down' not in signals) and ('ou_line_up' not in signals)
        if line_static and ou_line_water_divergence is None:
            if 'over_water_drop' in signals and 'under_water_drop' not in signals:
                over_drop = abs((over_raw_initial or 0.0) - (over_raw_final or 0.0))
                weight = tier_weight.get(over_water_tier.get('tier'), 0.5)
                boost = min(0.05, over_drop * 0.45) * weight
                if boost > 1e-6:
                    pace_shift += boost
                    signals.append('ou_flat_line_over_backed_weak')
                    ou_flat_water_nudge = {
                        'side': 'over', 'boost': round(boost, 6),
                        'water_tier': over_water_tier.get('tier'), 'hk_water': over_water_tier.get('hk_water'),
                    }
            elif 'under_water_drop' in signals and 'over_water_drop' not in signals:
                under_drop = abs((under_raw_initial or 0.0) - (under_raw_final or 0.0))
                weight = tier_weight.get(under_water_tier.get('tier'), 0.5)
                boost = min(0.05, under_drop * 0.45) * weight
                if boost > 1e-6:
                    pace_shift -= boost
                    signals.append('ou_flat_line_under_backed_weak')
                    ou_flat_water_nudge = {
                        'side': 'under', 'boost': round(boost, 6),
                        'water_tier': under_water_tier.get('tier'), 'hk_water': under_water_tier.get('hk_water'),
                    }
        # 修正1（实力悬殊→推大）：复盘 6-19 三场强弱分明的对决（瑞士4-1、加拿大6-0）模型却判小球。
        # 当强侧获胜隐含概率显著高（fav_prob ≥ 0.60）、盘线不高（≤2.75）、且大小球盘口本身中性，
        # 给 over 侧正向 pace_shift：强队进攻碾压倾向打出超盘线的总进球。
        # 关键约束：仅在 goal_pressure == 'balanced'（市场无大小球倾向）时触发。
        # 若市场已显式压小球（goal_pressure == 'under'，如 2.75 线的葡萄牙vs刚果 bias≈-0.05），
        # 不能用「强弱差」盲目推大去对抗市场的小球定价——那会抹掉正确的小球边际、并挡住修正3。
        mismatch_over_push = None
        if (
            fav_prob is not None
            and fav_prob >= 0.60
            and final_line <= 2.75
            and goal_pressure == 'balanced'
            and ou_line_water_divergence is None
        ):
            boost = min(0.045, (fav_prob - 0.60) * 0.30 + 0.012)
            if boost > 1e-6:
                pace_shift += boost
                signals.append('ou_strength_mismatch_over_push')
                mismatch_over_push = {
                    'side': 'over', 'boost': round(boost, 6),
                    'fav_prob': round(fav_prob, 4),
                }
        balanced_high_line_over_nudge = False
        if (
            goal_pressure == 'balanced'
            and final_line >= 3.25
            and bias_final >= 0.012
            and bias_delta >= -0.015
            and ('over_water_drop' in signals or line_delta >= 0.0)
        ):
            pace_shift = max(
                0.008,
                min(
                    0.016,
                    max(0.0, line_delta) * 0.06 + max(0.0, bias_delta) * 0.22 + max(0.0, bias_final) * 0.14,
                ),
            )
            balanced_high_line_over_nudge = True
            signals.append('ou_high_line_balanced_over_nudge')
        # 修正3（静态水位分层→推小）：6-19 墨西哥vs韩国复盘——盘口未动、小球侧终盘 1.85(港水0.85=底水)、
        # 大球侧 1.95(中水)，钱明显压小球，但 bias_final=-0.026 落在 balanced 带、又超出低线偏小规则的
        # |bias|≤0.02 闸门 → 全部规则失灵，base λ 误判「大58%」。补一条「静态水位档位不对称」识别：
        # 低线(≤2.75) + 小球侧底水 + 大球侧非底水 + 非统治级强队(fav_prob<0.60) + 无任何买大信号 → 推小。
        under_low_water_nudge = None
        under_tier = under_water_tier.get('tier')
        over_tier = over_water_tier.get('tier')
        if (
            goal_pressure != 'over'
            and not balanced_high_line_over_nudge
            and mismatch_over_push is None
            and (fav_prob is None or fav_prob < 0.60)
            and final_line <= 2.75
            and under_water_tier.get('available')
            and under_tier == 'low'
            and over_tier in ('mid', 'high')
            and 'over_water_drop' not in signals
            and ou_line_water_divergence is None
            and ou_line_down_low_water_trap is None
            and line_delta <= 0.0
        ):
            under_hk = under_water_tier.get('hk_water') or 0.85
            over_hk = over_water_tier.get('hk_water') or 0.95
            water_gap = max(0.0, float(over_hk) - float(under_hk))
            boost = min(0.024, water_gap * 0.15 + 0.012)
            if boost > 1e-6:
                pace_shift -= boost
                signals.append('ou_low_line_under_low_water')
                under_low_water_nudge = {
                    'side': 'under', 'boost': round(boost, 6),
                    'under_hk': round(float(under_hk), 4), 'over_hk': round(float(over_hk), 4),
                }
        # 复盘特征（24场）：低盘线（小组赛常见 2.0–2.5）+ 中性水位（大小赔率几乎对开，
        # 庄家无倾向）+ 盘口未升、无暗钱买大信号 → 实际几乎一边倒走小（3/3）。
        # 与上面的「高线均势诱大」对称：低线均势更应偏小。仅在无任何 over 加成时生效，
        # 给一个小幅负 pace_shift 把比分往小格局收。
        # 修正2（势均护栏）：6-19 复盘发现强弱悬殊的大胜场（如瑞士/加拿大）会被误判小球，
        # 故仅在双方实力接近（mismatch ≤ 0.15）且修正1未推大时才允许偏小。
        balanced_low_line_under_nudge = False
        if (
            goal_pressure == 'balanced'
            and not balanced_high_line_over_nudge
            and under_low_water_nudge is None
            and mismatch_over_push is None
            and mismatch <= 0.15
            and final_line <= 2.5
            and abs(bias_final) <= 0.02
            and line_delta <= 0.0
            and 'over_water_drop' not in signals
            and ou_line_water_divergence is None
            and ou_line_down_low_water_trap is None
            and ou_flat_water_nudge is None
        ):
            pace_shift = min(
                -0.008,
                -(0.008 + abs(min(0.0, line_delta)) * 0.06),
            )
            pace_shift = max(pace_shift, -0.016)
            balanced_low_line_under_nudge = True
            signals.append('ou_low_line_balanced_under_nudge')
        return {
            'available': True,
            'goal_pressure': goal_pressure,
            'signals': signals,
            'initial_line': initial_line,
            'final_line': final_line,
            'line_delta': round(line_delta, 4),
            'bias_initial': round(bias_initial, 6),
            'bias_final': round(bias_final, 6),
            'bias_delta': round(bias_delta, 6),
            'pace_shift': round(pace_shift, 6),
            'balanced_high_line_over_nudge': balanced_high_line_over_nudge,
            'balanced_low_line_under_nudge': balanced_low_line_under_nudge,
            'under_low_water_nudge': under_low_water_nudge,
            'mismatch_over_push': mismatch_over_push,
            'fav_prob': round(fav_prob, 6) if fav_prob is not None else None,
            'strength_mismatch': round(mismatch, 6),
            'ou_line_water_divergence': ou_line_water_divergence,
            'ou_line_down_low_water_trap': ou_line_down_low_water_trap,
            'ou_flat_water_nudge': ou_flat_water_nudge,
            'over_water_tier': over_water_tier.get('tier'),
            'under_water_tier': under_water_tier.get('tier'),
            'initial_price_format': initial_prices.get('format'),
            'final_price_format': final_prices.get('format'),
            'initial_prices': initial_prices,
            'final_prices': final_prices,
        }

    def build_three_layer_runtime_context(
        self,
        *,
        predicted_outcome_label: str,
        strength_diff: Any,
        current_odds: Optional[Dict[str, Any]],
        review_learning: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        _ = review_learning
        winner_map = {'主胜': 'home', '平局': 'draw', '客胜': 'away'}
        predicted_winner = winner_map.get(str(predicted_outcome_label or '').strip(), '')
        asian = current_odds.get('亚值') if isinstance(current_odds, dict) and isinstance(current_odds.get('亚值'), dict) else {}
        asian_final = asian.get('final') if isinstance(asian.get('final'), dict) else {}
        asian_line = (
            asian_final.get('handicap_value')
            if 'handicap_value' in asian_final
            else asian_final.get('handicap')
            if 'handicap' in asian_final
            else asian_final.get('盘口值')
        )
        handicap_depth_bucket = classify_handicap_depth_bucket(asian_line)
        handicap_line_bucket = normalize_handicap_quarter_bucket(asian_line)
        strength_value = self._safe_float(strength_diff)
        strength_gap_bucket = (
            PredictionReviewLearningService._classify_strength_gap_bucket(strength_value)
            if strength_value is not None
            else 'unknown'
        )
        euro = current_odds.get('欧赔') if isinstance(current_odds, dict) and isinstance(current_odds.get('欧赔'), dict) else {}
        euro_final = euro.get('final') if isinstance(euro.get('final'), dict) else {}
        euro_home = self._safe_float(euro_final.get('home') if 'home' in euro_final else euro_final.get('主'))
        euro_draw = self._safe_float(euro_final.get('draw') if 'draw' in euro_final else euro_final.get('平'))
        euro_away = self._safe_float(euro_final.get('away') if 'away' in euro_final else euro_final.get('客'))
        euro_support_bucket = PredictionReviewLearningService._classify_euro_support_bucket(
            predicted_winner=predicted_winner,
            euro_home=euro_home,
            euro_draw=euro_draw,
            euro_away=euro_away,
        ) if predicted_winner else 'unknown'
        if predicted_winner in {'home', 'away'} and euro_home and euro_draw and euro_away and euro_support_bucket == 'support':
            implied_home = 1.0 / euro_home
            implied_draw = 1.0 / euro_draw
            implied_away = 1.0 / euro_away
            implied_total = implied_home + implied_draw + implied_away
            if implied_total > 0:
                implied_home /= implied_total
                implied_draw /= implied_total
                implied_away /= implied_total
                predicted_prob = implied_home if predicted_winner == 'home' else implied_away
                if predicted_prob - implied_draw <= 0.07:
                    euro_support_bucket = 'draw_guarded'
        scenario_name = ''
        if predicted_winner == 'home' and handicap_depth_bucket in {'level_ball', 'level_shallow'} and strength_value is not None and strength_value >= 18:
            scenario_name = 'strong_home_shallow_line'
        elif predicted_winner == 'away' and handicap_depth_bucket in {'level_ball', 'level_shallow'}:
            if strength_value is not None and strength_value <= -12:
                scenario_name = 'away_shallow_market_doubt'
        elif predicted_winner in {'home', 'away'} and handicap_depth_bucket in {'level_ball', 'level_shallow'}:
            if strength_value is not None and abs(strength_value) <= 8 and euro_support_bucket in {'draw_guarded', 'draw_live', 'draw_soft'}:
                scenario_name = 'balanced_draw_guard'
        elif predicted_winner == 'draw' and handicap_depth_bucket in {'level_ball', 'level_shallow'}:
            if strength_value is not None and abs(strength_value) <= 8:
                scenario_name = 'balanced_draw_guard'
        return {
            'predicted_winner': predicted_winner,
            'predicted_outcome_label': predicted_outcome_label,
            'handicap_depth_bucket': handicap_depth_bucket,
            'handicap_line_bucket': handicap_line_bucket,
            'strength_gap_bucket': strength_gap_bucket,
            'euro_support_bucket': euro_support_bucket,
            'scenario_name': scenario_name,
            'asian_line': self._safe_float(asian_line),
            'strength_diff': strength_value,
            'stratified_key': f'{predicted_winner}:{handicap_depth_bucket}' if predicted_winner else '',
            'three_layer_key': f'{predicted_winner}:{handicap_depth_bucket}:{euro_support_bucket}' if predicted_winner else '',
        }

    @staticmethod
    def _outcome_shift_value(block: Optional[Dict[str, Any]], key: str) -> float:
        if not isinstance(block, dict):
            return 0.0
        try:
            return max(0.0, float(block.get(key) or 0.0))
        except Exception:
            return 0.0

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
        matched_stratified = stratified_review.get(context.get('stratified_key')) if isinstance(stratified_review.get(context.get('stratified_key')), dict) else {}
        matched_three_layer = three_layer_review.get(context.get('three_layer_key')) if isinstance(three_layer_review.get(context.get('three_layer_key')), dict) else {}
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
        model_draw_attribution = match_intelligence.get('model_draw_attribution') if isinstance(match_intelligence, dict) and isinstance(match_intelligence.get('model_draw_attribution'), dict) else {}
        near_tie_trim_cfg = narrow_away_cfg.get('near_tie_draw_trim') if isinstance(narrow_away_cfg.get('near_tie_draw_trim'), dict) else {}
        ou_market_signal = self.extract_over_under_market_signal(current_odds) if isinstance(current_odds, dict) else {'available': False}
        ou_signal_names = {
            str(item).strip()
            for item in (ou_market_signal.get('signals') or [])
            if str(item).strip()
        }
        goal_pressure = str(ou_market_signal.get('goal_pressure') or '').strip()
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
        la_liga_low_tempo_draw_retention = bool(
            league_code == 'la_liga'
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
        la_liga_medium_home_draw_retention = bool(
            league_code == 'la_liga'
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
        la_liga_draw_to_side_relief = bool(
            top_key == 'draw'
            and league_code == 'la_liga'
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
        if la_liga_draw_to_side_relief:
            favored_draw_side = 'home_win' if (home_price is not None and away_price is not None and home_price <= away_price) else 'away_win'
            relief_shift = float(policy.get('draw_to_side_relief_shift') or 0.024)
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
        skip_tie_force = bool(plan.get('suppress_tie_force')) if league_code == 'premier_league' else False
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
            'motivation_risk': {
                'available': bool(isinstance(motivation_risk, dict) and motivation_risk.get('available')),
                'supports_upset': bool(isinstance(motivation_risk, dict) and motivation_risk.get('supports_upset')),
                'pressure_side': str(motivation_risk.get('pressure_side') or '') if isinstance(motivation_risk, dict) else '',
                'favored_side': str(motivation_risk.get('favored_side') or '') if isinstance(motivation_risk, dict) else '',
                'score': float(motivation_risk.get('score') or 0.0) if isinstance(motivation_risk, dict) else 0.0,
            },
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

        yz_block = (odds_payload or {}).get('亚值') or {}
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

    def apply_three_layer_total_goals_adjustment(
        self,
        total_goals: Dict[str, Any],
        *,
        league_code: Optional[str] = None,
        predicted_outcome_label: str,
        strength_diff: Any,
        current_odds: Optional[Dict[str, Any]],
        review_learning: Optional[Dict[str, Any]],
        total_lambda: float,
        over_under: Optional[Dict[str, Any]] = None,
        match_intelligence: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        if not isinstance(total_goals, dict) or not total_goals.get('available'):
            return total_goals, {'applied': False, 'reason': 'unavailable_total_goals'}
        buckets = {
            str(key): float(value or 0.0)
            for key, value in (total_goals.get('buckets') or {}).items()
        }
        context = self.build_three_layer_runtime_context(
            predicted_outcome_label=predicted_outcome_label,
            strength_diff=strength_diff,
            current_odds=current_odds,
            review_learning=review_learning,
        )
        signals: List[str] = []
        if predicted_outcome_label == '平局' and context.get('scenario_name') == 'balanced_draw_guard' and float(total_lambda or 0.0) <= 2.4:
            take = min(0.02, buckets.get('4', 0.0) * 0.18)
            buckets['4'] = max(0.0, buckets.get('4', 0.0) - take)
            buckets['1'] = buckets.get('1', 0.0) + take * 0.7
            buckets['2'] = buckets.get('2', 0.0) + take * 0.3
            signals.append('total-goals-three-layer-draw_market_balance')
        adjusted_payload = dict(total_goals)
        adjusted_payload['buckets'] = {key: float(value) for key, value in buckets.items()}
        adjusted_payload['top_totals'] = total_goals.get('top_totals') or []
        adjusted_payload, review_bias_diag = self.review_bias.apply_review_total_goals_adjustment(
            total_goals=adjusted_payload,
            league_code=league_code,
            review_learning=review_learning,
            over_under=over_under,
            match_intelligence=match_intelligence,
        )
        if isinstance(review_bias_diag, dict) and review_bias_diag.get('applied'):
            buckets = {
                str(key): float(value or 0.0)
                for key, value in (adjusted_payload.get('buckets') or {}).items()
            }
            signals.extend(review_bias_diag.get('signals') or [])
        total = sum(buckets.values())
        if total > 0:
            for key in list(buckets.keys()):
                buckets[key] = buckets[key] / total
        top_totals = sorted(((key, value) for key, value in buckets.items()), key=lambda item: item[1], reverse=True)[:3]
        adjusted = dict(total_goals)
        adjusted['buckets'] = {key: round(float(value), 6) for key, value in buckets.items()}
        adjusted['top_totals'] = [{'total': key, 'prob': round(float(value), 4)} for key, value in top_totals]
        diag = {
            'applied': bool(signals),
            'signals': signals,
            'scenario_name': context.get('scenario_name'),
            'review_bias': review_bias_diag,
        }
        return adjusted, diag

    @staticmethod
    def build_market_change_narrative(
        current_odds: Optional[Dict[str, Any]],
        realtime: Optional[Dict[str, Any]],
        top_scores: Optional[List[Tuple[str, float]]] = None,
    ) -> str:
        """把盘口数据变化（初盘→终盘、市场可信度、市场权重）解读成一句简短中文。

        素材取自实时盘口快照与 run() 已生成的诊断（market_alpha / odds_anomaly），
        以及最可能比分概率（top_scores），不做任何新建模，只做面向用户的口语化归纳。
        """
        odds = current_odds if isinstance(current_odds, dict) else {}
        ctx = realtime.get('context_applied', {}) if isinstance(realtime, dict) else {}

        def _f(v):
            try:
                return float(v)
            except (TypeError, ValueError):
                return None

        parts: List[str] = []

        # 欧赔初盘→终盘方向：主胜赔率走低=主队被看高，走高=主队被看低
        euro = odds.get('欧赔') if isinstance(odds.get('欧赔'), dict) else {}
        ei = euro.get('initial') if isinstance(euro.get('initial'), dict) else {}
        ef = euro.get('final') if isinstance(euro.get('final'), dict) else {}
        hi, hf = _f(ei.get('home')), _f(ef.get('home'))
        ai, af = _f(ei.get('away')), _f(ef.get('away'))
        if hi and hf and ai and af:
            dh, da = hf - hi, af - ai
            thr = 0.03
            if dh <= -thr and da >= thr:
                parts.append('欧赔向主队收紧（主降客升），市场临场更看好主队')
            elif dh >= thr and da <= -thr:
                parts.append('欧赔向客队收紧（客降主升），市场临场更看好客队')
            elif abs(dh) < thr and abs(da) < thr:
                parts.append('欧赔初终盘基本不动，市场维持原判')
            elif dh <= -thr:
                parts.append('主胜赔率走低，资金略偏主队')
            elif da <= -thr:
                parts.append('客胜赔率走低，资金略偏客队')

        # 亚盘让球深浅变化
        asian = odds.get('亚盘') if isinstance(odds.get('亚盘'), dict) else (odds.get('亚值') if isinstance(odds.get('亚值'), dict) else {})
        ti = asian.get('initial') if isinstance(asian.get('initial'), dict) else {}
        tf = asian.get('final') if isinstance(asian.get('final'), dict) else {}
        hcp_i = ti.get('handicap_text') or ti.get('盘口')
        hcp_f = tf.get('handicap_text') or tf.get('盘口')
        if hcp_i and hcp_f and str(hcp_i).strip() != str(hcp_f).strip():
            parts.append(f'亚盘由 {str(hcp_i).strip()} 变为 {str(hcp_f).strip()}')

        # 大小球盘口升降
        totals = odds.get('大小球') if isinstance(odds.get('大小球'), dict) else {}
        li = _f((totals.get('initial') or {}).get('line'))
        lf = _f((totals.get('final') or {}).get('line'))
        if li is not None and lf is not None and abs(lf - li) >= 0.05:
            parts.append(f'总进球盘口由 {li:g} {"升" if lf > li else "降"}到 {lf:g}')

        # 市场可信度（诱盘 vs 真实调整）
        anomaly = ((ctx.get('lambda_calibration') or {}).get('odds_anomaly') or {}) if isinstance(ctx.get('lambda_calibration'), dict) else {}
        level = anomaly.get('level')
        if level in ('medium', 'high'):
            reason = (anomaly.get('reasons') or [None])[0]
            tail = f'（{reason}）' if reason else ''
            parts.append(f'盘口异常信号偏强{tail}，对市场降权防诱盘')
        elif level == 'low':
            parts.append('盘口存在轻微背离，整体仍可信')
        elif level == 'none' and anomaly.get('available'):
            parts.append('多公司报价一致，盘口可信度高')

        # 庄家操盘交叉手法判别（盘×球×欧赔×凯利）的警示标签
        operation = ctx.get('market_operation_pattern') if isinstance(ctx.get('market_operation_pattern'), dict) else {}
        if operation.get('available'):
            labels = operation.get('warning_labels') if isinstance(operation.get('warning_labels'), list) else []
            verdict = operation.get('verdict')
            pattern_cn = operation.get('pattern_cn') or ''
            verdict_cn = {'deceptive': '诱导', 'genuine': '真实', 'neutral': '中性'}.get(verdict, '')
            if labels:
                head = f'[{pattern_cn}·{verdict_cn}] ' if (pattern_cn or verdict_cn) else ''
                parts.append(head + '/'.join(str(x) for x in labels))

        # 市场权重（α）档位说明
        alpha = ctx.get('market_alpha') if isinstance(ctx.get('market_alpha'), dict) else {}
        regime = alpha.get('regime')
        regime_text = {
            'hot_favorite': '市场强烈看好一方但盘口可疑，已降低市场权重',
            'hot_favorite_trusted': '市场强烈看好一方且盘口可信，维持对市场的信任',
            'news_shock': '有伤停/换帅等突发消息，提高了市场权重',
            'no_strength_data': '缺真实球员数据，更依赖市场盘口',
            'data_poor': '联赛样本偏少，更依赖市场盘口',
        }.get(regime)
        if regime_text:
            parts.append(regime_text)

        # 最可能比分概率（取前三个）
        if top_scores:
            score_bits = []
            for score, prob in top_scores[:3]:
                p = _f(prob)
                if str(score).strip() and p is not None:
                    score_bits.append(f'{str(score).strip()}({p:.0%})')
            if score_bits:
                parts.append('最可能比分 ' + '、'.join(score_bits))

        if not parts:
            return '盘口数据稳定，无明显临场变化。'
        return '；'.join(parts) + '。'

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
        return {
            'match_id': str(match_id or ''),
            'home_team': home_team,
            'away_team': away_team,
            'league_code': league_code,
            'league_name': league_name,
            'match_date': match_date,
            'match_time': match_time,
            'prediction': ranked_probabilities[0][0] if ranked_probabilities else '平局',
            'confidence': confidence,
            'all_probabilities': dict(ranked_probabilities),
            'top_scores': top_scores,
            'total_goals': total_goals,
            'expected_goals': {
                'home': home_lambda,
                'away': away_lambda,
                'total': home_lambda + away_lambda,
            },
            'over_under': over_under,
            'staking': staking,
            'league_over_under_learning': realtime.get('context_applied', {}).get('league_over_under_learning'),
            'strength_diff': strength_diff,
            'home_strength': home_strength,
            'away_strength': away_strength,
            'upset_potential': upset_potential,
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
            ),
            'runtime_profile': runtime_profile,
            'league_model_profile': league_model_profile or {},
            'league_strategy': league_strategy or {},
            'timestamp': datetime.now().isoformat(),
        }
