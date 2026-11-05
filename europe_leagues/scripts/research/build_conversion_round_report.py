"""第132轮独立报告器，保留93项完整比较。"""
import argparse
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load
from scripts.research_change_causal_pressure_conversion import digest
from scripts.verify_change_probability_metrics import metrics


def render(workspace):
    directory = workspace/"change_direction_round132_2026-10-31"
    rows = load(directory/"predictions.json")
    summary = load(directory/"summary.json")["overall"]
    verification = load(workspace/"change_direction_round132_verification_2026-10-31.json")
    assert verification["status"] == "PASS" and verification["full_raw_three_market_targets"] == 258
    risk = load(workspace/"change_direction_round132_day_risk_audit_2026-10-31.json")
    assert risk["status"].startswith("PASS")
    risk = risk["rounds"]["132"]
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(summary) == 93
    for p, sha in load(directory/"source_hashes.json").items():
        assert digest(p) == sha, p
    text = ["<!-- trend-round132:start -->", "## 第132轮：条件转化和残差波动投影", "",
        "原始3908、原生3686、真实三盘1433、完整目标258；88联赛日折逐日扩展。"
        "71维仅用更早北京日同联赛历史：原43维前缀不变，追加28个条件关联坐标。"
        "历史64维直接分类的失败对照保留；条件关联不解释为压迫的因果效应。",
        "全量复算通过，独立BFGS和最终审计另见回执。", "",
        "| 固定方案 | 分母 | 命中 | 准确率% | NLL | Brier | ECE10 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for name, v in summary.items():
        assert metrics(rows, name) == v
        ece = risk["overall"]["all"][name]["ece10_descriptive"]
        text.append(f"| {name} | 258 | {v['hits']} | {v['accuracy']:.4f} | "
                    f"{v['nll']:.6f} | {v['brier']:.6f} | {ece:.6f} |")
    text += ["", "九项新增与第131轮固定配对；不删目标、不拼接事后联赛赢家。"
        "历史队列已反复查看，描述区间未校正多轮搜索，不属于独立留出或线上冻结证据。"
        "超过65%需至少168/258；不自动激活生产。", "<!-- trend-round132:end -->"]
    return "\n".join(text)


def execute(workspace, preview=False):
    path = workspace/"change_direction_research_2026-10-31.md"
    text, content = render(workspace), path.read_text()
    if preview:
        assert text in content
    else:
        assert "<!-- trend-round132:start -->" not in content
        path.write_text(content.rstrip()+"\n\n"+text+"\n")
        assert text in path.read_text()
    print("CONVERSION_REPORT_READBACK_PASS" if preview else "CONVERSION_REPORT_WRITTEN", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true")
    execute(ROOT.parent, parser.parse_args().preview)
