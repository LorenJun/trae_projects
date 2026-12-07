"""SoT teams md 读写：行迭代、结果标记、比分回填（按行/按队名）、待办与榜单加载。"""

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import json
from storage.frozen_inputs import open, exists
import logging
import os
import re
import sys
from copy import deepcopy
from contextlib import ExitStack
from functools import wraps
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
from storage._textio import text_transaction, atomic_write_text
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


class ResultIdentityMismatch(ValueError):
    """已发现身份冲突；不得按“未找到”回退并写入另一赛事。"""


def _teams_score_transaction(method):
    """与赛程/预测备注共享文件锁，锁内读取与原子提交比分。"""
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        paths = sorted({str(self._teams_md_path(league)) for league in LEAGUE_NAMES
                        if exists(self._teams_md_path(league))})
        with ExitStack() as stack:
            for path in paths:
                stack.enter_context(text_transaction(path))
            return method(self, *args, **kwargs)
    return wrapped


class _RMTeamsIOMixin:

    def _iter_teams_rows(self):
        """Yield match rows derived from all league tables."""
        for league_code in LEAGUE_NAMES.keys():
            path = self._teams_md_path(league_code)
            if not exists(path):
                continue
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    lines = f.read().splitlines()
            except Exception:
                continue

            for line in lines:
                if not line.strip().startswith('|'):
                    continue
                cols = [c.strip() for c in line.strip().strip('|').split('|')]
                if len(cols) != 6:
                    continue
                match_date, match_time, home_team, score_text, away_team, note = cols
                if not re.match(r'^\d{4}-\d{2}-\d{2}$', match_date):
                    continue
                # 六列盘口复盘表的第三列是比分，不能将其视为球队/赛程。
                if not home_team or not away_team or re.fullmatch(r'\d+\s*[-:]\s*\d+', home_team):
                    continue
                external_match = re.search(r'MatchID:\s*(\d+)', note or '')
                yield {
                    'match_id': self._match_id_for_teams_row(league_code, match_date, home_team, away_team),
                    'external_match_id': external_match.group(1) if external_match else '',
                    'league': league_code,
                    'league_name': LEAGUE_NAMES.get(league_code, league_code),
                    'match_date': match_date,
                    'match_time': match_time,
                    'home_team': home_team,
                    'score_text': score_text,
                    'away_team': away_team,
                    'note': note,
                    'source_path': str(path),
                }

    def _append_result_marker(self, note: str, predicted_winner: Optional[str], actual_winner: Optional[str]) -> str:
        if not note or predicted_winner not in PREDICTED_WINNER_TEXT or actual_winner not in PREDICTED_WINNER_TEXT:
            return note

        cleaned = re.sub(r'\s*[✅❌]\s*$', '', note).strip()
        marker = '✅' if predicted_winner == actual_winner else '❌'
        return f"{cleaned} {marker}".strip()

    def _load_league_standings(self, league_code: str) -> Dict[str, Dict[str, int]]:
        path = self._teams_md_path(league_code)
        table: Dict[str, Dict[str, int]] = {}
        if not exists(path):
            return table
        try:
            with open(path, 'r', encoding='utf-8') as f:
                lines = f.read().splitlines()
        except Exception:
            return table

        for line in lines:
            if not line.strip().startswith('|'):
                continue
            cols = [c.strip() for c in line.strip().strip('|').split('|')]
            if len(cols) != 10:
                continue
            if not cols[0].isdigit():
                continue
            if not cols[2].isdigit() or not cols[8].lstrip('+-').isdigit() or not cols[9].isdigit():
                continue
            team_name = cols[1]
            table[team_name] = {
                'rank': int(cols[0]),
                'played': int(cols[2]),
                'points': int(cols[9]),
            }
        return table

    @_teams_score_transaction
    def _update_teams_row_score(self, match_id: str, home_score: int, away_score: int, force: bool = False) -> Dict:
        for league_code in LEAGUE_NAMES.keys():
            path = self._teams_md_path(league_code)
            if not exists(path):
                continue

            try:
                with open(path, 'r', encoding='utf-8') as f:
                    lines = f.read().splitlines(True)
            except Exception:
                continue

            changed = False
            updated_row = None
            out_lines = []

            for line in lines:
                if not line.strip().startswith('|'):
                    out_lines.append(line)
                    continue

                cols = [c.strip() for c in line.strip().strip('|').split('|')]
                if len(cols) != 6:
                    out_lines.append(line)
                    continue

                match_date, match_time, home_team, _score_text, away_team, note = cols
                if not re.match(r'^\d{4}-\d{2}-\d{2}$', match_date):
                    out_lines.append(line)
                    continue

                current_match_id = self._match_id_for_teams_row(league_code, match_date, home_team, away_team)
                if current_match_id != match_id:
                    out_lines.append(line)
                    continue

                score_text = str(_score_text or '').strip()
                has_score = bool(re.match(r'^\d+\s*-\s*\d+$', score_text))
                actual_score = score_text if has_score and not force else f"{home_score}-{away_score}"
                actual_winner = self._parse_score_to_winner(actual_score)
                predicted_winner = self._parse_predicted_winner(note)
                if has_score and not force:
                    out_lines.append(line)
                    updated_row = {
                        'match_id': current_match_id,
                        'league': league_code,
                        'league_name': LEAGUE_NAMES.get(league_code, league_code),
                        'match_date': match_date,
                        'match_time': match_time,
                        'home_team': home_team,
                        'away_team': away_team,
                        'actual_winner': actual_winner,
                        'actual_score': actual_score,
                        'home_score': int(score_text.split('-')[0].strip()),
                        'away_score': int(score_text.split('-')[1].strip()),
                        'note': note,
                        'predicted_winner': predicted_winner,
                        'predicted_scores': self._parse_predicted_scores(note),
                        'predicted_ou': self._parse_predicted_ou(note),
                        'saved_at': datetime.now().isoformat(),
                        'already_exists': True,
                    }
                    continue

                cols[3] = actual_score
                cols[5] = self._append_result_marker(note, predicted_winner, actual_winner)
                out_lines.append("| " + " | ".join(cols) + " |\n")
                changed = True
                updated_row = {
                    'match_id': current_match_id,
                    'league': league_code,
                    'league_name': LEAGUE_NAMES.get(league_code, league_code),
                    'match_date': match_date,
                    'match_time': match_time,
                    'home_team': home_team,
                    'away_team': away_team,
                    'actual_winner': actual_winner,
                    'actual_score': actual_score,
                    'home_score': home_score,
                    'away_score': away_score,
                    'note': cols[5],
                    'predicted_winner': predicted_winner,
                    'predicted_scores': self._parse_predicted_scores(cols[5]),
                    'predicted_ou': self._parse_predicted_ou(cols[5]),
                    'saved_at': datetime.now().isoformat(),
                    'forced': bool(has_score and force),
                }

            if changed:
                atomic_write_text(path, "".join(out_lines))
                return updated_row
            if updated_row is not None:
                return updated_row

        raise ValueError(f"找不到比赛: {match_id}")

    @_teams_score_transaction
    def _update_teams_row_score_by_team_names(self, home_candidate: str, away_candidate: str, home_score: int, away_score: int, league: Optional[str] = None, date_override: Optional[str] = None, force: bool = False) -> Dict:
        """通过球队名模糊匹配来更新比赛结果。"""
        leagues_to_check = [league] if league else list(LEAGUE_NAMES.keys())

        def fuzzy_match_team(team_candidate, actual_team, league_code):
            if not team_candidate or not actual_team:
                return False
            normalized_candidate = self._normalize_team_name(league_code, team_candidate)
            normalized_actual = self._normalize_team_name(league_code, actual_team)
            t1 = normalized_candidate.replace(" ", "").lower()
            t2 = normalized_actual.replace(" ", "").lower()
            if t1 == t2:
                return True
            if t1 in t2 or t2 in t1:
                return True
            # Common suffix/prefix normalization
            for suffix in ["足球俱乐部", "俱乐部", "足球", "队", "FC", "fc", "竞技", "竞技队"]:
                t1_clean = t1.replace(suffix.lower(), "")
                t2_clean = t2.replace(suffix.lower(), "")
                if t1_clean == t2_clean:
                    return True
            return False

        def exact_match_score(team_candidate, actual_team, league_code):
            normalized_candidate = self._normalize_team_name(league_code, team_candidate).replace(" ", "").lower()
            normalized_actual = self._normalize_team_name(league_code, actual_team).replace(" ", "").lower()
            return 2 if normalized_candidate == normalized_actual else 1

        def date_distance(match_date: str, target_date: Optional[str]) -> int:
            if not target_date:
                return 0
            try:
                dt1 = datetime.strptime(match_date, "%Y-%m-%d")
                dt2 = datetime.strptime(target_date, "%Y-%m-%d")
                return abs((dt1 - dt2).days)
            except Exception:
                return 999

        # Daily league pages may surface the same round up to a few days ahead of kickoff.
        # Allow a slightly wider window so batch backfill can still land on the scheduled row.
        date_window = 4 if date_override else None

        for league_code in leagues_to_check:
            path = self._teams_md_path(league_code)
            if not exists(path):
                continue

            try:
                with open(path, 'r', encoding='utf-8') as f:
                    lines = f.read().splitlines(True)
            except Exception:
                continue

            candidates = []
            for idx, line in enumerate(lines):
                if not line.strip().startswith('|'):
                    continue

                cols = [c.strip() for c in line.strip().strip('|').split('|')]
                if len(cols) != 6:
                    continue

                match_date, match_time, home_team, score_text, away_team, note = cols
                if not re.match(r'^\d{4}-\d{2}-\d{2}$', match_date):
                    continue

                dist = date_distance(match_date, date_override)
                if date_window is not None and dist > date_window:
                    continue

                direct_home = fuzzy_match_team(home_candidate, home_team, league_code)
                reverse_home = fuzzy_match_team(home_candidate, away_team, league_code)
                direct_away = fuzzy_match_team(away_candidate, away_team, league_code)
                reverse_away = fuzzy_match_team(away_candidate, home_team, league_code)

                orientation = None
                match_quality = -1
                if direct_home and direct_away:
                    orientation = 'direct'
                    match_quality = exact_match_score(home_candidate, home_team, league_code) + exact_match_score(away_candidate, away_team, league_code)
                elif reverse_home and reverse_away:
                    orientation = 'reverse'
                    match_quality = exact_match_score(home_candidate, away_team, league_code) + exact_match_score(away_candidate, home_team, league_code)

                if not orientation:
                    continue

                has_score = bool(re.match(r'^\d+\s*-\s*\d+$', score_text))
                candidates.append({
                    'index': idx,
                    'line': line,
                    'cols': cols,
                    'match_date': match_date,
                    'match_time': match_time,
                    'home_team': home_team,
                    'away_team': away_team,
                    'note': note,
                    'score_text': score_text,
                    'date_distance': dist,
                    'orientation': orientation,
                    'match_quality': match_quality,
                    'has_score': has_score,
                })

            if not candidates:
                continue

            candidates.sort(
                key=lambda item: (
                    item['date_distance'],
                    0 if item['orientation'] == 'direct' else 1,
                    0 if item['has_score'] else 1,
                    -item['match_quality'],
                    item['match_date'],
                    item['index'],
                )
            )
            chosen = candidates[0]

            if chosen['orientation'] == 'reverse':
                raise ResultIdentityMismatch(
                    f"reverse_match_identity_unverified: {home_candidate} vs {away_candidate}; "
                    f"teams={chosen['home_team']} vs {chosen['away_team']}"
                )
            cols = list(chosen['cols'])
            match_date = chosen['match_date']
            match_time = chosen['match_time']
            home_team = chosen['home_team']
            away_team = chosen['away_team']
            note = chosen['note']
            score_text = chosen['score_text']

            if chosen['has_score'] and not force:
                print(f"⚠️  比赛已存在比分，跳过: {home_team} vs {away_team} 当前比分={score_text}")
                actual_winner = self._parse_score_to_winner(score_text)
                return {
                    'match_id': self._match_id_for_teams_row(league_code, match_date, home_team, away_team),
                    'league': league_code,
                    'league_name': LEAGUE_NAMES.get(league_code, league_code),
                    'match_date': match_date,
                    'match_time': match_time,
                    'home_team': home_team,
                    'away_team': away_team,
                    'actual_winner': actual_winner,
                    'actual_score': score_text,
                    'home_score': int(score_text.split('-')[0].strip()),
                    'away_score': int(score_text.split('-')[1].strip()),
                    'note': note,
                    'predicted_winner': self._parse_predicted_winner(note),
                    'predicted_scores': self._parse_predicted_scores(note),
                    'predicted_ou': self._parse_predicted_ou(note),
                    'saved_at': datetime.now().isoformat(),
                    'already_exists': True,
                    'matched_date_offset': chosen['date_distance'],
                }

            actual_score = f"{home_score}-{away_score}"
            actual_winner = self._parse_score_to_winner(actual_score)
            predicted_winner = self._parse_predicted_winner(note)
            cols[3] = actual_score
            cols[5] = self._append_result_marker(note, predicted_winner, actual_winner)
            lines[chosen['index']] = "| " + " | ".join(cols) + " |\n"
            atomic_write_text(path, "".join(lines))
            return {
                'match_id': self._match_id_for_teams_row(league_code, match_date, home_team, away_team),
                'league': league_code,
                'league_name': LEAGUE_NAMES.get(league_code, league_code),
                'match_date': match_date,
                'match_time': match_time,
                'home_team': home_team,
                'away_team': away_team,
                'actual_winner': actual_winner,
                'actual_score': actual_score,
                'home_score': home_score,
                'away_score': away_score,
                'note': cols[5],
                'predicted_winner': predicted_winner,
                'predicted_scores': self._parse_predicted_scores(cols[5]),
                'predicted_ou': self._parse_predicted_ou(cols[5]),
                'saved_at': datetime.now().isoformat(),
                'matched_date_offset': chosen['date_distance'],
                'forced': bool(chosen['has_score'] and force),
            }

        raise ValueError(f"找不到比赛: {home_candidate} vs {away_candidate} (league={league}, date={date_override})")

    def load_predictions(self) -> List[Dict]:
        """从赛程表备注列提取预测信息。"""
        predictions: List[Dict] = []
        for row in self._iter_teams_rows():
            predicted_winner = self._parse_predicted_winner(row['note'])
            if predicted_winner not in PREDICTED_WINNER_TEXT:
                continue
            predictions.append({
                'match_id': row['match_id'],
                'league': row['league'],
                'league_name': row['league_name'],
                'home_team': row['home_team'],
                'away_team': row['away_team'],
                'match_date': row['match_date'],
                'match_time': row['match_time'],
                'predicted_winner': predicted_winner,
                'saved_at': row['match_date'],
            })
        return predictions

    def load_results(self) -> List[Dict]:
        """从赛程表比分列和 prediction_archive.json 提取完赛结果。"""
        results: List[Dict] = []
        
        # 1. 从当前赛季 teams md 文件读取
        for row in self._iter_teams_rows():
            if not re.match(r'^\d+\s*-\s*\d+$', row['score_text'] or ''):
                continue
            actual_winner = self._parse_score_to_winner(row['score_text'])
            if actual_winner not in PREDICTED_WINNER_TEXT:
                continue
            home_score, away_score = [int(x.strip()) for x in row['score_text'].split('-')]
            results.append({
                'match_id': row['match_id'],
                'league': row['league'],
                'league_name': row['league_name'],
                'home_team': row['home_team'],
                'away_team': row['away_team'],
                'match_date': row['match_date'],
                'match_time': row['match_time'],
                'actual_winner': actual_winner,
                'actual_score': row['score_text'],
                'home_score': home_score,
                'away_score': away_score,
                'result_status': 'completed',
                'saved_at': row['match_date'],
            })
        
        # 2. 从 prediction_archive.json 读取已完成的结果（runtime-only 模式）
        try:
            archive = self._load_prediction_archive()
            for key, entry in archive.items():
                if not isinstance(entry, dict):
                    continue
                # 只包含有实际结果的比赛
                if not entry.get('actual_score') or not entry.get('actual_result'):
                    continue
                # 检查是否已经在 results 中（避免重复）
                existing_ids = {r['match_id'] for r in results}
                match_id = entry.get('match_id') or key
                if match_id in existing_ids:
                    continue
                # 解析比分
                score_text = entry.get('actual_score', '')
                if not re.match(r'^\d+\s*-\s*\d+$', score_text):
                    continue
                try:
                    home_score, away_score = [int(x.strip()) for x in score_text.split('-')]
                except ValueError:
                    continue
                results.append({
                    'match_id': match_id,
                    'league': entry.get('league', 'unknown'),
                    'league_name': entry.get('league_name', ''),
                    'home_team': entry.get('home_team', ''),
                    'away_team': entry.get('away_team', ''),
                    'match_date': entry.get('match_date', ''),
                    'match_time': entry.get('match_time', ''),
                    'actual_winner': entry.get('actual_winner'),
                    'actual_score': score_text,
                    'home_score': home_score,
                    'away_score': away_score,
                    'result_status': 'completed',
                    'saved_at': entry.get('saved_at', entry.get('match_date', '')),
                    'source': 'archive',
                })
        except Exception as e:
            logger.warning("从 archive 加载结果失败: %s", e)
        
        return results

    def save_result(self, identifier: str, home_score: int, away_score: int, league: Optional[str] = None, date_override: Optional[str] = None, force: bool = False, *, refresh_derivatives: bool = True):
        """保存比赛结果到当前赛季 teams md，支持 match_id 或者球队名模糊匹配。

        如果找不到 teams 文件中的记录，会回退到只更新 prediction_archive.json 和 MEMORY.md。
        """
        if " vs " in identifier or "VS" in identifier:
            parts = re.split(r'\s+vs\s+', identifier, flags=re.IGNORECASE)
            home_candidate = parts[0].strip()
            away_candidate = parts[1].strip()

            try:
                result_data = self._update_teams_row_score_by_team_names(
                    home_candidate,
                    away_candidate,
                    home_score,
                    away_score,
                    league=league,
                    date_override=date_override,
                    force=force,
                )
            except ResultIdentityMismatch:
                raise
            except ValueError as e:
                logger.warning("找不到 teams 文件记录，回退到 runtime-only 模式: %s", e)
                actual_score = f"{int(home_score)}-{int(away_score)}"
                actual_winner = self._parse_score_to_winner(actual_score)
                result_data = {
                    'match_id': f"{league}_{date_override}_{home_candidate}_{away_candidate}" if league and date_override else f"{home_candidate}_vs_{away_candidate}",
                    'home_team': home_candidate,
                    'away_team': away_candidate,
                    'match_date': date_override or datetime.now().strftime('%Y-%m-%d'),
                    'league': league or 'unknown',
                    'actual_score': actual_score,
                    'actual_winner': actual_winner,
                    'predicted_winner': None,
                    'predicted_scores': [],
                    'note': '',
                }
                # 回退到 runtime-only 时 predicted_winner 为空，若不从归档回填，
                # 该场会因 predicted_winner 无效而在准确率统计里被静默丢弃（漏场）。
                result_data = self._hydrate_prediction_fields(result_data)

            result_data = self._finalize_saved_result(result_data, refresh_derivatives=refresh_derivatives)
            logger.info("保存比赛结果: %s vs %s -> %s", home_candidate, away_candidate, result_data['actual_score'])
            return result_data

        try:
            result_data = self._update_teams_row_score(identifier, home_score, away_score, force=force)
        except ValueError as e:
            logger.warning("找不到 teams 文件记录，回退到 runtime-only 模式: %s", e)
            actual_score = f"{int(home_score)}-{int(away_score)}"
            actual_winner = self._parse_score_to_winner(actual_score)
            result_data = {
                'match_id': identifier,
                'home_team': '',
                'away_team': '',
                'match_date': datetime.now().strftime('%Y-%m-%d'),
                'league': league or 'unknown',
                'actual_score': actual_score,
                'actual_winner': actual_winner,
                'predicted_winner': None,
                'predicted_scores': [],
                'note': '',
            }
            # 同上：回退分支需从归档回填 predicted_winner，否则该场漏出准确率统计。
            result_data = self._hydrate_prediction_fields(result_data)

        result_data = self._finalize_saved_result(result_data, refresh_derivatives=refresh_derivatives)
        logger.info("保存比赛结果: %s -> %s", identifier, result_data['actual_score'])
        return result_data

    def get_pending_matches(self, days_back: int = 7) -> List[Dict]:
        """获取近期已预测但未写入比分的比赛。"""
        result_ids = {r['match_id'] for r in self.load_results()}
        cutoff = datetime.now().timestamp() - (days_back * 86400)
        pending = []

        for pred in self.load_predictions():
            if pred['match_id'] in result_ids:
                continue
            try:
                saved_time = datetime.fromisoformat(pred['saved_at']).timestamp()
                if saved_time < cutoff:
                    continue
            except Exception:
                pass
            pending.append(pred)

        return pending
