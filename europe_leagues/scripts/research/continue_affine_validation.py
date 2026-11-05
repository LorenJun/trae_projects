"""文件事件接续第129轮最终审计后的第130轮完整验收。"""
import os
from pathlib import Path
import select
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load


def await_parent(workspace):
    descriptor = os.open(workspace, os.O_RDONLY)
    queue = select.kqueue()
    watched = {}
    try:
        event = select.kevent(descriptor, filter=select.KQ_FILTER_VNODE,
            flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
            fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME)
        queue.control([event], 0, 0)
        while True:
            # 目录事件只保证发现文件创建；新文件出现后必须监听其内容写事件。
            for suffix in ("pipeline", "final_audit"):
                path = workspace/f"change_direction_round129_{suffix}_2026-11-01.json"
                if path.exists() and path not in watched:
                    fd = os.open(path, os.O_RDONLY)
                    watched[path] = fd
                    queue.control([select.kevent(fd, filter=select.KQ_FILTER_VNODE,
                        flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                        fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME)], 0, 0)
            try:
                pipeline = workspace/"change_direction_round129_pipeline_2026-11-01.json"
                if pipeline.exists():
                    state = load(pipeline)
                    assert state["status"] != "FAILED", state
                final = workspace/"change_direction_round129_final_audit_2026-11-01.json"
                if final.exists():
                    assert load(final)["status"] == "PASS_FINAL_READBACK"
                    assert load(pipeline)["status"] == "PASS"
                    independent = workspace/"change_direction_round129_context_comparison_2026-11-01.json"
                    assert load(independent)["status"] == "PASS_DIAGNOSTIC_ONLY"
                    print("OBSERVED_FINAL_PARENT_AUDIT_PASS_129", flush=True)
                    return
            except ValueError:
                # 半份write_text回执仅等待后续写事件，不判为PASS。
                pass
            events = queue.control(None, 1)
            assert events and not events[0].fflags & (select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME)
    finally:
        queue.close()
        for fd in watched.values():
            os.close(fd)
        os.close(descriptor)


def execute():
    print("WAITING_FOR_FINAL_AUDIT_129", flush=True)
    await_parent(ROOT.parent)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    for args in (
        ["scripts/research_change_latent_affine_pipeline.py"],
        ["scripts/diagnose_change_latent_affine_comparison.py"],
        ["scripts/research/build_affine_verified_method.py"],
        ["scripts/audit_change_latent_affine_final.py"]):
        print("AFFINE_VALIDATION_CONTINUATION", args[0], flush=True)
        subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
    print("LATENT_VALIDATION_130_COMPLETE", flush=True)


if __name__ == "__main__":
    execute()
