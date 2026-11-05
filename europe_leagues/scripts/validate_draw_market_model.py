"""Build audited bootstrap inputs and evaluate the exact formal draw candidate by day."""

import argparse
import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domain.adjustment_ledger import AdjustmentLedger
from domain.draw_market_model import VERSION, LEAGUES, features, candidate
from domain.prediction_evidence import metrics, parse_time
from domain.prospective_validation import fingerprint
from domain.training_candidates import TrainingCandidateRegistry


def build(evidence, *, observed_inputs=None):
    rows, excluded = [], []
    from result_manager import ResultManager
    manager = ResultManager(str(ROOT))
    facts = {(r["league"], r["match_date"], r["home_team"], r["away_team"]):
             manager._parse_completed_score(r["score_text"]) for r in manager._iter_teams_rows()}
    for path in sorted(evidence.glob("*.json")):
        raw = path.read_bytes()
        if observed_inputs is not None:
            observed_inputs["evidence:" + path.name] = raw
        d = json.loads(raw)
        try:
            captured, kickoff = parse_time(d["captured_at"]), parse_time(d["kickoff_at"])
            if (not captured or not kickoff or captured >= kickoff
                    or not d["metadata_identity_consistent"] or d["schedule_conflict"]
                    or not d["physical_hash_matches"]):
                raise ValueError("uncertified_market_input")
            score = tuple(map(int, d["score"].split("-")))
            if facts.get((d["league"], d["date"], d["home"], d["away"])) != score:
                raise ValueError("score_identity_mismatch")
            snapshot = d["snapshot_payloads"]["audited_market"]
            if str(snapshot["match_id"]) != d["external_id"]:
                raise ValueError("external_identity_mismatch")
            market, values, audit = features(snapshot)
            y = 0 if score[0] > score[1] else 1 if score[0] == score[1] else 2
            rows.append({"id": d["id"], "external_id": d["external_id"],
                         "league": d["league"], "date": d["date"], "y": y,
                         "market": market, "features": values,
                         "baseline": d["formal_probabilities"],
                         "source_sha256": d["source_sha256"],
                         "evidence_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                         "evidence_level": d["evidence_level"],
                         "captured_at": d["captured_at"], "kickoff_at": d["kickoff_at"],
                         "comparison_audit": audit})
        except (KeyError, TypeError, ValueError) as exc:
            excluded.append({"file": path.name, "reason": str(exc)})
    return rows, excluded


def measure(rows, name):
    values = [(r[name], r["y"]) for r in rows]
    picks = [r for r in rows if max(range(3), key=r[name].__getitem__) == 1]
    actual = sum(r["y"] == 1 for r in rows)
    hits = sum(r["y"] == 1 for r in picks)
    return {**metrics(values), "n": len(rows), "draw_picks": len(picks),
            "draw_hits": hits, "actual_draws": actual,
            "draw_precision": hits/len(picks) if picks else None,
            "draw_recall": hits/actual if actual else None}


