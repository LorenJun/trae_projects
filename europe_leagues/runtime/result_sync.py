"""模块说明：负责预测后赛果自动同步的登记、到期检查与后台轮询执行。"""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from collectors.aliasing import load_team_alias_map, normalize_team_name
from collectors.okooo_schedule import fetch_day
from domain.constants import COMPETITION_DISPLAY_NAMES, SOT_BACKED_LEAGUE_CODES
from domain.market_review import build_market_review_snapshot
from runtime.match_ids import (
    build_okooo_match_url,
    first_valid_external_match_id,
    normalize_external_match_id,
)
from runtime.okooo_access import is_okooo_blocked_text
from runtime.paths import get_default_paths
from storage._jsonio import atomic_write_json, read_snapshot, commit_snapshot
from storage.teams_md import TeamsMarkdownStore

logger = logging.getLogger(__name__)

MATCH_DURATION_HOURS = 2
RESULT_SYNC_DELAY_HOURS = 2
DEFAULT_FALLBACK_KICKOFF = "23:59"
FALLBACK_MATCH_ID_PREFIXES = (
    "premier_league_",
    "la_liga_",
    "serie_a_",
    "bundesliga_",
    "ligue_1_",
    "world_cup_",
    "champions_league_",
    "uefa_nations_league_",
    "international_",
    "friendly_",
)

LEAGUE_NAME_MAP = {
    "premier_league": "英超",
    "la_liga": "西甲",
    "serie_a": "意甲",
    "bundesliga": "德甲",
    "ligue_1": "法甲",
    "friendly": "友谊赛",
    "europa_league": "欧联",
    "champions_league": "欧冠",
    "conference_league": "欧协联",
    "uefa_nations_league": "欧国联",
    "international": "国家队赛事",
    "world_cup": "世界杯",
}
LEAGUE_NAME_MAP.update(COMPETITION_DISPLAY_NAMES)

# 单一事实来源在 domain/constants.py；此处保留旧名 LEAGUE_SOT_CODES 供 persistence.py 引用。
LEAGUE_SOT_CODES = SOT_BACKED_LEAGUE_CODES


def result_sync_registry_path(base_dir: Optional[str] = None):
    return get_default_paths(base_dir).runtime_file("result_sync_registry.json")


def _load_registry(base_dir: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    return read_snapshot(result_sync_registry_path(base_dir))


def _save_registry(base_dir: Optional[str], registry: Dict[str, Dict[str, Any]]) -> None:
    commit_snapshot(result_sync_registry_path(base_dir), registry)


def _parse_kickoff(match_date: str, match_time: str) -> Tuple[Optional[datetime], str]:
    normalized_date = str(match_date or "").strip()
    normalized_time = str(match_time or "").strip()
    if not normalized_date:
        return None, "missing_match_date"
    kickoff_time = normalized_time if normalized_time and ":" in normalized_time else DEFAULT_FALLBACK_KICKOFF
    source = "scheduled_time" if normalized_time and ":" in normalized_time else "fallback_end_of_day"
    try:
        kickoff = datetime.strptime(f"{normalized_date} {kickoff_time}", "%Y-%m-%d %H:%M")
        return kickoff, source
    except Exception:
        return None, "invalid_match_datetime"


def _parse_teams_match_id(match_id: str) -> Tuple[str, str, str, str]:
    raw = str(match_id or "").strip()
    if not raw:
        return "", "", "", ""
    for league_code in LEAGUE_SOT_CODES:
        prefix = f"{league_code}_"
        if not raw.startswith(prefix):
            continue
        remainder = raw[len(prefix):]
        parts = remainder.split("_", 2)
        if len(parts) != 3:
            return "", "", "", ""
        date_token, home_team, away_team = parts
        if not re.match(r"^\d{8}$", date_token):
            return "", "", "", ""
        return (
            league_code,
            f"{date_token[:4]}-{date_token[4:6]}-{date_token[6:8]}",
            home_team.strip(),
            away_team.strip(),
        )
    return "", "", "", ""


def _looks_like_teams_match_id(value: Any) -> bool:
    league_code, match_date, home_team, away_team = _parse_teams_match_id(str(value or "").strip())
    return bool(league_code and match_date and home_team and away_team)


def _normalize_team_token(league_code: str, name: str, alias_map: Optional[Dict[str, Dict[str, str]]] = None) -> str:
    canonical = normalize_team_name(league_code, name, alias_map=alias_map)
    return re.sub(r"\s+", "", str(canonical or "").strip())


def _teams_names_match(
    league_code: str,
    left: str,
    right: str,
    *,
    alias_map: Optional[Dict[str, Dict[str, str]]] = None,
) -> bool:
    left_norm = _normalize_team_token(league_code, left, alias_map=alias_map)
    right_norm = _normalize_team_token(league_code, right, alias_map=alias_map)
    if not left_norm or not right_norm:
        return False
    return (
        left_norm == right_norm
        or left_norm.startswith(right_norm)
        or right_norm.startswith(left_norm)
    )


def _row_payload(
    league_code: str,
    row_date: str,
    row_time: str,
    row_home: str,
    row_score: str,
    row_away: str,
    row_note: str,
) -> Dict[str, str]:
    return {
        "league_code": league_code,
        "match_date": row_date,
        "match_time": row_time,
        "home_team": row_home,
        "away_team": row_away,
        "score_text": row_score,
        "note": row_note,
    }


def _find_matching_teams_rows(
    base_dir: Optional[str],
    league_code: str,
    match_date: str,
    home_team: str,
    away_team: str,
) -> Tuple[List[Dict[str, str]], str]:
    if not all((league_code, home_team, away_team)):
        return [], "teams_row_missing"
    store = TeamsMarkdownStore(base_dir)
    alias_map = load_team_alias_map(base_dir)
    try:
        lines = store.read_lines(league_code)
    except Exception:
        return [], "teams_row_missing"

    exact_matches: List[Dict[str, str]] = []
    nearby_matches: List[Tuple[int, Dict[str, str]]] = []
    wanted_dt, _ = _parse_kickoff(match_date, "")
    for line in lines:
        if not line.strip().startswith("|"):
            continue
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cols) != 6:
            continue
        row_date, row_time, row_home, row_score, row_away, row_note = cols
        if not _teams_names_match(league_code, row_home, home_team, alias_map=alias_map):
            continue
        if not _teams_names_match(league_code, row_away, away_team, alias_map=alias_map):
            continue
        row = _row_payload(league_code, row_date, row_time, row_home, row_score, row_away, row_note)
        if row_date == match_date:
            exact_matches.append(row)
            continue
        row_dt, _ = _parse_kickoff(row_date, row_time)
        if not wanted_dt or not row_dt:
            continue
        delta_days = abs((row_dt.date() - wanted_dt.date()).days)
        if delta_days <= 1:
            nearby_matches.append((delta_days, row))

    if len(exact_matches) == 1:
        return exact_matches, "teams_row_exact"
    if len(exact_matches) > 1:
        return [], "teams_row_ambiguous"
    if len(nearby_matches) == 1:
        return [nearby_matches[0][1]], "teams_row_nearby_unique"
    if len(nearby_matches) > 1:
        return [], "teams_row_ambiguous"
    return [], "teams_row_missing"


