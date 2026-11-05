"""等待已存在父轮串联退出，再执行116完整研究；任一步失败停止。"""
import argparse
import hashlib
import os
from pathlib import Path
import select
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save


def execute(workspace, wait_pid):
    status_path = workspace/"change_direction_round116_pipeline_2026-11-01.json"
    assert not status_path.exists()
    status = {"status": "RUNNING", "stage": "waiting_existing115_pipeline",
              "wait_pid": wait_pid, "full_target_denominator": 258,
              "production_activation": False, "goal_achieved": False}
    save(status_path, status)
    try:
        if wait_pid:
            queue = select.kqueue()
            try:
                try:
                    os.kill(wait_pid, 0)
                    event = select.kevent(wait_pid, filter=select.KQ_FILTER_PROC,
                                         flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                                         fflags=select.KQ_NOTE_EXIT)
                    queue.control([event], 0, 0)
                except ProcessLookupError:
                    pass
                else:
                    queue.control(None, 1, None)
            finally:
                queue.close()
        # Existing supervisor exit alone is insufficient: require actual receipts,
        # their recorded source bytes and the completed parent report.
        for suffix in ("verification", "metrics", "day_risk_audit"):
            p = workspace/f"change_direction_round115_{suffix}_2026-10-31.json"
            receipt = load(p)
            assert receipt["status"].startswith("PASS")
            for path, digest in receipt.get("source_hashes", {}).items():
                assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
        report = workspace/"change_direction_research_2026-10-31.md"
        assert "## 第115轮完整核验结果" in report.read_text()
        for name, expected in (("weight_math", "PASS_WEIGHT_MATH_ONLY"),
                               ("projection_math", "PASS_PROJECTION_ONLY"),
                               ("single_fold_probe", "PASS_SINGLE_FOLD_ONLY")):
            receipt = load(workspace/f"change_direction_round116_{name}_2026-11-01.json")
            assert receipt["status"] == expected
            for path, digest in receipt["source_hashes"].items():
                assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
        entry = "scripts/research_change_causal_split_mean.py"
        directory = str(workspace/"change_direction_round116_2026-10-31")
        stages = [
            ("preflight", [entry, "--output", directory, "--preflight", "--receipt",
                           str(workspace/"change_direction_round116_preflight_2026-10-31.json")]),
            ("training", [entry, "--output", directory]),
            ("full_verification", [entry, "--output", directory, "--verify", "--receipt",
                                   str(workspace/"change_direction_round116_verification_2026-10-31.json")]),
            ("probability_metrics", ["scripts/verify_change_probability_metrics.py", "--source",
                                     directory, "--receipt",
                                     str(workspace/"change_direction_round116_metrics_2026-10-31.json")]),
            ("day_risk", ["scripts/diagnose_change_expanded_results.py", "--rounds", "116",
                          "--output", str(workspace/"change_direction_round116_day_risk_audit_2026-10-31.json")]),
            ("report", ["scripts/build_change_causal_round_report.py", "--round", "116",
                        "--report", str(report)]),
            ("report_readback", ["scripts/build_change_causal_round_report.py", "--round", "116",
                                 "--report", str(report), "--preview"])]
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                   VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
        for stage, args in stages:
            status["stage"] = stage
            save(status_path, status)
            print("STAGE", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        status.update(status="PASS", stage="complete")
        save(status_path, status)
        print("PIPELINE_PASS_116", flush=True)
    except Exception as error:
        status.update(status="FAILED", error=f"{type(error).__name__}: {error}")
        save(status_path, status)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--wait-pid", type=int, default=0)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.wait_pid)
