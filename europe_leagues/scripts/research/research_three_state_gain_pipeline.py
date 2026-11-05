"""第137轮完整训练、重拟合、概率与风险验收流水线。"""
import os
from pathlib import Path
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.research_three_state_gain import SPECS, sources, hashes_readback


def report():
    w = ROOT.parent
    folder = w/"change_direction_round137_2026-10-31"
    statepath = w/"change_direction_round137_pipeline_2026-11-01.json"
    vp = w/"change_direction_round137_verification_2026-10-31.json"
    mp = w/"change_direction_round137_metrics_2026-10-31.json"
    rp = w/"change_direction_round137_day_risk_audit_2026-10-31.json"
    assert load(statepath)["status"] == "PASS"
    v, m, r = [load(p) for p in (vp, mp, rp)]
    assert v["status"] == m["status"] == "PASS"
    assert v["choices"] == 1032 and v["all_fold_target_pollution_checks"] == 352
    assert m["independent_probability_metric_groups"] == 1008
    assert r["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    risk = r["rounds"]["137"]
    assert risk["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    rows = load(folder/"predictions.json")
    summary = load(folder/"summary.json")["overall"]
    parent = {q["id"]: q for q in load(w/"change_direction_round136_2026-10-31/predictions.json")}
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(summary) == 126
    for q in rows:
        assert all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items())
    for n, value in summary.items():
        assert value == metrics(rows, n)
    folds = load(folder/"folds.json")
    for f in folds:
        lists = [q["training_ids"] for q in f["schemes"].values()]
        assert all(q == lists[0] for q in lists)
    best = max(SPECS, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in SPECS)
    text = ["# 第137轮：完整分歧三状态期望收益", "",
        f"258场真实三盘队列、88联赛日折；126项全量报告，四项新增最高"
        f"{summary[best]['hits']}/258，历史最高{historical}/258，目标至少168命中。",
        "基准为第136轮1433场统一逐日OOF，六/九候选训练共同资格一致。",
        "所有历史分歧均监督为基准正确、候选正确或双方均错；固定期望收益阈值0.05。",
        "", "| 方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | 对94新增/丢失 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for n, q in summary.items():
        rr = risk["overall"]["all"][n]
        text.append(f"| {n} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
            f"{q['brier']:.6f} | {rr['ece10_descriptive']:.6f} | "
            f"{rr['gain_vs_round94']}/{rr['loss_vs_round94']} |")
    text += ["", "| 联赛 | 新方案 | 分母 | 命中 |", "|---|---|---:|---:|"]
    for league in sorted({q["league"] for q in rows}):
        for n in SPECS:
            q = metrics([q for q in rows if q["league"] == league], n)
            text.append(f"| {league} | {n} | {q['samples']} | {q['hits']} |")
    interval = risk["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    text += ["", f"新增最高{best}的混淆矩阵{summary[best]['confusion_actual_rows']}；"
        f"整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%。",
        f"梯度坐标核验{v['gradient_coordinates']}，最大误差{v['max_gradient_error']:.3g}；"
        f"标量状态概率复算{v['scalar_scores']}，监督分歧对复核{v['pairs']}。",
        "双方均错概率单独保存在逐折状态记录中，不冒称方向置信度。",
        "队列已经反复查看，没有未触碰留出集，多轮搜索未校正。"
        "不拼接联赛赢家，历史研究不冒称线上冻结验收，不自动启用生产。", ""]
    hashes = {**load(folder/"source_hashes.json"), **m["source_hashes"], **r["source_hashes"]}
    for p in [statepath, vp, mp, rp, *[folder/(n+".json")
            for n in ("predictions", "summary", "folds", "policy", "source_hashes")]]:
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    path = w/"change_direction_round137_method_2026-11-01.md"
    assert not path.exists()
    path.write_text("\n".join(text))
    assert path.read_text() == "\n".join(text)
    research = w/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round137:start -->"
    assert marker not in original
    block = marker+"\n"+"\n".join(text)+"\n<!-- trend-round137:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    final = w/"change_direction_round137_final_audit_2026-11-01.json"
    assert not final.exists()
    save(final, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "report_rows": 126, "candidate_best_hits": summary[best]["hits"],
        "historical_best_hits": historical, "goal_required_hits": 168,
        "goal_achieved": max(historical, summary[best]["hits"]) >= 168,
        "sources_rechecked": len(hashes), "source_hashes": hashes,
        "untouched_holdout": False, "production_activation": False})
    print("FINAL137_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    w = ROOT.parent
    sources()
    path = w/"change_direction_round137_pipeline_2026-11-01.json"
    assert not path.exists()
    state = {"status": "RUNNING", "stage": "training", "pid": os.getpid(),
        "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(path, state)
    script = "scripts/research/research_three_state_gain.py"
    stages = [
        ("training", [script]),
        ("verification", [script, "--verify"]),
        ("metrics", ["scripts/verify_change_probability_metrics.py", "--source",
            str(w/"change_direction_round137_2026-10-31"), "--receipt",
            str(w/"change_direction_round137_metrics_2026-10-31.json")]),
        ("risk", ["scripts/research/diagnose_scheme_gain_results.py", "--rounds", "137",
            "--output", str(w/"change_direction_round137_day_risk_audit_2026-10-31.json")])]
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(path, state)
            print("STAGE137", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        state.update(status="PASS", stage="complete")
        save(path, state)
        report()
    except Exception as error:
        state.update(status="FAILED", error=f"{type(error).__name__}: {error}")
        save(path, state)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    execute()
