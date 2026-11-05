"""显式文件读取适配；线程/异步任务通过 ContextVar 隔离，不修改全局 open。"""
import builtins
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from functools import wraps
from io import BytesIO, StringIO
from pathlib import Path

_active = ContextVar("prediction_frozen_inputs", default=None)
_reads = ContextVar("prediction_observed_reads", default=None)
_run_contexts = ContextVar("prediction_run_contexts", default=None)


def manage_run_context(context):
    """延迟开启只读阶段；正常结束或最外层异常退出均关闭上下文。"""
    owner = _run_contexts.get()
    if owner is None:
        raise RuntimeError("isolated_run_required")
    scope = ExitStack()
    owner.callback(scope.close)
    return scope.enter_context(context), scope.close


@contextmanager
def observe_reads():
    token, state, parent = begin_read_observation()
    try:
        yield state
    finally:
        end_read_observation(token, state, parent)


def begin_read_observation():
    state = {"files": {}, "gaps": []}
    parent = _reads.get()
    return _reads.set(state), state, parent


def end_read_observation(token, state, parent):
    _reads.reset(token)
    if parent is not None:
        for name, entry in state["files"].items():
            previous = parent["files"].get(name)
            if previous and previous["sha256"] != entry["sha256"]:
                parent["gaps"].append("input_changed_during_transform")
            parent["files"][name] = entry
        parent["gaps"].extend(state["gaps"])


def observed_reads():
    return _reads.get()


def _observe(path, data):
    import hashlib
    state = _reads.get()
    if state is not None:
        name = str(Path(path).resolve())
        fingerprint = hashlib.sha256(data).hexdigest()
        previous = state["files"].get(name)
        if previous and previous["sha256"] != fingerprint:
            state["gaps"].append("input_changed_during_transform")
        state["files"][name] = {"sha256": fingerprint, "byte_length": len(data),
                                "available_at": None, "availability": "unbound_file_observation"}


class SnapshotInputError(OSError):
    pass


def isolated_run(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        token = _active.set(None)
        read_token = _reads.set(None)
        stack = ExitStack()
        stack_token = _run_contexts.set(stack)
        try:
            return function(*args, **kwargs)
        finally:
            try:
                stack.close()
            finally:
                _run_contexts.reset(stack_token)
                _reads.reset(read_token)
                _active.reset(token)
    return wrapped


def bind_snapshot(frozen):
    by_path = {str(Path(item["source_path"]).resolve()): item
               for item in frozen["snapshot"]["files"].values()}
    # 基目录从显式run属性取得；旧调用没有基目录时关闭逐场模型资格。
    _active.set({"files": by_path, "gaps": [], "snapshot_id": frozen["record_id"],
                 "base_dir": frozen.get("base_dir"),
                 "run_as_of": frozen["snapshot"]["run_as_of"]})


def release_snapshot():
    state = _active.get()
    _active.set(None)
    return state


def snapshot_state():
    return _active.get()


def open(file, mode="r", *args, **kwargs):
    state = _active.get()
    if state is None or isinstance(file, int):
        trace = _reads.get()
        if trace is not None and not isinstance(file, int):
            if any(marker in mode for marker in ("w", "a", "x", "+")):
                trace["gaps"].append("write_during_transform")
                raise SnapshotInputError("observed_transform_is_read_only")
            with builtins.open(file, "rb") as stream:
                data = stream.read()
            _observe(file, data)
            if "b" in mode:
                return BytesIO(data)
            # 与文本open默认universal-newline语义一致；散列仍计算原字节。
            from io import TextIOWrapper
            return TextIOWrapper(BytesIO(data), encoding=kwargs.get("encoding") or (args[1] if len(args) > 1 else None),
                                 errors=kwargs.get("errors"), newline=kwargs.get("newline"))
        return builtins.open(file, mode, *args, **kwargs)
    if any(marker in mode for marker in ("w", "a", "x", "+")):
        state["gaps"].append("write_during_inference:" + str(file))
        raise SnapshotInputError("frozen_inference_is_read_only")
    path = str(Path(file).resolve())
    item = state["files"].get(path)
    if item is None:
        state["gaps"].append("input_not_frozen:" + path)
        raise SnapshotInputError("input_not_frozen")
    _observe(path, item["text"].encode("utf-8"))
    if "b" in mode:
        return BytesIO(item["text"].encode("utf-8"))
    return StringIO(item["text"])


def read_text(path, encoding="utf-8"):
    with open(path, "r", encoding=encoding) as stream:
        return stream.read()


def read_bytes(path):
    with open(path, "rb") as stream:
        return stream.read()


def exists(path):
    state = _active.get()
    return str(Path(path).resolve()) in state["files"] if state else Path(path).exists()


def is_dir(path):
    state = _active.get()
    if state is None:
        return Path(path).is_dir()
    prefix = str(Path(path).resolve()) + "/"
    return any(name.startswith(prefix) for name in state["files"])


def glob(pattern):
    state = _active.get()
    if state is None:
        from glob import glob as file_glob
        return file_glob(pattern)
    return sorted(name for name in state["files"] if Path(name).match(pattern))


def listdir(path):
    state = _active.get()
    if state is None:
        import os
        return os.listdir(path)
    root = Path(path).resolve()
    return sorted({Path(name).relative_to(root).parts[0] for name in state["files"]
                   if Path(name).is_relative_to(root) and Path(name) != root})
