"""Fixed incremental NLL model using only prior native league rest/load."""
import argparse
import copy
from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research.research_complete_chain_oof import joint_vector, joint_fit, load, digest
import scripts.research.research_complete_chain_oof as chain
from scripts.research_change_three_seasons import save
from scripts.research_change_direction import summarize


def rest_vector(raw, target):
    days, counts = [], []
    for team in (target["home_id"], target["away_id"]):
        past = [r for r in raw if r["league"] == target["league"] and
                r["date"] < target["date"] and team in (r["home_id"], r["away_id"])]
        assert past
        gap = [(date.fromisoformat(target["date"])-date.fromisoformat(r["date"])).days for r in past]
        days.append(min(30, min(gap)))
        counts.append(sum(v <= 14 for v in gap))
    return days+[days[0]-days[1]]+counts+[counts[0]-counts[1]]


def run(work):
    out = work/"complete_chain_oof_2026-11-01"
    assert load(out/"status.json")["status"] == "research_complete"
    raw = load(out/"raw.json")
    rows = load(out/"oof.json")
    for r in rows:
        r["league_rest_load"] = rest_vector(raw, r)
    original = chain.joint_vector
    chain.joint_vector = lambda r: joint_vector(r)+r["league_rest_load"]
    results, folds, mutations = [], [], 0
    try:
        for day, league in sorted({(r["date"], r["league"]) for r in rows if r["reference_target"]}):
            past = [r for r in rows if r["date"] < day and r["league"] == league and r["eligible"]]
            today = [r for r in rows if r["date"] == day and r["league"] == league and r["reference_target"]]
            p, _ = joint_fit(past, today, "NLL")
            if not any(f["league"] == league for f in folds):
                changed = copy.deepcopy(raw)
                for r in changed:
                    if r["date"] >= day:
                        r.update(goals=[80, 90], xg=[30., 40.], label=2)
                assert [rest_vector(changed, r) for r in today] == [r["league_rest_load"] for r in today]
                mutations += 1
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in today]})
            for r, probability in zip(today, p):
                results.append({**r, "arms": {"complete_chain": r["arms"]["complete_chain"],
                    "joint_NLL": r["arms"]["joint_NLL"], "joint_Brier": r["arms"]["joint_Brier"],
                    "joint_NLL_league_rest": probability}})
            print(day, league, len(results), "rest increment", flush=True)
    finally:
        chain.joint_vector = original
    save(out/"rest_increment_predictions.json", results)
    save(out/"rest_increment_summary.json", summarize(results, list(results[0]["arms"])))
    save(out/"rest_increment_verification.json", {
        "status": "PASS", "target_rows": len(results), "folds": folds,
        "future_outcome_mutations": mutations,
        "source_hashes": {str(p): digest(p) for p in (Path(__file__), out/"oof.json", out/"raw.json")},
        "load_scope": "native_league_only_no_European_or_domestic_cup_matches",
        "fixed_before_evaluation": True, "production_activation": False})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    run(p.parse_args().work.resolve())
