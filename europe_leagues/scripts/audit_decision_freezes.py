#!/usr/bin/env python3
"""Admit new bound decision freezes under an explicitly named, actual time window."""
import argparse
import json
from pathlib import Path
import sys

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from domain.freeze_evaluation import evaluate_queue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-dir", type=Path, required=True)
    parser.add_argument("--protocol-name", required=True)
    parser.add_argument("--minimum-minutes", type=float, required=True)
    parser.add_argument("--maximum-minutes", type=float, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--score-results", action="store_true",
                        help="评估已冻结决策并绑定本地真实赛果，独立记录窗口和版本分母")
    parser.add_argument("--refresh-results", action="store_true", help="评分前通过原生采集器刷新赛果")
    parser.add_argument("--base-dir", type=Path, default=APP)
    args = parser.parse_args()
    if not args.freeze_dir.is_dir():
        parser.error("freeze directory does not exist")
    if args.refresh_results and not args.score_results:
        parser.error("--refresh-results requires --score-results")
    if args.score_results:
        from domain.freeze_scoring import review
        result = review(args.base_dir, freeze_dir=args.freeze_dir, protocol_name=args.protocol_name,
                        minimum_minutes=args.minimum_minutes, maximum_minutes=args.maximum_minutes,
                        refresh_results=args.refresh_results)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        print(json.dumps({k: result[k] for k in ("total", "eligible", "scored_n", "status_counts")}))
        return 0
    records, invalid = [], []
    for path in sorted(args.freeze_dir.rglob("*.json")):
        try:
            record = json.loads(path.read_text())
            records.append(record)
        except (ValueError, OSError) as exc:
            invalid.append({"path": str(path), "error": str(exc)})
    result = evaluate_queue(records, minimum_minutes=args.minimum_minutes,
                            maximum_minutes=args.maximum_minutes)
    result.update(protocol_name=args.protocol_name, invalid_files=invalid)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"total": result["total"], "eligible": result["eligible"],
                      "invalid_files": len(invalid), "protocol_name": args.protocol_name}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
