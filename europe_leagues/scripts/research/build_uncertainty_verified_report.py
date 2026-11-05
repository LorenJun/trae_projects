"""第134轮111项完整报告及最终来源复读；无新模型训练声明。"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics
from scripts.research_change_causal_latent_uncertainty import PARENTS


def execute(workspace):
    directory = workspace/"change_direction_round134_2026-10-31"
    pipeline_path = workspace/"change_direction_round134_pipeline_2026-11-01.json"
    assert load(pipeline_path)["status"] == "PASS" and load(pipeline_path)["stage"] == "complete"
    verification_path = workspace/"change_direction_round134_verification_2026-10-31.json"
    verification = load(verification_path)
    assert verification["status"] == "PASS" and verification["full_target_denominator"] == 258
    assert verification["new_model_refits"] == 0 and verification["reused_verified_parent_fits"] == 774
    for key in ("independent_full_information_inverses", "independent_legendre_integrals",
                "target_extra_field_pollution_checks", "independent_parent_hessian_reconstructions"):
        assert verification[key] == 774
    assert verification["independent_parent_projection_reconstructions"] == 264
    metric_path = workspace/"change_direction_round134_metrics_2026-10-31.json"
    metric = load(metric_path)
    assert metric["status"] == "PASS" and metric["independent_probability_metric_groups"] == 888
    risk_path = workspace/"change_direction_round134_day_risk_audit_2026-10-31.json"
    risk_receipt = load(risk_path)
    assert risk_receipt["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    risk = risk_receipt["rounds"]["134"]
    assert risk["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
    rows, summary = load(directory/"predictions.json"), load(directory/"summary.json")["overall"]
    original = {q["id"]: q for q in load(workspace/"change_direction_round133_2026-10-31/predictions.json")}
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(summary) == 111
    assert len(load(directory/"posterior_records.json")) == 774
    for row in rows:
        for name, p in original[row["id"]]["arms"].items():
            assert row["arms"][name] == p
    for name, measured in summary.items():
        assert metrics(rows, name) == measured
    arms = [n+s for n in PARENTS for s in ("", "_market25", "_round94_25")]
    best = max(arms, key=lambda n: summary[n]["hits"])
    historical = max(v["hits"] for n, v in summary.items() if n not in arms)
    records = load(directory/"posterior_records.json")
    error = verification["independent_probability_error"]
    margin = min(sorted(row["arms"][name])[-1]-sorted(row["arms"][name])[-2]
                 for row in rows for name in arms)
    assert margin == verification["minimum_new_arm_top1_margin"] and margin > 2*error
    hashes = dict(load(directory/"source_hashes.json"))
    for obj in (metric, risk_receipt):
        hashes.update(obj["source_hashes"])
    extra = [verification_path, metric_path, risk_path, pipeline_path, Path(__file__).resolve()]
    extra += [directory/(n+".json") for n in
              ("features", "folds", "policy", "predictions", "posterior_records", "summary", "source_hashes")]
    hashes.update({str(p): digest(p) for p in extra})
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    text = ["# 第134轮：局部系数不确定性的固定概率积分", "",
        "完整258场后处理与独立复算已通过；复用第132轮774份已核验逐日拟合，新模型训练次数为0。"
        "保留第133轮全部102项对照，共111项完整比较。"
        "目标日前同联赛历史、真实三盘、71维特征、rank2/2/4、核质量0.10保持父轮证据。",
        "完整H⁻¹/n_eff取前2×2边缘协方差，128×128标准正态Hermite积分为固定输出；"
        "256阶复算和160×160独立Legendre验收，不据目标结果择优。"
        "每个积分点先对三类截距应用0.6*tanh和目标欧赔softmax，再平均概率。",
        "这是有效样本温度Laplace近似，不是精确贝叶斯后验或置信区间。"
        "零协方差精确恢复点估计；不能用海森矩阵前2×2的逆替代完整逆的边缘子块。", "",
        "| 固定方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 |",
        "|---|---:|---:|---:|---:|---:|"]
    for name, v in summary.items():
        ece = risk["overall"]["all"][name]["ece10_descriptive"]
        text.append(f"| {name} | {v['hits']} | {v['accuracy']:.4f} | {v['nll']:.6f} | {v['brier']:.6f} | {ece:.6f} |")
    text += ["", "| 新方案 | 父点估计命中 | 新命中 | 相对父新增/丢失 | 相对94新增/丢失 |",
             "|---|---:|---:|---:|---:|"]
    paired = {}
    top = lambda p: max(range(3), key=lambda k: p[k])
    for name in arms:
        base_name = next(n for n in PARENTS if name == n or name in (n+"_market25", n+"_round94_25"))
        suffix = name[len(base_name):]
        parent = "round132_"+PARENTS[base_name]+suffix
        gain = [q["id"] for q in rows if top(q["arms"][name]) == q["label"]
                and top(q["arms"][parent]) != q["label"]]
        loss = [q["id"] for q in rows if top(q["arms"][name]) != q["label"]
                and top(q["arms"][parent]) == q["label"]]
        assert summary[name]["hits"]-summary[parent]["hits"] == len(gain)-len(loss)
        paired[name] = {"parent": parent, "gain_ids": gain, "loss_ids": loss}
        r = risk["overall"]["all"][name]
        text.append(f"| {name} | {summary[parent]['hits']} | {summary[name]['hits']} | "
                    f"{len(gain)}/{len(loss)} | {r['gain_vs_round94']}/{r['loss_vs_round94']} |")
    r = risk["overall"]["all"][best]
    interval = risk["whole_day_bootstrap_descriptive"][best]["accuracy_percentile95_percent"]
    text += ["", f"按固定报告顺序最高新增{best}：{summary[best]['hits']}/258（{summary[best]['accuracy']:.4f}%）；"
        f"相对第94轮净{r['net_vs_round94']:+d}场。混淆矩阵{summary[best]['confusion_actual_rows']}。",
        f"31北京日、10000次整日bootstrap准确率95%描述区间{interval[0]:.4f}%至{interval[1]:.4f}%。",
        f"264份独立几何、774份海森重建及完整逆、774次独立Legendre积分与774项入口额外结果字段污染检查通过。"
        f"最大独立概率差{error:.3e}，最小新增Top1优势{margin:.3e}。",
        f"目标截距标准差最大{max(q['max_intercept_standard_deviation'] for q in records):.6f}。",
        f"新增最高{summary[best]['hits']}/258，既有对照最高{historical}/258；"
        f"至少168命中才超过65%，尚差{max(0,168-max(historical,summary[best]['hits']))}场。",
        "历史队列已经反复查看；描述区间未校正多轮搜索。历史研究不等于线上赛前冻结验收。"
        "不筛样、不拼接事后联赛赢家、不自动激活生产。", ""]
    method = workspace/"change_direction_round134_method_2026-11-01.md"
    assert not method.exists()
    method.write_text("\n".join(text))
    assert method.read_text() == "\n".join(text)
    research = workspace/"change_direction_research_2026-10-31.md"
    marker = "<!-- trend-round134:start -->"
    content = research.read_text()
    assert marker not in content
    section = marker+"\n"+"\n".join(text)+"\n<!-- trend-round134:end -->"
    research.write_text(content.rstrip()+"\n\n"+section+"\n")
    assert section in research.read_text()
    hashes[str(method)] = digest(method)
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    caches = [str(p) for p in (ROOT/"scripts").rglob("*.pyc") if "uncertainty" in p.name]
    assert not caches
    output = workspace/"change_direction_round134_final_audit_2026-11-01.json"
    assert not output.exists()
    save(output, {"status": "PASS_FINAL_READBACK", "full_target_denominator": 258,
        "sources_rechecked": len(hashes), "report_rows": 111,
        "candidate_best_hits": summary[best]["hits"], "historical_best_hits": historical,
        "goal_required_hits": 168, "goal_achieved": max(summary[best]["hits"], historical) >= 168,
        "reused_verified_parent_fits": 774, "new_model_refits": 0,
        "independent_probability_error": error, "minimum_new_arm_top1_margin": margin,
        "independent_top1_error_bound": 2*error, "paired_diagnostic": paired,
        "source_hashes": hashes, "untouched_holdout": False, "runtime_caches": len(caches),
        "production_activation": False})
    print("UNCERTAINTY_FINAL_REPORT_PASS", summary[best]["hits"], len(hashes), flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
