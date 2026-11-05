"""第155轮跨季加权训练、独立复算和历史跨度风险报告。"""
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
from scripts.research.research_market_margin_pipeline import assessment, comparison
from scripts.research.diagnose_market_earlystop_ranking_risk import weighted_pair_auc
from scripts.research.research_market_recent_models import (
    FOLDER, SPECS, RECEIPT as VP, freeze, sources)
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK / "change_direction_round155_pipeline_2026-11-01.json"
MP = WORK / "change_direction_round155_metrics_2026-11-01.json"
RP = WORK / "change_direction_round155_day_risk_audit_2026-11-01.json"
REPORT = WORK / "change_direction_round155_method_2026-11-01.md"
FINAL = WORK / "change_direction_round155_final_audit_2026-11-01.json"
EP = WORK / "change_direction_round155_eligibility_2026-11-01.json"


def risk():
    assert not RP.exists()
    rows, summary, folds = (load(FOLDER / (name+".json"))
                             for name in ("predictions", "summary", "folds"))
    eligibility = load(EP)
    qualified = {(f["date"], f["league"]): f for f in eligibility["folds"]}
    names = list(rows[0]["arms"])
    new = [name for name in names if name.startswith("market_recent155_")]
    assert len(new) == 12 and len(names) == 354
    baseline = {r["id"]: r["arms"]["round94_best"] for r in rows}
    groups = {
        "overall": {"all": rows},
        "by_league": {l: [r for r in rows if r["league"] == l] for l in summary["by_league"]},
        "by_month": {m: [r for r in rows if r["date"][:7] == m] for m in summary["by_month"]}}
    detail, checks = {}, 0
    for scope, grouped in groups.items():
        detail[scope] = {}
        for group, selected in grouped.items():
            detail[scope][group] = {name: assessment(selected, name, baseline) for name in names}
            checks += len(names)
    ranked = ["market", "round94_best"]+new
    detail["whole_day_bootstrap_descriptive"] = {
        name: day_block_bootstrap(rows, name, baseline) for name in ranked}
    detail["three_class_ranking_descriptive"] = {
        name: {str(c): weighted_pair_auc(rows, name, c, [1.]*len(rows)) for c in range(3)}
        for name in ranked}
    detail["bootstrap_scope"] = "12_new_fixed_models_and_2_fixed_baselines"
    detail["qualification_changes_from154"] = eligibility["parent_qualification_changes"]
    detail["oldest_day_age_min_median_max"] = eligibility["oldest_day_age_min_median_max"]
    detail["training_diagnostics"] = {
        name: {
            "learned_folds": sum(f["schemes"][name]["learned"] for f in folds),
            "cold_start_target_ids": [key for f in folds if not f["schemes"][name]["learned"]
                                      for key in f["target_ids"]],
            "by_fold": [{
                **{key: f[key] for key in ("date", "league", "target_ids")},
                **{key: f["schemes"][name][key] for key in (
                    "learned", "cold_start_reasons", "selected_steps", "selected_lambda",
                    "selected_offset", "selection_supervision_ids", "selection_ids", "calibration_ids")},
                **{key: qualified[f["date"], f["league"]][key] for key in (
                    "segment_season_counts", "oldest_selected_day_age_days", "selected_date_span_days")}
            } for f in folds]} for name in SPECS}
    detail["matched_comparisons"] = {
        name: comparison(rows, name.replace("market_recent155_", "market_separate154_"), name)
        for name in new}
    assert checks == 2832
    hashes = dict(sources())
    for path in (VP, MP, EP, Path(__file__).resolve()):
        hashes[str(path)] = digest(path)
    for name in ("features", "predictions", "folds", "summary", "model_policy", "model_source_hashes",
                 "oof_cache"):
        path = FOLDER / (name+".json")
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    save(RP, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
              "independent_scalar_metric_groups": checks, "detail": detail, "source_hashes": hashes,
              "untouched_holdout": False, "selection_bias_corrected": False,
              "production_activation": False})


