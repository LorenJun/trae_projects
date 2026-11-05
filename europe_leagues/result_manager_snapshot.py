"""盘口快照定位与解析：按 match_id/队名找快照、快照上下文与总进球线来源。"""

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import json
from storage.frozen_inputs import open, is_dir, listdir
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
from result_manager_identity import _RMIdentityMixin


class _RMSnapshotMixin:

    def _snapshot_dirs_for_competition(self, league_code: str) -> List[str]:
        canonical = self._canonical_competition_code(league_code) or str(league_code or '').strip()
        aliases = SNAPSHOT_DIR_ALIASES.get(canonical, (canonical,) if canonical else tuple())
        dirs: List[str] = []
        for alias in aliases:
            candidate = os.path.join(self.base_dir, '.okooo-scraper', 'snapshots', alias)
            if candidate not in dirs:
                dirs.append(candidate)
        return dirs

    @staticmethod
    def _snapshot_context_from_path(snapshot_path: str) -> tuple[str, str]:
        normalized = os.path.normpath(str(snapshot_path or '').strip())
        if not normalized:
            return '', ''
        parts = normalized.split(os.sep)
        if 'snapshots' not in parts:
            return '', ''
        index = parts.index('snapshots')
        dir_name = parts[index + 1] if index + 1 < len(parts) else ''
        return dir_name, _RMIdentityMixin._canonical_competition_code(dir_name)

    def _find_snapshot_file_by_match_id(self, league_code: str, match_id: str) -> tuple[str, Optional[Dict[str, Any]]]:
        wanted_id = str(match_id or '').strip()
        if not wanted_id:
            return '', None
        for snap_dir in self._snapshot_dirs_for_competition(league_code):
            if not is_dir(snap_dir):
                continue
            for name in sorted(listdir(snap_dir)):
                if not name.endswith('.json'):
                    continue
                file_path = os.path.join(snap_dir, name)
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        payload = json.load(f)
                except Exception:
                    continue
                if str(payload.get('match_id') or '').strip() == wanted_id:
                    return file_path, payload
        return '', None

    def _find_snapshot_file_by_teams(
        self, league_code: str, home_team: str, away_team: str, match_date: str = ''
    ) -> tuple[str, Optional[Dict[str, Any]]]:
        home = str(home_team or '').strip()
        away = str(away_team or '').strip()
        if not home or not away:
            return '', None
        wanted_date = str(match_date or '').strip()
        for snap_dir in self._snapshot_dirs_for_competition(league_code):
            if not is_dir(snap_dir):
                continue
            for name in sorted(listdir(snap_dir)):
                if not name.endswith('.json'):
                    continue
                file_path = os.path.join(snap_dir, name)
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        payload = json.load(f)
                except Exception:
                    continue
                if (str(payload.get('home_team') or '').strip() == home
                        and str(payload.get('away_team') or '').strip() == away):
                    if wanted_date and str(payload.get('match_date') or '').strip() != wanted_date:
                        continue
                    return file_path, payload
        return '', None

    @staticmethod
    def _snapshot_totals_line_source(snapshot: Optional[Dict[str, Any]]) -> str:
        if not isinstance(snapshot, dict):
            return ''
        totals = snapshot.get('大小球') if isinstance(snapshot.get('大小球'), dict) else {}
        for source_name, source_key in (('snapshot_final', 'final'), ('snapshot_initial', 'initial')):
            block = totals.get(source_key) if isinstance(totals, dict) else None
            if not isinstance(block, dict):
                continue
            value = block.get('line')
            if value in (None, ''):
                value = block.get('盘口')
            try:
                parsed = float(value)
            except Exception:
                continue
            if 0.5 <= parsed <= 6.5:
                return source_name
        return ''

    def _load_snapshot_by_match_id(self, league_code: str, match_id: str) -> Optional[Dict[str, Any]]:
        if not league_code or not match_id:
            return None
        _path, payload = self._find_snapshot_file_by_match_id(league_code, match_id)
        return payload

    def _resolve_snapshot_for_result(self, result_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        league_code = result_data.get('league')
        if not league_code:
            return None
        candidate_ids = []
        for key in ('external_match_id', 'match_id', 'internal_match_id', 'teams_match_id'):
            value = str(result_data.get(key) or '').strip()
            if value and value not in candidate_ids:
                candidate_ids.append(value)
        external = first_valid_external_match_id(
            result_data.get('external_match_id'),
            result_data.get('match_id'),
        )
        if external and external not in candidate_ids:
            candidate_ids.insert(0, external)
        for mid in candidate_ids:
            _path, payload = self._find_snapshot_file_by_match_id(league_code, mid)
            if payload:
                return payload
        _path, payload = self._find_snapshot_file_by_teams(
            league_code,
            result_data.get('home_team'),
            result_data.get('away_team'),
            result_data.get('match_date') or '',
        )
        return payload

    def _get_snapshot_europe_odds(self, snapshot: Optional[Dict[str, Any]]) -> Optional[Dict[str, float]]:
        if not isinstance(snapshot, dict):
            return None
        europe = snapshot.get('欧赔') or {}
        final = europe.get('final') or {}
        initial = europe.get('initial') or {}
        result: Dict[str, float] = {}
        for prefix, data in (('final_', final), ('initial_', initial)):
            if not isinstance(data, dict):
                continue
            for key in ('home', 'draw', 'away'):
                try:
                    result[f'{prefix}{key}'] = float(data.get(key))
                except Exception:
                    continue
        return result or None

    def _get_actual_outcome_odds(self, actual_winner: str, snapshot: Optional[Dict[str, Any]]) -> float:
        odds = self._get_snapshot_europe_odds(snapshot) or {}
        key = f"final_{actual_winner}"
        if key in odds:
            return float(odds[key])
        if actual_winner == 'draw':
            return 3.0
        return 4.0
