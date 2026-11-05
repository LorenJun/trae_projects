"""第131轮门控预检、全量训练、复算、概率质量和整日风险流水线。"""
import os
from pathlib import Path
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save


def execute(workspace):
    path = workspace/"change_direction_round131_pipeline_2026-11-01.json"
    assert not path.exists()
    status = {"status": "RUNNING", "stage": "admission", "full_target_denominator": 258,
              "production_activation": False, "goal_achieved": False}
    save(path, status)
    try:
        for suffix, expected in (("pipeline", "PASS"), ("affine_comparison", "PASS_DIAGNOSTIC_ONLY"),
                                 ("final_audit", "PASS_FINAL_READBACK")):
            assert load(workspace/f"change_direction_round130_{suffix}_2026-11-01.json")["status"] == expected
        entry = "scripts/research_change_causal_latent_secondary.py"
        directory = str(workspace/"change_direction_round131_2026-10-31")
        stages = [
            ("preflight", [entry, "--output", directory, "--preflight", "--receipt",
                           str(workspace/"change_direction_round131_preflight_2026-10-31.json")]),
            ("training", [entry, "--output", directory]),
            ("full_verification", [entry, "--output", directory, "--verify", "--receipt",
                                   str(workspace/"change_direction_round131_verification_2026-10-31.json")]),
            ("probability_metrics", ["scripts/verify_change_probability_metrics.py", "--source", directory,
                                     "--receipt", str(workspace/"change_direction_round131_metrics_2026-10-31.json")]),
            ("day_risk", ["scripts/diagnose_change_expanded_results.py", "--rounds", "131", "--output",
                          str(workspace/"change_direction_round131_day_risk_audit_2026-10-31.json")]),
            ("report", ["scripts/research/build_secondary_round_report.py"]),
            ("report_readback", ["scripts/research/build_secondary_round_report.py", "--preview"])]
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                   VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
        for stage, args in stages:
            status["stage"] = stage
            save(path, status)
            print("STAGE_131", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        status.update(status="PASS", stage="complete")
        save(path, status)
        print("PIPELINE_PASS_131", flush=True)
    except Exception as error:
        status.update(status="FAILED", error=f"{type(error).__name__}: {error}")
        save(path, status)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    execute(ROOT.parent)
