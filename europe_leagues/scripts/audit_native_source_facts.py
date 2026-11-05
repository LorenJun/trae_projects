"""复读已保存真实响应并登记原生观察；支持所选闭包的隔离恢复演练。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.native_source_facts import load_native_source_batch, record_native_source_facts
from storage.backup import backup_ledger, file_digest, restore_ledger
from storage.revisions import RevisionRepository
from storage._jsonio import atomic_write_json


def audit(base_dir, source_report, output):
    base_dir = Path(base_dir)
    repository = RevisionRepository(base_dir)
    paths = list(base_dir.glob("*/teams_*.md")) + list(base_dir.glob("*/team_xg_understat.json"))
    paths += list((base_dir / "config").glob("*.json"))
    paths += [base_dir / ".okooo-scraper/runtime/prediction_archive.json", base_dir / "okooo_team_aliases.json"]
    protected = {str(path): file_digest(path) for path in paths if path.is_file()}
    started = time.monotonic()
    report = {"status": "RUNNING", "rows": [], "started_at": datetime.now(timezone.utc).isoformat(),
              "model_qualification_granted": False, "source_clocks_rewritten": False}
    atomic_write_json(output, report)
    try:
        for source in json.loads(Path(source_report).read_text())["rows"]:
            if source["status"] != "CAPTURED":
                continue
            ref = source["reference"]
            original = repository.get_record(ref["record_id"])
            batch_ref = record_native_source_facts(base_dir, ref)
            body = load_native_source_batch(repository, batch_ref)
            facts = [repository.get_record(item["record_id"])["payload"] for item in body["references"]]
            if original != repository.get_record(ref["record_id"]) or any(fact["verified"] for fact in facts):
                raise ValueError("native_audit_source_clock_or_qualification_changed")
            report["rows"].append({
                "provider": source["provider"], "entity": source["entity"], "status": body["status"],
                "batch_reference": batch_ref, "source_reference": ref,
                "parsed_rows": len(facts), "errors": body["errors"],
                "finished": sum(fact.get("status") == "finished" for fact in facts),
                "explicit_90minute_scores": sum(fact.get("score_period") == "normaltime" for fact in facts),
                "canonical_identity_qualified": False, "model_qualified": False,
                "original_source_first_seen_at": original["payload"]["first_seen_at"],
                "native_first_seen_at": body["first_seen_at"],
                "raw_sha256": body["raw_sha256"], "source_rows_reverified": True,
            })
            atomic_write_json(output, report)
        if any(file_digest(path) != checksum for path, checksum in protected.items()):
            raise ValueError("native_audit_protected_inputs_changed")
        report.update(status="PASS_NATIVE_OBSERVATION_ONLY",
                      parsed_rows=sum(row["parsed_rows"] for row in report["rows"]),
                      protected_inputs_unchanged=True, protected_hashes=protected)
    except Exception as exc:
        report.update(status="FAIL", error_type=type(exc).__name__)
        raise
    finally:
        report.update(seconds=round(time.monotonic() - started, 3),
                      finished_at=datetime.now(timezone.utc).isoformat())
        atomic_write_json(output, report)
    return report


def recover(base_dir, source_report, output):
    source = RevisionRepository(base_dir)
    batches = [row["batch_reference"] for row in json.loads(Path(source_report).read_text())["rows"]]
    selected = {}
    connection = sqlite3.connect(source.path.resolve().as_uri() + "?mode=ro", uri=True)

    def visit(value):
        if isinstance(value, dict):
            if value.get("record_id") and value.get("payload_hash"):
                record_id = value["record_id"]
                if record_id in selected:
                    return
                row = connection.execute("SELECT * FROM revisions WHERE record_id=?", (record_id,)).fetchone()
                if not row or row[5] != value["payload_hash"]:
                    raise ValueError("native_recovery_reference_invalid")
                history = connection.execute("SELECT * FROM revisions WHERE kind=? AND entity=? "
                                             "AND revision<=? ORDER BY revision", row[:3]).fetchall()
                for prior in history:
                    if prior[3] in selected:
                        continue
                    selected[prior[3]] = prior
                    body = json.loads(prior[6])
                    visit(body)
                    if prior[0] == "native_source_fact":
                        owner = connection.execute("SELECT record_id,payload_hash FROM revisions "
                            "WHERE kind='native_source_batch' AND entity=? ORDER BY revision DESC LIMIT 1",
                            (body["source_response"]["record_id"] + ":" + body["schema"],)).fetchone()
                        if not owner:
                            raise ValueError("native_recovery_owner_missing")
                        visit({"record_id": owner[0], "payload_hash": owner[1]})
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    try:
        connection.execute("BEGIN")
        for ref in batches:
            visit(ref)
    finally:
        connection.close()
    with TemporaryDirectory(prefix=".native-fact-recovery-", dir=Path(output).parent) as directory:
        scratch = Path(directory)
        copied = RevisionRepository(scratch / "copy")
        with copied.transaction() as target:
            target.executemany("INSERT INTO revisions VALUES(?,?,?,?,?,?,?,?)",
                               sorted(selected.values(), key=lambda row: row[:3]))
        backup = backup_ledger(scratch / "copy", scratch / "backup.sqlite3")
        restored = restore_ledger(scratch / "backup.sqlite3", scratch / "restore")
        repository = RevisionRepository(scratch / "restore")
        for record_id in selected:
            if copied.get_record(record_id) != repository.get_record(record_id):
                raise ValueError("native_recovery_record_or_clock_changed")
        for ref in batches:
            load_native_source_batch(repository, ref)
        report = {"status": "PASS_ISOLATED_NATIVE_PRESERVATION", "records_compared": len(selected),
                  "backup_records": backup["records"], "restored_records": restored["records"],
                  "native_preservation": restored["native_preservation"],
                  "original_ids_hashes_times_preserved": True, "model_qualification_granted": False,
                  "sot_switched": False}
    report["scratch_cleaned"] = not scratch.exists()
    atomic_write_json(output, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--source-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--recover", action="store_true")
    args = parser.parse_args()
    result = (recover if args.recover else audit)(args.base_dir, args.source_report, args.output)
    print(json.dumps({key: value for key, value in result.items()
                      if key in ("status", "parsed_rows", "records_compared", "scratch_cleaned", "seconds")}))
