"""Presentation helpers shared by prediction persistence; no file writes."""
from typing import Any, Dict


def format_weight_changes(base_weights: Dict[str, Any], final_weights: Dict[str, Any]) -> str:
    deltas = []
    for model_name, final_value in (final_weights or {}).items():
        try:
            final_weight = float(final_value)
            base_weight = float((base_weights or {}).get(model_name, final_weight))
        except Exception:
            continue
        delta = final_weight - base_weight
        if abs(delta) < 0.003:
            continue
        deltas.append((abs(delta), model_name, base_weight, final_weight))
    if not deltas:
        return '默认权重附近'
    return ', '.join(
        f'{model_name} {base_weight:.1%}->{final_weight:.1%}'
        for _, model_name, base_weight, final_weight in sorted(deltas, reverse=True)[:2])


def format_league_learning_summary(cls, result: Dict[str, Any]) -> str:
    applied_weights = result.get('applied_weights') if isinstance(result.get('applied_weights'), dict) else {}
    if not applied_weights:
        return ''
    total_predictions = int(applied_weights.get('league_total_predictions', 0) or 0)
    if total_predictions <= 0:
        return ''
    win_accuracy = float(applied_weights.get('league_win_accuracy', 0.0) or 0.0)
    score_accuracy = float(applied_weights.get('league_score_accuracy', 0.0) or 0.0)
    ou_accuracy = float(applied_weights.get('league_ou_accuracy', 0.0) or 0.0)
    league_weight_factor = float(applied_weights.get('league_weight_factor', 1.0) or 1.0)
    base_weights = applied_weights.get('base_weights') if isinstance(applied_weights.get('base_weights'), dict) else {}
    final_weights = applied_weights.get('final_weights') if isinstance(applied_weights.get('final_weights'), dict) else {}
    change_summary = cls._format_weight_changes(base_weights, final_weights)
    reason = str(applied_weights.get('weight_reason') or '').strip()
    accuracy_summary = (
        f'样本{total_predictions} | 胜平负{win_accuracy:.1f}%/比分{score_accuracy:.1f}%/大小球{ou_accuracy:.1f}%')
    if applied_weights.get('model_accuracy_source') == 'frozen_verified_prematch_measured':
        accuracy_summary = f'认证赛前配对样本{total_predictions} | 胜平负{win_accuracy:.1f}% | 比分/大小球未独立测量'
    weight_summary = f'联赛权重{league_weight_factor:.3f} | 调权:{change_summary}'
    return f'{accuracy_summary} | {weight_summary}' + (f' | {reason}' if reason else '')


def fmt_num(value: Any, digits: int = 2) -> str:
    try:
        return f'{float(value):.{digits}f}'
    except Exception:
        return '?'


def format_memory_market_changes(self, result: Dict[str, Any]) -> str:
    source = result.get('market_snapshot')
    if not isinstance(source, dict):
        source = {}
    if not source and isinstance(result.get('full_prediction'), dict):
        source = result['full_prediction'].get('market_snapshot') or {}
    from domain.market_water import normalize_market_water
    source = normalize_market_water(source)
    parts: list[str] = []
    euro = source.get('欧赔') if isinstance(source.get('欧赔'), dict) else {}
    euro_initial = euro.get('initial') if isinstance(euro.get('initial'), dict) else {}
    euro_final = euro.get('final') if isinstance(euro.get('final'), dict) else {}
    if euro_initial or euro_final:
        parts.append(
            '欧值 '
            f"{self._fmt_num(euro_initial.get('home'))}/{self._fmt_num(euro_initial.get('draw'))}/{self._fmt_num(euro_initial.get('away'))}"
            '->'
            f"{self._fmt_num(euro_final.get('home'))}/{self._fmt_num(euro_final.get('draw'))}/{self._fmt_num(euro_final.get('away'))}")
    asian = source.get('亚值') if isinstance(source.get('亚值'), dict) else {}
    asian_initial = asian.get('initial') if isinstance(asian.get('initial'), dict) else {}
    asian_final = asian.get('final') if isinstance(asian.get('final'), dict) else {}
    if asian_initial or asian_final:
        parts.append(
            '亚盘(小数赔率) '
            f"{asian_initial.get('handicap_text') or '?'} {self._fmt_num(asian_initial.get('home_water'))}/{self._fmt_num(asian_initial.get('away_water'))}"
            '->'
            f"{asian_final.get('handicap_text') or '?'} {self._fmt_num(asian_final.get('home_water'))}/{self._fmt_num(asian_final.get('away_water'))}")
    totals = source.get('大小球') if isinstance(source.get('大小球'), dict) else {}
    totals_initial = totals.get('initial') if isinstance(totals.get('initial'), dict) else {}
    totals_final = totals.get('final') if isinstance(totals.get('final'), dict) else {}
    if totals_initial or totals_final:
        parts.append(
            '大小 '
            f"{self._fmt_num(totals_initial.get('line'))} {self._fmt_num(totals_initial.get('over'))}/{self._fmt_num(totals_initial.get('under'))}"
            '->'
            f"{self._fmt_num(totals_final.get('line'))} {self._fmt_num(totals_final.get('over'))}/{self._fmt_num(totals_final.get('under'))}")
    kelly = source.get('凯利') if isinstance(source.get('凯利'), dict) else {}
    kelly_initial = kelly.get('initial') if isinstance(kelly.get('initial'), dict) else {}
    kelly_final = kelly.get('final') if isinstance(kelly.get('final'), dict) else {}
    if kelly_initial or kelly_final:
        parts.append(
            '凯利 '
            f"{self._fmt_num(kelly_initial.get('home'))}/{self._fmt_num(kelly_initial.get('draw'))}/{self._fmt_num(kelly_initial.get('away'))}"
            '->'
            f"{self._fmt_num(kelly_final.get('home'))}/{self._fmt_num(kelly_final.get('draw'))}/{self._fmt_num(kelly_final.get('away'))}")
    return ' | '.join(parts) if parts else '盘口变化待补齐'
