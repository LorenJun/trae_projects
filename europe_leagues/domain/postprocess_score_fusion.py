"""比分概率与 RAG 经验融合、比分→胜平负回缩、重排前再平衡。"""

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
from domain.postprocess_utils import _PostprocessUtilsMixin


class _ScoreFusionMixin:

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
        ranked = _PostprocessUtilsMixin._rescale_score_list(ranked)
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
