"""概率工具规则；状态与可覆写回调由 UtilsContext 显式声明。"""

from __future__ import annotations
import math
from typing import Any, Dict, Optional, Tuple, Protocol, Callable


class UtilsContext(Protocol):
    _normalize_prob_dict: Callable[..., Any]


def _to_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        s = str(value).strip()
        if not s:
            return None
        return float(s)
    except Exception:
        return None


def _clamp_probability(value: float, lower: float = 0.0, upper: float = 0.99) -> float:
    return max(lower, min(upper, float(value)))


def _normalize_prob_dict(probabilities: Dict[str, Any]) -> Dict[str, float]:
    p_h = float(probabilities.get('home_win') or 0.0)
    p_d = float(probabilities.get('draw') or 0.0)
    p_a = float(probabilities.get('away_win') or 0.0)
    total = p_h + p_d + p_a
    if total <= 0:
        return {'home_win': 0.0, 'draw': 0.0, 'away_win': 0.0}
    return {'home_win': p_h / total, 'draw': p_d / total, 'away_win': p_a / total}


def _normalize_outcome_triplet(cls: type[UtilsContext], prob_map: Any) -> Dict[str, float]:
    if not isinstance(prob_map, dict):
        return {'home_win': 0.0, 'draw': 0.0, 'away_win': 0.0}
    home = float(prob_map.get('home_win') or 0.0)
    draw = float(prob_map.get('draw') or 0.0)
    away = float(prob_map.get('away_win') or 0.0)
    total = home + draw + away
    if total <= 0:
        return {'home_win': 0.0, 'draw': 0.0, 'away_win': 0.0}
    return {
        'home_win': home / total,
        'draw': draw / total,
        'away_win': away / total,
    }


def _apply_outcome_temperature_calibration(
    cls: type[UtilsContext],
    probabilities: Dict[str, Any],
    temperature: Any,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    normalized = cls._normalize_prob_dict(probabilities or {})
    diag: Dict[str, Any] = {
        'applied': False,
        'reason': 'neutral_temperature',
        'temperature': 1.0,
        'before': dict(normalized),
        'after': dict(normalized),
    }
    try:
        resolved_temperature = float(temperature)
    except (TypeError, ValueError):
        diag['reason'] = 'invalid_temperature'
        return normalized, diag
    if not math.isfinite(resolved_temperature) or resolved_temperature <= 0.0:
        diag['reason'] = 'invalid_temperature'
        return normalized, diag
    diag['temperature'] = round(resolved_temperature, 4)
    if abs(resolved_temperature - 1.0) < 1e-9:
        return normalized, diag

    exponent = 1.0 / resolved_temperature
    powered = {
        key: max(0.0, float(normalized.get(key) or 0.0)) ** exponent
        for key in ('home_win', 'draw', 'away_win')
    }
    calibrated = cls._normalize_prob_dict(powered)
    before_top = max(normalized, key=normalized.get)
    after_top = max(calibrated, key=calibrated.get)
    diag.update({
        'applied': True,
        'reason': 'temperature_scaling',
        'before_top': before_top,
        'after_top': after_top,
        'argmax_preserved': before_top == after_top,
        'after': dict(calibrated),
    })
    return calibrated, diag

