"""Small inherited deadline and stage trace for bounded live prediction."""
import json
import os
import sys
import time
from datetime import datetime, timezone


def remaining_seconds(default, *, reserve=0):
    raw = os.environ.get("PREDICT_DEADLINE_MONOTONIC")
    if not raw:
        return default
    remaining = float(raw) - time.monotonic() - reserve
    if remaining <= 0:
        raise TimeoutError("prediction_deadline_exhausted")
    return min(default, remaining)


def stage(name, **details):
    event = {"stage": name, "pid": os.getpid(),
             "at": datetime.now(timezone.utc).isoformat(), **details}
    line = json.dumps(event, ensure_ascii=False)
    print("[prediction_stage] " + line, file=sys.stderr, flush=True)
    path = os.environ.get("PREDICT_TRACE_PATH")
    if path:
        try:
            with open(path, "a", encoding="utf-8") as stream:
                stream.write(line + "\n")
        except OSError:
            pass
