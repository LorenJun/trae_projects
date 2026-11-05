"""可重入旧档导入审计；导入不认证在线资格、不切换teams事实源。"""
from copy import deepcopy
import json
from pathlib import Path

from storage.revisions import RevisionRepository, digest


def import_archive(base_dir, source):
    path = Path(source)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("legacy_archive_schema_invalid")
    records = RevisionRepository(base_dir)
    imported = []
    for source_id, value in sorted(payload.items()):
        if not isinstance(value, dict):
            raise ValueError("legacy_record_schema_invalid")
        original_hash = digest(value)
        reference = records.append(
            "legacy_import", str(source_id),
            {"source_uri": str(path.resolve()), "source_id": source_id,
             "original_hash": original_hash, "original": deepcopy(value),
             "mode": "POSTHOC_EXPLORATION", "live_qualification": False},
            idempotency_key=str(path.resolve()) + ":" + original_hash)
        restored = records.get(reference["record_id"])
        if digest(restored["original"]) != original_hash:
            raise ValueError("migration_hash_mismatch")
        imported.append(reference)
    return {"imported": len(imported), "records": imported, "sot_switched": False}
