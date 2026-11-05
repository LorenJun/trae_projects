"""Identity-bound draw-stage evidence, separate from reconstructed research states."""

from datetime import date

from domain.adjustment_ledger import AdjustmentLedger, OUTCOME_KEYS
from domain.prospective_validation import fingerprint

VERSION = "draw_stage_state_v1"


def capture(ledger, *, league, match_id, match_date, baseline, locked=False,
            flip_permission=True, source="certified_prematch_freeze", identity_key="id"):
    payload = {
        "version": VERSION, "league": league, "match_id": str(match_id),
        "match_date": str(match_date)[:10], "source": source,
        "identity_key": identity_key,
        "baseline": list(baseline), "ledger": ledger.snapshot(exact=True),
        "experience_gate_locked": bool(locked), "flip_permission": flip_permission,
    }
    payload["sha256"] = fingerprint(payload)
    return payload


def restore(row, *, evidence_mode="certified"):
    if evidence_mode not in ("certified", "research"):
        raise ValueError("invalid_draw_evidence_mode")
    state = row.get("validation_state")
    if not isinstance(state, dict):
        raise ValueError("missing_draw_validation_state")
    body = {k: v for k, v in state.items() if k != "sha256"}
    if state.get("version") != VERSION or fingerprint(body) != state.get("sha256"):
        raise ValueError("draw_validation_state_integrity_mismatch")
    date.fromisoformat(state["match_date"])
    if state["identity_key"] not in ("id", "external_id"):
        raise ValueError("invalid_draw_identity_key")
    if (state["league"], state["match_date"], state["match_id"]) != (
            row["league"], row["date"], str(row[state["identity_key"]])):
        raise ValueError("draw_validation_state_identity_mismatch")
    allowed = {"certified_prematch_freeze"} if evidence_mode == "certified" else {
        "certified_prematch_freeze", "dated_reconstruction"}
    if state["source"] not in allowed:
        raise ValueError("draw_validation_state_not_certified")
    if evidence_mode == "certified" and row.get("execution_state_sha256") != state["sha256"]:
        raise ValueError("draw_validation_state_not_execution_bound")
    permission = state["flip_permission"]
    if not isinstance(permission, bool) and permission != "draw_only":
        raise ValueError("invalid_draw_flip_permission")
    if not isinstance(state["experience_gate_locked"], bool):
        raise ValueError("invalid_experience_gate_state")
    ledger = AdjustmentLedger.from_snapshot(state["ledger"])
    for i, key in enumerate(OUTCOME_KEYS):
        if abs(float(row["baseline"][i]) - ledger.current[key]) > 3e-6 \
                or abs(float(state["baseline"][i]) - ledger.current[key]) > 3e-6:
            raise ValueError("draw_validation_state_baseline_mismatch")
    return ledger, state
