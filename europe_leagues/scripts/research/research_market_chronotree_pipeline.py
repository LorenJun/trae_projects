"""第144轮时间分段结构/估计模型完整链路和最终来源复读。"""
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
from scripts.research.research_market_chronotree_models import sources, FOLDER, SPECS, RECEIPT as VP
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK/"change_direction_round144_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round144_metrics_2026-11-01.json"
RP = WORK/"change_direction_round144_day_risk_audit_2026-11-01.json"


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
    diagnostics = {name: {"fold_calls": len(folds), "learned_folds": 0, "by_fold": []} for name in SPECS}
    subgroup_checks = 0
    for fold in folds:
        expected = [r["id"] for r in pool if r["date"] < fold["date"] and r["league"] == fold["league"]]
        assert expected == fold["training_ids"]
        for name, meta in fold["schemes"].items():
            assert set(meta["early_ids"]+meta["late_ids"]) == set(expected)
            assert not set(meta["early_ids"]) & set(meta["late_ids"])
            assert not {native[k]["date"] for k in meta["early_ids"]} & {
                native[k]["date"] for k in meta["late_ids"]}
            for segment in ("early", "late"):
                ids = meta[segment+"_ids"]
                assert all(native[k]["date"] < fold["date"] and native[k]["league"] == fold["league"]
                    for k in ids)
                subgroup_checks += len(ids)
            core_key = "early_fit" if SPECS[name]["method"] == "separated" else "late_fit"
            if meta["learned"]:
                assert meta[core_key]["training_ids"] == meta[
                    "early_ids" if core_key == "early_fit" else "late_ids"]
            sparse, affected = 0, set()
            for step in meta["estimation_steps"]:
                for leaves in step["classes"]:
                    for leaf in leaves:
                        assert set(leaf["target_ids"]) <= set(fold["target_ids"])
                        assert leaf["active"] == (leaf["n"] >= 10)
                        if not leaf["active"]:
                            assert leaf["update"] == 0.
                            sparse += 1
                            affected.update(leaf["target_ids"])
            diagnostics[name]["learned_folds"] += meta["learned"]
            diagnostics[name]["by_fold"].append({"date": fold["date"], "league": fold["league"],
                **{k: meta[k] for k in ("raw_training_rows", "early_rows", "late_rows",
                    "early_classes", "late_classes", "early_current_rows", "late_current_rows",
                    "learned", "cold_start_reasons", "boundary")},
                "sparse_estimation_leaf_step_class_count": sparse,
                "targets_touched_by_sparse_leaves": sorted(affected)})
    detail["training_diagnostics"] = diagnostics
    detail["independent_subgroup_identity_checks"] = subgroup_checks
    separated_vs_late, full_comparisons = {}, {}
    for d in ("compact", "expanded"):
        for depth in (1, 2):
            for suffix in ("", "_market25", "_round94_25"):
                separated = f"market_chronotree144_separated_{d}_depth{depth}"+suffix
                late = f"market_chronotree144_late_only_{d}_depth{depth}"+suffix
                full = f"market_tree143_{d}_depth{depth}"+suffix
                separated_vs_late[separated] = comparison(rows, late, separated)
                for candidate in (separated, late):
                    full_comparisons[candidate] = comparison(rows, full, candidate)
    detail["matched_separated_vs_late"] = separated_vs_late
    detail["matched_method_vs_full143"] = full_comparisons
    hashes = dict(load(FOLDER/"model_source_hashes.json"))
    for p in (Path(__file__).resolve(), VP, MP, native_path):
        hashes[str(p)] = digest(p)
    for name in ("predictions", "folds", "summary", "features", "model_policy", "model_source_hashes"):
        p = FOLDER/(name+".json")
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    assert checks == 222*8 and not RP.exists()
    save(RP, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY",
        "independent_scalar_metric_groups": checks, "full_target_denominator": 258,
        "rounds": {"144": detail}, "source_hashes": hashes,
        "untouched_holdout": False, "selection_bias_corrected": False, "production_activation": False})


