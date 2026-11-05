"""第151轮本赛季选轮模型完整流水线与资格风险报告。"""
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
from scripts.research.research_market_current_models import sources, freeze, FOLDER, SPECS, RECEIPT as VP
from scripts.research.research_state_exposure import WORK, hashes_readback

STATE = WORK/"change_direction_round151_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round151_metrics_2026-11-01.json"
RP = WORK/"change_direction_round151_day_risk_audit_2026-11-01.json"
REPORT = WORK/"change_direction_round151_method_2026-11-01.md"
FINAL = WORK/"change_direction_round151_final_audit_2026-11-01.json"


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
    ranked = ["market", "round94_best"]+[n for n in names if n.startswith("market_current151_")]
    detail["three_class_ranking_descriptive"] = {
        name: {str(c): weighted_pair_auc(rows, name, c, [1.]*len(rows)) for c in range(3)}
        for name in ranked}
    native_path = WORK/"change_direction_recovered_history_2026-10-31/features.json"
    native = {r["id"]: r for r in load(native_path)}
    folds, pool = load(FOLDER/"folds.json"), load(FOLDER/"features.json")
    fi = {q["id"]: q for q in pool}
    detail["independent_fold_coverage"] = audit_records(folds, {r["id"]: r for r in rows}, native)
    diagnostics = {name: {"fold_calls": 88, "learned_folds": 0,
        "selected_steps_counts": {str(s): 0 for s in (0, 5, 10, 20, 40, 80)},
        "selected_offset_counts": {str(i/10): 0 for i in range(-4, 9)},
        "zero_lambda_target_ids": [], "cold_start_target_ids": [], "by_fold": []} for name in SPECS}
    identities = 0
    for fold in folds:
        expected = [r["id"] for r in pool if r["date"] < fold["date"] and r["league"] == fold["league"]]
        assert expected == fold["training_ids"]
        for name, meta in fold["schemes"].items():
            assert meta["training_ids"] == expected
            assert {fi[k]["season"] for k in fold["target_ids"]} == {meta["target_season"]}
            segments = [meta[s+"_ids"] for s in ("tuning", "selection", "calibration")]
            assert sorted(k for segment in segments for k in segment) == sorted(expected)
            assert all(not set(segments[i]) & set(segments[j]) for i in range(3) for j in range(i))
            assert all(not {native[k]["date"] for k in segments[i]} & {
                native[k]["date"] for k in segments[j]} for i in range(3) for j in range(i))
            for segment in ("tuning", "selection", "calibration"):
                for k in meta[segment+"_ids"]:
                    assert native[k]["date"] < fold["date"] and native[k]["league"] == fold["league"]
                    identities += 1
                assert meta[segment+"_current_rows"] == sum(
                    native[k]["season"] == meta["target_season"] for k in meta[segment+"_ids"])
                if segment != "tuning":
                    assert meta[segment+"_current_rows"] == len(meta[segment+"_ids"])
            d = diagnostics[name]
            d["learned_folds"] += meta["learned"]
            d["selected_steps_counts"][str(meta["selected_steps"])] += 1
            d["selected_offset_counts"][str(meta["selected_offset"])] += 1
            if meta["selected_lambda"] == 0:
                d["zero_lambda_target_ids"].extend(fold["target_ids"])
            if not meta["learned"]:
                d["cold_start_target_ids"].extend(fold["target_ids"])
            else:
                assert meta["tuning_fit"]["training_ids"] == meta["tuning_ids"]
                assert meta["full_fit"]["training_ids"] == expected
                chosen = min(meta["selection_checkpoints"], key=lambda q: (
                    q["shrink"]["weighted_nll"], q["steps"], q["shrink"]["lambda"]))
                assert (meta["selected_steps"], meta["selected_lambda"]) == (
                    chosen["steps"], chosen["shrink"]["lambda"])
                zero = next(q for q in meta["offset_candidates"] if q["offset"] == 0)
                assert all(q["eligible"] == (q["weighted_nll"] <= zero["weighted_nll"]+.01)
                           for q in meta["offset_candidates"])
                chosen = min((q for q in meta["offset_candidates"] if q["eligible"]),
                    key=lambda q: (-q["objective"], abs(q["offset"]), q["offset"]))
                assert meta["selected_offset"] == chosen["offset"]
            d["by_fold"].append({"date": fold["date"], "league": fold["league"],
                **{k: meta[k] for k in ("boundaries", "target_season", "current_history_days", "learned",
                   "selected_steps", "selected_lambda", "selected_offset", "cold_start_reasons",
                   "tuning_current_rows", "selection_current_rows", "calibration_current_rows")},
                "segment_rows": {s: len(meta[s+"_ids"]) for s in ("tuning", "selection", "calibration")},
                "checkpoints": [{"steps": q["steps"], **q["shrink"]} for q in meta["selection_checkpoints"]],
                "offset_candidates": meta["offset_candidates"]})
    for d in diagnostics.values():
        for segment in ("selection", "calibration"):
            counts = [q["segment_rows"][segment] for q in d["by_fold"] if q["learned"]]
            d[segment+"_learned_min_median_max"] = [min(counts), statistics.median(counts), max(counts)] if counts else []
    detail["training_diagnostics"] = diagnostics
    detail["independent_subgroup_identity_checks"] = identities
    detail["matched_comparisons"] = {}
    for name in SPECS:
        for suffix in ("", "_market25", "_round94_25"):
            candidate = name+suffix
            for prefix in ("market_decision149_", "market_hierarchy148_"):
                control = candidate.replace("market_current151_", prefix)
                detail["matched_comparisons"][candidate+"::"+control] = comparison(rows, control, candidate)
    hashes = dict(load(FOLDER/"model_source_hashes.json"))
    for p in (Path(__file__).resolve(), VP, MP, native_path):
        hashes[str(p)] = digest(p)
    for name in ("predictions", "folds", "summary", "features", "model_policy", "model_source_hashes"):
        p = FOLDER/(name+".json")
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    assert checks == 2448 and not RP.exists()
    save(RP, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
              "independent_scalar_metric_groups": checks, "rounds": {"151": detail},
              "source_hashes": hashes, "untouched_holdout": False,
              "selection_bias_corrected": False, "production_activation": False})


