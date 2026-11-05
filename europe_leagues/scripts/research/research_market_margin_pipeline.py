"""第140轮固定间隔排序训练、全量独立核验与风险报告。"""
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
from scripts.diagnose_change_expanded_results import evaluate, day_block_bootstrap, top
from scripts.research.diagnose_scheme_gain_results import audit_records
from scripts.research.research_market_margin_models import sources, FOLDER, RECEIPT as VP
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK/"change_direction_round140_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round140_metrics_2026-11-01.json"
RP = WORK/"change_direction_round140_day_risk_audit_2026-11-01.json"


def assessment(rows, name, baseline):
    value = evaluate(rows, name, baseline)
    assert all(value[k] == v for k, v in metrics(rows, name).items())
    value["high_confidence_errors"] = {
        str(threshold): {"samples": sum(max(r["arms"][name]) >= threshold for r in rows),
            "errors": sum(max(r["arms"][name]) >= threshold and
                top(r["arms"][name]) != r["label"] for r in rows),
            "error_ids": [r["id"] for r in rows if max(r["arms"][name]) >= threshold
                and top(r["arms"][name]) != r["label"]]}
        for threshold in (.6, .7, .8, .9)}
    return value


def comparison(rows, control, candidate):
    baseline = {r["id"]: r["arms"][control] for r in rows}
    return {"control": control, "candidate": candidate,
        "metrics": assessment(rows, candidate, baseline),
        "bootstrap": day_block_bootstrap(rows, candidate, baseline),
        "gain_loss_fields_reference": "named_control_not_round94"}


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
        n: day_block_bootstrap(rows, n, baseline) for n in names}
    native_path = WORK/"change_direction_recovered_history_2026-10-31/features.json"
    native = {r["id"]: r for r in load(native_path)}
    detail["independent_fold_coverage"] = audit_records(
        load(FOLDER/"folds.json"), {r["id"]: r for r in rows}, native)
    design_comparisons, loss_comparisons = {}, {}
    for ridge in (.3, 3.):
        for suffix in ("", "_market25", "_round94_25"):
            compact = f"market_margin140_compact_ridge{ridge}"+suffix
            expanded = f"market_margin140_expanded_ridge{ridge}"+suffix
            design_comparisons[expanded] = comparison(rows, compact, expanded)
            for design in ("compact", "expanded"):
                candidate = f"market_margin140_{design}_ridge{ridge}"+suffix
                control = f"market_exposure139_{design}_ridge{ridge}"+suffix
                loss_comparisons[candidate] = comparison(rows, control, candidate)
    detail["matched_design_comparisons"] = design_comparisons
    detail["matched_loss_comparisons"] = loss_comparisons
    hashes = dict(load(FOLDER/"model_source_hashes.json"))
    for p in (Path(__file__).resolve(), ROOT/"scripts/diagnose_change_expanded_results.py",
            ROOT/"scripts/verify_change_probability_metrics.py",
            ROOT/"scripts/research/diagnose_scheme_gain_results.py", VP, MP, native_path):
        hashes[str(p)] = digest(p)
    for name in ("predictions", "folds", "summary", "features", "model_policy", "model_source_hashes"):
        p = FOLDER/(name+".json")
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    assert checks == 162*8 and not RP.exists()
    save(RP, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY",
        "independent_scalar_metric_groups": checks, "full_target_denominator": 258,
        "rounds": {"140": detail}, "source_hashes": hashes, "untouched_holdout": False,
        "selection_bias_corrected": False, "production_activation": False})


