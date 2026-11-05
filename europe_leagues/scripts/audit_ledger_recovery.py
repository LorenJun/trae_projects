"""隔离账本恢复演练：校验每条原版本身份，不切换事实源，结束清理复制库。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import resource
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from storage.backup import backup_ledger, restore_ledger
from storage.revisions import RevisionRepository


def audit(base_dir, output):
    started = time.monotonic()
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    stages = {}
    report = {"status": "RUNNING", "started_at": datetime.now(timezone.utc).isoformat(),
              "sot_switched": False, "stages": stages}

    def save():
        temporary = output.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        temporary.replace(output)

    save()
    try:
        with TemporaryDirectory(prefix=".recovery-audit-", dir=output.parent) as workspace:
            scratch = Path(workspace)
            tick = time.monotonic()
            backup = backup_ledger(base_dir, scratch / "backup.sqlite3")
            stages["backup"] = {key: backup[key] for key in ("records", "entities", "integrity", "sha256")}
            stages["backup"]["seconds"] = round(time.monotonic() - tick, 3)
            save()
            tick = time.monotonic()
            recovered = restore_ledger(scratch / "backup.sqlite3", scratch / "recovered")
            stages["restore"] = {key: recovered[key] for key in ("records", "entities", "integrity", "sha256")}
            stages["restore"]["seconds"] = round(time.monotonic() - tick, 3)
            save()
            left = sqlite3.connect((scratch / "backup.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
            right = sqlite3.connect(RevisionRepository(scratch / "recovered").path.resolve().as_uri()
                                    + "?mode=ro", uri=True)
            try:
                query = ("SELECT kind,entity,revision,record_id,previous_hash,payload_hash,recorded_at "
                         "FROM revisions ORDER BY kind,entity,revision")
                rows_left, rows_right = left.execute(query), right.execute(query)
                compared = 0
                for row in rows_left:
                    if rows_right.fetchone() != row:
                        raise ValueError("recovered_revision_identity_mismatch")
                    compared += 1
                if rows_right.fetchone() is not None:
                    raise ValueError("recovered_extra_revision")
                stages["identity_comparison"] = {"passed": True, "records": compared,
                                                 "recorded_at_preserved": True}
            finally:
                left.close()
                right.close()
            # SQLite backup may legitimately rewrite file-header counters.
            # Both files passed content/chain verification; compare identities,
            # retain each physical file hash rather than requiring byte equality.
            if any(backup[key] != recovered[key] for key in ("records", "entities", "integrity")):
                raise ValueError("backup_restore_ledger_mismatch")
            stages["physical_file_hashes_may_differ"] = True
        report.update(status="PASS", scratch_databases_removed=True)
    except Exception as exc:
        report.update(status="FAIL", error_type=type(exc).__name__)
        raise
    finally:
        report.update(finished_at=datetime.now(timezone.utc).isoformat(),
                      seconds=round(time.monotonic() - started, 3),
                      peak_rss_platform_units=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                      platform=sys.platform)
        save()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    print(json.dumps(audit(arguments.base_dir, arguments.output), ensure_ascii=False))
