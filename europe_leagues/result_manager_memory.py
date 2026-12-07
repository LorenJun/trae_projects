"""滚动记忆条目：预测前缀匹配、赛果回填记忆条目、记忆待回填对账。"""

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


class _RMMemoryMixin:

    def _memory_entry_prefixes_for_prediction(self, prediction_data: Dict[str, Any], archive: Optional[Dict[str, Dict[str, Any]]] = None) -> List[str]:
        from domain.persistence import PredictionPersistenceService

        prefixes: List[str] = []
        entry_keys, _ = PredictionPersistenceService._memory_identity_aliases(prediction_data)
        for entry_key in sorted(entry_keys):
            prefix = f"- [{entry_key}]"
            if prefix not in prefixes:
                prefixes.append(prefix)

        archive_payload = archive if isinstance(archive, dict) else self._load_prediction_archive()
        external_match_id = first_valid_external_match_id(prediction_data.get('external_match_id'))
        if not external_match_id:
            return prefixes

        for archived in archive_payload.values():
            if not isinstance(archived, dict):
                continue
            candidates = {
                normalize_external_match_id(archived.get('match_id')),
                normalize_external_match_id(archived.get('external_match_id')),
            }
            full_prediction = archived.get('full_prediction')
            if isinstance(full_prediction, dict):
                candidates.add(normalize_external_match_id(full_prediction.get('match_id')))
                candidates.add(normalize_external_match_id(full_prediction.get('external_match_id')))
            candidates.discard('')
            if external_match_id not in candidates:
                continue
            archived_entry_keys, _ = PredictionPersistenceService._memory_identity_aliases(archived)
            for entry_key in sorted(archived_entry_keys):
                prefix = f"- [{entry_key}]"
                if prefix not in prefixes:
                    prefixes.append(prefix)
        return prefixes

    def _update_memory_result_entry(self, prediction_data: Dict[str, Any]) -> Dict[str, Any]:
        return self._update_memory_result_entries([prediction_data])[0]

    def _update_memory_result_entries(self, predictions, archive=None):
        """Prepare aliases once, then read/render/replace MEMORY in one transaction."""
        from storage._textio import text_transaction
        from domain.persistence import PredictionPersistenceService
        archive = archive if isinstance(archive, dict) else self._load_prediction_archive()
        index = {}
        for archived in archive.values():
            if not isinstance(archived, dict):
                continue
            full = archived.get("full_prediction")
            full = full if isinstance(full, dict) else {}
            for value in (archived.get("match_id"), archived.get("external_match_id"),
                          full.get("match_id"), full.get("external_match_id")):
                key = normalize_external_match_id(value)
                if key:
                    index.setdefault(key, []).append(archived)
        prepared = []
        for prediction in predictions:
            external = first_valid_external_match_id(prediction.get("external_match_id"),
                                                      prediction.get("match_id"))
            related = {str(i): row for i, row in enumerate(index.get(external, []))}
            prefixes = self._memory_entry_prefixes_for_prediction(prediction, archive=related)
            prepared.append((prediction, prefixes))
        with text_transaction(self.paths.memory_file):
            return self._update_memory_result_entries_locked(prepared)

    def _update_memory_result_entry_locked(self, prediction_data: Dict[str, Any]) -> Dict[str, Any]:
        prefixes = self._memory_entry_prefixes_for_prediction(prediction_data)
        return self._update_memory_result_entries_locked([(prediction_data, prefixes)])[0]

    def _update_memory_result_entries_locked(self, prepared):
        from domain.persistence import PredictionPersistenceService
        outcomes = [{"status": "no_match"} for _ in prepared]
        def unsuccessful(status, exc=None):
            return [{"status": status, **({"error": str(exc)} if exc else {})}
                    for _ in prepared]
        memory_path = self.paths.memory_file
        if not memory_path.exists():
            return unsuccessful("missing_file")
        lookup = {}
        for i, (prediction_data, prefixes) in enumerate(prepared):
            result_text = self._result_text(
                str(prediction_data.get('actual_winner') or '').strip(),
                str(prediction_data.get('actual_score') or '').strip())
            if not result_text:
                outcomes[i]["status"] = "invalid_result"
                continue
            for prefix in prefixes:
                # Multiple conflicting results must never silently overwrite one entry.
                lookup.setdefault(prefix, []).append((i, result_text))
        try:
            content = memory_path.read_text(encoding='utf-8')
        except OSError as exc:
            return unsuccessful("read_failed", exc)

        start_marker = '<!-- prediction-memory:start -->'
        end_marker = '<!-- prediction-memory:end -->'
        marker = re.search(
            rf'^{re.escape(start_marker)}[ \t]*\r?\n(?P<body>.*?)^{re.escape(end_marker)}[ \t]*$',
            content,
            re.DOTALL | re.MULTILINE,
        )
        if not marker:
            return unsuccessful("missing_marker")

        updated = False

        from domain.persistence import PredictionPersistenceService

        entry_blocks = PredictionPersistenceService._extract_memory_entry_lines(marker.group('body'))
        new_lines = []
        for entry in entry_blocks:
            normalized = PredictionPersistenceService._unescape_memory_entry_text(entry)
            first_line = normalized.splitlines()[0].strip() if normalized.splitlines() else normalized.strip()
            header = re.match(r'^- \[[^\]]+\]', first_line)
            matches = lookup.get(header.group(0), []) if header else []
            if not matches:
                new_lines.append(normalized)
                continue
            if len({text for _, text in matches}) != 1:
                for i, _ in matches:
                    outcomes[i]["status"] = "conflicting_results"
                new_lines.append(normalized)
                continue
            result_text = matches[0][1]
            for i, _ in matches:
                outcomes[i]["status"] = "updated"

            entry_lines = [line.rstrip() for line in normalized.splitlines() if line.strip()]
            cleaned_lines = [
                line
                for line in entry_lines
                if not (
                    line.strip().startswith('赛果:')
                    or line.strip().startswith('■ 赛果:')
                )
            ]
            meta_index = next((idx for idx, line in enumerate(cleaned_lines) if '记忆ID:' in line), -1)
            meta_line = cleaned_lines[meta_index] if meta_index >= 0 else ''
            meta_line = re.sub(r'^\s*赛果:\s*[^|]+\s*\|\s*', '', meta_line.strip())
            meta_line = re.sub(r'\s*\|\s*更新时间:\s*[^|]+', '', meta_line)
            meta_prefix = f'赛果: {result_text}'
            meta_body = f'{meta_prefix} | {meta_line}' if meta_line else meta_prefix
            updated_line = f'  {meta_body} | 更新时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}'
            if meta_index >= 0:
                cleaned_lines[meta_index] = updated_line
            else:
                cleaned_lines.append(updated_line)
            new_lines.append('\n'.join(cleaned_lines))
            updated = True

        if not updated:
            return outcomes

        entry_lines = PredictionPersistenceService._extract_memory_entry_lines('\n'.join(new_lines))
        replacement = PredictionPersistenceService.render_prediction_memory_block(
            entry_lines,
            start_marker,
            end_marker,
        )
        content = re.sub(
            rf'^{re.escape(start_marker)}[ \t]*\r?\n.*?^{re.escape(end_marker)}[ \t]*$',
            lambda _: replacement,
            content,
            count=1,
            flags=re.DOTALL | re.MULTILINE,
        )
        from storage._textio import atomic_write_text
        try:
            atomic_write_text(memory_path, content)
        except OSError as exc:
            return unsuccessful("write_failed", exc)
        return outcomes

    def _iter_memory_prediction_entries(self):
        memory_path = self.paths.memory_file
        if not memory_path.exists():
            return
        try:
            text = memory_path.read_text(encoding='utf-8')
        except Exception:
            return
        block_match = re.search(
            r'^<!-- prediction-memory:start -->[ \t]*\r?\n([\s\S]*?)^<!-- prediction-memory:end -->[ \t]*$',
            text,
            re.MULTILINE,
        )
        if not block_match:
            return
        from domain.persistence import PredictionPersistenceService

        for raw_line in PredictionPersistenceService._extract_memory_entry_lines(block_match.group(1)):
            raw_line = PredictionPersistenceService._unescape_memory_entry_text(raw_line)
            line = raw_line.strip()
            if not line.startswith('- '):
                continue
            header_match = re.match(r'- \[([^\]]+)\]\s+(\d{4}-\d{2}-\d{2})', line)
            if not header_match:
                continue
            raw_identity = str(header_match.group(1) or '').strip()
            parts = [part.strip() for part in raw_identity.split('|') if part.strip()]
            if len(parts) < 3:
                continue
            league_code = parts[0]
            if len(parts) >= 4:
                home_team = parts[-2]
                away_team = parts[-1]
            else:
                home_team = parts[1]
                away_team = parts[2]
            predicted_match = re.search(r'(?:->|预测:)\s*(主胜|平局|客胜)', line)
            actual_match = re.search(r'(?:\||^)\s*(?:■\s*)?赛果:\s*(主胜|平局|客胜)\s+(\d+\s*-\s*\d+)', line, re.MULTILINE)
            if not predicted_match or not actual_match:
                continue
            score_match = re.search(r'\|\s*比分:\s*([^|]+?)\s*\|', line)
            ou_match = re.search(r'\|\s*大小球:\s*(大球|小球)\s+([0-9]+(?:\.[0-9]+)?)', line)
            memory_id_match = re.search(r'\|\s*记忆ID:\s*([^|]+?)\s*(?=\||$)', line)

            predicted_scores: List[str] = []
            if score_match:
                predicted_scores = [
                    re.sub(r'\s+', '', part.strip())
                    for part in str(score_match.group(1) or '').split('>')
                    if re.match(r'^\d+\s*-\s*\d+$', part.strip())
                ]

            predicted_ou = None
            if ou_match:
                try:
                    predicted_ou = {
                        'side': '大' if str(ou_match.group(1) or '').strip() == '大球' else '小',
                        'line': float(ou_match.group(2)),
                    }
                except Exception:
                    predicted_ou = None

            memory_id = str(memory_id_match.group(1) or '').strip() if memory_id_match else ''
            yield {
                'match_id': memory_id or raw_identity,
                'external_match_id': first_valid_external_match_id(
                    (re.search(r'MatchID:\s*(\d+)', line) or [None, ''])[1]
                ),
                'league': league_code,
                'league_name': LEAGUE_SHORT_NAMES.get(league_code, league_code),
                'match_date': str(header_match.group(2) or '').strip(),
                'home_team': home_team,
                'away_team': away_team,
                'actual_score': re.sub(r'\s+', '', str(actual_match.group(2) or '').strip()),
                'actual_winner': self._parse_score_to_winner(actual_match.group(2)),
                'predicted_winner': self._winner_key_from_text(str(predicted_match.group(1) or '').strip()),
                'predicted_scores': predicted_scores,
                'predicted_ou': predicted_ou,
                'storage_mode': 'runtime_only',
                'line_source': 'unknown',
                'source_presence': ['memory'],
            }

    def reconcile_memory_pending_entries(self, days_back: int = 7) -> Dict[str, Any]:
        """协调 MEMORY 中的待处理条目，若 archive 已有赛果则补回 MEMORY。"""
        from domain.persistence import PredictionPersistenceService

        pending: List[Dict[str, Any]] = []
        memory_path = self.paths.memory_file
        if memory_path.exists():
            try:
                memory_text = memory_path.read_text(encoding='utf-8')
                marker = re.search(
                    r'<!-- prediction-memory:start -->([\s\S]*?)<!-- prediction-memory:end -->',
                    memory_text,
                )
                if marker:
                    entry_blocks = PredictionPersistenceService._extract_memory_entry_lines(marker.group(1))
                    for entry in entry_blocks:
                        normalized = PredictionPersistenceService._unescape_memory_entry_text(entry)
                        if '赛果:' in normalized or '■ 赛果:' in normalized:
                            continue
                        lines = [line.rstrip() for line in normalized.splitlines() if line.strip()]
                        if not lines:
                            continue
                        first_line = lines[0].strip()
                        header_match = re.match(r'- \[([^\]]+)\]\s+(\d{4}-\d{2}-\d{2})', first_line)
                        if not header_match:
                            continue
                        raw_identity = str(header_match.group(1) or '').strip()
                        match_date = str(header_match.group(2) or '').strip()
                        if not self._within_days(match_date, days_back):
                            continue
                        parts = [part.strip() for part in raw_identity.split('|') if part.strip()]
                        if len(parts) < 3:
                            continue
                        league_code = parts[0]
                        if len(parts) >= 4:
                            home_team = parts[-2]
                            away_team = parts[-1]
                        else:
                            home_team = parts[1]
                            away_team = parts[2]
                        memory_id = ''
                        external_match_id = ''
                        for line in lines:
                            memory_id_match = re.search(r'记忆ID:\s*([^|]+?)\s*(?=\||$)', line)
                            if memory_id_match:
                                memory_id = str(memory_id_match.group(1) or '').strip()
                            match_id_match = re.search(r'MatchID:\s*([^|]+?)\s*(?=\||$)', line)
                            if match_id_match:
                                external_match_id = str(match_id_match.group(1) or '').strip()
                        pending.append({
                            'match_key': raw_identity,
                            'match_id': external_match_id or memory_id or raw_identity,
                            'memory_id': memory_id,
                            'league': league_code,
                            'home_team': home_team,
                            'away_team': away_team,
                            'match_date': match_date,
                        })
                else:
                    return {"total_pending": 0, "reconciled": [], "reconciled_count": 0,
                            "failed": [{"status": "missing_marker"}], "failed_count": 1,
                            "status": "missing_marker"}
            except Exception as exc:
                return {"total_pending": 0, "reconciled": [], "reconciled_count": 0,
                        "failed": [{"status": "read_failed", "error": str(exc)}],
                        "failed_count": 1, "status": "read_failed"}
        else:
            return {"total_pending": 0, "reconciled": [], "reconciled_count": 0,
                    "failed": [{"status": "missing_file"}], "failed_count": 1,
                    "status": "missing_file"}

        reconciled = []
        failed = []
        updates = []
        update_details = []
        archive = self.prediction_archive_store.load()
        archive_lookup = self._archive_lookup(archive)
        
        for pred in pending:
            try:
                match_key = pred.get('match_key') or ''
                archived_pred = None
                for candidate in (
                    str(pred.get('match_id') or '').strip(),
                    str(pred.get('memory_id') or '').strip(),
                    str(match_key or '').strip(),
                    f"{pred.get('league', 'unknown')}_{pred.get('match_date', 'unknown')}_{pred.get('home_team', 'unknown')}_{pred.get('away_team', 'unknown')}",
                ):
                    if candidate and candidate in archive_lookup:
                        archived_pred = archive_lookup[candidate]
                        break

                if not archived_pred:
                    target_league = str(pred.get('league') or '').strip()
                    target_home = self._normalize_team_name(target_league, str(pred.get('home_team') or ''))
                    target_away = self._normalize_team_name(target_league, str(pred.get('away_team') or ''))
                    target_date = str(pred.get('match_date') or '').strip()
                    exact_candidates = []
                    for entry in archive.values():
                        if not isinstance(entry, dict):
                            continue
                        entry_league = str(entry.get('league') or '').strip()
                        entry_home = self._normalize_team_name(entry_league, str(entry.get('home_team') or ''))
                        entry_away = self._normalize_team_name(entry_league, str(entry.get('away_team') or ''))
                        entry_date = str(entry.get('match_date') or '').strip()
                        if (
                            entry_league == target_league
                            and entry_date == target_date
                            and entry_home == target_home
                            and entry_away == target_away
                        ):
                            exact_candidates.append(entry)
                    if len(exact_candidates) == 1:
                        archived_pred = exact_candidates[0]

                if archived_pred:
                    archived_score = str(archived_pred.get('actual_score') or archived_pred.get('score_text') or '').strip()
                    archived_winner = str(
                        archived_pred.get('actual_winner')
                        or self._winner_key_from_text(str(archived_pred.get('actual_result') or '').strip())
                        or ''
                    ).strip()
                    if archived_score and archived_winner:
                        result_payload = {
                            'match_id': pred.get('match_id') or archived_pred.get('match_id') or match_key,
                            'home_team': pred.get('home_team') or archived_pred.get('home_team', ''),
                            'away_team': pred.get('away_team') or archived_pred.get('away_team', ''),
                            'match_date': pred.get('match_date') or archived_pred.get('match_date', ''),
                            'league': pred.get('league') or archived_pred.get('league', 'unknown'),
                            'actual_score': archived_score,
                            'actual_winner': archived_winner,
                            'predicted_winner': pred.get('predicted_winner'),
                            'predicted_scores': pred.get('predicted_scores', []),
                            'predicted_ou': pred.get('predicted_ou'),
                            'note': pred.get('note', ''),
                        }
                        result_payload["external_match_id"] = first_valid_external_match_id(
                            archived_pred.get("external_match_id"), pred.get("match_id"))
                        updates.append(result_payload)
                        update_details.append({
                            'match_key': match_key,
                            'home_team': pred.get('home_team'),
                            'away_team': pred.get('away_team'),
                            'match_date': pred.get('match_date'),
                            'actual_score': archived_score,
                            'status': 'memory_updated_from_archive'
                        })
                    else:
                        failed.append({
                            'match_key': match_key,
                            'home_team': pred.get('home_team'),
                            'away_team': pred.get('away_team'),
                            'match_date': pred.get('match_date'),
                            'status': 'archive_missing_result_fields'
                        })
                else:
                    failed.append({
                        'match_key': match_key,
                        'home_team': pred.get('home_team'),
                        'away_team': pred.get('away_team'),
                        'match_date': pred.get('match_date'),
                        'status': 'not_in_archive'
                    })
            except Exception as e:
                failed.append({
                    'match_key': pred.get('match_key', 'unknown'),
                    'home_team': pred.get('home_team'),
                    'away_team': pred.get('away_team'),
                    'error': str(e),
                    'status': 'error'
                })
        
        if updates:
            statuses = self._update_memory_result_entries(updates, archive=archive)
            for detail, outcome in zip(update_details, statuses):
                if outcome["status"] == "updated":
                    reconciled.append(detail)
                else:
                    failed.append({**detail, **outcome})
        return {
            'total_pending': len(pending),
            'reconciled': reconciled,
            'failed': failed,
            'reconciled_count': len(reconciled),
            'failed_count': len(failed)
        }
