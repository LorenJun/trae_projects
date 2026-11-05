"""第153轮执行结构/接续路由前置核验，不执行真实拟合或伪造真实结果。"""
import ast
from contextlib import redirect_stdout
import copy
import io
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research import research_market_geometry_models as models
from scripts.research import research_market_geometry_core as core
from scripts.research import research_market_prequential_core as parent_core
from scripts.research import research_market_geometry_pipeline as pipeline
from scripts.research import continue_market_geometry_after_parent as continuation
from scripts.research import verify_market_geometry_final_readback as final_readback
from scripts.research.research_market_prequential_models import POLICY as PARENT_POLICY

OUTPUT = WORK / "change_direction_round153_pipeline_preflight_2026-11-01.json"
REPORT = WORK / "change_direction_round153_pipeline_preflight_2026-11-01.md"


class EvidencePath:
    def __init__(self, key, exists):
        self.key, self.available = key, exists

    def exists(self):
        return self.available


def routing_controls():
    base = {
        "state": {"status": "PASS", "stage": "complete"},
        "report": {
            "status": "PASS_REPORT_AND_FINAL_SOURCE_READBACK",
            "candidate_best_hits": 147, "historical_best_hits": 153},
        "preflight": {"status": "PASS_GEOMETRY_PREQUENTIAL_MODEL_SYNTHETIC_ONLY"},
        "eligibility": {"status": "PASS_GEOMETRY_IDENTITY_ELIGIBILITY_NO_FIT"},
        "document": {}}
    checks = []
    for name, missing, status, expected in (
        ("missing_parent", "report", None, False),
        ("running_parent", None, "RUNNING", False),
        ("failed_parent", None, "FAILED", "error"),
        ("pass_below_goal", None, None, True),
        ("pass_at_goal", None, None, "parent_goal")):
        data = copy.deepcopy(base)
        if status:
            data["state"]["status"] = status
        if name == "pass_at_goal":
            data["report"]["candidate_best_hits"] = 168
        paths = [EvidencePath(key, key != missing) for key in base]
        with patch.object(continuation, "WAITING", paths), \
                patch.object(continuation, "load", side_effect=lambda path: data[path.key]), \
                patch.object(continuation, "raw_sources", return_value={}) as source_call, \
                patch.object(continuation, "hashes_readback") as readback_call, \
                redirect_stdout(io.StringIO()):
            try:
                value = continuation.readiness()
            except RuntimeError:
                value = "error"
            assert value == expected
            assert source_call.call_count == readback_call.call_count == (1 if expected is True else 0)
        checks.append(name)
    return checks


