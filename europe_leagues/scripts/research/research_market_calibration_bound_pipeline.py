"""159完整训练、独立核验、概率风险和报告读回。"""
from collections import Counter
import math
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
from scripts.research.research_market_calibration_bound import POLICY, SPECS, scalar_check
from scripts.research.research_market_calibration_bound_models import (
    FOLDER, PARENT, RECEIPT, freeze, sources)
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.verify_market_season_cap_final_readback import weight_metadata
from scripts.research.research_market_prequential_core import fingerprint, numeric

STATE = WORK/"change_direction_round159_pipeline_2026-11-01.json"
MP = WORK/"change_direction_round159_metrics_2026-11-01.json"
RP = WORK/"change_direction_round159_day_risk_audit_2026-11-01.json"
REPORT = WORK/"change_direction_round159_method_2026-11-01.md"
FINAL = WORK/"change_direction_round159_final_audit_2026-11-01.json"
READBACK = WORK/"change_direction_round159_report_readback_2026-11-01.json"


def risk():
    assert not RP.exists()
    rows, summary = load(FOLDER/"predictions.json"), load(FOLDER/"summary.json")
    new = [n for n in summary["overall"] if n.startswith("market_calibration_bound159_")]
    assert len(new) == 12 and len(summary["overall"]) == 402
    baseline = {r["id"]: r["arms"]["round94_best"] for r in rows}
    groups = dict(overall={"all": rows},
        by_league={l: [r for r in rows if r["league"] == l] for l in summary["by_league"]},
        by_month={m: [r for r in rows if r["date"][:7] == m] for m in summary["by_month"]})
    detail = {scope: {g: {n: assessment(rr, n, baseline) for n in summary["overall"]}
                       for g, rr in grouped.items()} for scope, grouped in groups.items()}
    detail["matched_comparisons"] = {n: comparison(
        rows, n.replace("market_calibration_bound159_", "market_season_cap158_"), n) for n in new}
    detail["whole_day_bootstrap_descriptive"] = {
        n: day_block_bootstrap(rows, n, baseline) for n in ["market", "round94_best"]+new}
    save(RP, dict(status="PASS_POSTMATCH_DIAGNOSTIC_ONLY", full_target_denominator=258,
        independent_scalar_metric_groups=3216, detail=detail, selection_bias_corrected=False,
        untouched_holdout=False, production_activation=False))