def report():
    assert load(STATE)["status"] == "PASS"
    v, m, rr = load(VP), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["target_pollution_checks"] == 352
    assert m["independent_probability_metric_groups"] == 162*8
    assert rr["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    r = rr["rounds"]["140"]
    assert r["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")["overall"]
    new = [n for n in summary if n.startswith("market_margin140_")]
    assert len(summary) == 162 and len(new) == 12
    for n, q in summary.items():
        assert q == metrics(rows, n)
    parent = {q["id"]: q for q in load(WORK/"change_direction_round139_2026-11-01/predictions.json")}
    assert all(all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items()) for q in rows)
    best = max(new, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in new)
    lines = ["# 第140轮：固定多类间隔排序损失", "",
        f"完整1433场真实三盘训练池，1175旧季/258当前；评估完整258场。"
        f"新增最高{summary[best]['hits']}/258，历史最高{historical}/258；目标至少168命中。",
        "继承139完整三盘/身份/时间验收图谱。所有训练同联赛、严格早于目标北京日。"
        "58/122维，ridge0.3/3，截距L2为0.1，旧季权重0.25。"
        "市场log偏置与输入保持不变，目标函数改为固定间隔1的多类平方排序损失。",
        "softmax仅为未经校准的排序分数；NLL、Brier、ECE及高置信错误均公开。"
        "对139同设计同正则的比较用于区分目标函数效果与特征效果。",
        "", "| 方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | 对94新增/丢失 | ≥70%错/样本 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for n, q in summary.items():
        d = r["overall"]["all"][n]
        high = d["high_confidence_errors"]["0.7"]
        lines.append(f"| {n} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
            f"{q['brier']:.6f} | {d['ece10_descriptive']:.6f} | "
            f"{d['gain_vs_round94']}/{d['loss_vs_round94']} | {high['errors']}/{high['samples']} |")
    for key, title in (("matched_loss_comparisons", "同设计对139 NLL训练"),
            ("matched_design_comparisons", "同损失扩展对紧凑设计")):
        lines += ["", f"## {title}", "",
            "| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |",
            "|---|---|---:|---:|---:|---:|"]
        for comparison_value in r[key].values():
            a, b = (summary[comparison_value[k]] for k in ("control", "candidate"))
            q = comparison_value["metrics"]
            lines.append(f"| {comparison_value['candidate']} | {comparison_value['control']} | "
                f"{q['gain_vs_round94']}/{q['loss_vs_round94']} | {q['net_vs_round94']} | "
                f"{b['nll']-a['nll']:.6f} | {b['brier']-a['brier']:.6f} |")
    lines += ["", "| 联赛 | 新方案 | 分母 | 命中 | NLL | Brier | ECE10 |",
        "|---|---|---:|---:|---:|---:|---:|"]
    for league, results in r["by_league"].items():
        for n in new:
            q = results[n]
            lines.append(f"| {league} | {n} | {q['samples']} | {q['hits']} | "
                f"{q['nll']:.6f} | {q['brier']:.6f} | {q['ece10_descriptive']:.6f} |")
    interval = r["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    lines += ["", f"新增最高{best}混淆矩阵{summary[best]['confusion_actual_rows']}；"
        f"整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%。",
        f"88折×4完整重拟合；独立数值梯度坐标{v['gradient_coordinates']}，"
        f"最大误差{v['max_numeric_gradient_error']:.3g}，"
        f"标量梯度最大误差{v['max_scalar_gradient_error']:.3g}。"
        f"目标污染{v['target_pollution_checks']}组，零系数还原market{v['zero_beta_market_checks']}条。",
        "全量162项及联赛/月的概率质量、置信桶与错判ID保存于风险JSON。"
        "队列反复查看，多轮搜索未校正，没有未触碰留出集；历史事后重抓市场仅作研究。"
        "第94轮仅作固定目标融合对照，不冒称同质历史OOF或线上赛前冻结验收。"
        "不筛样、不拼接联赛赢家、不自动激活生产。", ""]
    hashes = {**rr["source_hashes"], **v["source_hashes"], **m["source_hashes"]}
    for p in (VP, MP, RP, STATE):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    path = WORK/"change_direction_round140_method_2026-11-01.md"
    assert not path.exists()
    text = "\n".join(lines)
    path.write_text(text)
    assert path.read_text() == text
    research = WORK/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round140:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round140:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    fp = WORK/"change_direction_round140_final_audit_2026-11-01.json"
    assert not fp.exists()
    save(fp, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
        "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
        "sources_rechecked": len(hashes), "source_hashes": hashes, "report_rows": 162,
        "untouched_holdout": False, "production_activation": False})
    print("FINAL140_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    sources()
    assert not STATE.exists()
    state = {"status": "RUNNING", "stage": "training", "pid": os.getpid(),
        "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_margin_models.py"
    stages = [("training", [script]), ("verification", [script, "--verify"]),
        ("metrics", ["scripts/verify_change_probability_metrics.py",
            "--source", str(FOLDER), "--receipt", str(MP)])]
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(STATE, state)
            print("STAGE140", stage, flush=True)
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
