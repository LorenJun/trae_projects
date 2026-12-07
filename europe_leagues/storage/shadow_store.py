"""轻量预测影子库：只保存规范化摘要与源引用，不替代现有 JSON SoT。"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, Iterable, Optional


SCHEMA_VERSION = 3


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical_json(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


class ShadowStore:
    """SQLite 查询投影；所有事实仍可由 source_records 指回原始 JSON。"""

    def __init__(self, path: Path | str):
        self.path = Path(path)

    @contextmanager
    def transaction(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("PRAGMA foreign_keys=ON")
            self._create_schema(connection)
            connection.commit()
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def read_connection(self):
        connection = sqlite3.connect(
            self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def current_read_connection(self, base_dir: Path | str):
        """Open only after source hashes and projection schema are current."""
        from scripts.migrate_shadow_store import ensure_current_shadow_store

        ensure_current_shadow_store(Path(base_dir), self.path)
        return self.read_connection()

    @staticmethod
    def _create_schema(connection: sqlite3.Connection) -> None:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS schema_metadata(
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS migration_runs(
                run_id TEXT PRIMARY KEY,
                source_bundle_hash TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                summary_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS source_snapshots(
                source_name TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                source_path TEXT NOT NULL,
                byte_size INTEGER NOT NULL,
                record_count INTEGER NOT NULL,
                imported_at TEXT NOT NULL,
                run_id TEXT NOT NULL REFERENCES migration_runs(run_id),
                PRIMARY KEY(source_name, payload_hash)
            );
            CREATE TABLE IF NOT EXISTS projection_state(
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                source_bundle_hash TEXT NOT NULL,
                source_hashes_json TEXT NOT NULL,
                alias_map_hash TEXT NOT NULL,
                projection_version INTEGER NOT NULL,
                refreshed_at TEXT NOT NULL,
                run_id TEXT NOT NULL REFERENCES migration_runs(run_id)
            );
            CREATE TABLE IF NOT EXISTS matches(
                match_key TEXT PRIMARY KEY,
                teams_match_id TEXT,
                external_match_id TEXT,
                league_code TEXT,
                match_date TEXT,
                match_time TEXT,
                home_team TEXT,
                away_team TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_matches_teams_id
                ON matches(teams_match_id) WHERE teams_match_id IS NOT NULL AND teams_match_id <> '';
            CREATE INDEX IF NOT EXISTS idx_matches_external_id ON matches(external_match_id);
            CREATE INDEX IF NOT EXISTS idx_matches_fixture
                ON matches(league_code,match_date,home_team,away_team);
            CREATE TABLE IF NOT EXISTS source_records(
                source_name TEXT NOT NULL,
                source_key TEXT NOT NULL,
                source_record_hash TEXT NOT NULL,
                source_payload_hash TEXT NOT NULL,
                match_key TEXT NOT NULL REFERENCES matches(match_key),
                run_id TEXT NOT NULL REFERENCES migration_runs(run_id),
                PRIMARY KEY(source_name, source_key)
            );
            CREATE INDEX IF NOT EXISTS idx_source_records_match ON source_records(match_key);
            CREATE TABLE IF NOT EXISTS predictions(
                source_name TEXT NOT NULL,
                source_key TEXT NOT NULL,
                match_key TEXT NOT NULL REFERENCES matches(match_key),
                prediction TEXT,
                predicted_winner TEXT,
                confidence REAL,
                probability_home REAL,
                probability_draw REAL,
                probability_away REAL,
                as_of_time TEXT,
                archived_at TEXT,
                saved_at TEXT,
                reanalysis_generated_at TEXT,
                storage_mode TEXT,
                model_version TEXT,
                policy_hash TEXT,
                version INTEGER NOT NULL DEFAULT 1,
                frozen INTEGER NOT NULL DEFAULT 1,
                prediction_hash TEXT,
                PRIMARY KEY(source_name, source_key),
                FOREIGN KEY(source_name,source_key)
                    REFERENCES source_records(source_name,source_key)
            );
            CREATE TABLE IF NOT EXISTS prediction_scores(
                source_name TEXT NOT NULL,
                source_key TEXT NOT NULL,
                rank INTEGER NOT NULL,
                score TEXT NOT NULL,
                probability REAL,
                PRIMARY KEY(source_name,source_key,rank),
                FOREIGN KEY(source_name,source_key)
                    REFERENCES predictions(source_name,source_key)
            );
            CREATE TABLE IF NOT EXISTS prediction_history(
                source_name TEXT NOT NULL,
                source_key TEXT NOT NULL,
                version INTEGER NOT NULL,
                match_key TEXT NOT NULL,
                prediction_hash TEXT NOT NULL,
                frozen INTEGER NOT NULL DEFAULT 1,
                as_of_time TEXT,
                payload_json TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                run_id TEXT NOT NULL,
                PRIMARY KEY(source_name,source_key,version),
                UNIQUE(source_name,source_key,prediction_hash)
            );
            CREATE TABLE IF NOT EXISTS market_snapshots(
                source_name TEXT NOT NULL,
                source_key TEXT NOT NULL,
                match_key TEXT NOT NULL REFERENCES matches(match_key),
                snapshot_hash TEXT NOT NULL,
                market_available INTEGER NOT NULL,
                euro_complete INTEGER NOT NULL,
                asian_complete INTEGER NOT NULL,
                totals_complete INTEGER NOT NULL,
                euro_initial_home REAL,
                euro_initial_draw REAL,
                euro_initial_away REAL,
                euro_final_home REAL,
                euro_final_draw REAL,
                euro_final_away REAL,
                asian_initial_line REAL,
                asian_final_line REAL,
                asian_initial_home_water REAL,
                asian_initial_away_water REAL,
                asian_final_home_water REAL,
                asian_final_away_water REAL,
                totals_initial_line REAL,
                totals_final_line REAL,
                totals_initial_over REAL,
                totals_initial_under REAL,
                totals_final_over REAL,
                totals_final_under REAL,
                PRIMARY KEY(source_name,source_key),
                FOREIGN KEY(source_name,source_key)
                    REFERENCES source_records(source_name,source_key)
            );
            CREATE TABLE IF NOT EXISTS market_snapshot_history(
                source_name TEXT NOT NULL,
                source_key TEXT NOT NULL,
                snapshot_version INTEGER NOT NULL,
                match_key TEXT NOT NULL,
                snapshot_hash TEXT NOT NULL,
                captured_at TEXT,
                payload_json TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                run_id TEXT NOT NULL,
                PRIMARY KEY(source_name,source_key,snapshot_version),
                UNIQUE(source_name,source_key,snapshot_hash)
            );
            CREATE TABLE IF NOT EXISTS results(
                source_name TEXT NOT NULL,
                source_key TEXT NOT NULL,
                match_key TEXT NOT NULL REFERENCES matches(match_key),
                status TEXT,
                actual_score TEXT,
                actual_winner TEXT,
                result_synced_at TEXT,
                PRIMARY KEY(source_name,source_key),
                FOREIGN KEY(source_name,source_key)
                    REFERENCES source_records(source_name,source_key)
            );
            CREATE TABLE IF NOT EXISTS reconciliation_issues(
                issue_id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL REFERENCES migration_runs(run_id),
                severity TEXT NOT NULL,
                issue_type TEXT NOT NULL,
                match_key TEXT,
                source_name TEXT,
                source_key TEXT,
                fingerprint TEXT NOT NULL,
                details_json TEXT NOT NULL,
                UNIQUE(run_id,fingerprint)
            );
            """
        )
        ShadowStore._ensure_column(
            connection, "predictions", "version", "INTEGER NOT NULL DEFAULT 1"
        )
        ShadowStore._ensure_column(
            connection, "predictions", "frozen", "INTEGER NOT NULL DEFAULT 1"
        )
        ShadowStore._ensure_column(
            connection, "predictions", "prediction_hash", "TEXT"
        )
        connection.execute(
            "INSERT INTO schema_metadata(key,value) VALUES('schema_version',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(SCHEMA_VERSION),),
        )

    @staticmethod
    def _ensure_column(
        connection: sqlite3.Connection, table: str, column: str, definition: str
    ) -> None:
        columns = {
            row[1] for row in connection.execute(f"PRAGMA table_info({table})")
        }
        if column not in columns:
            connection.execute(
                f"ALTER TABLE {table} ADD COLUMN {column} {definition}"
            )

    @staticmethod
    def existing_run(
        connection: sqlite3.Connection, source_bundle_hash: str
    ) -> Optional[Dict[str, Any]]:
        row = connection.execute(
            "SELECT run_id,status,summary_json FROM migration_runs "
            "WHERE source_bundle_hash=?",
            (source_bundle_hash,),
        ).fetchone()
        if not row:
            return None
        return {
            "run_id": row["run_id"],
            "status": row["status"],
            "summary": json.loads(row["summary_json"]),
        }

    @staticmethod
    def start_run(
        connection: sqlite3.Connection, run_id: str, source_bundle_hash: str
    ) -> None:
        connection.execute(
            "INSERT INTO migration_runs(run_id,source_bundle_hash,status,started_at) "
            "VALUES(?,?,?,?)",
            (run_id, source_bundle_hash, "running", utc_now()),
        )

    @staticmethod
    def finish_run(
        connection: sqlite3.Connection, run_id: str, summary: Dict[str, Any]
    ) -> None:
        connection.execute(
            "UPDATE migration_runs SET status='completed',finished_at=?,summary_json=? "
            "WHERE run_id=?",
            (utc_now(), canonical_json(summary), run_id),
        )

    @staticmethod
    def register_source(
        connection: sqlite3.Connection,
        *,
        source_name: str,
        payload_hash: str,
        source_path: str,
        byte_size: int,
        record_count: int,
        run_id: str,
    ) -> None:
        connection.execute(
            "INSERT OR IGNORE INTO source_snapshots VALUES(?,?,?,?,?,?,?)",
            (
                source_name,
                payload_hash,
                source_path,
                byte_size,
                record_count,
                utc_now(),
                run_id,
            ),
        )

    @staticmethod
    def upsert_match(
        connection: sqlite3.Connection,
        match_key: str,
        identity: Dict[str, Any],
    ) -> Dict[str, tuple[str, str]]:
        fields = (
            "teams_match_id",
            "external_match_id",
            "league_code",
            "match_date",
            "match_time",
            "home_team",
            "away_team",
        )
        normalized = {field: str(identity.get(field) or "").strip() for field in fields}
        row = connection.execute(
            "SELECT * FROM matches WHERE match_key=?", (match_key,)
        ).fetchone()
        now = utc_now()
        if not row:
            connection.execute(
                "INSERT INTO matches VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    match_key,
                    *(normalized[field] or None for field in fields),
                    now,
                    now,
                ),
            )
            return {}

        conflicts: Dict[str, tuple[str, str]] = {}
        updates: Dict[str, str] = {}
        for field in fields:
            old, new = str(row[field] or "").strip(), normalized[field]
            if old and new and old != new:
                conflicts[field] = (old, new)
            elif not old and new:
                updates[field] = new
        if updates:
            assignments = ",".join(f"{field}=?" for field in updates)
            connection.execute(
                f"UPDATE matches SET {assignments},updated_at=? WHERE match_key=?",
                (*updates.values(), now, match_key),
            )
        return conflicts

    @staticmethod
    def replace_row(
        connection: sqlite3.Connection,
        table: str,
        values: Dict[str, Any],
        columns: Iterable[str],
    ) -> None:
        ordered = list(columns)
        placeholders = ",".join("?" for _ in ordered)
        connection.execute(
            f"INSERT OR REPLACE INTO {table}({','.join(ordered)}) VALUES({placeholders})",
            tuple(values.get(column) for column in ordered),
        )

    def summary(self, connection: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
        owned = connection is None
        if owned:
            connection = self.read_connection()
        assert connection is not None
        try:
            tables = (
                "matches",
                "source_records",
                "predictions",
                "prediction_history",
                "prediction_scores",
                "market_snapshots",
                "market_snapshot_history",
                "results",
                "reconciliation_issues",
            )
            counts = {
                table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in tables
            }
            counts["sources"] = {
                row[0]: row[1]
                for row in connection.execute(
                    "SELECT source_name,COUNT(*) FROM source_records GROUP BY source_name"
                )
            }
            counts["completed_results"] = connection.execute(
                "SELECT COUNT(*) FROM results WHERE status='completed'"
            ).fetchone()[0]
            counts["results_with_score"] = connection.execute(
                "SELECT COUNT(*) FROM results WHERE actual_score IS NOT NULL "
                "AND actual_score<>''"
            ).fetchone()[0]
            counts["predictions_with_as_of_time"] = connection.execute(
                "SELECT COUNT(*) FROM predictions WHERE as_of_time IS NOT NULL "
                "AND as_of_time<>''"
            ).fetchone()[0]
            counts["three_market_complete"] = connection.execute(
                "SELECT COUNT(*) FROM market_snapshots "
                "WHERE euro_complete=1 AND asian_complete=1 AND totals_complete=1"
            ).fetchone()[0]
            counts["quarantined_results"] = connection.execute(
                "SELECT COUNT(*) FROM results WHERE status='quarantined'"
            ).fetchone()[0]
            return counts
        finally:
            if owned:
                connection.close()
