"""Independent paired measurement and evidence packaging for full-chain ablations."""
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import shutil
import sys

ROOT = Path("/Users/bytedance/trae_projects/europe_leagues")
TEMP = Path("/tmp/draw_optimization_full_20261029")
DEST = ROOT.parent / "draw_ablation_arbitration_2026-10-29"
sys.path.insert(0, str(ROOT))
from domain.adjustment_ledger import AdjustmentLedger
from domain.market_quality import assess_full_real_market

KEYS = ("home_win", "draw", "away_win")
LABELS = ("主胜", "平局", "客胜")
LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")


def load(path):
    if str(path).endswith(".gz"):
        return json.load(gzip.open(path, "rt"))
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def y(row):
    h, a = map(int, row["record"]["actual"].split("-"))
    return 0 if h > a else 1 if h == a else 2


def qualified(rows):
    return [r for r in rows if r["record"]["after_gate"]["passed"]]


def compact(rows):
    # Keep only measurement fields after validating the complete evidence. Holding
    # twenty full CLI cohorts simultaneously needlessly exhausts local memory.
    return [
        {"record": r["record"], "arms": {"after": {"formal": {
            k: r["arms"]["after"]["formal"].get(k)
            for k in ("prediction", "final_probabilities")
        }}}}
        for r in rows
    ]


def measure(rows):
    cm = [[0]*3 for _ in range(3)]
    nll = brier = 0.
    for row in qualified(rows):
        arm = row["arms"]["after"]
        p = [float(arm["formal"]["final_probabilities"][k]) for k in KEYS]
        assert all(math.isfinite(v) and 0 <= v <= 1 for v in p)
        assert abs(sum(p)-1) < 1e-8
        pick = LABELS.index(arm["formal"]["prediction"])
        actual = y(row)
        cm[actual][pick] += 1
        nll -= math.log(max(1e-15, p[actual]))
        brier += sum((p[i]-int(i == actual))**2 for i in range(3))
    n = sum(map(sum, cm))
    draws, picks, dh = sum(cm[1]), sum(r[1] for r in cm), cm[1][1]
    hits = sum(cm[i][i] for i in range(3))
    return {
        "n": n, "hits": hits, "accuracy": hits/n if n else None,
        "actual_draws": draws, "draw_picks": picks, "draw_hits": dh,
        "draw_false_positives": picks-dh,
        "draw_recall": dh/draws if draws else None,
        "draw_precision": dh/picks if picks else None,
        "nll": nll/n if n else None, "brier": brier/n if n else None,
        "confusion_actual_rows_H_D_A": cm,
        "decision_basis": "formal_final_decision",
    }


def changes(before, after):
    old = {r["record"]["match_id"]: r for r in qualified(before)}
    result = []
    for row in qualified(after):
        r = row["record"]
        prior = old[r["match_id"]]
        b = prior["arms"]["after"]["formal"]
        a = row["arms"]["after"]["formal"]
        if b["prediction"] != a["prediction"]:
            result.append({
                "match_id": r["match_id"], "league": r["league"], "date": r["date"],
                "home": r["home"], "away": r["away"], "actual": r["actual"],
                "before": b["prediction"], "after": a["prediction"],
                "correct_before": LABELS.index(b["prediction"]) == y(row),
                "correct_after": LABELS.index(a["prediction"]) == y(row),
                "before_probabilities": b["final_probabilities"],
                "after_probabilities": a["final_probabilities"],
            })
    return result


