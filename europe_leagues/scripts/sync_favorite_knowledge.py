"""Revalidate and append curated observations from a preserved review."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain.favorite_knowledge import sync_review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw = args.input.read_bytes()
    report = sync_review(Path(__file__).resolve().parents[1], json.loads(raw),
                         source_sha256=hashlib.sha256(raw).hexdigest())
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps({k: v for k, v in report.items() if k != "case_references"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
