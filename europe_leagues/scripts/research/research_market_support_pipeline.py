"""第156轮全量训练、独立复算、概率风险与监督量诊断报告。"""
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
from scripts.research.research_market_support_models import FOLDER, SPECS, RECEIPT as VP, freeze, sources
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK / "change_direction_round156_pipeline_2026-11-01.json"
MP = WORK / "change_direction_round156_metrics_2026-11-01.json"
RP = WORK / "change_direction_round156_day_risk_audit_2026-11-01.json"
REPORT = WORK / "change_direction_round156_method_2026-11-01.md"
FINAL = WORK / "change_direction_round156_final_audit_2026-11-01.json"


def risk():
    assert not RP.exists()
    rows, summary, folds = (load(FOLDER / (name+".json"))
                             for name in ("predictions", "summary", "folds"))
    names = list(rows[0]["arms"])
    new = [name for name in names if name.startswith("market_support156_")]
    assert len(new) == 12 and len(names) == 366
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
    detail["training_diagnostics"] = {name: [
        {**{key: fold[key] for key in ("date", "league", "target_ids")},
         **fold["schemes"][name]} for fold in folds] for name in SPECS}
    detail["matched_comparisons"] = {
        name: comparison(rows, name.replace("market_support156_", "market_recent155_"), name)
        for name in new}
    assert checks == 2928
    hashes = dict(sources())
    for path in (VP, MP, Path(__file__).resolve()):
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
    assert m["independent_probability_metric_groups"] == rr["independent_scalar_metric_groups"] == 2928
    rows = load(FOLDER / "predictions.json")
    summary = load(FOLDER / "summary.json")["overall"]
    detail = rr["detail"]
    new = [name for name in summary if name.startswith("market_support156_")]
    assert len(summary) == 366 and len(new) == 12
    assert all(q == metrics(rows, name) for name, q in summary.items())
    learned = sum(f["learned"] for dd in detail["training_diagnostics"].values() for f in dd)
    assert v["support_penalty_checks"] == v["binary_shrink_optimality_checks"] == learned*12
    assert v["offset_candidate_checks"] == learned*13 and v["nll_factorization_checks"] == learned
    best = max(new, key=lambda name: summary[name]["hits"])
    historical = max(q["hits"] for name, q in summary.items() if name not in new)
    lines = [
        "# 第156轮：按本季监督量惩罚分支偏离盘口", "",
        f"完整258场、88个联赛/北京日窗口、1433场三盘历史；新增最高"
        f"{summary[best]['hits']}/258，历史最高{historical}/258，目标至少168/258。",
        "概率质量及风险见下表。反复研究同一258场的选择偏差未校正，"
        "没有未触碰留出集；整日bootstrap仅描述，不激活生产。",
        "模型保持155轮四项几何规格、逐日OOF、最近20可用历史日75%分选轮/校准、"
        "训练及校准季权重与13档平局偏移。唯一变化是两个分支最小化"
        "J=加权二元NLL+rho×alpha²，其中rho=1/(本季有效分支监督行数+8)。"
        "条件主客头只计非平局；常数8未搜索。J不是NLL。按J、轮数、alpha打破并列。"
        "所有训练、选轮、校准及rho计算排除目标北京日与未来；不筛场、不拼接联赛赢家。",
        "48组求根算术、36组合成完整模型、16组校准污染、8组缓存变异及rho趋零验收"
        "先于真实训练。外层352次独立重拟合另核对分支监督量、rho、J、NLL与概率拼装。", "",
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
        a, b, q = summary[c["control"]], summary[c["candidate"]], c["metrics"]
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
    lines += ["", "| 模型 | 北京日 | 联赛 | 学习 | 分支 | 轮数 | alpha | 本季监督 | rho | NLL | J |",
              "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, diagnostic in detail["training_diagnostics"].items():
        for f in diagnostic:
            for h in (0, 1):
                if f["learned"]:
                    chosen = min(f["selection_checkpoints"][h], key=lambda p: (
                        p["shrink"]["penalized_objective"], p["steps"], p["shrink"]["lambda"]))
                    q = chosen["shrink"]
                    fields = [str(chosen["steps"]), f"{q['lambda']:.12g}",
                              str(q["current_supervision_rows"]), f"{q['rho']:.12g}",
                              f"{q['binary_nll']:.12g}", f"{q['penalized_objective']:.12g}"]
                else:
                    fields = ["0", "0", "-", "-", "-", "-"]
                lines.append("| "+" | ".join([name, f["date"], f["league"], str(f["learned"]),
                                              str(h), *fields])+" |")
    lines += ["", f"新增最高{best}：混淆矩阵{summary[best]['confusion_actual_rows']}，"
              f"平局命中{summary[best]['draw_hits']}、误报{summary[best]['draw_false_positives']}。",
              f"整日bootstrap：{detail['whole_day_bootstrap_descriptive'][best]}。",
              f"352次外层独立重拟合，OOF唯一拟合{v['oof_unique_fit_calls']}次；"
              f"惩罚复算{v['support_penalty_checks']}组，最大标量误差{v['max_scalar_error']:.3g}；"
              "366方案全量/五联赛/两月2928组指标全部复算。", ""]
    assert not REPORT.exists() and not FINAL.exists()
    text = "\n".join(lines)
    REPORT.write_text(text)
    assert REPORT.read_text() == text
    research = WORK / "change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round156:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round156:end -->"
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
    print("FINAL156_PASS", summary[best]["hits"], historical, len(hashes), flush=True)


def execute():
    assert not STATE.exists()
    freeze()
    sources()
    state = {"status": "RUNNING", "stage": "training", "full_target_denominator": 258,
             "goal_achieved": False, "production_activation": False, "pid": os.getpid()}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_support_models.py"
    try:
        for stage, args in (
            ("training", [script]), ("verification", [script, "--verify"]),
            ("metrics", ["scripts/verify_change_probability_metrics.py",
                         "--source", str(FOLDER), "--receipt", str(MP)])):
            state["stage"] = stage
            save(STATE, state)
            print("STAGE156", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        state["stage"] = "risk"
        save(STATE, state)
        risk()
        state.update(status="PASS", stage="complete")
        save(STATE, state)
        report()
        subprocess.run([sys.executable, "-B", "scripts/research/verify_market_support_final_readback.py"],
                       cwd=ROOT, env=env, check=True)
    except Exception:
        state.update(status="FAILED", error=traceback.format_exc())
        save(STATE, state)
        raise


if __name__ == "__main__":
    execute()
