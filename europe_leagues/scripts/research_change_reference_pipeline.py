"""第118轮完整串联；本场参考诊断与父轮验收后执行。"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save


def execute(workspace):
    status_path = workspace/"change_direction_round118_pipeline_2026-11-01.json"
    assert not status_path.exists()
    status = {"status": "RUNNING", "stage": "parent_admission",
              "full_target_denominator": 258, "production_activation": False,
              "goal_achieved": False}
    save(status_path, status)
    try:
        assert load(workspace/"change_direction_round116_pipeline_2026-11-01.json")["status"] == "PASS"
        assert load(workspace/"change_direction_round117_pipeline_2026-11-01.json")["status"] == "PASS"
        assert load(workspace/"change_direction_fixture_reference_verification_2026-11-01.json")[
            "status"] == "PASS_FIXTURE_REFERENCE_COORDINATE_DIAGNOSTIC_ONLY"
        entry = "scripts/research_change_causal_reference_mean.py"
        directory = str(workspace/"change_direction_round118_2026-10-31")
        report = str(workspace/"change_direction_research_2026-10-31.md")
        stages = [
            ("preflight", [entry, "--output", directory, "--preflight", "--receipt",
                           str(workspace/"change_direction_round118_preflight_2026-10-31.json")]),
            ("training", [entry, "--output", directory]),
            ("full_verification", [entry, "--output", directory, "--verify", "--receipt",
                                   str(workspace/"change_direction_round118_verification_2026-10-31.json")]),
            ("probability_metrics", ["scripts/verify_change_probability_metrics.py", "--source",
                                     directory, "--receipt",
                                     str(workspace/"change_direction_round118_metrics_2026-10-31.json")]),
            ("day_risk", ["scripts/diagnose_change_expanded_results.py", "--rounds", "118",
                          "--output", str(workspace/"change_direction_round118_day_risk_audit_2026-10-31.json")]),
            ("report", ["scripts/build_change_causal_round_report.py", "--round", "118",
                        "--report", report]),
            ("report_readback", ["scripts/build_change_causal_round_report.py", "--round", "118",
                                 "--report", report, "--preview"])]
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                   VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
        for stage, args in stages:
            status["stage"] = stage
            save(status_path, status)
            print("STAGE_118", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        status.update(status="PASS", stage="complete")
        save(status_path, status)
        print("PIPELINE_PASS_118", flush=True)
    except Exception as error:
        status.update(status="FAILED", error=f"{type(error).__name__}: {error}")
        save(status_path, status)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    args = parser.parse_args()
    execute(args.workspace.resolve())
