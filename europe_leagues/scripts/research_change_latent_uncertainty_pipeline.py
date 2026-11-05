"""第134轮冻结父轮拟合的完整后处理评估；不等待或重复启动父轮。"""
import os
import json
from pathlib import Path
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save


def execute(workspace):
    path = workspace/"change_direction_round134_pipeline_2026-11-01.json"
    assert not path.exists()
    # Refuse before writing a running status if the parent is not complete.
    assert load(workspace/"change_direction_round133_final_audit_2026-11-01.json")["status"] == "PASS_FINAL_READBACK"
    directory = str(workspace/"change_direction_round134_2026-10-31")
    status = {"status": "RUNNING", "stage": "frozen_parent_integration",
              "full_target_denominator": 258, "production_activation": False, "goal_achieved": False}
    with path.open("x") as stream:
        json.dump(status, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    entry = "scripts/research_change_causal_latent_uncertainty.py"
    stages = [
        ("frozen_parent_integration", [entry, "--output", directory]),
        ("independent_full_verification", [entry, "--output", directory, "--verify"]),
        ("probability_metrics", ["scripts/verify_change_probability_metrics.py", "--source", directory,
                                 "--receipt", str(workspace/"change_direction_round134_metrics_2026-10-31.json")]),
        ("day_risk", ["scripts/diagnose_change_expanded_results.py", "--rounds", "134", "--output",
                      str(workspace/"change_direction_round134_day_risk_audit_2026-10-31.json")])]
    try:
        for stage, args in stages:
            status["stage"] = stage
            save(path, status)
            print("STAGE_134", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        status.update(status="PASS", stage="complete")
        save(path, status)
        subprocess.run([sys.executable, "-B", "scripts/research/build_uncertainty_verified_report.py"],
                       cwd=ROOT, env=env, check=True)
        print("PIPELINE_PASS_134", flush=True)
    except Exception as error:
        status.update(status="FAILED", error=f"{type(error).__name__}: {error}")
        save(path, status)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    execute(ROOT.parent)
