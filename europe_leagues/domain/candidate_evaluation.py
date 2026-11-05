"""候选专用冻结收据与完整队列重算。内部记录不属于生产交付。"""
from datetime import datetime, timedelta, timezone
import json
import math

from domain.candidate_execution import (
    CandidatePlanRegistry, MODE, candidate_inputs, execution_fingerprint,
    read_documents, reference_record,
)
from domain.prediction_evidence import BEIJING, metrics, parse_time
from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionRepository, digest


class CandidateEvaluator:
    def __init__(self, base_dir):
        self.plans = CandidatePlanRegistry(base_dir)
        self.repository = self.plans.repository
        self.base_dir = base_dir

    def freeze(self, plan_ref, *, fixture_id, market_ref, feature_refs):
        """Clock is captured internally; callers cannot backdate an online receipt."""
        clock = datetime.now(timezone.utc)
        row, documents = self.plans.resolve(plan_ref, before=clock)
        plan = row["payload"]
        entry = next((item for item in plan["queue"] if item["fixture_id"] == fixture_id), None)
        if entry is None:
            raise ValueError("candidate_fixture_not_preregistered")
        entity = plan["plan_id"] + ":" + fixture_id
        inputs = {"plan": plan_ref, "fixture_id": fixture_id, "market": market_ref,
                  "features": feature_refs, "run_as_of": clock.isoformat()}
        try:
            current_documents, _ = read_documents(self.base_dir, plan["components"])
            if current_documents != documents:
                raise ValueError("candidate_current_artifacts_changed")
            calculated = candidate_inputs(self.repository, plan, documents, entry,
                                          market_ref, feature_refs, as_of=clock.isoformat())
            read_documents(self.base_dir, plan["components"])
            fingerprint = execution_fingerprint()
            if fingerprint != plan["execution_fingerprint"]:
                raise ValueError("candidate_code_drift")
            body = {**inputs, "schema": 1, "mode": MODE, "scope": "internal",
                    "execution_fingerprint": fingerprint, "calculated": calculated,
                    "stake_fraction": 0, "production_delivery": False}
            status, reasons = "FROZEN", []
        except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
            body = {**inputs, "schema": 1, "mode": MODE, "scope": "internal",
                    "stake_fraction": 0, "production_delivery": False}
            status, reasons = "BLOCKED", [str(exc)]
        with self.repository.transaction() as connection:
            prior = connection.execute(
                "SELECT 1 FROM revisions WHERE kind='candidate_attempt' AND entity=?", (entity,)).fetchone()
            if prior:
                raise ValueError("candidate_checkpoint_trial_already_consumed")
            if status == "FROZEN":
                # Check again immediately before saving; computation may cross kickoff.
                now = datetime.now(timezone.utc)
                try:
                    read_documents(self.base_dir, plan["components"])
                    artifacts_valid = True
                except (ValueError, TypeError, KeyError, OSError):
                    artifacts_valid = False
                if (not artifacts_valid or now > parse_time(entry["deadline"])
                        or now >= parse_time(body["calculated"]["fixture"]["kickoff"])
                        or execution_fingerprint() != plan["execution_fingerprint"]):
                    status, reasons = "BLOCKED", ["candidate_save_clock_or_code_drift"]
                    body.pop("calculated", None)
            object_ref = store_input_object(self.repository, json.dumps(body, ensure_ascii=False),
                                            connection=connection)
            attempt = self.repository.append_in_transaction(connection, "candidate_attempt", entity, {
                "schema": 1, "mode": MODE, "scope": "internal", "plan": plan_ref,
                "fixture_id": fixture_id, "status": status, "reasons": reasons,
                "input_object": object_ref, "run_as_of": clock.isoformat(),
            }, idempotency_key=entity)
        # Successful persistence alone is insufficient: re-read original content
        # and save a second, actual observation before kickoff.
        if status == "FROZEN":
            saved = self.repository.get_record(attempt["record_id"])
            if json.loads(load_input_object(self.repository, object_ref)) != body:
                raise ValueError("candidate_saved_object_mismatch")
            observed = datetime.now(timezone.utc)
            read_documents(self.base_dir, plan["components"])
            if (observed > parse_time(entry["deadline"])
                    or observed >= parse_time(body["calculated"]["fixture"]["kickoff"])
                    or execution_fingerprint() != plan["execution_fingerprint"]):
                raise ValueError("candidate_receipt_after_deadline_or_drift")
            self.repository.append("candidate_receipt", entity, {
                "schema": 1, "scope": "internal", "mode": MODE, "attempt": attempt,
                "input_object": object_ref, "saved_at": saved["recorded_at"],
                "observed_at": observed.isoformat(), "production_delivery": False,
            }, idempotency_key=entity)
        # Public command adapters may expose only coverage and rejection reasons.
        return {"record": attempt, "fixture_id": fixture_id, "status": status,
                "reasons": reasons, "stake_fraction": 0, "production_delivery": False}