def report():
    rows, summary, folds = (load(FOLDER/(n+".json")) for n in ("predictions", "summary", "folds"))
    v, m, rr = load(RECEIPT), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["partition_checks"] == v["target_pollution_checks"] == 352
    assert m["independent_probability_metric_groups"] == rr["independent_scalar_metric_groups"] == 3216
    new = [n for n in summary["overall"] if n.startswith("market_calibration_bound159_")]
    best = max(new, key=lambda n: summary["overall"][n]["hits"])
    historical = max(q["hits"] for n, q in summary["overall"].items() if n not in new)
    lines = ["# 第159轮：校准段限制趋势修正幅度", "",
        f"完整258场、88个联赛/北京日窗口、1433场三盘历史。新增最高"
        f"{summary['overall'][best]['hits']}/258；继承最高{historical}/258，目标至少168/258。",
        "训练、选轮、OOF缓存及校准严格排除目标北京日与未来，不筛场、不拼接联赛赢家。",
        "新增步骤：校准段求解两个分支的有界二元NLL收缩，"
        "alpha∈[0,选轮alpha]，rho=1/(本季校准分支监督行数+8)，"
        "旧季0.25/本季1。条件主客分支不使用平局监督；无监督时系数为零且NLL不适用。",
        "风险：同一校准段同时用于收缩和13档偏移选择；重复研究258场的选择偏差未校正。"
        "整日bootstrap仅描述，没有未触碰留出验收，不自动激活生产。",
        "仅改变选轮至偏移校准之间的收缩步骤；保留158的树、旧季训练权重上限、"
        "四规格、最近20日选轮/校准与两种固定25%融合。", "",
        "| 新方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | ≥70%错/样本 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for n in new:
        q, d = summary["overall"][n], rr["detail"]["overall"]["all"][n]
        h = d["high_confidence_errors"]["0.7"]
        lines.append(f"| {n} | {q['hits']} | {q['accuracy']:.4f} | {q['nll']:.6f} | "
                     f"{q['brier']:.6f} | {d['ece10_descriptive']:.6f} | {h['errors']}/{h['samples']} |")
    lines += ["", "| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |",
              "|---|---|---:|---:|---:|---:|"]
    for n, c in rr["detail"]["matched_comparisons"].items():
        a, b = summary["overall"][c["control"]], summary["overall"][n]
        q = c["metrics"]
        lines.append(f"| {n} | {c['control']} | {q['gain_vs_round94']}/{q['loss_vs_round94']} | "
                     f"{q['net_vs_round94']} | {b['nll']-a['nll']:.6f} | {b['brier']-a['brier']:.6f} |")
    lines += ["", "| 范围 | 分组 | 方案 | 分母 | 命中 | NLL | Brier |",
              "|---|---|---|---:|---:|---:|---:|"]
    for scope in ("by_league", "by_month"):
        for g, values in summary[scope].items():
            for n in new:
                q = values[n]
                lines.append(f"| {scope} | {g} | {n} | {q['samples']} | {q['hits']} | "
                             f"{q['nll']:.6f} | {q['brier']:.6f} |")
    lines += ["", "| 模型 | 北京日 | 联赛 | 学习 | 分支 | 轮数 | 选轮上限 | 校准系数 | rho | 校准NLL | J |",
              "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for f in folds:
        for n, meta in f["schemes"].items():
            for h in (0, 1):
                if meta["learned"]:
                    q = meta["calibration_shrink"][h]
                    values = [f"{q['rho']:.12g}",
                              "-" if q["binary_nll"] is None else f"{q['binary_nll']:.12g}",
                              "-" if q["penalized_objective"] is None else f"{q['penalized_objective']:.12g}"]
                else:
                    values = ["-"]*3
                lines.append("| "+" | ".join([n, f["date"], f["league"], str(meta["learned"]), str(h),
                    str(meta["selected_steps"][h]), f"{meta['selection_lambda'][h]:.12g}",
                    f"{meta['selected_lambda'][h]:.12g}", *values])+" |")
    lines += ["", f"新增最高{best}混淆矩阵：{summary['overall'][best]['confusion_actual_rows']}。",
              f"整日风险：{rr['detail']['whole_day_bootstrap_descriptive'][best]}。", ""]
    text = "\n".join(lines)
    assert not REPORT.exists()
    REPORT.write_text(text)
    research = WORK/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round159:start -->"
    assert marker not in original
    research.write_text(original.rstrip()+"\n\n"+marker+"\n"+text+"\n<!-- trend-round159:end -->\n")
    assert REPORT.read_text() == text and text in research.read_text()


def final_readback():
    assert not FINAL.exists() and not READBACK.exists()
    v, m, rr = load(RECEIPT), load(MP), load(RP)
    assert v["status"] == m["status"] == "PASS"
    assert v["refits"] == v["partition_checks"] == v["target_pollution_checks"] == 352
    assert load(FOLDER/"model_policy.json") == POLICY
    state = load(STATE)
    assert state["status"] == "PASS" and state["stage"] == "complete"
    rows, pool, folds, summary = (load(FOLDER/(n+".json")) for n in
                                  ("predictions", "features", "folds", "summary"))
    ri, fi = {r["id"]: r for r in rows}, {r["id"]: r for r in pool}
    inherited = {r["id"]: r for r in load(PARENT/"predictions.json")}
    parent_folds = {(f["date"], f["league"]): f for f in load(PARENT/"folds.json")}
    assert len(ri) == len(rows) == 258 and len(fi) == len(pool) == 1433 and len(folds) == 88
    assert set(ri) == set(inherited) and len(summary["overall"]) == 402
    new = [n for n in summary["overall"] if n.startswith("market_calibration_bound159_")]
    assert len(new) == 12
    fusions = 0
    for r in rows:
        parent = inherited[r["id"]]
        assert all(r[k] == parent[k] for k in ("date", "league", "label", "goals", "home", "away"))
        assert all(r["arms"][n] == p for n, p in parent["arms"].items())
        assert set(r["arms"]) == set(summary["overall"])
        for n in new:
            for suffix, base in (("_market25", "market"), ("_round94_25", "round94_best")):
                if n.endswith(suffix):
                    assert r["arms"][n] == [
                        .25*r["arms"][n[:-len(suffix)]][c]+.75*r["arms"][base][c] for c in range(3)]
                    fusions += 1
    assert fusions == 2064
    coverage, learned, bound_checks = [], 0, 0
    caches, identities = {}, set()
    for entry in load(FOLDER/"oof_cache.json"):
        record = entry["record"]
        assert entry["hash"] == fingerprint(record)
        spec = record["spec"]
        identity = (record["league"], record["season"], record["date"], spec["design"], spec["depth"])
        assert identity not in identities
        identities.add(identity)
        train = [r for r in pool if r["league"] == record["league"] and r["date"] < record["date"]]
        daily = sorted((r for r in pool if r["league"] == record["league"] and
                        r["season"] == record["season"] and r["date"] == record["date"]),
                       key=lambda r: r["id"])
        assert record["training_ids"] == [r["id"] for r in train]
        assert record["target_ids"] == [r["id"] for r in daily]
        assert record["input_hash"] == fingerprint([numeric(r) for r in train+daily])
        weight_metadata(record["fit"], train)
        key = (spec["design"], spec["depth"])
        caches.setdefault(key, {}).update({
            rid: {p["steps"]: p["probabilities"][j] for p in record["checkpoints"]}
            for j, rid in enumerate(record["target_ids"])})
    assert len(identities) == v["oof_unique_fit_calls"]
    for f in folds:
        coverage += f["target_ids"]
        parent = parent_folds[f["date"], f["league"]]
        assert f["training_ids"] == parent["training_ids"] and f["target_ids"] == parent["target_ids"]
        assert all(fi[k]["date"] < f["date"] and fi[k]["league"] == f["league"] for k in f["training_ids"])
        for n, meta in f["schemes"].items():
            pm = parent["schemes"][n.replace("market_calibration_bound159_", "market_season_cap158_")]
            assert meta["selection_lambda"] == pm["selected_lambda"]
            for k in ("selected_steps", "selection_checkpoints", "training_ids", "selection_ids",
                      "calibration_ids", "oof_days", "learned", "cold_start_reasons"):
                assert meta[k] == pm[k]
            if meta["learned"]:
                learned += 1
                assert meta["full_fit"] == pm["full_fit"]
                weight_metadata(meta["full_fit"], [fi[k] for k in meta["training_ids"]])
                calibration = [fi[k] for k in meta["calibration_ids"]]
                spec = SPECS[n]
                points = caches[spec["design"], spec["depth"]]
                for h in (0, 1):
                    pp = [points[r["id"]][meta["selected_steps"][h]] for r in calibration]
                    scalar_check(calibration, pp, h, meta["calibration_shrink"][h],
                                 meta["selection_lambda"][h])
                    bound_checks += 1
            else:
                assert all(ri[k]["arms"][n] == ri[k]["arms"]["market"] for k in f["target_ids"])
    assert Counter(coverage) == Counter(ri.keys())
    assert bound_checks == v["calibration_bound_checks"] == learned*2
    assert v.get("calibration_bound_offset_checks", 0) == learned*13
    groups = dict(overall={"all": rows},
        by_league={l: [r for r in rows if r["league"] == l] for l in summary["by_league"]},
        by_month={mo: [r for r in rows if r["date"][:7] == mo] for mo in summary["by_month"]})
    count = 0
    for scope, grouped in groups.items():
        for g, selected in grouped.items():
            for n in summary["overall"]:
                calculated = metrics(selected, n)
                stored = summary["overall"][n] if scope == "overall" else summary[scope][g][n]
                assert calculated == stored
                assert all(rr["detail"][scope][g][n][k] == val for k, val in calculated.items())
                count += 1
    assert count == m["independent_probability_metric_groups"] == rr["independent_scalar_metric_groups"] == 3216
    text = REPORT.read_text()
    assert "选择偏差未校正" in text
    tables = [[p.strip() for p in line.split("|")[1:-1]]
              for line in text.splitlines() if line.startswith("|")]
    report_rows = {r[0]: r[1:] for r in tables if len(r) == 7 and r[0] in new}
    subgroup = {(r[0], r[1], r[2]): r[3:] for r in tables
                if len(r) == 7 and r[0] in ("by_league", "by_month")}
    comparison_rows = {(r[0], r[1]): r[2:] for r in tables if len(r) == 6 and r[0] in new}
    training_rows = {(r[0], r[1], r[2], r[4]): [r[3], *r[5:]]
                     for r in tables if len(r) == 11 and r[0] in SPECS}
    assert len(report_rows) == 12
    assert len(subgroup) == 84 and len(comparison_rows) == 12 and len(training_rows) == 704
    for n in new:
        q, d = summary["overall"][n], rr["detail"]["overall"]["all"][n]
        h = d["high_confidence_errors"]["0.7"]
        assert report_rows[n] == [str(q["hits"]), f"{q['accuracy']:.4f}", f"{q['nll']:.6f}",
            f"{q['brier']:.6f}", f"{d['ece10_descriptive']:.6f}", f"{h['errors']}/{h['samples']}"]
    for scope in ("by_league", "by_month"):
        for g, values in summary[scope].items():
            for n in new:
                q = values[n]
                assert subgroup[scope, g, n] == [str(q["samples"]), str(q["hits"]),
                                                f"{q['nll']:.6f}", f"{q['brier']:.6f}"]
    top = lambda p: max(range(3), key=lambda c: p[c])
    for n, saved in rr["detail"]["matched_comparisons"].items():
        control = n.replace("market_calibration_bound159_", "market_season_cap158_")
        assert saved["control"] == control and saved["candidate"] == n
        gain = sum(top(r["arms"][n]) == r["label"] and top(r["arms"][control]) != r["label"] for r in rows)
        loss = sum(top(r["arms"][n]) != r["label"] and top(r["arms"][control]) == r["label"] for r in rows)
        a, b = summary["overall"][control], summary["overall"][n]
        assert comparison_rows[n, control] == [f"{gain}/{loss}", str(gain-loss),
            f"{b['nll']-a['nll']:.6f}", f"{b['brier']-a['brier']:.6f}"]
    for f in folds:
        for n, meta in f["schemes"].items():
            for h in (0, 1):
                if meta["learned"]:
                    q = meta["calibration_shrink"][h]
                    values = [f"{q['rho']:.12g}",
                              "-" if q["binary_nll"] is None else f"{q['binary_nll']:.12g}",
                              "-" if q["penalized_objective"] is None else f"{q['penalized_objective']:.12g}"]
                else:
                    values = ["-"]*3
                assert training_rows[n, f["date"], f["league"], str(h)] == [
                    str(meta["learned"]), str(meta["selected_steps"][h]),
                    f"{meta['selection_lambda'][h]:.12g}", f"{meta['selected_lambda'][h]:.12g}", *values]
    hashes = dict(sources())
    for name in ("predictions", "features", "summary", "folds", "oof_cache",
                 "model_policy", "model_source_hashes"):
        path = FOLDER/(name+".json")
        hashes[str(path)] = digest(path)
    for path in (RECEIPT, MP, RP, STATE, REPORT):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    candidate = max(summary["overall"][n]["hits"] for n in new)
    historical = max(q["hits"] for n, q in summary["overall"].items() if n not in new)
    record = dict(status="PASS_FINAL_READBACK", full_target_denominator=258,
        candidate_best_hits=candidate, historical_best_hits=historical,
        goal_required_hits=168, goal_achieved=max(candidate, historical) >= 168,
        independent_metric_groups=count, calibration_bound_checks=bound_checks,
        production_activation=False, untouched_holdout=False, source_hashes=hashes)
    save(FINAL, record)
    hashes[str(FINAL)] = digest(FINAL)
    hashes_readback(hashes)
    save(READBACK, dict(record, status="PASS_REPORT_AND_FINAL_SOURCE_READBACK",
        fusion_probability_checks=fusions, sources_rechecked=len(hashes), source_hashes=hashes))
    print("REPORT159_FINAL_READBACK_PASS", candidate, historical, len(hashes), flush=True)


def execute():
    assert not STATE.exists()
    freeze()
    sources()
    state = dict(status="RUNNING", stage="training", full_target_denominator=258,
                 production_activation=False, goal_achieved=False, pid=os.getpid())
    save(STATE, state)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", OMP_NUM_THREADS="1",
               OPENBLAS_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1")
    script = "scripts/research/research_market_calibration_bound_models.py"
    try:
        for stage, args in (("training", [script]), ("verification", [script, "--verify"]),
                            ("metrics", ["scripts/verify_change_probability_metrics.py",
                                         "--source", str(FOLDER), "--receipt", str(MP)])):
            state["stage"] = stage
            save(STATE, state)
            subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, check=True)
        state["stage"] = "risk"
        save(STATE, state)
        risk()
        report()
        state.update(status="PASS", stage="complete")
        save(STATE, state)
        final_readback()
    except Exception:
        state.update(status="FAILED", error=traceback.format_exc())
        save(STATE, state)
        raise


if __name__ == "__main__":
    execute()
