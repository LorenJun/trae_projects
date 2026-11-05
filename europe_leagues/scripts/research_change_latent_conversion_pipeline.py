"""第132轮真实训练必须先通过第131轮完整三道验收。"""
import os
from pathlib import Path
import subprocess
import sys
import traceback
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save


def execute(workspace):
    path = workspace/"change_direction_round132_pipeline_2026-11-01.json"
    assert not path.exists()
    status = {"status": "RUNNING", "stage": "admission", "full_target_denominator": 258,
              "production_activation": False, "goal_achieved": False}
    save(path, status)
    try:
        for suffix, expected in (("pipeline", "PASS"), ("secondary_comparison", "PASS_DIAGNOSTIC_ONLY"),
                                 ("final_audit", "PASS_FINAL_READBACK")):
            assert load(workspace/f"change_direction_round131_{suffix}_2026-11-01.json")["status"] == expected
        entry = "scripts/research_change_causal_latent_conversion.py"
        directory = str(workspace/"change_direction_round132_2026-10-31")
        stages = [
            ("preflight", [entry, "--output", directory, "--preflight", "--receipt",
                           str(workspace/"change_direction_round132_preflight_2026-10-31.json")]),
            ("training", [entry, "--output", directory]),
            ("full_verification", [entry, "--output", directory, "--verify", "--receipt",
                                   str(workspace/"change_direction_round132_verification_2026-10-31.json")]),
            ("probability_metrics", ["scripts/verify_change_probability_metrics.py", "--source", directory,
                                     "--receipt", str(workspace/"change_direction_round132_metrics_2026-10-31.json")]),
            ("day_risk", ["scripts/diagnose_change_expanded_results.py", "--rounds", "132", "--output",
                          str(workspace/"change_direction_round132_day_risk_audit_2026-10-31.json")]),
            ("report", ["scripts/research/build_conversion_round_report.py"]),
            ("report_readback", ["scripts/research/build_conversion_round_report.py", "--preview"])]
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                   VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
        for stage, args in stages:
            status["stage"] = stage
            save(path, status)
            print("STAGE_132", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        status.update(status="PASS", stage="complete")
        save(path, status)
        print("PIPELINE_PASS_132", flush=True)
    except Exception as error:
        status.update(status="FAILED", error=f"{type(error).__name__}: {error}")
        save(path, status)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    execute(ROOT.parent)
