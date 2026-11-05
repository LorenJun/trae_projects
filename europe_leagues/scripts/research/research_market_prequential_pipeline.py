"""第152轮完整流水线与逐日样本外缓存风险报告。"""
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
from scripts.research.research_market_prequential_models import sources, freeze, FOLDER, SPECS, RECEIPT as VP
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK/"change_direction_round152_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round152_metrics_2026-11-01.json"
RP = WORK/"change_direction_round152_day_risk_audit_2026-11-01.json"
REPORT = WORK/"change_direction_round152_method_2026-11-01.md"
FINAL = WORK/"change_direction_round152_final_audit_2026-11-01.json"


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
            detail[scope][group] = {name: assessment(selected, name, baseline) for name in names}
            checks += len(names)
    detail["whole_day_bootstrap_descriptive"] = {
        name: day_block_bootstrap(rows, name, baseline) for name in names}
    ranked = ["market", "round94_best"]+[n for n in names if n.startswith("market_prequential152_")]
    detail["three_class_ranking_descriptive"] = {
        name: {str(c): weighted_pair_auc(rows, name, c, [1.]*len(rows)) for c in range(3)}
        for name in ranked}
    native_path = WORK/"change_direction_recovered_history_2026-10-31/features.json"
    native = {r["id"]: r for r in load(native_path)}
    folds = load(FOLDER/"folds.json")
    detail["independent_fold_coverage"] = audit_records(folds, {r["id"]: r for r in rows}, native)
    diagnostics = {}
    for name in SPECS:
        ds = [f["schemes"][name] for f in folds]
        learned = [d for d in ds if d["learned"]]
        d = {"learned_folds": len(learned), "fold_calls": 88,
             "selected_steps_counts": {str(s): sum(q["selected_steps"] == s for q in ds)
                                       for s in (0, 5, 10, 20, 40, 80)},
             "selected_offset_counts": {str(i/10): sum(q["selected_offset"] == i/10 for q in ds)
                                        for i in range(-4, 9)},
             "zero_lambda_target_ids": [k for f in folds if f["schemes"][name]["selected_lambda"] == 0
                                        for k in f["target_ids"]],
             "cold_start_target_ids": [k for f in folds if not f["schemes"][name]["learned"]
                                       for k in f["target_ids"]],
             "by_fold": [{**{k: f[k] for k in ("date", "league", "target_ids")},
                          **{k: f["schemes"][name][k] for k in (
                              "boundary", "target_season", "current_history_days", "learned",
                              "cold_start_reasons", "selected_steps", "selected_lambda", "selected_offset")},
                          "selection_rows": len(f["schemes"][name]["selection_ids"]),
                          "calibration_rows": len(f["schemes"][name]["calibration_ids"])} for f in folds]}
        for segment in ("selection", "calibration"):
            counts = [len(q[segment+"_ids"]) for q in learned]
            d[segment+"_learned_min_median_max"] = [min(counts), statistics.median(counts), max(counts)] if counts else []
        diagnostics[name] = d
    detail["training_diagnostics"] = diagnostics
    detail["oof_cache_unique_fits"] = len(load(FOLDER/"oof_cache.json"))
    detail["oof_day_consumptions"] = sum(len(d["oof_days"]) for f in folds for d in f["schemes"].values())
    detail["matched_comparisons"] = {}
    for name in SPECS:
        for suffix in ("", "_market25", "_round94_25"):
            candidate = name+suffix
            for prefix in ("market_current151_", "market_decision149_"):
                control = candidate.replace("market_prequential152_", prefix)
                detail["matched_comparisons"][candidate+"::"+control] = comparison(rows, control, candidate)
    hashes = dict(load(FOLDER/"model_source_hashes.json"))
    for p in (Path(__file__).resolve(), VP, MP, native_path):
        hashes[str(p)] = digest(p)
    for name in ("predictions", "folds", "summary", "features", "model_policy", "model_source_hashes", "oof_cache"):
        p = FOLDER/(name+".json")
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    assert checks == 2544 and not RP.exists()
    save(RP, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
              "independent_scalar_metric_groups": checks, "rounds": {"152": detail},
              "source_hashes": hashes, "untouched_holdout": False,
              "selection_bias_corrected": False, "production_activation": False})


