"""Market policy resolver.

集中管理联赛级盘口专用元数据与输出层推荐（仍不直接改动主预测行为）。
设计原则：
- default + per-league 深合并，便于后续继续扩展更多市场字段；
- policy_id / policy_version 只做诊断与输出标签；
- resolver 负责解析配置、匹配 tier + 盘口深度，并生成稳定的输出层推荐元数据。
"""

from __future__ import annotations

import json
from storage.frozen_inputs import read_text
from pathlib import Path
from typing import Any, Dict, List, Optional


class MarketPolicyResolver:
    DEFAULT_CONFIG: Dict[str, Any] = {
        'default': {
            'policy_id': 'market-default-v1',
            'policy_version': 1,
            'strong_teams': [],
            'rules': [],
            'downgrade_rules': [],
            'market_specialization': {
                'enabled': False,
                'grade': 'standard',
                'market_style': 'balanced',
                'primary_market': '1x2',
                'secondary_markets': [],
                'tags': [],
            },
        }
    }

    def __init__(self, base_dir: Optional[str] = None):
        self.base_dir = Path(base_dir).resolve() if base_dir else Path(__file__).resolve().parent.parent
        self.path = self.base_dir / 'config' / 'market_policy.json'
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
        if not self.path.exists():
            return config
        try:
            payload = json.loads(read_text(self.path, encoding='utf-8'))
        except Exception:
            return config
        if not isinstance(payload, dict):
            return config
        return self._deep_merge_dict(config, payload)

    @staticmethod
    def _normalize_str_list(value: Any) -> List[str]:
        return [
            str(item).strip()
            for item in (value or [])
            if str(item).strip()
        ]

    @classmethod
    def _normalize_rule(cls, payload: Any) -> Dict[str, Any]:
        data = payload if isinstance(payload, dict) else {}
        normalized = {
            'id': str(data.get('id') or '').strip(),
            'priority': 0,
            'tier': str(data.get('tier') or '').strip(),
            'handicap_buckets': cls._normalize_str_list(data.get('handicap_buckets')),
            'grade': str(data.get('grade') or '').strip(),
            'primary_market': str(data.get('primary_market') or '').strip(),
            'secondary_markets': cls._normalize_str_list(data.get('secondary_markets')),
            'note': str(data.get('note') or '').strip(),
            'avoid': bool(data.get('avoid')),
            'caution': bool(data.get('caution')),
        }
        try:
            normalized['priority'] = int(data.get('priority') or 0)
        except (TypeError, ValueError):
            normalized['priority'] = 0
        return normalized

    @staticmethod
    def _normalize_market_specialization(payload: Any) -> Dict[str, Any]:
        data = payload if isinstance(payload, dict) else {}
        enabled = bool(data.get('enabled'))
        grade = str(data.get('grade') or 'standard').strip() or 'standard'
        market_style = str(data.get('market_style') or 'balanced').strip() or 'balanced'
        primary_market = str(data.get('primary_market') or '1x2').strip() or '1x2'
        secondary_markets = [
            str(item).strip()
            for item in (data.get('secondary_markets') or [])
            if str(item).strip()
        ]
        tags = [
            str(item).strip()
            for item in (data.get('tags') or [])
            if str(item).strip()
        ]
        summary = str(data.get('summary') or '').strip()
        normalized = {
            'enabled': enabled,
            'grade': grade,
            'market_style': market_style,
            'primary_market': primary_market,
            'secondary_markets': secondary_markets,
            'tags': tags,
        }
        if summary:
            normalized['summary'] = summary
        return normalized

    @staticmethod
    def classify_tier(*, home_team: str, away_team: str, strong_teams: List[str]) -> str:
        strong_set = {str(team).strip() for team in (strong_teams or []) if str(team).strip()}
        home_is_strong = str(home_team or '').strip() in strong_set
        away_is_strong = str(away_team or '').strip() in strong_set
        if home_is_strong and not away_is_strong:
            return 'strong_home'
        if away_is_strong and not home_is_strong:
            return 'strong_away'
        if not home_is_strong and not away_is_strong:
            return 'mid_lower_clash'
        return 'strong_vs_strong'

    @staticmethod
    def _season_id(match_date: str) -> str:
        try:
            year, month, _day = (int(part) for part in str(match_date or '').split('-')[:3])
        except (TypeError, ValueError):
            return 'unknown'
        start = year if month >= 7 else year - 1
        return f'{start}-{str(start + 1)[-2:]}'

    @staticmethod
    def _valid_percentile(value: Any) -> Optional[float]:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if 0.0 <= number <= 1.0 else None

    @classmethod
    def _dynamic_team_status(
        cls,
        *,
        team_name: str,
        static_teams: List[str],
        strength: Optional[Dict[str, Any]],
        dynamic: Optional[Dict[str, Any]],
        threshold: float,
    ) -> Dict[str, Any]:
        evidence: List[Dict[str, Any]] = []
        strength_data = strength if isinstance(strength, dict) else {}
        dynamic_data = dynamic if isinstance(dynamic, dict) else {}
        for source, value in (
            ('strength_percentile', strength_data.get('strength_percentile')),
            ('elo_percentile', dynamic_data.get('elo_percentile')),
            ('points_percentile', dynamic_data.get('points_percentile')),
        ):
            percentile = cls._valid_percentile(value)
            if percentile is not None:
                evidence.append({'source': source, 'percentile': round(percentile, 4)})
        if evidence:
            combined = sum(item['percentile'] for item in evidence) / len(evidence)
            return {
                'team': str(team_name or '').strip(),
                'is_strong': combined >= threshold,
                'source': 'dynamic_percentile',
                'confidence': 'high' if len(evidence) >= 2 else 'medium',
                'combined_percentile': round(combined, 4),
                'threshold': round(threshold, 4),
                'evidence': evidence,
            }
        static = str(team_name or '').strip() in {
            str(team).strip() for team in (static_teams or []) if str(team).strip()
        }
        return {
            'team': str(team_name or '').strip(),
            'is_strong': static,
            'source': 'static_fallback',
            'confidence': 'low',
            'combined_percentile': None,
            'threshold': round(threshold, 4),
            'evidence': [],
        }

    def resolve(self, league_code: str) -> Dict[str, Any]:
        code = str(league_code or '').strip()
        default_policy = self.config.get('default') if isinstance(self.config.get('default'), dict) else {}
        league_policy = self.config.get(code) if isinstance(self.config.get(code), dict) else {}
        merged = self._deep_merge_dict(default_policy, league_policy)
        resolved = {
            'league_code': code,
            'policy_id': str(merged.get('policy_id') or f'{code or "unknown"}-market-v1').strip() or 'market-default-v1',
            'policy_version': 1,
            'strong_teams': self._normalize_str_list(merged.get('strong_teams')),
            'rules': [self._normalize_rule(item) for item in (merged.get('rules') or []) if isinstance(item, dict)],
            'downgrade_rules': [self._normalize_rule(item) for item in (merged.get('downgrade_rules') or []) if isinstance(item, dict)],
            'market_specialization': self._normalize_market_specialization(merged.get('market_specialization')),
        }
        try:
            resolved['policy_version'] = int(merged.get('policy_version') or 1)
        except (TypeError, ValueError):
            resolved['policy_version'] = 1
        return resolved

    @staticmethod
    def _matches_rule(rule: Dict[str, Any], *, tier: str, handicap_bucket: str) -> bool:
        if str(rule.get('tier') or '').strip() != str(tier or '').strip():
            return False
        buckets = {str(item).strip() for item in (rule.get('handicap_buckets') or []) if str(item).strip()}
        return str(handicap_bucket or '').strip() in buckets if buckets else False

    def apply_match_context(
        self,
        *,
        league_code: str,
        home_team: str,
        away_team: str,
        handicap_bucket: str,
        match_date: str = '',
        home_strength: Optional[Dict[str, Any]] = None,
        away_strength: Optional[Dict[str, Any]] = None,
        dynamic_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        resolved = self.resolve(league_code)
        dynamic_payload = dynamic_context if isinstance(dynamic_context, dict) else {}
        try:
            threshold = float(dynamic_payload.get('strong_percentile_threshold', 0.75))
        except (TypeError, ValueError):
            threshold = 0.75
        threshold = max(0.5, min(0.95, threshold))
        home_status = self._dynamic_team_status(
            team_name=home_team,
            static_teams=resolved.get('strong_teams') or [],
            strength=home_strength,
            dynamic=dynamic_payload.get('home'),
            threshold=threshold,
        )
        away_status = self._dynamic_team_status(
            team_name=away_team,
            static_teams=resolved.get('strong_teams') or [],
            strength=away_strength,
            dynamic=dynamic_payload.get('away'),
            threshold=threshold,
        )
        if home_status['is_strong'] and not away_status['is_strong']:
            tier = 'strong_home'
        elif away_status['is_strong'] and not home_status['is_strong']:
            tier = 'strong_away'
        elif home_status['is_strong'] and away_status['is_strong']:
            tier = 'strong_vs_strong'
        else:
            tier = 'mid_lower_clash'
        matched_rule = None
        for rule in sorted(resolved.get('rules') or [], key=lambda item: (-int(item.get('priority') or 0), str(item.get('id') or ''))):
            if self._matches_rule(rule, tier=tier, handicap_bucket=handicap_bucket):
                matched_rule = rule
                break
        matched_downgrade = None
        for rule in sorted(resolved.get('downgrade_rules') or [], key=lambda item: (-int(item.get('priority') or 0), str(item.get('id') or ''))):
            if self._matches_rule(rule, tier=tier, handicap_bucket=handicap_bucket):
                matched_downgrade = rule
                break

        specialization = dict(resolved.get('market_specialization') or {})
        specialization.update({
            'tier': tier,
            'handicap_bucket': str(handicap_bucket or '').strip(),
            'matched_rule_id': str(matched_rule.get('id') or '') if isinstance(matched_rule, dict) else '',
            'matched_downgrade_rule_id': str(matched_downgrade.get('id') or '') if isinstance(matched_downgrade, dict) else '',
            'matched_rule_grade': str(matched_rule.get('grade') or '') if isinstance(matched_rule, dict) else '',
            'matched_rule_note': str(matched_rule.get('note') or '') if isinstance(matched_rule, dict) else '',
            'primary_market': str(matched_rule.get('primary_market') or specialization.get('primary_market') or '1x2') if isinstance(matched_rule, dict) else specialization.get('primary_market', '1x2'),
            'secondary_markets': list(matched_rule.get('secondary_markets') or specialization.get('secondary_markets') or []) if isinstance(matched_rule, dict) else list(specialization.get('secondary_markets') or []),
            'grade': str(matched_rule.get('grade') or specialization.get('grade') or 'standard') if isinstance(matched_rule, dict) else specialization.get('grade', 'standard'),
            'caution': bool(matched_downgrade.get('caution')) if isinstance(matched_downgrade, dict) else False,
            'avoid': bool(matched_downgrade.get('avoid')) if isinstance(matched_downgrade, dict) else False,
            'downgrade_note': str(matched_downgrade.get('note') or '') if isinstance(matched_downgrade, dict) else '',
            'dynamic_tier_profile': {
                'season': self._season_id(match_date),
                'home': home_status,
                'away': away_status,
                'confidence': (
                    'high'
                    if home_status['confidence'] == away_status['confidence'] == 'high'
                    else 'medium'
                    if 'medium' in {home_status['confidence'], away_status['confidence']}
                    else 'low'
                ),
                'static_fallback_used': (
                    home_status['source'] == 'static_fallback'
                    or away_status['source'] == 'static_fallback'
                ),
            },
        })
        resolved['market_specialization'] = specialization
        return resolved
