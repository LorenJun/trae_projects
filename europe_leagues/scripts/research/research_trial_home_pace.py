#!/usr/bin/env python3
"""Read-only as-of walk forward and prospective trial home/score calibration audit."""
import argparse
from collections import Counter
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from domain.prediction_evidence import BEIJING
from domain.trial_review_learning import (
    KIND, evaluate, review_is_invalid, review_validation_states)
from domain.lightweight_score_projection import (
    project_lightweight_scores, projected_score_probability)
from storage.revisions import RevisionRepository, digest


def measure(rows, key):
    n = len(rows)
    if not n:
        return {"count": 0}
    outcomes = ("home_win", "draw", "away_win")
    nll = brier = score_nll = home_expected = high_expected = 0.0
    correct = top3 = home_selected = home_correct = 0
    totals_nll = settled_stake = 0.0
    for row in rows:
        values, actual = row[key], row["actual"]
        p, projection = values["probabilities"], values["projection"]
        winner = outcomes[0 if actual[0] > actual[1] else 1 if actual[0] == actual[1] else 2]
        pick = max(outcomes, key=p.__getitem__)
        nll -= math.log(p[winner])
        brier += sum((p[k] - float(k == winner)) ** 2 for k in outcomes)
        correct += pick == winner
        home_selected += pick == "home_win"
        home_correct += pick == winner == "home_win"
        home_expected += p["home_win"]
        score_nll -= math.log(max(projected_score_probability(projection, actual), 1e-300))
        top3 += f"{actual[0]}-{actual[1]}" in [s for s, _ in projection["global_top3"]]
        high_expected += projection["total_goals"]["at_least_four"]
        from domain.totals_settlement import settle_totals
        fit = projection["totals_fit"]
        units = settle_totals(sum(actual), fit["line"], "over")["units"]
        weight = fit["target_over_price_weight"]
        settled_stake += abs(units)
        totals_nll -= (max(units, 0) * math.log(weight)
                       + max(-units, 0) * math.log(1 - weight))
    return {"count": n, "wdl_nll": nll / n, "brier_unscaled": brier / n,
            "first_choice_correct": correct, "home_selected": home_selected,
            "home_selected_correct": home_correct, "expected_home_wins": home_expected,
            "actual_home_wins": sum(r["actual"][0] > r["actual"][1] for r in rows),
            "score_nll": score_nll / n, "score_top3_correct": top3,
            "expected_at_least_four": high_expected,
            "actual_at_least_four": sum(sum(r["actual"]) >= 4 for r in rows),
            "totals_settled_stake": settled_stake,
            "totals_stake_log_loss": totals_nll / settled_stake if settled_stake else None}


