"""Observe fixed layer restoration on prematch-only, prior-day league folds."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from domain import league_market_runtime as runtime
from domain.league_increment_audit import compose_trace
from domain.prediction_evidence import parse_time
from domain.market_quality import assess_full_real_market


def main(out):
    if out.exists() or not out.parent.is_dir():
        raise ValueError("increment_output_invalid")
    queues = runtime.source_rows(ROOT.parent)
    allowed = {r["id"] for r in queues["market"]
               if parse_time(r["market_snapshot"]["captured_at"]) < parse_time(r["kickoff"])
               and assess_full_real_market(r["market_snapshot"])["passed"]}
    queues = {name: [r for r in rows if r["id"] in allowed] for name, rows in queues.items()}
    weak = {r["id"]: r for r in queues["weak"]}
    expanded = {r["id"]: r for r in queues["rolling"]}
    rows, folds, excluded = [], [], []
    for league, day in sorted({(r["league"], r["date"]) for r in queues["market"]}):
        if (not any(r["league"] == league and r["date"] < day for r in queues["market"])
                or (league == "bundesliga" and sum(r["league"] == league and r["date"] < day
                                                  for r in queues["native"]) < 12)):
            excluded.extend({"id": r["id"], "league": league, "date": day,
                             "reason": "insufficient_prior_prematch_training_window"}
                            for r in queues["market"] if (r["league"], r["date"]) == (league, day))
            continue
        models = runtime.fit_models(queues, league, day)
        training = models["training_ids"]
        for name, ids in training.items():
            if not all(r["league"] == league and r["date"] < day
                       for r in queues[name] if r["id"] in ids):
                raise ValueError("increment_training_fold_conflict")
        targets = [r for r in queues["market"] if (r["league"], r["date"]) == (league, day)]
        folds.append({"league": league, "date": day, "training_ids": training,
                      "target_ids": [r["id"] for r in targets]})
        for feature in targets:
            mid = feature["id"]
            trace = compose_trace(feature, weak[mid], expanded[mid], models)
            rows.append({"id": mid, "league": league, "date": day, "trace": trace})
        print(f"{league} {day}: {len(targets)} audited", flush=True)
    if len(rows)+len(excluded) != len(allowed) or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("increment_denominator_conflict")
    result = {"schema": "prematch_increment_diagnostics_v1", "status": "PASS",
              "rows": rows, "folds": folds, "excluded_coldstart": excluded,
              "summary": {"rows": len(rows), "folds": len(folds),
                          "restorations": sum(r["trace"]["restorations"] for r in rows),
                          "maximum_probability_error": max(r["trace"]["maximum_probability_error"] for r in rows)},
              "models": "fixed_recipe_refitted_on_prematch_only_prior_day_same_league",
              "expanded_features": "immutable_prior_day_research_inputs_not_live_acceptance",
              "production_activation": False, "accuracy_improvement_claimed": False,
              "source_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (
                  ROOT.parent/"fotmob_market_score_verified_2026-11-02/training_rows.json",
                  ROOT.parent/"league_rolling_state_increment_2026-11-02/input_rows.json",
                  ROOT/"domain/league_market_runtime.py", ROOT/"domain/league_increment_audit.py")}}
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(result["summary"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    main(parser.parse_args().output.resolve())
