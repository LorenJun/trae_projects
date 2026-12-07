"""Shared transaction and atomic replacement for mutable text facts."""
from pathlib import Path
import os
import tempfile

from storage._jsonio import json_transaction as text_transaction
from storage.frozen_inputs import snapshot_state, SnapshotInputError


def atomic_write_text(path, text, encoding="utf-8"):
    path = Path(path)
    state = snapshot_state()
    if state is not None:
        state["gaps"].append("write_during_inference:" + str(path))
        raise SnapshotInputError("frozen_inference_is_read_only")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".tmp.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding=encoding) as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
