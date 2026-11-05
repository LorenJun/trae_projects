"""第141轮局部市场权重完整训练、独立重拟合和真实风险报告。"""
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
from scripts.diagnose_change_expanded_results import day_block_bootstrap
from scripts.research.diagnose_scheme_gain_results import audit_records
from scripts.research.research_market_margin_pipeline import assessment, comparison
from scripts.research.research_market_local_models import sources, FOLDER, SPECS, RECEIPT as VP
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK/"change_direction_round141_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round141_metrics_2026-11-01.json"
RP = WORK/"change_direction_round141_day_risk_audit_2026-11-01.json"


def risk():
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")
    names = list(rows[0]["arms"])
    baseline = {r["id"]: r["arms"]["round94_best"] for r in rows}
    groups = {"overall": {"all": rows},
        "by_league": {l: [r for r in rows if r["league"] == l] for l in summary["by_league"]},
        "by_month": {m: [r for r in rows if r["date"][:7] == m] for m in summary["by_month"]}}
    detail, checks = {}, 0
    for scope, grouped in groups.items():
        detail[scope] = {}
        for group, selected in grouped.items():
            detail[scope][group] = {}
            for n in names:
                detail[scope][group][n] = assessment(selected, n, baseline)
                checks += 1
    detail["whole_day_bootstrap_descriptive"] = {
        n: day_block_bootstrap(rows, n, baseline) for n in names}
    native_path = WORK/"change_direction_recovered_history_2026-10-31/features.json"
    native = {r["id"]: r for r in load(native_path)}
    folds = load(FOLDER/"folds.json")
    detail["independent_fold_coverage"] = audit_records(folds, {r["id"]: r for r in rows}, native)
    detail["local_weight_diagnostics"] = {}
    for n in SPECS:
        metas = [m for f in folds for m in f["schemes"][n]["targets"].values()]
        assert len(metas) == 258
        detail["local_weight_diagnostics"][n] = {
            "target_calls": len(metas), "learned": sum(m["learned"] for m in metas),
            "cold_ids": [m["target_id"] for m in metas if not m["learned"]],
            "ess_range": [min(m["effective_sample_size"] for m in metas),
                max(m["effective_sample_size"] for m in metas)],
            "raw_rows_range": [min(m["raw_training_rows"] for m in metas),
                max(m["raw_training_rows"] for m in metas)],
            "by_target": {m["target_id"]: {k: v for k, v in m.items() if k in
                ("raw_training_rows", "effective_sample_size", "class_rows",
                "class_normalized_weight", "kernel_range", "raw_weight_range",
                "cold_start_reasons", "learned")} for m in metas}}
    local_comparisons, design_comparisons = {}, {}
    for h in (.5, 1.):
        for suffix in ("", "_market25", "_round94_25"):
            compact = f"market_local141_compact_h{h}"+suffix
            expanded = f"market_local141_expanded_h{h}"+suffix
            design_comparisons[expanded] = comparison(rows, compact, expanded)
            for d in ("compact", "expanded"):
                candidate = f"market_local141_{d}_h{h}"+suffix
                control = f"market_exposure139_{d}_ridge0.3"+suffix
                local_comparisons[candidate] = comparison(rows, control, candidate)
    detail["matched_local_comparisons"] = local_comparisons
    detail["matched_design_comparisons"] = design_comparisons
    hashes = dict(load(FOLDER/"model_source_hashes.json"))
    for p in (Path(__file__).resolve(), VP, MP, native_path):
        hashes[str(p)] = digest(p)
    for name in ("predictions", "folds", "summary", "features", "model_policy", "model_source_hashes"):
        p = FOLDER/(name+".json")
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    assert checks == 174*8 and not RP.exists()
    save(RP, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY",
        "independent_scalar_metric_groups": checks, "full_target_denominator": 258,
        "rounds": {"141": detail}, "source_hashes": hashes, "untouched_holdout": False,
        "selection_bias_corrected": False, "production_activation": False})


