"""Read-only admission of new decision freezes; never upgrades production status."""
from collections import Counter
from math import isfinite
from domain.prediction_evidence import parse_time
from domain.prematch_freeze import identity_binding
from domain.selection_decision import sha, verified
from domain.market_quality import assess_full_real_market


def evaluate(record, *, minimum_minutes, maximum_minutes):
    if not (isfinite(minimum_minutes) and isfinite(maximum_minutes)
            and 0 <= minimum_minutes <= maximum_minutes):
        raise ValueError("freeze_evaluation_window_invalid")
    if (not isinstance(record, dict) or any(not isinstance(record.get(k) or {}, dict)
            for k in ("decision", "input_binding", "snapshot", "match"))):
        return {"eligible": False, "errors": ["invalid_evidence_structure"],
                "actual_minutes_to_kickoff": None, "match_id": None,
                "decision_sha256": None, "production_qualification_granted": False}
    errors = []
    decision = record.get("decision") or {}
    binding = record.get("input_binding") or {}
    if record.get("schema_version") != "prematch_decision_v3":
        errors.append("legacy_schema_not_admitted")
    if decision.get("schema_version") != record.get("schema_version"):
        errors.append("decision_schema_conflict")
    if record.get("decision_sha256") != sha(decision):
        errors.append("decision_hash_conflict")
    if decision.get("input_binding") != binding or binding.get("bound") is not True:
        errors.append("inference_input_unbound")
    snapshot = record.get("snapshot")
    if binding.get("snapshot_canonical_sha256") != sha(snapshot):
        errors.append("snapshot_canonical_hash_conflict")
    if not assess_full_real_market(snapshot or {})["passed"]:
        errors.append("three_markets_missing")
    import hashlib
    import json
    raw = record.get("snapshot_raw_utf8")
    if (not isinstance(raw, str) or hashlib.sha256(raw.encode()).hexdigest() != record.get("snapshot_sha256")
            or decision.get("snapshot_sha256") != record.get("snapshot_sha256")):
        errors.append("snapshot_raw_hash_conflict")
    else:
        try:
            if json.loads(raw) != snapshot:
                errors.append("snapshot_raw_content_conflict")
        except ValueError:
            errors.append("snapshot_raw_content_invalid")
    payload = decision.get("result") or {}
    if not isinstance(payload, dict):
        return {"eligible": False, "errors": errors + ["invalid_decision_result"],
                "actual_minutes_to_kickoff": None,
                "match_id": record["match"].get("match_id"),
                "decision_sha256": record.get("decision_sha256"),
                "production_qualification_granted": False}
    if (decision.get("selection_policy") != payload.get("selection_policy")
            or decision.get("probabilities") != record.get("probabilities")
            or decision.get("probability_source") not in (
                "final_probabilities", "all_probabilities", "probabilities")
            or decision.get("probabilities") != payload.get(decision.get("probability_source"))):
        errors.append("decision_projection_conflict")
    if decision.get("match") != record.get("match"):
        errors.append("decision_match_conflict")
    if any(decision.get(k) != record.get(k) for k in ("prediction_status", "prediction_reason")):
        errors.append("decision_status_conflict")
    if (decision.get("production_qualified") != payload.get("production_qualified")
            or decision.get("candidate_trial_refs") != payload.get("candidate_trial_refs")
            or decision.get("prediction_status") != "ok"
            or decision.get("disposition") != (
                "candidate" if payload.get("production_qualified") is False else "formal")
            or (payload.get("prediction_blocked")
                and not (payload.get("candidate_delivery_status") == "complete"
                         and payload.get("production_qualified") is False))):
        errors.append("decision_disposition_conflict")
    try:
        selection = verified(payload)
        if not selection or selection["snapshot_canonical_sha256"] != sha(snapshot):
            errors.append("selection_decision_missing_or_unbound")
        if decision.get("disposition") not in ("formal", "candidate"):
            errors.append("blocked_not_evaluable")
        kickoff, frozen, captured = (parse_time(record[k]) for k in (
            "kickoff", "frozen_at", "snapshot_captured_at"))
        if parse_time(record["match"]["kickoff"]) != kickoff:
            errors.append("kickoff_projection_conflict")
        started = parse_time(binding["run_started_at"])
        minutes = (kickoff - frozen).total_seconds() / 60
        if not (started <= captured <= frozen < kickoff and minimum_minutes <= minutes <= maximum_minutes):
            errors.append("actual_freeze_window_conflict")
        if parse_time(snapshot["captured_at"]) != captured:
            errors.append("capture_time_conflict")
        match = dict(record["match"], kickoff=kickoff)
        if not all(identity_binding(snapshot, match, payload, binding["provenance"]).values()):
            errors.append("identity_conflict")
        if binding["provenance"].get("inference_as_of"):
            inference = parse_time(binding["provenance"]["inference_as_of"])
            if not captured <= inference <= frozen:
                errors.append("inference_time_conflict")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        errors.append("invalid_evidence:" + str(exc))
        minutes = None
    return {"eligible": not errors, "errors": errors, "actual_minutes_to_kickoff": minutes,
            "match_id": (record.get("match") or {}).get("match_id"),
            "decision_sha256": record.get("decision_sha256"),
            "production_qualification_granted": False}


def evaluate_queue(records, *, minimum_minutes, maximum_minutes):
    if not (isfinite(minimum_minutes) and isfinite(maximum_minutes)
            and 0 <= minimum_minutes <= maximum_minutes):
        raise ValueError("freeze_evaluation_window_invalid")
    rows = []
    for record in records:
        try:
            row = evaluate(record, minimum_minutes=minimum_minutes, maximum_minutes=maximum_minutes)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            row = {"eligible": False, "errors": ["invalid_evidence:" + str(exc)],
                   "match_id": None, "decision_sha256": None,
                   "actual_minutes_to_kickoff": None, "production_qualification_granted": False}
        rows.append(row)
    counts = Counter(r["match_id"] for r in rows if r["eligible"])
    for row in rows:
        if row["eligible"] and counts[row["match_id"]] > 1:
            row["eligible"] = False
            row["errors"].append("duplicate_target_requires_preregistered_selection")
    return {"schema": "decision_freeze_admission_v1",
            "window_minutes": [minimum_minutes, maximum_minutes],
            "records": rows, "total": len(rows), "eligible": sum(r["eligible"] for r in rows),
            "production_qualification_granted": False, "accuracy_improvement_claimed": False}
