"""策略配置规则；状态与可覆写回调由 PolicyContext 显式声明。"""

from __future__ import annotations
import json
from storage.frozen_inputs import read_text
from typing import Any, Dict, Optional, Protocol, Callable
from pathlib import Path


class PolicyContext(Protocol):
    _merge_handicap_depth_confidence_policy: Callable[..., Any]
    _parse_handicap_depth_policy_leaf: Callable[..., Any]
    _parse_ou_policy_block: Callable[..., Any]
    base_dir: Path
    handicap_depth_confidence_policy: Dict[str, Any]
    ou_always_neutral: bool
    ou_min_conviction_margin: float
    ou_policy_overrides: Dict[str, Dict[str, Any]]


def _parse_ou_policy_block(block: Any) -> Dict[str, Any]:
    policy: Dict[str, Any] = {}
    if not isinstance(block, dict):
        return policy
    if isinstance(block.get("always_neutral"), bool):
        policy["always_neutral"] = block["always_neutral"]
    margin = block.get("min_conviction_margin")
    try:
        if margin is not None:
            margin = float(margin)
            if 0.0 <= margin <= 1.0:
                policy["min_conviction_margin"] = margin
    except (TypeError, ValueError):
        pass
    return policy


def _default_handicap_depth_confidence_policy() -> Dict[str, Any]:
    return {
        'default': {
            'level_ball': {
                'shared_shallow_draw_protection_enabled': True,
                'shared_shallow_draw_prob_min': 0.33,
                'shared_shallow_draw_top_gap_max': 0.03,
                'shared_shallow_draw_side_gap_max': 0.10,
                'shared_shallow_draw_market_gap_max': 0.45,
                'shared_shallow_draw_confidence_penalty': 0.03,
                'shared_deep_favorite_support_enabled': False,
            },
            'level_shallow': {
                'shared_shallow_draw_protection_enabled': True,
                'shared_shallow_draw_prob_min': 0.32,
                'shared_shallow_draw_top_gap_max': 0.025,
                'shared_shallow_draw_side_gap_max': 0.08,
                'shared_shallow_draw_market_gap_max': 0.40,
                'shared_shallow_draw_confidence_penalty': 0.025,
                'shared_deep_favorite_support_enabled': False,
            },
            'level_deep': {
                'shared_shallow_draw_protection_enabled': False,
                'shared_deep_favorite_support_enabled': True,
                'shared_deep_favorite_top_prob_min': 0.50,
                'shared_deep_favorite_top_gap_min': 0.10,
                'shared_deep_favorite_draw_prob_max': 0.30,
                'shared_deep_favorite_market_gap_min': 0.45,
                'shared_deep_favorite_confidence_bonus': 0.025,
                'shared_deep_favorite_skip_fragile_home': True,
            },
            'level_very_deep': {
                'shared_shallow_draw_protection_enabled': False,
                'shared_deep_favorite_support_enabled': True,
                'shared_deep_favorite_top_prob_min': 0.54,
                'shared_deep_favorite_top_gap_min': 0.12,
                'shared_deep_favorite_draw_prob_max': 0.28,
                'shared_deep_favorite_market_gap_min': 0.55,
                'shared_deep_favorite_confidence_bonus': 0.03,
                'shared_deep_favorite_skip_fragile_home': True,
            },
            'default': {
                'shared_shallow_draw_protection_enabled': False,
                'shared_deep_favorite_support_enabled': False,
            },
        },
        'by_league': {},
    }


def _parse_handicap_depth_policy_leaf(block: Any) -> Dict[str, Any]:
    if not isinstance(block, dict):
        return {}
    parsed: Dict[str, Any] = {}
    bool_fields = {
        'shared_shallow_draw_protection_enabled',
        'shared_deep_favorite_support_enabled',
        'shared_deep_favorite_skip_fragile_home',
    }
    float_fields = {
        'shared_shallow_draw_prob_min',
        'shared_shallow_draw_top_gap_max',
        'shared_shallow_draw_side_gap_max',
        'shared_shallow_draw_market_gap_max',
        'shared_shallow_draw_confidence_penalty',
        'shared_deep_favorite_top_prob_min',
        'shared_deep_favorite_top_gap_min',
        'shared_deep_favorite_draw_prob_max',
        'shared_deep_favorite_market_gap_min',
        'shared_deep_favorite_confidence_bonus',
    }
    for field in bool_fields:
        if isinstance(block.get(field), bool):
            parsed[field] = block[field]
    for field in float_fields:
        try:
            if block.get(field) is not None:
                parsed[field] = float(block[field])
        except (TypeError, ValueError):
            continue
    return parsed


