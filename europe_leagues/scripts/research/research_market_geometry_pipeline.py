"""第153轮完整执行、几何双头概率和逐日风险报告。"""
import os
from pathlib import Path
import statistics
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
from scripts.research.diagnose_market_earlystop_ranking_risk import weighted_pair_auc
from scripts.research.research_market_geometry_models import sources, freeze, FOLDER, SPECS, RECEIPT as VP
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK / "change_direction_round153_pipeline_2026-11-01.json"
MP = WORK / "change_direction_round153_metrics_2026-11-01.json"
RP = WORK / "change_direction_round153_day_risk_audit_2026-11-01.json"
REPORT = WORK / "change_direction_round153_method_2026-11-01.md"
FINAL = WORK / "change_direction_round153_final_audit_2026-11-01.json"


def risk():
    rows, summary = load(FOLDER / "predictions.json"), load(FOLDER / "summary.json")
    names = list(rows[0]["arms"])
    new = [name for name in names if name.startswith("market_geometry153_")]
    baseline = {row["id"]: row["arms"]["round94_best"] for row in rows}
    groups = {
        "overall": {"all": rows},
        "by_league": {league: [r for r in rows if r["league"] == league]
                      for league in summary["by_league"]},
        "by_month": {month: [r for r in rows if r["date"][:7] == month]
                     for month in summary["by_month"]}}
    detail, checks = {}, 0
    for scope, grouped in groups.items():
        detail[scope] = {}
        for group, selected in grouped.items():
            detail[scope][group] = {
                name: assessment(selected, name, baseline) for name in names}
            checks += len(names)
    ranked = ["market", "round94_best"]+new
    detail["whole_day_bootstrap_descriptive"] = {
        name: day_block_bootstrap(rows, name, baseline) for name in ranked}
    detail["bootstrap_scope"] = "12_new_fixed_models_and_2_fixed_baselines"
    detail["three_class_ranking_descriptive"] = {
        name: {str(c): weighted_pair_auc(rows, name, c, [1.]*len(rows)) for c in range(3)}
        for name in ranked}
    native_path = WORK / "change_direction_recovered_history_2026-10-31/features.json"
    native = {row["id"]: row for row in load(native_path)}
    folds = load(FOLDER / "folds.json")
    detail["independent_fold_coverage"] = audit_records(
        folds, {row["id"]: row for row in rows}, native)
    diagnostics = {}
    for name in SPECS:
        ds = [fold["schemes"][name] for fold in folds]
        learned = [record for record in ds if record["learned"]]
        record = {
            "learned_folds": len(learned), "fold_calls": 88,
            "selected_steps_counts": {
                str(s): sum(q["selected_steps"] == s for q in ds)
                for s in (0, 5, 10, 20, 40, 80)},
            "selected_offset_counts": {
                str(i/10): sum(q["selected_offset"] == i/10 for q in ds)
                for i in range(-4, 9)},
            "zero_lambda_target_ids": [
                key for fold in folds if fold["schemes"][name]["selected_lambda"] == 0
                for key in fold["target_ids"]],
            "cold_start_target_ids": [
                key for fold in folds if not fold["schemes"][name]["learned"]
                for key in fold["target_ids"]],
            "by_fold": [{
                **{key: fold[key] for key in ("date", "league", "target_ids")},
                **{key: fold["schemes"][name][key] for key in (
                    "boundary", "target_season", "current_history_days", "learned",
                    "cold_start_reasons", "selected_steps", "selected_lambda", "selected_offset")},
                "selection_rows": len(fold["schemes"][name]["selection_ids"]),
                "calibration_rows": len(fold["schemes"][name]["calibration_ids"])} for fold in folds]}
        for segment in ("selection", "calibration"):
            sizes = [len(q[segment+"_ids"]) for q in learned]
            record[segment+"_learned_min_median_max"] = (
                [min(sizes), statistics.median(sizes), max(sizes)] if sizes else [])
        diagnostics[name] = record
    detail["training_diagnostics"] = diagnostics
    detail["oof_cache_unique_fits"] = len(load(FOLDER / "oof_cache.json"))
    detail["oof_day_consumptions"] = sum(
        len(record["oof_days"]) for fold in folds for record in fold["schemes"].values())
    detail["matched_comparisons"] = {}
    for name in new:
        control = name.replace("market_geometry153_", "market_prequential152_")
        detail["matched_comparisons"][name+"::"+control] = comparison(rows, control, name)
    hashes = dict(load(FOLDER / "model_source_hashes.json"))
    for path in (Path(__file__).resolve(), VP, MP, native_path):
        hashes[str(path)] = digest(path)
    for name in (
        "predictions", "folds", "summary", "features", "model_policy", "model_source_hashes", "oof_cache"):
        path = FOLDER / (name+".json")
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    assert checks == 2640 and not RP.exists()
    save(RP, {
        "status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
        "independent_scalar_metric_groups": checks, "rounds": {"153": detail},
        "source_hashes": hashes, "untouched_holdout": False,
        "selection_bias_corrected": False, "production_activation": False})


