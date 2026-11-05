"""157完整拟合、独立核验、概率风险报告；不得据合成验收称达标。"""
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
from scripts.research.research_market_curvature_models import (
    FOLDER, SPECS, RECEIPT as VP, freeze, sources, SPLIT_OBJECTIVE)
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK/"change_direction_round157_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round157_metrics_2026-11-01.json"
RP = WORK/"change_direction_round157_day_risk_audit_2026-11-01.json"
REPORT = WORK/"change_direction_round157_method_2026-11-01.md"
FINAL = WORK/"change_direction_round157_final_audit_2026-11-01.json"


def risk():
    assert not RP.exists()
    rows, summary, folds = (load(FOLDER/(name+".json"))
                            for name in ("predictions", "summary", "folds"))
    names = list(rows[0]["arms"])
    new = [n for n in names if n.startswith("market_curvature157_")]
    assert len(new) == 12 and len(names) == 378
    baseline = {r["id"]: r["arms"]["round94_best"] for r in rows}
    groups = {
        "overall": {"all": rows},
        "by_league": {l: [r for r in rows if r["league"] == l] for l in summary["by_league"]},
        "by_month": {m: [r for r in rows if r["date"][:7] == m] for m in summary["by_month"]}}
    detail, checks = {}, 0
    for scope, grouped in groups.items():
        detail[scope] = {}
        for group, selected in grouped.items():
            detail[scope][group] = {n: assessment(selected, n, baseline) for n in names}
            checks += len(names)
    ranked = ["market", "round94_best"]+new
    detail["whole_day_bootstrap_descriptive"] = {
        n: day_block_bootstrap(rows, n, baseline) for n in ranked}
    detail["three_class_ranking_descriptive"] = {
        n: {str(c): weighted_pair_auc(rows, n, c, [1.]*len(rows)) for c in range(3)}
        for n in ranked}
    detail["training_diagnostics"] = {n: [
        {**{k: f[k] for k in ("date", "league", "target_ids")}, **f["schemes"][n]}
        for f in folds] for n in SPECS}
    detail["matched_comparisons"] = {
        n: comparison(rows, n.replace("market_curvature157_", "market_support156_"), n)
        for n in new}
    assert checks == 3024
    hashes = dict(sources())
    for path in (VP, MP, Path(__file__).resolve()):
        hashes[str(path)] = digest(path)
    for name in ("features", "predictions", "folds", "summary", "model_policy",
                 "model_source_hashes", "oof_cache"):
        path = FOLDER/(name+".json")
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
    assert m["independent_probability_metric_groups"] == rr["independent_scalar_metric_groups"] == 3024
    rows = load(FOLDER/"predictions.json")
    summary = load(FOLDER/"summary.json")["overall"]
    detail = rr["detail"]
    new = [n for n in summary if n.startswith("market_curvature157_")]
    assert len(summary) == 378 and len(new) == 12
    assert all(q == metrics(rows, n) for n, q in summary.items())
    learned = sum(f["learned"] for dd in detail["training_diagnostics"].values() for f in dd)
    assert v["support_penalty_checks"] == v["binary_shrink_optimality_checks"] == learned*12
    assert v["offset_candidate_checks"] == learned*13 and v["nll_factorization_checks"] == learned
    assert v["oof_checks"]["curvature_node_checks"] > 0
    best = max(new, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in new)
    lines = [
        "# 第157轮：曲率加权树分裂", "",
        f"完整258场、88个联赛/北京日窗口、1433场三盘历史；新增最高"
        f"{summary[best]['hits']}/258，历史最高{historical}/258，目标至少168/258。",
        "风险：反复研究同一258场的选择偏差未校正，没有未触碰留出集；"
        "整日bootstrap仅描述，不激活生产。极低概率会放大伪响应，叶更新仍限幅。",
        f"唯一变化是分裂目标{SPLIT_OBJECTIVE}：伪响应(y-p)/(p(1-p))，"
        "权重为季权重×p(1-p)，条件主客头平局权重为0；沿用Newton叶G/(H+0.3)"
        "及[-2,2]限幅。这不是精确正则化XGBoost增益搜索。"
        "保持156四规格、逐日OOF、最近20可用历史日75%分选轮/校准、"
        "rho=1/(本季有效分支监督行数+8)、J=加权二元NLL+rho×alpha²及13档平局偏移。"
        "训练、选轮、校准及rho排除目标北京日与未来；不筛场、不拼接联赛赢家。",
        "20组树合成、16组穷举根分裂、36组完整合成模型及缓存/时间污染控制先于真实拟合；"
        "独立重拟合逐叶、逐节点复算曲率权重、伪响应均值/方差和分裂误差非增。", "",
        "| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for n in new:
        q, d = summary[n], detail["overall"]["all"][n]
        h = d["high_confidence_errors"]["0.7"]
        lines.append(f"| {n} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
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
            for n in new:
                q = values[n]
                lines.append(f"| {scope} | {group} | {n} | {q['samples']} | {q['hits']} | "
                             f"{q['nll']:.6f} | {q['brier']:.6f} | {q['ece10_descriptive']:.6f} |")
    lines += ["", "| 排序方案 | 主胜AUC | 平局AUC | 客胜AUC |", "|---|---:|---:|---:|"]
    for n, values in detail["three_class_ranking_descriptive"].items():
        lines.append("| "+n+" | "+" | ".join(f"{values[str(c)]:.6f}" for c in range(3))+" |")
    lines += ["", "| 模型 | 北京日 | 联赛 | 学习 | 分支 | 轮数 | alpha | 本季监督 | rho | NLL | J |",
              "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for n, diagnostic in detail["training_diagnostics"].items():
        for f in diagnostic:
            for h in (0, 1):
                if f["learned"]:
                    p = min(f["selection_checkpoints"][h], key=lambda p: (
                        p["shrink"]["penalized_objective"], p["steps"], p["shrink"]["lambda"]))
                    q = p["shrink"]
                    fields = [str(p["steps"]), f"{q['lambda']:.12g}",
                              str(q["current_supervision_rows"]), f"{q['rho']:.12g}",
                              f"{q['binary_nll']:.12g}", f"{q['penalized_objective']:.12g}"]
                else:
                    fields = ["0", "0", "-", "-", "-", "-"]
                lines.append("| "+" | ".join([n, f["date"], f["league"], str(f["learned"]),
                                              str(h), *fields])+" |")
    lines += ["", f"新增最高{best}：混淆矩阵{summary[best]['confusion_actual_rows']}，"
              f"平局命中{summary[best]['draw_hits']}、误报{summary[best]['draw_false_positives']}。",
              f"整日bootstrap：{detail['whole_day_bootstrap_descriptive'][best]}。",
              f"352次外层独立重拟合，OOF唯一拟合{v['oof_unique_fit_calls']}次；"
              f"OOF曲率节点核验{v['oof_checks']['curvature_node_checks']}，"
              f"外层曲率节点核验{v.get('full_curvature_node_checks', 0)}；"
              "378方案全量/五联赛/两月3024组指标全部复算。", ""]
    assert not REPORT.exists() and not FINAL.exists()
    text = "\n".join(lines)
    REPORT.write_text(text)
    assert REPORT.read_text() == text
    research = WORK/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round157:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round157:end -->"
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
    print("FINAL157_PASS", summary[best]["hits"], historical, len(hashes), flush=True)


def execute():
    assert not STATE.exists()
    freeze()
    sources()
    state = {"status": "RUNNING", "stage": "training", "full_target_denominator": 258,
             "goal_achieved": False, "production_activation": False, "pid": os.getpid()}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_curvature_models.py"
    try:
        for stage, args in (
            ("training", [script]), ("verification", [script, "--verify"]),
            ("metrics", ["scripts/verify_change_probability_metrics.py",
                         "--source", str(FOLDER), "--receipt", str(MP)])):
            state["stage"] = stage
            save(STATE, state)
            print("STAGE157", stage, flush=True)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        state["stage"] = "risk"
        save(STATE, state)
        risk()
        state.update(status="PASS", stage="complete")
        save(STATE, state)
        report()
        subprocess.run([sys.executable, "-B", "scripts/research/verify_market_curvature_final_readback.py"],
                       cwd=ROOT, env=env, check=True)
    except Exception:
        state.update(status="FAILED", error=traceback.format_exc())
        save(STATE, state)
        raise


if __name__ == "__main__":
    execute()
