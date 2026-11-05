"""根据当前第130轮完整双重回执生成可复读的方法与风险记录。"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics


def execute(workspace):
    directory = workspace/"change_direction_round130_2026-10-31"
    independent_path = workspace/"change_direction_round130_affine_comparison_2026-11-01.json"
    independent = load(independent_path)
    verification = load(workspace/"change_direction_round130_verification_2026-10-31.json")
    assert load(workspace/"change_direction_round130_pipeline_2026-11-01.json")["status"] == "PASS"
    assert verification["status"] == "PASS" and independent["status"] == "PASS_DIAGNOSTIC_ONLY"
    assert digest(independent_path.with_suffix(".md")) == independent["report_sha256"]
    for p, sha in independent["source_hashes"].items():
        assert digest(p) == sha, p
    rows = load(directory/"predictions.json")
    policy = load(directory/"policy.json")
    summary = load(directory/"summary.json")["overall"]
    risk = load(workspace/"change_direction_round130_day_risk_audit_2026-10-31.json")["rounds"]["130"]
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(summary) == 75
    for name in summary:
        assert metrics(rows, name) == summary[name]
    arms = [name+s for name in policy["specs"] for s in ("", "_market25", "_round94_25")]
    best = max(arms, key=lambda n: summary[n]["hits"])
    m = summary[best]
    measured = risk["overall"]["all"][best]
    interval = risk["whole_day_bootstrap_descriptive"][best]
    historical = max(v["hits"] for name, v in summary.items() if name not in arms)
    remaining = max(0, 168-max(historical, m["hits"]))
    text = ["# 第130轮：局部趋势位置的仿射盘口偏移", "", "## 已核验状态", "",
        "双重核验已完成：当前主流水线最终PASS，独立比较PASS_DIAGNOSTIC_ONLY。"
        "最终来源、指标、配对和Top1数值误差界以同轮最终审计回执为准。",
        "本轮训练前登记先于第129轮真实结果；第129轮双重通过和最终审计后才开始真实预检。",
        "", "## 固定模型和时间隔离", "",
        "原始3908、原生3686、三盘历史1433、完整258目标及88联赛日折。"
        "仅目标北京日前同联赛历史训练，旧季/当季权重0.25/1。"
        "39维输入、缩放、投影、核、监督和历史依赖继承第129轮，264个完整父记录逐项一致。",
        "仅局部估计器由常数改为仿射：u=[1,delta/sqrt(1+sum(delta²))]。"
        "三个规格rank=2/2/4，系数维数6/6/10，每输入坐标的三类系数之和为零。"
        "加权历史逐场盘口NLL加截距正则0.1和斜率正则0.3。"
        "核质量0.10、先验质量0.05保持，无类别重加权或邻居删选。",
        "零初值Newton最多100步、终点梯度<=1e-10，Armijo1e-4、最多60次减半。"
        "输出只取目标截距，softmax(log目标盘口+0.6*tanh(截距/0.6))；截断在拟合后应用。",
        f"[训练前冻结](computer://{workspace}/change_direction_round130_preregistration_2026-11-01.md)。",
        "", "## 概率与Top1", "",
        "| 固定新方案 | 命中/258 | NLL | Brier | ECE10 |",
        "|---|---:|---:|---:|---:|"]
    for name in arms:
        v = summary[name]
        ece = risk["overall"]["all"][name]["ece10_descriptive"]
        text.append(f"| {name} | {v['hits']} | {v['nll']:.6f} | {v['brier']:.6f} | {ece:.6f} |")
    ci = interval["accuracy_percentile95_percent"]
    delta = interval["accuracy_delta_vs_round94_percentile95_points"]
    text += ["", f"按固定报告顺序，最高新方案{best}为{m['hits']}/258（{m['accuracy']:.4f}%）。"
        f"相对第94轮新增{measured['gain_vs_round94']}、丢失{measured['loss_vs_round94']}，"
        f"净{measured['net_vs_round94']:+d}。主/平/客混淆矩阵{m['confusion_actual_rows']}，"
        f"平局命中{m['draw_hits']}、误报{m['draw_false_positives']}。",
        f"31北京日、10000次整日bootstrap准确率95%描述区间{ci[0]:.4f}%至{ci[1]:.4f}%，"
        f"相对第94轮差值{delta[0]:+.4f}至{delta[1]:+.4f}个百分点。",
        "", "## 局部拟合风险", "",
        "| 规格 | 局部有效样本最小/中位 | 斜率范数最大/中位 | 训练偏移最大 | 截断改变Top1 |",
        "|---|---:|---:|---:|---:|"]
    for name, r in independent["local_risk"].items():
        text.append(f"| {name} | {r['min_local_effective_samples']:.4f}/{r['median_local_effective_samples']:.4f} | "
            f"{r['max_slope_norm']:.6f}/{r['median_slope_norm']:.6f} | "
            f"{r['max_training_offset']:.6f} | {r['bound_top1_changed']} |")
    errors = independent["optimizer_max_errors"]
    text += ["", "## 完整复算与固定配对", "",
        "264个39维Cholesky投影、774个核根和774次独立全系数BFGS通过，"
        "1936个梯度/Hessian差分坐标通过。父轮774次常数拟合与774次新增仿射拟合分开计数。"
        "264目标结果删除/扰动和88同日/未来污染不变，258三盘及全部75项概率、风险和报告复读通过。",
        f"独立系数差{errors['parameter']:.3e}、Newton终点梯度{errors['gradient']:.3e}、"
        f"BFGS终点梯度{errors['bfgs_gradient']:.3e}、概率差{independent['max_probability_error']:.3e}。",
        "", "| 固定新方案 | 父命中 | 新命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |",
        "|---|---:|---:|---:|---:|---:|"]
    for c in independent["comparisons"].values():
        lo, hi = c["paired_day_bootstrap"]["accuracy_delta_percentile95_points"]
        text.append(f"| {c['name']} | {c['parent_hits']} | {c['hits']} | {c['gain']}/{c['loss']} | "
                    f"{c['nll_delta']:+.6f} | {lo:+.4f}至{hi:+.4f} |")
    text += ["", f"[独立完整比较](computer://{independent_path.with_suffix('.md')})保留全部新增/丢失ID。",
        f"本轮最高{m['hits']}/258，既有对照最高{historical}/258，超过65%需至少168命中，仍差{remaining}场。"
        + ("目标仍未完成。" if remaining else "数值门槛已达到，完整目标须待最终审计。"),
        "历史队列已反复查看，补抓盘口不是线上赛前冻结证据；描述区间未校正多轮搜索。"
        "概率质量与Top1分别报告，不筛样、不拼接事后联赛赢家、不自动激活生产。",
        f"[研究总记录](computer://{workspace}/change_direction_research_2026-10-31.md)。", ""]
    path = workspace/"change_direction_round130_method_2026-11-01.md"
    path.write_text("\n".join(text))
    assert path.read_text() == "\n".join(text)
    print("AFFINE_VERIFIED_METHOD_WRITTEN", m["hits"], flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