def execute():
    assert not OUTPUT.exists() and not REPORT.exists()
    assert not models.FREEZE.exists() and not models.FOLDER.exists()
    preflight_path = WORK / "change_direction_round153_model_preflight_2026-11-01.json"
    tree_path = WORK / "change_direction_round153_tree_preflight_2026-11-01.json"
    eligibility_path = WORK / "change_direction_round153_eligibility_2026-11-01.json"
    preflight, tree, eligibility = (load(path) for path in (preflight_path, tree_path, eligibility_path))
    assert preflight["status"] == "PASS_GEOMETRY_PREQUENTIAL_MODEL_SYNTHETIC_ONLY"
    assert tree["no_real_model_fit"] and eligibility["no_real_model_fit"] and preflight["no_real_model_fit"]
    assert len(preflight["checks"]) == 32 and len(tree["synthetic_checks"]) == 20
    changed = {"round", "specs", "inherited_arms", "head_widths", "head_inputs",
               "draw_omits_adjusted_state28", "geometry_exchange_scope"}
    assert all(models.POLICY[key] == value for key, value in PARENT_POLICY.items() if key not in changed)
    assert models.POLICY["round"] == 153 and models.POLICY["inherited_arms"] == 318
    assert core.split is parent_core.split and core.numeric is parent_core.numeric
    assert core.CHECKPOINTS == parent_core.CHECKPOINTS and core.OFFSETS == parent_core.OFFSETS
    assert models.FOLDER.parent == WORK and pipeline.REPORT.parent == WORK
    assert callable(final_readback.verify) and callable(pipeline.execute)
    filenames = (
        "research_market_geometry_tree.py", "verify_market_geometry_tree_preflight.py",
        "research_market_geometry_core.py", "verify_market_geometry_preflight.py",
        "research_market_geometry_models.py", "verify_market_geometry_eligibility.py",
        "research_market_geometry_pipeline.py", "verify_market_geometry_final_readback.py",
        "continue_market_geometry_after_parent.py", Path(__file__).name)
    trees = {}
    for filename in filenames:
        path = ROOT / "scripts/research" / filename
        source = path.read_text()
        trees[filename] = ast.parse(source, filename=filename)
        compile(source, filename, "exec")
    source = (ROOT / "scripts/research/research_market_geometry_pipeline.py").read_text()
    assert '"training"' in source and '"verification"' in source and '"metrics"' in source
    assert 'script = "scripts/research/research_market_geometry_models.py"' in source
    assert "verify_change_probability_metrics.py" in source
    assert "freeze()" in source and "risk()" in source and "report()" in source
    assert 'state.update(status="FAILED"' in source
    source = (ROOT / "scripts/research/continue_market_geometry_after_parent.py").read_text()
    assert "select.kqueue()" in source and "queue.control(None, 1, None)" in source
    assert "research_market_geometry_pipeline.py" in source
    assert "verify_market_geometry_final_readback.py" in source
    assert "time.sleep" not in source
    route_checks = routing_controls()
    completed = subprocess.run(
        [sys.executable, "-B", str(ROOT / "scripts/research/research_market_geometry_models.py"), "--help"],
        cwd=ROOT, capture_output=True, text=True, check=True)
    assert "--verify" in completed.stdout and "--freeze" in completed.stdout
    inherited = load(WORK / "change_direction_round151_2026-11-01/predictions.json")[0]["arms"]
    parent_new = [name+suffix for name in parent_core.SPECS
                  for suffix in ("", "_market25", "_round94_25")]
    candidate_new = [name+suffix for name in core.SPECS
                     for suffix in ("", "_market25", "_round94_25")]
    assert len(set(inherited) | set(parent_new)) == 318
    assert not set(candidate_new) & (set(inherited) | set(parent_new))
    assert len(set(inherited) | set(parent_new) | set(candidate_new)) == 330
    assert not models.FREEZE.exists() and not models.FOLDER.exists()
    hashes = dict(eligibility["source_hashes"])
    for dependency in (preflight["source_hashes"], tree["source_hashes"]):
        for path, value in dependency.items():
            assert path not in hashes or hashes[path] == value
            hashes[path] = value
    for path in (
        preflight_path, tree_path, eligibility_path,
        *[ROOT / "scripts/research" / filename for filename in filenames]):
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    text = (
        "# 第153轮完整执行前置核验\n\n"
        "第152轮仍为父流水线；本记录没有读取其新增目标成绩，没有执行第153轮真实拟合。\n\n"
        "双输入头：平局54/118维过程几何，条件主客58/122维方向输入。"
        "20组合成树验收、5732项真实双头字段、2866项过程交换恒等式已通过，"
        "最大概率误差2.22e-16。\n\n"
        "逐日协议：32组合成场景、32组目标污染、12组校准到早期选轮隔离、"
        "32组身份/时间/缓存冲突、4组同日及未来标签对照、4组未来缓存不消费、"
        "4组合法历史标签依赖、8组缓存变异、20组缓存复用已通过。\n\n"
        "真实资格：258目标、88折，5732项双头字段及226034项历史身份复算；"
        "每模型63折/176目标可学习、25折/82目标冷启动。"
        "选轮行数6/25/51、校准5/10/18，83个独立历史日键/模型。"
        "与第152轮的完整身份资格清单逐项相等。\n\n"
        f"执行结构：{len(trees)}个源码解析/编译和模块接口通过，CLI帮助入口通过，"
        "父报告缺失、父运行、父失败、父通过不足目标、父达到目标五项内存路由对照通过。"
        "这些是接续器控制流程验收，不冒称真实父结果或全量训练已通过。\n\n"
        "真实启动要求第152轮全量独立重拟合、指标、报告、最终来源复读通过且最高不足168/258；"
        "随后冻结第153轮完整源码/依赖，执行训练→独立复算→2640组概率指标→风险/报告→最终复读。"
        "若父结果达到168场，接续器停止新增训练并交回目标完成审计。\n\n"
        "真实验收仍须完成352个外层复算及332个唯一历史日OOF拟合的标量/污染核验。"
        "318项继承、12项新增合计330项。报告固定比较第152轮同规格，"
        "保留全部冷启动目标；不拼接联赛赢家，不自动激活生产。\n\n"
        f"{len(hashes)}项前置来源散列复读一致。"
        "反复研究的选择偏差未校正，没有未触碰留出集。\n")
    REPORT.write_text(text)
    assert REPORT.read_text() == text
    hashes[str(REPORT)] = digest(REPORT)
    save(OUTPUT, {
        "status": "PASS_PIPELINE_STRUCTURE_AND_WAIT_ROUTING_NO_REAL_FIT",
        "no_real_model_fit": True, "policy": models.POLICY,
        "compiled_sources": list(filenames), "wait_routing_scenarios": route_checks,
        "cli_help_checked": True, "candidate_names_total": 330,
        "all_parent_protocol_parameters_unchanged": True,
        "scope": "synthetic_model_and_real_fields_plus_structure_not_real_end_to_end_execution",
        "source_hashes": hashes, "production_activation": False})
    assert load(OUTPUT)["policy"] == models.POLICY
    print("PIPELINE153_PREFLIGHT_PASS", len(trees), len(route_checks), len(hashes), flush=True)


if __name__ == "__main__":
    execute()
