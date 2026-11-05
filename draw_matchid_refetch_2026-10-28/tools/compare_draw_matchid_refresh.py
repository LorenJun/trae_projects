"""Compare historical refetches to immutable prematch quotes company by company."""

import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[2]/"europe_leagues"
sys.path.insert(0, str(ROOT))
from domain.draw_research import euro
from domain.market_water import normalize_water_pair

MARKETS = {"欧赔": ("home", "draw", "away"),
           "亚值": ("handicap_value", "home_water", "away_water"),
           "大小球": ("line", "over", "under")}


def companies(block):
    if not isinstance(block, dict):
        return {}
    groups = {}
    for r in block.get("companies") or []:
        c = r.get("company")
        if c and c not in ("9均", "99家平均"):
            groups.setdefault(c, []).append(r)
    # Duplicate names cannot certify company identity.
    return {c: rows[0] for c, rows in groups.items() if len(rows) == 1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with gzip.open(args.inputs, "rt") as stream:
        jobs = {str(j["record"]["external_match_id"]): j for j in json.load(stream)["jobs"]}
    manifest = json.loads((args.output/"fetch_manifest.json").read_text())
    details, comparisons = [], []
    for item in manifest["matches"]:
        if not item.get("path"):
            continue
        path = Path(item["path"])
        if not path.is_absolute():
            path = ROOT/path
        assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
        new = json.loads(path.read_text())
        old = jobs[str(item["record"]["external_match_id"])]["after"]
        info = {"record": item["record"], "fetch_status": item["status"],
                "refetch_captured_at": new.get("captured_at"),
                "original_captured_at": item["record"].get("captured_at"),
                "original_prematch": item["record"].get("prematch_capture"),
                "independent_refetch_identity": item["independent_identity_verified"],
                "markets": {}, "refetch_training_eligible": False}
        for name, keys in MARKETS.items():
            a, b = companies(old.get(name)), companies(new.get(name))
            common = sorted(set(a)&set(b))
            values, comparable, euro_changes = [], 0, []
            for c in common:
                for phase in ("initial", "final"):
                    left, right = a[c].get(phase), b[c].get(phase)
                    if not isinstance(left, dict) or not isinstance(right, dict):
                        continue
                    row = {"match_id": new["match_id"], "league": item["record"]["league"],
                           "date": item["record"]["date"], "market": name,
                           "company": c, "phase": phase, "comparable": False}
                    try:
                        if name == "欧赔":
                            oldp, newp = euro(left), euro(right)
                            row["draw_probability_delta"] = newp[1]-oldp[1]
                            lv, rv = {k: float(left[k]) for k in keys}, {k: float(right[k]) for k in keys}
                            row["comparable"] = True
                            if phase == "final":
                                euro_changes.append(newp[1]-oldp[1])
                        else:
                            line_key, *water_keys = keys
                            line_old, line_new = float(left[line_key]), float(right[line_key])
                            lv, rv = {line_key: line_old}, {line_key: line_new}
                            declared = all(x.get("format") or x.get("water_format") for x in (left, right))
                            lp, rp = normalize_water_pair(left, water_keys), normalize_water_pair(right, water_keys)
                            if declared and lp["available"] and rp["available"] and lp["format"] == rp["format"]:
                                lv.update({k: lp[k+"_decimal"] for k in water_keys})
                                rv.update({k: rp[k+"_decimal"] for k in water_keys})
                                row["comparable"] = line_old == line_new
                                row["water_reason"] = "same_line_same_format" if row["comparable"] else "line_changed"
                            else:
                                row["water_reason"] = "unknown_or_different_water_format"
                            row["line_delta"] = line_new-line_old
                        if not all(math.isfinite(v) for v in (*lv.values(), *rv.values())):
                            raise ValueError("nonfinite quote")
                        row.update(original=lv, refetch=rv,
                                   deltas={k: rv[k]-lv[k] for k in lv})
                        row["changed"] = any(abs(v) > 1e-8 for v in row["deltas"].values())
                        comparable += bool(row["comparable"])
                        values.append(row)
                        details.append(row)
                    except (ValueError, TypeError, KeyError):
                        continue
            info["markets"][name] = {
                "original_company_n": len(a), "refetch_company_n": len(b),
                "common_company_n": len(common), "new_companies": sorted(set(b)-set(a)),
                "removed_companies": sorted(set(a)-set(b)), "paired_phase_n": len(values),
                "comparable_phase_n": comparable, "changed_phase_n": sum(v["changed"] for v in values),
                "median_same_company_final_draw_probability_delta": median(euro_changes) if euro_changes else None}
        comparisons.append(info)
    payload = {"comparisons": comparisons, "counts": manifest["counts"],
               "company_phase_rows": len(details),
               "changed_company_phase_rows": sum(r["changed"] for r in details),
               "changed_comparable_rows": sum(r["changed"] and r["comparable"] for r in details),
               "original_sources_unchanged": manifest["original_sources_unchanged"],
               "interpretation": "postmatch_refetch_difference_not_certified_prematch_movement"}
    (args.output/"refetch_comparison.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    (args.output/"company_differences.json").write_text(json.dumps(details, ensure_ascii=False, indent=2))
    fields = ("match_id", "league", "date", "market", "company", "phase", "comparable",
              "changed", "original", "refetch", "deltas", "draw_probability_delta", "water_reason")
    with (args.output/"company_differences.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(details)
    print(json.dumps({k:v for k,v in payload.items() if k != "comparisons"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
