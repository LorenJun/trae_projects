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
        from .sot_persistence import SotPersistenceFacade
        from storage.frozen_inputs import snapshot_state
        if snapshot_state() is not None:
            payload = safe_read_json(self.path, {})
            return payload if isinstance(payload, dict) else {}
        facade = SotPersistenceFacade(self.paths.base_dir)
        state = facade.load_state()
        if state.sqlite_primary:
            key = f"sqlite:{state.database}:{state.updated_at}"
            cache = _report_reads.get()
            if cache is not None:
                if key not in cache:
                    cache[key] = facade.load_archive_view()
                return cache[key]
            from ._jsonio import JsonSnapshot
            return JsonSnapshot(facade.load_archive_view())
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
        from .sot_persistence import SotPersistenceFacade
        if SotPersistenceFacade(self.paths.base_dir).load_state().sqlite_primary:
            raise RuntimeError("sqlite_primary_requires_explicit_metadata_revision_or_export")
        commit_snapshot(self.path, archive)

    def save_metadata(self, archive: Dict[str, Dict[str, Any]]) -> None:
        """Append display metadata revisions; never rewrite frozen decisions."""
        if _report_reads.get() is not None:
            raise RuntimeError("archive_report_is_read_only")
        from .sot_persistence import SotPersistenceFacade
        facade = SotPersistenceFacade(self.paths.base_dir)
        if facade.load_state().sqlite_primary:
            facade.revise_archive_metadata(archive)
        else:
            self.save(archive)


def archive_source_bytes(base_dir=None, *, archive_path=None):
    """Return the authoritative archive, preserving frozen replay file reads."""
    from .sot_persistence import SotPersistenceFacade
    from .sot_store import canonical_json
    from storage.frozen_inputs import read_bytes, snapshot_state, exists
    if base_dir is None and archive_path is not None:
        from pathlib import Path
        path = Path(archive_path)
        if path.parent.name == "runtime" and path.parent.parent.name == ".okooo-scraper":
            base_dir = path.parent.parent.parent
        else:
            return read_bytes(path) if exists(path) else b"{}"
    store = PredictionArchiveStore(base_dir)
    if snapshot_state() is None and SotPersistenceFacade(store.paths.base_dir).load_state().sqlite_primary:
        return canonical_json(store.load()).encode("utf-8")
    path = archive_path or store.path
    return read_bytes(path) if exists(path) else b"{}"
