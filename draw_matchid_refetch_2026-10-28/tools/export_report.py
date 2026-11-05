"""Render an auditable report from completed refetch and dated model artifacts."""

import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path

NAMES = dict(zip(("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1"),
                 ("英超", "西甲", "意甲", "德甲", "法甲")))


def wilson(hits, n):
    if not n:
        return "样本缺失"
    p, z = hits/n, 1.96
    center = (p+z*z/(2*n))/(1+z*z/n)
    spread = z*((p*(1-p)/n+z*z/(4*n*n))**.5)/(1+z*z/n)
    return f"{100*(center-spread):.1f}%–{100*(center+spread):.1f}%"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    folder = args.output
    load = lambda name: json.loads((folder/name).read_text())
    manifest = load("fetch_manifest.json")
    compare = load("refetch_comparison.json")
    common = load("common_factors.json")
    metrics = load("pressure_metrics.json")
    full = load("full_chain_comparison.json")
    cards = load("paired_evidence.json")
    counts = manifest["counts"]
    unfinished = sum(counts.get(k, 0) for k in ("pending", "awaiting_verification"))
    status = "重抓进行中" if counts.get("pending") else (
        "访问验证阻断" if counts.get("awaiting_verification") else "重抓已结束")
    lines = ["# 平局比赛 MatchID 重抓与模型优化",
             "", f"生成时间：{datetime.now().isoformat(timespec='seconds')}。状态：**{status}**。",
             "", "## 数据质量与重抓状态", "",
             "目标是393场历史比赛中的全部96场平局，包括此前三盘门阻断的2场。"
             "现有390场有效回测中包含94场平局，因此两种平局总数口径不同。",
             "", "| 状态 | 场数 |", "|---|---:|"]
    for name, value in sorted(counts.items()):
        lines.append(f"| {name} | {value} |")
    lines += ["", f"已归档比较{len(compare['comparisons'])}场、"
              f"{compare['company_phase_rows']}条同公司同阶段报价；"
              f"{compare['changed_company_phase_rows']}条数值发生变化，"
              f"其中{compare['changed_comparable_rows']}条满足完整可比条件。",
              "", "新抓文件均为比赛结束后的历史页面返回值，缺少每条报价的赛前发布时间认证。"
              "这些差异可以证明当前页面与原快照不同，不能直接证明比赛临场最后一分钟的走势。"
              "不同让球线的水位不作直接强弱比较；公司增减单列，不能把面板变化当成同公司变盘。",
              "", "原始盘口、训练库、SoT比分与冻结预测未被新抓数据覆盖。"
              "新抓数据全部标记为禁止用于赛前训练。逐场状态见"
              "[抓取审计](fetch_manifest.json)，原始返回在[raw](raw/)，"
              "同公司差异见[CSV](company_differences.csv)和[JSON](company_differences.json)。",
              "", "重抓共同点的逐联赛统计与同公司案例见"
              "[重抓特征统计](refetch_patterns.json)、[重抓证据卡](refetch_case_cards.md)。"
              "重抓样本只包含平局，没有重抓非平局对照，不能用这一批的条件出现率"
              "证明预测准确率。MatchID是指定请求入口，返回中的请求球队字段"
              "不构成独立的比赛身份核验。",
              "", "本批抓取结束后自动执行历史交锋属性对比，"
              "合并2025-26与2026-27联赛赛果、严格排除本场同日及未来交锋，"
              "生成 `h2h_attribute_report.md` 与逐场CSV/JSON。"
              "将单列交锋覆盖率、至少三次交锋样本，以及非平局对照；"
              "该任务不会把赛后报价用于赛前训练。",
              "", "## 原始赛前共同点与反例", "",
              "共同点研究采用361场原始赛前证据，包含86场平局和275场非平局对照。"
              "低总球均衡定义为总球≤2.5、欧赔归一主客胜概率差≤15个百分点；"
              "多数公司压平赔定义为至少3家可配对公司中60%以上降低平赔；"
              "热门升水定义为同公司、同盘口线、同明确格式的水位变化中位数≥0.10。"
              "这些阈值用于描述和候选检验，不能解释为已通过实战验收的下注条件。",
              "", "| 联赛 | 低总球均衡：平局/场数 | 该条件外平局率 | 加多数公司压平赔 | 加热门升水 |",
              "|---|---:|---:|---:|---:|"]
    for league, name in NAMES.items():
        stats = common[league]
        low, cut, water = (stats[k] for k in ("low_total_balanced", "low_balanced_draw_cut", "low_balanced_favorite_rise"))
        lines.append(f"| {name} | {low['draws']}/{low['n']} | "
                     f"{low['control_draw_rate']*100:.2f}% | "
                     f"{cut['draws']}/{cut['n']} | {water['draws']}/{water['n']} |")
    west = common["la_liga"]["low_total_balanced"]
    lines += ["", f"西甲低总球均衡26场中14场平局，样本平局率53.85%，"
              f"Wilson 95%区间为{wilson(west['draws'],west['n'])}；"
              "条件外65场中13场平局（20.00%）。再压平赔后11场中6场平局，"
              "没有明显提高条件纯度；升水组合仅5场中3场平局，样本过少。",
              "", "意甲同一低总球均衡条件18场只有2场平局，加入多数公司压平赔后"
              "10场只有1场平局。英超热门升水单独13场只有1场平局。"
              "这些反例说明热门弱化可能导向客胜或主胜失利，不能跨联赛统一加平局权重。",
              "", "每个条件的完整MatchID、反例与公司行在"
              "[共同点统计](common_factors.json)、[赛前证据](paired_evidence.json)。",
              "", "## 新候选与逐日验证", "",
              "候选保留联赛独立拟合、不加类别权重、同日全排除、三盘门和统一概率账本。"
              "新增同公司主客均衡变化、压平赔公司比例、同线小球支持变化，"
              "并测试概率变动特征的尺度下限。所有训练仍只读取原始赛前证据。",
              "", "| 联赛 | 日期外场数 | 现有独立模型命中 | 新候选命中 | 救回/误改 |",
              "|---|---:|---:|---:|---:|"]
    for league, name in NAMES.items():
        old, new = (metrics["by_league"][league][k] for k in ("current", "paired_pressure"))
        lines.append(f"| {name} | {old['n']} | {old['top1_hits']} | {new['top1_hits']} | "
                     f"{new['rescued_vs_current']}/{new['damaged_vs_current']} |")
    lines += ["", "独立阶段西甲59场命中35→36场，平局17场中命中6→7场；"
              "新增救回为马拉加1-1西班牙人（MatchID=1335545）。"
              "该场只有约30.77%的公司压低平赔，热门同线水位反而下降0.255，"
              "因此新增命中并不是‘多数压平赔＋热门升水’窄条件的再次证明。"
              "英超同时误改1场；全联赛202场命中112→112场。"
              "单独改变特征尺度没有增加方向命中，不能以此作为生产修复理由。",
              "", "## 完整正式链与启用决策", "",
              "新候选通过实际正式CLI在临时隔离副本中复算全部98场西甲比赛，"
              "零执行失败。生产可用日期不修改，历史可用日期只在临时副本变更；"
              "原始盘口与冻结归档哈希保持不变。其他四联赛不启用概率调整。",
              "", "| 指标 | 现有正式模型 | 新候选完整链 |", "|---|---:|---:|",
              f"| 西甲单选命中 | {full['baseline']['top1_hits']}/98 | {full['pressure']['top1_hits']}/98 |",
              f"| 平局命中 | {full['draw_hits_before']}/27 | {full['draw_hits_after']}/27 |",
              f"| 平局首选数 | {full['draw_picks_before']} | {full['draw_picks_after']} |",
              f"| NLL | {full['baseline']['nll']:.6f} | {full['pressure']['nll']:.6f} |",
              f"| Brier | {full['baseline']['brier']:.6f} | {full['pressure']['brier']:.6f} |",
              "", "完整链新增方向命中为0，新增平局识别为0，方向改变为0。"
              "独立模型的额外命中未通过完整链的累计预算和改判护栏。"
              "NLL改善不足0.001，未获得独立未来样本支持。新候选保留研究状态，"
              "现有西甲正式模型继续运行，其余联赛继续独立展示。"
              "现有完整390场历史重建单选212/390（54.36%）、平局6/94的口径不因本轮研究改变。",
              "", "改判受阻还有基础概率差距的约束。马拉加—西班牙人场次的"
              "账本基准为主胜25.49%、平局23.64%、客胜50.87%；"
              "即使把0.10迁移预算全部从客胜转给平局，也只能到平局33.64%、客胜40.87%。"
              "达到并列首选至少需要迁移13.61个百分点，已超过现有预算。"
              "因此仅改变后处理执行顺序无法解决这场漏判，"
              "需要在基础概率层验证平局信息，而不是为历史命中放宽风控预算。"
              "完整逐场约束见[预算诊断](full_chain_budget_diagnosis.json)。",
              "", "完整链数据见[对照](full_chain_comparison.json)、"
              "[逐场CLI结果](full_chain_pressure/latest_la_liga.json.gz)；"
              "日期外参数与预测见[参数](pressure_folds.json)、[预测](pressure_predictions.csv)。",
              "", "## 检查与剩余工作", "",
              "已通过概率守恒、同日与未来排除、其他联赛污染隔离、源证据哈希、"
              "非平局对照完整性检查。没有生成或回填虚构报价；没有把赛后抓取当成新赛前预测。",
              ""]
    if unfinished:
        lines.append(f"尚有{unfinished}场重抓未完成，现阶段不能宣称发现了全96场的新报价共同点。"
                     "完整重抓完成或出现访问验证后，需要重新生成同公司差异统计与本报告。")
    else:
        lines.append("全目标的成功、缺盘和失败均在逐场清单中保留；任何失败均不按完整成功处理。"
                     "下一轮模型优化应优先增加认证赛前样本，并验证完整链中真实可执行的平局收益。")
    lines += ["", "研究检查见[checks](research_checks.json)。",
              "", "## 数据来源", "",
              "- 当前澳客原始页面：每场 `https://m.okooo.com/match/history.php?MatchID=<id>`，"
              "原返回URL保存在raw快照中。",
              "- 原赛前证据：[361场证据库](../draw_market_evidence_2026-10-28/evidence/)。",
              "- 393场统一输入：[审计输入](../latest_code_accuracy_2026-10-28/inputs/audited_inputs.json.gz)。",
              "- 现有模型完整链：[原应用报告](../draw_market_model_application_2026-10-28/report.md)。"]
    (folder/"report.md").write_text("\n".join(lines)+"\n")
    print(f"{folder/'report.md'}: {status}; {counts}")


if __name__ == "__main__":
    main()
