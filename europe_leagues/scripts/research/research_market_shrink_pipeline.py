"""第146轮联合选择全量流水线、概率风险与透明报告。"""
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
from scripts.research.research_market_shrink_models import (
    sources, freeze, FOLDER, SPECS, RECEIPT as VP)
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK/"change_direction_round146_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round146_metrics_2026-11-01.json"
RP = WORK/"change_direction_round146_day_risk_audit_2026-11-01.json"
REPORT = WORK/"change_direction_round146_method_2026-11-01.md"
FINAL = WORK/"change_direction_round146_final_audit_2026-11-01.json"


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
    folds, pool = load(FOLDER/"folds.json"), load(FOLDER/"features.json")
    detail["independent_fold_coverage"] = audit_records(folds, {r["id"]: r for r in rows}, native)
    diagnostics = {name: {"fold_calls": 88, "learned_folds": 0,
        "selected_steps_counts": {str(s): 0 for s in (0, 5, 10, 20, 40, 80)},
        "zero_lambda_target_ids": [], "cold_start_target_ids": [], "by_fold": []} for name in SPECS}
    identity_checks = 0
    for fold in folds:
        expected = [r["id"] for r in pool if r["date"] < fold["date"] and r["league"] == fold["league"]]
        assert expected == fold["training_ids"]
        for name, meta in fold["schemes"].items():
            assert meta["training_ids"] == expected
            assert set(meta["tuning_ids"]+meta["validation_ids"]) == set(expected)
            assert not set(meta["tuning_ids"]) & set(meta["validation_ids"])
            assert not {native[k]["date"] for k in meta["tuning_ids"]} & {
                native[k]["date"] for k in meta["validation_ids"]}
            for segment in ("tuning", "validation"):
                for k in meta[segment+"_ids"]:
                    assert native[k]["date"] < fold["date"] and native[k]["league"] == fold["league"]
                    identity_checks += 1
            d = diagnostics[name]
            d["learned_folds"] += meta["learned"]
            d["selected_steps_counts"][str(meta["selected_steps"])] += 1
            if meta["selected_lambda"] == 0:
                d["zero_lambda_target_ids"].extend(fold["target_ids"])
            if not meta["learned"]:
                d["cold_start_target_ids"].extend(fold["target_ids"])
            else:
                assert meta["tuning_fit"]["training_ids"] == meta["tuning_ids"]
                assert meta["full_fit"]["training_ids"] == expected
                chosen = min(meta["validation_checkpoints"], key=lambda q: (
                    q["shrink"]["weighted_nll"], q["steps"], q["shrink"]["lambda"]))
                assert (meta["selected_steps"], meta["selected_lambda"]) == (
                    chosen["steps"], chosen["shrink"]["lambda"])
            d["by_fold"].append({"date": fold["date"], "league": fold["league"],
                **{k: meta[k] for k in ("raw_training_rows", "tuning_rows", "validation_rows",
                   "tuning_current_rows", "validation_current_rows", "learned", "boundary",
                   "selected_steps", "selected_lambda", "cold_start_reasons")},
                "checkpoints": [{"steps": q["steps"], **q["shrink"]}
                                for q in meta["validation_checkpoints"]]})
    detail["training_diagnostics"] = diagnostics
    detail["independent_subgroup_identity_checks"] = identity_checks
    detail["matched_comparisons"] = {}
    for name in SPECS:
        for suffix in ("", "_market25", "_round94_25"):
            candidate = name+suffix
            for prefix in ("market_earlystop145_", "market_tree143_"):
                control = candidate.replace("market_shrink146_", prefix)
                detail["matched_comparisons"][candidate+"::"+control] = comparison(rows, control, candidate)
    hashes = dict(load(FOLDER/"model_source_hashes.json"))
    for p in (Path(__file__).resolve(), VP, MP, native_path):
        hashes[str(p)] = digest(p)
    for name in ("predictions", "folds", "summary", "features", "model_policy", "model_source_hashes"):
        p = FOLDER/(name+".json")
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    assert checks == 1968 and not RP.exists()
    save(RP, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
              "independent_scalar_metric_groups": checks, "rounds": {"146": detail},
              "source_hashes": hashes, "untouched_holdout": False,
              "selection_bias_corrected": False, "production_activation": False})


