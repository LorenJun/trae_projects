"""League model profile resolver.

集中管理各联赛默认的模型画像（xG 队力融合、近期 λ、策略族与诊断元数据）。
设计原则：
- league_code 必须保持真实联赛代码，不承载实验/路由含义；
- profile_id / profile_version 只做诊断元数据；
- default + per-league 深合并，便于后续继续扩展更多画像字段。
"""

from __future__ import annotations
from storage.frozen_inputs import exists, read_text

import json
from pathlib import Path
from typing import Any, Dict, Optional


class LeagueModelProfileResolver:
    DEFAULT_CONFIG: Dict[str, Any] = {
        'default': {
            'profile_id': 'default_shared_v1',
            'profile_version': 1,
            'strategy_family': 'standard',
            'xg_strength_weight': 0.0,
            'lambda_recent_form_weight': 0.0,
        }
    }

    def __init__(self, base_dir: Optional[str] = None):
        self.base_dir = Path(base_dir).resolve() if base_dir else Path(__file__).resolve().parent.parent
        self.path = self.base_dir / 'config' / 'league_model_profiles.json'
        self.config = self._load_config()

    @classmethod
    def _deep_merge_dict(cls, base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
        merged = dict(base or {})
        for key, value in (override or {}).items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = cls._deep_merge_dict(merged.get(key) or {}, value)
            else:
                merged[key] = value
        return merged

    def _load_config(self) -> Dict[str, Any]:
        config = dict(self.DEFAULT_CONFIG)
        if not exists(self.path):
            return config
        try:
            payload = json.loads(read_text(self.path, encoding='utf-8'))
        except Exception:
            return config
        if not isinstance(payload, dict):
            return config
        return self._deep_merge_dict(config, payload)

    def resolve(self, league_code: str) -> Dict[str, Any]:
        from storage.frozen_inputs import observed_reads, snapshot_state
        config = self._load_config() if snapshot_state() or observed_reads() is not None else self.config
        code = str(league_code or '').strip()
        default_profile = config.get('default') if isinstance(config.get('default'), dict) else {}
        league_profile = config.get(code) if isinstance(config.get(code), dict) else {}
        merged = self._deep_merge_dict(default_profile, league_profile)
        merged['league_code'] = code
        if 'profile_id' not in merged or not str(merged.get('profile_id') or '').strip():
            merged['profile_id'] = f'{code or "unknown"}_shared_v1'
        if 'profile_version' not in merged:
            merged['profile_version'] = 1
        if 'strategy_family' not in merged or not str(merged.get('strategy_family') or '').strip():
            merged['strategy_family'] = 'standard'
        try:
            merged['xg_strength_weight'] = float(merged.get('xg_strength_weight') or 0.0)
        except (TypeError, ValueError):
            merged['xg_strength_weight'] = 0.0
        try:
            merged['lambda_recent_form_weight'] = float(merged.get('lambda_recent_form_weight') or 0.0)
        except (TypeError, ValueError):
            merged['lambda_recent_form_weight'] = 0.0
        try:
            rho_override = merged.get('rho_override')
            merged['rho_override'] = None if rho_override in (None, '') else float(rho_override)
        except (TypeError, ValueError):
            merged['rho_override'] = None
        try:
            calibration_rho_override = merged.get('calibration_rho_override')
            merged['calibration_rho_override'] = None if calibration_rho_override in (None, '') else float(calibration_rho_override)
        except (TypeError, ValueError):
            merged['calibration_rho_override'] = None
        try:
            score_rho_override = merged.get('score_rho_override')
            merged['score_rho_override'] = None if score_rho_override in (None, '') else float(score_rho_override)
        except (TypeError, ValueError):
            merged['score_rho_override'] = None
        score_rescale_mode = merged.get('score_rescale_mode')
        merged['score_rescale_mode'] = str(score_rescale_mode).strip() if str(score_rescale_mode or '').strip() else 'current'
        score_distribution_profile = merged.get('score_distribution_profile')
        merged['score_distribution_profile'] = score_distribution_profile if isinstance(score_distribution_profile, dict) else {}
        return merged
