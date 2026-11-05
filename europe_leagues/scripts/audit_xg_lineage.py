"""复读真实响应，补齐xG消费引用并独立核验；不改事实/特征投影或提升生产资格。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
import sqlite3
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.source_capture import load_source_response
from domain.xg_lineage import load_xg_lineage, verify_xg_lineage_row
from fetch_understat_team_xg import build_checked_team_xg
from storage.backup import file_digest
from storage.revisions import RevisionRepository
from sync_other_leagues_players_from_understat import LEAGUES


def audit(base_dir, source_report, output):
    base_dir, output = Path(base_dir), Path(output)
    repository = RevisionRepository(base_dir)
    protected = list(base_dir.glob("*/teams_*.md")) + list(base_dir.glob("*/team_xg_understat.json"))
    protected += list((base_dir / "config").glob("*.json"))
    protected += [base_dir / "okooo_team_aliases.json",
                  base_dir / ".okooo-scraper/runtime/prediction_archive.json"]
    hashes = {str(path): file_digest(path) for path in protected if path.is_file()}
    start = time.monotonic()
    report = {"status": "RUNNING", "rows": [], "started_at": datetime.now(timezone.utc).isoformat(),
              "facts_or_xg_projection_written": False, "production_qualification_granted": False}

    def save():
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")

    save()
    try:
        for entry in json.loads(Path(source_report).read_text())["rows"]:
            if entry["provider"] != "understat" or entry["status"] != "CAPTURED":
                continue
            league = next(key for key, cfg in LEAGUES.items()
                          if cfg["understat"].casefold() == entry["entity"].split(":")[0].casefold())
            raw, _ = load_source_response(repository, entry["reference"])
            data = json.loads(raw)
            data["_source_capture"] = entry["reference"]
            table = build_checked_team_xg(league, data, base_dir=base_dir, previous={})
            reference = table["lineage_reference"]
            body = load_xg_lineage(repository, reference)
            native = {str(row["id"]): row for row in data["dates"]}
            checked = 0
            for source_id, ref in table["evidence_references"].items():
                evidence = repository.get_record(ref["record_id"])["payload"]
                if (evidence["verified"] is not False or evidence["lineage_reference"] != reference
                        or len(evidence["dependencies"]) != 2):
                    raise ValueError("xg_lineage_evidence_scope_invalid")
                row = {**body["rows"][source_id], "source_id": source_id}
                verify_xg_lineage_row(repository, body, league, row, native[source_id])
                for field, wrong in (("home", "__wrong_team__"), ("hg", row["hg"] + 1)):
                    try:
                        verify_xg_lineage_row(repository, body, league, {**row, field: wrong},
                                              native[source_id])
                    except ValueError:
                        pass
                    else:
                        raise ValueError("xg_lineage_tampered_row_accepted")
                checked += 1
            try:
                load_xg_lineage(repository, {**reference, "payload_hash": "bad"})
            except ValueError:
                pass
            else:
                raise ValueError("xg_lineage_tampered_hash_accepted")
            report["rows"].append({
                "league": league, "status": "PASS", "score_rows_reloaded": checked,
                "actual_inputs": len(body["inputs"]), "transform_sources": len(body["transform_sources"]),
                "lineage_reference": reference, "evidence_references": table["evidence_references"],
                "conflicts": table["identity_audit"], "wrong_team_score_hash_rejected": True,
                "native_score_available_at": None, "native_alias_available_at": None,
                "model_qualified": False,
            })
            save()
        if len(report["rows"]) != 5 or any(file_digest(path) != sha for path, sha in hashes.items()):
            raise ValueError("xg_lineage_league_coverage_or_protected_inputs_changed")
        report.update(status="PASS", protected_inputs_unchanged=True, protected_hashes=hashes,
                      score_rows_reloaded=sum(row["score_rows_reloaded"] for row in report["rows"]))
    except Exception as exc:
        report.update(status="FAIL", error_type=type(exc).__name__,
                      error=str(exc) if isinstance(exc, ValueError) else "xg_lineage_audit_failed")
        raise
    finally:
        report.update(finished_at=datetime.now(timezone.utc).isoformat(),
                      seconds=round(time.monotonic() - start, 3))
        save()
    return report


def recover(base_dir, source_report, output):
    """递归复制所选引用及其原实体前序链；原ID/版本/hash/入账时间逐条保留。"""
    from storage.backup import backup_ledger, restore_ledger
    from storage.input_objects import decode_input_object
    source = RevisionRepository(base_dir)
    report = json.loads(Path(source_report).read_text())
    connection = sqlite3.connect(source.path.resolve().as_uri() + "?mode=ro", uri=True)
    selected = {}

    def visit(value):
        if isinstance(value, dict):
            if value.get("record_id") and value.get("payload_hash"):
                record_id = value["record_id"]
                if record_id in selected:
                    return
                row = connection.execute(
                    "SELECT * FROM revisions WHERE record_id=?", (record_id,)).fetchone()
                if not row or row[5] != value["payload_hash"]:
                    raise ValueError("xg_recovery_source_reference_invalid")
                # 包含此前同实体版本，不能删掉previous_hash来伪造新历史。
                predecessors = connection.execute(
                    "SELECT * FROM revisions WHERE kind=? AND entity=? AND revision<=? ORDER BY revision",
                    row[:3]).fetchall()
                for original in predecessors:
                    if original[3] in selected:
                        continue
                    selected[original[3]] = original
                    visit(json.loads(original[6]))
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    try:
        connection.execute("BEGIN")
        for league in report["rows"]:
            visit(league["lineage_reference"])
            for reference in league["evidence_references"].values():
                visit(reference)
    finally:
        connection.close()
    with TemporaryDirectory(prefix=".xg-lineage-recovery-", dir=Path(output).parent) as name:
        scratch = Path(name)
        copied = RevisionRepository(scratch / "copy")
        with copied.transaction() as target:
            target.executemany("INSERT INTO revisions VALUES(?,?,?,?,?,?,?,?)",
                               sorted(selected.values(), key=lambda row: row[:3]))
        saved = backup_ledger(scratch / "copy", scratch / "backup.sqlite3")
        restored = restore_ledger(scratch / "backup.sqlite3", scratch / "restored")
        recovered = RevisionRepository(scratch / "restored")
        byte_count = 0
        for record_id, original in selected.items():
            if copied.get_record(record_id) != recovered.get_record(record_id):
                raise ValueError("xg_recovery_record_identity_or_time_changed")
            if original[0] == "input_object":
                byte_count += len(decode_input_object(json.loads(original[6])).encode("utf-8"))
        for league in report["rows"]:
            body = load_xg_lineage(recovered, league["lineage_reference"])
            if body["verified"] is not False or body["available_at"] is not None:
                raise ValueError("xg_recovery_qualification_upgraded")
        result = {
            "status": "PASS", "records_compared": len(selected),
            "content_object_utf8_bytes_reloaded": byte_count, "backup_records": saved["records"],
            "restored_records": restored["records"], "original_ids_hashes_times_preserved": True,
            "qualified_for_inference": False, "sot_switched": False,
        }
    result["scratch_cleaned"] = not scratch.exists()
    Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--source-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--recover", action="store_true")
    args = parser.parse_args()
    if args.recover:
        result = recover(args.base_dir, args.source_report, args.output)
        print(json.dumps(result))
    else:
        result = audit(args.base_dir, args.source_report, args.output)
        print(json.dumps({key: result[key] for key in ("status", "score_rows_reloaded", "seconds")}))
