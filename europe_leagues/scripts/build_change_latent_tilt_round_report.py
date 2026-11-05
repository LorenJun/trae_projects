"""第128轮重新核验后替换自己的报告块，保留所有其他轮次。"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.build_change_causal_round_report import render


def execute(report, preview=False):
    text = render(ROOT.parent, 128)
    if preview:
        assert text in report.read_text()
        print(text)
        return
    old = report.read_text()
    marker = "## 第128轮完整核验结果"
    if marker in old:
        assert old.count(marker) == 1
        start = old.index(marker)
        end = old.find("\n## ", start+len(marker))
        assert end > start
        updated = old[:start]+text+"\n"+old[end:]
    else:
        heading = "# 五联赛数据变化模型研究记录\n"
        assert old.startswith(heading)
        updated = heading+"\n"+text+"\n"+old[len(heading):]
    report.write_text(updated)
    assert text in report.read_text()
    print("REPORT_PASS", 128, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    execute(args.report.resolve(), args.preview)
