"""模块说明：负责爆冷风险评估、赔率反打案例与冷门知识检索。"""

from __future__ import annotations
from storage.frozen_inputs import open, snapshot_state

import json
import logging
import os
import re
from collections import Counter
from typing import Any, Dict, List, Optional

from runtime.cache import PredictionCache

logger = logging.getLogger(__name__)


class UpsetAnalyzer:
    """爆冷分析器"""
    
    def __init__(self, base_dir: str = None, league_config: Optional[Dict[str, Dict[str, Any]]] = None):
        self.base_dir = base_dir or os.path.dirname(os.path.abspath(__file__))
        self.league_config = league_config or {}
        self.upset_cases = self._load_upset_cases()
        self.cache = PredictionCache()

    @staticmethod
    def _to_float(value: Any, default: float = 0.0) -> float:
        try:
            if value is None:
                return default
            return float(value)
        except Exception:
            return default

    @staticmethod
    def _normalize_predicted_side(predicted_outcome: Optional[str]) -> str:
        mapping = {
            '主胜': 'home',
            '客胜': 'away',
            '平局': 'draw',
            'home': 'home',
            'away': 'away',
            'draw': 'draw',
            'home_win': 'home',
            'away_win': 'away',
        }
        return mapping.get(str(predicted_outcome or '').strip(), 'unknown')

    @staticmethod
    def _humanize_motivation_flag(flag: str) -> str:
        mapping = {
            'underdog_must_take_points': '弱势方存在刚性抢分需求',
            'pressure_side_relegation': '压力方处于保级区或保级压力带',
            'favorite_flat_motivation': '热门方战意偏平',
            'favorite_mid_table_flat': '热门方处于中游战意平缓区间',
            'underdog_survival_vs_favorite_flat': '弱势方保级压力明显强于热门方常规拿分',
            'relegation_vs_mid_table': '形成保级队对中游队的典型战意反差',
            'underdog_high_urgency': '弱势方抢分紧迫度更高',
            'underdog_motivation_score_advantage': '弱势方战意评分更高',
            'table_context_side_inferred': '当前基于积分形势而非纯实力差识别战意压力侧',
        }
        return mapping.get(str(flag or '').strip(), str(flag or '').strip())

    @staticmethod
    def _case_get(case: Dict, *keys: str) -> Any:
        for k in keys:
            if k in case:
                return case.get(k)
        return None

    @staticmethod
    def _case_int(case: Dict, *keys: str, default: int = 0) -> int:
        value = UpsetAnalyzer._case_get(case, *keys)
        try:
            if value in (None, ''):
                return default
            return int(float(value))
        except Exception:
            return default

    @staticmethod
    def _extract_case_tags(case: Dict) -> set:
        """Extract coarse tags from a knowledge-base case for similarity matching."""
        text_fields = []
        for key in ('爆冷类型', '盘口异常', '赔率变化', '凯利指数', '伤病影响', '战术变化', '心理因素', '爆冷原因分析'):
            val = UpsetAnalyzer._case_get(case, key)
            if val:
                text_fields.append(str(val))
        text = ' '.join(text_fields)

        tags = set()
        if '降盘' in text or '降' in (UpsetAnalyzer._case_get(case, '盘口异常') or ''):
            tags.add('handicap_down')
        if '升盘' in text or '升' in (UpsetAnalyzer._case_get(case, '盘口异常') or ''):
            tags.add('handicap_up')
        if '平手' in text:
            tags.add('handicap_level')
        if '偏高' in text:
            tags.add('kelly_or_water_high')
        if '伤' in text or '缺阵' in text:
            tags.add('injury_or_absence')
        if '轮换' in text or '欧战' in text or '杯' in text:
            tags.add('rotation_or_cup')
        if '战意' in text or '保级' in text or '争冠' in text:
            tags.add('motivation')
        if '主场' in text:
            tags.add('home_boost')
        if '平局' in text:
            tags.add('draw_risk')
        if '赔率' in text and '上升' in text:
            tags.add('odds_up')
        if '赔率' in text and '下降' in text:
            tags.add('odds_down')
        return tags

    @staticmethod
    def _extract_current_tags(
        strength_diff: float,
        asian_handicap: Optional[Dict],
        european_odds: Optional[Dict],
        mismatch_analysis: Optional[Dict],
    ) -> set:
        """Extract coarse tags from current match context for similarity matching."""
        tags = set()
        if abs(float(strength_diff or 0.0)) >= 20:
            tags.add('big_gap')
        if mismatch_analysis and mismatch_analysis.get('mismatch_detected'):
            tags.add('handicap_strength_mismatch')
            tags.add(f"mismatch_{mismatch_analysis.get('mismatch_level')}")

        # Draw-odds low heuristic
        if isinstance(european_odds, dict):
            final_odds = european_odds.get('final', {}) or {}
            draw_odds = UpsetAnalyzer._to_float(final_odds.get('draw'), 0.0)
            if draw_odds and draw_odds < 3.2:
                tags.add('draw_risk')

        # Handicap movement heuristic (if initial/final both present)
        if isinstance(asian_handicap, dict):
            fin = asian_handicap.get('final', {}) or {}
            ini = asian_handicap.get('initial', {}) or {}
            fin_v = str(fin.get('handicap_value') or '')
            ini_v = str(ini.get('handicap_value') or '')
            if fin_v and ini_v and fin_v != ini_v:
                tags.add('handicap_move')
        return tags

    @staticmethod
    def _extract_euro_triplet(source: Any) -> Dict[str, Optional[float]]:
        if not isinstance(source, dict):
            return {'home': None, 'draw': None, 'away': None}
        return {
            'home': UpsetAnalyzer._safe_optional_float(source.get('home') if 'home' in source else source.get('主')),
            'draw': UpsetAnalyzer._safe_optional_float(source.get('draw') if 'draw' in source else source.get('平')),
            'away': UpsetAnalyzer._safe_optional_float(source.get('away') if 'away' in source else source.get('客')),
        }

    @staticmethod
    def _safe_optional_float(value: Any) -> Optional[float]:
        try:
            if value in (None, ''):
                return None
            return float(value)
        except Exception:
            return None

    @staticmethod
    def _complete_triplet(values: Dict[str, Optional[float]]) -> bool:
        return all(UpsetAnalyzer._safe_optional_float(values.get(key)) is not None for key in ('home', 'draw', 'away'))

    @staticmethod
    def _normalize_euro_snapshot(european_odds: Optional[Dict[str, Any]]) -> Optional[Dict[str, Dict[str, float]]]:
        if not isinstance(european_odds, dict):
            return None
        initial = UpsetAnalyzer._extract_euro_triplet(european_odds.get('initial'))
        final = UpsetAnalyzer._extract_euro_triplet(european_odds.get('final'))
        if not UpsetAnalyzer._complete_triplet(initial) and UpsetAnalyzer._complete_triplet(final):
            initial = dict(final)
        if not UpsetAnalyzer._complete_triplet(final) and UpsetAnalyzer._complete_triplet(initial):
            final = dict(initial)
        if not UpsetAnalyzer._complete_triplet(initial) or not UpsetAnalyzer._complete_triplet(final):
            return None
        normalized = {
            'initial': {key: float(initial[key]) for key in ('home', 'draw', 'away')},
            'final': {key: float(final[key]) for key in ('home', 'draw', 'away')},
        }
        normalized['delta'] = {
            key: round(normalized['final'][key] - normalized['initial'][key], 4)
            for key in ('home', 'draw', 'away')
        }
        return normalized

    @staticmethod
    def _extract_case_euro_snapshot(case: Dict[str, Any]) -> Optional[Dict[str, Dict[str, float]]]:
        structured = case.get('欧赔') or case.get('european_odds')
        normalized = UpsetAnalyzer._normalize_euro_snapshot(structured)
        if normalized:
            return normalized
        text = str(UpsetAnalyzer._case_get(case, '赔率变化') or '')
        if not text:
            return None
        # 支持现有格式：欧赔初赔 3.31/3.39/2.10 -> 3.37/3.59/2.06
        match = re.search(
            r'欧赔(?:初赔|初盘|初值)?\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*([0-9]+(?:\.[0-9]+)?)'
            r'\s*(?:->|→|至|到)\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*([0-9]+(?:\.[0-9]+)?)',
            text,
        )
        if not match:
            return None
        nums = [float(item) for item in match.groups()]
        return UpsetAnalyzer._normalize_euro_snapshot(
            {
                'initial': {'home': nums[0], 'draw': nums[1], 'away': nums[2]},
                'final': {'home': nums[3], 'draw': nums[4], 'away': nums[5]},
            }
        )

    @staticmethod
    def _implied_1x2_probs(snapshot: Dict[str, Dict[str, float]], phase: str = 'final') -> Dict[str, float]:
        odds = snapshot.get(phase) if isinstance(snapshot.get(phase), dict) else {}
        inverse = {
            key: (1.0 / float(odds[key]))
            for key in ('home', 'draw', 'away')
            if UpsetAnalyzer._safe_optional_float(odds.get(key)) and float(odds[key]) > 1e-9
        }
        total = sum(inverse.values())
        if total <= 0 or len(inverse) != 3:
            return {}
        return {key: value / total for key, value in inverse.items()}

    @staticmethod
    def _compare_euro_snapshots(
        current: Dict[str, Dict[str, float]],
        historical: Dict[str, Dict[str, float]],
    ) -> Dict[str, Any]:
        final_diffs = {
            key: abs(float(current['final'][key]) - float(historical['final'][key]))
            for key in ('home', 'draw', 'away')
        }
        delta_diffs = {
            key: abs(float(current['delta'][key]) - float(historical['delta'][key]))
            for key in ('home', 'draw', 'away')
        }
        cur_probs = UpsetAnalyzer._implied_1x2_probs(current, 'final')
        hist_probs = UpsetAnalyzer._implied_1x2_probs(historical, 'final')
        prob_diffs = {
            key: abs(float(cur_probs.get(key) or 0.0) - float(hist_probs.get(key) or 0.0))
            for key in ('home', 'draw', 'away')
        } if cur_probs and hist_probs else {}
        avg_final_diff = sum(final_diffs.values()) / 3.0
        avg_delta_diff = sum(delta_diffs.values()) / 3.0
        avg_prob_diff = (sum(prob_diffs.values()) / 3.0) if prob_diffs else 0.0
        final_score = max(0.0, 1.0 - avg_final_diff / 0.75)
        delta_score = max(0.0, 1.0 - avg_delta_diff / 0.28)
        prob_score = max(0.0, 1.0 - avg_prob_diff / 0.12) if prob_diffs else 0.5
        same_move = sum(
            1
            for key in ('home', 'draw', 'away')
            if (
                abs(float(current['delta'][key])) < 0.01
                and abs(float(historical['delta'][key])) < 0.01
            )
            or float(current['delta'][key]) * float(historical['delta'][key]) > 0
        )
        move_score = same_move / 3.0
        score = 0.45 * final_score + 0.25 * delta_score + 0.20 * prob_score + 0.10 * move_score
        return {
            'score': round(float(score), 4),
            'avg_final_diff': round(avg_final_diff, 4),
            'avg_delta_diff': round(avg_delta_diff, 4),
            'avg_prob_diff': round(avg_prob_diff, 4),
            'same_move_count': same_move,
            'final_diffs': {key: round(value, 4) for key, value in final_diffs.items()},
            'delta_diffs': {key: round(value, 4) for key, value in delta_diffs.items()},
            'prob_diffs': {key: round(value, 4) for key, value in prob_diffs.items()},
        }

    @staticmethod
    def _parse_handicap_for_trap(value: Any) -> Optional[float]:
        parsed = UpsetAnalyzer._safe_optional_float(value)
        if parsed is not None:
            return parsed
        text = str(value or '').strip()
        mapping = {
            '平手': 0.0,
            '平/半': -0.25,
            '半球': -0.5,
            '半/一': -0.75,
            '一球': -1.0,
            '一/球半': -1.25,
            '球半': -1.5,
        }
        return mapping.get(text)

    @staticmethod
    def _extract_ou_line(block: Dict[str, Any]) -> Optional[float]:
        if not isinstance(block, dict):
            return None
        for key in ('line', '盘口值', 'handicap_value'):
            value = UpsetAnalyzer._safe_optional_float(block.get(key))
            if value is not None:
                return value
        return None

    @staticmethod
    def _detect_laliga_home_pump_away_over_trap(
        *,
        league_code: str,
        predicted_outcome: Optional[str],
        asian_handicap: Optional[Dict[str, Any]],
        european_odds: Optional[Dict[str, Any]],
        over_under_odds: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        diag: Dict[str, Any] = {'detected': False, 'reason': 'not_laliga'}
        if str(league_code or '').strip() != 'la_liga':
            return diag
        if str(predicted_outcome or '').strip() != '主胜':
            diag['reason'] = 'prediction_not_home'
            return diag
        euro = UpsetAnalyzer._normalize_euro_snapshot(european_odds)
        if not euro:
            diag['reason'] = 'missing_euro'
            return diag
        asian_initial = asian_handicap.get('initial') if isinstance(asian_handicap, dict) and isinstance(asian_handicap.get('initial'), dict) else {}
        asian_final = asian_handicap.get('final') if isinstance(asian_handicap, dict) and isinstance(asian_handicap.get('final'), dict) else {}
        hcp_i = UpsetAnalyzer._parse_handicap_for_trap(
            asian_initial.get('handicap_value') if 'handicap_value' in asian_initial else asian_initial.get('handicap') if 'handicap' in asian_initial else asian_initial.get('handicap_text')
        )
        hcp_f = UpsetAnalyzer._parse_handicap_for_trap(
            asian_final.get('handicap_value') if 'handicap_value' in asian_final else asian_final.get('handicap') if 'handicap' in asian_final else asian_final.get('handicap_text')
        )
        home_water_i = UpsetAnalyzer._safe_optional_float(asian_initial.get('home_water'))
        home_water_f = UpsetAnalyzer._safe_optional_float(asian_final.get('home_water'))
        ou_initial = over_under_odds.get('initial') if isinstance(over_under_odds, dict) and isinstance(over_under_odds.get('initial'), dict) else {}
        ou_final = over_under_odds.get('final') if isinstance(over_under_odds, dict) and isinstance(over_under_odds.get('final'), dict) else {}
        ou_i = UpsetAnalyzer._extract_ou_line(ou_initial)
        ou_f = UpsetAnalyzer._extract_ou_line(ou_final)
        over_i = UpsetAnalyzer._safe_optional_float(ou_initial.get('over'))
        over_f = UpsetAnalyzer._safe_optional_float(ou_final.get('over'))

        home_move = (euro['final']['home'] - euro['initial']['home']) / euro['initial']['home']
        away_move = (euro['final']['away'] - euro['initial']['away']) / euro['initial']['away']
        handicap_deepened = (
            hcp_i is not None and hcp_f is not None and abs(float(hcp_f)) - abs(float(hcp_i)) >= 0.20
        )
        home_high_water = home_water_f is not None and float(home_water_f) >= 1.95
        home_water_up = home_water_i is not None and home_water_f is not None and float(home_water_f) - float(home_water_i) >= 0.08
        ou_line_up = ou_i is not None and ou_f is not None and float(ou_f) - float(ou_i) >= 0.24
        over_supported = over_i is not None and over_f is not None and float(over_f) <= float(over_i) + 0.02
        diag.update({
            'home_odds_move': round(home_move, 4),
            'away_odds_move': round(away_move, 4),
            'handicap_initial': round(float(hcp_i), 4) if hcp_i is not None else None,
            'handicap_final': round(float(hcp_f), 4) if hcp_f is not None else None,
            'home_water_initial': round(float(home_water_i), 4) if home_water_i is not None else None,
            'home_water_final': round(float(home_water_f), 4) if home_water_f is not None else None,
            'ou_initial_line': round(float(ou_i), 4) if ou_i is not None else None,
            'ou_final_line': round(float(ou_f), 4) if ou_f is not None else None,
            'over_supported': over_supported,
        })
        if (
            home_move <= -0.04
            and away_move >= 0.08
            and handicap_deepened
            and home_high_water
            and home_water_up
            and ou_line_up
            and (ou_f is None or float(ou_f) >= 2.75)
        ):
            diag.update({
                'detected': True,
                'reason': 'laliga_home_pump_line_up_high_water_ou_up',
                'protect_outcomes': ['平局', '客胜'],
                'score_tail_side': 'away_over',
            })
        else:
            diag['reason'] = 'conditions_not_met'
        return diag

    def _score_motivation_risk(
        self,
        match_intelligence: Optional[Dict[str, Any]],
        strength_diff: float,
        predicted_outcome: Optional[str],
    ) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            'available': False,
            'score': 0.0,
            'supports_upset': False,
            'favored_side': 'balanced',
            'pressure_side': 'balanced',
            'urgency_edge': 0.0,
            'flags': [],
            'factors': [],
        }
        if not isinstance(match_intelligence, dict):
            return out
        motivation = match_intelligence.get('motivation')
        if not isinstance(motivation, dict):
            return out
        risk_signal = motivation.get('risk_signal')
        if not isinstance(risk_signal, dict) or not risk_signal.get('available'):
            return out

        home_profile = motivation.get('home') if isinstance(motivation.get('home'), dict) else {}
        away_profile = motivation.get('away') if isinstance(motivation.get('away'), dict) else {}
        predicted_side = self._normalize_predicted_side(predicted_outcome)
        signal_favored_side = str(risk_signal.get('favored_side') or '').strip()
        if signal_favored_side in {'home', 'away'}:
            favored_side = signal_favored_side
        else:
            favored_side = predicted_side if predicted_side in {'home', 'away'} else ('home' if strength_diff >= 0 else 'away')
        confidence_scale = 1.0 if signal_favored_side in ('', favored_side, 'balanced') else 0.85
        pressure_side = str(risk_signal.get('pressure_side') or '').strip()
        if pressure_side not in {'home', 'away'}:
            pressure_side = 'away' if favored_side == 'home' else 'home'

        favored_profile = home_profile if favored_side == 'home' else away_profile
        pressure_profile = away_profile if favored_side == 'home' else home_profile
        urgency_edge = self._to_float(
            risk_signal.get('urgency_edge'),
            self._to_float(pressure_profile.get('urgency'), 0.45) - self._to_float(favored_profile.get('urgency'), 0.45),
        )

        score = min(12.0, self._to_float(risk_signal.get('score'), 0.0) * 18.0)
        if pressure_profile.get('is_must_take_points'):
            score += 3.0
        if str(favored_profile.get('tier') or '').strip() in {'mid_table_flat', 'upper_mid'}:
            score += 2.0
        if 'relegation_vs_mid_table' in (risk_signal.get('flags') or []):
            score += 2.0
        if 'pressure_side_relegation' in (risk_signal.get('flags') or []):
            score += 1.5
        if urgency_edge >= 0.18:
            score += 2.0
        elif urgency_edge >= 0.10:
            score += 1.0
        score = round(max(0.0, min(18.0, score * confidence_scale)), 2)

        factors: List[str] = []
        summary = str(risk_signal.get('summary') or '').strip()
        if summary:
            factors.append(summary)
        for flag in risk_signal.get('flags') or []:
            text = self._humanize_motivation_flag(str(flag or '').strip())
            if text and text not in factors:
                factors.append(text)
        pressure_objective = str(pressure_profile.get('objective') or '').strip()
        favored_objective = str(favored_profile.get('objective') or '').strip()
        if pressure_objective:
            factors.append(f"压力方目标: {pressure_objective}")
        if favored_objective and str(favored_profile.get('tier') or '').strip() in {'mid_table_flat', 'upper_mid'}:
            factors.append(f"热门方目标: {favored_objective}")

        out.update(
            {
                'available': True,
                'score': score,
                'supports_upset': bool(risk_signal.get('supports_upset')) and pressure_side != favored_side and score >= 6.0,
                'favored_side': favored_side,
                'pressure_side': pressure_side,
                'urgency_edge': round(urgency_edge, 4),
                'flags': [str(flag or '').strip() for flag in (risk_signal.get('flags') or []) if str(flag or '').strip()],
                'factors': factors[:4],
            }
        )
        return out

    @staticmethod
    def _build_risk_level(score: float) -> str:
        if float(score or 0.0) >= 70:
            return '高'
        if float(score or 0.0) >= 40:
            return '中'
        return '低'

    @staticmethod
    def _build_warning_level(level: str) -> str:
        if level == '高':
            return '🔴'
        if level == '中':
            return '🟡'
        return '🟢'

    @staticmethod
    def _empty_breakdown() -> Dict[str, Any]:
        return {
            'available': True,
            'modules': {},
            'top_drivers': [],
            'suppressors': [],
            'summary': '',
        }

    @staticmethod
    def _record_breakdown_module(
        breakdown: Dict[str, Any],
        *,
        category: str,
        module_key: str,
        score: float,
        factor: Optional[str] = None,
    ) -> None:
        if not isinstance(breakdown, dict):
            return
        modules = breakdown.setdefault('modules', {})
        slot = modules.setdefault(
            module_key,
            {
                'category': category,
                'score': 0.0,
                'triggered': False,
                'factors': [],
            },
        )
        score = max(0.0, float(score or 0.0))
        if score > 0:
            slot['score'] = round(float(slot.get('score') or 0.0) + score, 2)
            slot['triggered'] = True
        text = str(factor or '').strip()
        if text and text not in slot['factors']:
            slot['factors'].append(text)

    @classmethod
    def _finalize_breakdown(
        cls,
        breakdown: Dict[str, Any],
        *,
        base_score: float,
        context_score: float,
        market_score: float,
        knowledge_score: float,
    ) -> Dict[str, Any]:
        modules = breakdown.get('modules') if isinstance(breakdown.get('modules'), dict) else {}
        ranked_modules = sorted(
            (
                (key, value)
                for key, value in modules.items()
                if isinstance(value, dict) and bool(value.get('triggered'))
            ),
            key=lambda item: float(item[1].get('score') or 0.0),
            reverse=True,
        )
        top_drivers: List[str] = []
        for _key, value in ranked_modules:
            factors = value.get('factors') or []
            for factor in factors:
                text = str(factor or '').strip()
                if text and text not in top_drivers:
                    top_drivers.append(text)
                if len(top_drivers) >= 3:
                    break
            if len(top_drivers) >= 3:
                break
        active_categories = []
        for category_name, category_score in (
            ('基础面', base_score),
            ('情境面', context_score),
            ('市场面', market_score),
            ('知识面', knowledge_score),
        ):
            if float(category_score or 0.0) > 0:
                active_categories.append(category_name)
        if len(active_categories) >= 2:
            summary = f"{active_categories[0]}与{active_categories[1]}共同抬升冷门风险"
        elif active_categories:
            summary = f"{active_categories[0]}是当前冷门风险的主要来源"
        else:
            summary = '当前冷门风险主要来自常规基线，尚无明显共振因子'
        breakdown['top_drivers'] = top_drivers
        breakdown['summary'] = summary
        return breakdown

    def _find_similar_cases(
        self,
        league_name: str,
        strength_diff: float,
        asian_handicap: Optional[Dict],
        european_odds: Optional[Dict],
        mismatch_analysis: Optional[Dict],
        top_k: int = 3,
    ) -> List[Dict[str, Any]]:
        """Similarity retrieval over the upset case library (as a lightweight knowledge base)."""
        cases = self._league_cases(league_name)
        if not cases:
            return []

        cur_tags = self._extract_current_tags(strength_diff, asian_handicap, european_odds, mismatch_analysis)
        cur_gap = abs(float(strength_diff or 0.0))

        scored = []
        for case in cases:
            # Skip unverified cases to reduce noise.
            level = str(self._case_get(case, '爆冷等级') or '')
            actual = str(self._case_get(case, '实际结果') or '')
            if level == '待验证' or actual == '待验证':
                continue

            # Approximate "gap" using ranking/points differences from the case as a proxy for strength gap.
            rank_gap = abs(self._case_int(case, '排名差', default=0))
            pts_gap = abs(self._case_int(case, '积分差', default=0))
            case_gap = rank_gap * 2.0 + pts_gap * 0.8

            # Gap similarity: 1/(1+delta) in a normalized space.
            gap_delta = abs(cur_gap - case_gap)
            gap_sim = 1.0 / (1.0 + (gap_delta / 10.0))

            case_tags = self._extract_case_tags(case)
            union = cur_tags | case_tags
            tag_sim = (len(cur_tags & case_tags) / len(union)) if union else 0.0

            score = 0.6 * tag_sim + 0.4 * gap_sim
            scored.append((score, tag_sim, gap_sim, case))

        scored.sort(key=lambda x: (-x[0], -x[1], -x[2]))
        top = []
        for score, tag_sim, gap_sim, case in scored[:top_k]:
            top.append({
                'case_id': self._case_get(case, '案例ID') or '',
                'match_date': self._case_get(case, '比赛日期') or '',
                'home_team': self._case_get(case, '主队') or '',
                'away_team': self._case_get(case, '客队') or '',
                'upset_level': self._case_get(case, '爆冷等级') or '',
                'upset_type': self._case_get(case, '爆冷类型') or '',
                'reason': self._case_get(case, '爆冷原因分析') or '',
                'suggestion': self._case_get(case, '改进建议') or '',
                'score': round(float(score), 3),
            })
        return top

    def _build_euro_upset_similarity(
        self,
        *,
        league_name: str,
        european_odds: Optional[Dict[str, Any]],
        predicted_outcome: Optional[str],
        top_k: int = 5,
    ) -> Dict[str, Any]:
        current = self._normalize_euro_snapshot(european_odds)
        if not current:
            return {
                'available': False,
                'reason': 'missing_current_euro_odds',
                'sample_size': 0,
                'top_cases': [],
            }

        scored: List[Dict[str, Any]] = []
        for case in self._league_cases(league_name):
            level = str(self._case_get(case, '爆冷等级') or '')
            actual = str(self._case_get(case, 'actual_outcome', '实际结果') or '').strip()
            upset_type = str(self._case_get(case, '爆冷类型') or '').strip()
            if level == '待验证' or actual == '待验证' or not actual or upset_type in {'', '无', '待验证'}:
                continue
            historical = self._extract_case_euro_snapshot(case)
            if not historical:
                continue
            diff = self._compare_euro_snapshots(current, historical)
            score = float(diff.get('score') or 0.0)
            if score < 0.68:
                continue
            scored.append(
                {
                    'case_id': self._case_get(case, '案例ID') or '',
                    'match_date': self._case_get(case, '比赛日期') or '',
                    'home_team': self._case_get(case, '主队') or '',
                    'away_team': self._case_get(case, '客队') or '',
                    'predicted_outcome': self._case_get(case, 'predicted_outcome', '预测结果') or '',
                    'actual_result': actual,
                    'actual_score': self._case_get(case, 'actual_score', '实际比分') or '',
                    'upset_level': level,
                    'upset_type': upset_type,
                    'euro_odds': historical,
                    'similarity_score': round(score, 4),
                    'diff': diff,
                }
            )

        scored.sort(key=lambda item: float(item.get('similarity_score') or 0.0), reverse=True)
        top_cases = scored[:top_k]
        if not top_cases:
            return {
                'available': False,
                'reason': 'no_similar_euro_upset_cases',
                'sample_size': 0,
                'top_cases': [],
                'current_euro': current,
            }

        result_counts = Counter(str(item.get('actual_result') or '').strip() for item in top_cases if str(item.get('actual_result') or '').strip())
        sample_size = sum(result_counts.values())
        result_rates = {
            outcome: round(count / sample_size, 4)
            for outcome, count in result_counts.items()
        } if sample_size else {}
        dominant_outcome = result_counts.most_common(1)[0][0] if result_counts else ''
        dominant_rate = float(result_rates.get(dominant_outcome) or 0.0) if dominant_outcome else 0.0
        predicted = str(predicted_outcome or '').strip()
        prediction_support_rate = float(result_rates.get(predicted) or 0.0) if predicted else 0.0
        avg_similarity = sum(float(item.get('similarity_score') or 0.0) for item in top_cases) / len(top_cases)

        recommended_action = 'observe'
        if predicted and sample_size >= 2 and dominant_outcome and dominant_outcome != predicted and dominant_rate >= 0.60:
            recommended_action = 'hedge'
        elif predicted and sample_size >= 2 and prediction_support_rate >= 0.60:
            recommended_action = 'follow'

        distribution_text = '/'.join(
            f"{outcome}{count}"
            for outcome, count in result_counts.most_common()
        )
        if recommended_action == 'hedge':
            hint = f"结构化欧赔相似冷门盘{sample_size}场，历史赛果更偏{dominant_outcome}({dominant_rate:.0%})，与当前{predicted}存在差异"
        elif recommended_action == 'follow':
            hint = f"结构化欧赔相似冷门盘{sample_size}场，历史赛果支持当前{predicted}({prediction_support_rate:.0%})"
        else:
            hint = f"结构化欧赔相似冷门盘{sample_size}场，历史分布{distribution_text or '分散'}，仅作观察"

        return {
            'available': True,
            'reason': 'matched',
            'sample_size': sample_size,
            'avg_similarity': round(avg_similarity, 4),
            'result_counts': dict(result_counts),
            'result_rates': result_rates,
            'dominant_outcome': dominant_outcome,
            'dominant_rate': round(dominant_rate, 4),
            'prediction_support_rate': round(prediction_support_rate, 4),
            'recommended_action': recommended_action,
            'hint': hint,
            'current_euro': current,
            'top_cases': top_cases,
        }
    
    def _league_cases(self, league_name: str) -> List[Dict]:
        return [
            case for case in self.upset_cases
            if self._case_get(case, 'league', '联赛') == league_name
        ]
    
    def _load_upset_cases(self) -> List[Dict]:
        """加载爆冷案例库"""
        file_path = os.path.join(self.base_dir, '爆冷案例库.json')
        if os.path.exists(file_path):
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"加载爆冷案例库失败: {e}")
        return []
    
    def analyze_handicap_vs_strength(
        self,
        home_team: str,
        away_team: str,
        strength_diff: float,
        asian_handicap: Optional[Dict] = None,
        european_odds: Optional[Dict] = None
    ) -> Dict:
        """分析强队实力指数与让步数据是否匹配 - 新增爆冷预警核心逻辑
        
        当强队实力明显占优但盘口/赔率让步不足时，触发爆冷预警
        
        Args:
            home_team: 主队名称
            away_team: 客队名称
            strength_diff: 实力差距 (正值表示主队强，负值表示客队强)
            asian_handicap: 亚盘数据 {'initial': {...}, 'final': {...}}
            european_odds: 欧赔数据 {'initial': {...}, 'final': {...}}
            
        Returns:
            {
                'mismatch_detected': bool,  # 是否检测到不匹配
                'mismatch_level': str,      # '高'/'中'/'低'
                'strong_team': str,         # 强队名称
                'weak_team': str,           # 弱队名称
                'strength_advantage': float, # 实力优势值
                'handicap_advantage': float, # 盘口优势值
                'gap': float,               # 差距值
                'warning_factors': List[str], # 预警因素
                'suggested_outcome': str    # 建议投注方向
            }
        """
        result = {
            'mismatch_detected': False,
            'mismatch_level': '低',
            'strong_team': '',
            'weak_team': '',
            # 机器可读的强/弱方（home/away），供下游概率修正对称消费预警方向。
            'strong_side': '',
            'weak_side': '',
            'strength_advantage': 0.0,
            'handicap_advantage': 0.0,
            'gap': 0.0,
            'warning_factors': [],
            'suggested_outcome': ''
        }
        
        if not asian_handicap and not european_odds:
            return result
            
        # 确定哪方是强队
        if strength_diff > 0:
            result['strong_team'] = home_team
            result['weak_team'] = away_team
            result['strong_side'] = 'home'
            result['weak_side'] = 'away'
            result['strength_advantage'] = strength_diff
        else:
            result['strong_team'] = away_team
            result['weak_team'] = home_team
            result['strong_side'] = 'away'
            result['weak_side'] = 'home'
            result['strength_advantage'] = abs(strength_diff)
            
        # 实力优势必须足够大才进行分析
        if result['strength_advantage'] < 10:
            return result
            
        warning_factors = []
        gap = 0.0
        
        # 1. 亚盘分析 - 强队让球是否足够
        if asian_handicap:
            from domain.market_water import normalize_water_block
            asian_handicap = normalize_water_block(asian_handicap)
            final_handicap = asian_handicap.get('final', {})
            handicap_value = self._to_float(final_handicap.get('handicap_value'), 0.0)
            home_water = self._to_float(final_handicap.get('home_water'), 0.0)
            away_water = self._to_float(final_handicap.get('away_water'), 0.0)
            
            # 转换盘口为数值
            handicap_num = 0.0
            if handicap_value:
                # 处理类似 "0.5", "1", "1/1.5" 等格式
                if '/' in str(handicap_value):
                    parts = str(handicap_value).split('/')
                    handicap_num = (float(parts[0]) + float(parts[1])) / 2
                else:
                    handicap_num = float(handicap_value)
                    
            # 判断强队是主队还是客队
            is_strong_home = result['strong_team'] == home_team
            strong_name = home_team if is_strong_home else away_team

            # 亚盘约定：主让球时 handicap_value 为负（如 -1.25 表示主队让 1.25 球）。
            # 强队实际让出的球数 = 主强取 -handicap_num，客强取 +handicap_num；
            # 仅当强队让球数明显不足以匹配实力差时，才视为「盘口过浅/让球不足」。
            favorite_giving = (-handicap_num) if is_strong_home else handicap_num

            if favorite_giving < 0.5 and result['strength_advantage'] >= 20:
                gap = 20 - favorite_giving * 10
                warning_factors.append(
                    f"{strong_name}实力强{result['strength_advantage']:.0f}分但仅让{favorite_giving:.2f}球，盘口过浅"
                )
            elif favorite_giving < 0.25 and result['strength_advantage'] >= 15:
                gap = 15 - favorite_giving * 10
                warning_factors.append(f"{strong_name}实力占优但盘口让球不足")
                    
            # 水位异常 - 强队水位过高
            if is_strong_home and home_water > 2.0:
                gap += 5
                warning_factors.append(f"{home_team}水位偏高({home_water})，庄家赔付压力大")
            elif not is_strong_home and away_water > 2.0:
                gap += 5
                warning_factors.append(f"{away_team}水位偏高({away_water})，庄家赔付压力大")
                
        # 2. 欧赔分析 - 强队赔率是否过高
        if european_odds:
            final_odds = european_odds.get('final', {})
            home_odds = self._to_float(final_odds.get('home'), 0.0)
            draw_odds = self._to_float(final_odds.get('draw'), 0.0)
            away_odds = self._to_float(final_odds.get('away'), 0.0)
            
            is_strong_home = result['strong_team'] == home_team
            
            # 根据实力差距计算理论赔率
            if result['strength_advantage'] >= 25:
                expected_strong_odds = 1.3
            elif result['strength_advantage'] >= 20:
                expected_strong_odds = 1.5
            elif result['strength_advantage'] >= 15:
                expected_strong_odds = 1.7
            elif result['strength_advantage'] >= 10:
                expected_strong_odds = 1.9
            else:
                expected_strong_odds = 2.1
                
            actual_strong_odds = home_odds if is_strong_home else away_odds
            
            if actual_strong_odds > 0 and actual_strong_odds > expected_strong_odds * 1.15:
                odds_gap = (actual_strong_odds - expected_strong_odds) / expected_strong_odds * 100
                gap += odds_gap
                warning_factors.append(f"{result['strong_team']}赔率{actual_strong_odds}高于理论值{expected_strong_odds:.2f}，机构不看好")
                
            # 平局赔率偏低 - 防范冷门信号
            if draw_odds > 0 and draw_odds < 3.2 and result['strength_advantage'] >= 15:
                gap += 8
                warning_factors.append(f"平局赔率{draw_odds}偏低，机构防范冷门")
                
        # 3. 综合判断
        result['gap'] = gap
        result['warning_factors'] = warning_factors
        
        if gap >= 30:
            result['mismatch_level'] = '高'
            result['mismatch_detected'] = True
        elif gap >= 15:
            result['mismatch_level'] = '中'
            result['mismatch_detected'] = True
        elif gap >= 5:
            result['mismatch_level'] = '低'
            
        # 建议投注方向
        if result['mismatch_detected']:
            if result['mismatch_level'] == '高':
                result['suggested_outcome'] = f"防范冷门 - {result['weak_team']}不败或平局"
            elif result['mismatch_level'] == '中':
                result['suggested_outcome'] = f"谨慎 - {result['weak_team']}+1球或小球"
            else:
                result['suggested_outcome'] = f"观望 - {result['strong_team']}小胜或平局"
        else:
            result['suggested_outcome'] = f"正常 - {result['strong_team']}胜"
            
        return result

    def assess_upset_potential(
        self,
        home_team: str,
        away_team: str,
        league_code: str,
        strength_diff: float,
        home_strength: Dict,
        away_strength: Dict,
        predicted_outcome: Optional[str] = None,
        confidence: Optional[float] = None,
        historical_odds_reference: Optional[Dict] = None,
        asian_handicap: Optional[Dict] = None,
        european_odds: Optional[Dict] = None,
        over_under_odds: Optional[Dict] = None,
        match_intelligence: Optional[Dict[str, Any]] = None,
    ) -> Dict:
        """评估爆冷可能性（增强版）"""
        motivation_signature = None
        if isinstance(match_intelligence, dict):
            motivation = match_intelligence.get('motivation') if isinstance(match_intelligence.get('motivation'), dict) else {}
            home_mot = motivation.get('home') if isinstance(motivation.get('home'), dict) else {}
            away_mot = motivation.get('away') if isinstance(motivation.get('away'), dict) else {}
            risk_signal = motivation.get('risk_signal') if isinstance(motivation.get('risk_signal'), dict) else {}
            motivation_signature = {
                'home_score': home_mot.get('score'),
                'home_urgency': home_mot.get('urgency'),
                'home_tier': home_mot.get('tier'),
                'home_must': home_mot.get('is_must_take_points'),
                'away_score': away_mot.get('score'),
                'away_urgency': away_mot.get('urgency'),
                'away_tier': away_mot.get('tier'),
                'away_must': away_mot.get('is_must_take_points'),
                'risk_score': risk_signal.get('score'),
                'risk_supports': risk_signal.get('supports_upset'),
                'risk_flags': list(risk_signal.get('flags') or [])[:3],
                'favored_side': risk_signal.get('favored_side'),
                'pressure_side': risk_signal.get('pressure_side'),
            }
        cache_params = {
            'home': home_team, 'away': away_team, 'league': league_code,
            'diff': strength_diff,
            'pred': predicted_outcome,
            'conf': None if confidence is None else round(float(confidence), 3),
            'odds_ref': historical_odds_reference,
            'asian_handicap': asian_handicap,
            'european_odds': european_odds,
            'over_under_odds': over_under_odds,
            'motivation_sig': motivation_signature,
        }
        cached = self.cache.get('assess_upset_potential', cache_params)
        if cached:
            return cached
        if snapshot_state() is not None:
            self.upset_cases = self._load_upset_cases()
        
        upset_index = 0.0
        factors: List[str] = []
        mismatch_analysis = None
        motivation_risk = None
        breakdown = self._empty_breakdown()
        category_scores = {
            'base_score': 0.0,
            'context_score': 0.0,
            'market_score': 0.0,
            'knowledge_score': 0.0,
        }

        def add_factor(text: str) -> None:
            normalized = str(text or '').strip()
            if normalized and normalized not in factors:
                factors.append(normalized)

        def add_score(category_key: str, module_key: str, score: float, factor: Optional[str] = None) -> None:
            nonlocal upset_index
            delta = max(0.0, float(score or 0.0))
            if delta <= 0:
                return
            upset_index += delta
            category_scores[category_key] = round(float(category_scores.get(category_key) or 0.0) + delta, 2)
            self._record_breakdown_module(
                breakdown,
                category=category_key.replace('_score', ''),
                module_key=module_key,
                score=delta,
                factor=factor,
            )
            if factor:
                add_factor(factor)
        
        # 1. 实力差距因素
        if abs(strength_diff) > 20:
            add_score('base_score', 'strength_gap', 30.0, f"实力差距大({strength_diff:+.1f})")
        elif abs(strength_diff) > 10:
            add_score('base_score', 'strength_gap', 15.0, f"实力差距中高({strength_diff:+.1f})")
        
        # 2. 历史爆冷案例（精确匹配 + 模式学习）
        league_name = (self.league_config.get(league_code, {}) or {}).get('name', league_code)
        league_cases = self._league_cases(league_name)
        similar_cases = []
        for case in league_cases:
            c_home = self._case_get(case, 'home_team', '主队')
            c_away = self._case_get(case, 'away_team', '客队')
            if not c_home or not c_away:
                continue
            if (
                (c_home == home_team and c_away == away_team) or
                (c_home == away_team and c_away == home_team)
            ):
                similar_cases.append(case)
        
        if similar_cases:
            add_score('knowledge_score', 'historical_patterns', len(similar_cases) * 15.0, f"历史爆冷案例({len(similar_cases)}个)")

        # 基于案例库做“模式学习”：同一联赛中，历史上与当前预测方向相同但被反打的比例越高，爆冷指数越高。
        if predicted_outcome:
            opposite_cases = []
            for case in league_cases:
                pred = self._case_get(case, 'predicted_outcome', '预测结果')
                actual = self._case_get(case, 'actual_outcome', '实际结果')
                if pred == predicted_outcome and actual and actual != predicted_outcome:
                    opposite_cases.append(case)

            if opposite_cases:
                boost = min(20.0, len(opposite_cases) * 3.0)
                add_score('knowledge_score', 'historical_patterns', boost, f"历史同向反打({len(opposite_cases)}次)")

                super_cold = 0
                for case in opposite_cases:
                    odds = self._to_float(self._case_get(case, 'upset_odds', '实际爆冷赔率'), 0.0)
                    if odds >= 5.0:
                        super_cold += 1
                if super_cold:
                    add_score('knowledge_score', 'historical_patterns', min(10.0, super_cold * 5.0), f"历史超级冷门({super_cold}次)")

            # 经验规律：强热门且高信心时，若信息面不足（战意/轮换/临场）很容易“过热被穿”
            if confidence is not None and confidence >= 0.70 and abs(strength_diff) >= 15:
                add_score('knowledge_score', 'historical_patterns', 5.0, "强热门需防过热")

        # 2.5. 【新增】战意风险：弱势方抢分刚性明显强于热门方时，提升冷门警报
        motivation_risk = self._score_motivation_risk(
            match_intelligence=match_intelligence,
            strength_diff=strength_diff,
            predicted_outcome=predicted_outcome,
        )
        if motivation_risk.get('available') and motivation_risk.get('score', 0.0) > 0.0:
            add_score('context_score', 'motivation', min(18.0, float(motivation_risk.get('score') or 0.0)))
            for factor in motivation_risk.get('factors') or []:
                text = str(factor or '').strip()
                if text and text not in factors:
                    tagged = f"[战意] {text}"
                    add_factor(tagged)
                    self._record_breakdown_module(
                        breakdown,
                        category='context',
                        module_key='motivation',
                        score=0.0,
                        factor=tagged,
                    )
        
        # 3. 伤病因素
        if home_strength.get('injured_count', 0) >= 3:
            add_score('base_score', 'injury_absence', 20.0, f"{home_team}伤病严重({home_strength['injured_count']}人)")
        elif home_strength.get('injured_count', 0) >= 2:
            add_score('base_score', 'injury_absence', 10.0, f"{home_team}伤病偏多({home_strength['injured_count']}人)")
        
        if away_strength.get('injured_count', 0) >= 3:
            add_score('base_score', 'injury_absence', 20.0, f"{away_team}伤病严重({away_strength['injured_count']}人)")
        elif away_strength.get('injured_count', 0) >= 2:
            add_score('base_score', 'injury_absence', 10.0, f"{away_team}伤病偏多({away_strength['injured_count']}人)")
        
        # 4. 核心球员缺席
        if not home_strength.get('key_players_available', True):
            add_score('base_score', 'key_player_absence', 25.0, f"{home_team}核心球员缺席")
        
        if not away_strength.get('key_players_available', True):
            add_score('base_score', 'key_player_absence', 25.0, f"{away_team}核心球员缺席")

        # 5. 历史相似赔率参考
        if (historical_odds_reference and historical_odds_reference.get('available')
                and (historical_odds_reference.get('support') or {}).get(
                    'probability_adjustment_authorized') is True):
            summary = historical_odds_reference.get('summary', {})
            sample_size = summary.get('sample_size', 0)
            cold_rate = summary.get('cold_result_rate', 0.0)
            result_rates = summary.get('result_rates', {})

            if sample_size >= 3:
                add_score('market_score', 'historical_odds', min(15.0, cold_rate * 25.0))
                if cold_rate >= 0.4:
                    factor = f"相似赔率冷门占比高({cold_rate:.0%})"
                    add_factor(factor)
                    self._record_breakdown_module(
                        breakdown,
                        category='market',
                        module_key='historical_odds',
                        score=0.0,
                        factor=factor,
                    )

                if predicted_outcome:
                    reverse_rate = 1.0 - result_rates.get(predicted_outcome, 0.0)
                    if reverse_rate >= 0.6:
                        add_score('market_score', 'historical_odds', min(10.0, reverse_rate * 10.0), f"相似赔率反向结果偏多({reverse_rate:.0%})")

        laliga_home_pump_trap = self._detect_laliga_home_pump_away_over_trap(
            league_code=league_code,
            predicted_outcome=predicted_outcome,
            asian_handicap=asian_handicap,
            european_odds=european_odds,
            over_under_odds=over_under_odds,
        )
        if laliga_home_pump_trap.get('detected'):
            add_score(
                'market_score',
                'laliga_home_pump_away_over_trap',
                30.0,
                '[西甲反打盘] 主赔深压+升盘高水+大小球升盘，防客胜大球尾部',
            )
        
        # 6. 【新增】强队实力指数与让步数据不匹配分析
        if asian_handicap or european_odds:
            mismatch_analysis = self.analyze_handicap_vs_strength(
                home_team=home_team,
                away_team=away_team,
                strength_diff=strength_diff,
                asian_handicap=asian_handicap,
                european_odds=european_odds
            )
            
            if mismatch_analysis.get('mismatch_detected'):
                gap = mismatch_analysis.get('gap', 0)
                level = mismatch_analysis.get('mismatch_level', '低')
                
                # 根据不匹配程度增加爆冷指数
                if level == '高':
                    add_score('market_score', 'market_mismatch', min(35, gap))
                elif level == '中':
                    add_score('market_score', 'market_mismatch', min(20, gap))
                else:
                    add_score('market_score', 'market_mismatch', min(10, gap))
                    
                # 添加不匹配因素到列表
                warning_factors = mismatch_analysis.get('warning_factors', [])
                for factor in warning_factors:
                    if factor not in factors:
                        tagged = f"[实力-盘口不匹配] {factor}"
                        add_factor(tagged)
                        self._record_breakdown_module(
                            breakdown,
                            category='market',
                            module_key='market_mismatch',
                            score=0.0,
                            factor=tagged,
                        )

        # 7. 【新增】爆冷案例库知识检索（相似案例 Top-K），用于解释与复盘
        knowledge = {'available': False, 'top_cases': [], 'hint': ''}
        try:
            league_name = (self.league_config.get(league_code, {}) or {}).get('name', league_code)
            top_cases = self._find_similar_cases(
                league_name=league_name,
                strength_diff=strength_diff,
                asian_handicap=asian_handicap,
                european_odds=european_odds,
                mismatch_analysis=mismatch_analysis,
                top_k=3,
            )
            if top_cases:
                knowledge['available'] = True
                knowledge['top_cases'] = top_cases
                best = top_cases[0]
                # One-line hint for schedule write-back.
                hint_bits = []
                if best.get('upset_level'):
                    hint_bits.append(str(best['upset_level']))
                if best.get('upset_type') and best['upset_type'] != '无':
                    hint_bits.append(str(best['upset_type']))
                knowledge['hint'] = f"{best.get('home_team','')}vs{best.get('away_team','')}({','.join(hint_bits)})".strip('()')

                # Conservative boost: only when similarity is reasonably high and the case is a real upset.
                if float(best.get('score') or 0.0) >= 0.55 and best.get('upset_level') not in ('微弱爆冷', ''):
                    add_score('knowledge_score', 'case_knowledge', min(8.0, float(best.get('score') or 0.0) * 8.0), f"[案例库] 相似案例:{knowledge['hint']} s={best.get('score')}")
        except Exception:
            # Keep prediction robust; knowledge is best-effort.
            knowledge = {'available': False, 'top_cases': [], 'hint': ''}

        euro_upset_similarity = {'available': False, 'reason': 'not_evaluated', 'sample_size': 0, 'top_cases': []}
        try:
            euro_upset_similarity = self._build_euro_upset_similarity(
                league_name=league_name,
                european_odds=european_odds,
                predicted_outcome=predicted_outcome,
                top_k=5,
            )
            if euro_upset_similarity.get('available'):
                action = str(euro_upset_similarity.get('recommended_action') or '')
                dominant = str(euro_upset_similarity.get('dominant_outcome') or '')
                sample_size = int(euro_upset_similarity.get('sample_size') or 0)
                dominant_rate = float(euro_upset_similarity.get('dominant_rate') or 0.0)
                avg_similarity = float(euro_upset_similarity.get('avg_similarity') or 0.0)
                if action == 'hedge':
                    boost = min(12.0, 4.0 + sample_size * 1.2 + max(0.0, avg_similarity - 0.68) * 10.0)
                    add_score(
                        'knowledge_score',
                        'euro_upset_similarity',
                        boost,
                        f"[欧赔相似盘] 历史冷门样本更偏{dominant}({dominant_rate:.0%}, n={sample_size})",
                    )
                elif action == 'follow':
                    add_factor(str(euro_upset_similarity.get('hint') or '结构化欧赔相似盘支持当前方向'))
                    self._record_breakdown_module(
                        breakdown,
                        category='knowledge',
                        module_key='euro_upset_similarity',
                        score=0.0,
                        factor=str(euro_upset_similarity.get('hint') or ''),
                    )
        except Exception as exc:
            euro_upset_similarity = {'available': False, 'reason': f'error:{type(exc).__name__}', 'sample_size': 0, 'top_cases': []}
        
        # 确定爆冷等级
        raw_total_score = round(
            float(category_scores.get('base_score') or 0.0)
            + float(category_scores.get('context_score') or 0.0)
            + float(category_scores.get('market_score') or 0.0)
            + float(category_scores.get('knowledge_score') or 0.0),
            2,
        )
        upset_index = min(100, raw_total_score)
        upset_level = self._build_risk_level(upset_index)
        warning_level = self._build_warning_level(upset_level)
        breakdown = self._finalize_breakdown(
            breakdown,
            base_score=float(category_scores.get('base_score') or 0.0),
            context_score=float(category_scores.get('context_score') or 0.0),
            market_score=float(category_scores.get('market_score') or 0.0),
            knowledge_score=float(category_scores.get('knowledge_score') or 0.0),
        )
        
        result = {
            'index': upset_index,
            'level': upset_level,
            'warning_level': warning_level,
            'similar_cases_count': len(similar_cases),
            'factors': factors,
            'risk_score_detail': {
                'base_score': round(float(category_scores.get('base_score') or 0.0), 2),
                'context_score': round(float(category_scores.get('context_score') or 0.0), 2),
                'market_score': round(float(category_scores.get('market_score') or 0.0), 2),
                'knowledge_score': round(float(category_scores.get('knowledge_score') or 0.0), 2),
                'total_score': raw_total_score,
                'capped_score': upset_index,
                'level': upset_level,
            },
            'risk_breakdown': breakdown,
            'historical_odds_reference': historical_odds_reference,
            'motivation_risk': motivation_risk,
            'handicap_strength_mismatch': mismatch_analysis,
            'laliga_home_pump_away_over_trap': laliga_home_pump_trap,
            'case_knowledge': knowledge,
            'euro_upset_similarity': euro_upset_similarity,
        }
        
        self.cache.set('assess_upset_potential', cache_params, result)
        return result
