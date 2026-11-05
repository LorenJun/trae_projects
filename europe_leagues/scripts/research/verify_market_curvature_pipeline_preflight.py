"""157结构与失败路由合成验收；不拟合真实数据。"""
import ast
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_curvature_models import POLICY, SPLIT_OBJECTIVE
import scripts.research.research_market_curvature_pipeline as pipeline
import scripts.research.continue_market_curvature_after_parent as continuation


def execute():
    output = WORK/"change_direction_round157_pipeline_preflight_2026-11-01.json"
    assert not output.exists()
    preflight_path = WORK/"change_direction_round157_model_preflight_2026-11-01.json"
    eligibility_path = WORK/"change_direction_round155_eligibility_2026-11-01.json"
    preflight, eligibility = load(preflight_path), load(eligibility_path)
    assert preflight["status"] == "PASS_CURVATURE_FULL_MODEL_SYNTHETIC_ONLY"
    assert eligibility["status"] == "PASS_RECENT_HISTORY_IDENTITY_ELIGIBILITY_NO_FIT"
    assert POLICY["recent_history_max_days"] == 20 and "minimum_current_days" not in POLICY
    assert POLICY["minimum_recent_days"] == 3 and POLICY["inherited_arms"] == 366
    assert POLICY["split_objective"] == SPLIT_OBJECTIVE
    assert POLICY["support_penalty"]["constant"] == 8 and POLICY["support_penalty"]["searched"] is False
    assert POLICY["exact_regularized_gain_search"] is False
    assert POLICY["validation_season_weights"] == POLICY["calibration_season_weights"] == {
        "2025": .25, "2026": 1.}
    hashes = dict(preflight["source_hashes"])
    for p, h in eligibility["source_hashes"].items():
        assert p not in hashes or hashes[p] == h
        hashes[p] = h
    scripts = [
        "research_market_curvature_tree.py", "research_market_curvature_model.py",
        "research_market_curvature_models.py", "research_market_curvature_pipeline.py",
        "verify_market_curvature_tree_preflight.py", "verify_market_curvature_model_preflight.py",
        "verify_market_curvature_final_readback.py", "verify_market_curvature_pipeline_preflight.py",
        "continue_market_curvature_after_parent.py"]
    for script in scripts:
        path = ROOT/"scripts/research"/script
        text = path.read_text()
        ast.parse(text)
        compile(text, str(path), "exec")
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    for path in (preflight_path, eligibility_path):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    result = subprocess.run(
        [sys.executable, "-B", "scripts/research/research_market_curvature_models.py", "--help"],
        cwd=ROOT, capture_output=True, text=True, check=True)
    assert "--freeze" in result.stdout and "--verify" in result.stdout
    parent = {"status": "PASS_REPORT_AND_FINAL_SOURCE_READBACK", "candidate_best_hits": 153,
              "historical_best_hits": 153}
    fixtures = [{"status": "PASS", "stage": "complete"}, parent, preflight, eligibility,
                {"status": "PASS_CURVATURE_PIPELINE_STRUCTURE_NO_REAL_FIT"}]
    routes = 0
    with patch.object(Path, "exists", return_value=True), \
            patch.object(continuation, "load", side_effect=lambda p: fixtures[continuation.WAITING.index(p)]), \
            patch.object(continuation, "raw_sources", return_value={}) as raw:
        assert continuation.readiness() is True
        raw.assert_called_once()
        routes += 1
        parent["candidate_best_hits"] = 168
        raw.reset_mock()
        assert continuation.readiness() == "parent_goal"
        raw.assert_not_called()
        routes += 1
        parent["candidate_best_hits"] = 153
        fixtures[0]["status"] = "RUNNING"
        assert continuation.readiness() is False
        routes += 1
        fixtures[0]["status"] = "FAILED"
        try:
            continuation.readiness()
        except RuntimeError as exc:
            assert str(exc) == "parent156_pipeline_failed_no157_fit"
            routes += 1
        else:
            raise AssertionError("failed_parent_not_rejected")
    with patch.object(Path, "exists", return_value=False):
        assert continuation.readiness() is False
        routes += 1
    stages, commands = [], []
    with patch.object(Path, "exists", return_value=False), \
            patch.object(pipeline, "freeze") as fr, patch.object(pipeline, "sources", return_value={}), \
            patch.object(pipeline, "save", side_effect=lambda p, v: stages.append((v["status"], v["stage"]))), \
            patch.object(pipeline, "risk") as risk, patch.object(pipeline, "report") as report, \
            patch.object(pipeline.subprocess, "run", side_effect=lambda a, **kw: commands.append((a, kw))):
        pipeline.execute()
        fr.assert_called_once()
        risk.assert_called_once()
        report.assert_called_once()
    assert stages == [
        ("RUNNING", "training"), ("RUNNING", "training"), ("RUNNING", "verification"),
        ("RUNNING", "metrics"), ("RUNNING", "risk"), ("PASS", "complete")]
    assert len(commands) == 4 and all(kw["check"] is True and kw["cwd"] == ROOT for _, kw in commands)
    assert commands[0][0][-1] == "scripts/research/research_market_curvature_models.py"
    assert commands[1][0][-1] == "--verify" and commands[2][0][-1] == str(pipeline.MP)
    assert commands[3][0][-1] == "scripts/research/verify_market_curvature_final_readback.py"
    failures = []
    with patch.object(Path, "exists", return_value=False), \
            patch.object(pipeline, "freeze"), patch.object(pipeline, "sources", return_value={}), \
            patch.object(pipeline, "save", side_effect=lambda p, v: failures.append(dict(v))), \
            patch.object(pipeline.subprocess, "run", side_effect=RuntimeError("synthetic_stage_failure")), \
            patch.object(pipeline, "risk") as risk, patch.object(pipeline, "report") as report:
        try:
            pipeline.execute()
        except RuntimeError:
            pass
        else:
            raise AssertionError("subprocess_failure_not_propagated")
        risk.assert_not_called()
        report.assert_not_called()
    assert failures[-1]["status"] == "FAILED" and "synthetic_stage_failure" in failures[-1]["error"]
    hashes_readback(hashes)
    save(output, {
        "status": "PASS_CURVATURE_PIPELINE_STRUCTURE_NO_REAL_FIT", "no_real_model_fit": True,
        "policy": POLICY, "compile_checks": len(scripts), "cli_help_checks": 1,
        "in_memory_parent_route_checks": routes, "in_memory_stage_order_checks": 1,
        "in_memory_stage_failure_controls": 1,
        "scope": "source_and_mocked_routing_only_not_real_end_to_end_training",
        "source_hashes": hashes, "production_activation": False})
    print("PIPELINE157_PREFLIGHT_PASS", len(scripts), routes, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
