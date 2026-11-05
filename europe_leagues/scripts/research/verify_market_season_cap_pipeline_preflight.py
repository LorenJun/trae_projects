"""158结构、权重读回及失败路由合成验收；不拟合真实数据。"""
import ast
import copy
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_season_cap_models import POLICY
from scripts.research.research_market_season_cap_tree import ALGORITHM
from scripts.research.verify_market_season_cap_final_readback import weight_metadata
import scripts.research.research_market_season_cap_pipeline as pipeline
import scripts.research.continue_market_season_cap_after_parent as continuation


def reader_controls():
    cases, corruptions = 0, 0
    for old, current in ((0, 0), (120, 0), (0, 12), (120, 5), (120, 6), (120, 7),
                         (360, 12), (360, 36), (360, 100), (1, 1), (40, 5)):
        train = [dict(id=f"o{i}", season="2025", label=i % 3) for i in range(old)]
        train += [dict(id=f"c{i}", season="2026", label=i % 3) for i in range(current)]
        w = min(.25, (current+25)/old) if old and current else .25
        fit = dict(algorithm=ALGORITHM, training_ids=[r["id"] for r in train],
            raw_training_rows=len(train), draw_effective_rows=len(train),
            conditional_effective_rows=sum(r["label"] != 1 for r in train),
            training_weight_policy=dict(
                policy=POLICY["training_weight_policy"], buffer=25, old_rows=old,
                current_rows=current, old_row_weight=w, old_total_weight=old*w,
                current_total_weight=float(current), cap_active=bool(old and current and w < .25)))
        assert weight_metadata(fit, train) == fit["training_weight_policy"]
        cases += 1
        for key in fit["training_weight_policy"]:
            bad = copy.deepcopy(fit)
            val = bad["training_weight_policy"][key]
            bad["training_weight_policy"][key] = (
                not val if isinstance(val, bool) else val+1 if isinstance(val, (int, float)) else "wrong")
            try:
                weight_metadata(bad, train)
            except AssertionError:
                corruptions += 1
            else:
                raise AssertionError(("weight_reader_accepted_corruption", old, current, key))
    return cases, corruptions