def report():
    v, m, rr, state = load(VP), load(MP), load(RP), load(STATE)
    assert v["status"] == m["status"] == state["status"] == "PASS"
    assert state["stage"] == "complete"
    assert v["refits"] == v["partition_checks"] == v["target_pollution_checks"] == 352
    assert m["independent_probability_metric_groups"] == rr["independent_scalar_metric_groups"] == 2832
    rows = load(FOLDER / "predictions.json")
    summary = load(FOLDER / "summary.json")["overall"]
    detail = rr["detail"]
    new = [name for name in summary if name.startswith("market_recent155_")]
    assert len(summary) == 354 and len(new) == 12
    assert all(q == metrics(rows, name) for name, q in summary.items())
    learned = sum(d["learned_folds"] for d in detail["training_diagnostics"].values())
    assert v["binary_shrink_optimality_checks"] == learned*12
    assert v["offset_candidate_checks"] == learned*13
    assert v["nll_factorization_checks"] == learned
    selected_steps = sum(max(f["selected_steps"]) for d in detail["training_diagnostics"].values()
                         for f in d["by_fold"] if f["learned"])
    assert v.get("full_tree_fits", 0) == selected_steps*2
    best = max(new, key=lambda name: summary[name]["hits"])
    historical = max(q["hits"] for name, q in summary.items() if name not in new)
    lines = [
        "# 第155轮：最近20个可用历史比赛日的跨季加权OOF", "",
        f"完整258场、88个联赛/北京日窗口；三盘历史1433场。新增最高"
        f"{summary[best]['hits']}/258；历史最高{historical}/258；达标要求至少168/258。",
        "风险：最早消费历史日距目标的最少/中位/最多为"
        f"{detail['oldest_day_age_min_median_max']}天；最近20个可用比赛日不是最近20个自然日。"
        "旧季可能迁移失效，覆盖增加不证明命中率提升。重复研究258场的选择偏差未校正，"
        "没有未触碰留出集，整日bootstrap仅为描述。",
        "继承154几何平局54/118维、条件方向58/122维，平局头仍移除28维调整状态。"
        "同联赛严格更早北京日逐日拟合并冻结OOF；最近20个可用历史日按75%唯一日期分选轮/校准。"
        "消费日赛季按该日身份核对，不强制同目标赛季。保持至少3历史日、两段各至少5行，"
        "历史日拟合至少30行且三类齐全，条件方向需非平局监督；资格不足精确market仍计入完整分母。",
        "两个分支分别按加权二元NLL选择0/5/10/20/40/80轮及连续概率收缩；"
        "训练、选轮、偏移校准均旧季2025权重.25、本季2026权重1。"
        "条件分支仅监督非平局，完整过去训练至所选轮数最大值，各取对应检查点。"
        "13档平局偏移及三类NLL增加≤0.01，最大化命中率−.05×改判率。"
        "学习率.05、叶L2=.3、有效叶25、截断2、种子143不变。",
        "校准到选轮标签污染为16组合成模型；真实窗口另核对身份、有效权重和逐日缓存。"
        "352次外层独立重拟合不冒称352次校准污染实验。", "",
        "| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for name in new:
        q, d = summary[name], detail["overall"]["all"][name]
        h = d["high_confidence_errors"]["0.7"]
        lines.append(f"| {name} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
                     f"{q['brier']:.6f} | {d['ece10_descriptive']:.6f} | {h['errors']}/{h['samples']} |")
    lines += ["", "| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |",
              "|---|---|---:|---:|---:|---:|"]
    for c in detail["matched_comparisons"].values():
        a, b = summary[c["control"]], summary[c["candidate"]]
        q = c["metrics"]
        lines.append(f"| {c['candidate']} | {c['control']} | "
                     f"{q['gain_vs_round94']}/{q['loss_vs_round94']} | {q['net_vs_round94']} | "
                     f"{b['nll']-a['nll']:.6f} | {b['brier']-a['brier']:.6f} |")
    lines += ["", "| 范围 | 分组 | 方案 | 分母 | 命中 | NLL | Brier | ECE10 |",
              "|---|---|---|---:|---:|---:|---:|---:|"]
    for scope in ("by_league", "by_month"):
        for group, values in detail[scope].items():
            for name in new:
                q = values[name]
                lines.append(f"| {scope} | {group} | {name} | {q['samples']} | {q['hits']} | "
                             f"{q['nll']:.6f} | {q['brier']:.6f} | {q['ece10_descriptive']:.6f} |")
    lines += ["", "| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |", "|---|---:|---:|---:|"]
    for name, values in detail["three_class_ranking_descriptive"].items():
        lines.append("| "+name+" | "+" | ".join(f"{values[str(c)]:.6f}" for c in range(3))+" |")
    lines += ["", "| 纯模型 | 北京日 | 联赛 | 学习 | 平局/方向轮数 | 平局/方向权重 | 偏移 | "
              "平局/方向监督数 | 校准数 | 选轮旧/新 | 校准旧/新 | 最早日年龄/跨度 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, diagnostic in detail["training_diagnostics"].items():
        for f in diagnostic["by_fold"]:
            s = "/".join(str(v) for v in f["selected_steps"])
            w = "/".join(f"{v:.12g}" for v in f["selected_lambda"])
            n = "/".join(str(len(v)) for v in f["selection_supervision_ids"])
            counts = [f["segment_season_counts"][part] for part in ("selection", "calibration")]
            a, b = [f"{c['old_rows']}/{c['current_rows']}" for c in counts]
            age = f"{f['oldest_selected_day_age_days']}/{f['selected_date_span_days']}"
            lines.append(f"| {name} | {f['date']} | {f['league']} | {f['learned']} | {s} | {w} | "
                         f"{f['selected_offset']} | {n} | {len(f['calibration_ids'])} | {a} | {b} | {age} |")
    lines += ["", f"新增最高{best}混淆矩阵{summary[best]['confusion_actual_rows']}；"
              f"平局命中{summary[best]['draw_hits']}，误报{summary[best]['draw_false_positives']}。",
              f"整日bootstrap：{detail['whole_day_bootstrap_descriptive'][best]}。",
              f"外层独立352次；额外OOF唯一拟合{v['oof_unique_fit_calls']}次；"
              f"二元收缩{v['binary_shrink_optimality_checks']}组，偏移{v['offset_candidate_checks']}组，"
              f"NLL分解{v['nll_factorization_checks']}组，最大标量误差{v['max_scalar_error']:.3g}。",
              "354方案全量/五联赛/两月2832组指标全部复算；不筛目标、不拼接联赛赢家、不激活生产。", ""]
    assert not REPORT.exists() and not FINAL.exists()
    text = "\n".join(lines)
    REPORT.write_text(text)
    assert REPORT.read_text() == text
    research = WORK / "change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round155:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round155:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes = dict(rr["source_hashes"])
    for path in (VP, MP, RP, STATE, REPORT):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    save(FINAL, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
                 "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
                 "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
                 "source_hashes": hashes, "untouched_holdout": False, "production_activation": False})
    print("FINAL155_PASS", summary[best]["hits"], historical, len(hashes), flush=True)


def execute():
    assert not STATE.exists()
    freeze()
    sources()
    state = {"status": "RUNNING", "stage": "training", "full_target_denominator": 258,
             "goal_achieved": False, "production_activation": False, "pid": os.getpid()}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_recent_models.py"
    try:
        for stage, args in (
            ("training", [script]), ("verification", [script, "--verify"]),
            ("metrics", ["scripts/verify_change_probability_metrics.py",
                         "--source", str(FOLDER), "--receipt", str(MP)])):
            state["stage"] = stage
            save(STATE, state)
            print("STAGE155", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        state["stage"] = "risk"
        save(STATE, state)
        risk()
        state.update(status="PASS", stage="complete")
        save(STATE, state)
        report()
        subprocess.run([sys.executable, "-B", "scripts/research/verify_market_recent_final_readback.py"],
                       cwd=ROOT, env=env, check=True)
    except Exception:
        state.update(status="FAILED", error=traceback.format_exc())
        save(STATE, state)
        raise


if __name__ == "__main__":
    execute()
