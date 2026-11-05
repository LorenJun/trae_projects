"""不可变预注册与独立验收引用。未知来源和循环资格不能启动首个生产包。"""
from contextvars import ContextVar
from copy import deepcopy
import math

from domain.prediction_evidence import BEIJING, metrics, probabilities, parse_time
from storage.revisions import RevisionRepository, digest

_checking = ContextVar("model_acceptance_checking", default=())
METRICS = ("top1_accuracy", "nll", "brier")


def package_hash(manifest):
    """版本名/激活时间可变化，数学包、窗口和政策不能在验收后变化。"""
    package = {key: manifest.get(key) for key in (
        "league", "input_schema", "components", "parameters", "windows",
        "label_availability_cutoff", "market_chain_policy")}
    if "training_candidate" in manifest:
        package.update({key: manifest.get(key) for key in (
            "training_candidate", "training_candidate_artifact")})
    return digest(package)


def _record(repository, reference, kind, *, before):
    if not isinstance(reference, dict):
        raise ValueError("acceptance_reference_missing:" + kind)
    item = repository.get_record(reference.get("record_id"))
    if (not item or item["kind"] != kind or item["payload_hash"] != reference.get("payload_hash")
            or not parse_time(item.get("recorded_at")) or not before
            or parse_time(item["recorded_at"]) > before):
        raise ValueError("acceptance_reference_invalid:" + kind)
    return item


def _plan_schema(plan):
    if (not isinstance(plan, dict) or plan.get("schema") != 1
            or plan.get("mode") != "LIVE_FROZEN" or not plan.get("plan_id")
            or not plan.get("league") or not plan.get("package_hash")
            or plan.get("method") != "expanding_walk_forward_same_day_exclusive"
            or plan.get("stopping_rule") != "complete_frozen_queue"
            or plan.get("max_trials") != 1):
        raise ValueError("evaluation_plan_schema_invalid")
    queue = plan.get("fixture_ids")
    if (not isinstance(queue, list) or not queue
            or not all(isinstance(value, str) and value for value in queue)
            or len(queue) != len(set(queue))):
        raise ValueError("evaluation_plan_queue_invalid")
    for key in ("min_samples", "min_days"):
        if type(plan.get(key)) is not int or plan[key] < 1:
            raise ValueError("evaluation_plan_support_invalid")
    limits = plan.get("limits")
    if not isinstance(limits, dict) or set(limits) != set(METRICS):
        raise ValueError("evaluation_plan_metrics_missing")
    for key, value in limits.items():
        if (isinstance(value, bool) or not isinstance(value, (float, int))
                or not math.isfinite(value) or value < 0):
            raise ValueError("evaluation_plan_metric_invalid:" + key)
    if limits["top1_accuracy"] > 100 or limits["brier"] > 2:
        raise ValueError("evaluation_plan_metric_invalid")
    windows = plan.get("windows") or {}
    previous = None
    for name in ("training", "fusion_oof", "calibration", "evaluation"):
        window = windows.get(name) or {}
        start, end = parse_time(window.get("start")), parse_time(window.get("end"))
        if (not start or not end or start >= end
                or (previous and start.astimezone(BEIJING).date()
                    <= previous.astimezone(BEIJING).date())):
            raise ValueError("evaluation_plan_window_invalid:" + name)
        previous = end
    return plan


class EvaluationPlanRegistry:
    def __init__(self, base_dir):
        self.repository = RevisionRepository(base_dir)

    def register(self, plan):
        plan = deepcopy(_plan_schema(plan))
        start = parse_time(plan["windows"]["evaluation"]["start"])
        from datetime import datetime, timezone
        if datetime.now(timezone.utc) >= start:
            raise ValueError("evaluation_plan_not_preregistered")
        # A plan ID has exactly one protocol; changing it after observation is rejected.
        prior = self.repository.history("evaluation_plan", plan["plan_id"])
        if prior and any(row["payload_hash"] != digest(plan) for row in prior):
            raise ValueError("evaluation_plan_already_frozen")
        return self.repository.append("evaluation_plan", plan["plan_id"], plan,
                                      idempotency_key=plan["plan_id"])


