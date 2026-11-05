"""第135轮：全历史OOF与独立核验先于真实收益门控拟合。"""
import os
from pathlib import Path
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest


def execute():
    workspace = ROOT.parent
    final = load(workspace/"change_direction_round134_final_audit_2026-11-01.json")
    assert final["status"] == "PASS_FINAL_READBACK"
    for p, sha in final["source_hashes"].items():
        assert digest(p) == sha, p
    for suffix, expected in (("input", "PASS_INPUT_ONLY"), ("synthetic", "PASS_SYNTHETIC_ONLY")):
        result = load(workspace/f"change_direction_round135_{suffix}_2026-11-01.json")
        assert result["status"] == expected and result["no_real_model_fit"]
        for p, sha in result["source_hashes"].items():
            assert digest(p) == sha, p
    path = workspace/"change_direction_round135_pipeline_2026-11-01.json"
    assert not path.exists()
    state = {"status": "RUNNING", "stage": "honest_history_oof", "pid": os.getpid(),
        "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    import json
    with path.open("x") as stream:
        json.dump(state, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    prefix = "scripts/research/"
    directory = str(workspace/"change_direction_round135_2026-10-31")
    stages = [
        ("honest_history_oof", [prefix+"research_latent_history_oof.py"]),
        ("independent_history_verification", [prefix+"research_latent_history_oof.py", "--verify"]),
        ("conditional_gain_training", [prefix+"research_latent_gain_gate.py"]),
        ("independent_gain_verification", [prefix+"research_latent_gain_gate.py", "--verify"]),
        ("probability_metrics", ["scripts/verify_change_probability_metrics.py", "--source", directory,
            "--receipt", str(workspace/"change_direction_round135_metrics_2026-10-31.json")]),
        ("whole_day_risk", ["scripts/diagnose_change_expanded_results.py", "--rounds", "135", "--output",
            str(workspace/"change_direction_round135_day_risk_audit_2026-10-31.json")])]
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(path, state)
            print("STAGE135", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        state.update(status="PASS", stage="complete")
        save(path, state)
        subprocess.run([sys.executable, "-B", prefix+"build_latent_gain_verified_report.py"],
            cwd=ROOT, env=env, check=True)
        print("PIPELINE135_PASS", flush=True)
    except Exception as error:
        state.update(status="FAILED", error=f"{type(error).__name__}: {error}")
        save(path, state)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    execute()