def verify_candidate_sample(base_dir, plan_ref, attempt_ref, *, as_of):
    try:
        plans = CandidatePlanRegistry(base_dir)
        repository = plans.repository
        row, documents = plans.resolve(plan_ref, before=as_of)
        plan = row["payload"]
        attempt = reference_record(repository, attempt_ref, "candidate_attempt", before=as_of)
        record = attempt["payload"]
        fixture_id = record.get("fixture_id")
        entry = next((item for item in plan["queue"] if item["fixture_id"] == fixture_id), None)
        entity = plan["plan_id"] + ":" + str(fixture_id)
        history = repository.history("candidate_attempt", entity)
        receipts = repository.history("candidate_receipt", entity)
        if (entry is None or attempt["entity"] != entity or record.get("plan") != plan_ref
                or record.get("mode") != MODE or record.get("scope") != "internal"
                or record.get("status") != "FROZEN" or len(history) != 1 or len(receipts) != 1):
            raise ValueError("candidate_sample_or_trial_invalid")
        receipt = receipts[0]
        payload = receipt["payload"]
        body = json.loads(load_input_object(repository, record["input_object"]))
        when = parse_time(record["run_as_of"])
        saved = parse_time(attempt["recorded_at"])
        observed = parse_time(payload.get("observed_at"))
        receipted = parse_time(receipt["recorded_at"])
        kickoff = parse_time((body.get("calculated") or {}).get("fixture", {}).get("kickoff"))
        if (payload.get("mode") != MODE or payload.get("scope") != "internal"
                or payload.get("production_delivery") is not False
                or payload.get("attempt", {}).get("record_id") != attempt["record_id"]
                or payload.get("attempt", {}).get("payload_hash") != attempt["payload_hash"]
                or payload.get("input_object") != record["input_object"]
                or payload.get("saved_at") != attempt["recorded_at"]
                or not all((when, saved, observed, receipted, kickoff))
                or not when <= saved <= observed <= receipted < kickoff
                or receipted > parse_time(entry["deadline"])
                or body.get("run_as_of") != record["run_as_of"]
                or body.get("fixture_id") != fixture_id or body.get("plan") != plan_ref
                or body.get("mode") != MODE or body.get("scope") != "internal"
                or body.get("stake_fraction") != 0 or body.get("production_delivery") is not False
                or body.get("execution_fingerprint") != plan["execution_fingerprint"]):
            raise ValueError("candidate_receipt_clock_or_identity_invalid")
        object_row = reference_record(repository, record["input_object"], "input_object",
                                      before=attempt["recorded_at"])
        if parse_time(object_row["recorded_at"]) < when:
            raise ValueError("candidate_object_not_saved_in_run")
        calculated = candidate_inputs(repository, plan, documents, entry, body["market"],
                                      body["features"], as_of=record["run_as_of"])
        if digest(calculated) != digest(body["calculated"]):
            raise ValueError("candidate_output_recalculation_mismatch")
        return {"eligible": True, "reasons": [], "calculated": calculated,
                "fixture_id": fixture_id, "run_as_of": record["run_as_of"],
                "attempt": attempt_ref}
    except (ValueError, TypeError, KeyError, OSError, OverflowError, AttributeError) as exc:
        return {"eligible": False, "reasons": [str(exc)]}


