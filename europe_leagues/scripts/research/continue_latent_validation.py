"""通过macOS文件事件接续已运行的128流水线，不轮询或绕过验收。"""
import os
from pathlib import Path
import select
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load


def await_pipeline(path):
    # 注册在读取前，避免读到RUNNING后错过PASS写入。
    descriptor = os.open(path, os.O_RDONLY)
    queue = select.kqueue()
    try:
        event = select.kevent(descriptor, filter=select.KQ_FILTER_VNODE,
            flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
            fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME)
        queue.control([event], 0, 0)
        while True:
            try:
                status = load(path)
            except ValueError:
                # 正在write_text时只能等下一次文件写事件，不能消费半份回执。
                status = None
            if status and status["status"] != "RUNNING":
                assert status["status"] == "PASS", status
                print("OBSERVED_PIPELINE_PASS_128", flush=True)
                return
            events = queue.control(None, 1)
            assert events and not events[0].fflags & (select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME)
    finally:
        queue.close()
        os.close(descriptor)


def execute():
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    await_pipeline(ROOT.parent/"change_direction_round128_pipeline_2026-11-01.json")
    commands = [
        ["scripts/diagnose_change_latent_tilt_comparison.py"],
        ["scripts/research/build_latent_verified_method.py", "--round", "128"],
        ["scripts/audit_change_latent_tilt_final.py"],
        ["scripts/research_change_latent_context_pipeline.py"],
        ["scripts/diagnose_change_latent_context_comparison.py"],
        ["scripts/research/build_latent_verified_method.py", "--round", "129"],
        ["scripts/audit_change_latent_context_final.py"]]
    for args in commands:
        print("VALIDATION_CONTINUATION", args[0], flush=True)
        subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
    print("LATENT_VALIDATION_128_129_COMPLETE", flush=True)


if __name__ == "__main__":
    execute()
