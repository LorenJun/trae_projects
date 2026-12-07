#!/usr/bin/env python3
"""Export the working tree, including ignored data, and verify archive bytes."""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import stat
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".venv", "venv", "venv_browser", "node_modules", "__pycache__",
             ".browser", ".chrome_remote_profile", "chrome_profile",
             "browser_profile", ".cache",
             "migration_delivery"}
SKIP_TOOL_DIRS = {".claude", ".codex", ".cursor", ".gemini", ".opencode",
                  ".ttadk", ".coco", ".tmates", ".gdpa", "._agent"}
SKIP_FILES = {".DS_Store", ".mcp.json", "mcp.json"}


def digest_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root):
    entries, excluded = [], []
    for directory, children, files in os.walk(root, followlinks=False):
        base = Path(directory)
        for name in list(children):
            path = base / name
            relative = path.relative_to(root).as_posix()
            if name in SKIP_DIRS | SKIP_TOOL_DIRS or name.startswith("manual_browser_"):
                children.remove(name)
                excluded.append(relative + "/")
            elif path.is_symlink():
                children.remove(name)
                entries.append(path)
        children.sort()
        for name in sorted(files):
            path = base / name
            if (name in SKIP_FILES or name.endswith((".pyc", ".pyo", ".log", ".log.old"))
                    or (not path.is_symlink() and
                        (name.endswith(("-wal", "-shm", "-journal")) or
                         not stat.S_ISREG(path.stat().st_mode)))):
                excluded.append(path.relative_to(root).as_posix())
            else:
                entries.append(path)
    return sorted(entries), sorted(excluded)


class HashedReader:
    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, size=-1):
        data = self.stream.read(size)
        self.digest.update(data)
        return data


def sqlite_backup(source, target):
    started = time.monotonic()

    def progress(status, remaining, total):
        if time.monotonic() - started > 900:
            raise TimeoutError("sqlite_backup_timeout:" + source.name)

    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=30) as src:
        with sqlite3.connect(target) as dst:
            src.backup(dst, pages=4096, progress=progress, sleep=0.05)
            result = dst.execute("PRAGMA quick_check").fetchall()
            if result != [("ok",)]:
                raise RuntimeError("sqlite_quick_check_failed:" + source.name)
            dst.execute("PRAGMA journal_mode=DELETE")
    return {"method": "sqlite_online_backup", "quick_check": "ok",
            "completed_at": datetime.now(timezone.utc).isoformat()}


def export(root, output):
    root, output = root.resolve(), output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive = output / f"project_mac_{stamp}.tar.gz"
    partial = archive.with_suffix(".partial")
    entries, excluded = inventory(root)
    manifest = {"schema": 1, "source_root": str(root),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "sqlite_consistency": "Each database has its own consistent snapshot; not a global transaction.",
                "excluded": excluded, "files": {}, "external_symlinks": []}
    try:
        with tempfile.TemporaryDirectory(prefix="mac-migration-db-") as temporary:
            with partial.open("xb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=1) as zipped:
                with tarfile.open(fileobj=zipped, mode="w|", dereference=False) as tar:
                    for index, path in enumerate(entries):
                        relative = path.relative_to(root).as_posix()
                        if path.is_symlink():
                            link = os.readlink(path)
                            info = tar.gettarinfo(str(path), arcname="trae_projects/" + relative)
                            # Internal absolute links become portable without changing linked content.
                            try:
                                target = path.resolve(strict=True)
                                target.relative_to(root)
                            except (ValueError, FileNotFoundError, RuntimeError):
                                manifest["external_symlinks"].append(relative)
                            else:
                                link = os.path.relpath(target, path.parent)
                            info.linkname = link
                            tar.addfile(info)
                            manifest["files"][relative] = {"type": "symlink", "target": link}
                            continue
                        source = path
                        record = {}
                        with path.open("rb") as probe:
                            is_db = probe.read(16) == b"SQLite format 3\x00"
                        if is_db:
                            source = Path(temporary) / "snapshot.sqlite3"
                            print("SQLite backup: " + relative, flush=True)
                            record["database"] = sqlite_backup(path, source)
                        before = source.stat()
                        info = tar.gettarinfo(str(source), arcname="trae_projects/" + relative)
                        info.mode = stat.S_IMODE(path.stat().st_mode)
                        with source.open("rb") as stream:
                            reader = HashedReader(stream)
                            tar.addfile(info, reader)
                        after = source.stat()
                        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                            raise RuntimeError("file_changed_during_export:" + relative)
                        record.update(type="file", size=info.size, sha256=reader.digest.hexdigest())
                        manifest["files"][relative] = record
                        if is_db:
                            source.unlink()
                        if index % 500 == 0:
                            print(f"Archived {index + 1}/{len(entries)} files", flush=True)
                    encoded = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
                    info = tarfile.TarInfo("MIGRATION_MANIFEST.json")
                    info.size = len(encoded)
                    tar.addfile(info, io.BytesIO(encoded))
        partial.rename(archive)
        archive.with_name(archive.name + ".sha256").write_text(
            digest_file(archive) + "  " + archive.name + "\n")
        (output / "MIGRATION_MANIFEST.json").write_bytes(encoded)
        print(json.dumps({"archive": str(archive), "files": len(manifest["files"]),
                          "bytes": archive.stat().st_size,
                          "external_symlinks": manifest["external_symlinks"]}, ensure_ascii=False), flush=True)
        return archive
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


def verify_archive(archive):
    seen, manifest = {}, None
    with tarfile.open(archive, "r|gz") as tar:
        for item in tar:
            if item.name == "MIGRATION_MANIFEST.json":
                manifest = json.load(tar.extractfile(item))
            elif item.name.startswith("trae_projects/"):
                name = item.name.removeprefix("trae_projects/")
                if name in seen:
                    raise RuntimeError("duplicate_archive_member:" + name)
                if item.issym():
                    seen[name] = {"type": "symlink", "target": item.linkname}
                elif item.isfile():
                    stream = tar.extractfile(item)
                    seen[name] = {"type": "file", "size": item.size,
                                  "sha256": hashlib.file_digest(stream, "sha256").hexdigest()}
                else:
                    raise RuntimeError("unexpected_archive_member:" + name)
    if manifest is None or set(seen) != set(manifest["files"]):
        raise RuntimeError("manifest_members_mismatch")
    for name, actual in seen.items():
        if any(manifest["files"][name].get(key) != value for key, value in actual.items()):
            raise RuntimeError("archive_content_mismatch:" + name)
    checksum = archive.with_name(archive.name + ".sha256")
    if not checksum.is_file() or checksum.read_text().split()[0] != digest_file(archive):
        raise RuntimeError("archive_checksum_mismatch")
    report = {"status": "PASS", "archive": archive.name, "verified_files": len(seen),
              "sqlite_backups": sum("database" in item for item in manifest["files"].values()),
              "external_symlinks": manifest["external_symlinks"]}
    archive.with_name(archive.name + ".verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    exporter = sub.add_parser("export")
    exporter.add_argument("--root", type=Path, default=ROOT)
    exporter.add_argument("--output", type=Path, default=ROOT / "migration_delivery")
    verifier = sub.add_parser("verify")
    verifier.add_argument("archive", type=Path)
    args = parser.parse_args()
    if args.command == "export":
        export(args.root, args.output)
    else:
        verify_archive(args.archive.resolve())


if __name__ == "__main__":
    main()
