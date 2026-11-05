"""真实全账本隔离证据恢复演练；缺引用原记录不改，正式恢复资格不放宽。"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from storage.backup import verify_ledger
from storage.quarantined_evidence import (
    backup_evidence_archive, quarantine_consumption, restore_evidence_archive,
    verify_evidence_archive,
)
from storage.revisions import RevisionRepository


def audit(base_dir, output, record_ids):
    base_dir, output = Path(base_dir), Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    repository = RevisionRepository(base_dir)
    originals = {key: repository.get_record(key) for key in record_ids}
    protected = list(base_dir.glob("*/teams_*.md")) + list((base_dir / "config").glob("*.json"))
    archive = base_dir / ".okooo-scraper/runtime/prediction_archive.json"
    if archive.exists():
        protected.append(archive)
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    start = time.monotonic()
    report = {
        "status": "RUNNING", "started_at": datetime.now(timezone.utc).isoformat(),
        "scope": "isolated_evidence_preservation_only", "stages": {},
        "sot_switched": False, "production_qualification_granted": False,
        "formal_restore_gate_changed": False, "original_records_modified": False,
    }

    def save():
        temporary = output.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        temporary.replace(output)

    def strict_blocked(path):
        try:
            verify_ledger(path)
        except ValueError as exc:
            if str(exc) not in ("backup_inference_consumption_file_invalid",
                                "backup_inference_consumption_reference_invalid"):
                raise
            return {"blocked": True, "reason": str(exc)}
        raise ValueError("formal_restore_unexpectedly_qualified")

    save()
    try:
        report["stages"]["formal_source"] = strict_blocked(repository.path)
        report["stages"]["quarantines"] = [
            {"original_id": key, "proof": quarantine_consumption(base_dir, key)}
            for key in record_ids]
        report["stages"]["source_preservation"] = verify_evidence_archive(repository.path)
        save()
        with TemporaryDirectory(prefix=".quarantined-recovery-", dir=output.parent) as folder:
            scratch = Path(folder)
            saved = backup_evidence_archive(base_dir, scratch / "archive.sqlite3")
            report["stages"]["backup"] = {
                key: value for key, value in saved.items() if key not in ("path", "source_precheck")}
            save()
            restored = restore_evidence_archive(scratch / "archive.sqlite3", scratch / "recovered")
            report["stages"]["restore"] = {
                key: value for key, value in restored.items() if key not in ("path", "source_precheck")}
            recovered = RevisionRepository(scratch / "recovered")
            report["stages"]["formal_recovered"] = strict_blocked(recovered.path)
            left = sqlite3.connect((scratch / "archive.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
            right = sqlite3.connect(recovered.path.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                query = ("SELECT kind,entity,revision,record_id,previous_hash,payload_hash,payload,recorded_at "
                         "FROM revisions ORDER BY kind,entity,revision")
                cursor = right.execute(query)
                count = 0
                for row in left.execute(query):
                    if cursor.fetchone() != row:
                        raise ValueError("preserved_revision_identity_or_body_changed")
                    count += 1
                if cursor.fetchone() is not None:
                    raise ValueError("preserved_extra_revision")
                report["stages"]["comparison"] = {
                    "records": count, "all_ids_hashes_bodies_and_recorded_at_equal": True}
            finally:
                left.close()
                right.close()
            if not all(originals[key] == recovered.get_record(key) for key in record_ids):
                raise ValueError("quarantined_original_changed_on_recovery")
        if not all(originals[key] == repository.get_record(key) for key in record_ids):
            raise ValueError("quarantined_original_changed_at_source")
        if any(hashlib.sha256(Path(name).read_bytes()).hexdigest() != sha for name, sha in hashes.items()):
            raise ValueError("protected_inputs_changed")
        report.update(status="PASS_ISOLATED_EVIDENCE_PRESERVATION",
                      protected_inputs_unchanged=True, protected_hashes=hashes,
                      scratch_databases_removed=True, formal_restore_still_blocked=True)
    except Exception as exc:
        report.update(status="FAIL", error_type=type(exc).__name__,
                      error=str(exc) if isinstance(exc, ValueError) else "preservation_audit_failed")
        raise
    finally:
        report.update(finished_at=datetime.now(timezone.utc).isoformat(),
                      seconds=round(time.monotonic() - start, 3))
        save()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-id", action="append", required=True)
    args = parser.parse_args()
    result = audit(args.base_dir, args.output, args.record_id)
    print(json.dumps({"status": result["status"], "seconds": result["seconds"],
                      "stages": list(result["stages"])}, ensure_ascii=False))