def _native_label(repository, reference, fixture, *, before):
    """Explicit native result parser. Caller winner/score flags never supply labels."""
    from domain.evidence_records import evidence_eligible
    row = reference_record(repository, reference, "result_evidence", before=before)
    evidence = row["payload"]
    if (row["entity"] != fixture["fixture_id"] or evidence.get("league") != fixture["league"]
            or evidence.get("home_team") != fixture["home_team"]
            or evidence.get("away_team") != fixture["away_team"]
            or evidence.get("match_date") != parse_time(fixture["kickoff"]).astimezone(BEIJING).date().isoformat()
            or not evidence_eligible(evidence, as_of=before)):
        raise ValueError("candidate_result_identity_or_time_invalid")
    from domain.native_qualification import verify_native_identity, verify_native_leaf
    verify_native_identity(repository, evidence.get("source_identity"), fixture,
                           before=row["recorded_at"])
    qualified = verify_native_leaf(repository, row, as_of=before)
    return qualified["label"]


def paired_metrics(rows):
    candidate = metrics([(row["candidate"], row["label"]) for row in rows])
    market = metrics([(row["market"], row["label"]) for row in rows])
    delta = {key: candidate[key] - market[key]
             for key in ("top1_accuracy", "nll", "brier")}
    for kind in ("draw", "upset"):
        counts = {"candidate_fp": 0, "candidate_fn": 0, "market_fp": 0, "market_fn": 0}
        for row in rows:
            baseline = max(range(3), key=lambda index: row["market"][index])
            for name in ("candidate", "market"):
                selected = max(range(3), key=lambda index: row[name][index])
                # Upset means an outcome other than the fixed market Top1.
                predicted = selected == 1 if kind == "draw" else selected != baseline
                actual = row["label"] == 1 if kind == "draw" else row["label"] != baseline
                counts[name + "_fp"] += int(predicted and not actual)
                counts[name + "_fn"] += int(actual and not predicted)
        delta[kind + "_fp"] = counts["candidate_fp"] - counts["market_fp"]
        delta[kind + "_fn"] = counts["candidate_fn"] - counts["market_fn"]
    return {"candidate": candidate, "market": market, "delta": delta}


def verify_candidate_queue(base_dir, plan_ref, samples, *, as_of, label_cutoff):
    """Full fixed queue, paired metrics and day blocks; no success-only denominator."""
    try:
        plans = CandidatePlanRegistry(base_dir)
        row, _ = plans.resolve(plan_ref, before=as_of)
        plan = row["payload"]
        clock, cutoff = parse_time(as_of), parse_time(label_cutoff)
        end = parse_time(plan["windows"]["evaluation"]["end"])
        if not cutoff or not clock or not end <= cutoff <= clock:
            raise ValueError("candidate_evaluation_window_not_complete")
        if (not isinstance(samples, list) or len(samples) != len(plan["queue"])
                or not all(isinstance(item, dict) and set(item) == {"fixture_id", "attempt", "result"}
                           for item in samples)
                or [item["fixture_id"] for item in samples] != [item["fixture_id"] for item in plan["queue"]]):
            raise ValueError("candidate_acceptance_queue_incomplete_or_reordered")
        scored, days = [], set()
        for linked in samples:
            sample = verify_candidate_sample(base_dir, plan_ref, linked["attempt"], as_of=as_of)
            if not sample["eligible"] or sample["fixture_id"] != linked["fixture_id"]:
                raise ValueError("candidate_acceptance_sample_unqualified")
            calculated = sample["calculated"]
            label = _native_label(plans.repository, linked["result"], calculated["fixture"], before=cutoff)
            day = parse_time(calculated["fixture"]["kickoff"]).astimezone(BEIJING).date().isoformat()
            days.add(day)
            scored.append({**calculated, "label": label, "day": day})
        if len(scored) < plan["min_samples"] or len(days) < plan["min_days"]:
            raise ValueError("candidate_acceptance_support_insufficient")
        recomputed = paired_metrics(scored)
        # Fixed contiguous day blocks. This is an observed block range, never
        # described as a confidence interval or a bootstrap estimate.
        dates = sorted(days)
        width = plan["min_block_days"]
        if len(dates) < 2 * width:
            raise ValueError("candidate_acceptance_blocks_insufficient")
        blocks = [dates[index:index + width] for index in range(0, len(dates), width)]
        if len(blocks[-1]) < width:
            blocks[-2].extend(blocks.pop())
        block_metrics = [paired_metrics([item for item in scored if item["day"] in block])
                         for block in blocks]
        limits = plan["limits"]
        for value in [recomputed] + block_metrics:
            if (value["candidate"]["top1_accuracy"] < limits["top1_accuracy_min"]
                    or value["candidate"]["nll"] > limits["nll_max"]
                    or value["candidate"]["brier"] > limits["brier_max"]
                    or value["delta"]["top1_accuracy"] < limits["top1_delta_min"]
                    or value["delta"]["nll"] > limits["nll_delta_max"]
                    or value["delta"]["brier"] > limits["brier_delta_max"]
                    or any(value["delta"][key] > limits[key + "_delta_max"]
                           for key in ("draw_fp", "draw_fn", "upset_fp", "upset_fn"))):
                raise ValueError("candidate_recomputed_paired_limits_failed")
        return {"passed": True, "errors": [], "metrics": recomputed,
                "blocks": block_metrics, "coverage": {"queue": len(samples), "qualified": len(scored)},
                "plan_hash": row["payload_hash"], "production_delivery": False}
    except (ValueError, TypeError, KeyError, OSError, AttributeError, OverflowError) as exc:
        return {"passed": False, "errors": [str(exc)], "production_delivery": False}


