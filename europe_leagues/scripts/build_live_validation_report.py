#!/usr/bin/env python3
"""Generate read-only rolling validation from immutable live and candidate ledgers."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.live_validation import build_report
from domain.prediction_evidence import BEIJING


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--before-date", default=datetime.now(BEIJING).date().isoformat())
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = build_report(args.base_dir, before_date=args.before_date,
                          as_of=datetime.now(BEIJING).isoformat())
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "samples": report["eligible_settled_samples"],
                      "output": str(args.output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