def verify_acceptance(manifest, *, base_dir=None, repository=None, as_of=None):
    """不信任passed/summary；逐项重读计划、样本、赛果并重新计算指标。"""
    if not isinstance(manifest, dict) or not isinstance(manifest.get("acceptance"), dict):
        return {"passed": False, "errors": ["manifest_acceptance_missing"]}
    if repository is None and base_dir is None:
        return {"passed": False, "errors": ["manifest_acceptance_registry_unavailable"]}
    repository = repository or RevisionRepository(base_dir)
    reference = (manifest.get("acceptance") or {}).get("proof")
    # First-package evaluation has its own named root and local frozen receipts.
    # It never calls the production sample/activation verifier recursively.
    if (manifest.get("acceptance") or {}).get("mode") == "CANDIDATE_FROZEN":
        if base_dir is None:
            return {"passed": False, "errors": ["candidate_artifact_root_unavailable"]}
        from domain.candidate_evaluation import verify_candidate_acceptance
        return verify_candidate_acceptance(manifest, repository, base_dir=base_dir, as_of=as_of)
    identity = (reference or {}).get("record_id") if isinstance(reference, dict) else None
    stack = _checking.get()
    if identity and identity in stack:
        return {"passed": False, "errors": ["manifest_acceptance_cycle"]}
    if len(stack) >= 32:
        return {"passed": False, "errors": ["manifest_acceptance_depth_exceeded"]}
    token = _checking.set(stack + (identity,))
    try:
        activated = parse_time(manifest.get("activated_at"))
        clock = parse_time(as_of)
        if not activated or not clock:
            raise ValueError("manifest_acceptance_clock_invalid")
        proof = _record(repository, reference, "model_acceptance", before=min(activated, clock))
        body = proof["payload"]
        plan_record = _record(repository, body.get("plan"), "evaluation_plan",
                              before=parse_time(proof["recorded_at"]))
        plan = _plan_schema(plan_record["payload"])
        acceptance = manifest["acceptance"]
        if (proof["entity"] != plan["plan_id"] or plan_record["entity"] != plan["plan_id"]
                or acceptance.get("evaluation_plan_id") != plan["plan_id"]
                or plan["league"] != manifest["league"]
                or plan["package_hash"] != package_hash(manifest)
                or digest(plan["windows"]) != digest(manifest["windows"])
                or body.get("mode") != "LIVE_FROZEN" or body.get("trial") != 1):
            raise ValueError("manifest_acceptance_package_or_plan_mismatch")
        registered = parse_time(plan_record["recorded_at"])
        evaluation_start = parse_time(plan["windows"]["evaluation"]["start"])
        evaluation_end = parse_time(plan["windows"]["evaluation"]["end"])
        cutoff = parse_time(manifest.get("label_availability_cutoff"))
        accepted_at = parse_time(proof["recorded_at"])
        if (not registered < evaluation_start < evaluation_end <= cutoff < activated
                or not evaluation_end <= accepted_at <= activated):
            raise ValueError("manifest_acceptance_clock_invalid")
        history = repository.history("evaluation_plan", plan["plan_id"])
        if len(history) != 1 or history[0]["payload_hash"] != plan_record["payload_hash"]:
            raise ValueError("manifest_acceptance_plan_revised")
        trials = repository.history("model_acceptance", plan["plan_id"])
        if len(trials) != 1 or trials[0]["record_id"] != proof["record_id"]:
            raise ValueError("manifest_acceptance_trial_budget_exceeded")
        samples = body.get("samples")
        if not isinstance(samples, list) or len(samples) != len(plan["fixture_ids"]):
            raise ValueError("manifest_acceptance_queue_incomplete")
        rows, seen, days = [], set(), set()
        from domain.evaluation_governance import verify_sample
        from domain.evidence_records import evidence_eligible
        for linked in samples:
            sample = _record(repository, linked.get("prediction"), "evaluation_sample",
                             before=parse_time(proof["recorded_at"]))
            record = sample["payload"]
            fixture = record.get("fixture_id")
            if fixture in seen or fixture not in plan["fixture_ids"] or sample["entity"] != fixture:
                raise ValueError("manifest_acceptance_sample_identity_invalid")
            when = parse_time(record.get("run_as_of"))
            if (record.get("league") != plan["league"] or record.get("mode") != "LIVE_FROZEN"
                    or not when or not evaluation_start <= when <= evaluation_end
                    or parse_time(sample["recorded_at"]) < when
                    or package_hash(record.get("model_manifest") or {}) != plan["package_hash"]):
                raise ValueError("manifest_acceptance_sample_package_or_time_invalid")
            # Reuses evidence and actual delivery verification, not caller gate booleans.
            # A first package without an independently authorized root remains blocked.
            if not verify_sample(record, repository, base_dir=base_dir)["eligible"]:
                raise ValueError("manifest_acceptance_sample_not_independently_qualified")
            result = _record(repository, linked.get("result"), "result_evidence",
                             before=min(cutoff, accepted_at))
            label = result["payload"]
            kickoff = parse_time(record.get("kickoff"))
            event = parse_time(label.get("event_time"))
            if (result["entity"] != fixture or label.get("league") != plan["league"]
                    or label.get("actual_winner") not in ("home", "draw", "away")
                    or not event or not kickoff or event <= kickoff
                    or not evidence_eligible(label, as_of=min(cutoff, accepted_at))):
                raise ValueError("manifest_acceptance_label_invalid")
            from domain.native_qualification import verify_native_leaf
            native = verify_native_leaf(repository, result, as_of=min(cutoff, accepted_at))
            if parse_time(native["fact"]["kickoff"]) != kickoff:
                raise ValueError("manifest_acceptance_native_kickoff_mismatch")
            p = probabilities(record.get("final_probabilities"))
            if p is None:
                raise ValueError("manifest_acceptance_probability_invalid")
            rows.append((p, native["label"]))
            seen.add(fixture)
            days.add(kickoff.astimezone(BEIJING).date())
        if len(rows) < plan["min_samples"] or len(days) < plan["min_days"]:
            raise ValueError("manifest_acceptance_support_insufficient")
        actual = metrics(rows)
        limits = plan["limits"]
        if (actual["top1_accuracy"] < limits["top1_accuracy"]
                or actual["nll"] > limits["nll"] or actual["brier"] > limits["brier"]):
            raise ValueError("manifest_acceptance_recomputed_metrics_failed")
        return {"passed": True, "errors": [], "metrics": actual,
                "plan_hash": plan_record["payload_hash"], "proof_hash": proof["payload_hash"]}
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "manifest_acceptance_schema_invalid"
        return {"passed": False, "errors": [reason]}
    finally:
        _checking.reset(token)
