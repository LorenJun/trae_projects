#!/usr/bin/env python3
"""Run unittest and persist its outcome before Python resource shutdown."""
import argparse
import hashlib
import json
import multiprocessing
from pathlib import Path
import sys
import subprocess
import threading
import time
import traceback
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runtime.processes import run_owned


def source_fingerprint(root=ROOT):
    """Hash the governed sources/configuration; generated reports are not source code."""
    root = Path(root)
    policy = json.loads((root / "config/source_layout.json").read_text())
    paths = set(root.glob("*.py")) | set((root / "config").glob("*.json"))
    for directory in policy["source_directories"]:
        paths.update((root / directory).rglob("*.py"))
    registry = root.parent / "agent_runtime_registry.py"
    if registry.is_file():
        paths.add(registry)
    values = {str(path.relative_to(root)) if path.is_relative_to(root) else
              "workspace/" + path.name: hashlib.sha256(path.read_bytes()).hexdigest()
              for path in sorted(paths) if path.is_file() and not path.is_symlink()}
    return {"sha256": hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest(),
            "files": len(values)}


def run(output, *, pattern="test_*.py"):
    started = time.monotonic()
    suite = unittest.defaultTestLoader.discover(".", pattern=pattern)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    frames = sys._current_frames()
    threads = [{"name": thread.name, "daemon": thread.daemon,
                "stack": traceback.format_stack(frames[thread.ident])
                if thread.ident in frames else []}
               for thread in threading.enumerate()
               if thread is not threading.current_thread()]
    children = [{"pid": child.pid, "name": child.name, "alive": child.is_alive()}
                for child in multiprocessing.active_children()]
    summary = {
        "tests": result.testsRun, "failures": len(result.failures),
        "errors": len(result.errors), "skipped": len(result.skipped),
        "seconds": round(time.monotonic() - started, 3),
        "failure_names": [test.id() for test, _ in result.failures],
        "error_names": [test.id() for test, _ in result.errors],
        "threads_at_suite_end": threads, "children_at_suite_end": children,
        "suite_successful": result.wasSuccessful(),
        "shutdown_verified": False,
    }
    Path(output).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    # Standard Python exit remains observable to the parent; never mask leaks with os._exit.
    return 0 if result.wasSuccessful() else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pattern", default="test_*.py")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--timeout", type=float, default=900)
    args = parser.parse_args()
    if args.worker:
        return run(args.output, pattern=args.pattern)
    tested_source = source_fingerprint()
    args.output.unlink(missing_ok=True)
    try:
        process = run_owned([sys.executable, "-B", str(Path(__file__).resolve()),
                             "--worker", "--output", str(args.output.resolve()),
                             "--pattern", args.pattern], timeout=args.timeout)
        summary = json.loads(args.output.read_text())
        summary["shutdown_verified"] = True
        summary["worker_returncode"] = process.returncode
        summary["owned_cleanup"] = process.owned_cleanup
        summary["tested_source"] = tested_source
        summary["source_stable"] = tested_source == source_fingerprint()
        summary["status"] = ("PASS" if process.returncode == 0 and summary["suite_successful"]
                             and summary["source_stable"]
                             and process.owned_cleanup["status"] == "complete" else "FAIL")
        returncode = 0 if summary["status"] == "PASS" else 1
    except subprocess.TimeoutExpired as exc:
        summary = json.loads(args.output.read_text()) if args.output.exists() else {}
        summary.update(status="TIMEOUT", shutdown_verified=False,
                       resource_shutdown_timeout=bool(summary.get("suite_successful")),
                       owned_cleanup=getattr(exc, "owned_cleanup", None),
                       timeout_seconds=args.timeout)
        returncode = 1
    args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return returncode


if __name__ == "__main__":
    raise SystemExit(main())
