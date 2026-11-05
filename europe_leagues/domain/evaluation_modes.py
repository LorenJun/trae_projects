"""检查点与真实交付资格。未知旧档只进入事后探索。"""
from domain.prediction_evidence import parse_time

MODES = ("LIVE_FROZEN", "ASOF_REPLAY", "POSTHOC_EXPLORATION")
CHECKPOINTS = ("T-7d", "T-3d", "T-24h", "T-6h", "T-1h")


def sample_eligibility(record):
    mode = record.get("mode", "POSTHOC_EXPLORATION")
    reasons = []
    if mode not in MODES:
        reasons.append("invalid_mode")
    as_of, frozen, kickoff = (parse_time(record.get(key)) for key in (
        "run_as_of", "frozen_at", "kickoff"))
    if not all((as_of, frozen, kickoff)) or not as_of <= frozen < kickoff:
        reasons.append("freeze_time_unproven")
    if record.get("checkpoint") not in CHECKPOINTS:
        reasons.append("checkpoint_unregistered")
    if record.get("revoked") or record.get("prediction_blocked"):
        reasons.append("revoked_or_blocked")
    if not (record.get("manifest_gate") or {}).get("passed"):
        reasons.append("manifest_unqualified")
    if mode in ("LIVE_FROZEN", "ASOF_REPLAY") and not record.get("all_evidence_available_as_of"):
        reasons.append("evidence_availability_unproven")
    if mode == "LIVE_FROZEN":
        published, delivered = (parse_time(record.get(key)) for key in ("published_at", "delivered_at"))
        if not all((frozen, published, delivered, kickoff)) or not frozen <= published <= delivered < kickoff:
            reasons.append("delivery_unproven")
    if mode == "POSTHOC_EXPLORATION":
        reasons.append("posthoc_not_certified")
    return {"mode": mode, "checkpoint": record.get("checkpoint"),
            "eligible": not reasons, "reasons": reasons}


def checkpoint_sample(records, *, fixture_id, mode, checkpoint, at):
    """固定检查点选届时最新有效版，选择不接触赛果。"""
    clock = parse_time(at)
    candidates = []
    for record in records:
        if (record.get("fixture_id"), record.get("mode"), record.get("checkpoint")) != (
                fixture_id, mode, checkpoint):
            continue
        when = parse_time(record.get("delivered_at") if mode == "LIVE_FROZEN" else record.get("frozen_at"))
        expiry = parse_time(record.get("expires_at"))
        if not clock or not when or when > clock or (expiry and expiry <= clock):
            continue
        if sample_eligibility(record)["eligible"]:
            candidates.append(record)
    return max(candidates, key=lambda row: (parse_time(row.get("run_as_of")), row.get("revision", 0)),
               default=None)
