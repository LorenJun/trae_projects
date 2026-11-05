"""追加证据账本。现有 SoT 保持事实职责；此库保存不可变审计及可重建索引。"""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class RevisionConflict(ValueError):
    pass


class RevisionRepository:
    def __init__(self, base_dir):
        self.path = Path(base_dir) / ".okooo-scraper/runtime/v2_records.sqlite3"

    def _read_rows(self, sql, parameters=()):
        """只读查询不建库、不申请写锁；缺库表示尚无登记记录。"""
        if not self.path.is_file():
            return []
        connection = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
        try:
            return connection.execute(sql, parameters).fetchall()
        finally:
            connection.close()

    @contextmanager
    def transaction(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=FULL")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS revisions(
                    kind TEXT NOT NULL, entity TEXT NOT NULL, revision INTEGER NOT NULL,
                    record_id TEXT NOT NULL UNIQUE, previous_hash TEXT, payload_hash TEXT NOT NULL,
                    payload TEXT NOT NULL, recorded_at TEXT NOT NULL,
                    PRIMARY KEY(kind,entity,revision));
                CREATE TRIGGER IF NOT EXISTS immutable_update BEFORE UPDATE ON revisions
                    BEGIN SELECT RAISE(ABORT,'immutable_revision'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_delete BEFORE DELETE ON revisions
                    BEGIN SELECT RAISE(ABORT,'immutable_revision'); END;
            """)
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def append(self, kind, entity, payload, *, idempotency_key=None):
        with self.transaction() as connection:
            return self.append_in_transaction(connection, kind, entity, payload,
                                              idempotency_key=idempotency_key)

    def append_in_transaction(self, connection, kind, entity, payload, *, idempotency_key=None):
        """多实体状态变更和不可变审计可共用同一个事务。"""
        text, payload_hash = canonical(payload), digest(payload)
        record_id = digest([kind, entity, idempotency_key]) if idempotency_key else str(uuid4())
        old = connection.execute(
            "SELECT revision,payload_hash FROM revisions WHERE record_id=?", (record_id,)
        ).fetchone()
        if old:
            if old[1] != payload_hash:
                raise RevisionConflict("同幂等键的输入发生变化")
            return {"record_id": record_id, "revision": old[0], "payload_hash": old[1]}
        previous = connection.execute(
            "SELECT revision,payload_hash,record_id FROM revisions WHERE kind=? AND entity=? ORDER BY revision DESC LIMIT 1",
            (kind, entity),
        ).fetchone()
        if not idempotency_key and previous and previous[1] == payload_hash:
            return {"record_id": previous[2], "revision": previous[0], "payload_hash": previous[1]}
        revision = previous[0] + 1 if previous else 1
        connection.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?,?,?)",
                           (kind, entity, revision, record_id, previous[1] if previous else None,
                            payload_hash, text, datetime.now(timezone.utc).isoformat()))
        return {"record_id": record_id, "revision": revision, "payload_hash": payload_hash}

    def get(self, record_id):
        record = self.get_record(record_id)
        return record["payload"] if record else None

    def get_record(self, record_id):
        """核验引用时同时返回账本所属类型/实体，不能只相信正文里的身份。"""
        rows = self._read_rows(
            "SELECT kind,entity,revision,payload,payload_hash,recorded_at FROM revisions WHERE record_id=?",
            (record_id,))
        if not rows:
            return None
        row = rows[0]
        payload = json.loads(row[3])
        if digest(payload) != row[4]:
            raise RevisionConflict("record_hash_mismatch")
        return {"kind": row[0], "entity": row[1], "revision": row[2],
                "payload": payload, "payload_hash": row[4], "recorded_at": row[5],
                "record_id": record_id}

    def history(self, kind, entity):
        rows = self._read_rows(
            "SELECT record_id,revision,previous_hash,payload_hash,payload,recorded_at FROM revisions "
            "WHERE kind=? AND entity=? ORDER BY revision", (kind, entity))
        output, previous = [], None
        for record_id, revision, prior, payload_hash, text, recorded in rows:
            payload = json.loads(text)
            if digest(payload) != payload_hash or prior != previous:
                raise RevisionConflict("不可变记录散列链损坏")
            output.append({"record_id": record_id, "revision": revision, "payload_hash": payload_hash,
                           "payload": payload, "recorded_at": recorded})
            previous = payload_hash
        return output

    def list_records(self, kind):
        entities = self._read_rows("SELECT DISTINCT entity FROM revisions WHERE kind=? ORDER BY entity", (kind,))
        return [{**record, "kind": kind, "entity": entity}
                for (entity,) in entities for record in self.history(kind, entity)]
