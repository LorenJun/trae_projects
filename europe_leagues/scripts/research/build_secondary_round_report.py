"""第131轮单独报告生成；不改动被冻结的父轮报告器。"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics


def render(workspace):
    directory = workspace/"change_direction_round131_2026-10-31"
    rows = load(directory/"predictions.json")
    summary = load(directory/"summary.json")["overall"]
    verification = load(workspace/"change_direction_round131_verification_2026-10-31.json")
    assert verification["status"] == "PASS" and verification["full_raw_three_market_targets"] == 258
    risk = load(workspace/"change_direction_round131_day_risk_audit_2026-10-31.json")
    assert risk["status"].startswith("PASS")
    risk = risk["rounds"]["131"]
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(summary) == 84
    for p, sha in load(directory/"source_hashes.json").items():
        assert digest(p) == sha, p
    text = ["<!-- trend-round131:start -->", "## 第131轮：三盘位置条件化趋势空间", "",
        "原始3908、原生3686、真实三盘1433、完整目标258；88联赛日折逐日扩展。"
        "仅更早北京日的同联赛样本参与43维缩放、投影及局部仿射拟合。"
        "新增让球值、大小球线和两个非走盘投注权重对数比；原39维缩放和监督与第130轮一致。",
        "全量复算通过，独立BFGS及最终验收状态另见本轮回执。", "",
        "| 固定方案 | 分母 | 命中 | 准确率% | NLL | Brier | ECE10 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for name, value in summary.items():
        assert metrics(rows, name) == value
        ece = risk["overall"]["all"][name]["ece10_descriptive"]
        text.append(f"| {name} | 258 | {value['hits']} | {value['accuracy']:.4f} | "
                    f"{value['nll']:.6f} | {value['brier']:.6f} | {ece:.6f} |")
    text += ["", "完整分母不删选；九项新增固定配对第130轮，不能拼接事后联赛赢家。"
        "反复查看的历史队列不是独立留出，整日区间未校正多轮搜索。"
        "超过65%需至少168/258；不自动激活生产。", "<!-- trend-round131:end -->"]
    return "\n".join(text)


def execute(workspace, preview=False):
    path = workspace/"change_direction_research_2026-10-31.md"
    text = render(workspace)
    content = path.read_text()
    if preview:
        assert text in content
    else:
        assert "<!-- trend-round131:start -->" not in content
        path.write_text(content.rstrip()+"\n\n"+text+"\n")
        assert text in path.read_text()
    print("SECONDARY_REPORT_READBACK_PASS" if preview else "SECONDARY_REPORT_WRITTEN", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    execute(ROOT.parent, args.preview)
