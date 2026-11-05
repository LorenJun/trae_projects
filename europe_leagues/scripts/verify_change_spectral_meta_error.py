"""谱核误差层完整复核入口；仅规范化元组与JSON数组的策略表示。"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import research_change_spectral_meta_error as experiment


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "priced", "incumbent", "oof", "oof-receipt", "output", "receipt"):
        p.add_argument("--"+name, required=True, type=Path)
    a = p.parse_args()
    experiment.POLICY = json.loads(json.dumps(experiment.POLICY))
    experiment.execute(*[v.resolve() for v in (
        a.source, a.priced, a.incumbent, a.oof, a.oof_receipt, a.output)], True, a.receipt.resolve())