def report():
    assert load(STATE)["status"] == "PASS"
    v, m, rr = load(VP), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["partition_checks"] == v["target_pollution_checks"] == 352
    assert m["independent_probability_metric_groups"] == 2544
    r = rr["rounds"]["152"]
    assert r["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    learned = sum(d["learned_folds"] for d in r["training_diagnostics"].values())
    selected = sum(sum(int(k)*n for k, n in d["selected_steps_counts"].items())
                   for d in r["training_diagnostics"].values())
    assert v["shrink_optimality_checks"] == learned*6 and v["offset_candidate_checks"] == learned*13
    assert v.get("full_tree_fits", 0) == selected*2
    assert v["oof_unique_fit_calls"] == r["oof_cache_unique_fits"]
    assert v["oof_day_identity_checks"] == r["oof_day_consumptions"]
    assert v["oof_checks"]["target_pollution_checks"] == v["oof_unique_fit_calls"]
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")["overall"]
    new = [n for n in summary if n.startswith("market_prequential152_")]
    assert len(summary) == 318 and len(new) == 12
    assert all(q == metrics(rows, name) for name, q in summary.items())
    best = max(new, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in new)
    lines = ["# 第152轮：本赛季逐日样本外检查点", "",
        f"真实三盘历史1433场，完整目标258场、88折。新增最高{summary[best]['hits']}/258；"
        f"继承历史最高{historical}/258；目标至少168/258。",
        "风险：共享历史训练资料的逐日样本外预测并非独立同分布样本；小校准段仍有高方差。"
        "重复研究258场的选择偏差未校正，没有未触碰留出集；整日bootstrap仅为描述。",
        "同联赛每个历史北京日仅使用严格更早历史，训练六检查点并冻结一次缓存。外层仅消费"
        "目标赛季、目标北京日前的逐日样本外记录；按75%本季历史日边界划分选轮与校准。"
        "至少3日，两段各至少5行；每个被消费历史日训练至少30行且三类齐全。"
        "资格不足精确保持盘口并计入完整分母。两级二元NLL树，旧季权重0.25，"
        "学习率0.05、叶L2=0.3、有效叶25、截断2、种子143。选轮与连续收缩联合最小化NLL，"
        "13档平局偏移在NLL增加≤0.01内最大化命中率−0.05×改判率，最后完整过去重拟合。",
        "较早标签可以进入较晚历史日训练；校准标签不能影响更早选轮检查点。"
        "真实缓存逐叶标量及同日污染逐日核验；校准到选轮污染验收为12个合成模型，"
        "真实窗口另逐项核对训练和消费身份，不冒称352次该项污染实验。", "",
        "| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for name in new:
        q, d = summary[name], r["overall"]["all"][name]
        high = d["high_confidence_errors"]["0.7"]
        lines.append(f"| {name} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
                     f"{q['brier']:.6f} | {d['ece10_descriptive']:.6f} | {high['errors']}/{high['samples']} |")
    lines += ["", "| 模型 | 学习折/88 | 0/5/10/20/40/80折数 | 0权重目标 | 资格不足目标 |",
              "|---|---:|---|---:|---:|"]
    for name, d in r["training_diagnostics"].items():
        counts = "/".join(str(d["selected_steps_counts"][str(s)]) for s in (0, 5, 10, 20, 40, 80))
        lines.append(f"| {name} | {d['learned_folds']} | {counts} | "
                     f"{len(d['zero_lambda_target_ids'])} | {len(d['cold_start_target_ids'])} |")
    lines += ["", "| 模型 | 选轮行数最小/中位/最大 | 校准行数最小/中位/最大 |",
              "|---|---|---|"]
    for name, d in r["training_diagnostics"].items():
        a = "/".join(str(v) for v in d["selection_learned_min_median_max"])
        b = "/".join(str(v) for v in d["calibration_learned_min_median_max"])
        lines.append(f"| {name} | {a} | {b} |")
    lines += ["", "| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |",
              "|---|---|---:|---:|---:|---:|"]
    for c in r["matched_comparisons"].values():
        a, b = (summary[c[k]] for k in ("control", "candidate"))
        q = c["metrics"]
        lines.append(f"| {c['candidate']} | {c['control']} | "
                     f"{q['gain_vs_round94']}/{q['loss_vs_round94']} | {q['net_vs_round94']} | "
                     f"{b['nll']-a['nll']:.6f} | {b['brier']-a['brier']:.6f} |")
    for scope in ("by_league", "by_month"):
        lines += ["", f"## {scope}", "", "| 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |",
                  "|---|---|---:|---:|---:|---:|---:|"]
        for group, values in r[scope].items():
            for name in new:
                q = values[name]
                lines.append(f"| {group} | {name} | {q['samples']} | {q['hits']} | "
                             f"{q['nll']:.6f} | {q['brier']:.6f} | {q['ece10_descriptive']:.6f} |")
    lines += ["", "| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |", "|---|---:|---:|---:|"]
    for name, scores in r["three_class_ranking_descriptive"].items():
        lines.append(f"| {name} | {scores['0']:.6f} | {scores['1']:.6f} | {scores['2']:.6f} |")
    interval = r["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    lines += ["", f"外层352次独立复算，逐日缓存额外{v['oof_unique_fit_calls']}次独立拟合与标量核验；"
              f"{v['oof_day_identity_checks']}次历史日消费身份核对。"
              f"选轮收缩{learned*6}组，偏移{learned*13}组，外层目标污染352组。",
              f"最大外层标量误差{v['max_scalar_error']:.3g}，"
              f"缓存概率误差{v['oof_checks']['max_probability_error']:.3g}。",
              f"新增最高{best}整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%；"
              f"混淆矩阵{summary[best]['confusion_actual_rows']}。",
              "318方案全量/联赛/月2544组概率指标独立复算；不筛目标、不拼接联赛赢家、不自动激活生产。", ""]
    hashes = {**rr["source_hashes"], **v["source_hashes"], **m["source_hashes"]}
    for p in (VP, MP, RP, STATE):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    assert not REPORT.exists() and not FINAL.exists()
    text = "\n".join(lines)
    REPORT.write_text(text)
    assert REPORT.read_text() == text
    research = WORK/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round152:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round152:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(REPORT)] = digest(REPORT)
    hashes_readback(hashes)
    save(FINAL, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
                 "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
                 "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
                 "source_hashes": hashes, "untouched_holdout": False, "production_activation": False})
    print("FINAL152_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    assert not STATE.exists()
    freeze()
    sources()
    state = {"status": "RUNNING", "stage": "training", "pid": os.getpid(),
             "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_prequential_models.py"
    try:
        for stage, args in (("training", [script]), ("verification", [script, "--verify"]),
                            ("metrics", ["scripts/verify_change_probability_metrics.py",
                                         "--source", str(FOLDER), "--receipt", str(MP)])):
            state["stage"] = stage
            save(STATE, state)
            print("STAGE152", stage, flush=True)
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
