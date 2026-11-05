"""检索记忆解释与三层运行期上下文构建。"""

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


class _MemoryExplanationMixin:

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
