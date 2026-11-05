"""第139轮完整市场残差训练、独立重拟合、风险与最终散列验收。"""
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
from scripts.diagnose_change_expanded_results import evaluate, day_block_bootstrap
from scripts.research.diagnose_scheme_gain_results import audit_records
from scripts.research.research_market_exposure_models import SPECS, sources, RECEIPT as VP
from scripts.research.verify_market_exposure_inputs import WORK, FOLDER
from scripts.research.research_state_exposure import hashes_readback

STATE = WORK/"change_direction_round139_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round139_metrics_2026-11-01.json"
RP = WORK/"change_direction_round139_day_risk_audit_2026-11-01.json"


def risk():
    rows = load(FOLDER/"predictions.json")
    summary = load(FOLDER/"summary.json")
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
                value = evaluate(selected, name, baseline)
                assert all(value[k] == v for k, v in metrics(selected, name).items())
                detail[scope][group][name] = value
                checks += 1
    detail["whole_day_bootstrap_descriptive"] = {
        n: day_block_bootstrap(rows, n, baseline) for n in names}
    native = {r["id"]: r for r in load(WORK/"change_direction_recovered_history_2026-10-31/features.json")}
    detail["independent_fold_coverage"] = audit_records(
        load(FOLDER/"folds.json"), {r["id"]: r for r in rows}, native)
    matched = {}
    for ridge in (.3, 3.):
        control = f"market_exposure139_compact_ridge{ridge}"
        extra = f"market_exposure139_expanded_ridge{ridge}"
        matched[str(ridge)] = {}
        for suffix in ("", "_market25", "_round94_25"):
            base = {r["id"]: r["arms"][control+suffix] for r in rows}
            matched[str(ridge)][suffix or "pure"] = {
                "control": control+suffix, "expanded": extra+suffix,
                "metrics": evaluate(rows, extra+suffix, base),
                "bootstrap": day_block_bootstrap(rows, extra+suffix, base),
                "gain_loss_fields_reference": "matched_compact_not_round94"}
    detail["matched_increment_comparisons"] = matched
    hashes = dict(load(FOLDER/"model_source_hashes.json"))
    for p in (Path(__file__).resolve(), ROOT/"scripts/diagnose_change_expanded_results.py",
            ROOT/"scripts/research/diagnose_scheme_gain_results.py", VP, MP,
            WORK/"change_direction_recovered_history_2026-10-31/features.json"):
        hashes[str(p)] = digest(p)
    for n in ("predictions", "folds", "summary", "features", "market_checks", "model_policy",
            "model_source_hashes", "source_hashes"):
        p = FOLDER/(n+".json")
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    assert not RP.exists()
    save(RP, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY",
        "independent_scalar_metric_groups": checks, "full_target_denominator": 258,
        "rounds": {"139": detail}, "source_hashes": hashes, "untouched_holdout": False,
        "selection_bias_corrected": False, "production_activation": False})


