"""第143轮市场起点树模型全链训练、标量核验、风险与最终来源复读。"""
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
from scripts.research.research_market_tree_models import sources, FOLDER, SPECS, RECEIPT as VP
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK/"change_direction_round143_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round143_metrics_2026-11-01.json"
RP = WORK/"change_direction_round143_day_risk_audit_2026-11-01.json"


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
            for name in names:
                detail[scope][group][name] = assessment(selected, name, baseline)
                checks += 1
    detail["whole_day_bootstrap_descriptive"] = {
        name: day_block_bootstrap(rows, name, baseline) for name in names}
    native_path = WORK/"change_direction_recovered_history_2026-10-31/features.json"
    native = {r["id"]: r for r in load(native_path)}
    folds = load(FOLDER/"folds.json")
    detail["independent_fold_coverage"] = audit_records(folds, {r["id"]: r for r in rows}, native)
    pool = load(FOLDER/"features.json")
    for fold in folds:
        expected = [r["id"] for r in pool if r["date"] < fold["date"] and r["league"] == fold["league"]]
        assert expected == fold["training_ids"]
    detail["training_diagnostics"] = {
        name: {"fold_calls": len(folds), "learned_folds": sum(f["schemes"][name]["learned"] for f in folds),
            "by_fold": [{"date": f["date"], "league": f["league"],
                **{k: v for k, v in f["schemes"][name].items() if k in
                    ("raw_training_rows", "cold_start_reasons", "learned")}} for f in folds]}
        for name in SPECS}
    linear, design = {}, {}
    for depth in (1, 2):
        for suffix in ("", "_market25", "_round94_25"):
            compact = f"market_tree143_compact_depth{depth}"+suffix
            expanded = f"market_tree143_expanded_depth{depth}"+suffix
            design[expanded] = comparison(rows, compact, expanded)
            for d in ("compact", "expanded"):
                candidate = f"market_tree143_{d}_depth{depth}"+suffix
                control = f"market_exposure139_{d}_ridge0.3"+suffix
                linear[candidate] = comparison(rows, control, candidate)
    detail["matched_design_and_fusion_linear_comparisons_different_model_families"] = linear
    detail["matched_depth_design_comparisons"] = design
    hashes = dict(load(FOLDER/"model_source_hashes.json"))
    for p in (Path(__file__).resolve(), VP, MP, native_path):
        hashes[str(p)] = digest(p)
    for name in ("predictions", "folds", "summary", "features", "model_policy", "model_source_hashes"):
        p = FOLDER/(name+".json")
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    assert checks == 198*8 and not RP.exists()
    save(RP, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY",
        "independent_scalar_metric_groups": checks, "full_target_denominator": 258,
        "rounds": {"143": detail}, "source_hashes": hashes, "untouched_holdout": False,
        "selection_bias_corrected": False, "production_activation": False})