def execute():
    output = WORK/"change_direction_round158_pipeline_preflight_2026-11-01.json"
    assert not output.exists()
    paths = [WORK/f"change_direction_round158_{n}_2026-11-01.json"
             for n in ("weight_preflight", "tree_preflight", "model_preflight")]
    weight, tree, preflight = (load(p) for p in paths)
    eligibility_path = WORK/"change_direction_round155_eligibility_2026-11-01.json"
    eligibility = load(eligibility_path)
    assert weight["status"] == "PASS_SEASON_CAP_WEIGHT_ARITHMETIC_ONLY_NO_FIT"
    assert tree["status"] == "PASS_SEASON_CAP_TREE_SYNTHETIC_ONLY"
    assert preflight["status"] == "PASS_SEASON_CAP_FULL_MODEL_SYNTHETIC_ONLY"
    assert eligibility["status"] == "PASS_RECENT_HISTORY_IDENTITY_ELIGIBILITY_NO_FIT"
    assert POLICY["recent_history_max_days"] == 20 and "minimum_current_days" not in POLICY
    assert POLICY["minimum_recent_days"] == 3 and POLICY["inherited_arms"] == 378
    assert POLICY["training_weight_buffer"] == 25
    assert POLICY["support_penalty"]["constant"] == 8 and POLICY["support_penalty"]["searched"] is False
    assert POLICY["exact_regularized_gain_search"] is False
    assert POLICY["validation_season_weights"] == POLICY["calibration_season_weights"] == {
        "2025": .25, "2026": 1.}
    hashes = {}
    for receipt in (weight, tree, preflight, eligibility):
        for p, h in receipt["source_hashes"].items():
            assert p not in hashes or hashes[p] == h
            hashes[p] = h
    scripts = [
        "research_market_season_cap_weights.py", "research_market_season_cap_tree.py",
        "research_market_season_cap_model.py", "research_market_season_cap_selection.py",
        "research_market_season_cap_models.py", "research_market_season_cap_pipeline.py",
        "verify_market_season_cap_weights.py", "verify_market_season_cap_tree_preflight.py",
        "verify_market_season_cap_model_preflight.py", "verify_market_season_cap_final_readback.py",
        "verify_market_season_cap_pipeline_preflight.py", "continue_market_season_cap_after_parent.py"]
    for script in scripts:
        path = ROOT/"scripts/research"/script
        text = path.read_text()
        ast.parse(text)
        compile(text, str(path), "exec")
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    for path in (*paths, eligibility_path):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    cases, corruptions = reader_controls()
    result = subprocess.run(
        [sys.executable, "-B", "scripts/research/research_market_season_cap_models.py", "--help"],
        cwd=ROOT, capture_output=True, text=True, check=True)
    assert "--freeze" in result.stdout and "--verify" in result.stdout
    parent = dict(status="PASS_REPORT_AND_FINAL_SOURCE_READBACK",
                  candidate_best_hits=153, historical_best_hits=153)
    fixtures = [dict(status="PASS", stage="complete"), parent, preflight, eligibility,
                dict(status="PASS_SEASON_CAP_PIPELINE_STRUCTURE_NO_REAL_FIT")]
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
            assert str(exc) == "parent157_pipeline_failed_no158_fit"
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
    assert stages == [("RUNNING", "training"), ("RUNNING", "training"),
        ("RUNNING", "verification"), ("RUNNING", "metrics"), ("RUNNING", "risk"), ("PASS", "complete")]
    assert len(commands) == 4 and all(kw["check"] is True and kw["cwd"] == ROOT for _, kw in commands)
    assert commands[0][0][-1] == "scripts/research/research_market_season_cap_models.py"
    assert commands[1][0][-1] == "--verify" and commands[2][0][-1] == str(pipeline.MP)
    assert commands[3][0][-1] == "scripts/research/verify_market_season_cap_final_readback.py"
    failure_checks = 0
    for failure_stage in ("training", "verification", "metrics", "risk", "report", "readback"):
        failures, seen = [], []
        def stage(name):
            seen.append(name)
            if name == failure_stage:
                raise RuntimeError("synthetic_stage_failure:"+name)
        def command(args, **kw):
            name = ("readback" if args[-1].endswith("final_readback.py") else
                    "verification" if args[-1] == "--verify" else
                    "metrics" if args[-1] == str(pipeline.MP) else "training")
            stage(name)
        with patch.object(Path, "exists", return_value=False), \
                patch.object(pipeline, "freeze"), patch.object(pipeline, "sources", return_value={}), \
                patch.object(pipeline, "save", side_effect=lambda p, v: failures.append(dict(v))), \
                patch.object(pipeline.subprocess, "run", side_effect=command), \
                patch.object(pipeline, "risk", side_effect=lambda: stage("risk")), \
                patch.object(pipeline, "report", side_effect=lambda: stage("report")):
            try:
                pipeline.execute()
            except RuntimeError:
                pass
            else:
                raise AssertionError("subprocess_failure_not_propagated")
        assert seen[-1] == failure_stage
        assert failures[-1]["status"] == "FAILED" and "synthetic_stage_failure" in failures[-1]["error"]
        failure_checks += 1
    hashes_readback(hashes)
    save(output, dict(status="PASS_SEASON_CAP_PIPELINE_STRUCTURE_NO_REAL_FIT",
        no_real_model_fit=True, policy=POLICY, compile_checks=len(scripts), cli_help_checks=1,
        independent_weight_reader_cases=cases, weight_reader_corruption_controls=corruptions,
        in_memory_parent_route_checks=routes, in_memory_stage_order_checks=1,
        in_memory_stage_failure_controls=failure_checks,
        scope="source_weight_metadata_and_mocked_routing_only_not_real_end_to_end_training",
        source_hashes=hashes, production_activation=False))
    print("PIPELINE158_PREFLIGHT_PASS", len(scripts), routes, cases, corruptions, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
