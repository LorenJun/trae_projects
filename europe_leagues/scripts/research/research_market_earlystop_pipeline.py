"""第145轮历史验证选择训练轮数的完整流水线及透明报告。"""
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
from scripts.research.research_market_earlystop_models import sources, FOLDER, SPECS, RECEIPT as VP
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK/"change_direction_round145_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round145_metrics_2026-11-01.json"
RP = WORK/"change_direction_round145_day_risk_audit_2026-11-01.json"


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
    diagnostics = {name: {"fold_calls": len(folds), "learned_folds": 0,
        "selected_steps_counts": {str(s): 0 for s in (0, 5, 10, 20, 40, 80)},
        "zero_steps_target_ids": [], "cold_start_target_ids": [], "by_fold": []} for name in SPECS}
    subgroup_checks = 0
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
                ids = meta[segment+"_ids"]
                assert all(native[k]["date"] < fold["date"] and native[k]["league"] == fold["league"]
                    for k in ids)
                subgroup_checks += len(ids)
            d = diagnostics[name]
            d["learned_folds"] += meta["learned"]
            d["selected_steps_counts"][str(meta["selected_steps"])] += 1
            if meta["selected_steps"] == 0:
                d["zero_steps_target_ids"].extend(fold["target_ids"])
            if not meta["learned"]:
                d["cold_start_target_ids"].extend(fold["target_ids"])
            else:
                assert meta["tuning_fit"]["training_ids"] == meta["tuning_ids"]
                assert meta["full_fit"]["training_ids"] == expected
                assert len(meta["full_fit"]["steps"]) == meta["selected_steps"]
                assert meta["selected_steps"] == min(meta["validation_checkpoints"],
                    key=lambda r: (r["weighted_nll"], r["steps"]))["steps"]
            d["by_fold"].append({"date": fold["date"], "league": fold["league"],
                **{k: meta[k] for k in ("raw_training_rows", "tuning_rows", "validation_rows",
                    "tuning_classes", "validation_classes", "tuning_current_rows",
                    "validation_current_rows", "learned", "cold_start_reasons", "boundary",
                    "selected_steps")},
                "checkpoint_nll": [{k: r[k] for k in ("steps", "weighted_nll")}
                    for r in meta["validation_checkpoints"]]})
    detail["training_diagnostics"] = diagnostics
    detail["independent_subgroup_identity_checks"] = subgroup_checks
    detail["matched_vs_fixed80"] = {}
    for design in ("compact", "expanded"):
        for depth in (1, 2):
            for suffix in ("", "_market25", "_round94_25"):
                candidate = f"market_earlystop145_{design}_depth{depth}"+suffix
                control = f"market_tree143_{design}_depth{depth}"+suffix
                detail["matched_vs_fixed80"][candidate] = comparison(rows, control, candidate)
    hashes = dict(load(FOLDER/"model_source_hashes.json"))
    for p in (Path(__file__).resolve(), VP, MP, native_path):
        hashes[str(p)] = digest(p)
    for name in ("predictions", "folds", "summary", "features", "model_policy", "model_source_hashes"):
        p = FOLDER/(name+".json")
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    assert checks == 234*8 and not RP.exists()
    save(RP, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY",
        "independent_scalar_metric_groups": checks, "full_target_denominator": 258,
        "rounds": {"145": detail}, "source_hashes": hashes,
        "untouched_holdout": False, "selection_bias_corrected": False, "production_activation": False})


