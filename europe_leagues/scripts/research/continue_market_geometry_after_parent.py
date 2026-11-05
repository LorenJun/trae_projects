"""第153轮内核事件接续；第152轮完整复读通过后才冻结和拟合。"""
import json
import os
from pathlib import Path
import select
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_geometry_models import raw_sources

WAITING = [WORK / name for name in (
    "change_direction_round152_pipeline_2026-11-01.json",
    "change_direction_round152_report_readback_2026-11-01.json",
    "change_direction_round153_model_preflight_2026-11-01.json",
    "change_direction_round153_eligibility_2026-11-01.json",
    "change_direction_round153_pipeline_preflight_2026-11-01.md")]


def readiness():
    if WAITING[0].exists() and load(WAITING[0])["status"] == "FAILED":
        raise RuntimeError("parent152_pipeline_failed_no153_fit")
    if not all(path.exists() for path in WAITING):
        return False
    state, report, preflight, eligibility = (load(path) for path in WAITING[:4])
    if state["status"] != "PASS":
        return False
    assert state["stage"] == "complete"
    assert report["status"] == "PASS_REPORT_AND_FINAL_SOURCE_READBACK"
    assert preflight["status"] == "PASS_GEOMETRY_PREQUENTIAL_MODEL_SYNTHETIC_ONLY"
    assert eligibility["status"] == "PASS_GEOMETRY_IDENTITY_ELIGIBILITY_NO_FIT"
    if max(report["candidate_best_hits"], report["historical_best_hits"]) >= 168:
        print("PARENT152_REACHED_THRESHOLD_REQUIRES_GOAL_COMPLETION_AUDIT", flush=True)
        return "parent_goal"
    hashes_readback(raw_sources())
    return True


def execute():
    assert not (WORK / "change_direction_round153_pipeline_2026-11-01.json").exists()
    fd = os.open(WORK, os.O_RDONLY)
    queue = select.kqueue()
    queue.control([select.kevent(
        fd, filter=select.KQ_FILTER_VNODE, flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
        fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_EXTEND | select.KQ_NOTE_RENAME)], 0, 0)
    watched = {}
    print("WAIT153_PARENT_COMPLETE_KERNEL_EVENTS_ONLY", flush=True)
    try:
        while True:
            for path in WAITING:
                if path.exists() and path not in watched:
                    file_fd = os.open(path, os.O_RDONLY)
                    watched[path] = file_fd
                    queue.control([select.kevent(
                        file_fd, filter=select.KQ_FILTER_VNODE,
                        flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                        fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_EXTEND)], 0, 0)
            try:
                ready = readiness()
            except json.JSONDecodeError:
                ready = False
            if ready:
                break
            queue.control(None, 1, None)
    finally:
        queue.close()
        os.close(fd)
        for file_fd in watched.values():
            os.close(file_fd)
    if ready == "parent_goal":
        return
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    print("START153_AFTER_ALL_PARENT_READBACKS", flush=True)
    for script in ("research_market_geometry_pipeline.py", "verify_market_geometry_final_readback.py"):
        subprocess.run([sys.executable, "-B", str(ROOT / "scripts/research" / script)],
                       cwd=ROOT, env=env, check=True)
    print("COMPLETE153_PIPELINE_AND_FINAL_READBACK", flush=True)


if __name__ == "__main__":
    execute()