def _lookup_teams_row(base_dir: Optional[str], teams_match_id: str) -> Optional[Dict[str, str]]:
    league_code, match_date, home_team, away_team = _parse_teams_match_id(teams_match_id)
    if not all((league_code, match_date, home_team, away_team)):
        return None
    rows, _ = _find_matching_teams_rows(base_dir, league_code, match_date, home_team, away_team)
    return rows[0] if len(rows) == 1 else None


def _lookup_teams_row_by_external_id(
    base_dir: Optional[str],
    league_code: str,
    external_match_id: str,
) -> Optional[Dict[str, str]]:
    external_match_id = normalize_external_match_id(external_match_id)
    if not league_code or not external_match_id:
        return None
    store = TeamsMarkdownStore(base_dir)
    try:
        lines = store.read_lines(league_code)
    except Exception:
        return None
    matches = []
    marker = re.compile(rf"\bMatchID:{re.escape(external_match_id)}\b")
    for line in lines:
        if not line.strip().startswith("|"):
            continue
        cols = [column.strip() for column in line.strip().strip("|").split("|")]
        if len(cols) != 6 or not marker.search(cols[5]):
            continue
        matches.append(_row_payload(
            league_code, cols[0], cols[1], cols[2], cols[3], cols[4], cols[5]
        ))
    return matches[0] if len(matches) == 1 else None


def _parse_finished_score_text(score_text: str) -> Optional[Tuple[int, int]]:
    match = re.match(r"^\s*(\d{1,2})\s*[-:]\s*(\d{1,2})\s*$", str(score_text or ""))
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def _build_finished_result_from_teams_row(row: Optional[Dict[str, str]]) -> Optional[Dict[str, Any]]:
    if not isinstance(row, dict):
        return None
    parsed_score = _parse_finished_score_text(str(row.get("score_text") or ""))
    if not parsed_score:
        return None
    home_score, away_score = parsed_score
    return {
        "league_code": str(row.get("league_code") or ""),
        "date": str(row.get("match_date") or ""),
        "home_team": str(row.get("home_team") or ""),
        "away_team": str(row.get("away_team") or ""),
        "home_score": home_score,
        "away_score": away_score,
        "status": "已结束",
        "source": "teams_markdown_finished",
    }


def _can_retry_mismatch_entry(entry: Dict[str, Any]) -> bool:
    if not isinstance(entry, dict):
        return False
    if str(entry.get("storage_mode") or "").strip() == "runtime_only":
        return False
    league_code = str(entry.get("league_code") or "").strip()
    if league_code not in LEAGUE_SOT_CODES:
        return False
    teams_match_id = str(entry.get("teams_match_id") or entry.get("match_id") or "").strip()
    if teams_match_id:
        return True
    return all(
        str(entry.get(field) or "").strip()
        for field in ("match_date", "home_team", "away_team")
    )