def _merge_handicap_depth_confidence_policy(cls: type[PolicyContext], base: Dict[str, Any], override: Any) -> Dict[str, Any]:
    merged = {
        'default': {
            bucket: dict(values)
            for bucket, values in (base.get('default') or {}).items()
            if isinstance(values, dict)
        },
        'by_league': {
            league_code: {
                bucket: dict(values)
                for bucket, values in league_values.items()
                if isinstance(values, dict)
            }
            for league_code, league_values in (base.get('by_league') or {}).items()
            if isinstance(league_values, dict)
        },
    }
    if not isinstance(override, dict):
        return merged
    default_override = override.get('default')
    if isinstance(default_override, dict):
        for bucket, values in default_override.items():
            parsed = cls._parse_handicap_depth_policy_leaf(values)
            if parsed:
                merged['default'].setdefault(str(bucket), {}).update(parsed)
    by_league = override.get('by_league')
    if isinstance(by_league, dict):
        for league_code, league_override in by_league.items():
            if not isinstance(league_override, dict):
                continue
            league_key = str(league_code or '').strip()
            if not league_key:
                continue
            target = merged['by_league'].setdefault(league_key, {})
            for bucket, values in league_override.items():
                parsed = cls._parse_handicap_depth_policy_leaf(values)
                if parsed:
                    target.setdefault(str(bucket), {}).update(parsed)
    return merged


def _load_handicap_depth_confidence_policy(self: PolicyContext) -> None:
    config_path = self.base_dir / "config" / "prediction_policy.json"
    if not config_path.exists():
        return
    try:
        payload = json.loads(read_text(config_path, encoding="utf-8"))
    except Exception:
        return
    if not isinstance(payload, dict):
        return
    block = payload.get('handicap_depth_confidence')
    self.handicap_depth_confidence_policy = self._merge_handicap_depth_confidence_policy(
        self.handicap_depth_confidence_policy,
        block,
    )


def _resolve_handicap_depth_confidence_policy(self: PolicyContext, league_code: Optional[str], depth_bucket: str) -> Dict[str, Any]:
    bucket_key = str(depth_bucket or 'default').strip() or 'default'
    base_default = self.handicap_depth_confidence_policy.get('default', {})
    resolved = dict(base_default.get('default', {}))
    resolved.update(base_default.get(bucket_key, {}))
    league_key = str(league_code or '').strip()
    if league_key:
        league_block = self.handicap_depth_confidence_policy.get('by_league', {}).get(league_key, {})
        if isinstance(league_block, dict):
            resolved.update(league_block.get('default', {}))
            resolved.update(league_block.get(bucket_key, {}))
    return resolved


def _load_ou_policy(self: PolicyContext) -> None:
    """从 config/prediction_policy.json 读取大小球策略，覆盖默认值。

    文件缺失或字段非法时静默回退到类常量默认，保证无配置也能运行。
    识别字段（over_under 块）：
      - always_neutral: bool   → 是否恒定中性（方案 A）
      - min_conviction_margin: float → 闸门最小边际（仅 always_neutral=false 时生效）
      - by_league: {league_code: {...}} → 联赛级覆盖，允许世界杯与五大联赛采用不同策略
    """
    config_path = self.base_dir / "config" / "prediction_policy.json"
    if not config_path.exists():
        return
    try:
        payload = json.loads(read_text(config_path, encoding="utf-8"))
    except Exception:
        return
    if not isinstance(payload, dict):
        return
    ou_block = payload.get("over_under")
    if not isinstance(ou_block, dict):
        return
    base_policy = self._parse_ou_policy_block(ou_block)
    if "always_neutral" in base_policy:
        self.ou_always_neutral = bool(base_policy["always_neutral"])
    if "min_conviction_margin" in base_policy:
        self.ou_min_conviction_margin = float(base_policy["min_conviction_margin"])
    by_league = ou_block.get("by_league")
    if not isinstance(by_league, dict):
        return
    overrides: Dict[str, Dict[str, Any]] = {}
    for raw_league_code, override in by_league.items():
        league_code = str(raw_league_code or "").strip()
        if not league_code:
            continue
        parsed = self._parse_ou_policy_block(override)
        if parsed:
            overrides[league_code] = parsed
    self.ou_policy_overrides = overrides


def _resolve_ou_policy(self: PolicyContext, league_code: Optional[str] = None) -> Dict[str, Any]:
    policy = {
        "always_neutral": self.ou_always_neutral,
        "min_conviction_margin": self.ou_min_conviction_margin,
    }
    code = str(league_code or "").strip()
    if not code:
        return policy
    override = self.ou_policy_overrides.get(code)
    if not isinstance(override, dict):
        return policy
    resolved = dict(policy)
    resolved.update(override)
    return resolved

