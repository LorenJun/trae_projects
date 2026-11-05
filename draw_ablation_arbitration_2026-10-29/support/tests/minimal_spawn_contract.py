"""Isolate the existing archive contract from unrelated inference imports."""
import json
import multiprocessing
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, "/Users/bytedance/trae_projects/europe_leagues")
from storage import PredictionArchiveStore


def commit(root, key, barrier, measurements):
    started = time.monotonic()
    archive = PredictionArchiveStore(root).load()
    archive[key] = {"prediction": "平局"}
    measurements.put({"worker": key, "ready_at": time.monotonic()})
    barrier.wait(timeout=10)
    PredictionArchiveStore(root).save(archive)
    measurements.put({"worker": key, "elapsed_after_entry": time.monotonic()-started})


if __name__ == "__main__":
    context = multiprocessing.get_context("spawn")
    with tempfile.TemporaryDirectory(prefix="archive-contract-") as root:
        barrier = context.Barrier(3)
        measurements = context.Queue()
        processes = [context.Process(target=commit, args=(root, key, barrier, measurements))
                     for key in ("a", "b")]
        started = time.monotonic()
        for process in processes:
            process.start()
        try:
            barrier.wait(timeout=10)
            for process in processes:
                process.join(timeout=10)
                assert process.exitcode == 0, process.exitcode
            result = PredictionArchiveStore(root).load()
            assert set(result) == {"a", "b"}, result
            records = [measurements.get(timeout=2) for _ in range(4)]
            payload = {
                "passed": True, "entries": sorted(result), "timeout_unchanged_seconds": 10,
                "total_seconds": time.monotonic()-started,
                "measurements": records,
                "scope": "Same storage contract with minimal spawn module; does not replace original full-suite error.",
            }
            Path("/tmp/archive_concurrency_evidence_20261029.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2))
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        finally:
            for process in processes:
                if process.is_alive():
                    process.terminate()
                    process.join(timeout=2)
