"""第135轮完整概率风险报告，匹配六候选对照与最终散列复读。"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research.research_latent_gain_gate import SPECS


def execute():
    w = ROOT.parent
    folder = w/"change_direction_round135_2026-10-31"
    pipeline_path = w/"change_direction_round135_pipeline_2026-11-01.json"
    assert load(pipeline_path)["status"] == "PASS"
    verification_path = w/"change_direction_round135_verification_2026-10-31.json"
    verification = load(verification_path)
    assert verification["status"] == "PASS" and verification["full_target_denominator"] == 258
    assert verification["choices"] == 1548 and verification["all_fold_target_pollution_checks"] == 528
    oof_path = w/"change_direction_round135_oof_verification_2026-11-01.json"
    oof = load(oof_path)
    assert oof["status"] == "PASS" and oof["priced_oof_denominator"] == 1433
    assert oof["reused_verified_target_fits"] == 774
    assert oof["independent_local_checks"] == 3*oof["eligible_rows"]
    assert oof["independent_bfgs_fits"] == oof["new_local_fits"]
    metric_path = w/"change_direction_round135_metrics_2026-10-31.json"
    risk_path = w/"change_direction_round135_day_risk_audit_2026-10-31.json"
    metric, risk_receipt = load(metric_path), load(risk_path)
    assert metric["status"] == "PASS" and metric["independent_probability_metric_groups"] == 936
    assert risk_receipt["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    risk = risk_receipt["rounds"]["135"]
    assert risk["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    rows, summary = load(folder/"predictions.json"), load(folder/"summary.json")["overall"]
    parent = {q["id"]: q for q in load(w/"change_direction_round134_2026-10-31/predictions.json")}
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(summary) == 117
    for q in rows:
        assert all(q["arms"][n] == p for n, p in parent[q["id"]]["arms"].items())
    for n, v in summary.items():
        assert metrics(rows, n) == v
    hashes = dict(load(folder/"source_hashes.json"))
    for result in (metric, risk_receipt):
        hashes.update(result["source_hashes"])
    paths = [pipeline_path, verification_path, oof_path, metric_path, risk_path, Path(__file__).resolve()]
    paths += [folder/(n+".json") for n in ("predictions", "summary", "folds", "source_hashes", "policy")]
    hashes.update({str(p): digest(p) for p in paths})
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    best = max(SPECS, key=lambda n: summary[n]["hits"])
    historical = max(v["hits"] for n, v in summary.items() if n not in SPECS)
    text = ["# 第135轮：全历史潜变量OOF与条件收益门控", "",
        f"完整258场、88联赛日折、六项门控与111项父对照全部核验；历史最高{historical}/258。"
        f"新增最高{summary[best]['hits']}/258（{summary[best]['accuracy']:.4f}%），需168命中才超过65%。",
        f"全1433场历史保留：可用{oof['eligible_rows']}，冷启动{oof['cold_rows']}；"
        f"新增局部拟合{oof['new_local_fits']}，评估队列774份拟合与概率精确复用第132轮。"
        "新历史逐日拟合及独立BFGS验收，无目标结果字段进入预测。",
        "共同资格六候选与九候选训练ID相同；旧六原资格须精确恢复第96轮。"
        "旧非队列历史基准为市场而非第94轮，条件收益迁移假设仍未独立证实。", "",
        "| 固定方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | 对94新增/丢失 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for n, v in summary.items():
        r = risk["overall"]["all"][n]
        text.append(f"| {n} | {v['hits']} | {v['accuracy']:.4f} | {v['nll']:.6f} | "
            f"{v['brier']:.6f} | {r['ece10_descriptive']:.6f} | {r['gain_vs_round94']}/{r['loss_vs_round94']} |")
    text += ["", "| 联赛 | 方案 | 样本 | 命中 |", "|---|---|---:|---:|"]
    for league in sorted({q["league"] for q in rows}):
        for n in SPECS:
            v = metrics([q for q in rows if q["league"] == league], n)
            text.append(f"| {league} | {n} | {v['samples']} | {v['hits']} |")
    top = lambda p: max(range(3), key=lambda k: p[k])
    paired = {}
    text += ["", "| 九候选对匹配六候选 | 新增 | 丢失 | 净命中 |", "|---|---:|---:|---:|"]
    folds = load(folder/"folds.json")
    for ridge in (.3, 3.):
        n, c = f"gain_expanded9_ridge{ridge}", f"gain_matched6_ridge{ridge}"
        for f in folds:
            assert f["schemes"][n]["training_ids"] == f["schemes"][c]["training_ids"]
        gain = [q["id"] for q in rows if top(q["arms"][n]) == q["label"] and top(q["arms"][c]) != q["label"]]
        loss = [q["id"] for q in rows if top(q["arms"][n]) != q["label"] and top(q["arms"][c]) == q["label"]]
        assert len(gain)-len(loss) == summary[n]["hits"]-summary[c]["hits"]
        paired[n] = {"control": c, "gain_ids": gain, "loss_ids": loss}
        text.append(f"| {n} | {len(gain)} | {len(loss)} | {len(gain)-len(loss):+d} |")
    interval = risk["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    text += ["", f"新增最高固定顺序方案{best}，混淆矩阵{summary[best]['confusion_actual_rows']}。"
        f"整日bootstrap95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%；不校正多轮搜索。",
        f"全历史独立投影最大差{oof['max_geometry_error']:.3e}，独立概率最大差{oof['max_probability_error']:.3e}。"
        f"旧96恢复差{verification['legacy96_probability_error']:.3e}。",
        "每项方案的联赛分母完整披露；不拼接事后联赛赢家。已反复查看历史队列，"
        "没有未碰过的留出集；历史研究不等于线上赛前冻结验收，不自动启用生产。", ""]
    path = w/"change_direction_round135_method_2026-11-01.md"
    assert not path.exists()
    path.write_text("\n".join(text))
    assert path.read_text() == "\n".join(text)
    research = w/"change_direction_research_2026-10-31.md"
    original = research.read_text()
    marker = "<!-- trend-round135:start -->"
    assert marker not in original
    block = marker+"\n"+"\n".join(text)+"\n<!-- trend-round135:end -->"
    research.write_text(original.rstrip()+"\n\n"+block+"\n")
    assert block in research.read_text()
    hashes[str(path)] = digest(path)
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    final = w/"change_direction_round135_final_audit_2026-11-01.json"
    assert not final.exists()
    save(final, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "report_rows": 117, "candidate_best_hits": summary[best]["hits"],
        "historical_best_hits": historical, "goal_required_hits": 168,
        "goal_achieved": max(historical, summary[best]["hits"]) >= 168,
        "sources_rechecked": len(hashes), "source_hashes": hashes,
        "paired_matched_control": paired, "untouched_holdout": False, "production_activation": False})
    print("FINAL135_PASS", summary[best]["hits"], len(hashes), flush=True)


if __name__ == "__main__":
    execute()
