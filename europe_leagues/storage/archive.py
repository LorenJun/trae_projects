"""模块说明：读写 prediction_archive.json 归档文件。"""

from __future__ import annotations

from typing import Any, Dict, Optional
from contextlib import contextmanager
from contextvars import ContextVar

from runtime.paths import get_default_paths
from ._jsonio import read_snapshot, commit_snapshot, safe_read_json

_report_reads = ContextVar("archive_report_reads", default=None)


@contextmanager
def archive_report_scope():
    """One atomically replaced JSON version per report; writers retain baselines."""
    if _report_reads.get() is not None:
        yield
        return
    token = _report_reads.set({})
    try:
        yield
    finally:
        _report_reads.reset(token)


class PredictionArchiveStore:
    def __init__(self, base_dir: Optional[str] = None):
        self.paths = get_default_paths(base_dir)
        self.path = self.paths.runtime_file('prediction_archive.json')

    def load(self) -> Dict[str, Dict[str, Any]]:
        cache = _report_reads.get()
        if cache is not None:
            key = str(self.path.resolve())
            if key not in cache:
                value = safe_read_json(self.path, {})
                cache[key] = value if isinstance(value, dict) else {}
            return cache[key]
        return read_snapshot(self.path)

    def save(self, archive: Dict[str, Dict[str, Any]]) -> None:
        if _report_reads.get() is not None:
            raise RuntimeError("archive_report_is_read_only")
        commit_snapshot(self.path, archive)
