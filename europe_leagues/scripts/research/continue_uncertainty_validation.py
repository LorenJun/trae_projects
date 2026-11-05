"""监听第133轮最终回执写事件，自动接续第134轮；独占启动，无睡眠轮询。"""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest


def parent_ready(workspace):
    pipeline = workspace/"change_direction_round133_pipeline_2026-11-01.json"
    independent = workspace/"change_direction_round133_multiscale_comparison_2026-11-01.json"
    final = workspace/"change_direction_round133_final_audit_2026-11-01.json"
    try:
        if pipeline.exists():
            state = load(pipeline)
            assert state["status"] != "FAILED", state
        if not all(p.exists() for p in (pipeline, independent, final)):
            return False
        assert load(pipeline)["status"] == "PASS"
        assert load(independent)["status"] == "PASS_DIAGNOSTIC_ONLY"
        result = load(final)
        assert result["status"] == "PASS_FINAL_READBACK" and result["full_target_denominator"] == 258
        for p, sha in result["source_hashes"].items():
            assert digest(p) == sha, p
        return True
    except json.JSONDecodeError:
        # A newly created file may still be receiving its first write.
        return False


def await_parent(workspace):
    descriptor = os.open(workspace, os.O_RDONLY)
    queue = select.kqueue()
    watched = {}
    deadline = time.monotonic()+6*60*60
    try:
        queue.control([select.kevent(descriptor, filter=select.KQ_FILTER_VNODE,
            flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
            fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME)], 0, 0)
        while True:
            for suffix in ("pipeline", "multiscale_comparison", "final_audit"):
                path = workspace/f"change_direction_round133_{suffix}_2026-11-01.json"
                if path.exists() and path not in watched:
                    fd = os.open(path, os.O_RDONLY)
                    watched[path] = fd
                    queue.control([select.kevent(fd, filter=select.KQ_FILTER_VNODE,
                        flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                        fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME)], 0, 0)
            # Register before reading to avoid losing an in-progress write.
            if parent_ready(workspace):
                print("OBSERVED_FINAL_PARENT_AUDIT_PASS_133", flush=True)
                return
            remaining = deadline-time.monotonic()
            assert remaining > 0, "parent_final_audit_watch_deadline"
            events = queue.control(None, 10, remaining)
            assert events, "parent_final_audit_watch_deadline"
            for event in events:
                if event.fflags & (select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME):
                    assert event.ident != descriptor, "workspace_removed_or_renamed"
                    # Reopen a receipt after atomic replacement.
                    for path, fd in list(watched.items()):
                        if fd == event.ident:
                            os.close(fd)
                            del watched[path]
    finally:
        queue.close()
        for fd in watched.values():
            os.close(fd)
        os.close(descriptor)


def execute():
    status_path = ROOT/".okooo-scraper/runtime/round134_continuation.json"
    status = {"status": "WAITING_FOR_PARENT", "parent_round": 133, "next_round": 134,
              "pid": os.getpid(), "production_activation": False, "goal_achieved": False}
    assert status_path.parent.is_dir()
    with status_path.open("x") as stream:
        json.dump(status, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print("WAITING_FOR_FINAL_AUDIT_133_FILE_EVENTS", flush=True)
    try:
        await_parent(ROOT.parent)
        status.update(status="RUNNING")
        save(status_path, status)
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                   VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable, "-B", "scripts/research_change_latent_uncertainty_pipeline.py"],
                       cwd=ROOT, env=env, check=True)
        assert load(ROOT.parent/"change_direction_round134_final_audit_2026-11-01.json")["status"] == "PASS_FINAL_READBACK"
        status.update(status="PASS")
        save(status_path, status)
        print("UNCERTAINTY_VALIDATION_134_COMPLETE", flush=True)
    except Exception as error:
        status.update(status="FAILED", error=f"{type(error).__name__}: {error}")
        save(status_path, status)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    execute()