def daily_interval(before, after):
    # Resample dates as blocks: simultaneous matches are not independent trials.
    old = {r["record"]["match_id"]: r for r in qualified(before)}
    groups = defaultdict(lambda: [0, 0, 0., 0.])
    for row in qualified(after):
        prior = old[row["record"]["match_id"]]
        actual = y(row)
        a, b = row["arms"]["after"]["formal"], prior["arms"]["after"]["formal"]
        date = row["record"]["date"]
        g = groups[date]
        g[0] += 1
        g[1] += int(LABELS.index(a["prediction"]) == actual)-int(LABELS.index(b["prediction"]) == actual)
        g[2] += -math.log(a["final_probabilities"][KEYS[actual]])+math.log(b["final_probabilities"][KEYS[actual]])
        g[3] += sum((a["final_probabilities"][k]-int(i == actual))**2
                    -(b["final_probabilities"][k]-int(i == actual))**2
                    for i, k in enumerate(KEYS))
    values = list(groups.values())
    rng = random.Random(20261029)
    draws = [[], [], []]
    for _ in range(2000):
        sample = rng.choices(values, k=len(values))
        n = sum(r[0] for r in sample)
        for j in range(3):
            draws[j].append(sum(r[j+1] for r in sample)/n)
    intervals = [sorted(v) for v in draws]
    return {
        "method": "paired_date_block_bootstrap_2000_seed20261029",
        "date_count": len(values),
        **{k: [v[50], v[1949]] for k, v in zip(
            ("accuracy_delta_95", "nll_delta_95", "brier_delta_95"), intervals)},
        "limitation": "Exploratory intervals; repeated testing and reused cohort prevent prospective certification.",
    }


def dated_audit(value, cutoff):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("last_date", "training_max_date") and item:
                assert str(item)[:10] < cutoff, (key, item, cutoff)
            if key in ("cutoff_exclusive", "history_cutoff_exclusive") and item:
                assert str(item)[:10] == cutoff, (key, item, cutoff)
            dated_audit(item, cutoff)
    elif isinstance(value, list):
        for item in value:
            dated_audit(item, cutoff)


