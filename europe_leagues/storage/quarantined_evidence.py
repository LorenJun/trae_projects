"""缺引用旧观察的证据保全；原记录、正式恢复门和生产资格保持独立。"""
from pathlib import Path

from storage.backup import _copy_checked, _verify_ledger
from storage.input_objects import load_input_object
from storage.revisions import RevisionRepository, digest


def _quarantine_payload(repository, record_id):
    """只从原冻结内容重建null引用，不从当前文件或未核验新内容补位。"""
    import hashlib
    item = repository.get_record(record_id)
    body = (item or {}).get("payload") or {}
    snapshot = repository.get_record(body.get("snapshot_id"))
    frozen = (snapshot or {}).get("payload") or {}
    if (not item or item["kind"] != "inference_consumption"
            or body.get("schema") != "inference_consumption_v1"
            or item["entity"] != body.get("run_id")
            or not snapshot or snapshot["kind"] != "run_snapshot"
            or snapshot["entity"] != item["entity"]
            or snapshot["payload_hash"] != body.get("snapshot_hash")
            or frozen.get("schema_version") != 2
            or any(body.get(key) is not False for key in (
                "verified", "all_inputs_bound", "deployment_authorized"))
            or body.get("available_at") is not None):
        raise ValueError("quarantine_original_identity_or_scope_invalid")
    files = {str(Path(entry["source_path"]).resolve()): entry
             for entry in frozen["files"].values()}
    bindings = {}
    for name, entry in body["consumed_files"].items():
        if entry.get("input_object") is not None:
            continue
        original = files.get(name)
        if not original or original.get("sha256") != entry.get("sha256"):
            raise ValueError("quarantine_original_frozen_hash_mismatch")
        ref = original.get("input_object")
        raw = load_input_object(repository, ref).encode("utf-8")
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError("quarantine_frozen_content_hash_mismatch")
        bindings[name] = ref
    if not bindings:
        raise ValueError("quarantine_null_reference_gap_missing")
    return {
        "schema": "consumption_quarantine_v1",
        "original_record_id": record_id, "original_payload_hash": item["payload_hash"],
        "original_recorded_at": item["recorded_at"],
        "snapshot_id": snapshot["record_id"], "snapshot_hash": snapshot["payload_hash"],
        "run_id": body["run_id"], "recovered_bindings": bindings,
        "missing_binding_count": len(bindings),
        "reason": "legacy_consumption_object_reference_missing",
        "scope": "evidence_preservation_only",
        "original_observation_complete": body.get("observation_complete"),
        "original_errors": body.get("errors"),
        "original_record_modified": False, "qualified_for_inference": False,
        "deployment_authorized": False,
    }


def quarantine_consumption(base_dir, record_id):
    repository = RevisionRepository(base_dir)
    payload = _quarantine_payload(repository, record_id)
    return repository.append("consumption_quarantine", record_id, payload,
                             idempotency_key=payload["original_payload_hash"])


def verify_evidence_archive(path):
    """逐项验证旁路引用和原对象；只能用于隔离证据档，不能替代verify_ledger。"""
    path = Path(path)
    repository = RevisionRepository(path.parent)
    repository.path = path
    quarantines = {}
    for item in repository.list_records("consumption_quarantine"):
        payload = item["payload"]
        original_id = payload.get("original_record_id")
        if (item["entity"] != original_id or original_id in quarantines
                or digest(payload) != digest(_quarantine_payload(repository, original_id))):
            raise ValueError("quarantine_proof_invalid")
        quarantines[original_id] = payload
    verified = _verify_ledger(path, quarantines=quarantines)
    return {
        **verified, "archive_scope": "evidence_preservation_only",
        "semantic_integrity": "quarantined" if quarantines else "original_bindings_complete",
        "quarantined_records": len(quarantines),
        "recovered_binding_count": sum(p["missing_binding_count"] for p in quarantines.values()),
        "qualified_for_inference": False, "deployment_authorized": False,
    }


def backup_evidence_archive(base_dir, destination):
    return _copy_checked(RevisionRepository(base_dir).path, destination,
                         verifier=verify_evidence_archive)


def restore_evidence_archive(source, isolated_base_dir):
    restored = _copy_checked(source, RevisionRepository(isolated_base_dir).path,
                             verifier=verify_evidence_archive)
    return {**restored, "sot_switched": False, "existing_database_overwritten": False,
            "restored_as": "isolated_evidence_archive"}
