"""内核目录事件接续第147轮；父轮全部审计完成前不训练，不轮询或睡眠。"""
import os
import json
from pathlib import Path
import select
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_draw_models import raw_sources


def readiness():
    paths = {key: WORK/name for key, name in {
        "state": "change_direction_round146_pipeline_2026-11-01.json",
        "report": "change_direction_round146_report_readback_2026-11-01.json",
        "numeric": "change_direction_round146_numeric_dependency_readback_2026-11-01.json",
        "preflight": "change_direction_round147_model_preflight_2026-11-01.json"}.items()}
    if paths["state"].exists() and load(paths["state"])["status"] == "FAILED":
        raise RuntimeError("parent146_pipeline_failed_no147_fit")
    if not all(p.exists() for p in paths.values()):
        return False
    state, report, numeric, preflight = (load(paths[k]) for k in paths)
    if state["status"] != "PASS":
        return False
    assert state["stage"] == "complete"
    assert report["status"] == "PASS_REPORT_AND_FINAL_SOURCE_READBACK"
    assert numeric["status"].startswith("PASS")
    assert preflight["status"] == "PASS_MODEL_SYNTHETIC_ONLY"
    if max(report["candidate_best_hits"], report["historical_best_hits"]) >= 168:
        print("PARENT146_REACHED_THRESHOLD_REQUIRES_GOAL_COMPLETION_AUDIT", flush=True)
        return "parent_goal"
    hashes_readback(raw_sources())
    return True


def execute():
    assert not (WORK/"change_direction_round147_pipeline_2026-11-01.json").exists()
    fd = os.open(WORK, os.O_RDONLY)
    queue = select.kqueue()
    event = select.kevent(fd, filter=select.KQ_FILTER_VNODE,
                         flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                         fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_EXTEND | select.KQ_NOTE_RENAME)
    queue.control([event], 0, 0)
    watched = {}
    waiting_paths = [WORK/name for name in (
        "change_direction_round146_pipeline_2026-11-01.json",
        "change_direction_round146_report_readback_2026-11-01.json",
        "change_direction_round146_numeric_dependency_readback_2026-11-01.json",
        "change_direction_round147_model_preflight_2026-11-01.json")]
    print("WAIT147_PARENT_COMPLETE_KERNEL_EVENTS_ONLY", flush=True)
    try:
        while True:
            for path in waiting_paths:
                if path.exists() and path not in watched:
                    file_fd = os.open(path, os.O_RDONLY)
                    watched[path] = file_fd
                    queue.control([select.kevent(file_fd, filter=select.KQ_FILTER_VNODE,
                        flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                        fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_EXTEND)], 0, 0)
            try:
                ready = readiness()
            except json.JSONDecodeError:
                # Files may be observed during an authorized writer's first write.
                # The registered file vnode delivers its next write event.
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
    print("START147_AFTER_ALL_PARENT_READBACKS", flush=True)
    for script in ("research_market_draw_pipeline.py", "verify_market_draw_final_readback.py"):
        subprocess.run([sys.executable, "-B", str(ROOT/"scripts/research"/script)],
                       cwd=ROOT, env=env, check=True)
    print("COMPLETE147_PIPELINE_AND_FINAL_READBACK", flush=True)


if __name__ == "__main__":
    execute()