def main():
    assert not DEST.exists()
    manifest = load(TEMP/"completed_manifest.json")
    plan = load(TEMP/"plan.json")
    for key in ("code_hashes", "source_hashes"):
        assert all(sha(ROOT/p) == h for p, h in manifest[key].items()), key
    assert all(sha(TEMP/p) == h for p, h in manifest["output_hashes"].items())
    inputs = load(TEMP/"audited_inputs.json.gz")
    jobs = {j["record"]["match_id"]: {
        "record": j["record"], "market_gate": assess_full_real_market(j["after"])
    } for j in inputs["jobs"]}
    del inputs
    assert sha(TEMP/"audited_inputs.json.gz") == manifest["input_sha256"]
    cohorts = {}
    arbitration_reasons = defaultdict(Counter)
    arbitration_sources = defaultdict(Counter)
    arbitration_details = {}
    for arm in plan["arms"]:
        rows = []
        for league in LEAGUES:
            data = load(TEMP/arm/f"latest_{league}.json.gz")
            assert not data["failures"] and all(data["checks"].values())
            assert data["source_hashes"] == manifest["source_hashes"]
            rows.extend(data["matches"])
        assert len(rows) == len(jobs) == len({r["record"]["match_id"] for r in rows}) == 393
        for row in rows:
            record = row["record"]
            job = jobs[record["match_id"]]
            assert record == job["record"]
            a = row["arms"]["after"]
            formal, core, ctx = a["formal"], a["core"], a["context_audit"]
            assert a["cli_command"] == "predict-match"
            assert not formal["persisted"]["enabled"]
            assert formal["market_quality_gate"] == job["market_gate"]
            for form in (ctx.get("ewma_form") or {}).values():
                assert all(r["date"] < record["date"] for r in form.get("recent_matches") or [])
            for key in ("conditional_outcome", "attack_defense_evidence", "historical_ratings"):
                dated_audit(ctx.get(key), record["date"])
            if not record["after_gate"]["passed"]:
                # The formal gate suppresses output after internal diagnostics.
                # Audit the published contract, not the presence of shadow state.
                assert formal["prediction"] == "数据不完整"
                assert not formal["final_probabilities"] and not formal["top_scores"]
                assert formal["blocked_reason"].startswith("missing_full_real_market:")
                assert not formal["persisted"]["archived"]
                assert not formal["persisted"]["memory_updated"]
                continue
            assert formal["prediction"] == core["main_prediction"]
            assert formal["final_probabilities"] == core["final_probabilities"]
            ledger = AdjustmentLedger.from_snapshot(ctx["adjustment_ledger"])
            assert ledger.migration_used <= ledger.migration_budget + 3e-6
            assert ctx["adjustment_ledger"]["flip_count"] <= 1
            if arm.startswith("without_model_"):
                name = arm.removeprefix("without_model_")
                assert name not in ctx["fusion_component_audit"]["active_components"]
            if arm.startswith("without_source_"):
                name = arm.removeprefix("without_source_")
                assert not any(e["accepted"] and e["source_group"] == name
                               for e in ctx["adjustment_ledger"]["entries"])
            if arm == "unified_candidates":
                audit = ctx["candidate_arbitration"]
                if audit["locked"]:
                    assert not audit["commitment"]
                assert len({c["source_group"] for c in audit["candidates"]}) == audit["candidate_count"]
                arbitration_reasons[record["league"]].update(
                    c["reason"] for c in audit["candidates"])
                arbitration_sources[record["league"]].update(
                    c["source_group"] for c in audit["candidates"])
                arbitration_details[record["match_id"]] = audit
        assert len(qualified(rows)) == 392
        cohorts[arm] = compact(rows)
    baseline = cohorts["baseline"]
    del rows, data
    prior = []
    for league in LEAGUES:
        prior.extend(compact(load(
            ROOT.parent/"draw_recall_repair_2026-10-29/final_cli"/f"latest_{league}.json.gz")["matches"]))
    assert not changes(prior, baseline), "baseline direction drift"
    metrics = {}
    all_changes = {}
    for arm, rows in cohorts.items():
        all_changes[arm] = changes(baseline, rows)
        metrics[arm] = {
            "overall": measure(rows),
            "by_league": {l: measure([r for r in rows if r["record"]["league"] == l]) for l in LEAGUES},
            "by_month": {m: measure([r for r in rows if r["record"]["date"].startswith(m)])
                         for m in sorted({r["record"]["date"][:7] for r in rows})},
            "changes": {
                "n": len(all_changes[arm]),
                "new_correct": sum(r["correct_after"] and not r["correct_before"] for r in all_changes[arm]),
                "lost_correct": sum(r["correct_before"] and not r["correct_after"] for r in all_changes[arm]),
                "new_draw_hits": sum(r["after"] == "平局" and r["correct_after"] for r in all_changes[arm]),
                "lost_draw_hits": sum(r["before"] == "平局" and r["correct_before"] for r in all_changes[arm]),
                "new_draw_false_positives": sum(r["after"] == "平局" and not r["correct_after"] for r in all_changes[arm]),
            },
            "date_cluster_intervals": daily_interval(baseline, rows),
        }
    DEST.mkdir()
    support = DEST/"support"
    support.mkdir()
    for arm in plan["arms"]:
        target = support/arm
        target.mkdir()
        for league in LEAGUES:
            shutil.copyfile(TEMP/arm/f"latest_{league}.json.gz", target/f"latest_{league}.json.gz")
    for filename in ("completed_manifest.json", "plan.json", "audited_inputs.json.gz"):
        shutil.copyfile(TEMP/filename, support/filename)
    if (TEMP/"recovery.json").exists():
        recovery_dir = support/"recovery"
        recovery_dir.mkdir()
        for name in ("recovery.json", "progress_before_recovery.json"):
            shutil.copyfile(TEMP/name, recovery_dir/name)
        for source in (
            Path("/tmp/run_draw_optimization_20261029.py"),
            Path("/tmp/resume_draw_optimization_20261029.py"),
            Path("/tmp/audit_finished_draw_cohorts_20261029.py"),
            Path("/tmp/summarize_draw_optimization_20261029.py"),
        ):
            shutil.copyfile(source, recovery_dir/source.name)
        for key in load(TEMP/"recovery.json")["resumed_cohorts"]:
            arm, league = key.split("/")
            for suffix in (".log", ".resumed.log"):
                shutil.copyfile(TEMP/arm/(league+suffix),
                                recovery_dir/(arm+"__"+league+suffix))
    shutil.copyfile(TEMP/"baseline_attribution.json", support/"baseline_attribution.json")
    shutil.copyfile(TEMP/"component_probability_metrics.json", support/"component_probability_metrics.json")
    shutil.copyfile(TEMP/"candidate_stage_metrics.json", support/"candidate_stage_metrics.json")
    tests = support/"tests"
    tests.mkdir()
    test_sources = {
        "candidate_arbitration_test.py": Path("/tmp/test_candidate_arbitration_20261029.py"),
        "targeted_final_report.json": Path("/var/folders/5c/z8kst8lj3bd22nhm6793dcqr0000gn/T/tmp.09lsapmEnG/final_report.json"),
        "targeted_methods.json": Path("/var/folders/5c/z8kst8lj3bd22nhm6793dcqr0000gn/T/tmp.09lsapmEnG/results/domain#candidate_arbitration.json"),
        "full_unittest.log": Path("/tmp/draw_optimization_unittest_20261029.log"),
        "concurrency_rerun.log": Path("/tmp/draw_optimization_concurrency_rerun_20261029.log"),
        "minimal_spawn_contract.py": Path("/tmp/check_archive_concurrency_20261029.py"),
        "minimal_spawn_contract.json": Path("/tmp/archive_concurrency_evidence_20261029.json"),
    }
    for name, source in test_sources.items():
        shutil.copyfile(source, tests/name)
    (DEST/"metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2))
    (DEST/"candidate_diagnostics.json").write_text(json.dumps({
        "reasons_by_league": arbitration_reasons,
        "sources_by_league": arbitration_sources,
        "decisions": arbitration_details,
    }, ensure_ascii=False, indent=2))
    with gzip.open(DEST/"decision_changes.json.gz", "wt") as stream:
        json.dump(all_changes, stream, ensure_ascii=False)
    audit = {
        "passed": True, "arms": len(cohorts), "executed_matches": len(cohorts)*393,
        "qualified_per_arm": 392, "blocked_per_arm": 1,
        "actual_draws": measure(baseline)["actual_draws"],
        "input_sha256": manifest["input_sha256"],
        "checks": ["same_raw_same_identity_all_arms", "code_and_sources_unchanged",
                   "formal_cli_executed_no_writeback", "model_or_source_actually_excluded",
                   "market_quality_rechecked", "strict_prior_date_history",
                   "ledger_restore_budget_dedup_single_flip", "locked_candidates_not_committed"],
        "production_promotion": False,
        "excluded_inactive": {"ensemble": "retired_default", "serie_a_logistic_regression": "already_retired",
                              "top1_confidence_calibration": "71 stages, zero accepted baseline adjustments"},
        "evaluation_mode": "postmatch_refetch_research",
    }
    (DEST/"audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2))
    def line(arm, m):
        return (f"| {arm} | {m['hits']}/{m['n']} | {m['draw_hits']}/{m['actual_draws']} | "
                f"{m['draw_picks']} | {m['draw_false_positives']} | {m['draw_recall'] or 0:.2%} |")
    report = [
        "# 平局模型消融与统一候选仲裁验证",
        "",
        "本轮执行相同393场输入的完整预测链对照；每组392场三盘合格、1场阻断。"
        "盘口为赛后重抓，只能用于机制研究，不能用于生产训练或宣称赛前实战提升。",
        "",
        f"**统一仲裁的平局召回："
        f"{metrics['baseline']['overall']['draw_recall']:.2%} → "
        f"{metrics['unified_candidates']['overall']['draw_recall']:.2%}。**"
        "仲裁能力已实现，但本批结果不支持晋升；以下同时列出误报、总体命中及概率误差，"
        "消融结果用于识别联赛内值得进一步检验的分量。",
        "",
        "## 概率与风险",
        "",
        "| 实验 | 总命中 | 平局命中 | 选平 | 平局误报 | 平局召回 |",
        "|---|---:|---:|---:|---:|---:|",
        line("baseline", metrics["baseline"]["overall"]),
        line("unified_candidates", metrics["unified_candidates"]["overall"]),
        "",
        "## 完整链模型消融",
        "",
        "每个组件在每次融合前真实停用，剩余权重归一化；全部下游规则重算。"
        "意甲的逻辑回归此前已停用，该格是无效干预校验。",
        "",
        "| 实验 | 总命中 | 平局命中 | 选平 | 平局误报 | 平局召回 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    report.extend(line(a, m["overall"]) for a, m in metrics.items() if a.startswith("without_model_"))
    report.extend(["", "## 后验来源消融", "",
        "同一来源跨阶段整体停用。共享盘口派生信号没有被计作独立投票。"
        "Top1置信校准在本批71次调用中实际应用0次，不作为活跃调权来源。",
        "", "| 实验 | 总命中 | 平局命中 | 选平 | 平局误报 | 平局召回 |",
        "|---|---:|---:|---:|---:|---:|"])
    report.extend(line(a, m["overall"]) for a, m in metrics.items() if a.startswith("without_source_"))
    report.extend(["", "## 联赛独立结果", "",
        "| 联赛/方案 | 总命中 | 平局命中 | 选平 | 平局误报 | 平局召回 |",
        "|---|---:|---:|---:|---:|---:|"])
    for l in LEAGUES:
        for arm in ("baseline", "unified_candidates"):
            report.append(line(l+"/"+arm, metrics[arm]["by_league"][l]))
    report.extend(["", "## 概率误差与误改", "",
        "| 方案 | NLL | Brier | 新增正确 | 损失正确 | 净变化 |",
        "|---|---:|---:|---:|---:|---:|"])
    for arm, m in metrics.items():
        c, o = m["changes"], m["overall"]
        report.append(f"| {arm} | {o['nll']:.6f} | {o['brier']:.6f} | "
                      f"{c['new_correct']} | {c['lost_correct']} | "
                      f"{c['new_correct']-c['lost_correct']:+d} |")
    report.extend(["", "## 仲裁实现及适用边界", "",
        "先收集所有被授权的翻边候选，同方向概率调整仍遵守现有账本；候选按来源去重。"
        "最终对预算投影后的候选比较，已满足现有联赛门槛的最终平局规则优先，"
        "其余候选只有方向优势强于当前保留方向才参与提交。最后通过原始账本提交一次。"
        "这改变的是提交时点与候选优先级，没有清空flip_target，也没有关闭预算、锁或去重。",
        "",
        "优先级和候选优势是预先固定的研究政策，没有用本批赛果拟合阈值。"
        "但原有规则和本轮方案都曾接触同一批历史样本，多重消融结果不可充当独立认证。"
        "所有新增能力仅在replay-latest-accuracy研究命令显式开启；正式predict-match沿用原账本。",
        "",
        "## 日期切片与统计不确定性", "",
        "完整联赛×实验、月份切片、配对日期块bootstrap区间见[metrics.json](metrics.json)。"
        "同日比赛整体重采样；区间为探索性描述，未校正多重选择。没有从20组最优结果中自动选择生产配置。",
    ])
    report.extend(["", "## 平局候选的拒绝机制", "",
        "按来源去重后的候选计数；同场可能有多个来源，不能把候选数当作比赛数。",
        "", "| 联赛 | 平局候选 | 优势比较拒绝 | 其中真实平局 | 来源重复拒绝 | 获准候选 |",
        "|---|---:|---:|---:|---:|---:|"])
    for league in LEAGUES:
        reasons, true_reasons = Counter(), Counter()
        for row in baseline:
            if row["record"]["league"] != league or not row["record"]["after_gate"]["passed"]:
                continue
            decision = arbitration_details[row["record"]["match_id"]]
            for candidate in decision["candidates"]:
                if candidate["target"] == "draw":
                    reasons[candidate["reason"]] += 1
                    true_reasons[candidate["reason"]] += int(y(row) == 1)
        report.append(f"| {league} | {sum(reasons.values())} | "
                      f"{reasons['weaker_than_retained_direction']} | "
                      f"{true_reasons['weaker_than_retained_direction']} | "
                      f"{reasons['duplicate_source']} | {reasons['eligible']} |")
    report.extend(["", "## 每个分量的联赛独立影响", "",
        "以下均为干预减去同联赛基准。净命中为正表示停用后少错，不能解释为独立赛前收益；"
        "NLL差为负表示概率误差降低。意甲已停用逻辑回归的零变化是执行校验。",
        "",
        "| 联赛 | 实验 | 净命中 | 平局命中差 | 平局误报差 | NLL差 | Brier差 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])
    for l in LEAGUES:
        b = metrics["baseline"]["by_league"][l]
        for arm, result in metrics.items():
            if arm == "baseline":
                continue
            a = result["by_league"][l]
            report.append(f"| {l} | {arm} | {a['hits']-b['hits']:+d} | "
                          f"{a['draw_hits']-b['draw_hits']:+d} | "
                          f"{a['draw_false_positives']-b['draw_false_positives']:+d} | "
                          f"{a['nll']-b['nll']:+.6f} | {a['brier']-b['brier']:+.6f} |")
    impacts = {}
    report.extend(["", "## 消融定位：值得保留与优先复查的分量", "",
        "每个单元格列出该类干预中净命中最大或最小的全部并列项。"
        "停用后净增表示当前链内可能有拖累；停用后净减表示该分量在当前链内有贡献。"
        "它们不是独立贡献相加，不代表同时停用可叠加收益。零变化不列作有贡献或拖累。",
        "",
        "| 联赛 | 类别 | 停用后净增最多（优先复查） | 停用后净减最多（保留价值） |",
        "|---|---|---|---|",
    ])
    for l in LEAGUES:
        impacts[l] = {}
        b = metrics["baseline"]["by_league"][l]
        for kind, prefix in (("model", "without_model_"), ("source", "without_source_")):
            records = []
            for arm, result in metrics.items():
                if not arm.startswith(prefix):
                    continue
                a = result["by_league"][l]
                rows = [r for r in all_changes[arm] if r["league"] == l]
                monthly = {}
                for month in sorted({r["record"]["date"][:7] for r in cohorts[arm]}):
                    current = measure([r for r in cohorts[arm]
                                       if r["record"]["league"] == l
                                       and r["record"]["date"].startswith(month)])
                    original = measure([r for r in baseline
                                        if r["record"]["league"] == l
                                        and r["record"]["date"].startswith(month)])
                    monthly[month] = {
                        "n": current["n"], "net_hits": current["hits"]-original["hits"],
                        "draw_hits_delta": current["draw_hits"]-original["draw_hits"],
                    }
                records.append({
                    "arm": arm, "component": arm.removeprefix(prefix),
                    "net_hits": a["hits"]-b["hits"],
                    "draw_hits_delta": a["draw_hits"]-b["draw_hits"],
                    "draw_false_positives_delta": a["draw_false_positives"]-b["draw_false_positives"],
                    "nll_delta": a["nll"]-b["nll"], "brier_delta": a["brier"]-b["brier"],
                    "changed": len(rows),
                    "rescued": sum(r["correct_after"] and not r["correct_before"] for r in rows),
                    "harmed": sum(r["correct_before"] and not r["correct_after"] for r in rows),
                    "monthly": monthly,
                })
            impacts[l][kind] = sorted(records, key=lambda r: (-r["net_hits"], r["nll_delta"]))
            hi, lo = max(r["net_hits"] for r in records), min(r["net_hits"] for r in records)
            def describe(value, positive):
                selected = [r for r in records if r["net_hits"] == value
                            and (value > 0 if positive else value < 0)]
                return "；".join(
                    f"{r['component']} {value:+d}场，平局{r['draw_hits_delta']:+d}，"
                    f"误报{r['draw_false_positives_delta']:+d}，NLL{r['nll_delta']:+.4f}"
                    for r in selected) or "无净变化证据"
            report.append(f"| {l} | {kind} | {describe(hi, True)} | {describe(lo, False)} |")
    (DEST/"league_component_impacts.json").write_text(
        json.dumps(impacts, ensure_ascii=False, indent=2))
    report.extend(["",
        "[分量影响明细](league_component_impacts.json)列出每次停用的救回、误改、"
        "平局与概率代价，以及8/9/10月分段。应复查跨月份方向是否一致，"
        "不能直接把本批最高净增项变成生产配置。"])
    report.extend(["", "## 平局收益是否伴随总体代价", "",
        "以下仅列平局命中增加的联赛内干预，完整呈现总命中和概率代价。"
        "命中增加但总体变差的干预，不能按召回指标单独推荐。",
        "", "| 联赛 | 干预 | 平局命中差 | 总命中差 | 平局误报差 | NLL差 | 月份净命中 |",
        "|---|---|---:|---:|---:|---:|---|"])
    draw_improvements = 0
    for l, kinds in impacts.items():
        for records in kinds.values():
            for item in records:
                if item["draw_hits_delta"] <= 0:
                    continue
                draw_improvements += 1
                months = "；".join(f"{m}: {v['net_hits']:+d}"
                                  for m, v in item["monthly"].items())
                report.append(f"| {l} | {item['arm']} | {item['draw_hits_delta']:+d} | "
                              f"{item['net_hits']:+d} | {item['draw_false_positives_delta']:+d} | "
                              f"{item['nll_delta']:+.6f} | {months} |")
    if not draw_improvements:
        report.append("| 五大联赛 | 本批模型/来源单项停用均未增加平局命中 | 0 | — | — | — | — |")
    attribution = load(TEMP/"baseline_attribution.json")
    report.extend(["", "## 基础融合的平局压缩", "",
        "全量均值只描述概率压缩，不能单凭均值认定组件无效。"
        "是否拖累最终结论仍以完整链消融和误改比较判断。",
        "", "| 联赛 | 模型融合平均平局概率 | Elo | Glicko | 最终平均平局概率 |",
        "|---|---:|---:|---:|---:|"])
    for l in LEAGUES:
        p = attribution[l]["mean_draw_probability"]
        report.append(f"| {l} | {p['model_only']:.2%} | {p['elo']:.2%} | "
                      f"{p['glicko']:.2%} | {p['formal_final']:.2%} |")
    report.extend(["", "[基础概率与账本归因](support/baseline_attribution.json)"
        "同时列出全部活跃组件均值、真实平局子集均值、首个改判来源及被拒绝的平局请求。"
        "同一比赛多个阶段可能重复请求，次数不能当作独立比赛数。"])
    component_metrics = load(TEMP/"component_probability_metrics.json")["by_league"]
    report.extend(["", "## 平局排序与首选方向分开核验", "",
        "AUC衡量真实平局是否比非平局得到更高分数，0.5接近无排序区分。"
        "基础融合在全部392场都未把平局排到概率第一；后验链在部分联赛增加选平，"
        "但可能同时损坏排序。以下描述当前批次，不能单独替代完整链消融。",
        "", "| 联赛 | 基础融合平局AUC | 最终平局AUC | 基础融合NLL | 最终NLL |",
        "|---|---:|---:|---:|---:|"])
    for l in LEAGUES:
        c = component_metrics[l]
        report.append(f"| {l} | {c['model_only']['draw_auc']:.4f} | "
                      f"{c['formal_final']['draw_auc']:.4f} | "
                      f"{c['model_only']['nll']:.6f} | {c['formal_final']['nll']:.6f} |")
    report.extend(["",
        "[各组件概率明细](support/component_probability_metrics.json)包含全部活跃组件的"
        "AUC、NLL、Brier与平局概率分箱。原生expert概率有约1e-6的舍入和误差，"
        "此处诊断先归一化并记录最大偏差；正式CLI概率及最终命中统计保持原值。"])
    b, a = metrics["baseline"]["overall"], metrics["unified_candidates"]["overall"]
    report.extend(["", "## 结果判断", "",
        f"统一仲裁总命中变化{a['hits']-b['hits']:+d}场，"
        f"平局命中变化{a['draw_hits']-b['draw_hits']:+d}场，"
        f"平局误报变化{a['draw_false_positives']-b['draw_false_positives']:+d}场；"
        f"NLL变化{a['nll']-b['nll']:+.6f}，Brier变化{a['brier']-b['brier']:+.6f}。",
        "候选提交延迟会改变后续规则输入；只保留较强概率优势的政策可能过滤真实平局。"
        "因此工程上解决候选提交冲突不等于统计上提升平局召回。",
        "逐场证据已确认丢失的两场正确平局均有review_learning平局候选："
        "利兹联vs布伦特福德1-1、柏林联合vs法兰克福3-3。"
        "它们没有被经验锁或second_flip直接拒绝，预算投影也能形成平局首选；"
        "候选投影后的方向优势分别为0.02305与0.00120，"
        "均被固定仲裁政策标为weaker_than_retained_direction而未提交。"
        "这定位了此次退化的具体机制，不能据此按两场已知赛果调整阈值。",
        "本轮保持研究入口，未晋升任何生产模型或仲裁策略。"
        "不能按已知少数平局放开限制后再以同批重跑充当样本外提升。"
        "消融的正负影响应按联赛形成预先固定的候选，再接受新增认证赛前样本检验。",
        "[候选诊断](candidate_diagnostics.json)包含各联赛拦截原因、候选来源与每场预算投影。",
        "", "## 逐场变化", "",
        "| 日期 | 联赛 | 比赛 | 赛果 | 原方向 | 仲裁方向 | 原正确 | 新正确 |",
        "|---|---|---|---|---|---|---|---|"])
    for r in all_changes["unified_candidates"]:
        report.append(f"| {r['date']} | {r['league']} | {r['home']} vs {r['away']} | "
                      f"{r['actual']} | {r['before']} | {r['after']} | "
                      f"{r['correct_before']} | {r['correct_after']} |")
    report.extend(["", "## 审计与来源", "",
        "[独立审计](audit.json)验证输入、身份、三盘、日期、实际停用、账本恢复及输出一致性。"
        "[逐场变化](decision_changes.json.gz)包含全部实验的改判、概率与赛果。",
        "[执行计划与代码指纹](support/plan.json)、[完整执行指纹](support/completed_manifest.json)、"
        "[不可变输入](support/audited_inputs.json.gz)及support各实验的逐场正式CLI输出构成可复核证据。",
        "",
        "全部数值来源于同一内部历史数据集与直接CLI实验，并非三个独立数据来源。"
        "原始雷恩vs巴黎的大小球/主客映射问题继续阻断；没有补用另一ID盘口。",
    ])
    if (TEMP/"recovery.json").exists():
        report.extend(["", "## 运行中断及恢复", "",
            "原实验与报告监听在15:18被任务平台记为process_lost；进程存在性检查确认原进程已退出，"
            "未取得平台中断的进一步根因。保留已完成且审计通过的94个联赛输出，"
            "仅续跑6个尚无完整输出的实验；并行度由5降为3。恢复前后核验原94个文件SHA256，"
            "以及原代码、数据和输入指纹，均无漂移。恢复没有改变研究政策或样本。",
            "[恢复清单](support/recovery/recovery.json)与support/recovery内的原中断日志、"
            "续跑日志及执行脚本记录本次恢复。"])
    report.extend(["", "## 测试验证与未通过项", "",
        "新增仲裁8项临时合同测试及21项既有专项通过。"
        "全量unittest运行1346项：1344通过、1跳过、1错误。"
        "错误为既有双进程归档测试的10秒barrier超时；单独原样复跑仍超时，"
        "因此不能将全量测试标记为全部通过。",
        "测得该测试worker模块仅导入即耗时约8.02秒；保留相同spawn、10秒barrier和"
        "归档合并断言、移除无关推理导入的独立合同在4.08秒内通过，两份预测均保留。"
        "这支持启动耗时是超时的重要因素，未证明原测试已修复。"
        "为保持本轮执行代码指纹一致，没有在计算过程中改写既有测试或模型代码。",
        "[全量测试日志](support/tests/full_unittest.log)、"
        "[原测试单独复跑](support/tests/concurrency_rerun.log)、"
        "[最小spawn合同证据](support/tests/minimal_spawn_contract.json)及"
        "[仲裁测试记录](support/tests/targeted_methods.json)已归档。",
    ])
    (DEST/"report.md").write_text("\n".join(report), encoding="utf-8")
    print(json.dumps({"audit": audit, "baseline": metrics["baseline"],
                      "unified": metrics["unified_candidates"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
