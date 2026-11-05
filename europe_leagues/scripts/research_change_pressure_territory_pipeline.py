"""第121轮全量压迫创新预检、训练、模型/概率/整日风险与报告核验。"""
import os
from pathlib import Path
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save


def execute(workspace):
    path = workspace/"change_direction_round121_pipeline_2026-11-01.json"
    assert not path.exists()
    status = {"status": "RUNNING", "stage": "diagnostic_admission",
              "full_target_denominator": 258, "production_activation": False, "goal_achieved": False}
    save(path, status)
    try:
        assert load(workspace/"change_direction_round120_pipeline_2026-11-01.json")["status"] == "PASS"
        entry = "scripts/research_change_causal_pressure_territory.py"
        directory = str(workspace/"change_direction_round121_2026-10-31")
        report = str(workspace/"change_direction_research_2026-10-31.md")
        stages = [
            ("preflight", [entry, "--output", directory, "--preflight", "--receipt",
                           str(workspace/"change_direction_round121_preflight_2026-10-31.json")]),
            ("training", [entry, "--output", directory]),
            ("full_verification", [entry, "--output", directory, "--verify", "--receipt",
                                   str(workspace/"change_direction_round121_verification_2026-10-31.json")]),
            ("probability_metrics", ["scripts/verify_change_probability_metrics.py", "--source", directory,
                                     "--receipt", str(workspace/"change_direction_round121_metrics_2026-10-31.json")]),
            ("day_risk", ["scripts/diagnose_change_expanded_results.py", "--rounds", "121", "--output",
                          str(workspace/"change_direction_round121_day_risk_audit_2026-10-31.json")]),
            ("report", ["scripts/build_change_causal_round_report.py", "--round", "121", "--report", report]),
            ("report_readback", ["scripts/build_change_causal_round_report.py", "--round", "121",
                                 "--report", report, "--preview"])]
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                   VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
        for stage, args in stages:
            status["stage"] = stage
            save(path, status)
            print("STAGE_121", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        status.update(status="PASS", stage="complete")
        save(path, status)
        print("PIPELINE_PASS_121", flush=True)
    except Exception as error:
        status.update(status="FAILED", error=f"{type(error).__name__}: {error}")
        save(path, status)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    execute(ROOT.parent)