def report():
    assert load(STATE)["status"] == "PASS"
    v, m, rr = load(VP), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["partition_checks"] == v["target_pollution_checks"] == 352
    assert m["independent_probability_metric_groups"] == 1968
    r = rr["rounds"]["146"]
    assert r["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    learned = sum(d["learned_folds"] for d in r["training_diagnostics"].values())
    selected_sum = sum(sum(int(k)*n for k, n in d["selected_steps_counts"].items())
                       for d in r["training_diagnostics"].values())
    assert v["selection_checks"] == v["tuning_target_pollution_checks"] == learned
    assert v["validation_checkpoint_groups"] == v["shrink_optimality_checks"] == learned*6
    assert v["tuning_tree_fits"] == learned*80*3
    assert v["full_tree_fits"] == selected_sum*3 and v["selected_steps_sum"] == selected_sum
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")["overall"]
    new = [n for n in summary if n.startswith("market_shrink146_")]
    assert len(summary) == 246 and len(new) == 12
    for name, value in summary.items():
        assert value == metrics(rows, name)
    parent = {q["id"]: q for q in load(WORK/"change_direction_round145_2026-11-01/predictions.json")}
    assert len(parent) == 258 and set(parent) == {r["id"] for r in rows}
    assert all(all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items()) for q in rows)
    best = max(new, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in new)
    lines = ["# 第146轮：历史验证联合选择轮数与市场收缩", "",
        f"真实三盘训练池1433场，完整目标258场、88折。新增最高{summary[best]['hits']}/258，"
        f"继承历史最高{historical}/258；目标至少168/258。",
        "同联赛严格目标北京日前分段，训练80轮、六检查点。每点以加权NLL选择"
        "[0,1]凸混合权重，端点判定或固定60次二分；联合选轮数与权重后完整历史重拟合。"
        "0轮使用精确market，0权重及资格不足保留全部目标。",
        "", "| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |",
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
    interval = r["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    lines += ["", f"352次完整模型重拟合，{learned*6}组检查点与收缩最优性检查；"
              f"目标污染352组，验证监督污染调参树{v['tuning_target_pollution_checks']}组。"
              f"权重最大误差{v['max_weight_error']:.3g}，"
              f"检查点概率最大误差{v['max_checkpoint_probability_error']:.3g}，"
              f"NLL最大误差{v['max_checkpoint_nll_error']:.3g}。",
              f"新增最高{best}整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%；"
              f"混淆矩阵{summary[best]['confusion_actual_rows']}。",
              "1968组全量/联赛/月指标独立复算。逐折lambda、六项检查点、训练与验证新季数量、"
              "置信错误及完整目标ID见风险JSON。连续权重增加验证选择自由度；"
              "反复研究同一目标队列的选择偏差未校正，没有未触碰留出集或生产激活。", ""]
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
    marker = "<!-- trend-round146:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round146:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(REPORT)] = digest(REPORT)
    hashes_readback(hashes)
    save(FINAL, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
                 "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
                 "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
                 "sources_rechecked": len(hashes), "source_hashes": hashes,
                 "untouched_holdout": False, "production_activation": False})
    print("FINAL146_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    assert not STATE.exists()
    freeze()
    sources()
    state = {"status": "RUNNING", "stage": "training", "pid": os.getpid(),
             "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_shrink_models.py"
    stages = [("training", [script]), ("verification", [script, "--verify"]),
              ("metrics", ["scripts/verify_change_probability_metrics.py",
                           "--source", str(FOLDER), "--receipt", str(MP)])]
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(STATE, state)
            print("STAGE146", stage, flush=True)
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