def report():
    assert load(STATE)["status"] == "PASS"
    v, m, rr = load(VP), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["target_pollution_checks"] == v["partition_checks"] == 352
    assert m["independent_probability_metric_groups"] == 234*8
    assert rr["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    r = rr["rounds"]["145"]
    assert r["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    learned = sum(d["learned_folds"] for d in r["training_diagnostics"].values())
    selected_sum = sum(sum(int(k)*n for k, n in d["selected_steps_counts"].items())
        for d in r["training_diagnostics"].values())
    assert v["selection_checks"] == v["validation_structure_pollution_checks"] == learned
    assert v["validation_checkpoint_groups"] == learned*6
    assert v["tuning_tree_fits"] == learned*80*3
    assert v["full_tree_fits"] == selected_sum*3
    assert v["selected_steps_sum"] == selected_sum
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")["overall"]
    new = [n for n in summary if n.startswith("market_earlystop145_")]
    assert len(summary) == 234 and len(new) == 12
    for name, q in summary.items():
        assert q == metrics(rows, name)
    parent = {q["id"]: q for q in load(WORK/"change_direction_round144_2026-11-01/predictions.json")}
    assert len(parent) == 258 and set(parent) == {r["id"] for r in rows}
    assert all(all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items()) for q in rows)
    best = max(new, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in new)
    lines = ["# 第145轮：历史验证选择市场残差树训练轮数", "",
        f"真实三盘训练池1433场、完整目标258场；新增最高{summary[best]['hits']}/258，"
        f"历史最高{historical}/258，目标至少168命中。",
        "每个联赛/目标北京日只使用严格此前历史。最后四分之一唯一日期为验证段，"
        "同日不跨段；调参训练段至少30且三类齐全、验证段至少30，否则保留market。",
        "58/122维×深度1/2，共用143冻结树实现及参数。历史训练80轮，"
        "验证0/5/10/20/40/80轮加权NLL，最低者选定轮数、完全相同选更少轮数；"
        "随后完整严格历史按选定轮数重拟合。旧季0.25权重，其余1。"
        "验证监督不进入调参树；目标赛果不进入选择或拟合。",
        "", "| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for name in new:
        q, d = summary[name], r["overall"]["all"][name]
        high = d["high_confidence_errors"]["0.7"]
        lines.append(f"| {name} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
            f"{q['brier']:.6f} | {d['ece10_descriptive']:.6f} | {high['errors']}/{high['samples']} |")
    lines += ["", "## 同设计同深度对固定80轮", "",
        "| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |",
        "|---|---|---:|---:|---:|---:|"]
    for c in r["matched_vs_fixed80"].values():
        a, b = (summary[c[k]] for k in ("control", "candidate"))
        q = c["metrics"]
        lines.append(f"| {c['candidate']} | {c['control']} | "
            f"{q['gain_vs_round94']}/{q['loss_vs_round94']} | {q['net_vs_round94']} | "
            f"{b['nll']-a['nll']:.6f} | {b['brier']-a['brier']:.6f} |")
    lines += ["", "## 历史选择诊断", "",
        "| 模型 | 学习折/88 | 0/5/10/20/40/80轮折数 | 0轮目标 | 资格不足目标 |",
        "|---|---:|---|---:|---:|"]
    for name, d in r["training_diagnostics"].items():
        distribution = "/".join(str(d["selected_steps_counts"][str(k)]) for k in (0, 5, 10, 20, 40, 80))
        lines.append(f"| {name} | {d['learned_folds']} | {distribution} | "
            f"{len(d['zero_steps_target_ids'])} | {len(d['cold_start_target_ids'])} |")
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
        f"352次完整模型重拟合；历史选择{learned}组，历史验证检查点"
        f"{v['validation_checkpoint_groups']}组；调参结构树{v['tuning_tree_fits']}棵，"
        f"完整历史结构树{v['full_tree_fits']}棵。"
        f"目标污染352组，验证监督污染调参结构不变{v['validation_structure_pollution_checks']}组。",
        f"标量检查点概率最大误差{v['max_checkpoint_probability_error']:.3g}，"
        f"NLL最大误差{v['max_checkpoint_nll_error']:.3g}。",
        f"新增最高{best}整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%；"
        f"混淆矩阵{summary[best]['confusion_actual_rows']}。",
        "234项全量/联赛/月1872组指标独立复算；折内日期分段、六项验证损失、"
        "选轮数、0轮和资格不足目标ID、高置信错误及整日bootstrap见风险JSON。",
        "历史段内选择轮数不消除反复查看目标队列的选择偏差；概率未额外独立校准。"
        "94只作固定目标融合，不筛样、不拼接联赛赢家，不激活生产。",
        "", "## 证据文件", "", f"- [独立重拟合](file://{VP})",
        f"- [独立指标](file://{MP})", f"- [风险审计](file://{RP})", ""]
    hashes = {**rr["source_hashes"], **v["source_hashes"], **m["source_hashes"]}
    for p in (VP, MP, RP, STATE):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    path = WORK/"change_direction_round145_method_2026-11-01.md"
    assert not path.exists()
    text = "\n".join(lines)
    path.write_text(text)
    assert path.read_text() == text
    research = WORK/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round145:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round145:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    fp = WORK/"change_direction_round145_final_audit_2026-11-01.json"
    assert not fp.exists()
    save(fp, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
        "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
        "sources_rechecked": len(hashes), "source_hashes": hashes, "report_rows": 12,
        "untouched_holdout": False, "production_activation": False})
    print("FINAL145_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    sources()
    assert not STATE.exists()
    state = {"status": "RUNNING", "stage": "training", "pid": os.getpid(),
        "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_earlystop_models.py"
    stages = [("training", [script]), ("verification", [script, "--verify"]),
        ("metrics", ["scripts/verify_change_probability_metrics.py",
            "--source", str(FOLDER), "--receipt", str(MP)])]
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(STATE, state)
            print("STAGE145", stage, flush=True)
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
