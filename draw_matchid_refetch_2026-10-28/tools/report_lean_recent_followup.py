"""Render the follow-up evidence, including false alarms and budget feasibility."""
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_lean_recent_followup import OUT, ARMS, formal, pick, measure

read = lambda name: json.loads((OUT / (name + ".json")).read_text())
labels = ("主胜", "平局", "客胜")
names = dict(lean="简化盘口", movement="盘口＋变盘", goal_level="盘口＋攻防预期",
             attack="盘口＋近期进球", defense="盘口＋近期失球",
             pace_balance="盘口＋节奏/均衡变化", draw_rest="盘口＋近期平局/休息",
             recent_compact="盘口＋六项近期信号", recent_full="变盘＋六项近期信号",
             formal="最新正式结论", market="归一欧赔")
fmtci = lambda s: "至".join(f"{x*100:+.2f}个百分点" for x in s["gain_interval_by_day"])


def main():
    w, d, checks = read("west_metrics"), read("bundesliga_metrics"), read("checks")
    west, de, tail = read("west_predictions"), read("bundesliga_predictions"), read("bundesliga_locked_tail")
    season, budget, west_tail = read("current_season_sensitivity"), read("budget_diagnostics"), read("west_locked_tail")
    full = read("full_chain_baseline_metrics")
    folds = read("bundesliga_folds")
    lines = ["# 西甲少参数覆盖与德甲近期真实攻防验证", "",
             "本轮重新执行当前正式CLI：西甲98场、德甲63场。训练和政策选择只使用"
             "原赛前报价证据，赛后重抓盘口不参与训练；正式概率、冻结预测、学习配置均未改写。"
             "为比较当前西甲模型历史行为，只在临时副本中前移模型可用日期，因此结果属于"
             "历史反事实重建。样本曾经反复研究，逐日隔离不能使其变成新独立验收样本。",
             "", "## 概率分布与主要风险", "",
             "| 联赛/同场集合 | 主胜平均概率 | 平局平均概率 | 客胜平均概率 | 实际平局 |",
             "|---|---:|---:|---:|---:|"]
    for name, rows in (("西甲/59", west), ("德甲/21", de)):
        av = [sum(r["formal"][j] for r in rows)/len(rows) for j in range(3)]
        lines.append(f"| {name} | {av[0]*100:.2f}% | {av[1]*100:.2f}% | {av[2]*100:.2f}% | "
                     f"{sum(r['y']==1 for r in rows)}/{len(rows)} |")
    lines += ["", "方向覆盖只改变实验标签，不改变上述概率；不能称为平局概率已成为第一。"
              "预算对照从当前最终概率新建10个百分点账本，代表乐观的独立可行性检查，"
              "没有继承正式链已经消耗的预算/来源去重/改判次数，不能冒充完整链插件验收。",
              "",
              f"全量重建基线：西甲{full['la_liga']['top1_hits']}/98，"
              f"平局{full['la_liga']['draw_hits']}/{full['la_liga']['actual_draws']}；"
              f"德甲{full['bundesliga']['top1_hits']}/63，"
              f"平局{full['bundesliga']['draw_hits']}/{full['bundesliga']['actual_draws']}。"
              "以下覆盖比较限制在可进行日期外训练的同场集合，不能把不同分母直接作增益对比。",
              "", "## 西甲：两个阈值，按此前日期选择", "",
              "候选只有归一欧赔平局概率阈值25/28/30/32%和主客概率差上限15/30/100个百分点。"
              "历史至少20场、4场平局，覆盖至少5场、精度至少40%、净救回至少2场后才启用。"
              "同日共用此前政策，未通过就保留原方向。政策学习与最终计分使用最新正式底，"
              "而非上一轮旧baseline。",
              "", "| 方向底/执行方式 | 原命中 | 覆盖后命中 | 平局命中/实际 | 救回/误伤 | 覆盖次数 | 95%日期块增益区间 |",
              "|---|---:|---:|---:|---:|---:|---|"]
    for key, name in (("formal", "正式底/直接标签覆盖"), ("market", "市场底/直接标签覆盖"),
                      ("formal_budget_qualified", "正式底/10个百分点决策预算")):
        s = w[key]
        lines.append(f"| {name} | {s['base_hits']}/{s['n']} | {s['top1_hits']}/{s['n']} | "
                     f"{s['draw_hits']}/{s['actual_draws']} | {s['rescued']}/{s['damaged']} | "
                     f"{s['changed']} | {fmtci(s)} |")
    lines += ["", f"正式底直接覆盖的非平局误报为{w['formal']['non_draw_false_alarms']}场；"
              f"预算拒绝{w['formal_budget_qualified']['blocked_by_budget']}次改判。"
              f"保留正式方向增加平局的双选，覆盖命中{w['formal']['double_cover_hits']}/59，"
              f"需要增加{w['formal']['extra_double_selections']}场选择；该口径不能与单选准确率或ROI等同。",
              "", "| 日期/MatchID | 比赛/赛果 | 原方向底 | 欧赔平局概率/主客差 | 救回/误伤 | 正式预算 |",
              "|---|---|---|---:|---|---|"]
    for r in west:
        for b in ("formal", "market"):
            if not r["covers"][b]:
                continue
            verdict = "救回" if r["y"] == 1 else "误伤" if pick(r[b]) == r["y"] else "仍错"
            audit = r["budget_audit"] if b == "formal" else None
            budget_status = (f"{'允许' if audit['accepted'] else '阻断'}/"
                      f"{audit['attempted_migration']*100:.2f}pp") if audit else "—"
            lines.append(f"| {r['date']}/{r['external_id']} | {r['home']}—{r['away']} {r['score']} | "
                         f"{b}/{labels[pick(r[b])]} | {r['market'][1]*100:.2f}%/"
                         f"{abs(r['market'][0]-r['market'][2])*100:.2f}pp | {verdict} | {budget_status} |")
    lines += ["", "西甲也在10月24日前冻结政策：末段10场，正式底维持6/10、净增0；"
              "市场底6/10到7/10、净增1，救回的是正式底已经选中的塞尔塔—皇家贝蒂斯。"
              "说明市场底的新增命中不能直接迁移成正式底增益。"
              "完整冻结政策与概率见[西甲末段](west_locked_tail.json)。"]

    lines += ["", "## 德甲：真实比分信号逐组拆分", "",
              f"历史来源为{checks['history_n']}场德甲已完赛记录（2025-26、2026-27），"
              f"冲突组{len(checks['history_conflicts'])}。严格在比赛日前取最近5场，"
              "节奏变化对照前5场。进球/失球来源是真实比分，不是模型λ代理或赛后该场比分。"
              "两个队各至少3场才产生近期量，旧窗口至少3场才计算变化；不足保留缺失指示。",
              "", "attack使用双方近期进球率之和及差；defense使用近期失球率之和及差。"
              "goal_level将本队进球与对手失球组合成预期主客进球，再取总量及差。"
              "pace_balance使用新旧窗口的总量变化与均衡变化。训练为固定正则、无类别提权，"
              "至少30场历史且平/非平各5场；所有组使用相同21场日期外集合。",
              "", "| 模型 | 单选命中 | 平局命中/实际 | 选平/误报 | 救回/误伤 | 平局AUC | NLL | Brier |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for arm in ("formal", "market", *ARMS):
        s = d[arm]
        lines.append(f"| {names[arm]} | {s['top1_hits']}/{s['n']} | {s['draw_hits']}/{s['actual_draws']} | "
                     f"{s['draw_picks']}/{s['draw_picks']-s['draw_hits']} | {s['rescued']}/{s['damaged']} | "
                     f"{s['auc_draw']:.3f} | {s['nll']:.6f} | {s['brier']:.6f} |")
    lines += ["", "上表候选是原始概率层，将学习平局率与市场条件主客比例组合；"
              "命中增益可能来自胜负比例变化。下表仅在候选平局第一且平局概率≥45%时"
              "覆盖正式胜负，单独拆出真正防平贡献，并对照保持正式主客比例后的账本结果。",
              "", "| 模型 | 45%覆盖命中 | 覆盖救回/误伤 | 账本后命中 | 账本平局命中 |",
              "|---|---:|---:|---:|---:|"]
    for a in ARMS:
        c, l = d[a+"_cover45"], d[a+"_ledger"]
        lines.append(f"| {names[a]} | {c['top1_hits']}/21 | {c['rescued']}/{c['damaged']} | "
                     f"{l['top1_hits']}/21 | {l['draw_hits']}/4 |")
    lines += ["", "## 德甲末段冻结参数对照", "",
              "统一在2026-10-24前训练并冻结参数，末段9场不再更新。"
              "这是滚动拟合稳定性检查；已见过的末段样本不能冒充独立留出验收。",
              "", "| 模型 | 末段命中 | 平局命中/实际 | 相对正式净增 |",
              "|---|---:|---:|---:|"]
    for a in ("formal", "market", *ARMS):
        s = tail["metrics"][a]
        lines.append(f"| {names[a]} | {s['top1_hits']}/{s['n']} | {s['draw_hits']}/{s['actual_draws']} | {s['net_hits']:+d} |")
    lines += ["", "## 德甲赛季切换敏感性", "",
              "上面的前5场对照窗口包含上赛季最后几轮。因此额外固定一次仅使用"
              "2026-07-01之后的真实比分，不更换候选、阈值或正则，在同21场上重新滚动拟合。",
              "",
              "| 模型 | 跨赛季命中/平局命中 | 仅本赛季命中/平局命中 | 仅本赛季NLL | 仅本赛季Brier |",
              "|---|---:|---:|---:|---:|"]
    for a in ("goal_level", "pace_balance", "recent_compact", "recent_full"):
        s = season["metrics"][a]
        lines.append(f"| {names[a]} | {d[a]['top1_hits']}/21、{d[a]['draw_hits']}/4 | "
                     f"{s['top1_hits']}/21、{s['draw_hits']}/4 | {s['nll']:.6f} | {s['brier']:.6f} |")
    lines += ["", "仅本赛季后，56场训练证据的节奏变化全部缺失，"
              "因为还没有满足两段窗口要求的本赛季比赛；"
              "节奏组平局AUC从0.662降至0.412。近期完整组仍为14/21、平局1/4，"
              "但选平比赛从柏林联合—多特蒙德切换为科隆—沙尔克04。"
              "同样的总命中掩盖了完全不同的平局识别路径，不能据此认为模型稳定。"
              "仅本赛季组相对正式的日期块增益区间仍触及0；均维持研究状态。",
              "", "## 原始信号为何没有转成账本改判", "",
              "| 数据窗口 | 平局案例 | 最低改判迁移 | 10个百分点预算后主/平/客 |",
              "|---|---|---:|---|"]
    for b in budget:
        audit = b["optimistic_projection"]
        p = audit["after"]
        lines.append(f"| {b['variant']} | {b['home']}—{b['away']} {b['score']} | "
                     f"{b['optimistic_minimum_decision_cost']['attempted_migration']*100:.2f}pp | "
                     f"{p['home_win']*100:.2f}%/{p['draw']*100:.2f}%/{p['away_win']*100:.2f}% |")
    lines += ["", "跨赛季的柏林联合案例先被同类盘口历史证据不足拦住；"
              "即便假设证据充分，最低改判迁移12.37个百分点也超过10个百分点预算。"
              "仅本赛季的科隆案例最低需12.98个百分点，同样超预算。"
              "不能把独立原始模型47%左右的平局概率直接覆盖成正式单选。"
              "这里不放宽预算；[预算诊断](budget_diagnostics.json)保留了每一步投影。",
              "", "本轮支持的后续研究顺序：西甲先控制少参数覆盖的误伤并观察预算内样本；"
              "德甲保留仅本赛季的攻防量与变盘组合，等新赛季窗口足够后再验证节奏变化。"
              "实际进球单组出现误报，当前不应给它独立方向权重。"
              "需要新的赛前冻结记录确认收益，当前样本不能再承担独立上线验收。"]
    lines += ["", "## 德甲逐场平局与误报证据", "",
              "| 日期/MatchID | 比赛/赛果 | 正式主/平/客 | 近期完整模型主/平/客 | 进球模型平率/失球模型平率 |",
              "|---|---|---|---|---|"]
    for r in de:
        if r["y"] != 1 and not any(pick(r[a]) == 1 for a in ARMS):
            continue
        fp = lambda p: "/".join(f"{x*100:.2f}%" for x in p)
        lines.append(f"| {r['date']}/{r['external_id']} | {r['home']}—{r['away']} {r['score']} | "
                     f"{fp(r['formal'])} | {fp(r['recent_full'])} | "
                     f"{r['attack'][1]*100:.2f}%/{r['defense'][1]*100:.2f}% |")
    lines += ["", "## 验收边界与可复现资料", "",
              "西甲覆盖收益仍须检查误伤和日期块区间；德甲只有4场日期外平局，"
              "不根据单场救回选择上线模型。所有新增路径维持研究输出，未更改生产模型。"
              "模型拟合、覆盖政策和历史窗口全程隔离同日/未来标签；数据源的发现时间"
              "并没有因此获得历史认证。学习可用日期前移仅在临时目录，实时盘口更新规则未改动。",
              "",
              f"- 同日/未来真实比分扰动检查：{checks['future_goal_perturbation_checks']}项。",
              f"- 同日/未来标签扰动拟合不变检查：{checks['future_fit_perturbation_checks']}项。",
              "- [检查与来源哈希](checks.json)，正式重建原始数据及代码指纹在current_full_chain/。",
              "- [西甲逐日政策](west_folds.json)、[西甲逐场预测](west_predictions.json)、[覆盖案例CSV](coverage_cases.csv)。",
              "- [德甲指标](bundesliga_metrics.json)、[逐场概率及真实近期比赛](bundesliga_predictions.json)、"
              "[逐日训练参数](bundesliga_folds.json)、[冻结末段](bundesliga_locked_tail.json)、"
              "[仅本赛季敏感性](current_season_sensitivity.json)、[数据完整性](goal_completeness.json)。",
              "- 执行脚本：[正式重建](../tools/replay_lean_followup.py)、"
              "[验证](../tools/validate_lean_recent_followup.py)、[报告](../tools/report_lean_recent_followup.py)。"]
    (OUT / "report.md").write_text("\n".join(lines)+"\n")
    print(OUT / "report.md")


if __name__ == "__main__":
    main()
