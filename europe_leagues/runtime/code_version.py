"""Verify local executable sources before predictions; restart through entry boundaries."""
import functools
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid
from datetime import datetime, timezone

from runtime.prediction_progress import stage

ROOT = Path(__file__).resolve().parents[1]

# A fresh, never-written cache namespace prevents timestamp-valid old .pyc reuse.
sys.dont_write_bytecode = True
sys.pycache_prefix = str(Path(tempfile.gettempdir()) / ("prediction-source-" + uuid.uuid4().hex))

class SourceChanged(BaseException):
    """Must escape broad prediction fallback handlers and unwind owned resources."""

    def __init__(self, changed):
        self.changed = changed
        super().__init__("prediction_source_changed:" + ",".join(changed))


def source_hashes(root):
    """Hash governed Python/config/wrapper files, excluding tests and runtime data."""
    root = Path(root).resolve()
    policy_path = root / "config/source_layout.json"
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    excluded = set(policy.get("excluded_directories", [])) | {"__pycache__"}
    paths = set(root.glob("*.py")) | set((root / "config").glob("*.json"))
    for directory in policy["source_directories"]:
        paths.update(p for p in (root / directory).rglob("*.py")
                     if not excluded.intersection(p.relative_to(root).parts))
    paths.update(root / name for name in policy.get("scheduler_wrappers", {}))
    paths.update((root / name).resolve() for name in policy.get("repository_support", [])
                 if Path(name).suffix in {".py", ".sh", ".md", ".txt"})
    paths.add(policy_path)
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)
            if not p.name.startswith("test_") and not p.name.endswith("_test.py")}


class CodeVersionGuard:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.loaded_sources = source_hashes(self.root)
        self.sha256 = hashlib.sha256(json.dumps(
            self.loaded_sources, sort_keys=True).encode()).hexdigest()

    def check(self, scope):
        current = source_hashes(self.root)
        changed = [p for p in sorted(current.keys() | self.loaded_sources.keys())
                   if current.get(p) != self.loaded_sources.get(p)]
        if changed:
            stage("code_version_changed", scope=scope, changed_files=changed,
                  loaded_sha256=self.sha256)
            raise SourceChanged(changed)
        evidence = {"status": "current", "sha256": self.sha256,
                    "files": len(current), "pid": os.getpid(),
                    "checked_at": datetime.now(timezone.utc).isoformat()}
        stage("code_version_verified", scope=scope, **evidence)
        return evidence


# Imported before business modules by the official CLI and scheduler.
GUARD = CodeVersionGuard(ROOT)


def require_current_code(scope):
    return GUARD.check(scope)


def verified_prediction(function):
    @functools.wraps(function)
    def call(*args, **kwargs):
        require_current_code(function.__qualname__ + ":before")
        result = function(*args, **kwargs)
        evidence = require_current_code(function.__qualname__ + ":after")
        if isinstance(result, dict):
            result["code_version"] = evidence
        return result
    return call


def run_entrypoint(function):
    """Re-exec only after stack unwinding releases browser batches and scheduler locks."""
    entry_script = str(Path(sys.argv[0]).resolve())
    try:
        return function()
    except SourceChanged as exc:
        attempts = int(os.environ.get("PREDICT_CODE_RESTART_COUNT", "0"))
        if attempts >= 3:
            stage("code_version_restart_blocked", changed_files=exc.changed,
                  reason="code_update_restart_budget_exhausted")
            raise SystemExit(75)
        stage("code_version_restart", changed_files=exc.changed, attempt=attempts + 1)
        os.environ["PREDICT_CODE_RESTART_COUNT"] = str(attempts + 1)
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
        os.execv(sys.executable, [sys.executable, "-B", entry_script, *sys.argv[1:]])
