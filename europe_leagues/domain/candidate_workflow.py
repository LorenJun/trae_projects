"""候选固定检查点持久DAG：真实尝试只执行一次，恢复只复用已核验收据。"""
from datetime import datetime, timezone
import json

from domain.candidate_execution import CandidatePlanRegistry
from domain.candidate_evaluation import CandidateEvaluator, verify_candidate_sample
from domain.prediction_evidence import parse_time
from storage.input_objects import load_input_object
from storage.revisions import digest
from storage.run_dag import RunDAG


def run_candidate_checkpoint(base_dir, request):
    if not isinstance(request, dict) or set(request) != {"plan", "fixture_id", "market", "features"}:
        raise ValueError("candidate_run_request_schema_invalid")
    now = datetime.now(timezone.utc)
    plans = CandidatePlanRegistry(base_dir)
    row, _ = plans.resolve(request["plan"], before=now)
    plan = row["payload"]
    entry = next((item for item in plan["queue"] if item["fixture_id"] == request["fixture_id"]), None)
    if not entry:
        raise ValueError("candidate_fixture_not_preregistered")
    run_id = "candidate-checkpoint-v1:" + digest(request)
    dag = RunDAG(base_dir)
    history = dag.records.history("dag_run", run_id)
    graph = {"freeze_candidate": [], "audit_candidate_receipt": ["freeze_candidate"]}
    if history:
        if (len(history) != 1 or history[0]["payload"].get("inputs") != request
                or history[0]["payload"].get("nodes") != graph
                or parse_time(history[0]["payload"].get("deadline")) != parse_time(entry["deadline"])):
            raise ValueError("candidate_dag_input_or_history_invalid")
    else:
        if not parse_time(entry["checkpoint_at"]) <= now < parse_time(entry["deadline"]):
            raise ValueError("candidate_dag_checkpoint_not_due")
        dag.create(run_id=run_id, as_of=now.isoformat(), deadline=entry["deadline"],
                   inputs=request, nodes=graph)
    entity = plan["plan_id"] + ":" + request["fixture_id"]

    def saved_attempt():
        attempts = plans.repository.history("candidate_attempt", entity)
        if not attempts:
            return None
        if len(attempts) != 1:
            raise ValueError("candidate_dag_trial_history_invalid")
        item = attempts[0]
        body = item["payload"]
        saved = json.loads(load_input_object(plans.repository, body.get("input_object")))
        if (body.get("plan") != request["plan"] or body.get("fixture_id") != request["fixture_id"]
                or any(saved.get(key) != request[key] for key in ("plan", "fixture_id", "market", "features"))):
            raise ValueError("candidate_dag_attempt_input_mismatch")
        return {"record": {key: item[key] for key in ("record_id", "payload_hash")},
                "status": body["status"], "fixture_id": request["fixture_id"],
                "reasons": body["reasons"], "stake_fraction": 0, "production_delivery": False}

    def freeze(inputs, *, idempotency_key):
        previous = saved_attempt()
        if previous:
            # A crash after attempt persistence must not consume a second trial.
            return previous
        return CandidateEvaluator(base_dir).freeze(inputs["plan"], fixture_id=inputs["fixture_id"],
            market_ref=inputs["market"], feature_refs=inputs["features"])

    def audit(inputs, *, idempotency_key):
        previous = saved_attempt()
        if not previous:
            raise ValueError("candidate_dag_attempt_missing")
        if previous["status"] == "BLOCKED":
            return previous
        gate = verify_candidate_sample(base_dir, inputs["plan"], previous["record"],
                                       as_of=datetime.now(timezone.utc).isoformat())
        if not gate["eligible"]:
            return {**previous, "status": "BLOCKED", "reasons": gate["reasons"]}
        return previous

    outcomes = {}
    for name, function in (("freeze_candidate", freeze), ("audit_candidate_receipt", audit)):
        outcome = dag.execute(run_id, name, function, max_attempts=1, lease_seconds=120)
        outcomes[name] = outcome
        if outcome["status"] != "SUCCEEDED":
            return {"status": "BLOCKED", "reasons": ["candidate_dag_" + outcome["status"].lower()],
                    "stake_fraction": 0, "production_delivery": False}
    final = outcomes["audit_candidate_receipt"]["output"]
    # Never rely on a stored successful audit after restart: validate the
    # currently readable attempt/receipt again, without executing another trial.
    return audit(request, idempotency_key=run_id) if final["status"] == "FROZEN" else final