def report():
    assert load(STATE)["status"] == "PASS"
    v, m, rr = load(VP), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["target_pollution_checks"] == v["partition_checks"] == 704
    assert m["independent_probability_metric_groups"] == 222*8
    assert rr["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    r = rr["rounds"]["144"]
    assert r["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    learned = sum(q["learned_folds"] for q in r["training_diagnostics"].values())
    separated_learned = sum(q["learned_folds"] for n, q in r["training_diagnostics"].items()
        if SPECS[n]["method"] == "separated")
    assert v["core_tree_fits"] == learned*80*3
    assert v["core_weighted_nll_steps"] == learned*80
    assert v["estimation_weighted_nll_steps"] == separated_learned*80
    assert v["late_structure_pollution_checks"] == separated_learned
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")["overall"]
    new = [n for n in summary if n.startswith("market_chronotree144_")]
    assert len(summary) == 222 and len(new) == 24
    for name, q in summary.items():
        assert q == metrics(rows, name)
    parent = {q["id"]: q for q in load(WORK/"change_direction_round143_2026-11-01/predictions.json")}
    assert all(all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items()) for q in rows)
    best = max(new, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in new)
    lines = ["# 第144轮：历史日期块分离的树结构与近期叶估计", "",
        f"真实三盘训练池1433场、完整目标258场；新增最高{summary[best]['hits']}/258，"
        f"继承历史最高{historical}/258；目标至少168命中。",
        "风险：没有未触碰留出集，多轮搜索选择偏差未校正，历史事后重抓市场仅作研究。",
        "本轮在143流水线运行、尚未查看其真实成绩时预登记。每折完整历史唯一日期"
        "的中位位置划分早晚完整日期块，不按目标赛果或历史标签选择界点。",
        "58/122维×深度1/2×结构/估计分离或晚段独立训练。早段结构链完全不读晚段监督；"
        "晚段沿早段固定树估计自己的叶更新。晚段对照复用143核心只在同一晚段拟合。",
        "共用80步、学习率0.05、结构叶25、种子143、旧季权重0.25、叶L2分母0.3；"
        "晚段估计叶原始行少于10则更新0，保留目标。三类更新去均值，截断[-2,2]。",
        "分离要求早晚各60且各三类齐全，晚段对照沿用至少30且三类齐全；"
        "资格不足返回market。减少数据和旧结构失效都可能降低成绩。",
        "", "| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for name in new:
        q, d = summary[name], r["overall"]["all"][name]
        high = d["high_confidence_errors"]["0.7"]
        lines.append(f"| {name} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
            f"{q['brier']:.6f} | {d['ece10_descriptive']:.6f} | {high['errors']}/{high['samples']} |")
    for key, title in (("matched_separated_vs_late", "同设计同深度分离对晚段训练"),
            ("matched_method_vs_full143", "同设计同深度对143全历史")):
        lines += ["", f"## {title}", "", "| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |",
            "|---|---|---:|---:|---:|---:|"]
        for c in r[key].values():
            a, b = (summary[c[k]] for k in ("control", "candidate"))
            q = c["metrics"]
            lines.append(f"| {c['candidate']} | {c['control']} | "
                f"{q['gain_vs_round94']}/{q['loss_vs_round94']} | {q['net_vs_round94']} | "
                f"{b['nll']-a['nll']:.6f} | {b['brier']-a['brier']:.6f} |")
    for scope, title in (("by_league", "各联赛完整分母"), ("by_month", "各月完整分母")):
        lines += ["", f"## {title}", "", "| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |",
            "|---|---|---:|---:|---:|---:|---:|"]
        for group, results in r[scope].items():
            for name in new:
                q = results[name]
                lines.append(f"| {group} | {name} | {q['samples']} | {q['hits']} | "
                    f"{q['nll']:.6f} | {q['brier']:.6f} | {q['ece10_descriptive']:.6f} |")
    interval = r["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    lines += ["", "## 独立核验与限制", "",
        f"704次完整重拟合，实际学习{learned}次，{v['core_tree_fits']}棵结构树；"
        f"结构/对照标量叶ID{v['core_scalar_leaf_ids']}项，晚段估计叶ID"
        f"{v['estimation_scalar_leaf_ids']}项；估计叶统计"
        f"{v['estimation_leaf_statistics']}项，稀疏估计叶{v['sparse_estimation_leaves']}项。",
        f"目标污染704组、晚段监督污染结构不变{v['late_structure_pollution_checks']}组；"
        f"结构/对照NLL逐步{v['core_weighted_nll_steps']}项，估计链"
        f"{v['estimation_weighted_nll_steps']}项。估计统计最大误差"
        f"{v['max_estimation_statistic_error']:.3g}，概率最大误差"
        f"{v['max_estimation_probability_error']:.3g}。",
        f"新增最高{best}整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%；"
        f"混淆矩阵{summary[best]['confusion_actual_rows']}。",
        "222项全量/联赛/月1776组指标独立复算；早晚规模、类别、当前季数量、"
        "稀疏叶与受影响目标ID、置信错误及整日bootstrap见风险JSON。",
        "日期分离训练不消除重复查看目标队列的选择偏差；概率未额外独立校准。"
        "94只作固定目标融合，不筛样、不拼接联赛赢家，不激活生产。",
        "", "## 证据文件", "", f"- [独立重拟合](file://{VP})",
        f"- [独立指标](file://{MP})", f"- [风险审计](file://{RP})", ""]
    hashes = {**rr["source_hashes"], **v["source_hashes"], **m["source_hashes"]}
    for p in (VP, MP, RP, STATE):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    path = WORK/"change_direction_round144_method_2026-11-01.md"
    assert not path.exists()
    text = "\n".join(lines)
    path.write_text(text)
    assert path.read_text() == text
    research = WORK/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round144:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round144:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    fp = WORK/"change_direction_round144_final_audit_2026-11-01.json"
    assert not fp.exists()
    save(fp, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
        "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
        "sources_rechecked": len(hashes), "source_hashes": hashes, "report_rows": 24,
        "untouched_holdout": False, "production_activation": False})
    print("FINAL144_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    sources()
    assert not STATE.exists()
    state = {"status": "RUNNING", "stage": "training", "pid": os.getpid(),
        "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_chronotree_models.py"
    stages = [("training", [script]), ("verification", [script, "--verify"]),
        ("metrics", ["scripts/verify_change_probability_metrics.py",
            "--source", str(FOLDER), "--receipt", str(MP)])]
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(STATE, state)
            print("STAGE144", stage, flush=True)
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