def certify_candidate(base_dir, plan_ref, samples, *, label_cutoff):
    """Persist one rechecked trial, never activate a production package."""
    clock = datetime.now(timezone.utc)
    gate = verify_candidate_queue(base_dir, plan_ref, samples, as_of=clock.isoformat(),
                                  label_cutoff=label_cutoff)
    if not gate["passed"]:
        raise ValueError(";".join(gate["errors"]))
    plans = CandidatePlanRegistry(base_dir)
    row, _ = plans.resolve(plan_ref, before=clock)
    plan = row["payload"]
    with plans.repository.transaction() as connection:
        if connection.execute(
            "SELECT 1 FROM revisions WHERE kind='candidate_acceptance' AND entity=?",
            (plan["plan_id"],)).fetchone():
            raise ValueError("candidate_acceptance_trial_budget_exceeded")
        return plans.repository.append_in_transaction(
            connection, "candidate_acceptance", plan["plan_id"], {
                "schema": 1, "mode": MODE, "scope": "internal", "plan": plan_ref,
                "trial": 1, "samples": samples, "label_cutoff": label_cutoff,
                "recomputed": gate, "production_delivery": False,
            }, idempotency_key=plan["plan_id"])


def verify_candidate_acceptance(manifest, repository, *, base_dir, as_of):
    """Named proof type; re-run all samples and package bindings on every use."""
    try:
        acceptance = manifest.get("acceptance") or {}
        activated, clock = parse_time(manifest.get("activated_at")), parse_time(as_of)
        if not activated or not clock or acceptance.get("mode") != MODE:
            raise ValueError("candidate_manifest_clock_or_mode_invalid")
        proof = reference_record(repository, acceptance.get("proof"), "candidate_acceptance",
                                 before=min(activated, clock))
        body = proof["payload"]
        plans = CandidatePlanRegistry(base_dir)
        row, _ = plans.resolve(body.get("plan"), before=proof["recorded_at"])
        plan = row["payload"]
        if (proof["entity"] != plan["plan_id"] or body.get("mode") != MODE
                or body.get("trial") != 1 or body.get("scope") != "internal"
                or body.get("production_delivery") is not False
                or acceptance.get("evaluation_plan_id") != plan["plan_id"]
                or len(repository.history("candidate_acceptance", plan["plan_id"])) != 1
                or manifest.get("league") != plan["league"]
                or manifest.get("input_schema") != plan["input_schema"]
                or digest(manifest.get("components")) != digest(plan["components"])
                or digest(manifest.get("windows")) != digest(plan["windows"])
                or digest(manifest.get("market_chain_policy")) != digest(plan["market_chain_policy"])
                or digest(manifest.get("parameters")) != digest(plan.get("parameters"))
                or parse_time(manifest.get("label_availability_cutoff")) != parse_time(body.get("label_cutoff"))
                or not parse_time(body.get("label_cutoff"))
                or not parse_time(body["label_cutoff"]) <= parse_time(proof["recorded_at"]) < activated):
            raise ValueError("candidate_manifest_package_or_proof_invalid")
        gate = verify_candidate_queue(base_dir, body["plan"], body.get("samples"),
            as_of=proof["recorded_at"], label_cutoff=body["label_cutoff"])
        return {**gate, "proof_hash": proof["payload_hash"]}
    except (ValueError, TypeError, KeyError, OSError, AttributeError, OverflowError) as exc:
        return {"passed": False, "errors": [str(exc)]}
