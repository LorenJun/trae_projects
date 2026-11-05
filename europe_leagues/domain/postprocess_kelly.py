"""凯利下注：欧赔提取、凯利分数、下注方案与市场加注叠加。"""

from __future__ import annotations
import re
import math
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
from domain.postprocess_common import OUTCOME_LABELS


class _KellyMixin:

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
                return numeric if math.isfinite(numeric) and numeric > 1.01 else None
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
            if not math.isfinite(odds) or not math.isfinite(probability) or not 0 <= probability <= 1 or odds <= 1.01:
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
        probability_source: str = 'final_calibrated_probabilities',
    ) -> Dict[str, Any]:
        probabilities = self.normalize_probs(final_probabilities or {})
        odds = self.extract_decimal_odds_1x2(current_odds)
        result: Dict[str, Any] = {
            'available': False,
            'probability_source': str(probability_source or 'final_calibrated_probabilities'),
            'uses_calibrated_probabilities': True,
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