def audit(base_dir, *, as_of_time=None):
    repository = RevisionRepository(base_dir)
    from domain.fourteen_market_trial import _beijing_time, verify_trial_freeze_times
    now = _beijing_time(as_of_time) if as_of_time else datetime.now(BEIJING)
    records = [r for r in repository.list_records(KIND) if _beijing_time(r["recorded_at"]) <= now
               and _beijing_time(r["payload"]["available_at"]) <= now]
    states = review_validation_states(repository, now.isoformat())
    groups = {}
    for record in records:
        groups.setdefault(record["entity"], []).append(record)
    first = {}
    for record in records:
        case = record["payload"]
        run = repository.get_record(case["run_reference"]["record_id"])
        if (not run or run["payload_hash"] != case["run_reference"]["payload_hash"]
                or review_is_invalid(repository, record, run, states)
                or len({digest([r["payload"]["teams"], r["payload"]["actual_score"],
                                r["payload"]["kickoff_at"]])
                        for r in groups[record["entity"]]}) != 1):
            continue
        first.setdefault(record["entity"], record)
    rows, rejected_freezes = [], 0
    for record in sorted(first.values(), key=lambda r: r["payload"]["kickoff_at"]):
        case = record["payload"]
        decision = repository.get_record(case["decision_reference"]["record_id"])
        if not decision or decision["payload_hash"] != case["decision_reference"]["payload_hash"]:
            raise ValueError("frozen_decision_reference_invalid")
        frozen = decision["payload"]["result"]
        p, diagnostic = evaluate(
            base_dir, case["frozen_probabilities"], league_code=case["league_code"],
            league_name=case["league_name"], match_date=case["match_date"],
            as_of_time=frozen["timestamp"], match_id=case["match_id"], enabled=True)
        # Baseline recomputation and the candidate share the original inputs;
        # no regenerated feature or today's source is substituted.
        original = project_lightweight_scores(case["frozen_probabilities"],
            case["frozen_line"], case["frozen_over_target"], league_code=case["league_code"])
        from domain.trial_review_learning import bounded_prior_shift
        target = case["frozen_over_target"] + bounded_prior_shift(
            case["frozen_over_target"], diagnostic["requested_over_weight_shift"],
            minimum=.05, maximum=.95)
        projection = project_lightweight_scores(
            p, case["frozen_line"], target, league_code=case["league_code"],
            pace_mixture=diagnostic["calibration"]["pace_mixture"])
        row = {"match_id": case["match_id"], "league_code": case["league_code"],
            "match_date": case["match_date"], "decision_as_of": frozen["timestamp"],
            "case_reference": {k: record[k] for k in ("record_id", "payload_hash")},
            "actual": case["actual_score"], "diagnostic": diagnostic,
            "baseline": {"probabilities": case["frozen_probabilities"], "projection": original},
            "candidate": {"probabilities": p, "projection": projection}}
        # These arms are scored only if actually frozen before this match.
        # Legacy recomputation above remains a labelled research comparison;
        # it is never substituted for an executed challenger.
        validation = frozen.get("trial_validation") or {}
        from domain.trial_validation import POLICY
        if validation.get("policy") == POLICY:
            run = repository.get_record(case["run_reference"]["record_id"])
            try:
                verify_trial_freeze_times(run, decision, decision["payload"]["fixture"], now=now)
            except (ValueError, KeyError, TypeError):
                rejected_freezes += 1
            else:
                for name, values in validation["variants"].items():
                    row["frozen_" + name] = values
        rows.append(row)
    tomorrow = (now + timedelta(days=1)).date().isoformat()
    prospective = []
    for code, name in sorted({(r["payload"]["league_code"], r["payload"]["league_name"])
                              for r in first.values()}):
        p = {"home_win": .55, "draw": .25, "away_win": .20}
        candidate, diagnostic = evaluate(base_dir, p, league_code=code, league_name=name,
            match_date=tomorrow, as_of_time=now.isoformat(), enabled=True)
        prospective.append({"league_code": code, "league_name": name,
            "scenario_only": True, "input_probabilities": p,
            "candidate_probabilities": candidate, "diagnostic": diagnostic})
    return {"schema": "trial_home_pace_walk_forward_v2", "generated_at": now.isoformat(),
            "source_digest": digest(records), "registered_events": len(first),
            "source_by_league": dict(Counter(r["payload"]["league_code"] for r in first.values())),
            "eligible_historical_adjustments": sum(r["diagnostic"]["applied"] for r in rows),
            "baseline": measure(rows, "baseline"), "candidate": measure(rows, "candidate"),
            "by_league": {code: {k: measure([r for r in rows if r["league_code"] == code], k)
                                 for k in ("baseline", "candidate")}
                         for code in sorted({r["league_code"] for r in rows})},
            "production_qualified": False, "validated_improvement": False,
            "rejected_nonprospective_frozen_controls": rejected_freezes,
            "frozen_controls": {
                code: {name: measure([r for r in rows if "frozen_" + name in r
                                     and r["league_code"] == code], "frozen_" + name)
                       for name in ("market", "current", "tail_home", "tail_away")}
                for code in sorted({r["league_code"] for r in rows})},
            "legacy_comparison_semantics": "retrospective_recomputation_not_frozen_challenger",
            "note": "All fit uses strictly prior competition events and real receipt availability. "
                    "Prospective scenarios have no observed outcomes; not accuracy evidence.",
            "rows": rows, "prospective_scenarios": prospective}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.base_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in (
        "registered_events", "eligible_historical_adjustments", "baseline", "candidate",
        "validated_improvement")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
