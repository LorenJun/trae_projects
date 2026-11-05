"""临时 Unix socket PostgreSQL 集成审计；不开放 TCP、不修改正式事实源。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from storage.backup import backup_ledger
from storage.postgres_revisions import PostgresRevisionRepository, import_verified_backup
from storage.revisions import RevisionConflict, RevisionRepository


def audit(pg_bin, output):
    import psycopg
    from psycopg.conninfo import make_conninfo
    pg_bin, output = Path(pg_bin).resolve(), Path(output)
    started, checks = time.monotonic(), {}
    report = {"status": "RUNNING", "checks": checks, "sot_switched": False,
              "tcp_listener": False, "real_source_imported": False}
    output.parent.mkdir(parents=True, exist_ok=True)

    def command(name, *args):
        subprocess.run([str(pg_bin / name), *map(str, args)], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
                       env={"PATH": os.defpath, "LC_ALL": "en_US.UTF-8",
                            "LANG": "en_US.UTF-8", "TZ": "UTC", "PGTZ": "UTC"})

    def save():
        temporary = output.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        temporary.replace(output)

    save()
    try:
        with TemporaryDirectory(prefix=".pg-audit-", dir=ROOT.parent) as workspace:
            scratch, running = Path(workspace), False
            data = scratch / "data"
            socket_options = "-h '' -c timezone=UTC -c log_timezone=UTC -k " + str(scratch)
            dsn = make_conninfo(host=str(scratch), user=getpass.getuser(), dbname="postgres")
            try:
                command("initdb", "-D", data, "--auth=trust", "--encoding=UTF8", "--no-locale")
                command("pg_ctl", "-D", data, "-l", scratch / "server.log",
                        "-o", socket_options, "-w", "start")
                running = True
                repository = PostgresRevisionRepository(dsn)
                repository.initialize()
                repository.initialize()
                checks["initialize_reentrant"] = True
                original = repository.append("result", "match", {"score": "1-0"}, idempotency_key="one")
                if repository.append("result", "match", {"score": "1-0"}, idempotency_key="one") != original:
                    raise ValueError("postgres_idempotency_mismatch")
                try:
                    repository.append("result", "match", {"score": "2-0"}, idempotency_key="one")
                except RevisionConflict:
                    checks["idempotency_conflict_rejected"] = True
                else:
                    raise ValueError("postgres_changed_idempotency_accepted")
                with ThreadPoolExecutor(max_workers=8) as pool:
                    rows = list(pool.map(lambda index: repository.append(
                        "load", "shared", {"index": index}, idempotency_key=str(index)), range(48)))
                if sorted(row["revision"] for row in rows) != list(range(1, 49)):
                    raise ValueError("postgres_concurrent_revision_gap")
                if len(repository.history("load", "shared")) != 48:
                    raise ValueError("postgres_history_count_mismatch")
                checks["concurrent_48_appends"] = True
                try:
                    with repository.transaction() as connection:
                        repository.append_in_transaction(connection, "rollback", "one", {"v": 1})
                        raise RuntimeError("transaction interrupted")
                except RuntimeError:
                    pass
                if repository.list_records("rollback"):
                    raise ValueError("postgres_failed_transaction_persisted")
                checks["transaction_rollback"] = True
                for name, sql in (("update", "UPDATE revisions SET entity='changed'"),
                                  ("delete", "DELETE FROM revisions"), ("truncate", "TRUNCATE revisions")):
                    try:
                        with repository.transaction() as connection:
                            connection.execute(sql)
                    except psycopg.Error as exc:
                        if "immutable_revision" not in str(exc):
                            raise
                        checks["immutable_" + name] = True
                    else:
                        raise ValueError("postgres_revision_mutation_accepted")
                saved = repository.get_record(original["record_id"])
                command("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")
                running = False
                command("pg_ctl", "-D", data, "-l", scratch / "server.log",
                        "-o", socket_options, "-w", "start")
                running = True
                if PostgresRevisionRepository(dsn).get_record(original["record_id"]) != saved:
                    raise ValueError("postgres_restart_revision_changed")
                checks["restart_preserves_recorded_time"] = True
                with psycopg.connect(dsn, autocommit=True) as connection:
                    connection.execute("CREATE DATABASE shadow_import")
                shadow = PostgresRevisionRepository(make_conninfo(
                    host=str(scratch), user=getpass.getuser(), dbname="shadow_import"))
                shadow.initialize()
                sqlite_root = scratch / "sqlite_fixture"
                source = RevisionRepository(sqlite_root)
                references = [source.append("result", "match", {"score": score})
                              for score in ("1-0", "1-1", "2-1")]
                from storage.input_objects import store_input_object, load_input_object
                with source.transaction() as connection:
                    content = store_input_object(source, "中文原文\n", connection=connection)
                backup = scratch / "fixture.sqlite3"
                backup_ledger(sqlite_root, backup)
                first, second = import_verified_backup(backup, shadow), import_verified_backup(backup, shadow)
                if first != second or first["records"] != 4:
                    raise ValueError("postgres_import_reentry_mismatch")
                for reference in references:
                    if source.get_record(reference["record_id"]) != shadow.get_record(reference["record_id"]):
                        raise ValueError("postgres_import_revision_changed")
                if load_input_object(shadow, content) != "中文原文\n":
                    raise ValueError("postgres_import_content_changed")
                checks["sqlite_import_reentry_full_comparison"] = True
                checks["compressed_object_roundtrip"] = True
                report["server_version"] = subprocess.check_output(
                    [str(pg_bin / "postgres"), "--version"], text=True).strip()
            except Exception:
                log = scratch / "server.log"
                if log.is_file():
                    diagnostic = log.read_text(errors="replace").replace(str(scratch), "<scratch>")
                    output.with_suffix(".diagnostic.log").write_text(diagnostic)
                raise
            finally:
                if running or (data / "postmaster.pid").is_file():
                    command("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")
        report.update(status="PASS", scratch_removed=True)
    except Exception as exc:
        report.update(status="FAIL", error_type=type(exc).__name__)
        diagnostic = output.with_suffix(".diagnostic.log")
        if (not checks and isinstance(exc, subprocess.CalledProcessError) and diagnostic.is_file()
                and "postmaster became multithreaded during startup" in diagnostic.read_text()):
            report.update(status="BLOCKED", reason="postgres_macos_startup_multithreaded")
        raise
    finally:
        report["seconds"] = round(time.monotonic() - started, 3)
        save()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    print(json.dumps(audit(arguments.pg_bin, arguments.output), ensure_ascii=False))