def _resolve_finished_result_from_teams(base_dir: Optional[str], entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if str(entry.get("storage_mode") or "").strip() == "runtime_only":
        return None
    teams_match_id = str(entry.get("teams_match_id") or entry.get("match_id") or "").strip()
    row = _lookup_teams_row(base_dir, teams_match_id) if teams_match_id else None
    if not row:
        league_code = str(entry.get("league_code") or "").strip()
        match_date = str(entry.get("match_date") or "").strip()
        home_team = str(entry.get("home_team") or "").strip()
        away_team = str(entry.get("away_team") or "").strip()
        rows, _ = _find_matching_teams_rows(base_dir, league_code, match_date, home_team, away_team)
        row = rows[0] if len(rows) == 1 else None
    return _build_finished_result_from_teams_row(row)


def _resolve_frozen_native_result(base_dir, entry, *, now):
    """Admit proven native 90-minute scores through current SoT schedule and frozen identity."""
    from pathlib import Path
    from domain.freeze_evaluation import evaluate
    from domain.freeze_scoring import frozen_target, resolve_result, score_decision
    from domain.prediction_evidence import BEIJING, parse_time
    from domain.prematch_freeze import FREEZE_DIR
    from storage.revisions import RevisionRepository
    base_dir = get_default_paths(base_dir).base_dir
    teams_id = str(entry.get("teams_match_id") or entry.get("match_id") or "")
    if entry.get("storage_mode") == "runtime_only" or not _looks_like_teams_match_id(teams_id):
        return None
    schedule = _lookup_teams_row(base_dir, teams_id)
    if not schedule:
        return None
    existing_score = _parse_finished_score_text(schedule["score_text"])
    kickoff, source = _parse_kickoff(schedule["match_date"], schedule["match_time"])
    if kickoff is None or source != "scheduled_time":
        return None
    clock = now.replace(tzinfo=BEIJING) if now.tzinfo is None else now
    repository = RevisionRepository(base_dir)
    root = Path(base_dir or get_default_paths().base_dir)/FREEZE_DIR
    admitted = []
    for path in root.rglob(teams_id+"__*.json"):
        try:
            record = json.loads(path.read_text())
            if not evaluate(record, minimum_minutes=0, maximum_minutes=525600)["eligible"]:
                continue
            match = record["match"]
            if (match["match_id"] != teams_id or match["league"] != schedule["league_code"]
                    or parse_time(record["kickoff"]) != parse_time(kickoff.isoformat())
                    or any(match[s+"_team"] != schedule[s+"_team"] for s in ("home", "away"))):
                continue
            target = frozen_target(repository, record)
            resolved = resolve_result(repository, target, as_of=clock.isoformat())
            if resolved is None or resolved[1].get("score_period") != "normaltime":
                continue
            ref, fact = resolved
            if score_decision(record, fact, target, as_of=clock.isoformat()) is None:
                continue
            if existing_score is not None and existing_score != (
                    fact["score"]["home"], fact["score"]["away"]):
                raise ValueError("frozen_native_result_teams_score_conflict")
            admitted.append({
                "league_code": schedule["league_code"], "date": schedule["match_date"],
                "home_team": schedule["home_team"], "away_team": schedule["away_team"],
                "home_score": fact["score"]["home"], "away_score": fact["score"]["away"],
                "status": "已结束", "source": "frozen_native_normaltime_verified",
                "result_evidence": {"result_reference": ref, "native_target": target["id"],
                    "freeze_path": str(path), "decision_sha256": record["decision_sha256"],
                    "score_period": "normaltime", "sot_schedule_identity_verified": True,
                    "production_qualification_granted": False}})
        except (ValueError, KeyError, TypeError, AttributeError, OSError, EOFError) as exc:
            logger.warning("冻结赛果核验未通过 %s: %s", teams_id, exc)
    if len({(r["home_score"], r["away_score"], r["result_evidence"]["native_target"])
            for r in admitted}) > 1:
        raise ValueError("frozen_native_result_conflict")
    return admitted[0] if admitted else None


def _apply_schedule_to_entry(entry: Dict[str, Any], match_date: str, match_time: str) -> bool:
    kickoff_dt, kickoff_source = _parse_kickoff(match_date, match_time)
    due_at = kickoff_dt + timedelta(hours=MATCH_DURATION_HOURS + RESULT_SYNC_DELAY_HOURS) if kickoff_dt else None
    changed = False
    normalized_time = str(match_time or "").strip()
    if str(entry.get("match_date") or "") != str(match_date or ""):
        entry["match_date"] = str(match_date or "")
        changed = True
    if str(entry.get("match_time") or "") != normalized_time:
        entry["match_time"] = normalized_time
        changed = True
    if str(entry.get("kickoff_source") or "") != kickoff_source:
        entry["kickoff_source"] = kickoff_source
        changed = True
    kickoff_iso = kickoff_dt.isoformat() if kickoff_dt else ""
    if str(entry.get("kickoff_at") or "") != kickoff_iso:
        entry["kickoff_at"] = kickoff_iso
        changed = True
    due_iso = due_at.isoformat() if due_at else ""
    if str(entry.get("due_at") or "") != due_iso:
        entry["due_at"] = due_iso
        changed = True
    return changed


def _build_teams_match_id_from_row(row: Dict[str, str]) -> str:
    league_code = str(row.get("league_code") or "").strip()
    match_date = str(row.get("match_date") or "").strip().replace("-", "")
    home_team = str(row.get("home_team") or "").strip()
    away_team = str(row.get("away_team") or "").strip()
    if not all((league_code, match_date, home_team, away_team)):
        return ""
    return f"{league_code}_{match_date}_{home_team}_{away_team}".strip("_")


def _apply_row_to_entry(entry: Dict[str, Any], row: Dict[str, str]) -> bool:
    changed = False
    if str(entry.get("league_code") or "") != row["league_code"]:
        entry["league_code"] = row["league_code"]
        changed = True
    if str(entry.get("home_team") or "") != row["home_team"]:
        entry["home_team"] = row["home_team"]
        changed = True
    if str(entry.get("away_team") or "") != row["away_team"]:
        entry["away_team"] = row["away_team"]
        changed = True
    if _apply_schedule_to_entry(entry, row["match_date"], row["match_time"]):
        changed = True
    return changed


def _refresh_registry_schedule_from_teams(
    base_dir: Optional[str],
    registry: Dict[str, Dict[str, Any]],
) -> bool:
    changed = False
    for key, entry in registry.items():
        if not isinstance(entry, dict):
            continue
        if str(entry.get("storage_mode") or "").strip() == "runtime_only":
            continue
        teams_match_id = str(entry.get("teams_match_id") or entry.get("match_id") or "").strip()
        row = _lookup_teams_row(base_dir, teams_match_id)
        if not row:
            row = _lookup_teams_row_by_external_id(
                base_dir,
                str(entry.get("league_code") or "").strip(),
                str(entry.get("external_match_id") or "").strip(),
            )
        if not row:
            continue
        if _apply_row_to_entry(entry, row):
            changed = True
        if str(entry.get("status") or "").strip() == "completed":
            authoritative = _build_finished_result_from_teams_row(row)
            stored_score = _parse_finished_score_text(entry.get("actual_score"))
            authoritative_score = (
                (authoritative["home_score"], authoritative["away_score"])
                if authoritative else None
            )
            if not authoritative_score or stored_score != authoritative_score:
                from result_manager import ResultManager
                ResultManager(base_dir).revoke_result(
                    entry, reason="result_invalidated_by_teams_sot")
                entry["completed_status_reset_reason"] = (
                    "teams_sot_result_invalidation"
                )
                entry["status"] = "pending"
                entry["actual_score"] = ""
                entry["actual_winner"] = ""
                entry["result_synced_at"] = ""
                entry["last_error"] = "result_invalidated_by_teams_sot"
                changed = True
        registry[key] = entry
    return changed


def _recanonicalize_registry_entry_from_teams(
    base_dir: Optional[str],
    key: str,
    entry: Dict[str, Any],
) -> Tuple[str, Dict[str, Any], str, bool]:
    if not isinstance(entry, dict):
        return key, entry, "teams_row_missing", False
    if str(entry.get("storage_mode") or "").strip() == "runtime_only":
        return key, entry, "runtime_only", False
    teams_match_id = str(entry.get("teams_match_id") or entry.get("match_id") or "").strip()
    row = _lookup_teams_row(base_dir, teams_match_id)
    reason = "teams_row_exact"
    if not row:
        league_code = str(entry.get("league_code") or "").strip()
        match_date = str(entry.get("match_date") or "").strip()
        home_team = str(entry.get("home_team") or "").strip()
        away_team = str(entry.get("away_team") or "").strip()
        rows, reason = _find_matching_teams_rows(base_dir, league_code, match_date, home_team, away_team)
        if len(rows) != 1:
            return key, entry, reason, False
        row = rows[0]
    updated_entry = dict(entry)
    changed = _apply_row_to_entry(updated_entry, row)
    canonical_teams_match_id = _build_teams_match_id_from_row(row)
    if canonical_teams_match_id and str(updated_entry.get("teams_match_id") or "") != canonical_teams_match_id:
        updated_entry["teams_match_id"] = canonical_teams_match_id
        changed = True
    new_key = key
    if _looks_like_teams_match_id(key):
        new_key = canonical_teams_match_id or key
        if str(updated_entry.get("match_id") or "") != new_key:
            updated_entry["match_id"] = new_key
            changed = True
    elif not str(updated_entry.get("match_id") or "").strip() and canonical_teams_match_id:
        updated_entry["match_id"] = canonical_teams_match_id
        changed = True
    return new_key, updated_entry, reason, changed


def _get_prediction_field(payload: Dict[str, Any], *field_names: str) -> Any:
    for field_name in field_names:
        value = payload.get(field_name)
        if value not in (None, ""):
            return value
    full_prediction = payload.get("full_prediction")
    if isinstance(full_prediction, dict):
        for field_name in field_names:
            value = full_prediction.get(field_name)
            if value not in (None, ""):
                return value
    return ""


def _build_match_id(payload: Dict[str, Any]) -> str:
    teams_match_id = _build_teams_match_id(payload)
    if teams_match_id:
        return teams_match_id
    internal_match_id = str(payload.get("internal_match_id") or "").strip()
    if internal_match_id:
        return internal_match_id
    explicit = str(payload.get("match_id") or "").strip()
    if explicit:
        return explicit
    external_match_id = _resolve_external_match_id(payload)
    if external_match_id:
        return external_match_id
    return ""


def _build_teams_match_id(payload: Dict[str, Any]) -> str:
    if str(_get_prediction_field(payload, "storage_mode") or "").strip() == "runtime_only":
        return ""
    for candidate in (
        payload.get("teams_match_id"),
        payload.get("internal_match_id"),
        payload.get("match_id"),
    ):
        explicit = str(candidate or "").strip()
        if _looks_like_teams_match_id(explicit):
            return explicit
    league_code = str(_get_prediction_field(payload, "league_code", "league") or "").strip()
    if league_code not in LEAGUE_SOT_CODES:
        return ""
    match_date = str(_get_prediction_field(payload, "match_date") or "").strip().replace("-", "")
    home_team = str(_get_prediction_field(payload, "home_team") or "").strip()
    away_team = str(_get_prediction_field(payload, "away_team") or "").strip()
    return f"{league_code}_{match_date}_{home_team}_{away_team}".strip("_")


def _resolve_external_match_id(payload: Dict[str, Any]) -> str:
    candidate = first_valid_external_match_id(payload.get("external_match_id"))
    if candidate:
        return candidate
    realtime = payload.get("realtime")
    if isinstance(realtime, dict):
        okooo = realtime.get("okooo")
        if isinstance(okooo, dict):
            candidate = first_valid_external_match_id(okooo.get("match_id"))
            if candidate:
                return candidate
    full_prediction = payload.get("full_prediction")
    if isinstance(full_prediction, dict):
        candidate = first_valid_external_match_id(full_prediction.get("external_match_id"))
        if candidate:
            return candidate
    return ""


def _merge_registry_entry(primary: Dict[str, Any], secondary: Dict[str, Any]) -> Dict[str, Any]:
    def _iso_dt(value: Any) -> Optional[datetime]:
        raw = str(value or "").strip()
        if not raw:
            return None
        try:
            return datetime.fromisoformat(raw)
        except Exception:
            return None

    def _schedule_dt(entry: Dict[str, Any]) -> Optional[datetime]:
        kickoff = _iso_dt(entry.get("kickoff_at"))
        if kickoff:
            return kickoff
        due = _iso_dt(entry.get("due_at"))
        if due:
            return due
        parsed, _ = _parse_kickoff(str(entry.get("match_date") or ""), str(entry.get("match_time") or ""))
        return parsed

    merged = dict(secondary)
    merged.update(primary)
    merged["check_count"] = max(int(primary.get("check_count") or 0), int(secondary.get("check_count") or 0))
    if not merged.get("last_checked_at"):
        merged["last_checked_at"] = str(secondary.get("last_checked_at") or "")
    if not merged.get("result_synced_at"):
        merged["result_synced_at"] = str(secondary.get("result_synced_at") or "")
    if not merged.get("last_error"):
        merged["last_error"] = str(secondary.get("last_error") or "")
    if secondary.get("status") == "completed" and secondary.get("result_synced_at"):
        merged["status"] = "completed"
    primary_schedule = _schedule_dt(primary)
    secondary_schedule = _schedule_dt(secondary)
    schedule_source = primary
    if secondary_schedule and (not primary_schedule or secondary_schedule > primary_schedule):
        schedule_source = secondary
    for field in (
        "league_code",
        "league_name",
        "match_date",
        "match_time",
        "home_team",
        "away_team",
        "kickoff_source",
        "kickoff_at",
        "due_at",
        "teams_match_id",
    ):
        if schedule_source.get(field):
            merged[field] = schedule_source.get(field)
    return merged


def register_prediction_result_sync(base_dir: Optional[str], prediction: Dict[str, Any]) -> Dict[str, Any]:
    if (
        prediction.get("prediction_blocked")
        or str(prediction.get("status") or "").strip() == "blocked_shadow_prediction"
        or str(prediction.get("prediction_storage_status") or "").strip() == "blocked_shadow_prediction"
    ):
        return {}
    match_id = _build_match_id(prediction)
    if not match_id:
        return {}

    league_code = str(_get_prediction_field(prediction, "league_code", "league") or "").strip()
    match_date = str(_get_prediction_field(prediction, "match_date") or "").strip()
    match_time = str(_get_prediction_field(prediction, "match_time") or "").strip()
    home_team = str(_get_prediction_field(prediction, "home_team") or "").strip()
    away_team = str(_get_prediction_field(prediction, "away_team") or "").strip()
    external_match_id = _resolve_external_match_id(prediction)
    teams_match_id = _build_teams_match_id(prediction)
    kickoff_dt, kickoff_source = _parse_kickoff(match_date, match_time)
    due_at = None
    if kickoff_dt:
        due_at = kickoff_dt + timedelta(hours=MATCH_DURATION_HOURS + RESULT_SYNC_DELAY_HOURS)

    registry = _load_registry(base_dir)
    prior = registry.get(match_id, {}) if isinstance(registry.get(match_id), dict) else {}
    if teams_match_id and teams_match_id != match_id and isinstance(registry.get(teams_match_id), dict):
        prior = _merge_registry_entry(prior, registry[teams_match_id])
    euro_closing_odds = _get_prediction_field(prediction, "euro_closing_odds")
    asian_line = _get_prediction_field(prediction, "asian_line")
    handicap_depth_bucket = str(_get_prediction_field(prediction, "handicap_depth_bucket") or "").strip()
    strength_diff = _get_prediction_field(prediction, "strength_diff")
    market_review_snapshot = build_market_review_snapshot(prediction)

    entry = {
        "match_id": match_id,
        "external_match_id": external_match_id,
        "teams_match_id": teams_match_id,
        "league_code": league_code,
        "league_name": str(_get_prediction_field(prediction, "league_name") or LEAGUE_NAME_MAP.get(league_code) or league_code),
        "storage_mode": str(_get_prediction_field(prediction, "storage_mode") or "").strip(),
        "match_date": match_date,
        "match_time": match_time,
        "home_team": home_team,
        "away_team": away_team,
        "prediction": _get_prediction_field(prediction, "prediction"),
        "confidence": _get_prediction_field(prediction, "confidence"),
        "registered_at": datetime.now().isoformat(),
        "kickoff_source": kickoff_source,
        "kickoff_at": kickoff_dt.isoformat() if kickoff_dt else "",
        "due_at": due_at.isoformat() if due_at else "",
        "status": "pending",
        "last_prediction_timestamp": str(_get_prediction_field(prediction, "timestamp") or ""),
        "check_count": int(prior.get("check_count") or 0),
        "last_checked_at": str(prior.get("last_checked_at") or ""),
        "result_synced_at": str(prior.get("result_synced_at") or ""),
        "last_error": str(prior.get("last_error") or ""),
    }
    if isinstance(euro_closing_odds, dict) and euro_closing_odds:
        entry["euro_closing_odds"] = euro_closing_odds
    if market_review_snapshot.get("available"):
        entry["market_review_snapshot"] = market_review_snapshot
    try:
        if asian_line not in (None, ""):
            entry["asian_line"] = float(asian_line)
    except Exception:
        pass
    if handicap_depth_bucket:
        entry["handicap_depth_bucket"] = handicap_depth_bucket
    try:
        if strength_diff not in (None, ""):
            entry["strength_diff"] = float(strength_diff)
    except Exception:
        pass
    if prior.get("status") == "completed" and prior.get("result_synced_at"):
        entry["status"] = "completed"
    teams_row = _lookup_teams_row(base_dir, teams_match_id)
    if teams_row:
        entry["league_code"] = teams_row["league_code"]
        entry["home_team"] = teams_row["home_team"]
        entry["away_team"] = teams_row["away_team"]
        _apply_schedule_to_entry(entry, teams_row["match_date"], teams_row["match_time"])
    registry[match_id] = entry
    if teams_match_id and teams_match_id != match_id:
        registry.pop(teams_match_id, None)
    _save_registry(base_dir, registry)
    return entry


def register_frozen_result_sync(base_dir, record, *, freeze_path):
    """Register fact collection only; never persist a candidate prediction as formal."""
    from domain.freeze_evaluation import evaluate
    from domain.freeze_scoring import frozen_target
    from storage.revisions import RevisionRepository
    if not evaluate(record, minimum_minutes=0, maximum_minutes=525600)["eligible"]:
        return {}
    match = record["match"]
    match_id = match["match_id"]
    if match["league"] not in LEAGUE_SOT_CODES or not _looks_like_teams_match_id(match_id):
        return {}
    target = frozen_target(RevisionRepository(base_dir), record)
    kickoff, source = _parse_kickoff(match["match_date"], match["match_time"])
    if kickoff is None or source != "scheduled_time":
        return {}
    registry = _load_registry(base_dir)
    prior = registry.get(match_id)
    if isinstance(prior, dict):
        if prior.get("native_target") not in (None, target["id"]):
            raise ValueError("frozen_result_registration_identity_conflict")
        return prior
    entry = {
        "match_id": match_id, "teams_match_id": match_id,
        "external_match_id": str(match.get("external_match_id") or ""),
        "league_code": match["league"], "match_date": match["match_date"],
        "match_time": match["match_time"], "home_team": match["home_team"],
        "away_team": match["away_team"], "kickoff_at": kickoff.isoformat(),
        "kickoff_source": source, "due_at": (kickoff+timedelta(hours=4)).isoformat(),
        "registered_at": datetime.now().isoformat(), "status": "pending",
        "check_count": 0, "last_checked_at": "", "result_synced_at": "", "last_error": "",
        "native_target": target["id"], "native_result_target": target, "result_only": True,
        "prediction_scope": record["decision"]["disposition"],
        "production_qualification_granted": False,
        "freeze_path": str(freeze_path), "decision_sha256": record["decision_sha256"]}
    registry[match_id] = entry
    _save_registry(base_dir, registry)
    return entry


def recover_frozen_result_sync(base_dir=None, *, match_ids=None):
    """Recover orphan freezes through original admission, including after kickoff."""
    from domain.prematch_freeze import FREEZE_DIR
    root = get_default_paths(base_dir).base_dir
    registry = _load_registry(root)
    report = {"registered": [], "rejected": [], "errors": []}
    for path in sorted((root / FREEZE_DIR).rglob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(record, dict):
                raise ValueError("frozen_record_not_an_object")
            match_id = record.get("match", {}).get("match_id")
            if match_id in registry or (match_ids is not None and match_id not in match_ids):
                continue
            entry = register_frozen_result_sync(root, record, freeze_path=path)
            if entry:
                registry[match_id] = entry
                report["registered"].append(match_id)
            else:
                report["rejected"].append(str(path))
        except (ValueError, KeyError, TypeError, OSError) as exc:
            report["errors"].append({"path": str(path), "error": str(exc)})
    return report


def pending_result_derivatives(base_dir):
    """Recover prior facts once, then read dedicated events which exports cannot acknowledge."""
    from storage.sot_persistence import SotPersistenceFacade
    facade = SotPersistenceFacade(base_dir)
    state = facade.load_state()
    if not state.writes_enabled:
        return []
    store = facade.store(state)
    if not store.path.is_file():
        return []
    store.recover_result_derivative_events()
    connection = store.read_connection()
    try:
        return [dict(row) for row in connection.execute(
            "SELECT e.*, r.status AS result_status, v.payload_json AS result_payload_json "
            "FROM outbox_events e LEFT JOIN results r ON r.match_id=e.aggregate_id "
            "LEFT JOIN result_versions v ON v.match_id=r.match_id "
            "AND v.result_version=r.result_version WHERE e.event_type='result.derivatives' "
            "AND e.status IN ('pending','retry') ORDER BY e.created_at,e.event_id")]
    finally:
        connection.close()


def retry_result_derivatives(base_dir):
    if not pending_result_derivatives(base_dir):
        return {}
    from result_manager import ResultManager
    return ResultManager(base_dir)._refresh_result_derivatives()


def mark_result_sync_completed(
    base_dir: Optional[str],
    match_id: str,
    actual_score: str,
    actual_winner: str,
) -> None:
    if not match_id:
        return
    registry = _load_registry(base_dir)
    touched = False
    for key, entry in registry.items():
        if not isinstance(entry, dict):
            continue
        candidates = {
            str(key).strip(),
            str(entry.get("match_id") or "").strip(),
            str(entry.get("external_match_id") or "").strip(),
            str(entry.get("teams_match_id") or "").strip(),
        }
        if str(match_id).strip() not in candidates:
            continue
        entry["status"] = "completed"
        entry["result_synced_at"] = datetime.now().isoformat()
        entry["actual_score"] = actual_score
        entry["actual_winner"] = actual_winner
        entry["last_error"] = ""
        registry[key] = entry
        touched = True
    if not touched:
        return
    _save_registry(base_dir, registry)


def migrate_result_sync_registry_match_ids(base_dir: Optional[str] = None) -> Dict[str, Any]:
    from storage import PredictionArchiveStore

    registry = _load_registry(base_dir)
    archive = PredictionArchiveStore(base_dir).load()
    migrated = 0
    merged = 0
    normalized: Dict[str, Dict[str, Any]] = {}
    for key, entry in list(registry.items()):
        if not isinstance(entry, dict):
            continue
        archived = archive.get(key) if key in archive else None
        external_match_id = str(entry.get("external_match_id") or "").strip()
        if not external_match_id and isinstance(archived, dict):
            external_match_id = _resolve_external_match_id(archived)
        updated_entry = dict(entry)
        updated_entry["external_match_id"] = external_match_id
        teams_match_id = _build_teams_match_id(updated_entry)
        updated_entry["teams_match_id"] = teams_match_id
        target_key = _build_match_id(updated_entry) or str(entry.get("match_id") or key).strip() or key
        updated_entry["match_id"] = target_key
        existing = normalized.get(target_key)
        if existing:
            normalized[target_key] = _merge_registry_entry(updated_entry, existing)
            merged += 1
        else:
            normalized[target_key] = updated_entry
        if target_key != key or external_match_id or teams_match_id:
            migrated += 1
    if migrated or merged:
        baseline = getattr(registry, "baseline", None)
        if baseline is not None:
            registry.clear()
            registry.update(normalized)
            normalized = registry
        _save_registry(base_dir, normalized)
    return {
        "updated_at": datetime.now().isoformat(),
        "total_entries": len(normalized) if (migrated or merged) else len(registry),
        "migrated_entries": migrated,
        "merged_entries": merged,
    }


def _fetch_finished_matches(league_code: str, match_date: str) -> List[Dict[str, Any]]:
    league_name = LEAGUE_NAME_MAP.get(league_code)
    if not league_name:
        return []
    try:
        payload = fetch_day(league_name, league_code, match_date)
    except Exception as exc:
        logger.warning("自动同步赛果抓取失败 %s %s: %s", league_code, match_date, exc)
        return []
    if not isinstance(payload, dict):
        return []
    matches = payload.get("matches", [])
    finished: List[Dict[str, Any]] = []
    for item in matches:
        if not isinstance(item, dict):
            continue
        if item.get("status") != "已结束":
            continue
        if item.get("home_score") is None or item.get("away_score") is None:
            continue
        finished.append(item)
    return finished


def _normalize_direct_result_text(text: str) -> str:
    normalized = re.sub(r"\s+", " ", str(text or "")).strip()
    if not normalized:
        return ""
    normalized = re.sub(
        r"\s+(?:盈亏|亚指|欧指|分析|预测|AI|积分|阵容)(?:\s+.*)?$",
        "",
        normalized,
        flags=re.IGNORECASE,
    ).strip()
    return normalized


def _parse_direct_result_header(text: str) -> Optional[Dict[str, Any]]:
    normalized = _normalize_direct_result_text(text)
    if not normalized:
        return None
    match = re.search(
        r"^(?:\[[^\]]+\])?\s*(?P<home>.+?)\s+"
        r"(?P<home_score>\d{1,2})\s*[-:]\s*(?P<away_score>\d{1,2})"
        r"(?:\s*\(半\s*(?P<half_home>\d{1,2})\s*[-:]\s*(?P<half_away>\d{1,2})\))?"
        r"\s+(?P<away>.+?)\s*(?:\[[^\]]+\])?$",
        normalized,
    )
    if not match:
        return None
    home_team = re.sub(r"^\[[^\]]+\]\s*", "", match.group("home")).strip()
    away_team = re.sub(r"\s*\[[^\]]+\]$", "", match.group("away")).strip()
    if not home_team or not away_team:
        return None
    result = {
        "status": "已结束",
        "home_team": home_team,
        "away_team": away_team,
        "home_score": int(match.group("home_score")),
        "away_score": int(match.group("away_score")),
        "score": f"{int(match.group('home_score'))}-{int(match.group('away_score'))}",
        "header_text": normalized,
    }
    if match.group("half_home") is not None and match.group("half_away") is not None:
        result["half_time_score"] = f"{int(match.group('half_home'))}-{int(match.group('half_away'))}"
    return result


def _parse_direct_result_title(title: str) -> Dict[str, str]:
    normalized = re.sub(r"\s+", " ", str(title or "")).strip()
    match = re.search(r"战绩走势-(?P<home>.+?)vs(?P<away>.+?)(?:【|-\s*澳客|$)", normalized)
    if not match:
        return {}
    return {
        "home_team": match.group("home").strip(),
        "away_team": match.group("away").strip(),
    }


def _extract_match_result_direct_payload(client: Any, match_id: str) -> Dict[str, Any]:
    history_url = build_okooo_match_url("history", match_id)
    client.open(history_url)
    time.sleep(2.5)
    state_text = ""
    try:
        state_text = client.state()
    except Exception:
        state_text = ""
    blocked = is_okooo_blocked_text(state_text)
    payload = client.eval_json(
        r"""
(() => {
  const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  const blockedText = norm(document.body?.innerText || '');
  const html = String(document.documentElement?.outerHTML || '');
  const title = String(document.title || '');
  const hasVerifyIframe = Array.from(document.querySelectorAll('iframe')).some((el) => {
    const attrs = `${el.id || ''} ${el.className || ''} ${el.src || ''}`.toLowerCase();
    return /(verify|captcha|geetest|aliyun|nc_|vcode)/.test(attrs);
  });
  const hasVerifyImage = Array.from(document.querySelectorAll('img')).some((el) => {
    const attrs = `${el.id || ''} ${el.className || ''} ${el.src || ''} ${el.alt || ''}`.toLowerCase();
    const width = Number(el.naturalWidth || el.width || 0);
    const height = Number(el.naturalHeight || el.height || 0);
    return /(verify|captcha|geetest|aliyun|slider|nc_)/.test(attrs) && Math.max(width, height) >= 200;
  });
  const selectors = [
    '.page-fixed-top .page-nav',
    '.page-nav',
    '.content.match-nav-content',
    '.match-nav-content',
    '.date',
    'header',
    'h1',
    'h2'
  ];
  const candidates = [];
  const seen = new Set();
  for (const selector of selectors) {
    for (const el of document.querySelectorAll(selector)) {
      const text = norm(el.innerText || '');
      if (!text || seen.has(text)) continue;
      seen.add(text);
      candidates.push({selector, text: text.slice(0, 400)});
    }
  }
  return JSON.stringify({
    title,
    blocked: [
      '访问被阻断',
      '安全威胁',
      '您的访问被阻断',
      '请进行验证',
      '滑动到最右边',
      '拖动滑块',
      '请按住滑块',
      '验证码'
    ].some((marker) => blockedText.includes(marker) || title.includes(marker))
      || title.includes('405')
      || (html.includes('<canvas') && /(verify|captcha|geetest|aliyun|nc_|slider)/i.test(html))
      || hasVerifyIframe
      || hasVerifyImage,
    body_head: blockedText.slice(0, 2000),
    candidates,
  });
})()
"""
    )
    if not isinstance(payload, dict):
        payload = {}
    payload["url"] = history_url
    payload["blocked"] = bool(payload.get("blocked")) or blocked
    return payload


def _fetch_match_result_direct_by_match_id(base_dir: Optional[str], external_match_id: str) -> Optional[Dict[str, Any]]:
    wanted_id = first_valid_external_match_id(external_match_id)
    if not wanted_id:
        return None
    try:
        from collectors.okooo import DEFAULT_CHROME_PATH, build_okooo_driver_chain
        from okooo_save_snapshot import BrowserUse, LocalChromeSession, _ensure_local_chrome
    except Exception as exc:
        logger.warning("加载单场 MatchID 赛果直连抓取依赖失败 %s: %s", wanted_id, exc)
        return None

    paths = get_default_paths(base_dir)
    driver_chain = build_okooo_driver_chain("local-chrome", chrome_path=DEFAULT_CHROME_PATH)
    if not driver_chain:
        logger.warning("单场 MatchID 赛果直连抓取不可用 %s: 无可用 driver", wanted_id)
        return None

    last_error = ""
    for driver in driver_chain:
        client = None
        try:
            if driver == "local-chrome":
                chrome_meta = _ensure_local_chrome(
                    9222,
                    DEFAULT_CHROME_PATH,
                    str(paths.runtime_file("chrome_profile")),
                )
                port = int(chrome_meta.get("port") or 9222)
                client = LocalChromeSession(port=port, session_name=f"result_sync_{wanted_id}")
            else:
                client = BrowserUse(session=f"result_sync_{wanted_id}_{int(time.time())}")
            payload = _extract_match_result_direct_payload(client, wanted_id)
            if payload.get("blocked"):
                last_error = "verification_required"
                break
            title_teams = _parse_direct_result_title(str(payload.get("title") or ""))
            candidates = payload.get("candidates", [])
            parsed: Optional[Dict[str, Any]] = None
            for item in candidates if isinstance(candidates, list) else []:
                if not isinstance(item, dict):
                    continue
                parsed = _parse_direct_result_header(str(item.get("text") or ""))
                if parsed:
                    parsed["matched_selector"] = str(item.get("selector") or "")
                    break
            if not parsed:
                parsed = _parse_direct_result_header(str(payload.get("body_head") or ""))
            if parsed:
                parsed.update({k: v for k, v in title_teams.items() if v and not parsed.get(k)})
                parsed["match_id"] = wanted_id
                parsed["source"] = "okooo_history_match_direct"
                parsed["history_url"] = str(payload.get("url") or "")
                return parsed
            last_error = "not_finished_or_unparseable"
        except Exception as exc:
            last_error = str(exc)
        finally:
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass
    if last_error:
        logger.warning("按 MatchID 直连单场赛果抓取失败 %s: %s", wanted_id, last_error)
    return None


def _find_match_in_payload_by_match_id(payload: Dict[str, Any], wanted_id: str) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return None
    matches = payload.get("matches", [])
    for item in matches if isinstance(matches, list) else []:
        if not isinstance(item, dict):
            continue
        if str(item.get("match_id") or "").strip() != wanted_id:
            continue
        if item.get("status") != "已结束":
            return None
        if item.get("home_score") is None or item.get("away_score") is None:
            return None
        return item
    return None


def _fetch_match_by_match_id(
    base_dir: Optional[str],
    league_code: str,
    match_date: str,
    external_match_id: str,
) -> Optional[Dict[str, Any]]:
    wanted_id = first_valid_external_match_id(external_match_id)
    if not wanted_id:
        return None
    try:
        schedule_root = get_default_paths(base_dir).schedules_dir
        for file_path in schedule_root.rglob("*.json"):
            try:
                payload = json.loads(file_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            matched = _find_match_in_payload_by_match_id(payload, wanted_id)
            if matched:
                return matched
    except Exception as exc:
        logger.warning("按 MatchID 读取已抓取赛程失败 %s: %s", wanted_id, exc)
    direct_matched = _fetch_match_result_direct_by_match_id(base_dir, wanted_id)
    if direct_matched:
        direct_matched = dict(direct_matched)
        direct_matched.setdefault("date", match_date)
        direct_matched.setdefault("league_code", league_code)
        return direct_matched
    league_name = LEAGUE_NAME_MAP.get(league_code)
    if not league_name or not match_date:
        return None
    try:
        base_day = datetime.strptime(match_date, "%Y-%m-%d")
        for delta in (0, -1, 1, -2, 2):
            query_date = (base_day + timedelta(days=delta)).strftime("%Y-%m-%d")
            payload = fetch_day(league_name, league_code, query_date)
            matched = _find_match_in_payload_by_match_id(payload or {}, wanted_id)
            if matched:
                matched = dict(matched)
                matched.setdefault("date", query_date)
                matched.setdefault("league_code", league_code)
                return matched
    except Exception as exc:
        logger.warning("按 MatchID 远程补抓赛果失败 %s: %s", wanted_id, exc)
    return None


def _result_matches_entry(entry: Dict[str, Any], item: Dict[str, Any]) -> bool:
    if not isinstance(entry, dict) or not isinstance(item, dict):
        return False
    league_code = str(entry.get("league_code") or "").strip()
    alias_map = load_team_alias_map(None)
    wanted_home = str(entry.get("home_team") or "").strip()
    wanted_away = str(entry.get("away_team") or "").strip()
    return _teams_names_match(league_code, str(item.get("home_team") or ""), wanted_home, alias_map=alias_map) and _teams_names_match(
        league_code,
        str(item.get("away_team") or ""),
        wanted_away,
        alias_map=alias_map,
    )


def _match_finished_item(entry: Dict[str, Any], finished: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    wanted_id = first_valid_external_match_id(entry.get("external_match_id"))
    for item in finished:
        if _result_matches_entry(entry, item):
            return item
    for item in finished:
        if wanted_id and str(item.get("match_id") or "").strip() == wanted_id and _result_matches_entry(entry, item):
            return item
    return None


def sync_due_prediction_results(
    base_dir: Optional[str] = None,
    *,
    now: Optional[datetime] = None,
    limit: int = 20,
    max_batches: int = 1,
    match_ids=None,
) -> Dict[str, Any]:
    base_dir = get_default_paths(base_dir).base_dir
    frozen_recovery = recover_frozen_result_sync(base_dir, match_ids=match_ids)
    registry_migration = migrate_result_sync_registry_match_ids(base_dir)
    registry = _load_registry(base_dir)
    registry_changed = _refresh_registry_schedule_from_teams(base_dir, registry)
    current_time = now or datetime.now()
    due_entries: List[Tuple[str, Dict[str, Any]]] = []
    for match_id, entry in registry.items():
        if match_ids is not None and match_id not in match_ids:
            continue
        if not isinstance(entry, dict):
            continue
        status = str(entry.get("status") or "").strip()
        if status == "completed":
            continue
        if status == "mismatch" and not _can_retry_mismatch_entry(entry):
            continue
        due_at = str(entry.get("due_at") or "").strip()
        if not due_at:
            continue
        try:
            if datetime.fromisoformat(due_at) <= current_time:
                due_entries.append((match_id, entry))
        except Exception:
            continue
    # 先检查从未检查或最久未检查的记录，避免旧的缺赛果记录占满队列。
    due_entries.sort(key=lambda item: (
        str(item[1].get("last_checked_at") or ""),
        str(item[1].get("due_at") or ""),
    ))
    total_due_count = len(due_entries)
    batch_size = max(0, int(limit))
    batch_limit = max(0, int(max_batches))
    due_entries = due_entries[: batch_size * batch_limit]

    if not due_entries:
        if registry_changed:
            _save_registry(base_dir, registry)
        return {
            "checked_at": current_time.isoformat(),
            "registry_migration": registry_migration,
            "frozen_recovery": frozen_recovery,
            "derivative_refresh": retry_result_derivatives(base_dir),
            "due_count": 0,
            "updated_count": 0,
            "pending_count": 0,
            "total_due_count": total_due_count,
            "remaining_due_count": total_due_count,
            "unprocessed_due_count": total_due_count,
            "batch_count": 0,
            "updates": [],
        }

    from result_manager import ResultManager

    manager = ResultManager(base_dir)
    native_targets = [item["native_result_target"] for _, item in due_entries
                      if item.get("result_only") and item.get("native_result_target")]
    if native_targets:
        try:
            from domain.prematch_information import capture_results
            capture_results(base_dir or str(get_default_paths().base_dir),
                            [{"payload": {"target": t}} for t in native_targets])
        except (ValueError, KeyError, TypeError, OSError) as exc:
            logger.warning("原生赛果补证待恢复: %s", exc)
        finally:
            if now is None:
                current_time = datetime.now()
    existing_results = {item["match_id"] for item in manager.load_results() if isinstance(item, dict) and item.get("match_id")}
    fetch_cache: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    updates: List[Dict[str, Any]] = []

    for index, (original_match_id, original_entry) in enumerate(due_entries):
        if index and index % batch_size == 0:
            _save_registry(base_dir, registry)
        match_id = original_match_id
        entry = dict(original_entry)
        rekeyed = False
        new_key, entry, recanonicalize_reason, recanonicalized = _recanonicalize_registry_entry_from_teams(base_dir, match_id, entry)
        if recanonicalized:
            registry_changed = True
        if new_key != match_id:
            prior = registry.get(new_key)
            if isinstance(prior, dict):
                entry = _merge_registry_entry(entry, prior)
            registry.pop(match_id, None)
            match_id = new_key
            rekeyed = True
            registry_changed = True
        registry[match_id] = entry

        teams_match_id = str(entry.get("teams_match_id") or "").strip()
        entry["check_count"] = int(entry.get("check_count") or 0) + 1
        entry["last_checked_at"] = current_time.isoformat()

        matched = (None if entry.get("result_only")
                   else _resolve_finished_result_from_teams(base_dir, entry))
        if not matched:
            try:
                matched = _resolve_frozen_native_result(base_dir, entry, now=current_time)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                entry["status"] = "pending"
                entry["last_error"] = str(exc)
                registry[match_id] = entry
                updates.append({"match_id": match_id, "updated": False, "reason": str(exc)})
                continue
        if not matched and entry.get("result_only"):
            entry["status"] = "pending"
            entry["last_error"] = "verified_native_normaltime_result_pending"
            registry[match_id] = entry
            updates.append({"match_id": match_id, "updated": False, "reason": entry["last_error"]})
            continue
        if not matched:
            external_mismatch = False
            matched = _fetch_match_by_match_id(
                base_dir,
                str(entry.get("league_code") or ""),
                str(entry.get("match_date") or ""),
                str(entry.get("external_match_id") or ""),
            )
            if matched and not _result_matches_entry(entry, matched):
                matched = None
                external_mismatch = True

            if not matched:
                key = (str(entry.get("league_code") or ""), str(entry.get("match_date") or ""))
                if key not in fetch_cache:
                    fetch_cache[key] = _fetch_finished_matches(*key)
                matched = _match_finished_item(entry, fetch_cache[key])
        else:
            external_mismatch = False

        if (not matched and not entry.get("completed_status_reset_reason")
                and (match_id in existing_results or (teams_match_id and teams_match_id in existing_results))):
            entry["status"] = "completed"
            entry["result_synced_at"] = current_time.isoformat()
            entry["last_error"] = ""
            updates.append({
                "match_id": match_id,
                "updated": False,
                "reason": "already_completed",
                "rekeyed": rekeyed,
            })
            registry[match_id] = entry
            continue

        if not matched:
            mismatch_reason = ""
            if recanonicalize_reason in {"teams_row_missing", "teams_row_ambiguous"}:
                mismatch_reason = recanonicalize_reason
            elif external_mismatch:
                mismatch_reason = "external_match_id_team_mismatch"
            elif (not entry.get("completed_status_reset_reason")
                  and (recanonicalized or recanonicalize_reason.startswith("teams_row_"))):
                mismatch_reason = "result_not_found_after_recanonicalization"
            if mismatch_reason:
                entry["status"] = "mismatch"
                entry["last_error"] = mismatch_reason
                updates.append({"match_id": match_id, "updated": False, "reason": mismatch_reason, "rekeyed": rekeyed})
            else:
                entry["status"] = "pending"
                entry["last_error"] = (
                    "result_invalidated_by_teams_sot" if entry.get("completed_status_reset_reason")
                    else "result_not_available_yet")
                updates.append({"match_id": match_id, "updated": False, "reason": "not_finished_or_not_found", "rekeyed": rekeyed})
            registry[match_id] = entry
            continue

        home_score = int(matched["home_score"])
        away_score = int(matched["away_score"])
        try:
            target_league = str(matched.get("league_code") or entry.get("league_code") or "")
            if str(entry.get("teams_match_id") or "").strip():
                result = manager.save_result(
                    f"{entry.get('home_team')} vs {entry.get('away_team')}",
                    home_score,
                    away_score,
                    league=target_league,
                    date_override=str(matched.get("date") or entry.get("match_date") or ""),
                    refresh_derivatives=False,
                )
            else:
                result = manager.save_runtime_only_result(
                    entry,
                    home_score,
                    away_score,
                    refresh_derivatives=False,
                )
            entry["status"] = "completed"
            entry["result_synced_at"] = current_time.isoformat()
            entry["actual_score"] = result.get("actual_score")
            entry["actual_winner"] = result.get("actual_winner")
            entry["last_error"] = ""
            if matched.get("result_evidence"):
                entry["result_evidence"] = matched["result_evidence"]
            updates.append(
                {
                    "match_id": match_id,
                    "updated": True,
                    "actual_score": result.get("actual_score"),
                    "home_team": entry.get("home_team"),
                    "away_team": entry.get("away_team"),
                    "rekeyed": rekeyed,
                }
            )
        except Exception as exc:
            entry["status"] = "pending"
            entry["last_error"] = str(exc)
            updates.append({"match_id": match_id, "updated": False, "reason": str(exc), "rekeyed": rekeyed})
        registry[match_id] = entry

    if registry_changed or due_entries:
        _save_registry(base_dir, registry)
    updated_count = sum(1 for item in updates if item.get("updated"))
    pending_count = sum(1 for item in updates if not item.get("updated") and registry.get(item.get("match_id"), {}).get("status") == "pending")
    # 每个候选本轮最多检查一次；已检查但未取得赛果的记录也计入积压。
    remaining_due_count = 0
    for key, entry in registry.items():
        if match_ids is not None and key not in match_ids:
            continue
        if not isinstance(entry, dict) or entry.get("status") == "completed":
            continue
        if entry.get("status") == "mismatch" and not _can_retry_mismatch_entry(entry):
            continue
        try:
            remaining_due_count += datetime.fromisoformat(str(entry.get("due_at") or "")) <= current_time
        except ValueError:
            continue
    derivative_refresh = (manager._refresh_result_derivatives() if updated_count
                          else retry_result_derivatives(base_dir))
    return {
        "checked_at": current_time.isoformat(),
        "registry_migration": registry_migration,
        "frozen_recovery": frozen_recovery,
        "due_count": len(due_entries),
        "updated_count": updated_count,
        "pending_count": pending_count,
        "total_due_count": total_due_count,
        "remaining_due_count": remaining_due_count,
        "unprocessed_due_count": max(0, total_due_count - len(due_entries)),
        "batch_count": (len(due_entries) + batch_size - 1) // batch_size,
        "derivative_refresh": derivative_refresh,
        "updates": updates,
    }


def _run_upset_density_monitor(report: Dict[str, Any]) -> None:
    """有新结算时附带计算冷门密度 z 值，失败不影响赛果同步主流程。"""
    if not report.get("updated_count"):
        return
    try:
        from tools.monitor_upset_density import run_monitor

        record = run_monitor()
        if record:
            report["upset_density"] = {
                "z": record["stat"]["z"],
                "alert": record["alert"],
                "expected_hits": record["stat"]["expected_hits"],
                "hits": record["stat"]["hits"],
                "n": record["stat"]["n"],
            }
    except Exception as exc:  # noqa: BLE001
        report["upset_density_error"] = str(exc)


def run_result_sync_daemon(
    base_dir: Optional[str] = None,
    *,
    interval_minutes: int = 10,
    max_cycles: int = 0,
) -> Dict[str, Any]:
    cycles = 0
    last_report: Dict[str, Any] = {}
    while True:
        last_report = sync_due_prediction_results(base_dir, limit=50)
        _run_upset_density_monitor(last_report)
        cycles += 1
        if max_cycles and cycles >= max_cycles:
            break
        time.sleep(max(60, int(interval_minutes) * 60))
    last_report["cycles"] = cycles
    return last_report
