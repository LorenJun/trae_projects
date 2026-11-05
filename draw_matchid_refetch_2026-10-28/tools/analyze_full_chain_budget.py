"""Explain candidate draw selection losses under the existing migration budget."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with gzip.open(args.output/"full_chain_pressure/latest_la_liga.json.gz", "rt") as stream:
        data = json.load(stream)
    cases, counts = [], Counter()
    for match in data["matches"]:
        arm = match["arms"]["after"]
        audit = arm["context_audit"]
        model = audit.get("draw_market_model") or {}
        ledger = audit.get("adjustment_ledger") or {}
        entry = model.get("adjustment_ledger") or {}
        baseline = ledger.get("baseline") or {}
        candidate = model.get("probabilities") or {}
        final = arm["core"]["final_probabilities"]
        if not baseline or not candidate:
            continue
        budget = float(ledger["migration_budget"])
        needed = max(0., (max(baseline["home_win"], baseline["away_win"])-baseline["draw"])/2,
                     sum(baseline.values())/3-baseline["draw"])
        candidate_draw = max(candidate, key=candidate.get) == "draw"
        final_draw = max(final, key=final.get) == "draw"
        r = match["record"]
        actual_draw = len(set(r["actual"].split("-"))) == 1
        case = {"record": r, "baseline": baseline, "candidate": candidate,
                "final": final, "migration_budget": budget,
                "minimum_migration_to_tie_draw_top1": needed,
                "draw_top1_reachable_with_budget": needed <= budget,
                "candidate_draw_top1": candidate_draw, "final_draw_top1": final_draw,
                "candidate_adjustment_eligible": model.get("adjustment_eligible"),
                "ledger_entry": entry, "actual_draw": actual_draw}
        cases.append(case)
        counts["model_available"] += 1
        counts["candidate_draw_top1"] += candidate_draw
        counts["candidate_draw_but_final_not"] += candidate_draw and not final_draw
        counts["baseline_draw_unreachable"] += needed > budget
        counts["actual_draw_baseline_unreachable"] += actual_draw and needed > budget
        counts["candidate_draw_baseline_unreachable"] += candidate_draw and needed > budget
        counts["candidate_draw_but_final_not_actual_draw"] += candidate_draw and not final_draw and actual_draw
    payload = {"counts": dict(counts), "cases": cases,
               "interpretation": "Minimum migration to a draw tie under the baseline simplex;"
               " transfer from both sides if both lead. Strict top1 requires additional epsilon."
               " League guards can further constrain a reachable draw.",
               "policy_changed": False}
    (args.output/"full_chain_budget_diagnosis.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2))
    print(json.dumps(payload["counts"]))


if __name__ == "__main__":
    main()
