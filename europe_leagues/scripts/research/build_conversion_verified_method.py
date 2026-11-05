"""仅以第132轮已通过的双重核验回执生成实际结果。"""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics


def execute(workspace):
    directory = workspace/"change_direction_round132_2026-10-31"
    ip = workspace/"change_direction_round132_conversion_comparison_2026-11-01.json"
    independent = load(ip)
    verification = load(workspace/"change_direction_round132_verification_2026-10-31.json")
    assert load(workspace/"change_direction_round132_pipeline_2026-11-01.json")["status"] == "PASS"
    assert verification["status"] == "PASS" and independent["status"] == "PASS_DIAGNOSTIC_ONLY"
    assert digest(ip.with_suffix(".md")) == independent["report_sha256"]
    for p, sha in independent["source_hashes"].items():
        assert digest(p) == sha, p
    rows, policy = load(directory/"predictions.json"), load(directory/"policy.json")
    summary = load(directory/"summary.json")["overall"]
    risk = load(workspace/"change_direction_round132_day_risk_audit_2026-10-31.json")["rounds"]["132"]
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(summary) == 93
    for name in summary:
        assert metrics(rows, name) == summary[name]
    arms = [name+s for name in policy["specs"] for s in ("", "_market25", "_round94_25")]
    best = max(arms, key=lambda n: summary[n]["hits"])
    m, interval = summary[best], risk["whole_day_bootstrap_descriptive"][best]
    measured = risk["overall"]["all"][best]
    historical = max(v["hits"] for name, v in summary.items() if name not in arms)
    remaining = max(0, 168-max(historical, m["hits"]))
    text = ["# 第132轮：条件转化与残差波动的联赛趋势投影", "",
        "双重核验已完成：主流水线PASS、独立比较PASS_DIAGNOSTIC_ONLY。"
        "来源散列和Top1数值界以最终审计为准。预注册先于第131轮真实预测产物，真实执行在其最终验收后。",
        "", "原始3908、原生3686、真实三盘历史1433、完整258目标、88联赛日折。"
        "目标北京日前同联赛历史，旧季/当季权重0.25/1。原43维保持，追加历史cp[18:32]、cp[50:64]共28项，形成71维。"
        "每队新增八个条件关联系数、两个条件水平、两个未解释变化、两个残差标准差，以主客差和均值表示。"
        "原36维趋势逐行等于cp[:18]+cp[32:50]。第122轮64维直接分类失败证据保留，关联不解释为因果。",
        "原43维缩放、监督、辅助和ID与第131轮一致，投影与核重新拟合。"
        "投影正则0.3、rank2/2/4；核质量0.10、先验质量0.05，仿射截距/斜率正则0.1/0.3。"
        "零初值Newton梯度<=1e-10，774全系数独立BFGS复拟合；目标截距拟合后作0.6*tanh。",
        "", "| 固定新方案 | 命中/258 | NLL | Brier | ECE10 |", "|---|---:|---:|---:|---:|"]
    for name in arms:
        v = summary[name]
        ece = risk["overall"]["all"][name]["ece10_descriptive"]
        text.append(f"| {name} | {v['hits']} | {v['nll']:.6f} | {v['brier']:.6f} | {ece:.6f} |")
    ci, delta = interval["accuracy_percentile95_percent"], interval["accuracy_delta_vs_round94_percentile95_points"]
    text += ["", f"按固定报告顺序最高新增{best}为{m['hits']}/258（{m['accuracy']:.4f}%）；"
        f"相对第94轮新增{measured['gain_vs_round94']}、丢失{measured['loss_vs_round94']}、净{measured['net_vs_round94']:+d}。"
        f"混淆矩阵{m['confusion_actual_rows']}，平局命中{m['draw_hits']}、误报{m['draw_false_positives']}。",
        f"31北京日10000次bootstrap准确率95%描述区间{ci[0]:.4f}%至{ci[1]:.4f}%；"
        f"相对第94轮差值{delta[0]:+.4f}至{delta[1]:+.4f}个百分点。",
        "", "| 规格 | 局部有效样本最小/中位 | 最大斜率范数 | 最大训练偏移 | 截断改变Top1 |",
        "|---|---:|---:|---:|---:|"]
    for name, r in independent["local_risk"].items():
        text.append(f"| {name} | {r['min_local_effective_samples']:.4f}/{r['median_local_effective_samples']:.4f} | "
            f"{r['max_slope_norm']:.6f} | {r['max_training_offset']:.6f} | {r['bound_top1_changed']} |")
    errors = independent["optimizer_max_errors"]
    text += ["", "3686原生历史、7372独立QR拟合、235904历史坐标与嵌套依赖复算通过；"
        "真实三盘完整性、1433盘口四位置原叶重建、严格同日排除保持。"
        "264目标删除/扰动、88同日/未来污染，264独立71维Cholesky、774核根和BFGS、1936差分坐标及93项概率复读通过。",
        f"独立投影差{independent['max_projection_error']:.3e}、系数差{errors['parameter']:.3e}、"
        f"BFGS梯度{errors['bfgs_gradient']:.3e}、概率差{independent['max_probability_error']:.3e}。",
        "", "| 固定新方案 | 父命中 | 新命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |",
        "|---|---:|---:|---:|---:|---:|"]
    for c in independent["comparisons"].values():
        lo, hi = c["paired_day_bootstrap"]["accuracy_delta_percentile95_points"]
        text.append(f"| {c['name']} | {c['parent_hits']} | {c['hits']} | {c['gain']}/{c['loss']} | "
                    f"{c['nll_delta']:+.6f} | {lo:+.4f}至{hi:+.4f} |")
    text += ["", f"本轮最高{m['hits']}/258，既有对照最高{historical}/258，超过65%需168命中，仍差{remaining}场。"
        + ("目标未完成。" if remaining else "数值门槛已达到，须由最终审计核验。"),
        "历史队列已反复查看，不是独立留出；补抓盘口不是线上赛前冻结证据。"
        "区间未校正多轮搜索；不筛样、不拼接事后联赛赢家、不激活生产。",
        f"[独立比较](file://{ip.with_suffix('.md')})。"
        f"[研究记录](file://{workspace}/change_direction_research_2026-10-31.md)。", ""]
    path = workspace/"change_direction_round132_method_2026-11-01.md"
    path.write_text("\n".join(text))
    assert path.read_text() == "\n".join(text)
    print("CONVERSION_VERIFIED_METHOD_WRITTEN", m["hits"], flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
