"""Audit actual source and production feature coverage without writing to the ledger."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.production_feature_coverage import production_feature_coverage
from storage._jsonio import atomic_write_json


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--as-of")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = production_feature_coverage(args.base_dir, as_of=args.as_of)
    atomic_write_json(args.output, report)
    print(json.dumps({
        "status": report["status"], "ledger_writes": report["ledger_writes"],
        "source_failures": len(report["source_failures"]),
        "leagues": {league: {key: row[key] for key in (
            "observed_native_fixtures", "observed_finished_before_cutoff",
            "qualified_xg_leaves", "qualified_relative_rates", "production_ready")}
            for league, row in report["leagues"].items()},
    }, ensure_ascii=False))
