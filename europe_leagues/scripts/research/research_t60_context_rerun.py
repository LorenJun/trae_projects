"""Rerun real T60 admission and fixed-baseline comparisons without simulated lineups."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys
from urllib.parse import urlparse

APP = Path(__file__).resolve().parents[2]
WORK = APP.parent
sys.path.insert(0, str(APP))
from collectors.fotmob_prematch import Capture, AccessBlocked
from domain.fotmob_history import fixtures, league_url
from domain.fotmob_history import LEAGUES
from domain.prediction_evidence import parse_time
from domain.market_chain import assess_current_market
from domain.selection_policy import build_selection_policy
from runtime.paths import current_season
from storage.revisions import RevisionRepository, digest
from collectors.aliasing import normalize_team_name, load_team_alias_map
from okooo_live_snapshot import extract_current_odds

ALIASES = load_team_alias_map(str(APP))

RULE = {
    "schema": "t60_context_rerun_v1", "actual_lineup_window_seconds": [0, 3600],
    "lower_bound_exclusive": True, "upper_bound_inclusive": True,
    "preferred_collection_window_minutes": [50, 60],
    "predicted_not_confirmed": True, "two_unique_eleven_player_teams_required": True,
    "lineup_capture_and_evidence_registration_before_inference_required": True,
    "inference_and_receipt_freeze_before_kickoff_required": True,
    "use_only_lineup_in_original_bound_snapshot": True,
    "duplicate_receipts": "latest_actual_receipt_per_target_without_label_selection",
    "baseline": "unchanged_original_actual_league_market_probability",
    "historical_baseline": "previous_226_full_combination_date_isolated_baseline",
    "training": "same_league_strictly_prior_beijing_dates_prior_available_labels_only",
    "minimum_prior_samples": 60, "minimum_prior_dates": 10, "minimum_per_class": 5,
    "missing_or_coldstart": "exact_baseline_fallback_no_model_fit",
    "postgame_new_candidate_is_prospective_evidence": False, "production_qualified": False,
}


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def lineup_gate(snapshot, kickoff, as_of):
    l = snapshot.get("阵容") or snapshot.get("lineup") or {}
    k, c, clock = map(parse_time, (kickoff, l.get("captured_at"), as_of))
    errors = []
    if not k or not c or not clock:
        errors.append("missing_lineup_kickoff_or_inference_time")
    else:
        if not 0 < (k-c).total_seconds() <= 3600:
            errors.append("outside_real_T60_window")
        if c > clock or clock >= k:
            errors.append("lineup_not_available_at_prematch_inference")
    if l.get("lineup_type") != "confirmed" or l.get("confirmed") is not True:
        errors.append("not_confirmed_lineup")
    teams = [l.get(s+"_starting_xi") or [] for s in ("home", "away")]
    ids = [str(p.get("player_id") or "") for team in teams for p in team]
    if (any(len(team) != 11 for team in teams) or len(set(ids)) != 22
            or any(not i.isdigit() or int(i) <= 0 for i in ids)):
        errors.append("incomplete_or_duplicate_player_ids")
    proof = snapshot.get("identity_proof") or {}
    league = snapshot.get("league_code") or snapshot.get("league") or ""
    source_names = l.get("source_teams") or []
    normalized = [normalize_team_name(league, name, ALIASES) for name in source_names]
    expected_names = [normalize_team_name(league, snapshot.get(s+"_team"), ALIASES)
                      for s in ("home", "away")]
    if (str(l.get("match_id") or "") != str(snapshot.get("match_id") or "")
            or parse_time(proof.get("kickoff_at")) != k
            or normalized != expected_names):
        errors.append("lineup_target_identity_conflict")
    return {"passed": not errors, "errors": errors, "captured_at": l.get("captured_at"),
            "minutes_to_kickoff": (k-c).total_seconds()/60 if k and c else None,
            "confirmation_basis": l.get("confirmation_basis"),
            "lineup_type": l.get("lineup_type")}


def metrics(rows, key):
    if not rows:
        return None
    answer = {"rows": len(rows), "top1_hits": 0, "top2_hits": 0, "NLL": 0., "Brier": 0.}
    for r in rows:
        p, y = r[key], r["label"]
        order = sorted(range(3), key=lambda i:(-p[i], i))
        answer["top1_hits"] += order[0] == y
        answer["top2_hits"] += y in order[:2]
        answer["NLL"] -= math.log(p[y])
        answer["Brier"] += sum((v-(i == y))**2 for i, v in enumerate(p))
    for key in ("NLL", "Brier"):
        answer[key] /= len(rows)
    answer["top1_accuracy"] = answer["top1_hits"]/len(rows)
    answer["top2_coverage"] = answer["top2_hits"]/len(rows)
    return answer


def run(output, results_from=None):
    output = Path(output)
    output.mkdir(exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    write(output/"registration.json", {"rule": RULE, "registered_at": started,
          "source_sha256": sha(__file__), "parameter_search": False})
    repo = RevisionRepository(APP)
    raw = repo.list_records("raw_market_capture")
    actual = repo.list_records("league_market_inference_receipt")
    # Freeze the database view before fetching labels.
    write(output/"ledger_inventory.json", {
        "raw_capture_refs": [{k:r[k] for k in ("record_id", "payload_hash", "recorded_at")} for r in raw],
        "actual_receipts": actual, "read_at": datetime.now(timezone.utc).isoformat()})
    raw_inventory = []
    for r in raw:
        s = r["payload"]["payload"]
        l = s.get("阵容") or {}
        gate = lineup_gate(s, (s.get("identity_proof") or {}).get("kickoff_at"),
                           l.get("captured_at"))
        raw_inventory.append({"record_id": r["record_id"], "recorded_at": r["recorded_at"],
                              "match_id": s.get("match_id"), "gate": gate})
    write(output/"raw_lineup_admission.json", raw_inventory)
    latest = {}
    for r in sorted(actual, key=lambda r:r["recorded_at"]):
        latest[r["payload"]["calculated"]["target"]["id"]] = r
    rows = []
    for r in latest.values():
        p, inputs = r["payload"], r["payload"]["inputs"]
        target, s = p["calculated"]["target"], inputs["snapshot"]
        gate = lineup_gate(s, target["kickoff"], inputs["as_of"])
        errors = list(gate["errors"])
        k, clock, frozen = map(parse_time, (target["kickoff"], inputs["as_of"], r["recorded_at"]))
        if not all((k, clock, frozen)) or not clock <= frozen < k:
            errors.append("receipt_frozen_at_or_after_kickoff")
        market = assess_current_market(s, as_of=inputs["as_of"])
        if not market["passed"]:
            errors.extend(market["errors"])
        ref = s.get("evidence_record") or {}
        evidence = repo.get_record(ref.get("record_id", ""))
        if (not evidence or evidence["kind"] != "market_evidence"
                or evidence["payload_hash"] != ref.get("payload_hash")):
            errors.append("snapshot_evidence_reference_invalid")
        else:
            ep = evidence["payload"]
            if not ep.get("verified") or not all(parse_time(ep.get(t)) and
                   parse_time(ep[t]) <= clock for t in ("first_seen_at", "available_at")):
                errors.append("market_evidence_not_available_at_inference")
            if parse_time(evidence["recorded_at"]) > clock:
                errors.append("market_evidence_registered_after_inference")
            evidence_lineup = extract_current_odds(ep.get("payload") or {}).get("阵容")
            if evidence_lineup != s.get("阵容"):
                errors.append("receipt_lineup_differs_from_market_evidence")
        if inputs.get("identity", {}).get("passed") is not True:
            errors.append("actual_target_identity_unverified")
        probabilities = p["calculated"]["probabilities"]
        if (len(probabilities) != 3 or any(not math.isfinite(v) or v <= 0 for v in probabilities)
                or abs(sum(probabilities)-1) > 1e-9):
            raise ValueError("original_baseline_probability_invalid")
        rows.append({"id": target["id"], "league": target["league"], "date": target["date"],
                     "target": target, "receipt_id": r["record_id"], "as_of": inputs["as_of"],
                     "kickoff": target["kickoff"], "snapshot": s, "baseline": probabilities,
                     "candidate": list(probabilities), "lineup_gate": gate,
                     "eligible": not errors, "exclusion_reasons": errors, "label": None})
    old_results_path = WORK/"decision_design_20261107/market_process_verified_results.json"
    old = json.loads(old_results_path.read_text())
    old_results = {r["id"]:r for r in old["rows"] if r.get("fact")}
    source_outcomes = {}
    if results_from:
        archive = Path(results_from)/"current_native_results"
        sources = json.loads((archive/"sources.json").read_text())
        for league in sorted({r["league"] for r in rows}):
            candidates = [s for s in sources if s.get("http_status") == 200 and
                          urlparse(s["url"]).path.startswith("/leagues/"+str(LEAGUES[league][0])+"/")]
            if len(candidates) != 1:
                raise ValueError("immutable_result_source_missing_or_ambiguous")
            source = dict(candidates[0], raw_root=str(archive))
            body = gzip.decompress((archive/source["raw_file"]).read_bytes())
            if hashlib.sha256(body).hexdigest() != source["sha256"]:
                raise ValueError("immutable_result_raw_hash_conflict")
            source_outcomes[league] = ({r["native_event_id"]:r for r in
                fixtures(body, league, current_season().split("-")[0])}, source)
        write(output/"result_archive_reference.json", {"root": str(archive),
              "sources_sha256": sha(archive/"sources.json"), "new_capture_claimed": False})
    else:
        capture = Capture(output/"current_native_results")
        try:
            for league in sorted({r["league"] for r in rows}):
                try:
                    _, source = capture.fetch(league_url(league, current_season().split("-")[0]))
                    body = gzip.decompress((capture.root/source["raw_file"]).read_bytes())
                    source_outcomes[league] = ({r["native_event_id"]:r for r in
                        fixtures(body, league, current_season().split("-")[0])}, source)
                except AccessBlocked:
                    raise
                except (ValueError, KeyError, TypeError) as exc:
                    source_outcomes[league] = {"error": str(exc)}
        except AccessBlocked as exc:
            write(output/"result_access_block.json", {"error": str(exc), "batch_stopped": True})
        finally:
            capture.session.close()
            write(capture.root/"sources.json", capture.sources)
    for r in rows:
        bundle = source_outcomes.get(r["league"])
        if not isinstance(bundle, tuple):
            r["result_reason"] = "current_result_capture_failed"
            continue
        found = bundle[0].get(r["id"].split(":")[1])
        expected = r["target"]
        if (not found or found["status"] != "finished" or not found.get("score")
                or parse_time(found["kickoff"]) != parse_time(r["kickoff"])
                or [found["teams"][s]["team_id"] for s in ("home", "away")] !=
                    [expected[s+"_id"] for s in ("home", "away")]):
            r["result_reason"] = "result_missing_unfinished_or_identity_time_conflict"
            continue
        home, away = found["score"]["home"], found["score"]["away"]
        r["label"] = 0 if home > away else 2 if away > home else 1
        r["result"] = {"fixture": found, "source": bundle[1], "known_before_rerun": r["id"] in old_results}
        r["label_available_at"] = (old["observed_at"] if r["id"] in old_results
                                    else bundle[1]["captured_at"])
    folds = []
    for r in rows:
        prior = [q for q in rows if q["eligible"] and q["label"] is not None and
                 q["league"] == r["league"] and q["date"] < r["date"] and
                 parse_time(q["label_available_at"]) < parse_time(r["as_of"])]
        counts = Counter(q["label"] for q in prior)
        trainable = (len(prior) >= RULE["minimum_prior_samples"]
                     and len({q["date"] for q in prior}) >= RULE["minimum_prior_dates"]
                     and all(counts[i] >= RULE["minimum_per_class"] for i in range(3)))
        if trainable:
            raise ValueError("training_gate_reached_requires_registered_lineup_model_design")
        r["candidate_mode"] = "baseline_fallback_training_coldstart" if r["eligible"] else "baseline_fallback_unqualified"
        r["prior_eligible_training_ids"] = [q["id"] for q in prior]
        folds.append({"id": r["id"], "league": r["league"], "date": r["date"],
                      "prior_ids": r["prior_eligible_training_ids"], "trainable": False})
        view = {"league": r["league"], "market_snapshot": r["snapshot"],
                "final_probabilities": dict(zip(("home_win", "draw", "away_win"), r["baseline"]))}
        policy = build_selection_policy(view)
        r["baseline_selection"] = policy.get("selection_codes")
        r["candidate_selection"] = r["baseline_selection"]
    eligible = [r for r in rows if r["eligible"] and r["label"] is not None]
    all_scored = [r for r in rows if r["label"] is not None]
    baseline_path = WORK/"decision_design_20261107/xg_conditional_increment_20261107.json"
    historical = json.loads(baseline_path.read_text())["rows"]
    historical_stats = metrics(historical, "baseline")
    historical_cost = sum(r["scores"]["baseline"]["cost"] for r in historical)
    historical_cover = sum(r["scores"]["baseline"]["cover"] for r in historical)
    def comparison(group):
        return {"baseline": metrics(group, "baseline"), "candidate": metrics(group, "candidate"),
                "nonzero_corrections": 0, "models_fitted": 0,
                "interpretation": "exact_coldstart_fallback_not_candidate_efficacy"}
    summary = {
        "status": "admission_and_fallback_rerun_complete_no_trainable_increment",
        "raw_market_records": len(raw), "raw_T60_lineup_candidates": sum(r["gate"]["passed"] for r in raw_inventory),
        "raw_T60_unique_match_ids": len({r["match_id"] for r in raw_inventory if r["gate"]["passed"]}),
        "actual_receipts": len(actual), "unique_actual_targets": len(rows),
        "eligible_actual_T60_targets": sum(r["eligible"] for r in rows),
        "eligible_T60_scored": len(eligible),
        "exclusions": dict(Counter(e for r in rows for e in r["exclusion_reasons"])),
        "actual_T60_comparison": comparison(eligible),
        "all_actual_scored_fallback": comparison(all_scored),
        "historical_226_baseline_reference": historical_stats,
        "historical_protection_reference": {"covered": historical_cover, "directions": historical_cost},
        "historical_reference_is_T60_model_evidence": False,
        "unseen_future_candidate_scored": 0, "production_qualified": False,
        "accuracy_improvement_claimed": False, "finished_at": datetime.now(timezone.utc).isoformat()}
    write(output/"rows.json", rows)
    write(output/"folds.json", folds)
    write(output/"summary.json", summary)
    write(output/"manifest.json", {"rule_sha256": digest(RULE),
        "source_sha256": sha(__file__), "source_inputs": {str(p):sha(p) for p in (old_results_path, baseline_path)},
        "artifact_sha256": {p.name:sha(p) for p in output.glob("*.json")},
        "production_qualified": False})
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--results-from", help="Reuse this run's immutable current-result raw evidence")
    args = parser.parse_args()
    run(args.output, args.results_from)
