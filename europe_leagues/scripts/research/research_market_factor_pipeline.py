"""第142轮分解趋势模型的完整训练、独立重拟合与风险报告。"""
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
from scripts.research.research_market_factor_models import sources, FOLDER, SPECS, RECEIPT as VP
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK/"change_direction_round142_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round142_metrics_2026-11-01.json"
RP = WORK/"change_direction_round142_day_risk_audit_2026-11-01.json"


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
    conditional_checks = 0
    for fold in folds:
        for meta in fold["schemes"].values():
            assert len(meta["conditional_training_ids"]) == len(set(meta["conditional_training_ids"]))
            expected = [key for key in meta["training_ids"] if native[key]["label"] in (0, 2)]
            assert meta["conditional_training_ids"] == expected
            conditional_checks += len(expected)
    detail["conditional_supervision_identity_checks"] = conditional_checks
    detail["training_diagnostics"] = {
        n: {"fold_calls": len(folds), "learned_folds": sum(f["schemes"][n]["learned"] for f in folds),
            "by_fold": [{"date": f["date"], "league": f["league"],
                **{k: v for k, v in f["schemes"][n].items() if k in
                    ("raw_training_rows", "conditional_training_rows", "cold_start_reasons", "learned")}}
                for f in folds]} for n in SPECS}
    factor_comparisons, design_comparisons = {}, {}
    for ridge in (.3, 3.):
        for suffix in ("", "_market25", "_round94_25"):
            compact = f"market_factor142_compact_ridge{ridge}"+suffix
            expanded = f"market_factor142_expanded_ridge{ridge}"+suffix
            design_comparisons[expanded] = comparison(rows, compact, expanded)
            for d in ("compact", "expanded"):
                candidate = f"market_factor142_{d}_ridge{ridge}"+suffix
                control = f"market_exposure139_{d}_ridge{ridge}"+suffix
                factor_comparisons[candidate] = comparison(rows, control, candidate)
    detail["matched_factor_comparisons"] = factor_comparisons
    detail["matched_design_comparisons"] = design_comparisons
    hashes = dict(load(FOLDER/"model_source_hashes.json"))
    for p in (Path(__file__).resolve(), VP, MP, native_path):
        hashes[str(p)] = digest(p)
    for name in ("predictions", "folds", "summary", "features", "model_policy", "model_source_hashes"):
        p = FOLDER/(name+".json")
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    assert checks == 186*8 and not RP.exists()
    save(RP, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY",
        "independent_scalar_metric_groups": checks, "full_target_denominator": 258,
        "rounds": {"142": detail}, "source_hashes": hashes, "untouched_holdout": False,
        "selection_bias_corrected": False, "production_activation": False})


def report():
    assert load(STATE)["status"] == "PASS"
    v, m, rr = load(VP), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["target_pollution_checks"] == 352
    assert m["independent_probability_metric_groups"] == 186*8
    assert rr["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    r = rr["rounds"]["142"]
    assert r["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")["overall"]
    new = [n for n in summary if n.startswith("market_factor142_")]
    assert len(summary) == 186 and len(new) == 12
    for n, q in summary.items():
        assert q == metrics(rows, n)
    parent = {q["id"]: q for q in load(WORK/"change_direction_round141_2026-11-01/predictions.json")}
    assert all(all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items()) for q in rows)
    best = max(new, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in new)
    lines = ["# 第142轮：平局与非平局主客方向分解NLL", "",
        f"真实三盘训练池1433场；完整目标258场。新增最高{summary[best]['hits']}/258，"
        f"继承历史最高{historical}/258；目标至少168命中。",
        "同联赛严格早于目标北京日，完整历史用于平局监督，非平局历史用于条件主客监督；"
        "条件定义不删除任何目标。58/122维，ridge0.3/3，截距L2为0.1，旧季权重0.25。",
        "两阶段共享完整历史权重标准化。真实市场draw/non-draw与home/away对数赔率为偏置；"
        "二项NLL输出按概率恒等式合成，不设置平局阈值。",
        "早期compact研究已尝试无市场偏置的层级分类；本轮检验真实市场偏置与"
        "58/122维匹配设计的条件残差，不把分解恒等式描述为首次出现。",
        "完整历史与非平局历史各至少30且对应类别齐全；不足时目标原样保留market。"
        "目标赛果不参与拟合，NLL概率未经额外独立校准。",
        "", "| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for n in new:
        q, d = summary[n], r["overall"]["all"][n]
        high = d["high_confidence_errors"]["0.7"]
        lines.append(f"| {n} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
            f"{q['brier']:.6f} | {d['ece10_descriptive']:.6f} | {high['errors']}/{high['samples']} |")
    for key, title in (("matched_factor_comparisons", "同设计对139三类NLL"),
            ("matched_design_comparisons", "同正则扩展对紧凑设计")):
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
        f"88折×4完整重拟合，实际二项重拟合{v['binary_refits']}次；"
        f"独立全坐标梯度{v['gradient_coordinates']}项，最大误差"
        f"{v['max_numeric_gradient_error']:.3g}，标量梯度最大误差"
        f"{v['max_scalar_gradient_error']:.3g}；目标污染{v['target_pollution_checks']}组。",
        f"新增最高{best}的整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%；"
        f"混淆矩阵{summary[best]['confusion_actual_rows']}。",
        "186项全量/联赛/月共1488组独立指标；置信桶、错判ID、整日bootstrap、"
        "完整与条件训练分母见风险JSON与折元数据。",
        "队列反复查看，多轮搜索未校正，没有未触碰留出集；历史事后重抓市场仅作研究。"
        "94仅为固定目标融合对照，不冒称线上赛前冻结证据。"
        "不筛样、不拼接联赛赢家、不自动激活生产。",
        "", "## 证据文件", "",
        f"- [独立重拟合与监督核验](file://{VP})",
        f"- [独立概率指标](file://{MP})",
        f"- [风险与来源散列](file://{RP})", ""]
    hashes = {**rr["source_hashes"], **v["source_hashes"], **m["source_hashes"]}
    for p in (VP, MP, RP, STATE):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    path = WORK/"change_direction_round142_method_2026-11-01.md"
    assert not path.exists()
    text = "\n".join(lines)
    path.write_text(text)
    assert path.read_text() == text
    research = WORK/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round142:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round142:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    fp = WORK/"change_direction_round142_final_audit_2026-11-01.json"
    assert not fp.exists()
    save(fp, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
        "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
        "sources_rechecked": len(hashes), "source_hashes": hashes, "report_rows": 12,
        "untouched_holdout": False, "production_activation": False})
    print("FINAL142_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    sources()
    assert not STATE.exists()
    state = {"status": "RUNNING", "stage": "training", "pid": os.getpid(),
        "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_factor_models.py"
    stages = [("training", [script]), ("verification", [script, "--verify"]),
        ("metrics", ["scripts/verify_change_probability_metrics.py",
            "--source", str(FOLDER), "--receipt", str(MP)])]
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(STATE, state)
            print("STAGE142", stage, flush=True)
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