def validate(rows):
    evaluated = []
    for league in LEAGUES:
        cohort = [r for r in rows if r["league"] == league]
        for day in sorted({r["date"] for r in cohort}):
            for row in (r for r in cohort if r["date"] == day):
                p, diag = candidate(cohort, league=league, cutoff=day,
                                    values=row["features"], baseline=row["baseline"])
                if p is None:
                    continue
                ledger = AdjustmentLedger(dict(zip(("home_win", "draw", "away_win"), row["baseline"])))
                if diag["adjustment_eligible"]:
                    after, entry = ledger.apply(
                        stage="draw_market_model", candidate=dict(zip(("home_win", "draw", "away_win"), p)),
                        source_group="draw_market_model", independent=False,
                        allow_flip=diag["allow_flip"])
                else:
                    after, entry = ledger.current, {"accepted": False, "reason": "pattern_evidence_insufficient"}
                r = {**row, "candidate": p, "formal": list(after.values()),
                     "diagnostic": diag, "ledger": entry}
                assert diag["training_max_date"] < day
                evaluated.append(r)
    summaries = {}
    for league in ("all", *LEAGUES):
        cohort = evaluated if league == "all" else [r for r in evaluated if r["league"] == league]
        rescued = damaged = changed = 0
        for r in cohort:
            before = max(range(3), key=r["baseline"].__getitem__)
            after = max(range(3), key=r["formal"].__getitem__)
            changed += before != after
            rescued += before != r["y"] and after == r["y"]
            damaged += before == r["y"] and after != r["y"]
        summaries[league] = {
            **{n: measure(cohort, n) for n in ("baseline", "market", "candidate", "formal")},
            "changed": changed, "rescued": rescued, "damaged": damaged,
            "net_hits": rescued-damaged,
            "probability_adjustments": sum(r["ledger"]["accepted"] for r in cohort)}
    return evaluated, summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--install-bootstrap", action="store_true")
    parser.add_argument("--register-candidate", action="store_true",
                        help="Register immutable research bootstrap; does not activate models")
    args = parser.parse_args()
    if args.install_bootstrap:
        parser.error("--install-bootstrap retired: activation requires ManifestRegistry; use --register-candidate for research")
    source_inputs = {"producer.py": Path(__file__).read_bytes()}
    rows, excluded = build(args.evidence, observed_inputs=source_inputs)
    if not rows:
        raise RuntimeError("No audited training rows")
    data = {"schema": VERSION, "available_from": "2026-10-28",
            "source": "dated_raw_market_evidence_with_sot_scores",
            "rows": rows, "rows_sha256": fingerprint(rows), "exclusions": excluded}
    args.output.mkdir(parents=True, exist_ok=False)
    evaluated, summaries = validate(rows)
    payload = {"version": VERSION, "training_n": len(rows), "excluded": excluded,
               "generated_at": datetime.now().isoformat(), "by_league": summaries,
               "evaluation_mode": "retrospective_expanding_walk_forward",
               "note": "日期外历史重建；特征发现于10月28日，不能作为独立实战验收。正式模型另受全链路预算与一次改判护栏。"}
    (args.output/"metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    (args.output/"predictions.json").write_text(json.dumps(evaluated, ensure_ascii=False, indent=2))
    (args.output/"training.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    (args.output/"policy.json").write_text(json.dumps({
        "enabled": False, "mode": "research_candidate", "deployment_authorized": False,
        "leagues": list(LEAGUES), "training_sha256": data["rows_sha256"],
        "authorization": "research_only"}, ensure_ascii=False, indent=2))
    fields = ("id", "league", "date", "y", "baseline_draw", "model_draw", "final_draw",
              "before", "after", "pattern_n", "pattern_miss_rate", "ledger_reason")
    with (args.output/"predictions.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for r in evaluated:
            writer.writerow(dict(zip(fields, (
                r["id"], r["league"], r["date"], r["y"], r["baseline"][1],
                r["candidate"][1], r["formal"][1],
                max(range(3), key=r["baseline"].__getitem__),
                max(range(3), key=r["formal"].__getitem__),
                r["diagnostic"]["pattern_n"], r["diagnostic"]["pattern_miss_rate"],
                r["ledger"]["reason"]))))
    if args.register_candidate:
        registry = TrainingCandidateRegistry(ROOT)
        documents = {name: (args.output / name).read_bytes() for name in (
            "training.json", "policy.json", "metrics.json", "predictions.json", "predictions.csv")}
        references = {league: registry.register_research(
            league=league, producer="validate_draw_market_model", artifacts=documents,
            inputs=source_inputs, metadata={
                "version": VERSION, "input_scope": "explicit_market_evidence_only",
                "unbound_inputs": ["result_manager_facts_and_transform_package"]})
            for league in sorted({row["league"] for row in rows})}
        (args.output / "candidate_registration.json").write_text(
            json.dumps(references, ensure_ascii=False, indent=2))
    print(json.dumps(payload, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
