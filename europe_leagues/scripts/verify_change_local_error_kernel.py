"""第88轮完整复核入口，先规范化JSON策略元数据再复算。"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import research_change_local_error_kernel as experiment


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "incumbent", "output", "window-receipt", "receipt"):
        parser.add_argument("--"+name, required=True)
    args = parser.parse_args()
    experiment.POLICY = json.loads(json.dumps(experiment.POLICY))
    experiment.execute(*[Path(v).resolve() for v in (
        args.source, args.incumbent, args.output)], True,
        Path(args.window_receipt).resolve(), Path(args.receipt).resolve())
