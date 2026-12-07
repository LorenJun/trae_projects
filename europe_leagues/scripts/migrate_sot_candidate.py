#!/usr/bin/env python3
"""Build the SQLite v4 candidate SoT from the current read-only shadow store."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.migrate_shadow_store import ensure_current_shadow_store
from storage.sot_store import (
    SCHEMA_VERSION,
    SotStore,
    canonical_json,
    digest,
    utc_now,
)

MIGRATION_VERSION = 4


def _nonempty(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    return text or None


def _kickoff_at(match_date: Any, match_time: Any) -> Optional[str]:
    date_text = _nonempty(match_date)
    time_text = _nonempty(match_time)
    if not date_text or not time_text:
        return None
    try:
        return datetime.fromisoformat(f"{date_text}T{time_text}:00+08:00").isoformat()
    except ValueError:
        return None


def _before(left: Optional[str], right: Optional[str]) -> bool:
    if not left or not right:
        return False
    try:
        return datetime.fromisoformat(left.replace("Z", "+00:00")) < datetime.fromisoformat(
            right.replace("Z", "+00:00")
        )
    except (TypeError, ValueError):
        return False


def _score_parts(score: Any) -> tuple[Optional[int], Optional[int]]:
    text = str(score or "").strip()
    if "-" not in text:
        return None, None
    left, right = text.split("-", 1)
    try:
        return int(left.strip()), int(right.strip())
    except ValueError:
        return None, None


def _winner(value: Any) -> Optional[str]:
    text = _nonempty(value)
    mapping = {"主胜": "home", "平局": "draw", "客胜": "away"}
    return mapping.get(text, text)


def _load_json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    try:
        parsed = json.loads(str(value or "{}"))
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _source_state(connection: sqlite3.Connection) -> dict[str, Any]:
    projection = connection.execute(
        "SELECT source_bundle_hash,source_hashes_json,alias_map_hash,run_id "
        "FROM projection_state WHERE singleton=1"
    ).fetchone()
    if not projection:
        raise RuntimeError("shadow_projection_state_missing")
    return {
        "source_bundle_hash": str(projection["source_bundle_hash"]),
        "source_hashes": json.loads(projection["source_hashes_json"]),
        "alias_map_hash": str(projection["alias_map_hash"]),
        "shadow_run_id": str(projection["run_id"]),
    }


def _existing_result(
    db_path: Path, source_bundle_hash: str
) -> Optional[dict[str, Any]]:
    if not db_path.is_file():
        return None
    try:
        connection = sqlite3.connect(
            db_path.resolve().as_uri() + "?mode=ro", uri=True
        )
        connection.row_factory = sqlite3.Row
        try:
            row = connection.execute(
                "SELECT summary_json FROM migration_runs "
                "WHERE source_bundle_hash=? AND status='completed'",
                (source_bundle_hash,),
            ).fetchone()
            if row:
                result = json.loads(row["summary_json"])
                if result.get("migration_version") != MIGRATION_VERSION:
                    return None
                result["idempotent_reuse"] = True
                return result
        finally:
            connection.close()
    except sqlite3.Error:
        return None
    return None


def _insert_match(
    target: sqlite3.Connection, row: sqlite3.Row
) -> None:
    external_match_id = _nonempty(row["external_match_id"])
    teams_match_id = _nonempty(row["teams_match_id"])
    status = "verified" if external_match_id and teams_match_id else "partial"
    now = utc_now()
    try:
        target.execute(
            "INSERT INTO matches("
            "match_id,external_match_id,teams_match_id,league_code,match_date,"
            "kickoff_at,home_team,away_team,identity_status,created_at,updated_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                row["match_key"],
                external_match_id,
                teams_match_id,
                _nonempty(row["league_code"]),
                _nonempty(row["match_date"]),
                _kickoff_at(row["match_date"], row["match_time"]),
                _nonempty(row["home_team"]),
                _nonempty(row["away_team"]),
                status,
                now,
                now,
            ),
        )
    except sqlite3.IntegrityError as exc:
        raise RuntimeError(
            f"candidate_match_identity_collision:{row['match_key']}:{exc}"
        ) from exc


def _prediction_payload(
    source: sqlite3.Connection, source_name: str, source_key: str
) -> tuple[dict[str, Any], Optional[str]]:
    row = source.execute(
        "SELECT payload_json,as_of_time FROM prediction_history "
        "WHERE source_name=? AND source_key=? "
        "ORDER BY version DESC LIMIT 1",
        (source_name, source_key),
    ).fetchone()
    if not row:
        return {}, None
    return _load_json(row["payload_json"]), _nonempty(row["as_of_time"])


def _ensure_history_match(
    source: sqlite3.Connection,
    target: sqlite3.Connection,
    *,
    match_id: str,
    source_name: str,
    source_key: str,
    fallback_payload: dict[str, Any],
) -> None:
    if target.execute(
        "SELECT 1 FROM matches WHERE match_id=?", (match_id,)
    ).fetchone():
        return
    prediction_payload, _ = _prediction_payload(source, source_name, source_key)
    payload = prediction_payload or fallback_payload
    now = utc_now()
    target.execute(
        "INSERT INTO matches("
        "match_id,league_code,match_date,kickoff_at,home_team,away_team,"
        "identity_status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (
            match_id,
            _nonempty(payload.get("league_code") or payload.get("league")),
            _nonempty(payload.get("match_date")),
            _kickoff_at(payload.get("match_date"), payload.get("match_time")),
            _nonempty(payload.get("home_team")),
            _nonempty(payload.get("away_team")),
            "partial",
            now,
            now,
        ),
    )


def _ensure_history_capture(
    target: sqlite3.Connection,
    captures: dict[tuple[str, str], str],
    *,
    source_name: str,
    source_key: str,
    match_id: str,
    payload_json: str,
    captured_at: Optional[str],
) -> str:
    key = (source_name, source_key)
    existing = captures.get(key)
    if existing:
        return existing
    capture_id = digest(
        "legacy_history_capture", source_name, source_key, payload_json
    )
    target.execute(
        "INSERT OR IGNORE INTO raw_captures("
        "capture_id,source_name,match_id,captured_at,received_at,"
        "request_fingerprint,payload_hash,payload_json,capture_status,"
        "parser_version,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            capture_id,
            source_name,
            match_id,
            captured_at,
            utc_now(),
            digest("legacy_history_request", source_name, source_key),
            digest(payload_json),
            payload_json,
            "legacy_history_import",
            "shadow_v3_history",
            utc_now(),
        ),
    )
    captures[key] = capture_id
    return capture_id


def _migrate_sources(
    source: sqlite3.Connection,
    target: sqlite3.Connection,
    run_id: str,
) -> dict[tuple[str, str], str]:
    captures: dict[tuple[str, str], str] = {}
    snapshots = source.execute(
        "SELECT source_name,payload_hash,source_path,byte_size,record_count "
        "FROM source_snapshots ORDER BY source_name,payload_hash"
    ).fetchall()
    for row in snapshots:
        target.execute(
            "INSERT INTO source_snapshots VALUES(?,?,?,?,?,?,?)",
            (
                row["source_name"],
                row["payload_hash"],
                row["source_path"],
                row["byte_size"],
                row["record_count"],
                utc_now(),
                run_id,
            ),
        )

    records = source.execute(
        "SELECT source_name,source_key,source_record_hash,source_payload_hash,"
        "match_key FROM source_records ORDER BY source_name,source_key"
    ).fetchall()
    for row in records:
        source_name = str(row["source_name"])
        source_key = str(row["source_key"])
        payload, as_of_time = _prediction_payload(source, source_name, source_key)
        payload_json = canonical_json(payload)
        capture_id = digest(
            "legacy_capture", source_name, source_key, row["source_record_hash"]
        )
        target.execute(
            "INSERT INTO raw_captures("
            "capture_id,source_name,match_id,captured_at,received_at,"
            "request_fingerprint,payload_hash,payload_json,capture_status,"
            "parser_version,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                capture_id,
                source_name,
                row["match_key"],
                as_of_time,
                utc_now(),
                digest("legacy_request", source_name, source_key),
                digest(payload_json),
                payload_json,
                "legacy_import",
                f"shadow_v{3}",
                utc_now(),
            ),
        )
        target.execute(
            "INSERT INTO legacy_source_records VALUES(?,?,?,?,?,?,?)",
            (
                source_name,
                source_key,
                row["source_record_hash"],
                row["source_payload_hash"],
                row["match_key"],
                capture_id,
                run_id,
            ),
        )
        captures[(source_name, source_key)] = capture_id
    return captures


def _migrate_market_snapshots(
    source: sqlite3.Connection,
    target: sqlite3.Connection,
    captures: dict[tuple[str, str], str],
) -> dict[tuple[str, str, str], str]:
    mapping: dict[tuple[str, str, str], str] = {}
    rows = source.execute(
        "SELECT source_name,source_key,snapshot_version,match_key,snapshot_hash,"
        "captured_at,payload_json FROM market_snapshot_history "
        "ORDER BY match_key,source_name,source_key,snapshot_version"
    ).fetchall()
    for row in rows:
        source_name = str(row["source_name"])
        source_key = str(row["source_key"])
        snapshot_hash = str(row["snapshot_hash"])
        payload = _load_json(row["payload_json"])
        _ensure_history_match(
            source,
            target,
            match_id=str(row["match_key"]),
            source_name=source_name,
            source_key=source_key,
            fallback_payload=payload,
        )
        capture_id = _ensure_history_capture(
            target,
            captures,
            source_name=source_name,
            source_key=source_key,
            match_id=str(row["match_key"]),
            payload_json=str(row["payload_json"]),
            captured_at=_nonempty(row["captured_at"]),
        )
        key = (source_name, source_key, snapshot_hash)
        existing = target.execute(
            "SELECT snapshot_id FROM market_snapshots "
            "WHERE match_id=? AND snapshot_hash=?",
            (row["match_key"], snapshot_hash),
        ).fetchone()
        if existing:
            mapping[key] = str(existing["snapshot_id"])
            continue
        current = source.execute(
            "SELECT euro_complete,asian_complete,totals_complete,"
            "euro_final_home,euro_final_draw,euro_final_away,"
            "asian_final_line,asian_final_home_water,asian_final_away_water,"
            "totals_final_line,totals_final_over,totals_final_under "
            "FROM market_snapshots WHERE source_name=? AND source_key=?",
            (source_name, source_key),
        ).fetchone()
        completeness = (
            int(current["euro_complete"]) if current else 0,
            int(current["asian_complete"]) if current else 0,
            int(current["totals_complete"]) if current else 0,
        )
        captured_at = _nonempty(row["captured_at"])
        kickoff = target.execute(
            "SELECT kickoff_at FROM matches WHERE match_id=?", (row["match_key"],)
        ).fetchone()["kickoff_at"]
        is_prematch = int(_before(captured_at, _nonempty(kickoff)))
        quality = (
            "qualified"
            if completeness == (1, 1, 1) and is_prematch
            else "blocked"
        )
        version = target.execute(
            "SELECT COALESCE(MAX(snapshot_version),0)+1 FROM market_snapshots "
            "WHERE match_id=?",
            (row["match_key"],),
        ).fetchone()[0]
        snapshot_id = digest("legacy_snapshot", row["match_key"], snapshot_hash)
        target.execute(
            "INSERT INTO market_snapshots("
            "snapshot_id,match_id,capture_id,snapshot_version,snapshot_hash,"
            "captured_at,euro_complete,asian_complete,totals_complete,"
            "euro_final_home,euro_final_draw,euro_final_away,asian_final_line,"
            "asian_final_home_water,asian_final_away_water,totals_final_line,"
            "totals_final_over,totals_final_under,normalizer_version,is_prematch,"
            "quality_status,payload_json,created_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                snapshot_id,
                row["match_key"],
                capture_id,
                version,
                snapshot_hash,
                captured_at,
                *completeness,
                current["euro_final_home"] if current else None,
                current["euro_final_draw"] if current else None,
                current["euro_final_away"] if current else None,
                current["asian_final_line"] if current else None,
                current["asian_final_home_water"] if current else None,
                current["asian_final_away_water"] if current else None,
                current["totals_final_line"] if current else None,
                current["totals_final_over"] if current else None,
                current["totals_final_under"] if current else None,
                "shadow_v3_import",
                is_prematch,
                quality,
                row["payload_json"],
                utc_now(),
            ),
        )
        mapping[key] = snapshot_id
    return mapping


def _latest_snapshot_id(
    target: sqlite3.Connection, match_id: str
) -> Optional[str]:
    row = target.execute(
        "SELECT snapshot_id FROM market_snapshots WHERE match_id=? "
        "ORDER BY snapshot_version DESC LIMIT 1",
        (match_id,),
    ).fetchone()
    return str(row["snapshot_id"]) if row else None


def _qualified_snapshot_id(
    target: sqlite3.Connection,
    match_id: str,
    as_of_time: Optional[str],
) -> Optional[str]:
    if not as_of_time:
        return None
    rows = target.execute(
        "SELECT snapshot_id,captured_at FROM market_snapshots "
        "WHERE match_id=? AND quality_status='qualified' "
        "ORDER BY snapshot_version DESC",
        (match_id,),
    ).fetchall()
    for row in rows:
        captured_at = _nonempty(row["captured_at"])
        if captured_at == as_of_time or _before(captured_at, as_of_time):
            return str(row["snapshot_id"])
    return None


def _migrate_predictions(
    source: sqlite3.Connection,
    target: sqlite3.Connection,
    captures: dict[tuple[str, str], str],
    archive_entries: Optional[dict[str, Any]] = None,
) -> None:
    rows = source.execute(
        "SELECT source_name,source_key,version,match_key,prediction_hash,"
        "as_of_time,payload_json,imported_at FROM prediction_history "
        "ORDER BY match_key,source_name,source_key,version"
    ).fetchall()
    for row in rows:
        match_id = str(row["match_key"])
        source_name = str(row["source_name"])
        source_key = str(row["source_key"])
        payload = _load_json(row["payload_json"])
        if source_name == "prediction_archive":
            archived = (archive_entries or {}).get(source_key)
            if isinstance(archived, dict):
                payload = dict(archived)
        decision_payload_json = canonical_json(payload)
        _ensure_history_match(
            source,
            target,
            match_id=match_id,
            source_name=source_name,
            source_key=source_key,
            fallback_payload=payload,
        )
        capture_id = _ensure_history_capture(
            target,
            captures,
            source_name=source_name,
            source_key=source_key,
            match_id=match_id,
            payload_json=str(row["payload_json"]),
            captured_at=_nonempty(row["as_of_time"]),
        )
        as_of_time = _nonempty(row["as_of_time"])
        qualified_snapshot_id = _qualified_snapshot_id(
            target, match_id, as_of_time
        )
        snapshot_id = qualified_snapshot_id or _latest_snapshot_id(target, match_id)
        snapshot = (
            target.execute(
                "SELECT quality_status FROM market_snapshots WHERE snapshot_id=?",
                (snapshot_id,),
            ).fetchone()
            if snapshot_id
            else None
        )
        status = (
            "frozen_prematch"
            if qualified_snapshot_id
            else "audit_only"
        )
        policy_hash = _nonempty(payload.get("policy_hash")) or "legacy_unknown"
        input_hash = str(row["prediction_hash"])
        duplicate = target.execute(
            "SELECT prediction_id FROM prediction_versions "
            "WHERE match_id=? AND input_hash=? AND policy_hash=?",
            (match_id, input_hash, policy_hash),
        ).fetchone()
        if duplicate:
            continue
        version = target.execute(
            "SELECT COALESCE(MAX(version),0)+1 FROM prediction_versions "
            "WHERE match_id=?",
            (match_id,),
        ).fetchone()[0]
        probabilities = payload.get("probabilities")
        probabilities = probabilities if isinstance(probabilities, dict) else {}
        prediction_id = digest(
            "legacy_prediction", match_id, version, input_hash, policy_hash
        )
        target.execute(
            "INSERT INTO prediction_versions("
            "prediction_id,match_id,version,source_name,source_key,"
            "market_snapshot_id,as_of_time,"
            "generated_at,prediction,predicted_winner,confidence,"
            "probability_home,probability_draw,probability_away,model_version,"
            "policy_hash,input_hash,market_review_snapshot_json,"
            "decision_payload_json,storage_mode,status,frozen_at,created_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                prediction_id,
                match_id,
                version,
                source_name,
                source_key,
                snapshot_id,
                as_of_time,
                _nonempty(payload.get("generated_at")),
                _nonempty(payload.get("prediction")),
                _winner(payload.get("predicted_winner")),
                payload.get("confidence"),
                probabilities.get("home"),
                probabilities.get("draw"),
                probabilities.get("away"),
                _nonempty(payload.get("model_version")),
                policy_hash,
                input_hash,
                canonical_json(payload.get("market_review_snapshot") or {}),
                decision_payload_json,
                _nonempty(payload.get("storage_mode")),
                status,
                _nonempty(row["imported_at"]) or utc_now(),
                utc_now(),
            ),
        )
        if status != "frozen_prematch":
            reasons = []
            if not as_of_time:
                reasons.append("unknown_prediction_time")
            if not snapshot:
                reasons.append("missing_market_snapshot")
            elif snapshot["quality_status"] != "qualified":
                reasons.append("unqualified_market_snapshot")
            target.execute(
                "INSERT INTO blocked_prediction_audits("
                "audit_id,match_id,capture_id,snapshot_id,blocked_reason,"
                "payload_json,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    digest("legacy_blocked", row["source_name"], row["source_key"], row["version"]),
                    match_id,
                    capture_id,
                    snapshot_id,
                    ":".join(reasons) or "legacy_not_formally_qualified",
                    row["payload_json"],
                    utc_now(),
                ),
            )


def _migrate_results(
    source: sqlite3.Connection,
    target: sqlite3.Connection,
    captures: dict[tuple[str, str], str],
) -> None:
    rows = source.execute(
        "SELECT source_name,source_key,match_key,status,actual_score,"
        "actual_winner,result_synced_at FROM results "
        "WHERE actual_score IS NOT NULL AND actual_score<>'' "
        "ORDER BY match_key,"
        "CASE source_name WHEN 'result_sync_registry' THEN 0 "
        "WHEN 'prediction_archive' THEN 1 ELSE 2 END,source_key"
    ).fetchall()
    for row in rows:
        match_id = str(row["match_key"])
        home_score, away_score = _score_parts(row["actual_score"])
        payload = {
            "source_name": row["source_name"],
            "source_key": row["source_key"],
            "status": row["status"],
            "actual_score": row["actual_score"],
            "actual_winner": row["actual_winner"],
            "result_synced_at": row["result_synced_at"],
        }
        payload_json = canonical_json(payload)
        payload_hash = digest(payload_json)
        current = target.execute(
            "SELECT home_score,away_score,result_version,payload_hash "
            "FROM results WHERE match_id=?",
            (match_id,),
        ).fetchone()
        if current and current["payload_hash"] == payload_hash:
            continue
        if current and (current["home_score"], current["away_score"]) != (
            home_score,
            away_score,
        ):
            fingerprint = digest(
                "legacy_result_conflict", match_id, current["home_score"],
                current["away_score"], home_score, away_score
            )
            target.execute(
                "INSERT OR IGNORE INTO quality_events VALUES(?,?,?,?,?,?,?,?)",
                (
                    digest("quality", fingerprint),
                    "result_conflict",
                    "error",
                    "result",
                    match_id,
                    fingerprint,
                    payload_json,
                    utc_now(),
                ),
            )
            target.execute(
                "INSERT OR IGNORE INTO quarantine_records("
                "quarantine_id,entity_type,entity_id,reason,fingerprint,"
                "evidence_json,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    digest("quarantine", fingerprint),
                    "result",
                    match_id,
                    "result_conflict",
                    fingerprint,
                    payload_json,
                    utc_now(),
                ),
            )
            continue
        if current:
            continue
        version = 1
        evidence_capture_id = captures.get(
            (str(row["source_name"]), str(row["source_key"]))
        )
        target.execute(
            "INSERT INTO result_versions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                match_id,
                version,
                _nonempty(row["status"]) or "unknown",
                home_score,
                away_score,
                _winner(row["actual_winner"]),
                row["source_name"],
                None,
                _nonempty(row["result_synced_at"]),
                payload_hash,
                evidence_capture_id,
                payload_json,
                utc_now(),
            ),
        )
        target.execute(
            "INSERT INTO results VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                match_id,
                _nonempty(row["status"]) or "unknown",
                home_score,
                away_score,
                _winner(row["actual_winner"]),
                row["source_name"],
                None,
                _nonempty(row["result_synced_at"]),
                version,
                payload_hash,
                evidence_capture_id,
                utc_now(),
            ),
        )


def _migrate_issues(
    source: sqlite3.Connection, target: sqlite3.Connection
) -> None:
    rows = source.execute(
        "SELECT severity,issue_type,match_key,source_name,source_key,"
        "fingerprint,details_json FROM reconciliation_issues "
        "ORDER BY issue_id"
    ).fetchall()
    for row in rows:
        fingerprint = str(row["fingerprint"])
        entity_id = (
            _nonempty(row["match_key"])
            or ":".join(
                part
                for part in (
                    _nonempty(row["source_name"]),
                    _nonempty(row["source_key"]),
                )
                if part
            )
            or None
        )
        target.execute(
            "INSERT OR IGNORE INTO quality_events VALUES(?,?,?,?,?,?,?,?)",
            (
                digest("quality", fingerprint),
                row["issue_type"],
                row["severity"],
                "legacy_source_record",
                entity_id,
                fingerprint,
                row["details_json"],
                utc_now(),
            ),
        )
        target.execute(
            "INSERT OR IGNORE INTO quarantine_records("
            "quarantine_id,entity_type,entity_id,reason,fingerprint,"
            "evidence_json,created_at) VALUES(?,?,?,?,?,?,?)",
            (
                digest("quarantine", fingerprint),
                "legacy_source_record",
                entity_id,
                row["issue_type"],
                fingerprint,
                row["details_json"],
                utc_now(),
            ),
        )


def audit_candidate(
    store: SotStore, expected_source_records: Optional[int] = None
) -> dict[str, Any]:
    connection = store.read_connection()
    try:
        quick_check = connection.execute("PRAGMA quick_check").fetchone()[0]
        foreign_key_errors = len(connection.execute("PRAGMA foreign_key_check").fetchall())
        source_records = connection.execute(
            "SELECT COUNT(*) FROM legacy_source_records"
        ).fetchone()[0]
        frozen_mutability = connection.execute(
            "SELECT COUNT(*) FROM prediction_versions WHERE frozen<>1"
        ).fetchone()[0]
        machine_sot = connection.execute(
            "SELECT value FROM schema_metadata WHERE key='machine_sot'"
        ).fetchone()[0]
        return {
            "quick_check": quick_check,
            "foreign_key_errors": foreign_key_errors,
            "source_record_count": source_records,
            "source_count_check": (
                expected_source_records is None
                or source_records == expected_source_records
            ),
            "non_frozen_predictions": frozen_mutability,
            "machine_sot": machine_sot == "true",
        }
    finally:
        connection.close()


def _build_candidate(
    shadow_path: Path,
    candidate_path: Path,
    state: dict[str, Any],
    base_dir: Path,
) -> dict[str, Any]:
    store = SotStore(candidate_path)
    shadow = sqlite3.connect(
        shadow_path.resolve().as_uri() + "?mode=ro", uri=True
    )
    shadow.row_factory = sqlite3.Row
    run_id = f"sot-v5-{state['source_bundle_hash'][:16]}"
    archive_path = base_dir / ".okooo-scraper/runtime/prediction_archive.json"
    try:
        archive_entries = json.loads(archive_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        archive_entries = {}
    archive_entries = archive_entries if isinstance(archive_entries, dict) else {}
    expected_source_records = shadow.execute(
        "SELECT COUNT(*) FROM source_records"
    ).fetchone()[0]
    try:
        with store.transaction() as target:
            target.execute(
                "INSERT INTO migration_runs("
                "run_id,source_bundle_hash,status,started_at) VALUES(?,?,?,?)",
                (run_id, state["source_bundle_hash"], "running", utc_now()),
            )
            for row in shadow.execute("SELECT * FROM matches ORDER BY match_key"):
                _insert_match(target, row)
            captures = _migrate_sources(shadow, target, run_id)
            _migrate_market_snapshots(shadow, target, captures)
            _migrate_predictions(
                shadow, target, captures, archive_entries=archive_entries
            )
            _migrate_results(shadow, target, captures)
            _migrate_issues(shadow, target)
            summary = {
                "run_id": run_id,
                "schema_version": SCHEMA_VERSION,
                "migration_version": MIGRATION_VERSION,
                "source_bundle_hash": state["source_bundle_hash"],
                "shadow_run_id": state["shadow_run_id"],
                "database": store.summary(target),
                "expected_source_records": expected_source_records,
                "machine_sot_ready": False,
                "machine_sot": "json",
                "idempotent_reuse": False,
            }
            target.execute(
                "UPDATE migration_runs SET status='completed',finished_at=?,"
                "summary_json=? WHERE run_id=?",
                (utc_now(), canonical_json(summary), run_id),
            )
    finally:
        shadow.close()
    summary["audit"] = audit_candidate(store, expected_source_records)
    connection = store._connect()
    try:
        connection.execute(
            "UPDATE migration_runs SET summary_json=? WHERE run_id=?",
            (canonical_json(summary), run_id),
        )
        connection.commit()
    finally:
        connection.close()
    return summary


def migrate(
    base_dir: Path,
    db_path: Path,
    *,
    shadow_db_path: Optional[Path] = None,
    report_path: Optional[Path] = None,
) -> dict[str, Any]:
    base_dir = Path(base_dir).resolve()
    db_path = Path(db_path).resolve()
    shadow_db_path = Path(
        shadow_db_path
        or base_dir / ".okooo-scraper/runtime/prediction_shadow.sqlite3"
    ).resolve()
    ensure_current_shadow_store(base_dir, shadow_db_path)
    shadow = sqlite3.connect(
        shadow_db_path.resolve().as_uri() + "?mode=ro", uri=True
    )
    shadow.row_factory = sqlite3.Row
    try:
        state = _source_state(shadow)
    finally:
        shadow.close()
    existing = _existing_result(db_path, state["source_bundle_hash"])
    if existing:
        if report_path:
            Path(report_path).write_text(
                json.dumps(existing, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        return existing

    temporary = db_path.with_name(f".{db_path.name}.build-{os.getpid()}")
    for candidate in (
        temporary,
        Path(str(temporary) + "-wal"),
        Path(str(temporary) + "-shm"),
    ):
        candidate.unlink(missing_ok=True)
    try:
        result = _build_candidate(shadow_db_path, temporary, state, base_dir)
        checkpoint = sqlite3.connect(temporary)
        try:
            checkpoint.execute("PRAGMA wal_checkpoint(FULL)")
            checkpoint.execute("PRAGMA journal_mode=DELETE").fetchone()
            if checkpoint.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("candidate_sot_quick_check_failed")
        finally:
            checkpoint.close()
        if db_path.is_file():
            old = sqlite3.connect(db_path)
            try:
                old.execute("PRAGMA wal_checkpoint(FULL)")
                old.execute("PRAGMA journal_mode=DELETE").fetchone()
            finally:
                old.close()
        for suffix in ("-wal", "-shm"):
            Path(str(db_path) + suffix).unlink(missing_ok=True)
        os.replace(temporary, db_path)
        result["db_path"] = str(db_path)
        result["audit"] = audit_candidate(
            SotStore(db_path), result["expected_source_records"]
        )
        connection = sqlite3.connect(db_path)
        try:
            connection.execute(
                "UPDATE migration_runs SET summary_json=? WHERE run_id=?",
                (canonical_json(result), result["run_id"]),
            )
            connection.commit()
        finally:
            connection.close()
    finally:
        for candidate in (
            temporary,
            Path(str(temporary) + "-wal"),
            Path(str(temporary) + "-shm"),
        ):
            candidate.unlink(missing_ok=True)

    if report_path:
        report_path = Path(report_path).resolve()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        result["report_path"] = str(report_path)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-dir", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--db-path", type=Path)
    parser.add_argument("--shadow-db-path", type=Path)
    parser.add_argument("--report-path", type=Path)
    args = parser.parse_args()
    db_path = args.db_path or (
        args.base_dir / ".okooo-scraper/runtime/prediction_sot_candidate.sqlite3"
    )
    result = migrate(
        args.base_dir,
        db_path,
        shadow_db_path=args.shadow_db_path,
        report_path=args.report_path,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
