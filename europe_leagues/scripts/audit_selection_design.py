#!/usr/bin/env python3
"""Compare selection refactoring against the immutable 215-row D0 baseline."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from domain.selection_policy import build_selection_policy

LEAGUES = {"premier_league": "英超", "la_liga": "西甲", "serie_a": "意甲",
           "bundesliga": "德甲", "ligue_1": "法甲"}


def audit():
    archive = APP.parent / "jingcai_official_research_20261106/second_option_laliga_experiment_20261106/development_records.json"
    training = APP.parent / "fotmob_market_score_verified_2026-11-02/training_rows.json"
    raw = archive.read_bytes(), training.read_bytes()
    rows = json.loads(raw[0])
    snapshots = {row["id"]: row["market_snapshot"] for row in json.loads(raw[1])}
    differences, selected, covered, draws, draw_covered = [], 0, 0, 0, 0
    for row in rows:
        pre = row["prematch_inputs"]
        current = build_selection_policy({
            "league_name": LEAGUES[pre["league"]], "league_code": pre["league"],
            "market_snapshot": snapshots[row["id"]],
            "final_probabilities": dict(zip(("home_win", "draw", "away_win"), pre["p"])),
        })
        baseline = row["reconstructed_current_policy"]["policy"]
        legacy_fields = {key: current.get(key) for key in baseline}
        if legacy_fields != baseline:
            differences.append({"id": row["id"], "fields": [
                key for key in baseline if legacy_fields[key] != baseline[key]]})
        codes = current["selection_codes"]
        selected += len(codes)
        covered += ("3", "1", "0")[row["label"]] in codes
        draws += row["label"] == 1
        draw_covered += row["label"] == 1 and "1" in codes
    assert len(rows) == len({row["id"] for row in rows}) == 215
    assert archive.read_bytes() == raw[0] and training.read_bytes() == raw[1]
    return {
        "status": "PASS" if not differences else "FAIL", "rows": len(rows),
        "legacy_policy_field_differences": differences,
        "selection_count": selected, "covered": covered,
        "actual_draws": draws, "draw_covered": draw_covered,
        "comparison": "stored_D0_reconstructed_policy_not_original_live_policy",
        "accuracy_improvement_claimed": False,
        "immutable_input_sha256": {
            str(archive): hashlib.sha256(raw[0]).hexdigest(),
            str(training): hashlib.sha256(raw[1]).hexdigest()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit()
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
