"""根据当前双重核验回执生成第128/129轮最终方法记录。"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics


def execute(workspace, number):
    assert number in (128, 129)
    kind = "tilt" if number == 128 else "context"
    directory = workspace/f"change_direction_round{number}_2026-10-31"
    independent_path = workspace/f"change_direction_round{number}_{kind}_comparison_2026-11-01.json"
    independent = load(independent_path)
    verification = load(workspace/f"change_direction_round{number}_verification_2026-10-31.json")
    assert load(workspace/f"change_direction_round{number}_pipeline_2026-11-01.json")["status"] == "PASS"
    assert verification["status"] == "PASS" and independent["status"] == "PASS_DIAGNOSTIC_ONLY"
    assert independent["report_sha256"] == digest(independent_path.with_suffix(".md"))
    for p, sha in independent["source_hashes"].items():
        assert digest(p) == sha, p
    rows = load(directory/"predictions.json")
    policy = load(directory/"policy.json")
    summary = load(directory/"summary.json")["overall"]
    risk = load(workspace/f"change_direction_round{number}_day_risk_audit_2026-10-31.json")
    assert len(rows) == len({q["id"] for q in rows}) == 258
    arms = [name+s for name in policy["specs"] for s in ("", "_market25", "_round94_25")]
    for name in summary:
        assert metrics(rows, name) == summary[name]
    best = max(arms, key=lambda name: summary[name]["hits"])
    values = summary[best]
    known_best = max(153, values["hits"])
    remaining = max(0, 168-known_best)
    detail = risk["rounds"][str(number)]
    measured = detail["overall"]["all"][best]
    interval = detail["whole_day_bootstrap_descriptive"][best]
    title = "同核中的逐场赔率凸似然校正" if number == 128 else "盘口位置条件化趋势相似空间"
    repair = (
        "首次Newton因近极小值损失相减而停滞，随后首次独立BFGS因终点梯度超阈值阻断。"
        "失败证据均保留。分别以稳定目标差表达式修复线搜索，未放松目标、梯度、迭代、"
        "先验、核或输出门槛；当前证据来自修复后从头重跑。"
        f"见[Newton修复](file://{workspace}/change_direction_round128_newton_repair_2026-11-01.md)"
        f"和[BFGS修复](file://{workspace}/change_direction_round128_bfgs_repair_2026-11-01.md)。"
        if number == 128 else
        "第128轮主流程、独立比较和最终来源审计通过后，本轮才开始真实数据预检和训练。"
        "本轮训练前登记先于真实训练，未依据目标结果变更规格。")
    text = [
        f"# 第{number}轮：{title}", "",
        "## 已核验状态", "",
        "双重核验已完成：当前主流水线最终PASS，独立比较PASS_DIAGNOSTIC_ONLY。"
        "方法记录在最终来源、指标、配对及Top1误差界审计前生成，最终审计状态以同轮回执为准。", "",
        repair, "",
        f"完整258目标、88联赛日折；原始3908、原生3686、三盘历史1433。"
        f"264投影重拟合、774局部优化、528差分坐标、264次目标结果删除/扰动、"
        f"88次同日及未来污染不变通过，258真实三盘原文和全部{len(summary)}项概率、"
        "整日风险及报告复读通过。没有筛样、事后联赛赢家拼接或生产激活。", "",
        "## 固定模型及隔离", "",
        "仅使用目标北京日前同联赛历史训练，旧季/当季权重0.25/1。"
        "训练标签、真实盘口、过程辅助按同比赛ID、日期、联赛绑定。"
        "目标标签、比分、xG及过程辅助不参与拟合；训练缩放、监督、投影和核均排除目标及同日结果。",
        ("36维趋势、投影与核完全继承第127轮，264个父记录逐项一致。"
         if number == 128 else
         "保留第128轮36维趋势及依赖，追加主客对数比、平局相对主客几何均值对数比、"
         "盘口熵，得到39维；三项盘口位置由同ID原盘口逐项标量复算。"
         "仅历史训练行用于39维缩放，投影和核几何允许随新增输入变化。"),
        "三个规格采用one-hot、one-hot减盘口、one-hot减盘口加六维过程辅助乘0.5，"
        "rank固定2、2、4，投影正则0.3。核质量0.10、先验质量0.05、"
        "带宽下限1e-8、64次扩张、80次二分、求根残差1e-10保持。",
        "局部历史逐场盘口凸似然加0.05*sum(theta²)，theta=(a,b,-a-b)。"
        "零初值二维Newton最多100步，终点梯度<=1e-10，Armijo1e-4、最多60次减半。"
        "输出为softmax(log目标盘口+0.6*tanh(theta/0.6))；输出截断在拟合后应用。"
        "独立逐行似然和BFGS要求终点梯度<1e-8、参数差<2e-8、目标差<1e-12，"
        "状态码不能替代终点核验。", "",
        f"[训练前冻结](file://{workspace}/change_direction_round{number}_preregistration_2026-11-01.md)。"
        "各规格纯输出、25%模型+75%盘口、25%模型+75%第94轮共九项新增，"
        f"全部固定父轮对照和基准保留，总计{len(summary)}项。", "",
        "## 概率、命中与风险", "",
        "| 新方案 | 命中/258 | NLL | Brier | ECE10 |",
        "|---|---:|---:|---:|---:|"]
    for name in arms:
        m = summary[name]
        ece = detail["overall"]["all"][name]["ece10_descriptive"]
        text.append(f"| {name} | {m['hits']} | {m['nll']:.6f} | {m['brier']:.6f} | {ece:.6f} |")
    ci = interval["accuracy_percentile95_percent"]
    delta = interval["accuracy_delta_vs_round94_percentile95_points"]
    text += ["", f"固定报告顺序的最高新增方案为{best}：{values['hits']}/258"
        f"（{values['accuracy']:.4f}%），相对第94轮新增{measured['gain_vs_round94']}、"
        f"丢失{measured['loss_vs_round94']}，净{measured['net_vs_round94']:+d}。"
        f"实际主/平/客混淆矩阵{values['confusion_actual_rows']}，"
        f"平局命中{values['draw_hits']}、误报{values['draw_false_positives']}。",
        f"31北京日、10000次整日bootstrap准确率95%描述区间{ci[0]:.4f}%至{ci[1]:.4f}%，"
        f"相对第94轮差值{delta[0]:+.4f}至{delta[1]:+.4f}个百分点。"
        "概率质量与Top1分别记录，不把区间上端或局部改善当作目标达成。", "",
        "| 规格 | 局部有效样本最小/中位 | h>Scott | theta最大 | 超界目标/坐标 | 截断改变Top1 |",
        "|---|---:|---:|---:|---:|---:|"]
    for name, r in independent["local_risk"].items():
        text.append(f"| {name} | {r['min_local_effective_samples']:.4f}/"
            f"{r['median_local_effective_samples']:.4f} | {r['bandwidth_above_scott']} | "
            f"{r['max_unbounded_theta']:.6f} | {r['targets_theta_above_bound']}/"
            f"{r['coordinates_theta_above_bound']} | {r['bound_top1_changed']} |")
    errors = independent["optimizer_max_errors"]
    text += ["", "## 独立完整复算", "",
        f"264个Cholesky投影、774个标量核根、774次独立BFGS和528差分坐标通过。"
        f"投影最大误差{independent['max_projection_error']:.3e}、"
        f"参数差{errors['parameter']:.3e}、Newton终点梯度{errors['gradient']:.3e}、"
        f"BFGS终点梯度{errors['bfgs_gradient']:.3e}、"
        f"概率误差{independent['max_probability_error']:.3e}。", "",
        "| 固定方案 | 父命中 | 新命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |",
        "|---|---:|---:|---:|---:|---:|"]
    for c in independent["comparisons"].values():
        lo, hi = c["paired_day_bootstrap"]["accuracy_delta_percentile95_points"]
        text.append(f"| {c['name']} | {c['parent_hits']} | {c['hits']} | "
            f"{c['gain']}/{c['loss']} | {c['nll_delta']:+.6f} | {lo:+.4f}至{hi:+.4f} |")
    text += ["", f"[完整独立比较](file://{independent_path.with_suffix('.md')})保存全部新增及丢失ID、"
        "九项固定比较、局部风险和优化终点。", "",
        "历史队列已反复查看，补抓盘口不是独立留出或线上赛前冻结证据；"
        "整日bootstrap为描述性区间，多轮搜索偏差未校正。"
        f"本轮新增最高{values['hits']}/258；本轮与既有基准中的最高{known_best}/258"
        f"（{100*known_best/258:.4f}%），超过65%至少需168命中，仍差{remaining}场。"
        + ("目标仍未完成。" if remaining else "数值门槛已达到，完整目标是否完成须待最终审计。")
        + "不自动激活生产。", "",
        f"[研究总记录](file://{workspace}/change_direction_research_2026-10-31.md)。", ""]
    path = workspace/f"change_direction_round{number}_method_2026-11-01.md"
    path.write_text("\n".join(text))
    assert path.read_text() == "\n".join(text)
    print("VERIFIED_METHOD_WRITTEN", number, values["hits"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", type=int, choices=(128, 129), required=True)
    args = parser.parse_args()
    execute(ROOT.parent, args.round)