def report():
    assert load(STATE)["status"] == "PASS"
    v, m, rr = load(VP), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["partition_checks"] == v["target_pollution_checks"] == v["input_identity_checks"] == 352
    assert v["current_season_segment_checks"] == 704
    assert m["independent_probability_metric_groups"] == 2448
    r = rr["rounds"]["151"]
    assert r["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    learned = sum(d["learned_folds"] for d in r["training_diagnostics"].values())
    selected_sum = sum(sum(int(k)*n for k, n in d["selected_steps_counts"].items())
                       for d in r["training_diagnostics"].values())
    assert v["selection_supervision_isolation_checks"] == v["calibration_supervision_isolation_checks"] == learned
    assert v["tuning_target_pollution_checks"] == learned
    assert v["shrink_optimality_checks"] == learned*6 and v["offset_candidate_checks"] == learned*13
    assert v["tuning_tree_fits"] == learned*160 and v["full_tree_fits"] == selected_sum*2
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")["overall"]
    new = [n for n in summary if n.startswith("market_current151_")]
    assert len(summary) == 306 and len(new) == 12
    for name, value in summary.items():
        assert value == metrics(rows, name)
    parent = {q["id"]: q for q in load(WORK/"change_direction_round150_2026-11-01/predictions.json")}
    assert len(parent) == 258 and set(parent) == {r["id"] for r in rows}
    assert all(all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items()) for q in rows)
    best = max(new, key=lambda n: summary[n]["hits"])
    historical = max(q["hits"] for n, q in summary.items() if n not in new)
    lines = ["# 第151轮：本赛季连续历史选轮与校准", "",
        f"真实三盘训练池1433场，完整目标258场、88折。新增最高{summary[best]['hits']}/258，"
        f"继承历史最高{historical}/258；目标至少168/258。",
        "风险：选择/校准段可低至5行，方差高；资格不足保持盘口，仍纳入258分母。"
        "同一队列已反复研究，选择偏差未校正，没有未触碰留出集；整日bootstrap仅为描述。",
        "同联赛严格目标北京日前历史；仅用目标赛季日期60%/80%边界划分连续三段。"
        "旧季仅进入更早调参段。本季至少3个历史日，调参至少30行且三类齐全，"
        "选择与校准各至少5行。两级二元NLL树，旧季权重0.25，学习率0.05、叶L2=0.3、"
        "叶25、截断2；选择段联合选0/5/10/20/40/80轮和连续收缩。"
        "校准段选13档平局偏移，NLL增加≤0.01，最大化命中率−0.05×改判率。"
        "完整历史重拟合；目标赛季只作一致身份输入，不是标签污染字段。"
        "四纯模型、八固定融合，306方案全部258目标输出。", "",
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
    lines += ["", "| 模型 | 学习选轮行数最小/中位/最大 | 学习校准行数最小/中位/最大 |",
              "|---|---|---|"]
    for name, d in r["training_diagnostics"].items():
        a = "/".join(str(v) for v in d["selection_learned_min_median_max"])
        b = "/".join(str(v) for v in d["calibration_learned_min_median_max"])
        lines.append(f"| {name} | {a} | {b} |")
    lines += ["", "| 模型 | 偏移:折数 |", "|---|---|"]
    for name, d in r["training_diagnostics"].items():
        counts = ", ".join(f"{k}:{v}" for k, v in d["selected_offset_counts"].items())
        lines.append(f"| {name} | {counts} |")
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
    lines += ["", f"352次独立重拟合，{learned*6}组收缩、{learned*13}组偏移；"
              f"目标污染352组，选择/校准监督隔离各{learned}组。标量概率误差{v['max_scalar_error']:.3g}；"
              f"调参/重拟合概率误差{v['tuning_max_probability_error']:.3g}/{v['full_max_probability_error']:.3g}。",
              f"新增最高{best}整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%；"
              f"混淆矩阵{summary[best]['confusion_actual_rows']}。",
              "2448组全量/联赛/月指标独立复算；完整分段身份、资格理由、选轮、权重与偏移见风险JSON。"
              "不筛目标、不拼接联赛赢家、不自动激活生产。", ""]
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
    marker = "<!-- trend-round151:start -->"
    assert marker not in original
    block = marker+"\n"+text+"\n<!-- trend-round151:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(REPORT)] = digest(REPORT)
    hashes_readback(hashes)
    save(FINAL, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
                 "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
                 "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
                 "sources_rechecked": len(hashes), "source_hashes": hashes,
                 "untouched_holdout": False, "production_activation": False})
    print("FINAL151_PASS", summary[best]["hits"], len(hashes), flush=True)


def execute():
    assert not STATE.exists()
    freeze()
    sources()
    state = {"status": "RUNNING", "stage": "training", "pid": os.getpid(),
             "full_target_denominator": 258, "goal_achieved": False, "production_activation": False}
    save(STATE, state)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               VECLIB_MAXIMUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    script = "scripts/research/research_market_current_models.py"
    stages = [("training", [script]), ("verification", [script, "--verify"]),
              ("metrics", ["scripts/verify_change_probability_metrics.py",
                           "--source", str(FOLDER), "--receipt", str(MP)])]
    try:
        for stage, args in stages:
            state["stage"] = stage
            save(STATE, state)
            print("STAGE151", stage, flush=True)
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
