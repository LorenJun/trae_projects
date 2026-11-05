"""Independent Decimal settlement and grouped denominator verification."""
from pathlib import Path
from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING
from collections import Counter
import hashlib
import json

folder = Path(__file__).parent
original = json.loads((folder / "evidence.json").read_text())
derived = json.loads((folder / "movement_evidence.json").read_text())
names = ["full_loss", "half_loss", "push", "half_win", "full_win"]


def settlement(goals, line):
    doubled = Decimal(str(line)) * 2
    lower = doubled.to_integral_value(rounding=ROUND_FLOOR) / 2
    upper = doubled.to_integral_value(rounding=ROUND_CEILING) / 2
    signs = sum(1 if Decimal(goals) + v > 0 else -1 if Decimal(goals) + v < 0 else 0 for v in [lower, upper])
    return names[signs + 2]


paths = set()
checked_upper = 0
for r in derived["rows"]:
    hg, ag = r["score"]
    assert settlement(hg - ag if r["side"] == "home" else ag - hg, r["quoted_side_handicap"]) == r["asian_settlement"]
    if r["quoted_side_handicap"]:
        upper_diff = hg - ag if r["upper_side"] == "home" else ag - hg
        assert settlement(upper_diff, r["upper_handicap"]) == r["upper_settlement"]
        assert settlement(-upper_diff, -r["upper_handicap"]) == r["lower_settlement"]
        checked_upper += 1
    paths.update([r["source_path"], *r["result_sources"]])

changed = []
for p in sorted(paths):
    expected = original["source_file_sha256"].get(p)
    actual = hashlib.sha256(Path(p).read_bytes()).hexdigest()
    if expected != actual:
        changed.append({"path": p, "expected": expected, "actual": actual})
assert not changed, changed

groups_checked = 0
for typ, orient in [
    ("quoted_patterns", False), ("quoted_line_water", False),
    ("upper_patterns", True), ("upper_by_league", True),
    ("upper_patterns_balanced", True), ("upper_patterns_current_line", True),
    ("upper_patterns_water_change", True),
]:
    fields = {
        "quoted_patterns": ["price", "quoted_side_handicap", "water_bucket", "euro_movement", "handicap_movement", "water_movement"],
        "quoted_line_water": ["price", "quoted_side_handicap", "water_bucket"],
        "upper_patterns": ["upper_line_movement", "upper_euro_movement", "upper_water_bucket"],
        "upper_by_league": ["league", "upper_line_movement", "upper_euro_movement", "upper_water_bucket"],
        "upper_patterns_balanced": ["upper_line_movement", "upper_euro_movement", "upper_water_bucket"],
        "upper_patterns_current_line": ["upper_line_movement", "upper_euro_movement", "upper_water_bucket", "upper_handicap"],
        "upper_patterns_water_change": ["upper_line_movement", "upper_euro_movement", "upper_water_bucket", "upper_water_movement"],
    }[typ]
    for cohort, groups in derived[typ].items():
        eligible = [r for r in derived["rows"] if r["cohort"] == cohort and not r["direction_review_required"]]
        if orient:
            eligible = [r for r in eligible if r["quoted_side_handicap"] and not r["line_switched_orientation"]]
        if typ == "upper_patterns_balanced":
            eligible = [r for r in eligible if all(.7 - 1e-8 <= r[k] <= 1.2 + 1e-8 for k in ["quoted_side_hk_water", "opposite_hk_water"])]
        for g in groups:
            found = [r for r in eligible if all(r[f] == g[f] for f in fields)]
            units = {}
            for r in found:
                key = (r["match_id"], r["upper_side"] if orient else r["side"],
                       r["upper_handicap"] if orient else r["quoted_side_handicap"])
                value = r["upper_settlement"] if orient else r["asian_settlement"]
                assert key not in units or units[key] == value
                units[key] = value
            assert len(units) == g["n_match_side_lines"]
            assert len(found) == g["company_rows"]
            counts = Counter(units.values())
            assert all(g["settlements"][n] == counts[n] for n in names)
            groups_checked += 1

verification = {
    "status": "PASS",
    "quoted_decimal_settlements_checked": len(derived["rows"]),
    "upper_lower_decimal_settlements_checked": checked_upper,
    "source_snapshot_and_result_files_sha256_checked": len(paths),
    "group_denominators_and_settlements_checked": groups_checked,
    "source_changes": changed,
    "scope": "arithmetic_and_source_integrity_only_not_predictive_validity",
}
(folder / "movement_verification.json").write_text(json.dumps(verification, ensure_ascii=False, indent=2) + "\n")
print(json.dumps(verification, ensure_ascii=False, indent=2))
