#!/usr/bin/env python3
"""Verify, cut over, roll back and export the SQLite prediction SoT."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.migrate_sot_candidate import migrate
from storage.archive import PredictionArchiveStore
from storage.sot_persistence import SotPersistenceFacade
from storage.sot_store import SCHEMA_VERSION, SotStore, canonical_json, digest, utc_now


NON_RESULT_FIELDS = (
    "match_id",
    "external_match_id",
    "teams_match_id",
    "league",
    "match_date",
    "home_team",
    "away_team",
    "prediction",
    "predicted_winner",
)
RESULT_FIELDS = ("actual_score", "actual_winner")


def _legacy_archive(base_dir: Path) -> dict[str, dict[str, Any]]:
    path = base_dir / ".okooo-scraper/runtime/prediction_archive.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"legacy_archive_unreadable:{path}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("legacy_archive_not_object")
    return payload


def _database_audit(path: Path) -> dict[str, Any]:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        quick_check = connection.execute("PRAGMA quick_check").fetchone()[0]
        foreign_keys = len(connection.execute("PRAGMA foreign_key_check").fetchall())
        schema_version_row = connection.execute(
            "SELECT value FROM schema_metadata WHERE key='schema_version'"
        ).fetchone()
        source_records = connection.execute(
            "SELECT COUNT(*) FROM legacy_source_records"
        ).fetchone()[0]
        source_snapshots = connection.execute(
            "SELECT COALESCE(SUM(record_count),0) FROM source_snapshots"
        ).fetchone()[0]
        result_conflicts = connection.execute(
            "SELECT COUNT(*) FROM quality_events "
            "WHERE event_type='legacy_result_conflict'"
        ).fetchone()[0]
        non_frozen = connection.execute(
            "SELECT COUNT(*) FROM prediction_versions WHERE frozen<>1"
        ).fetchone()[0]
        return {
            "quick_check": quick_check,
            "foreign_key_errors": foreign_keys,
            "schema_version": int(schema_version_row[0]) if schema_version_row else 0,
            "legacy_source_records": source_records,
            "source_snapshot_records": source_snapshots,
            "result_conflicts": result_conflicts,
            "non_frozen_predictions": non_frozen,
        }
    finally:
        connection.close()


def verify(base_dir: Path, database: Path) -> dict[str, Any]:
    database = database.resolve()
    legacy = _legacy_archive(base_dir)
    facade = SotPersistenceFacade(base_dir)
    projected = facade.build_archive_view(database)
    missing_keys = sorted(set(legacy) - set(projected))
    extra_keys = sorted(set(projected) - set(legacy))
    non_result_differences: list[dict[str, Any]] = []
    result_enrichments: list[dict[str, Any]] = []
    result_conflicts: list[dict[str, Any]] = []
    for key in sorted(set(legacy) & set(projected)):
        old = legacy[key] if isinstance(legacy[key], dict) else {}
        new = projected[key] if isinstance(projected[key], dict) else {}
        for field in NON_RESULT_FIELDS:
            before = old.get(field) or None
            after = new.get(field) or None
            if before != after:
                non_result_differences.append(
                    {"key": key, "field": field, "legacy": before, "sqlite": after}
                )
        for field in RESULT_FIELDS:
            before = old.get(field) or None
            after = new.get(field) or None
            if before == after:
                continue
            target = result_enrichments if before is None and after is not None else result_conflicts
            target.append(
                {"key": key, "field": field, "legacy": before, "sqlite": after}
            )
    database_audit = _database_audit(database)
    hard_gates = {
        "quick_check": database_audit["quick_check"] == "ok",
        "foreign_keys": database_audit["foreign_key_errors"] == 0,
        "schema_version": database_audit["schema_version"] == SCHEMA_VERSION,
        "source_count": (
            database_audit["legacy_source_records"]
            == database_audit["source_snapshot_records"]
        ),
        "frozen_predictions": database_audit["non_frozen_predictions"] == 0,
        "result_conflicts": (
            database_audit["result_conflicts"] == 0 and not result_conflicts
        ),
        "archive_keys": not missing_keys and not extra_keys,
        "archive_non_result_fields": not non_result_differences,
    }
    return {
        "database": str(database),
        "verified_at": utc_now(),
        "hard_gates": hard_gates,
        "passed": all(hard_gates.values()),
        "database_audit": database_audit,
        "archive_reconciliation": {
            "legacy_records": len(legacy),
            "sqlite_records": len(projected),
            "missing_keys": missing_keys,
            "extra_keys": extra_keys,
            "non_result_differences": non_result_differences[:100],
            "non_result_difference_count": len(non_result_differences),
            "verified_result_enrichments": result_enrichments[:100],
            "verified_result_enrichment_count": len(result_enrichments),
            "result_conflicts": result_conflicts[:100],
            "result_conflict_count": len(result_conflicts),
        },
    }


def _backup_database(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.cutover-{os.getpid()}")
    for path in (temporary, Path(str(temporary) + "-wal"), Path(str(temporary) + "-shm")):
        path.unlink(missing_ok=True)
    source_connection = sqlite3.connect(
        source.resolve().as_uri() + "?mode=ro", uri=True
    )
    target_connection = sqlite3.connect(temporary)
    try:
        source_connection.backup(target_connection)
        target_connection.commit()
        if target_connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("cutover_backup_quick_check_failed")
    finally:
        target_connection.close()
        source_connection.close()
    for suffix in ("-wal", "-shm"):
        Path(str(target) + suffix).unlink(missing_ok=True)
    os.replace(temporary, target)


def cutover(
    base_dir: Path,
    candidate: Path,
    target: Path,
    report_path: Path,
) -> dict[str, Any]:
    migration = migrate(
        base_dir,
        candidate,
        report_path=base_dir.parent / "prediction_sot_candidate_migration_20261111.json",
    )
    candidate_verification = verify(base_dir, candidate)
    if not candidate_verification["passed"]:
        raise RuntimeError("candidate_cutover_gates_failed")
    _backup_database(candidate, target)
    final_verification = verify(base_dir, target)
    if not final_verification["passed"]:
        raise RuntimeError("final_cutover_gates_failed")

    facade = SotPersistenceFacade(base_dir)
    facade.save_state(
        mode="dual_write",
        database=target.name,
        machine_sot=False,
        reason="verified_candidate_promoted_for_dual_write",
    )
    store = SotStore(target)
    store.set_metadata("machine_sot", "true")
    store.set_metadata("cutover_at", utc_now())
    store.set_metadata(
        "cutover_verification_hash", digest(canonical_json(final_verification))
    )
    facade.save_state(
        mode="sqlite_primary",
        database=target.name,
        machine_sot=True,
        reason="all_cutover_hard_gates_passed",
    )
    primary_count = len(PredictionArchiveStore(str(base_dir)).load())
    export = facade.export_archive()

    facade.save_state(
        mode="json_rollback",
        database=target.name,
        machine_sot=False,
        reason="automated_rollback_drill",
    )
    rollback_count = len(PredictionArchiveStore(str(base_dir)).load())
    if rollback_count != len(_legacy_archive(base_dir)):
        raise RuntimeError("rollback_drill_archive_count_mismatch")
    facade.save_state(
        mode="sqlite_primary",
        database=target.name,
        machine_sot=True,
        reason="rollback_drill_passed_recutover",
    )
    recutover_count = len(PredictionArchiveStore(str(base_dir)).load())
    if recutover_count != primary_count:
        raise RuntimeError("recutover_archive_count_mismatch")

    result = {
        "status": "sqlite_primary",
        "completed_at": utc_now(),
        "migration": migration,
        "candidate_verification": candidate_verification,
        "final_verification": final_verification,
        "primary_archive_records": primary_count,
        "rollback_archive_records": rollback_count,
        "recutover_archive_records": recutover_count,
        "rollback_drill_passed": True,
        "export": export,
        "state": facade.load_state().__dict__,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=("status", "verify", "cutover", "rollback", "export")
    )
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--report-path", type=Path)
    args = parser.parse_args()
    base_dir = args.base_dir.resolve()
    runtime = base_dir / ".okooo-scraper/runtime"
    candidate = args.database or runtime / "prediction_sot_candidate.sqlite3"
    target = runtime / "prediction_sot.sqlite3"
    facade = SotPersistenceFacade(base_dir)

    if args.action == "status":
        result = {
            "state": facade.load_state().__dict__,
            "candidate_exists": candidate.is_file(),
            "machine_database_exists": target.is_file(),
        }
    elif args.action == "verify":
        result = verify(base_dir, candidate)
    elif args.action == "cutover":
        result = cutover(
            base_dir,
            candidate,
            target,
            args.report_path
            or base_dir.parent / "prediction_database_sot_cutover_20261111.json",
        )
    elif args.action == "rollback":
        state = facade.load_state()
        result = facade.save_state(
            mode="json_rollback",
            database=state.database,
            machine_sot=False,
            reason="manual_rollback",
        ).__dict__
    else:
        result = facade.export_archive()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
