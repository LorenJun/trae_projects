"""Read or update the prospective paired validation ledger; never changes production weights."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.prematch_increment import review, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--refresh-results", action="store_true")
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    args = parser.parse_args()
    from domain.freeze_scoring import review as review_freezes
    from daily_auto_predict import CONFIG
    data = {"review": review(args.base_dir, refresh_results=args.refresh_results),
            "validation": report(args.base_dir)}
    try:
        data["decision_freezes"] = review_freezes(
            args.base_dir, protocol_name="scheduler_prematch_actual_window",
            minimum_minutes=CONFIG.prematch_min_minutes,
            maximum_minutes=CONFIG.prematch_max_minutes, refresh_results=args.refresh_results)
    except Exception as exc:
        data["decision_freezes"] = {"status": "review_failed", "error": str(exc),
                                   "production_qualified": False}
    raw = json.dumps(data, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(raw+"\n")
    print(raw)


if __name__ == "__main__":
    main()
