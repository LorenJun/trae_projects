"""Canonical, review-only decision evidence; never a prediction feature source."""
from datetime import datetime
import hashlib
import json
from pathlib import Path

SCHEMA = "prematch_decision_v2"
PROB_KEYS = ("final_probabilities", "all_probabilities", "probabilities")


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False, default=_json_default).encode("utf-8")


def _json_default(value):
    if isinstance(value, (datetime, Path)):
        return value.isoformat() if isinstance(value, datetime) else str(value)
    raise TypeError("decision_record_not_json_serializable:" + type(value).__name__)


def build_decision_record(match, status, reason, data, *, snapshot_sha256):
    """Copy the actual decision, never recompute probabilities or missing covers."""
    payload = data if isinstance(data, dict) else {}
    delivered_candidate = (payload.get("production_qualified") is False
                           and payload.get("candidate_delivery_status") == "complete"
                           and bool(payload.get("candidate_trial_refs")))
    blocked = (status != "ok" or not payload
               or (payload.get("prediction_blocked") and not delivered_candidate))
    disposition = ("blocked" if blocked else "candidate"
                   if payload.get("production_qualified") is False else "formal")
    probability_key = next((key for key in PROB_KEYS if payload.get(key)), None)
    modules = [Path(__file__), Path(__file__).with_name("prematch_freeze.py"),
               Path(__file__).with_name("selection_policy.py"),
               Path(__file__).with_name("selection_solver.py"),
               Path(__file__).with_name("selection_decision.py")]
    body = {
        "schema_version": SCHEMA,
        "match": match, "snapshot_sha256": snapshot_sha256,
        "prediction_status": status, "prediction_reason": reason,
        "disposition": disposition,
        "production_qualified": payload.get("production_qualified"),
        "probability_source": probability_key,
        "probabilities": payload.get(probability_key) if probability_key and disposition != "blocked" else None,
        "shadow_probabilities": payload.get(probability_key) if probability_key and disposition == "blocked" else None,
        "selection_policy": payload.get("selection_policy"),
        "selection_policy_present": isinstance(payload.get("selection_policy"), dict),
        "candidate_trial_refs": payload.get("candidate_trial_refs"),
        "decision_code_sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in modules},
        "result": payload,
    }
    # Roundtrip disconnects the immutable evidence from caller-owned dictionaries.
    frozen = json.loads(canonical_bytes(body))
    return frozen, hashlib.sha256(canonical_bytes(frozen)).hexdigest()
