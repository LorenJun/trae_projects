"""Build the dated validation report from independently audited evidence."""
import gzip
import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

D = Path(__file__).resolve().parent
W = D.parent
NAMES = {"premier_league": "英超", "la_liga": "西甲", "serie_a": "意甲",
         "bundesliga": "德甲", "ligue_1": "法甲"}
LABELS = ("主胜", "平局", "客胜")


def load(path):
    if str(path).endswith(".gz"):
        with gzip.open(path, "rt") as stream:
            return json.load(stream)
    return json.loads(path.read_text())


def pct(value):
    return "—" if value is None else f"{value:.2%}"


def table_row(name, m):
    return (f"| {name} | {m['n']} | {m['single_direction_hits']} "
            f"({pct(m['single_direction_accuracy'])}) | {m['actual_draws']} | "
            f"{m['draw_picks']}/{m['draw_hits']} | {pct(m['draw_recall'])} | "
            f"{pct(m['draw_precision'])} | {m['nll']:.6f} | {m['brier']:.6f} |")


def main():
    a = load(D / "independent_audit.json")
    data = load(D / "data_audit.json")
    protected = load(D / "protected_hashes.json")
    unchanged = {
        path: hashlib.sha256((W / path).read_bytes()).hexdigest() == value
        for path, value in protected.items()
    }
    assert all(unchanged.values()), unchanged
    assert a["cohort_n"] == 393 and a["qualified_n"] == 392 and a["blocked_n"] == 1
    assert all(a["checks"].values())
    rows = []
    for league in NAMES:
        rows.extend(load(D / "formal_cli" / f"latest_{league}.json.gz")["matches"])
    qualified = [r for r in rows if r["record"]["after_gate"]["passed"]]
    assert len(qualified) == a["qualified_n"]
    distribution = Counter()
    picks = Counter()
    for row in qualified:
        h, away = map(int, row["record"]["actual"].split("-"))
        distribution[LABELS[0 if h > away else 1 if h == away else 2]] += 1
        picks[row["arms"]["after"]["core"]["main_prediction"]] += 1
    m = a["metrics"]
    pairs = a["same_raw_prior_pairs"]
    paired_inputs = load(D / "paired_input_checks.json")
    assert paired_inputs["same_raw_n"] == pairs["n"]
    assert not paired_inputs["same_raw_normalized_input_changed"]
    assert not paired_inputs["record_context_mismatches"]
    report = [
        "# 2026-10-29 数据验证与正式 CLI 复算",
        "",
        f"生成时间：{datetime.now().isoformat(timespec='seconds')}。",
        "",
        f"**393 场全部经过正式 CLI；392 场三盘合格，1 场阻断，执行失败为 0。**"
        f"最终单选命中 {m['single_direction_hits']}/{m['n']} "
        f"（{pct(m['single_direction_accuracy'])}）；真实平局 {m['actual_draws']} 场，"
        f"选平 {m['draw_picks']} 场，命中 {m['draw_hits']} 场，"
        f"召回 {pct(m['draw_recall'])}、精确率 {pct(m['draw_precision'])}。",
        "",
        "## 问题与证据边界",
        "",
        "- 雷恩—巴黎圣日耳曼（2026-08-24，MatchID 1328696，2-2）"
        "缺可信大小球数据；快照被覆盖后指纹与补抓清单不一致。"
        "反向且延期的 1328497 有大小球，但迁移关系与盘口继承尚未证实，"
        "不得拼接。阻断不等于该赛事没有真实盘口。",
        "- 393 场主客、日期和比分与项目事实赛程一致；392 场原始盘口及标准化盘口"
        "均通过三盘门，原文件指纹与请求身份通过。"
        "原始快照中可独立核验页面身份的记录为 0，不能宣称所有赛事已获官方身份独立认证。",
        "- 本批为赛后重抓盘口研究（postmatch_refetch_research），"
        "不是认证赛前成绩，不能用于生产模型训练或证明实战收益。",
        "",
        "## 样本与概率误差",
        "",
        "| 联赛 | 合格样本 | 单选命中 | 实际平局 | 选平/命中 | 平局召回 | 平局精确率 | NLL | Brier |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    report.extend(table_row(NAMES[l], value) for l, value in a["by_league"].items())
    report.extend([
        table_row("总体", m), "",
        "NLL 与 Brier 越低越好；Brier 使用三分类平方误差之和。",
        "",
        "| 方向 | 实际赛果数量 | 最终选择数量 |",
        "|---|---:|---:|",
    ])
    report.extend(f"| {label} | {distribution[label]} | {picks[label]} |" for label in LABELS)
    report.extend([
        "", "完整队列实际平局 96 场；阻断的雷恩—巴黎为平局。",
        "",
        "## 预测阶段诊断",
        "",
        "| 阶段 | 样本 | 单选命中 | 实际平局 | 选平/命中 | 平局召回 | 平局精确率 | NLL | Brier |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    stage_names = {"model": "纯模型", "market": "盘口概率",
                   "fusion": "模型盘口融合", "final": "最终决策"}
    report.extend(table_row(stage_names[s], value) for s, value in a["stages"].items())
    report.extend([
        "",
        "前三阶段按各自概率首选统计；最终阶段按正式 CLI 接受的最终方向统计。"
        f"最终方向与概率首选不一致 {len(a['accepted_decision_differs_from_argmax'])} 场。",
        "纯模型与融合阶段均未首选平局，383 场在确认护栏入口被标为 not_draw_top1，"
        "支持前段平局候选不足的诊断。盘口阶段命中 214 场，最终命中 204 场；"
        "当前结果没有显示最终决策优于盘口概率基准。",
        "阶段比较用于定位候选不足，属于描述性观察，不能替代隔离消融或权重效果验证。",
        "",
        "平局确认护栏原因计数：",
        "",
        "| 原因 | 场数 |", "|---|---:|",
    ])
    report.extend(f"| {reason} | {count} |" for reason, count in a["draw_guard_reasons"].items())
    report.extend([
        "", "## 同一原始盘口的前后比较",
        "",
        f"与旧批次配对：相同原始盘口 {pairs['n']} 场；"
        f"因盘口指纹不同排除 {pairs['different_raw_excluded_n']} 场。"
        "标准化赔率、外部 MatchID、开赛时间及赛果也逐项一致。"
        "只使用同一盘口、同一赛果的样本比较修复前后；新增样本不参与因果归因。",
        "",
        "| 版本 | 样本 | 单选命中 | 实际平局 | 选平/命中 | 平局召回 | 平局精确率 | NLL | Brier |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        table_row("修复前", pairs["before"]),
        table_row("当前复算", pairs["after"]),
        "",
        "旧 97 场样本含 95 场平局，存在严重选择偏差。"
        "同输入平局命中由 4 场降至 3 场，NLL 与 Brier 略改善；"
        "**尚未证明修复提升平局能力。** 不能仅凭概率误差下降宣布成功。",
        "",
        "## 执行与独立审计",
        "",
        "- 正式入口：app/cli.py replay-latest-accuracy；五个联赛使用独立隔离目录。"
        "完整队列保留 393 场，无旧盘口补位，赛后阵容已排除。",
        "- 逐场核验三盘门、正式与核心最终决策、概率合法性、禁止写回、"
        "历史 cutoff 与同日排除；源码、输入及补抓文件指纹通过独立审计。",
        "- 未启用 draw-model-reconstruction，未提前规则可用日期，未修改生产权重。",
        "- 保护原始输入、补抓清单及最新发布指针，前后指纹一致。"
        "最新指针仍为 pending，旧原因文字仍描述 97 场批次；本报告为独立研究产物，"
        "未发布为完整认证统计。",
        "",
        "## 后续处理",
        "",
        "完成雷恩—巴黎赛事迁移与可信三盘映射核验后，再执行完整 393 场复算。"
        "平局能力的调整须做独立联赛分析与隔离消融，并由当前版本认证赛前样本"
        "进行逐日滚动验收；本次结果本身不足以支持生产调权。",
        "",
        "证据：[数据审计](data_audit.json)、[输入溯源](input_provenance.json)、"
        "[独立审计](independent_audit.json)、[正式 CLI 原始指标](formal_cli/metrics.json)、"
        "[执行清单](formal_cli/presentation_manifest.json)、"
        "[配对输入检查](paired_input_checks.json)、"
        "[受保护文件指纹](protected_hashes.json)。",
    ])
    (D / "report.md").write_text("\n".join(report) + "\n")
    (D / "completion_checks.json").write_text(json.dumps({
        "generated_at": datetime.now().isoformat(),
        "protected_files_unchanged": unchanged,
        "independent_checks": a["checks"],
        "qualified_n": len(qualified),
        "actual_distribution": dict(distribution),
        "final_decision_distribution": dict(picks),
        "published_as_certified": False,
    }, ensure_ascii=False, indent=2))
    print(json.dumps({"report": str(D / "report.md"), "metrics": m,
                      "same_raw_prior_pairs": pairs}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