def report():
    assert load(STATE)["status"] == "PASS"
    v, m, rr = load(VP), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["target_pollution_checks"] == 352
    assert v["weighted_nll_steps"] == 352*80 and v["tree_fits"] == 352*80*3
    assert m["independent_probability_metric_groups"] == 198*8
    assert rr["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    r = rr["rounds"]["143"]
    assert r["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")["overall"]
    new = [n for n in summary if n.startswith("market_tree143_")]
    assert len(summary) == 198 and len(new) == 12
    for n, q in summary.items():
        assert q == metrics(rows, n)
    parent = {q["id"]: q for q in load(WORK/"change_direction_round142_2026-11-01/predictions.json")}
    assert all(all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items()) for q in rows)
    best = max(new, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in new)
    lines = ["# 第143轮：真实市场起点的浅层树趋势残差", "",
        f"真实三盘训练池1433场，完整目标258场；新增最高{summary[best]['hits']}/258，"
        f"继承历史最高{historical}/258；目标至少168命中。",
        "风险：队列已反复查看，多轮搜索选择偏差未校正，没有未触碰留出集；"
        "历史事后重抓市场只作研究，不冒称线上赛前冻结证据。",
        "紧凑58/扩展122维×树深1/2；同联赛严格早于目标北京日，全部历史ID保留。"
        "旧季权重0.25、当前1，float32输入。真实market对数概率起点，80固定步、学习率0.05。",
        "各类加权残差拟合平方误差树，最小叶原始样本25、种子143；"
        "叶更新为(2/3)×残差和/(Hessian和+0.3)，截断[-2,2]，三类逐行去均值。",
        "树分裂搜索由已登记scikit-learn实现提供；独立核验重拟合并逐节点标量遍历，"
        "不冒称独立实现最优分裂搜索。早期compact已用过无market起点树，本轮不是首次使用树。",
        "完整历史至少30且三类齐全；资格不足返回market。目标标签、比分和xG不参与拟合。",
        "", "| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for n in new:
        q, d = summary[n], r["overall"]["all"][n]
        high = d["high_confidence_errors"]["0.7"]
        lines.append(f"| {n} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
            f"{q['brier']:.6f} | {d['ece10_descriptive']:.6f} | {high['errors']}/{high['samples']} |")
    for key, title in (
            ("matched_design_and_fusion_linear_comparisons_different_model_families",
                "同设计同融合对139线性ridge0.3（不同模型族）"),
            ("matched_depth_design_comparisons", "同树深扩展对紧凑")):
        lines += ["", f"## {title}", "",
            "| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |",
            "|---|---|---:|---:|---:|---:|"]
        for c in r[key].values():
            a, b = (summary[c[k]] for k in ("control", "candidate"))
            q = c["metrics"]
            lines.append(f"| {c['candidate']} | {c['control']} | "
                f"{q['gain_vs_round94']}/{q['loss_vs_round94']} | {q['net_vs_round94']} | "
                f"{b['nll']-a['nll']:.6f} | {b['brier']-a['brier']:.6f} |")
    for scope, title in (("by_league", "各联赛完整分母"), ("by_month", "各月完整分母")):
        lines += ["", f"## {title}", "",
            "| 分组 | 新方案 | 分母 | 命中 | NLL | Brier | ECE10 |",
            "|---|---|---:|---:|---:|---:|---:|"]
        for group, results in r[scope].items():
            for n in new:
                q = results[n]
                lines.append(f"| {group} | {n} | {q['samples']} | {q['hits']} | "
                    f"{q['nll']:.6f} | {q['brier']:.6f} | {q['ece10_descriptive']:.6f} |")
    interval = r["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    lines += ["", "## 核验与限制", "",
        f"88折×4完整重拟合；{v['tree_fits']}棵树逐节点核验，"
        f"{v['scalar_leaf_ids']}项训练/目标叶ID，{v['leaf_statistics']}项叶统计；"
        f"叶统计最大误差{v['max_leaf_statistic_error']:.3g}，"
        f"最终标量概率最大误差{v['max_scalar_probability_error']:.3g}。",
        f"{v['weighted_nll_steps']}项逐步加权NLL，{v['centered_update_rows']}项三类去均值，"
        f"{v['target_pollution_checks']}组目标污染，{v['zero_step_market_checks']}项零步market。",
        f"新增最高{best}整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%；"
        f"混淆矩阵{summary[best]['confusion_actual_rows']}。",
        "198项全量/联赛/月共1584组独立概率与风险指标；置信桶、错判ID、"
        "完整历史资格及整日bootstrap见风险JSON。概率未额外独立校准。",
        "94只作固定目标融合；不筛样、不拼接联赛赢家、不自动激活生产。",
        "", "## 证据文件", "",
        f"- [独立重拟合](file://{VP})", f"- [概率指标](file://{MP})",
        f"- [风险与来源](file://{RP})", ""]
    hashes = {**rr["source_hashes"], **v["source_hashes"], **m["source_hashes"]}
    for p in (VP, MP, RP, STATE):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    path = WORK/"change_direction_round143_method_2026-11-01.md"
    assert not path.exists()
    text = "\n".join(lines)
    path.write_text(text)
    assert path.read_text() == text
    research = WORK/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round143:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round143:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    fp = WORK/"change_direction_round143_final_audit_2026-11-01.json"
    assert not fp.exists()
    save(fp, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
        "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
        "sources_rechecked": len(hashes), "source_hashes": hashes, "report_rows": 12,
        "untouched_holdout": False, "production_activation": False})
    print("FINAL143_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    sources()
    assert not STATE.exists()
    state = {"status": "RUNNING", "stage": "training", "pid": os.getpid(),
        "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_tree_models.py"
    stages = [("training", [script]), ("verification", [script, "--verify"]),
        ("metrics", ["scripts/verify_change_probability_metrics.py",
            "--source", str(FOLDER), "--receipt", str(MP)])]
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(STATE, state)
            print("STAGE143", stage, flush=True)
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
