"""可选PostgreSQL追加账本。独立验收适配器，不自动切换SQLite或teams SoT。"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from uuid import uuid4

from storage.revisions import canonical, digest, RevisionConflict


SCHEMA = """
CREATE TABLE IF NOT EXISTS revisions(
    kind TEXT NOT NULL, entity TEXT NOT NULL, revision BIGINT NOT NULL,
    record_id TEXT NOT NULL UNIQUE, previous_hash TEXT, payload_hash TEXT NOT NULL,
    payload TEXT NOT NULL, recorded_at TEXT NOT NULL,
    PRIMARY KEY(kind,entity,revision));
CREATE OR REPLACE FUNCTION reject_revision_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'immutable_revision'; END $$;
DROP TRIGGER IF EXISTS immutable_update ON revisions;
CREATE TRIGGER immutable_update BEFORE UPDATE ON revisions
FOR EACH ROW EXECUTE FUNCTION reject_revision_mutation();
DROP TRIGGER IF EXISTS immutable_delete ON revisions;
CREATE TRIGGER immutable_delete BEFORE DELETE ON revisions
FOR EACH ROW EXECUTE FUNCTION reject_revision_mutation();
DROP TRIGGER IF EXISTS immutable_truncate ON revisions;
CREATE TRIGGER immutable_truncate BEFORE TRUNCATE ON revisions
FOR EACH STATEMENT EXECUTE FUNCTION reject_revision_mutation();
"""


class PostgresRevisionRepository:
    """只使用显式DSN；DSN不保存到审计/日志。初始化只由维护命令调用。"""
    def __init__(self, dsn, *, connect=None):
        if not dsn:
            raise ValueError("postgres_dsn_required")
        if connect is None:
            try:
                import psycopg
            except ImportError as exc:
                raise RuntimeError("postgres_driver_unavailable") from exc
            connect = psycopg.connect
        self._dsn, self._connect = dsn, connect

    @contextmanager
    def transaction(self):
        with self._connect(self._dsn) as connection:
            with connection.transaction():
                yield connection

    def initialize(self):
        with self.transaction() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(2601029)")
            connection.execute(SCHEMA)

    def append(self, kind, entity, payload, *, idempotency_key=None):
        with self.transaction() as connection:
            return self.append_in_transaction(connection, kind, entity, payload,
                                              idempotency_key=idempotency_key)

    def append_in_transaction(self, connection, kind, entity, payload, *, idempotency_key=None):
        # 事务级全局锁保留跨实体幂等约束；当前规模优先保证顺序正确。
        connection.execute("SELECT pg_advisory_xact_lock(2601029)")
        record_id = digest([kind, entity, idempotency_key]) if idempotency_key else str(uuid4())
        payload_hash = digest(payload)
        old = connection.execute(
            "SELECT revision,payload_hash FROM revisions WHERE record_id=%s", (record_id,)).fetchone()
        if old:
            if old[1] != payload_hash:
                raise RevisionConflict("postgres_idempotency_conflict")
            return {"record_id": record_id, "revision": old[0], "payload_hash": old[1]}
        previous = connection.execute(
            "SELECT revision,payload_hash,record_id FROM revisions WHERE kind=%s AND entity=%s "
            "ORDER BY revision DESC LIMIT 1", (kind, entity)).fetchone()
        if previous and not idempotency_key and previous[1] == payload_hash:
            return {"record_id": previous[2], "revision": previous[0], "payload_hash": previous[1]}
        revision = previous[0] + 1 if previous else 1
        connection.execute("INSERT INTO revisions VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
            (kind, entity, revision, record_id, previous[1] if previous else None,
             payload_hash, canonical(payload), datetime.now(timezone.utc).isoformat()))
        return {"record_id": record_id, "revision": revision, "payload_hash": payload_hash}

    def get_record(self, record_id):
        with self.transaction() as connection:
            row = connection.execute(
                "SELECT kind,entity,revision,payload,payload_hash,recorded_at FROM revisions "
                "WHERE record_id=%s", (record_id,)).fetchone()
        if not row:
            return None
        payload = json.loads(row[3])
        if digest(payload) != row[4]:
            raise RevisionConflict("postgres_record_hash_mismatch")
        return {"kind": row[0], "entity": row[1], "revision": row[2], "payload": payload,
                "payload_hash": row[4], "recorded_at": row[5], "record_id": record_id}

    def get(self, record_id):
        record = self.get_record(record_id)
        return record["payload"] if record else None

    def history(self, kind, entity):
        with self.transaction() as connection:
            rows = connection.execute(
                "SELECT record_id,revision,previous_hash,payload_hash,payload,recorded_at "
                "FROM revisions WHERE kind=%s AND entity=%s ORDER BY revision", (kind, entity)).fetchall()
        output, prior = [], None
        for record_id, revision, previous, payload_hash, text, recorded_at in rows:
            payload = json.loads(text)
            if previous != prior or revision != len(output) + 1 or digest(payload) != payload_hash:
                raise RevisionConflict("postgres_revision_chain_invalid")
            output.append({"record_id": record_id, "revision": revision, "payload_hash": payload_hash,
                           "payload": payload, "recorded_at": recorded_at})
            prior = payload_hash
        return output

    def list_records(self, kind):
        with self.transaction() as connection:
            entities = connection.execute(
                "SELECT DISTINCT entity FROM revisions WHERE kind=%s ORDER BY entity", (kind,)).fetchall()
        return [{**row, "kind": kind, "entity": entity} for (entity,) in entities
                for row in self.history(kind, entity)]


def import_verified_backup(backup_path, target):
    """仅从校验过的独立备份导入影子账本；保留ID/hash/原入账时间，不开放事实写入。"""
    import sqlite3
    from pathlib import Path
    from storage.backup import verify_ledger, file_digest
    path = Path(backup_path)
    before_hash = verify_ledger(path)["sha256"]
    source = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    statement = ("SELECT kind,entity,revision,record_id,previous_hash,payload_hash,payload,recorded_at "
                 "FROM revisions ORDER BY kind,entity,revision")
    count = 0
    try:
        with target.transaction() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(2601029)")
            for row in source.execute(statement):
                existing = connection.execute(
                    "SELECT kind,entity,revision,record_id,previous_hash,payload_hash,payload,recorded_at "
                    "FROM revisions WHERE record_id=%s", (row[3],)).fetchone()
                if existing:
                    if tuple(existing) != tuple(row):
                        raise RevisionConflict("migration_existing_record_conflict")
                else:
                    connection.execute("INSERT INTO revisions VALUES(%s,%s,%s,%s,%s,%s,%s,%s)", row)
                count += 1
            # 服务端游标和SQLite游标逐行对照，避免7GB账本一次性加载。
            with connection.cursor(name="migration_read_comparison") as cursor:
                cursor.execute(statement)
                original = iter(source.execute(statement))
                for copied in cursor:
                    expected = next(original, None)
                    if expected is None or tuple(copied) != tuple(expected):
                        raise RevisionConflict("migration_full_read_comparison_failed")
                if next(original, None) is not None:
                    raise RevisionConflict("migration_full_read_comparison_failed")
            if file_digest(path) != before_hash:
                raise RevisionConflict("migration_backup_changed")
    finally:
        source.close()
    return {"records": count, "backup_sha256": before_hash,
            "sot_switched": False, "writer_authorized": False,
            "projection_indexes_imported": False, "status": "shadow_ledger_verified"}