def report():
    assert load(STATE)["status"] == "PASS"
    v, m, rr = load(VP), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["partition_checks"] == v["target_pollution_checks"] == 352
    assert v["independent_vector_checks"] == 5732
    assert m["independent_probability_metric_groups"] == 2640
    r = rr["rounds"]["153"]
    assert r["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    learned = sum(record["learned_folds"] for record in r["training_diagnostics"].values())
    selected = sum(sum(int(key)*count for key, count in record["selected_steps_counts"].items())
                   for record in r["training_diagnostics"].values())
    assert v["shrink_optimality_checks"] == learned*6 and v["offset_candidate_checks"] == learned*13
    assert v.get("full_tree_fits", 0) == selected*2
    assert v["oof_unique_fit_calls"] == r["oof_cache_unique_fits"]
    assert v["oof_day_identity_checks"] == r["oof_day_consumptions"]
    assert v["oof_checks"]["target_pollution_checks"] == v["oof_unique_fit_calls"]
    rows, summary = load(FOLDER / "predictions.json"), load(FOLDER / "summary.json")["overall"]
    new = [name for name in summary if name.startswith("market_geometry153_")]
    assert len(summary) == 330 and len(new) == 12
    assert all(record == metrics(rows, name) for name, record in summary.items())
    best = max(new, key=lambda name: summary[name]["hits"])
    historical = max(q["hits"] for name, q in summary.items() if name not in new)
    lines = [
        "# 第153轮：平局过程几何与主客方向双输入", "",
        f"真实三盘历史1433场，完整目标258场、88折。新增最高{summary[best]['hits']}/258；"
        f"继承历史最高{historical}/258；目标至少168/258。",
        "风险：绝对差可能损失有用方向信息，平局头还移除了28维调整状态字段；"
        "不能把结果差归因为单一绝对值效果。小校准段和共享OOF训练资料仍有方差与相关性。"
        "重复研究258场的选择偏差未校正，没有未触碰留出集；整日bootstrap仅为描述。",
        "平局头54/118维：两队24维过程均值与绝对差、两组预期过程总和与绝对差、两项"
        "合计变化；扩展比分状态暴露前48维差取绝对值，后16维均值保留。"
        "主客条件头保持58/122维原始方向输入及非平局监督。"
        "过程摘要交换不变是代数性质，不代表真实主客比赛或最终三类预测等价。",
        "日期、资格及选择协议保持第152轮：每个历史北京日仅用同联赛严格更早数据训练并冻结"
        "六检查点。外层仅消费本季目标日前历史日，以75%日期边界选轮/校准，至少3日、"
        "两段各至少5行，每个历史日拟合至少30行且三类齐全，资格不足精确market。"
        "两个二元NLL树，旧季权重0.25，学习率0.05、叶L2=0.3、有效叶25、截断2、种子143。"
        "联合NLL选轮和连续收缩；13档平局偏移在NLL增加≤0.01内最大化命中率−0.05×改判率。"
        "最后完整过去重拟合。较早标签允许进入较晚历史日训练；校准标签不能影响较早选轮。"
        "校准到选轮污染验收为12组合成模型，真实窗口另逐项核对身份，不冒称352组该项实验。",
        "", "| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for name in new:
        q, d = summary[name], r["overall"]["all"][name]
        high = d["high_confidence_errors"]["0.7"]
        lines.append(
            f"| {name} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
            f"{q['brier']:.6f} | {d['ece10_descriptive']:.6f} | {high['errors']}/{high['samples']} |")
    lines += [
        "", "| 模型 | 学习折/88 | 0/5/10/20/40/80折数 | 0权重目标 | 资格不足目标 |",
        "|---|---:|---|---:|---:|"]
    for name, d in r["training_diagnostics"].items():
        counts = "/".join(str(d["selected_steps_counts"][str(s)]) for s in (0, 5, 10, 20, 40, 80))
        lines.append(
            f"| {name} | {d['learned_folds']} | {counts} | "
            f"{len(d['zero_lambda_target_ids'])} | {len(d['cold_start_target_ids'])} |")
    lines += ["", "| 模型 | 选轮行数最小/中位/最大 | 校准行数最小/中位/最大 |", "|---|---|---|"]
    for name, d in r["training_diagnostics"].items():
        a = "/".join(str(value) for value in d["selection_learned_min_median_max"])
        b = "/".join(str(value) for value in d["calibration_learned_min_median_max"])
        lines.append(f"| {name} | {a} | {b} |")
    lines += [
        "", "| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |",
        "|---|---|---:|---:|---:|---:|"]
    for c in r["matched_comparisons"].values():
        a, b = (summary[c[key]] for key in ("control", "candidate"))
        q = c["metrics"]
        lines.append(
            f"| {c['candidate']} | {c['control']} | "
            f"{q['gain_vs_round94']}/{q['loss_vs_round94']} | {q['net_vs_round94']} | "
            f"{b['nll']-a['nll']:.6f} | {b['brier']-a['brier']:.6f} |")
    for scope in ("by_league", "by_month"):
        lines += [
            "", f"## {scope}", "", "| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |",
            "|---|---|---:|---:|---:|---:|---:|"]
        for group, values in r[scope].items():
            for name in new:
                q = values[name]
                lines.append(
                    f"| {group} | {name} | {q['samples']} | {q['hits']} | "
                    f"{q['nll']:.6f} | {q['brier']:.6f} | {q['ece10_descriptive']:.6f} |")
    lines += ["", "| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |", "|---|---:|---:|---:|"]
    for name, scores in r["three_class_ranking_descriptive"].items():
        lines.append(f"| {name} | {scores['0']:.6f} | {scores['1']:.6f} | {scores['2']:.6f} |")
    interval = r["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    lines += [
        "", f"外层352次独立复算，缓存额外{v['oof_unique_fit_calls']}次独立拟合与标量核验；"
        f"{v['oof_day_identity_checks']}次历史日身份核对，5732项全池双头输入复算。",
        f"选轮收缩{learned*6}组、偏移{learned*13}组、外层目标污染352组。"
        f"最大外层标量误差{v['max_scalar_error']:.3g}，"
        f"缓存概率误差{v['oof_checks']['max_probability_error']:.3g}。",
        f"新增最高{best}整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%；"
        f"混淆矩阵{summary[best]['confusion_actual_rows']}。",
        "330方案全量/联赛/月2640组概率指标独立复算；bootstrap固定覆盖12项新增及2项基线。"
        "不筛目标、不拼接联赛赢家、不自动激活生产。", ""]
    hashes = {**rr["source_hashes"], **v["source_hashes"], **m["source_hashes"]}
    for path in (VP, MP, RP, STATE):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    assert not REPORT.exists() and not FINAL.exists()
    text = "\n".join(lines)
    REPORT.write_text(text)
    assert REPORT.read_text() == text
    research = WORK / "change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round153:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round153:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(REPORT)] = digest(REPORT)
    hashes_readback(hashes)
    save(FINAL, {
        "status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
        "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
        "source_hashes": hashes, "untouched_holdout": False, "production_activation": False})
    print("FINAL153_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    assert not STATE.exists()
    freeze()
    sources()
    state = {
        "status": "RUNNING", "stage": "training", "pid": os.getpid(),
        "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_geometry_models.py"
    try:
        for stage, args in (
            ("training", [script]), ("verification", [script, "--verify"]),
            ("metrics", ["scripts/verify_change_probability_metrics.py",
                         "--source", str(FOLDER), "--receipt", str(MP)])):
            state["stage"] = stage
            save(STATE, state)
            print("STAGE153", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        state["stage"] = "risk"
        save(STATE, state)
        risk()
        state.update(status="PASS", stage="complete")
        save(STATE, state)
        report()
    except Exception:
        state.update(status="FAILED", error=traceback.format_exc())
        save(STATE, state)
        raise


if __name__ == "__main__":
    execute()
