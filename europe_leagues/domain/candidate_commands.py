"""候选评估命令适配：只接受固定数据请求，输出覆盖与引用，不输出概率。"""
import json
from pathlib import Path

from domain.candidate_execution import CandidatePlanRegistry, MODE
from domain.candidate_evaluation import CandidateEvaluator, certify_candidate
from storage.revisions import RevisionRepository

ACTIONS = ("register", "freeze", "run", "certify", "status")


def candidate_command_response(value):
    """固定控制面投影：内部推理对象即使误传也不进入CLI。"""
    value = value if isinstance(value, dict) else {}
    status = value.get("status")
    if status not in ("OBSERVED", "PREREGISTERED", "FROZEN", "BLOCKED", "CERTIFIED_INTERNAL"):
        status = "BLOCKED"
    output = {"status": status, "mode": MODE, "scope": "internal", "stake_fraction": 0,
              "production_delivery": False, "model_activation_created": False}
    reference = value.get("record")
    if isinstance(reference, dict):
        ref = {key: reference[key] for key in ("record_id", "payload_hash")
               if isinstance(reference.get(key), str)}
        if len(ref) == 2:
            output["record"] = ref
    if isinstance(value.get("fixture_id"), str):
        output["fixture_id"] = value["fixture_id"]
    if isinstance(value.get("reasons"), list):
        import re
        output["reasons"] = [
            reason if isinstance(reason, str) and re.fullmatch(r"[A-Za-z0-9_:.,-]{1,512}", reason)
            else "candidate_request_or_evidence_rejected" for reason in value["reasons"][:20]]
    if status == "OBSERVED":
        counts = value.get("counts") or {}
        output["counts"] = {kind: counts.get(kind, 0) for kind in
                            ("candidate_plan", "candidate_attempt", "candidate_receipt", "candidate_acceptance")
                            if type(counts.get(kind, 0)) is int and counts.get(kind, 0) >= 0}
        states = value.get("attempt_statuses") or {}
        output["attempt_statuses"] = {key: states[key] for key in ("FROZEN", "BLOCKED", "UNKNOWN")
                                     if type(states.get(key)) is int and states[key] >= 0}
        output.update(coverage_qualified=False, model_benefit_verified=False)
    return output


def _reject_constant(value):
    raise ValueError("candidate_request_nonfinite")


def load_candidate_request(base_dir, request_path):
    root = Path(base_dir).resolve()
    path = (root / request_path).resolve()
    if not path.is_relative_to(root) or path.suffix != ".json":
        raise ValueError("candidate_request_scope_invalid")
    with path.open("rb") as stream:
        raw = stream.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("candidate_request_size_invalid")
    value = json.loads(raw, parse_constant=_reject_constant)
    if not isinstance(value, dict):
        raise ValueError("candidate_request_object_required")
    return value


def candidate_status(base_dir):
    """Read-only counts: neither a query nor an empty workspace creates a ledger."""
    repository = RevisionRepository(base_dir)
    kinds = ("candidate_plan", "candidate_attempt", "candidate_receipt", "candidate_acceptance")
    records = {kind: repository.list_records(kind) for kind in kinds}
    states = {}
    for row in records["candidate_attempt"]:
        status = row["payload"].get("status", "UNKNOWN")
        states[status] = states.get(status, 0) + 1
    return {"status": "OBSERVED", "counts": {key: len(value) for key, value in records.items()},
            "attempt_statuses": states, "coverage_qualified": False,
            "model_benefit_verified": False}


def execute_candidate_action(base_dir, action, request=None):
    """No caller clock, activation, publication or executable names are accepted."""
    boundary = {"mode": MODE, "scope": "internal", "stake_fraction": 0,
                "production_delivery": False, "model_activation_created": False}
    if action not in ACTIONS:
        raise ValueError("candidate_action_unknown")
    if action == "status":
        if request is not None:
            raise ValueError("candidate_status_request_unexpected")
        return {**boundary, **candidate_status(base_dir)}
    if not isinstance(request, dict):
        raise ValueError("candidate_request_object_required")
    if action == "register":
        ref = CandidatePlanRegistry(base_dir).register(request)
        return {**boundary, "status": "PREREGISTERED", "record": ref}
    if action == "run":
        from domain.candidate_workflow import run_candidate_checkpoint
        return {**boundary, **run_candidate_checkpoint(base_dir, request)}
    if action == "freeze":
        if set(request) != {"plan", "fixture_id", "market", "features"}:
            raise ValueError("candidate_freeze_request_schema_invalid")
        outcome = CandidateEvaluator(base_dir).freeze(request["plan"], fixture_id=request["fixture_id"],
            market_ref=request["market"], feature_refs=request["features"])
        return {**boundary, **outcome}
    if set(request) != {"plan", "samples", "label_cutoff"}:
        raise ValueError("candidate_certify_request_schema_invalid")
    ref = certify_candidate(base_dir, request["plan"], request["samples"],
                            label_cutoff=request["label_cutoff"])
    return {**boundary, "status": "CERTIFIED_INTERNAL", "record": ref}