def report():
    assert load(STATE)["status"] == "PASS"
    v, m, rr = load(VP), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["target_pollution_checks"] == 352
    assert m["independent_probability_metric_groups"] == 150*8
    r = rr["rounds"]["139"]
    assert r["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    rows = load(FOLDER/"predictions.json")
    summary = load(FOLDER/"summary.json")["overall"]
    new = [n for n in summary if n.startswith("market_exposure139_")]
    assert len(summary) == 150 and len(new) == 12
    for n, q in summary.items():
        assert q == metrics(rows, n)
    parent = {q["id"]: q for q in load(WORK/"change_direction_round138_2026-11-01/predictions.json")}
    assert all(all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items()) for q in rows)
    best = max(new, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in new)
    lines = ["# 第139轮：真实市场偏置上的暴露趋势残差", "",
        f"完整1433场真实三盘训练池，1175旧季/258当前；评估完整258场。"
        f"新增最高{summary[best]['hits']}/258，历史最高{historical}/258，目标至少168命中。",
        "所有1433场快照重算终赔去水概率，匹配第39/95轮与当前目标市场；"
        "三盘质量、日期、球队顺序、开球时间及MatchID重核。"
        "复读2156原文/1867特征验收图谱。",
        "同联赛严格更早北京日；58/122维匹配训练ID，ridge0.3/3，"
        "截距L2为0.1、旧季权重0.25。训练和目标均使用log真实市场偏置。",
        "", "| 方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | 对94新增/丢失 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for n, q in summary.items():
        d = r["overall"]["all"][n]
        lines.append(f"| {n} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
            f"{q['brier']:.6f} | {d['ece10_descriptive']:.6f} | "
            f"{d['gain_vs_round94']}/{d['loss_vs_round94']} |")
    lines += ["", "| ridge | 融合 | 新增/丢失（对紧凑） | 净增 | NLL变化 | Brier变化 |",
        "|---|---|---:|---:|---:|---:|"]
    for ridge, comparisons in r["matched_increment_comparisons"].items():
        for suffix, comparison in comparisons.items():
            a, b = (summary[comparison[k]] for k in ("control", "expanded"))
            q = comparison["metrics"]
            lines.append(f"| {ridge} | {suffix} | {q['gain_vs_round94']}/{q['loss_vs_round94']} | "
                f"{q['net_vs_round94']} | {b['nll']-a['nll']:.6f} | {b['brier']-a['brier']:.6f} |")
    lines += ["", "| 联赛 | 新方案 | 分母 | 命中 | NLL | Brier |",
        "|---|---|---:|---:|---:|---:|"]
    for league in sorted({q["league"] for q in rows}):
        for n in new:
            q = metrics([q for q in rows if q["league"] == league], n)
            lines.append(f"| {league} | {n} | {q['samples']} | {q['hits']} | "
                f"{q['nll']:.6f} | {q['brier']:.6f} |")
    interval = r["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    lines += ["", f"新增最高{best}混淆矩阵{summary[best]['confusion_actual_rows']}；"
        f"整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%。",
        f"88折×4完整重拟合；独立数值梯度坐标{v['gradient_coordinates']}，"
        f"最大误差{v['max_numeric_gradient_error']:.3g}，"
        f"标量梯度最大误差{v['max_scalar_gradient_error']:.3g}。"
        f"目标污染{v['target_pollution_checks']}组，零系数还原market{v['zero_beta_market_checks']}条。",
        "队列已多次查看，多轮搜索未校正，没有未触碰留出集。"
        "历史事后重抓市场仅作研究，不冒称线上赛前冻结可用证据。"
        "第94轮仅作固定目标融合，不冒称同质旧季OOF。"
        "不拼接联赛赢家、不自动激活生产。", ""]
    hashes = {**rr["source_hashes"], **v["source_hashes"], **m["source_hashes"]}
    for p in (VP, MP, RP, STATE):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    path = WORK/"change_direction_round139_method_2026-11-01.md"
    assert not path.exists()
    text = "\n".join(lines)
    path.write_text(text)
    assert path.read_text() == text
    research = WORK/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round139:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round139:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    fp = WORK/"change_direction_round139_final_audit_2026-11-01.json"
    assert not fp.exists()
    save(fp, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
        "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
        "sources_rechecked": len(hashes), "source_hashes": hashes,
        "report_rows": 150, "untouched_holdout": False, "production_activation": False})
    print("FINAL139_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    sources()
    assert not STATE.exists()
    state = {"status": "RUNNING", "stage": "training", "pid": os.getpid(),
        "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_exposure_models.py"
    stages = [("training", [script]), ("verification", [script, "--verify"]),
        ("metrics", ["scripts/verify_change_probability_metrics.py",
            "--source", str(FOLDER), "--receipt", str(MP)])]
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(STATE, state)
            print("STAGE139", stage, flush=True)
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
