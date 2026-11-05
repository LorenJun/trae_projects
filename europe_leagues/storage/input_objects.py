"""不可变内容对象：同原文只保存一次，压缩不改变原始字节散列。"""
import base64
import gzip
import hashlib
from io import BytesIO
import json

from storage.revisions import digest, RevisionConflict

MAX_INPUT_BYTES = 1024 ** 3


def store_input_object(repository, text, *, connection):
    raw = text.encode("utf-8")
    if len(raw) > MAX_INPUT_BYTES:
        raise RevisionConflict("input_object_size_invalid")
    raw_hash = hashlib.sha256(raw).hexdigest()
    record_id = digest(["input_object", raw_hash, raw_hash])
    existing = connection.execute(
        "SELECT payload,payload_hash,kind,entity FROM revisions WHERE record_id=?", (record_id,)).fetchone()
    if existing:
        payload = json.loads(existing[0])
        if (existing[2:] != ("input_object", raw_hash)
                or digest(payload) != existing[1] or payload.get("raw_sha256") != raw_hash
                or payload.get("raw_bytes") != len(raw) or payload.get("codec") != "gzip_base64_v1"):
            raise RevisionConflict("input_object_identity_mismatch")
        return {"record_id": record_id, "payload_hash": existing[1],
                "raw_sha256": raw_hash, "raw_bytes": len(raw)}
    payload = {"codec": "gzip_base64_v1", "raw_sha256": raw_hash, "raw_bytes": len(raw),
               "data": base64.b64encode(gzip.compress(raw, compresslevel=3, mtime=0)).decode("ascii")}
    reference = repository.append_in_transaction(
        connection, "input_object", raw_hash, payload, idempotency_key=raw_hash)
    return {**reference, "raw_sha256": raw_hash, "raw_bytes": len(raw)}


def load_input_object(repository, reference):
    if not isinstance(reference, dict) or not isinstance(reference.get("record_id"), str):
        raise RevisionConflict("input_object_reference_invalid")
    item = repository.get_record(reference["record_id"])
    payload = (item or {}).get("payload") or {}
    if (not item or item["kind"] != "input_object" or item["entity"] != reference.get("raw_sha256")
            or item["payload_hash"] != reference.get("payload_hash")
            or payload.get("raw_sha256") != reference.get("raw_sha256")
            or payload.get("raw_bytes") != reference.get("raw_bytes")
            or payload.get("codec") != "gzip_base64_v1"):
        raise RevisionConflict("input_object_reference_invalid")
    return decode_input_object(payload)


def decode_input_object(payload):
    """备份和读取共用原文校验；限制解压输出，拒绝仅包装散列正确的损坏对象。"""
    size = payload.get("raw_bytes")
    if isinstance(size, bool) or not isinstance(size, int) or not 0 <= size <= MAX_INPUT_BYTES:
        raise RevisionConflict("input_object_size_invalid")
    if payload.get("codec") != "gzip_base64_v1":
        raise RevisionConflict("input_object_codec_invalid")
    try:
        packed = base64.b64decode(payload["data"], validate=True)
        with gzip.GzipFile(fileobj=BytesIO(packed)) as stream:
            raw = stream.read(size + 1)
        if len(raw) != size or hashlib.sha256(raw).hexdigest() != payload["raw_sha256"]:
            raise RevisionConflict("input_object_content_invalid")
        return raw.decode("utf-8")
    except (ValueError, OSError, EOFError, KeyError, TypeError) as exc:
        raise RevisionConflict("input_object_decode_failed") from exc


def load_run_snapshot(repository, record_id):
    item = repository.get_record(record_id)
    if not item or item["kind"] != "run_snapshot":
        raise RevisionConflict("run_snapshot_reference_invalid")
    snapshot = item["payload"]
    if (not isinstance(snapshot, dict) or not snapshot.get("run_id")
            or item["entity"] != snapshot.get("run_id")
            or not isinstance(snapshot.get("files"), dict)):
        raise RevisionConflict("run_snapshot_identity_invalid")
    from runtime.evidence_clock import parse_time
    if not parse_time(snapshot.get("run_as_of")):
        raise RevisionConflict("run_snapshot_clock_invalid")
    if snapshot.get("schema_version") == 2:
        for entry in snapshot["files"].values():
            if not isinstance(entry, dict):
                raise RevisionConflict("snapshot_object_binding_invalid")
            reference = entry.get("input_object")
            if not isinstance(reference, dict) or reference.get("raw_sha256") != entry.get("sha256"):
                raise RevisionConflict("snapshot_object_binding_invalid")
            entry["text"] = load_input_object(repository, reference)
    elif snapshot.get("schema_version") != 1:
        raise RevisionConflict("run_snapshot_schema_unsupported")
    return {"record_id": record_id, "payload_hash": item["payload_hash"],
            "run_id": snapshot["run_id"], "run_as_of": snapshot["run_as_of"], "snapshot": snapshot}
