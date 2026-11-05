"""追加账本在线备份与隔离恢复；恢复不覆盖现有库或切换teams事实源。"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from storage.revisions import RevisionRepository, digest


def file_digest(path):
    checksum = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def verify_ledger(path):
    """正式恢复要求所有原始引用完整；隔离声明不能改变此门。"""
    return _verify_ledger(path)


def _verify_ledger(path, *, quarantines=None):
    path = Path(path)
    if not path.is_file():
        raise ValueError("backup_source_missing")
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        connection.execute("BEGIN")
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("backup_integrity_failed")
        rows = connection.execute(
            "SELECT kind,entity,revision,previous_hash,payload_hash,payload,record_id "
            "FROM revisions ORDER BY kind,entity,revision")
        chains, count = {}, 0
        for kind, entity, revision, prior, payload_hash, payload, record_id in rows:
            previous_revision, previous_hash = chains.get((kind, entity), (0, None))
            body = json.loads(payload)
            if (revision != previous_revision + 1 or prior != previous_hash
                    or digest(body) != payload_hash):
                raise ValueError("backup_revision_chain_invalid")
            if kind == "input_object":
                from storage.input_objects import decode_input_object
                if entity != body.get("raw_sha256"):
                    raise ValueError("backup_input_object_identity_invalid")
                decode_input_object(body)
            if kind == "xg_lineage":
                from domain.xg_lineage import load_xg_lineage
                repository = RevisionRepository(path.parent)
                repository.path = path
                load_xg_lineage(repository, {"record_id": record_id, "payload_hash": payload_hash})
            if kind == "inference_consumption":
                from storage.input_objects import decode_input_object
                snapshot = connection.execute(
                    "SELECT kind,entity,payload_hash,payload FROM revisions WHERE record_id=?",
                    (body.get("snapshot_id"),)).fetchone()
                if (entity != body.get("run_id") or not snapshot
                        or snapshot[:3] != ("run_snapshot", entity, body.get("snapshot_hash"))
                        or body.get("all_inputs_bound") is not False
                        or body.get("deployment_authorized") is not False
                        or body.get("verified") is not False or body.get("available_at") is not None):
                    raise ValueError("backup_inference_consumption_identity_invalid")
                frozen_files = {str(Path(entry["source_path"]).resolve()): entry
                                for entry in json.loads(snapshot[3])["files"].values()}
                refs = [body["arguments"], *body["transforms"].values()]
                for name, entry in body["consumed_files"].items():
                    original = frozen_files.get(name)
                    quarantine = (quarantines or {}).get(record_id) or {}
                    recovered = (quarantine.get("recovered_bindings") or {}).get(name)
                    if (entry.get("input_object") is None and recovered is not None
                            and original and original.get("sha256") == entry.get("sha256")
                            and original.get("input_object") == recovered):
                        # 仅由独立隔离归档入口复读核验的旁路引用，原正文不改。
                        refs.append(recovered)
                        continue
                    if (not original or original.get("input_object") != entry.get("input_object")
                            or original.get("sha256") != entry.get("sha256")):
                        raise ValueError("backup_inference_consumption_file_invalid")
                    refs.append(entry["input_object"])
                for ref in refs:
                    if not isinstance(ref, dict):
                        raise ValueError("backup_inference_consumption_reference_invalid")
                    linked = connection.execute(
                        "SELECT kind,entity,payload_hash,payload FROM revisions WHERE record_id=?",
                        (ref.get("record_id"),)).fetchone()
                    if (not linked or linked[:3] != ("input_object", ref.get("raw_sha256"),
                                                     ref.get("payload_hash"))
                            or json.loads(linked[3]).get("raw_bytes") != ref.get("raw_bytes")):
                        raise ValueError("backup_inference_consumption_reference_invalid")
                    decode_input_object(json.loads(linked[3]))
            if kind == "training_candidate":
                from storage.input_objects import decode_input_object
                if (entity != body.get("league", "") + ":" + digest(body)
                        or body.get("schema") != 1
                        or body.get("evidence_mode") != "POSTHOC_EXPLORATION"
                        or body.get("deployment_authorized") is not False
                        or body.get("all_inputs_bound") is not False):
                    raise ValueError("backup_training_candidate_identity_invalid")
                for category in ("artifacts", "inputs"):
                    entries = body.get(category)
                    if not isinstance(entries, dict) or not entries:
                        raise ValueError("backup_training_candidate_documents_missing")
                    for ref in entries.values():
                        linked = connection.execute(
                            "SELECT kind,entity,payload_hash,payload FROM revisions WHERE record_id=?",
                            (ref.get("record_id"),)).fetchone()
                        if (not linked or linked[:3] != ("input_object", ref.get("raw_sha256"),
                                                         ref.get("payload_hash"))
                                or json.loads(linked[3]).get("raw_bytes") != ref.get("raw_bytes")):
                            raise ValueError("backup_training_candidate_reference_invalid")
                        decode_input_object(json.loads(linked[3]))
            if kind in ("source_response", "feature_input_observation"):
                import base64
                from storage.input_objects import decode_input_object
                ref = body.get("body_object") or {}
                linked = connection.execute(
                    "SELECT kind,entity,payload_hash,payload FROM revisions WHERE record_id=?",
                    (ref.get("record_id"),)).fetchone()
                if (not linked or linked[:3] != ("input_object", ref.get("raw_sha256"),
                                                 ref.get("payload_hash"))
                        or json.loads(linked[3]).get("raw_bytes") != ref.get("raw_bytes")):
                    raise ValueError("backup_source_response_reference_invalid")
                text = decode_input_object(json.loads(linked[3]))
                if body.get("body_codec") == "utf8":
                    raw = text.encode("utf-8")
                elif body.get("body_codec") == "base64":
                    raw = base64.b64decode(text, validate=True)
                else:
                    raise ValueError("backup_source_response_codec_invalid")
                if hashlib.sha256(raw).hexdigest() != body.get("raw_sha256"):
                    raise ValueError("backup_source_response_raw_hash_invalid")
                if kind == "feature_input_observation" and len(raw) != body.get("byte_length"):
                    raise ValueError("backup_feature_input_length_invalid")
            if kind == "run_snapshot" and body.get("schema_version") == 2:
                if entity != body.get("run_id") or not isinstance(body.get("files"), dict):
                    raise ValueError("backup_snapshot_identity_invalid")
                for entry in body["files"].values():
                    ref = entry.get("input_object") if isinstance(entry, dict) else None
                    if not isinstance(ref, dict) or ref.get("raw_sha256") != entry.get("sha256"):
                        raise ValueError("backup_snapshot_reference_invalid")
                    linked = connection.execute(
                        "SELECT kind,entity,payload_hash,payload FROM revisions WHERE record_id=?",
                        (ref.get("record_id"),)).fetchone()
                    if (not linked or linked[:3] != ("input_object", ref.get("raw_sha256"),
                                                     ref.get("payload_hash"))
                            or json.loads(linked[3]).get("raw_bytes") != ref.get("raw_bytes")):
                        raise ValueError("backup_snapshot_reference_invalid")
            chains[(kind, entity)] = (revision, payload_hash)
            count += 1
        from storage.candidate_backup import verify_candidate_records
        candidate_preservation = verify_candidate_records(connection)
        from storage.native_backup import verify_native_records
        native_preservation = verify_native_records(connection)
        triggers = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'")}
        if not {"immutable_update", "immutable_delete"} <= triggers:
            raise ValueError("backup_immutability_triggers_missing")
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "publication_current" in tables:
            orphan = connection.execute(
                "SELECT COUNT(*) FROM publication_current c LEFT JOIN revisions r ON c.record_id=r.record_id "
                "WHERE r.record_id IS NULL OR r.kind!='published_prediction' OR r.entity!=c.prediction_id"
            ).fetchone()[0]
            if orphan:
                raise ValueError("backup_publication_index_invalid")
    finally:
        connection.close()
    return {"records": count, "entities": len(chains), "integrity": "ok",
            "sha256": file_digest(path), "candidate_preservation": candidate_preservation,
            "native_preservation": native_preservation}


def _copy_checked(source, destination, *, verifier=verify_ledger):
    source, destination = Path(source), Path(destination)
    if destination.exists():
        raise FileExistsError("backup_destination_exists")
    verification = verifier(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".ledger-backup-", suffix=".sqlite3",
                                         dir=destination.parent, delete=False) as handle:
            temporary = Path(handle.name)
        original = sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
        target = sqlite3.connect(temporary)
        try:
            original.backup(target)
            # The source's WAL mode is copied in the database header. A backup
            # must be a standalone file, including on read-only destinations.
            target.execute("PRAGMA journal_mode=DELETE").fetchone()
        finally:
            original.close()
            target.close()
        copied = verifier(temporary)
        # 源可能继续追加；以复制所得的完整事务快照为准。
        os.link(temporary, destination)
        os.chmod(destination, 0o600)
        return {**copied, "path": str(destination.resolve()),
                "source_precheck": verification, "created_at": datetime.now(timezone.utc).isoformat()}
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def backup_ledger(base_dir, destination):
    return _copy_checked(RevisionRepository(base_dir).path, destination)


def restore_ledger(source, base_dir):
    restored = _copy_checked(source, RevisionRepository(base_dir).path)
    return {**restored, "sot_switched": False, "existing_database_overwritten": False}
