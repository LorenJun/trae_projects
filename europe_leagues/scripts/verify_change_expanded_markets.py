"""扩样三盘、分层与局部残差的完整重拟合和时间隔离复核。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.verify_change_joint_markets import verify_old, verify_round
from scripts.research_change_market_hierarchy import fit_predict as hierarchy
from scripts.research_change_market_neighbors import fit_predict as neighbors


def run(root, output):
    root, output = Path(root).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    source = root/"change_direction_round13_2026-10-31"
    old = root/"change_direction_old_market_schedule_dates_2026-10-31"
    joint = root/"change_direction_round32_2026-10-31"
    rows = verify_old(old, source)
    result = {"status": "PASS", "old_market_rows": rows,
              "scope": "postmatch_refetch_research",
              "round32": verify_round(joint),
              "round33": verify_round(root/"change_direction_round33_2026-10-31",
                                      hierarchy, joint),
              "round34": verify_round(root/"change_direction_round34_2026-10-31",
                                      neighbors, joint, True),
              "notes": "Scalar receipt recomputation independent; training refits reuse fit functions.",
              "verification_source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in (Path(__file__), ROOT/"scripts/verify_change_joint_markets.py",
                            ROOT/"scripts/audit_change_historical_markets.py",
                            ROOT/"okooo_save_snapshot.py")}}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.root, a.output)
