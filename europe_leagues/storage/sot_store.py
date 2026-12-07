"""SQLite machine SoT: append-only evidence, frozen decisions and revisions."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator, Mapping, Optional


SCHEMA_VERSION = 6


def prediction_time_error(captured_at, as_of_time, kickoff_at, generated_at=None):
    """Validate evidence clocks without inventing missing capture timestamps."""
    from datetime import timedelta

    def parse(value):
        text = str(value or "").strip()
        if "T" not in text and " " not in text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(
                tzinfo=timezone(timedelta(hours=8))
            )
        except ValueError:
            return None

    captured, decision, kickoff = map(parse, (captured_at, as_of_time, kickoff_at))
    if not all((captured, decision, kickoff)):
        return "missing_or_invalid_prediction_time"
    if not captured <= decision < kickoff:
        return "invalid_prediction_time_order"
    if generated_at is not None:
        generated = parse(generated_at)
        if not generated or not captured <= generated < kickoff:
            return "invalid_generated_time_order"
    return ""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def digest(*parts: Any) -> str:
    payload = "\x1f".join(
        part if isinstance(part, str) else canonical_json(part) for part in parts
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class SotConflictError(RuntimeError):
    """Raised when an append-only or optimistic-lock contract is violated."""


class SotStore:
    """Candidate machine SoT with append-only evidence and frozen decisions."""

    def __init__(self, path: Path | str):
        self.path = Path(path)

    def _connect(self, *, readonly: bool = False) -> sqlite3.Connection:
        if readonly:
            connection = sqlite3.connect(
                self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30
            )
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        if not readonly:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=FULL")
        return connection

    def initialize(self) -> None:
        connection = self._connect()
        try:
            self._create_schema(connection)
            connection.commit()
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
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

    def read_connection(self) -> sqlite3.Connection:
        return self._connect(readonly=True)

    def metadata(self, key: str, default: Optional[str] = None) -> Optional[str]:
        if not self.path.is_file():
            return default
        connection = self.read_connection()
        try:
            row = connection.execute(
                "SELECT value FROM schema_metadata WHERE key=?", (key,)
            ).fetchone()
            return str(row["value"]) if row else default
        finally:
            connection.close()

    def set_metadata(self, key: str, value: Any) -> None:
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO schema_metadata(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )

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
                status TEXT NOT NULL CHECK(status IN ('running','completed','failed')),
                started_at TEXT NOT NULL,
                finished_at TEXT,
                summary_json TEXT NOT NULL DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS source_snapshots(
                source_name TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                source_path TEXT NOT NULL,
                byte_size INTEGER NOT NULL CHECK(byte_size >= 0),
                record_count INTEGER NOT NULL CHECK(record_count >= 0),
                imported_at TEXT NOT NULL,
                run_id TEXT NOT NULL REFERENCES migration_runs(run_id),
                PRIMARY KEY(source_name,payload_hash)
            );

            CREATE TABLE IF NOT EXISTS matches(
                match_id TEXT PRIMARY KEY,
                external_match_id TEXT,
                teams_match_id TEXT,
                league_code TEXT,
                season TEXT,
                match_date TEXT,
                kickoff_at TEXT,
                home_team TEXT,
                away_team TEXT,
                identity_status TEXT NOT NULL DEFAULT 'unverified'
                    CHECK(identity_status IN ('verified','partial','conflict','unverified')),
                identity_version INTEGER NOT NULL DEFAULT 1 CHECK(identity_version >= 1),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_sot_match_external
                ON matches(external_match_id)
                WHERE external_match_id IS NOT NULL AND external_match_id <> '';
            CREATE UNIQUE INDEX IF NOT EXISTS idx_sot_match_teams
                ON matches(teams_match_id)
                WHERE teams_match_id IS NOT NULL AND teams_match_id <> '';
            CREATE INDEX IF NOT EXISTS idx_sot_match_fixture
                ON matches(league_code,match_date,home_team,away_team);

            CREATE TABLE IF NOT EXISTS raw_captures(
                capture_id TEXT PRIMARY KEY,
                source_name TEXT NOT NULL,
                source_endpoint TEXT,
                match_id TEXT REFERENCES matches(match_id),
                external_match_id TEXT,
                captured_at TEXT,
                source_quoted_at TEXT,
                received_at TEXT NOT NULL,
                request_fingerprint TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                http_status INTEGER,
                capture_status TEXT NOT NULL,
                parser_version TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(source_name,request_fingerprint,payload_hash)
            );
            CREATE INDEX IF NOT EXISTS idx_sot_capture_match
                ON raw_captures(match_id,captured_at);

            CREATE TABLE IF NOT EXISTS legacy_source_records(
                source_name TEXT NOT NULL,
                source_key TEXT NOT NULL,
                source_record_hash TEXT NOT NULL,
                source_payload_hash TEXT NOT NULL,
                match_id TEXT NOT NULL REFERENCES matches(match_id),
                capture_id TEXT NOT NULL REFERENCES raw_captures(capture_id),
                run_id TEXT NOT NULL REFERENCES migration_runs(run_id),
                PRIMARY KEY(source_name,source_key)
            );

            CREATE TABLE IF NOT EXISTS market_snapshots(
                snapshot_id TEXT PRIMARY KEY,
                match_id TEXT NOT NULL REFERENCES matches(match_id),
                capture_id TEXT NOT NULL REFERENCES raw_captures(capture_id),
                snapshot_version INTEGER NOT NULL CHECK(snapshot_version >= 1),
                snapshot_hash TEXT NOT NULL,
                captured_at TEXT,
                source_quoted_at TEXT,
                euro_complete INTEGER NOT NULL CHECK(euro_complete IN (0,1)),
                asian_complete INTEGER NOT NULL CHECK(asian_complete IN (0,1)),
                totals_complete INTEGER NOT NULL CHECK(totals_complete IN (0,1)),
                euro_final_home REAL,
                euro_final_draw REAL,
                euro_final_away REAL,
                asian_final_line REAL,
                asian_final_home_water REAL,
                asian_final_away_water REAL,
                totals_final_line REAL,
                totals_final_over REAL,
                totals_final_under REAL,
                normalizer_version TEXT NOT NULL,
                is_prematch INTEGER NOT NULL CHECK(is_prematch IN (0,1)),
                quality_status TEXT NOT NULL
                    CHECK(quality_status IN ('qualified','blocked','unknown')),
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(match_id,snapshot_hash),
                UNIQUE(match_id,snapshot_version)
            );
            CREATE INDEX IF NOT EXISTS idx_sot_market_match_time
                ON market_snapshots(match_id,captured_at);

            CREATE TABLE IF NOT EXISTS prediction_versions(
                prediction_id TEXT PRIMARY KEY,
                match_id TEXT NOT NULL REFERENCES matches(match_id),
                version INTEGER NOT NULL CHECK(version >= 1),
                source_name TEXT NOT NULL DEFAULT 'runtime',
                source_key TEXT,
                market_snapshot_id TEXT REFERENCES market_snapshots(snapshot_id),
                as_of_time TEXT,
                generated_at TEXT,
                prediction TEXT,
                predicted_winner TEXT,
                confidence REAL,
                probability_home REAL CHECK(probability_home IS NULL OR
                    (probability_home >= 0 AND probability_home <= 1)),
                probability_draw REAL CHECK(probability_draw IS NULL OR
                    (probability_draw >= 0 AND probability_draw <= 1)),
                probability_away REAL CHECK(probability_away IS NULL OR
                    (probability_away >= 0 AND probability_away <= 1)),
                model_version TEXT,
                policy_hash TEXT,
                input_hash TEXT NOT NULL,
                market_review_snapshot_json TEXT NOT NULL DEFAULT '{}',
                decision_payload_json TEXT NOT NULL,
                storage_mode TEXT,
                status TEXT NOT NULL
                    CHECK(status IN ('candidate','frozen_prematch','audit_only')),
                frozen INTEGER NOT NULL DEFAULT 1 CHECK(frozen=1),
                frozen_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(match_id,version),
                UNIQUE(match_id,input_hash,policy_hash)
            );
            CREATE INDEX IF NOT EXISTS idx_sot_prediction_cutoff
                ON prediction_versions(match_id,as_of_time,status);

            CREATE TABLE IF NOT EXISTS blocked_prediction_audits(
                audit_id TEXT PRIMARY KEY,
                match_id TEXT REFERENCES matches(match_id),
                capture_id TEXT REFERENCES raw_captures(capture_id),
                snapshot_id TEXT REFERENCES market_snapshots(snapshot_id),
                blocked_reason TEXT NOT NULL,
                missing_markets_json TEXT NOT NULL DEFAULT '[]',
                model_version TEXT,
                policy_hash TEXT,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS results(
                match_id TEXT PRIMARY KEY REFERENCES matches(match_id),
                status TEXT NOT NULL,
                home_score INTEGER,
                away_score INTEGER,
                winner TEXT,
                source_name TEXT,
                source_quoted_at TEXT,
                synced_at TEXT,
                result_version INTEGER NOT NULL CHECK(result_version >= 1),
                payload_hash TEXT NOT NULL,
                evidence_capture_id TEXT REFERENCES raw_captures(capture_id),
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS result_versions(
                match_id TEXT NOT NULL REFERENCES matches(match_id),
                result_version INTEGER NOT NULL CHECK(result_version >= 1),
                status TEXT NOT NULL,
                home_score INTEGER,
                away_score INTEGER,
                winner TEXT,
                source_name TEXT,
                source_quoted_at TEXT,
                synced_at TEXT,
                payload_hash TEXT NOT NULL,
                evidence_capture_id TEXT REFERENCES raw_captures(capture_id),
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(match_id,result_version),
                UNIQUE(match_id,payload_hash)
            );

            CREATE TABLE IF NOT EXISTS quality_events(
                event_id TEXT PRIMARY KEY,
                event_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT,
                fingerprint TEXT NOT NULL UNIQUE,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS quarantine_records(
                quarantine_id TEXT PRIMARY KEY,
                entity_type TEXT NOT NULL,
                entity_id TEXT,
                reason TEXT NOT NULL,
                fingerprint TEXT NOT NULL UNIQUE,
                evidence_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK(status IN ('open','resolved','accepted_missing')),
                resolution_json TEXT,
                created_at TEXT NOT NULL,
                resolved_at TEXT
            );

            CREATE TABLE IF NOT EXISTS outbox_events(
                event_id TEXT PRIMARY KEY,
                aggregate_type TEXT NOT NULL,
                aggregate_id TEXT NOT NULL,
                aggregate_version INTEGER NOT NULL CHECK(aggregate_version >= 1),
                event_type TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending','processing','done','retry','dead_letter')),
                attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(attempt_count >= 0),
                next_attempt_at TEXT,
                created_at TEXT NOT NULL,
                processed_at TEXT,
                last_error TEXT,
                UNIQUE(event_type,aggregate_id,aggregate_version)
            );
            CREATE INDEX IF NOT EXISTS idx_sot_outbox_pending
                ON outbox_events(status,next_attempt_at,created_at);

            CREATE TABLE IF NOT EXISTS export_manifests(
                export_id TEXT PRIMARY KEY,
                export_type TEXT NOT NULL,
                database_watermark TEXT NOT NULL,
                output_path TEXT NOT NULL,
                output_hash TEXT NOT NULL,
                record_count INTEGER NOT NULL CHECK(record_count >= 0),
                status TEXT NOT NULL,
                generated_at TEXT NOT NULL,
                UNIQUE(export_type,database_watermark,output_path)
            );

            CREATE TABLE IF NOT EXISTS archive_metadata_revisions(
                prediction_id TEXT NOT NULL REFERENCES prediction_versions(prediction_id),
                revision INTEGER NOT NULL CHECK(revision >= 1),
                patch_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(prediction_id,revision)
            );
            CREATE TRIGGER IF NOT EXISTS trg_archive_metadata_update
            BEFORE UPDATE ON archive_metadata_revisions
            BEGIN
                SELECT RAISE(ABORT,'archive_metadata_update_forbidden');
            END;
            CREATE TRIGGER IF NOT EXISTS trg_archive_metadata_delete
            BEFORE DELETE ON archive_metadata_revisions
            BEGIN
                SELECT RAISE(ABORT,'archive_metadata_delete_forbidden');
            END;

            CREATE TRIGGER IF NOT EXISTS trg_prediction_frozen_update
            BEFORE UPDATE ON prediction_versions
            BEGIN
                SELECT RAISE(ABORT,'frozen_prediction_update_forbidden');
            END;

            CREATE TRIGGER IF NOT EXISTS trg_prediction_frozen_delete
            BEFORE DELETE ON prediction_versions
            BEGIN
                SELECT RAISE(ABORT,'frozen_prediction_delete_forbidden');
            END;

            CREATE TRIGGER IF NOT EXISTS trg_market_snapshot_update
            BEFORE UPDATE ON market_snapshots
            BEGIN
                SELECT RAISE(ABORT,'market_snapshot_update_forbidden');
            END;

            CREATE TRIGGER IF NOT EXISTS trg_market_snapshot_delete
            BEFORE DELETE ON market_snapshots
            BEGIN
                SELECT RAISE(ABORT,'market_snapshot_delete_forbidden');
            END;

            CREATE TRIGGER IF NOT EXISTS trg_raw_capture_update
            BEFORE UPDATE ON raw_captures
            BEGIN
                SELECT RAISE(ABORT,'raw_capture_update_forbidden');
            END;

            CREATE TRIGGER IF NOT EXISTS trg_raw_capture_delete
            BEFORE DELETE ON raw_captures
            BEGIN
                SELECT RAISE(ABORT,'raw_capture_delete_forbidden');
            END;
            """
        )
        prediction_columns = {
            str(row["name"])
            for row in connection.execute("PRAGMA table_info(prediction_versions)")
        }
        if "source_name" not in prediction_columns:
            connection.execute(
                "ALTER TABLE prediction_versions "
                "ADD COLUMN source_name TEXT NOT NULL DEFAULT 'legacy_unknown'"
            )
        if "source_key" not in prediction_columns:
            connection.execute(
                "ALTER TABLE prediction_versions ADD COLUMN source_key TEXT"
            )
        connection.execute(
            "INSERT INTO schema_metadata(key,value) VALUES('schema_version',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(SCHEMA_VERSION),),
        )
        connection.execute(
            "INSERT INTO schema_metadata(key,value) VALUES('machine_sot','false') "
            "ON CONFLICT(key) DO NOTHING"
        )

    @staticmethod
    def enqueue(
        connection: sqlite3.Connection,
        *,
        aggregate_type: str,
        aggregate_id: str,
        aggregate_version: int,
        event_type: str,
        payload: Mapping[str, Any],
    ) -> str:
        payload_json = canonical_json(dict(payload))
        event_id = digest(event_type, aggregate_id, aggregate_version)
        connection.execute(
            "INSERT OR IGNORE INTO outbox_events("
            "event_id,aggregate_type,aggregate_id,aggregate_version,event_type,"
            "payload_json,payload_hash,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                event_id,
                aggregate_type,
                aggregate_id,
                aggregate_version,
                event_type,
                payload_json,
                digest(payload_json),
                utc_now(),
            ),
        )
        return event_id

    def upsert_match(
        self,
        *,
        match_id: str,
        external_match_id: Optional[str] = None,
        teams_match_id: Optional[str] = None,
        league_code: Optional[str] = None,
        season: Optional[str] = None,
        match_date: Optional[str] = None,
        kickoff_at: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        identity_status: str = "unverified",
    ) -> str:
        match_id = str(match_id or "").strip()
        if not match_id:
            raise ValueError("match_id_required")
        if identity_status not in {"verified", "partial", "conflict", "unverified"}:
            raise ValueError(f"invalid_identity_status:{identity_status}")
        now = utc_now()
        with self.transaction() as connection:
            existing = connection.execute(
                "SELECT * FROM matches WHERE match_id=?", (match_id,)
            ).fetchone()
            if existing:
                immutable_pairs = (
                    ("external_match_id", external_match_id),
                    ("teams_match_id", teams_match_id),
                    ("home_team", home_team),
                    ("away_team", away_team),
                    ("match_date", match_date),
                )
                conflicts = [
                    key
                    for key, incoming in immutable_pairs
                    if incoming not in (None, "")
                    and existing[key] not in (None, "")
                    and str(existing[key]) != str(incoming)
                ]
                if conflicts:
                    raise SotConflictError(
                        "match_identity_conflict:" + ",".join(conflicts)
                    )
                next_values = {
                    "external_match_id": external_match_id or existing["external_match_id"],
                    "teams_match_id": teams_match_id or existing["teams_match_id"],
                    "league_code": league_code or existing["league_code"],
                    "season": season or existing["season"],
                    "match_date": match_date or existing["match_date"],
                    "kickoff_at": kickoff_at or existing["kickoff_at"],
                    "home_team": home_team or existing["home_team"],
                    "away_team": away_team or existing["away_team"],
                }
                status = (
                    "verified"
                    if next_values["external_match_id"]
                    and next_values["teams_match_id"]
                    else identity_status
                    if identity_status != "unverified"
                    else str(existing["identity_status"])
                )
                connection.execute(
                    "UPDATE matches SET external_match_id=?,teams_match_id=?,"
                    "league_code=?,season=?,match_date=?,kickoff_at=?,home_team=?,"
                    "away_team=?,identity_status=?,identity_version=identity_version+1,"
                    "updated_at=? WHERE match_id=?",
                    (
                        next_values["external_match_id"],
                        next_values["teams_match_id"],
                        next_values["league_code"],
                        next_values["season"],
                        next_values["match_date"],
                        next_values["kickoff_at"],
                        next_values["home_team"],
                        next_values["away_team"],
                        status,
                        now,
                        match_id,
                    ),
                )
                return match_id
            connection.execute(
                "INSERT INTO matches("
                "match_id,external_match_id,teams_match_id,league_code,season,"
                "match_date,kickoff_at,home_team,away_team,identity_status,"
                "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    match_id,
                    external_match_id,
                    teams_match_id,
                    league_code,
                    season,
                    match_date,
                    kickoff_at,
                    home_team,
                    away_team,
                    identity_status,
                    now,
                    now,
                ),
            )
        return match_id

    def record_blocked_prediction(
        self,
        *,
        match_id: Optional[str],
        blocked_reason: str,
        payload: Mapping[str, Any],
        missing_markets: Optional[list[str]] = None,
        capture_id: Optional[str] = None,
        snapshot_id: Optional[str] = None,
        model_version: Optional[str] = None,
        policy_hash: Optional[str] = None,
    ) -> str:
        payload_json = canonical_json(dict(payload))
        audit_id = digest(
            "blocked_prediction",
            match_id or "",
            blocked_reason,
            missing_markets or [],
            payload_json,
        )
        with self.transaction() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO blocked_prediction_audits("
                "audit_id,match_id,capture_id,snapshot_id,blocked_reason,"
                "missing_markets_json,model_version,policy_hash,payload_json,"
                "created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    audit_id,
                    match_id,
                    capture_id,
                    snapshot_id,
                    blocked_reason,
                    canonical_json(missing_markets or []),
                    model_version,
                    policy_hash,
                    payload_json,
                    utc_now(),
                ),
            )
            fingerprint = digest("blocked_prediction_quality", audit_id)
            connection.execute(
                "INSERT OR IGNORE INTO quality_events("
                "event_id,event_type,severity,entity_type,entity_id,fingerprint,"
                "details_json,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (
                    digest("quality_event", fingerprint),
                    "prediction_blocked",
                    "error",
                    "prediction",
                    match_id,
                    fingerprint,
                    canonical_json(
                        {
                            "blocked_reason": blocked_reason,
                            "missing_markets": missing_markets or [],
                            "audit_id": audit_id,
                        }
                    ),
                    utc_now(),
                ),
            )
        return audit_id

    def current_result_version(self, match_id: str) -> int:
        if not self.path.is_file():
            return 0
        connection = self.read_connection()
        try:
            row = connection.execute(
                "SELECT result_version FROM results WHERE match_id=?", (match_id,)
            ).fetchone()
            return int(row["result_version"]) if row else 0
        finally:
            connection.close()

    def pending_outbox(self, limit: int = 100) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        connection = self.read_connection()
        try:
            rows = connection.execute(
                "SELECT * FROM outbox_events "
                "WHERE status IN ('pending','retry') "
                "AND (next_attempt_at IS NULL OR next_attempt_at<=?) "
                "ORDER BY created_at,event_id LIMIT ?",
                (utc_now(), max(1, int(limit))),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            connection.close()

    def recover_result_derivative_events(self) -> None:
        """One-time migration of already committed facts without rewriting results."""
        if self.metadata("result_derivatives_backfilled_v1") == "true":
            return
        with self.transaction() as connection:
            if connection.execute(
                "SELECT value FROM schema_metadata WHERE key='result_derivatives_backfilled_v1'"
            ).fetchone():
                return
            for row in connection.execute("SELECT match_id,result_version FROM results").fetchall():
                self.enqueue(
                    connection, aggregate_type="result", aggregate_id=row["match_id"],
                    aggregate_version=row["result_version"], event_type="result.derivatives",
                    payload={"match_id": row["match_id"], "result_version": row["result_version"]})
            connection.execute(
                "INSERT INTO schema_metadata(key,value) VALUES('result_derivatives_backfilled_v1','true')")

    def mark_outbox_done(self, event_id: str) -> None:
        with self.transaction() as connection:
            connection.execute(
                "UPDATE outbox_events SET status='done',processed_at=?,"
                "last_error=NULL WHERE event_id=?",
                (utc_now(), event_id),
            )

    def mark_outbox_retry(self, event_id: str, error: str) -> None:
        with self.transaction() as connection:
            connection.execute(
                "UPDATE outbox_events SET status='retry',attempt_count=attempt_count+1,"
                "last_error=? WHERE event_id=? AND status IN ('pending','retry')",
                (str(error)[:2000], event_id),
            )

    def append_raw_capture(
        self,
        *,
        source_name: str,
        request_fingerprint: str,
        payload: Any,
        match_id: Optional[str] = None,
        external_match_id: Optional[str] = None,
        captured_at: Optional[str] = None,
        source_quoted_at: Optional[str] = None,
        source_endpoint: Optional[str] = None,
        http_status: Optional[int] = None,
        capture_status: str = "captured",
        parser_version: Optional[str] = None,
    ) -> str:
        payload_json = canonical_json(payload)
        payload_hash = digest(payload_json)
        capture_id = digest(source_name, request_fingerprint, payload_hash)
        now = utc_now()
        with self.transaction() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO raw_captures("
                "capture_id,source_name,source_endpoint,match_id,external_match_id,"
                "captured_at,source_quoted_at,received_at,request_fingerprint,"
                "payload_hash,payload_json,http_status,capture_status,parser_version,"
                "created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    capture_id,
                    source_name,
                    source_endpoint,
                    match_id,
                    external_match_id,
                    captured_at,
                    source_quoted_at,
                    now,
                    request_fingerprint,
                    payload_hash,
                    payload_json,
                    http_status,
                    capture_status,
                    parser_version,
                    now,
                ),
            )
        return capture_id

    def append_market_snapshot(
        self,
        *,
        match_id: str,
        capture_id: str,
        payload: Mapping[str, Any],
        captured_at: Optional[str],
        source_quoted_at: Optional[str] = None,
        euro_complete: bool,
        asian_complete: bool,
        totals_complete: bool,
        is_prematch: bool,
        normalizer_version: str,
    ) -> str:
        payload_json = canonical_json(dict(payload))
        snapshot_hash = digest(payload_json)
        snapshot_id = digest(match_id, snapshot_hash)
        qualified = (
            euro_complete and asian_complete and totals_complete and is_prematch
        )
        with self.transaction() as connection:
            existing = connection.execute(
                "SELECT snapshot_id FROM market_snapshots "
                "WHERE match_id=? AND snapshot_hash=?",
                (match_id, snapshot_hash),
            ).fetchone()
            if existing:
                return str(existing["snapshot_id"])
            version = connection.execute(
                "SELECT COALESCE(MAX(snapshot_version),0)+1 "
                "FROM market_snapshots WHERE match_id=?",
                (match_id,),
            ).fetchone()[0]
            connection.execute(
                "INSERT INTO market_snapshots("
                "snapshot_id,match_id,capture_id,snapshot_version,snapshot_hash,"
                "captured_at,source_quoted_at,euro_complete,asian_complete,"
                "totals_complete,normalizer_version,is_prematch,quality_status,"
                "payload_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    snapshot_id,
                    match_id,
                    capture_id,
                    version,
                    snapshot_hash,
                    captured_at,
                    source_quoted_at,
                    int(euro_complete),
                    int(asian_complete),
                    int(totals_complete),
                    normalizer_version,
                    int(is_prematch),
                    "qualified" if qualified else "blocked",
                    payload_json,
                    utc_now(),
                ),
            )
        return snapshot_id

    def freeze_prediction(
        self,
        *,
        match_id: str,
        market_snapshot_id: str,
        as_of_time: str,
        decision: Mapping[str, Any],
        model_version: str,
        policy_hash: str,
        storage_mode: str,
    ) -> str:
        payload = dict(decision)
        payload_json = canonical_json(payload)
        input_hash = str(payload.get("input_hash") or digest(market_snapshot_id, payload_json))
        with self.transaction() as connection:
            snapshot = connection.execute(
                "SELECT s.euro_complete,s.asian_complete,s.totals_complete,s.is_prematch,"
                "s.captured_at,m.kickoff_at FROM market_snapshots s "
                "JOIN matches m ON m.match_id=s.match_id "
                "WHERE s.snapshot_id=? AND s.match_id=?",
                (market_snapshot_id, match_id),
            ).fetchone()
            if not snapshot or tuple(snapshot)[:4] != (1, 1, 1, 1):
                raise SotConflictError("formal_prediction_requires_qualified_snapshot")
            time_error = prediction_time_error(
                snapshot["captured_at"], as_of_time, snapshot["kickoff_at"],
                payload.get("generated_at"),
            )
            if time_error:
                raise SotConflictError(time_error)
            existing = connection.execute(
                "SELECT prediction_id FROM prediction_versions "
                "WHERE match_id=? AND input_hash=? AND policy_hash=?",
                (match_id, input_hash, policy_hash),
            ).fetchone()
            if existing:
                return str(existing["prediction_id"])
            version = connection.execute(
                "SELECT COALESCE(MAX(version),0)+1 FROM prediction_versions "
                "WHERE match_id=?",
                (match_id,),
            ).fetchone()[0]
            prediction_id = digest(match_id, version, input_hash, policy_hash)
            now = utc_now()
            probabilities = payload.get("probabilities")
            probabilities = probabilities if isinstance(probabilities, Mapping) else {}
            connection.execute(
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
                    "runtime_archive",
                    None,
                    market_snapshot_id,
                    as_of_time,
                    payload.get("generated_at"),
                    payload.get("prediction"),
                    payload.get("predicted_winner"),
                    payload.get("confidence"),
                    probabilities.get("home"),
                    probabilities.get("draw"),
                    probabilities.get("away"),
                    model_version,
                    policy_hash,
                    input_hash,
                    canonical_json(payload.get("market_review_snapshot") or {}),
                    payload_json,
                    storage_mode,
                    "frozen_prematch",
                    now,
                    now,
                ),
            )
            self.enqueue(
                connection,
                aggregate_type="prediction",
                aggregate_id=prediction_id,
                aggregate_version=version,
                event_type="prediction.frozen",
                payload={"prediction_id": prediction_id, "match_id": match_id},
            )
        return prediction_id

    def append_audit_prediction(
        self,
        *,
        match_id: str,
        decision: Mapping[str, Any],
        model_version: str,
        policy_hash: str,
        storage_mode: str,
        as_of_time: Optional[str] = None,
        market_snapshot_id: Optional[str] = None,
    ) -> str:
        payload = dict(decision)
        payload_json = canonical_json(payload)
        input_hash = str(
            payload.get("input_hash")
            or digest("audit_only", market_snapshot_id or "", payload_json)
        )
        with self.transaction() as connection:
            existing = connection.execute(
                "SELECT prediction_id FROM prediction_versions "
                "WHERE match_id=? AND input_hash=? AND policy_hash=?",
                (match_id, input_hash, policy_hash),
            ).fetchone()
            if existing:
                return str(existing["prediction_id"])
            version = connection.execute(
                "SELECT COALESCE(MAX(version),0)+1 FROM prediction_versions "
                "WHERE match_id=?",
                (match_id,),
            ).fetchone()[0]
            prediction_id = digest(
                "audit_prediction", match_id, version, input_hash, policy_hash
            )
            probabilities = payload.get("final_probabilities")
            if not isinstance(probabilities, Mapping):
                probabilities = payload.get("probabilities")
            probabilities = (
                probabilities if isinstance(probabilities, Mapping) else {}
            )
            now = utc_now()
            connection.execute(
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
                    "runtime_audit",
                    None,
                    market_snapshot_id,
                    as_of_time,
                    payload.get("generated_at") or payload.get("archived_at"),
                    payload.get("prediction"),
                    payload.get("predicted_winner"),
                    payload.get("confidence"),
                    probabilities.get("home"),
                    probabilities.get("draw"),
                    probabilities.get("away"),
                    model_version,
                    policy_hash,
                    input_hash,
                    canonical_json(payload.get("market_review_snapshot") or {}),
                    payload_json,
                    storage_mode,
                    "audit_only",
                    now,
                    now,
                ),
            )
        return prediction_id

    def write_result(
        self,
        *,
        match_id: str,
        status: str,
        home_score: Optional[int],
        away_score: Optional[int],
        winner: Optional[str],
        source_name: str,
        payload: Mapping[str, Any],
        expected_previous_version: int,
        evidence_capture_id: Optional[str] = None,
        source_quoted_at: Optional[str] = None,
        synced_at: Optional[str] = None,
    ) -> int:
        payload_json = canonical_json(dict(payload))
        payload_hash = digest(payload_json)
        now = utc_now()
        with self.transaction() as connection:
            current = connection.execute(
                "SELECT result_version,payload_hash FROM results WHERE match_id=?",
                (match_id,),
            ).fetchone()
            actual_version = int(current["result_version"]) if current else 0
            if current and current["payload_hash"] == payload_hash:
                return actual_version
            if actual_version != expected_previous_version:
                raise SotConflictError(
                    f"result_version_conflict:expected={expected_previous_version}:"
                    f"actual={actual_version}"
                )
            version = actual_version + 1
            values = (
                match_id,
                version,
                status,
                home_score,
                away_score,
                winner,
                source_name,
                source_quoted_at,
                synced_at,
                payload_hash,
                evidence_capture_id,
                payload_json,
                now,
            )
            connection.execute(
                "INSERT INTO result_versions("
                "match_id,result_version,status,home_score,away_score,winner,"
                "source_name,source_quoted_at,synced_at,payload_hash,"
                "evidence_capture_id,payload_json,created_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                values,
            )
            connection.execute(
                "INSERT INTO results("
                "match_id,status,home_score,away_score,winner,source_name,"
                "source_quoted_at,synced_at,result_version,payload_hash,"
                "evidence_capture_id,updated_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(match_id) DO UPDATE SET "
                "status=excluded.status,home_score=excluded.home_score,"
                "away_score=excluded.away_score,winner=excluded.winner,"
                "source_name=excluded.source_name,"
                "source_quoted_at=excluded.source_quoted_at,"
                "synced_at=excluded.synced_at,"
                "result_version=excluded.result_version,"
                "payload_hash=excluded.payload_hash,"
                "evidence_capture_id=excluded.evidence_capture_id,"
                "updated_at=excluded.updated_at",
                (
                    match_id,
                    status,
                    home_score,
                    away_score,
                    winner,
                    source_name,
                    source_quoted_at,
                    synced_at,
                    version,
                    payload_hash,
                    evidence_capture_id,
                    now,
                ),
            )
            self.enqueue(
                connection,
                aggregate_type="result",
                aggregate_id=match_id,
                aggregate_version=version,
                event_type="result.recorded",
                payload={"match_id": match_id, "result_version": version},
            )
            self.enqueue(
                connection,
                aggregate_type="result",
                aggregate_id=match_id,
                aggregate_version=version,
                event_type="result.derivatives",
                payload={"match_id": match_id, "result_version": version},
            )
        return version

    def summary(
        self, connection: Optional[sqlite3.Connection] = None
    ) -> dict[str, Any]:
        owned = connection is None
        if owned:
            connection = self.read_connection()
        assert connection is not None
        tables = (
            "matches",
            "raw_captures",
            "legacy_source_records",
            "market_snapshots",
            "prediction_versions",
            "blocked_prediction_audits",
            "results",
            "result_versions",
            "quality_events",
            "quarantine_records",
            "outbox_events",
        )
        try:
            result = {
                table: connection.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]
                for table in tables
            }
            result["open_quarantine"] = connection.execute(
                "SELECT COUNT(*) FROM quarantine_records WHERE status='open'"
            ).fetchone()[0]
            result["pending_outbox"] = connection.execute(
                "SELECT COUNT(*) FROM outbox_events "
                "WHERE status IN ('pending','retry')"
            ).fetchone()[0]
            return result
        finally:
            if owned:
                connection.close()
