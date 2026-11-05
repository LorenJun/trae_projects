"""球队/联赛标识归一化、match_id 生成、赛事代码与显示名解析。"""

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import json
import logging
import os
import re
import sys
from copy import deepcopy
from datetime import datetime
from typing import Any, Dict, List, Optional
from agent_runtime_registry import get_runtime_profile
from collectors.aliasing import load_team_alias_map
from runtime.memory_samples import sync_prediction_memory_samples
from runtime.match_ids import first_valid_external_match_id, normalize_external_match_id
from runtime.paths import get_default_paths
from runtime.rag_store import sync_rag_index
from storage import AccuracyStatsStore, PredictionArchiveStore, TeamsMarkdownStore
from storage.ratings import RatingService
from domain.constants import strength_to_seed_rating
from domain.note_parsing import (
    parse_predicted_ou,
    parse_predicted_scores,
    parse_predicted_winner,
    parse_prediction_confidence,
    parse_score_to_winner,
)
from domain.team_strength import TeamStrengthService
from domain.writeback import build_prediction_note, normalize_existing_prediction_note, update_teams_md_prediction_notes
from result_manager_common import (
    LEAGUE_NAMES,
    LEAGUE_SHORT_NAMES,
    COMPETITION_ALIASES,
    SNAPSHOT_DIR_ALIASES,
    PREDICTED_WINNER_TEXT,
    logger,
)


class _RMIdentityMixin:

    def _load_team_alias_map(self) -> Dict[str, Dict[str, str]]:
        """Load team alias map as {league: {alias_or_name: canonical_name}}."""
        return load_team_alias_map(self.base_dir)

    def _normalize_team_name(self, league_code: str, name: str) -> str:
        raw_name = (name or '').strip()
        if not raw_name:
            return ''
        league_map = self.team_alias_map.get(league_code, {})
        return league_map.get(raw_name, raw_name)

    def _teams_md_path(self, league_code: str) -> str:
        return self.teams_store.path_for_league(league_code)

    def _match_id_for_teams_row(self, league_code: str, match_date: str, home_team: str, away_team: str) -> str:
        return f"{league_code}_{match_date.replace('-', '')}_{home_team}_{away_team}"

    def _find_existing_teams_match_id(self, league_code: str, match_date: str, home_team: str, away_team: str) -> str:
        if league_code not in LEAGUE_NAMES:
            return ''
        path = self._teams_md_path(league_code)
        if not os.path.exists(path):
            return ''
        normalized_date = str(match_date or '').strip()
        normalized_home = self._normalize_team_name(league_code, home_team)
        normalized_away = self._normalize_team_name(league_code, away_team)
        if not (normalized_date and normalized_home and normalized_away):
            return ''
        try:
            lines = self.teams_store.read_lines(league_code)
        except Exception:
            return ''
        for line in lines:
            if not line.strip().startswith('|'):
                continue
            cols = [c.strip() for c in line.strip().strip('|').split('|')]
            if len(cols) != 6:
                continue
            row_date, _row_time, row_home, _score_text, row_away, _note = cols
            if row_date != normalized_date:
                continue
            if self._normalize_team_name(league_code, row_home) != normalized_home:
                continue
            if self._normalize_team_name(league_code, row_away) != normalized_away:
                continue
            return self._match_id_for_teams_row(league_code, row_date, row_home, row_away)
        return ''

    def _runtime_only_match_id(self, external_match_id: str, league_code: str, match_date: str, home_team: str, away_team: str) -> str:
        explicit = str(external_match_id or '').strip()
        if explicit:
            return explicit
        return self._match_id_for_teams_row(league_code, match_date, home_team, away_team)

    @staticmethod
    def _canonical_competition_code(*values: Any) -> str:
        for value in values:
            raw = str(value or '').strip()
            if not raw:
                continue
            for code, aliases in COMPETITION_ALIASES.items():
                if raw == code or raw in aliases:
                    return code
        return ''

    @staticmethod
    def _competition_display_name(league_code: str) -> str:
        normalized = str(league_code or '').strip()
        canonical = _RMIdentityMixin._canonical_competition_code(normalized) or normalized
        return LEAGUE_SHORT_NAMES.get(canonical, canonical)

    @staticmethod
    def _result_text(actual_winner: Optional[str], actual_score: str) -> str:
        winner_text = PREDICTED_WINNER_TEXT.get(str(actual_winner or '').strip(), '')
        score_text = str(actual_score or '').strip()
        if winner_text and score_text:
            return f'{winner_text} {score_text}'
        return score_text or winner_text

    @staticmethod
    def _winner_key_from_text(value: str) -> Optional[str]:
        mapping = {
            '主胜': 'home',
            '平局': 'draw',
            '客胜': 'away',
            'home': 'home',
            'draw': 'draw',
            'away': 'away',
        }
        return mapping.get(str(value or '').strip())
