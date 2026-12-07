"""Vault-local locking, durable publication and evidence validation."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading

_held = threading.local()


def safe_path(root, rel, prefix=None):
    path = Path(rel)
    if not isinstance(rel, str) or path.is_absolute() or ".." in path.parts or not path.parts:
        raise RuntimeError("unsafe_vault_path:" + str(rel))
    if prefix and not rel.startswith(prefix):
        raise RuntimeError("unexpected_vault_path:" + rel)
    target = root / path
    if any(p.is_symlink() for p in [target, *target.parents] if p != root.parent):
        raise RuntimeError("symlink_vault_path:" + rel)
    if not target.resolve().is_relative_to(root.resolve()):
        raise RuntimeError("escaped_vault_path:" + rel)
    return target


def sha_bytes(content):
    return hashlib.sha256(content).hexdigest()


def current_hash(path):
    return sha_bytes(path.read_bytes()) if path.is_file() else None


def atomic_write(path, content):
    data = content.encode("utf-8") if isinstance(content, str) else content
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.read_bytes() == data:
        return
    fd, name = tempfile.mkstemp(prefix="." + path.name + "-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        sync_directory(path.parent)
    finally:
        if Path(name).exists():
            Path(name).unlink()


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def maintenance_lock(root):
    key = str(root.resolve())
    held = getattr(_held, "roots", {})
    if key in held:
        yield
        return
    path = safe_path(root, "log/maintenance.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("vault_maintenance_busy; retry after current operation") from None
        _held.roots = {**held, key: True}
        try:
            yield
        finally:
            _held.roots = held
            fcntl.flock(stream, fcntl.LOCK_UN)


def recover(root):
    """Roll forward only when every target still has its old or planned hash."""
    journal = safe_path(root, "log/pending_build.json")
    if not journal.exists():
        return False
    plan = json.loads(journal.read_text(encoding="utf-8"))
    actions = plan["actions"]
    if not actions or actions[-1]["path"] != "manifest.json":
        raise RuntimeError("invalid_publication_journal")
    seen = set()
    for action in actions:
        rel = action["path"]
        if rel in seen or not (rel == "manifest.json" or (rel.startswith("wiki/") and rel.endswith(".md"))):
            raise RuntimeError("invalid_publication_target:" + rel)
        seen.add(rel)
        path = safe_path(root, rel)
        expected = sha_bytes(action["content"].encode()) if action["content"] is not None else None
        if expected != action["new"]:
            raise RuntimeError("invalid_publication_content:" + rel)
        if current_hash(path) not in (action["old"], action["new"]):
            raise RuntimeError("manual_edit_during_publication:" + rel)
    for action in actions:
        path = safe_path(root, action["path"])
        if current_hash(path) not in (action["old"], action["new"]):
            raise RuntimeError("manual_edit_during_publication:" + action["path"])
        if action["content"] is None:
            if path.exists():
                path.unlink()
                sync_directory(path.parent)
        else:
            atomic_write(path, action["content"])
        if current_hash(path) != action["new"]:
            raise RuntimeError("publication_hash_mismatch:" + action["path"])
    journal.unlink()
    sync_directory(journal.parent)
    return True


def publish(root, pages, manifest, old_pages, encoded):
    """Write a durable journal before touching generated pages; manifest commits last."""
    actions = []
    for rel in sorted(set(pages) | set(old_pages)):
        path = safe_path(root, rel, "wiki/")
        current = current_hash(path)
        if rel not in old_pages and path.exists():
            raise RuntimeError("unowned_generated_page:" + rel)
        if rel in old_pages and current not in (None, old_pages[rel]):
            raise RuntimeError("manual_edit_in_generated_page:" + rel)
        content = pages.get(rel)
        desired = sha_bytes(content.encode()) if content is not None else None
        if desired != current:
            actions.append({"path": rel, "old": current, "new": desired, "content": content})
    content = encoded(manifest) + "\n"
    actions.append({"path": "manifest.json", "old": current_hash(safe_path(root, "manifest.json")),
                    "new": sha_bytes(content.encode()), "content": content})
    atomic_write(safe_path(root, "log/pending_build.json"), encoded({"actions": actions}) + "\n")
    recover(root)


def validate(root, m, digest, parse_time, pattern_id, check_pages=True, check_layout=True):
    errors = []
    checks = {}
    try:
        if digest(m["source_stamp"]) != m["source_fingerprint"]:
            errors.append("source_stamp_hash")
        generated = parse_time(m["generated_at"])
        if generated is None:
            errors.append("invalid_generation_clock")
        for rel, sha in m["generated_pages"].items():
            path = safe_path(root, rel, "wiki/")
            if path.exists() and current_hash(path) != sha:
                errors.append("page_hash:" + rel)
            elif check_pages and not path.is_file():
                errors.append("missing_page:" + rel)
        if check_layout:
            expected = {"wiki/index.md", "wiki/gaps.md", "wiki/sources.md"}
            expected.update("wiki/cases/" + c["id"] + ".md" for c in m["cases"])
            expected.update("wiki/leagues/" + c["league"] + ".md" for c in m["cases"])
            expected.update("wiki/patterns/" + c["league"] + "/" + pattern_id(c) + ".md"
                            for c in m["cases"] if c["research_eligible"] and c["tags"])
            for rel in m.get("retired_pages", {}):
                safe_path(root, rel, "wiki/patterns/")
                if rel in expected:
                    errors.append("retired_page_is_active:" + rel)
                expected.add(rel)
            if expected != set(m["generated_pages"]):
                errors.append("generated_page_ownership_mismatch")
        ids = set()
        for c in m["cases"]:
            try:
                path = safe_path(root, c["raw"], "raw/records/")
                raw = json.loads(path.read_text(encoding="utf-8"))
                projection = {k: v for k, v in c.items() if k not in ("id", "raw", "knowledge_available_at")}
                if (raw["projection"] != projection or digest(projection) != raw["projection_sha256"]
                        or path.stem != raw["projection_sha256"]
                        or c["id"] != digest(c["source_key"])[:20]):
                    errors.append("case_raw_binding:" + c["id"])
                if c["id"] in ids:
                    errors.append("duplicate_case_id:" + c["id"])
                ids.add(c["id"])
                if m["source_stamp"]["archive_records"].get(c["source_key"]) != c["source_record_sha256"]:
                    errors.append("archive_record_binding:" + c["id"])
                clock = parse_time(c["knowledge_available_at"])
                if clock is None or generated is None:
                    errors.append("invalid_knowledge_clock:" + c["id"])
                elif clock > generated:
                    errors.append("future_knowledge_clock:" + c["id"])
                if raw["knowledge_available_at"] != c["knowledge_available_at"]:
                    errors.append("knowledge_clock:" + c["id"])
                if c["research_eligible"] and (not c["three_market_gate"]["passed"]
                        or c["result_status"] != "verified" or not c["review"].get("available")
                        or c["outcome"] not in ("home", "draw", "away") or not c["tags"]):
                    errors.append("research_eligibility:" + c["id"])
                if c["prematch_eligible"] and (not c["research_eligible"] or c["gaps"]
                        or c["clock_status"] != "verified_prematch"
                        or c["market_metadata"].get("identity_verified") is not True
                        or parse_time(c["date"]) is None):
                    errors.append("prematch_eligibility:" + c["id"])
            except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
                errors.append("invalid_case:" + str(c.get("id")) + ":" + str(exc))
        fixtures = [(c["league"], c["date"], c["source_fields"].get("external_match_id"))
                    for c in m["cases"] if c["research_eligible"]]
        if len(fixtures) != len(set(fixtures)):
            errors.append("duplicate_statistical_fixture")
        documents = {}
        for d in m["documents"]:
            path = safe_path(root, d["raw"], "raw/documents/")
            if current_hash(path) != d["sha256"] or path.stem != d["sha256"]:
                errors.append("document_hash:" + d["path"])
            if d["path"] in documents:
                errors.append("duplicate_document:" + d["path"])
            documents[d["path"]] = d["sha256"]
        if documents != m["source_stamp"]["documents"]:
            errors.append("document_source_binding")
        checks = {
            "archive_cases": len(m["cases"]), "research_cases": len(fixtures),
            "prematch_cases": sum(c["prematch_eligible"] for c in m["cases"]),
            "pattern_pages": len({(c["league"], pattern_id(c)) for c in m["cases"]
                                  if c["research_eligible"] and c["tags"]}),
            "leagues": len({c["league"] for c in m["cases"]}),
            "source_documents": len(documents),
            "duplicate_versions_excluded": sum("duplicate_fixture_version" in c["gaps"] for c in m["cases"]),
        }
        if "retired_pages" in m:
            checks["retired_pattern_pages"] = len(m["retired_pages"])
        for key, value in checks.items():
            if m["summary"].get(key) != value:
                errors.append("count_mismatch:" + key)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        errors.append("invalid_manifest:" + str(exc))
    return errors, checks
