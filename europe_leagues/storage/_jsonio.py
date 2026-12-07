"""模块说明：Store 层共享的 JSON 读写工具。

提供：
- atomic_write_json：写临时文件 + os.replace 原子替换，避免写到一半进程被杀
  导致 JSON 截断损坏。
- safe_read_json：解析失败时不静默丢数据，而是把损坏文件备份为 .corrupt
  并记录 error 日志，再返回默认值，便于事后排查与恢复。
"""

from __future__ import annotations

import json
import logging
import os
import fcntl
import tempfile
import threading
from copy import deepcopy
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from storage.frozen_inputs import read_text, snapshot_state, SnapshotInputError

logger = logging.getLogger(__name__)
_locks = {}
_locks_guard = threading.Lock()
_held = threading.local()


class JsonSnapshot(dict):
    """Keep the read baseline so a stale writer commits only its own changes."""
    def __init__(self, value):
        super().__init__(value)
        self.baseline = deepcopy(value)


@contextmanager
def json_transaction(path):
    name = str(Path(path).resolve())
    with _locks_guard:
        lock = _locks.setdefault(name, threading.RLock())
    with lock:
        held = getattr(_held, "paths", set())
        if name in held:
            yield
            return
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(name + ".lock", "a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            _held.paths = held | {name}
            try:
                yield
            finally:
                _held.paths = held
                fcntl.flock(stream, fcntl.LOCK_UN)


def read_snapshot(path):
    with json_transaction(path):
        value = safe_read_json(Path(path), {})
        return JsonSnapshot(value if isinstance(value, dict) else {})


def _merge_changes(current, baseline, proposed):
    merged = deepcopy(current)
    for key in baseline.keys() - proposed.keys():
        if current.get(key) == baseline[key]:
            merged.pop(key, None)
    for key, value in proposed.items():
        if key in baseline and value == baseline[key]:
            continue
        # Certification is write-once even when two predictors read no version.
        if key == "prematch_prediction" and current.get(key):
            continue
        if all(isinstance(v, dict) for v in (current.get(key), baseline.get(key, {}), value)):
            merged[key] = _merge_changes(current[key], baseline.get(key, {}), value)
        elif (
            key == "status"
            and current.get(key) == "completed"
            and value != "completed"
            and not proposed.get("completed_status_reset_reason")
        ):
            continue
        else:
            merged[key] = deepcopy(value)
    return merged


def commit_snapshot(path, payload):
    with json_transaction(path):
        current = safe_read_json(Path(path), {})
        baseline = getattr(payload, "baseline", {})
        merged = _merge_changes(current, baseline, payload)
        atomic_write_json(Path(path), merged)
        if isinstance(payload, JsonSnapshot):
            payload.clear()
            payload.update(deepcopy(merged))
            payload.baseline = deepcopy(merged)


def safe_read_json(path: Path, default: Any) -> Any:
    if snapshot_state() is not None:
        return _safe_read_json(path, default)
    with json_transaction(path):
        return _safe_read_json(path, default)


def _safe_read_json(path: Path, default: Any) -> Any:
    """读取 JSON；文件不存在返回 default；损坏时备份并告警后返回 default。"""
    from storage.frozen_inputs import exists
    if not exists(path):
        return default
    try:
        return json.loads(read_text(path, encoding='utf-8'))
    except SnapshotInputError:
        raise
    except Exception as exc:
        if snapshot_state() is not None:
            raise SnapshotInputError("frozen_json_invalid") from exc
        # 不静默吞掉：备份损坏文件并记录，避免后续 save 用空数据覆盖造成永久丢失
        try:
            backup = path.with_suffix(path.suffix + '.corrupt')
            os.replace(str(path), str(backup))
            logger.error('JSON 文件损坏，已备份至 %s: %s', backup, exc)
        except Exception as backup_exc:
            logger.error('JSON 文件损坏且备份失败 %s: %s (备份错误: %s)', path, exc, backup_exc)
        return default


def atomic_write_json(path: Path, payload: Any) -> None:
    """原子写 JSON：先写同目录临时文件，再 os.replace 替换目标。"""
    state = snapshot_state()
    if state is not None:
        state["gaps"].append("write_during_inference:" + str(path))
        raise SnapshotInputError("frozen_inference_is_read_only")
    with json_transaction(path):
        _atomic_write_json(path, payload)


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    fd, name = tempfile.mkstemp(prefix=path.name + ".tmp.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, str(path))
    finally:
        if os.path.exists(name):
            os.unlink(name)