def report():
    assert load(STATE)["status"] == "PASS"
    v, m, rr = load(VP), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["target_pollution_checks"] == v["independent_kernel_checks"] == 1032
    assert m["independent_probability_metric_groups"] == 174*8
    assert rr["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    r = rr["rounds"]["141"]
    assert r["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")["overall"]
    new = [n for n in summary if n.startswith("market_local141_")]
    assert len(summary) == 174 and len(new) == 12
    for n, q in summary.items():
        assert q == metrics(rows, n)
    parent = {q["id"]: q for q in load(WORK/"change_direction_round140_2026-11-01/predictions.json")}
    assert all(all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items()) for q in rows)
    best = max(new, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in new)
    lines = ["# 第141轮：目标市场邻域的联赛独立趋势NLL", "",
        f"真实三盘历史池1433场；完整目标258场。新增最高{summary[best]['hits']}/258，"
        f"继承历史最高{historical}/258；超过65%至少需要168命中。",
        "固定58/122维，两核宽0.5/1.0，ridge0.3，截距L2为0.1。"
        "所有历史ID保留，按赛前欧赔clr距离和季节权重加权，不按目标赛果取邻居。",
        "同联赛严格早于目标北京日；历史数和ESS均至少30且三类齐全方可拟合。"
        "局部均值、方差、NLL仅用历史权重；不足时原样保留真实market并公开原因。",
        "目标label/比分/xG污染不得改变权重或预测；未独立校准的NLL概率不证明未来命中率。",
        "", "| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for n in new:
        q, d = summary[n], r["overall"]["all"][n]
        high = d["high_confidence_errors"]["0.7"]
        lines.append(f"| {n} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
            f"{q['brier']:.6f} | {d['ece10_descriptive']:.6f} | {high['errors']}/{high['samples']} |")
    lines += ["", "| 模型 | 原始历史行数范围 | ESS范围 | 已学习/258 | 冷启动数 |",
        "|---|---|---|---:|---:|"]
    for n, d in r["local_weight_diagnostics"].items():
        lines.append(f"| {n} | {d['raw_rows_range']} | {d['ess_range']} | "
            f"{d['learned']} | {len(d['cold_ids'])} |")
    for key, title in (("matched_local_comparisons", "同设计对139全联赛权重"),
            ("matched_design_comparisons", "同核宽扩展对紧凑设计")):
        lines += ["", f"## {title}", "",
            "| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |",
            "|---|---|---:|---:|---:|---:|"]
        for c in r[key].values():
            a, b = (summary[c[k]] for k in ("control", "candidate"))
            q = c["metrics"]
            lines.append(f"| {c['candidate']} | {c['control']} | "
                f"{q['gain_vs_round94']}/{q['loss_vs_round94']} | {q['net_vs_round94']} | "
                f"{b['nll']-a['nll']:.6f} | {b['brier']-a['brier']:.6f} |")
    lines += ["", "## 各联赛完整分母", "",
        "| 联赛 | 新方案 | 分母 | 命中 | NLL | Brier | ECE10 |",
        "|---|---|---:|---:|---:|---:|---:|"]
    for league, results in r["by_league"].items():
        for n in new:
            q = results[n]
            lines.append(f"| {league} | {n} | {q['samples']} | {q['hits']} | "
                f"{q['nll']:.6f} | {q['brier']:.6f} | {q['ece10_descriptive']:.6f} |")
    interval = r["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    lines += ["", "## 核验与限制", "",
        f"1032次完整独立重拟合；全坐标数值梯度{v['gradient_coordinates']}项，"
        f"最大误差{v['max_numeric_gradient_error']:.3g}，"
        f"标量梯度最大误差{v['max_scalar_gradient_error']:.3g}。"
        f"目标污染及零系数市场还原各{v['target_pollution_checks']}组。",
        f"新增最高{best}的整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%；"
        f"混淆矩阵{summary[best]['confusion_actual_rows']}。",
        "174项全量/联赛/月共1392组指标已独立复算；全量置信桶、错判ID、"
        "整日bootstrap和逐目标权重诊断保存于风险JSON。",
        "队列反复查看，多轮搜索未校正，未触碰留出集不存在。"
        "历史事后重抓市场仅用于研究；94仅作固定目标融合对照。"
        "不筛样、不拼接联赛赢家、不自动激活生产。",
        "", "## 证据文件", "",
        f"- [逐目标独立核验](file://{VP})",
        f"- [独立概率指标](file://{MP})",
        f"- [风险与全量来源散列](file://{RP})", ""]
    hashes = {**rr["source_hashes"], **v["source_hashes"], **m["source_hashes"]}
    for p in (VP, MP, RP, STATE):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    path = WORK/"change_direction_round141_method_2026-11-01.md"
    assert not path.exists()
    text = "\n".join(lines)
    path.write_text(text)
    assert path.read_text() == text
    research = WORK/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round141:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round141:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    fp = WORK/"change_direction_round141_final_audit_2026-11-01.json"
    assert not fp.exists()
    save(fp, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
        "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
        "sources_rechecked": len(hashes), "source_hashes": hashes, "report_rows": 12,
        "untouched_holdout": False, "production_activation": False})
    print("FINAL141_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    sources()
    assert not STATE.exists()
    state = {"status": "RUNNING", "stage": "training", "pid": os.getpid(),
        "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_local_models.py"
    stages = [("training", [script]), ("verification", [script, "--verify"]),
        ("metrics", ["scripts/verify_change_probability_metrics.py",
            "--source", str(FOLDER), "--receipt", str(MP)])]
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(STATE, state)
            print("STAGE141", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        state["stage"] = "risk"
        save(STATE, state)
        risk()
        state.update(status="PASS", stage="complete")
        save(STATE, state)
        report()
    except Exception as error:
        state.update(status="FAILED", error=f"{type(error).__name__}: {error}")
        save(STATE, state)
        traceback.print_exc()
        raise


if __name__ == "__main__":
    execute()
