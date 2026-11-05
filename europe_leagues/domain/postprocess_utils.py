"""后处理通用工具：数值安全转换、胜平负三元归一化、侧向平移与比分列表缩放。"""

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


class _PostprocessUtilsMixin:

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
            return _PostprocessUtilsMixin._normalize_prob_triplet(updated)
        scale = actual_shift / total_shift if total_shift > 0 else 0.0
        draw_take = max(0.0, draw_shift) * scale
        away_take = max(0.0, away_shift) * scale
        home_take = max(0.0, home_shift) * scale
        updated[from_key] = max(0.0, float(updated.get(from_key) or 0.0) - actual_shift)
        updated['draw'] = float(updated.get('draw') or 0.0) + draw_take
        updated['away_win'] = float(updated.get('away_win') or 0.0) + away_take
        updated['home_win'] = float(updated.get('home_win') or 0.0) + home_take
        return _PostprocessUtilsMixin._normalize_prob_triplet(updated)

    @staticmethod
    def _rescale_score_list(scores: List[Tuple[str, float]]) -> List[Tuple[str, float]]:
        total = sum(max(0.0, float(prob or 0.0)) for _, prob in scores)
        if total <= 0:
            return [(score, float(prob or 0.0)) for score, prob in scores]
        return [(score, float(prob or 0.0) / total) for score, prob in scores]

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
