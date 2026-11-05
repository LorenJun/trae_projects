"""命名原生数学包执行与独立重算；候选包风险边界不因验收而扩大。"""
from copy import deepcopy
import json

from domain.candidate_execution import (
    EXECUTOR, execution_fingerprint, native_model_inputs, read_documents, reference_record, validate_documents,
)
from domain.model_manifest import ManifestRegistry, validate_manifest
from domain.prediction_evidence import parse_time
from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionConflict, RevisionRepository, digest

SCHEMA = "native_model_consumption_v1"


def supports_native_manifest(manifest):
    components = (manifest or {}).get("components") or {}
    return bool(components) and all(
        isinstance(item, dict) and item.get("algorithm") == EXECUTOR
        for item in components.values())


def resolve_native_model_features(base_dir, manifest, identity, *, as_of, supplied=None):
    """按已登记模型的全部特征合同接线；没有引用时从原生目标修订查找。"""
    repository = RevisionRepository(base_dir)
    documents, _ = read_documents(base_dir, manifest["components"])
    registry = validate_documents(documents, input_schema=manifest["input_schema"])
    if supplied is not None:
        if not isinstance(supplied, dict) or set(supplied) != set(registry.specs):
            raise ValueError("consumption_model_feature_contract_mismatch")
        return deepcopy(supplied)
    clock = parse_time(as_of)
    references = {}
    for name in registry.specs:
        eligible = [row for row in repository.history(
            "feature_evidence", str(identity.get("fixture_id")) + ":" + name)
            if clock and parse_time(row["recorded_at"]) and parse_time(row["recorded_at"]) <= clock
            and row["payload"].get("schema") == "native_feature_evidence_v1"
            and (row["payload"].get("target_fixture") or {}).get("record_id")
                == identity.get("fixture_record_id")
            and row["payload"].get("provider_version") == manifest["input_schema"]]
        if not eligible:
            raise ValueError("consumption_native_feature_missing:" + name)
        row = eligible[-1]
        references[name] = {key: row[key] for key in ("record_id", "payload_hash")}
    # Value and native transformation verification still happen at consumption.
    return references


def _recompute(repository, snapshot, manifest, entry, market_ref, features, *, base_dir):
    clock = snapshot["run_as_of"]
    gate = validate_manifest(manifest, league=snapshot["league"], as_of=clock,
                             base_dir=base_dir, repository=repository)
    if not gate["passed"]:
        raise ValueError("consumption_model_unqualified:" + ",".join(gate["errors"]))
    registered = ManifestRegistry(base_dir).resolve(snapshot["league"], as_of=clock)
    if registered != manifest or not supports_native_manifest(manifest):
        raise ValueError("consumption_registered_algorithm_mismatch")
    if snapshot.get("analysis_context", {}).get("model_manifest") != manifest:
        raise ValueError("consumption_manifest_not_frozen")
    documents, _ = read_documents(base_dir, manifest["components"])
    market = reference_record(repository, market_ref, "market_evidence", before=clock)
    frozen_market = deepcopy(snapshot["market"])
    frozen_market.pop("evidence_record", None)
    if digest(market["payload"]["payload"]) != digest(frozen_market):
        # Live preparation projects raw market blocks into the fixed decimal
        # schema. Recreate that projection rather than accepting caller values.
        from okooo_live_snapshot import extract_current_odds
        projected = extract_current_odds(market["payload"]["payload"])
        projected.pop("evidence_record", None)
        if digest(projected) != digest(frozen_market):
            raise ValueError("consumption_market_not_frozen")
    if snapshot["analysis_context"].get("feature_evidence") != features:
        raise ValueError("consumption_features_not_frozen")
    checked = native_model_inputs(repository, manifest, documents, entry, market_ref, features, as_of=clock)
    if checked["fixture"]["fixture_id"] != entry["fixture_id"]:
        raise ValueError("consumption_native_target_mismatch")
    return checked


def execute_native_inference(base_dir, frozen, *, fixture_id, fixture_reference,
                             manifest, market_reference, feature_references):
    """实际执行后保存收据；所有输出只能由固定原生输入重算得到。"""
    repository = RevisionRepository(base_dir)
    snapshot_row = reference_record(repository, frozen, "run_snapshot")
    snapshot = snapshot_row["payload"]
    entry = {"fixture_id": fixture_id, "fixture": fixture_reference}
    fingerprint = execution_fingerprint()
    calculated = _recompute(repository, snapshot, manifest, entry, market_reference,
                            feature_references, base_dir=base_dir)
    if execution_fingerprint() != fingerprint:
        raise ValueError("consumption_native_code_drift")
    body = {"schema": SCHEMA, "run_id": snapshot["run_id"], "snapshot_id": frozen["record_id"],
            "snapshot_hash": frozen["payload_hash"], "run_as_of": snapshot["run_as_of"],
            "fixture_id": fixture_id, "entry": entry, "model_manifest": deepcopy(manifest),
            "market": market_reference, "features": feature_references,
            "calculated": calculated, "execution_fingerprint": fingerprint}
    with repository.transaction() as connection:
        content = store_input_object(repository, json.dumps(body, ensure_ascii=False), connection=connection)
        reference = repository.append_in_transaction(connection, "inference_consumption", snapshot["run_id"],
            {"schema": SCHEMA, "run_id": snapshot["run_id"], "snapshot_id": frozen["record_id"],
             "snapshot_hash": frozen["payload_hash"], "input_object": content,
             "observation_complete": True}, idempotency_key=snapshot["run_id"])
    resolved = resolve_native_inference(repository, reference, run_id=snapshot["run_id"],
                                        snapshot_id=frozen["record_id"])
    return reference, resolved


def resolve_native_inference(repository, reference, *, run_id, snapshot_id):
    """复读制品、激活、原生事实、时间与数值；忽略调用者passed/scope。"""
    row = reference_record(repository, reference, "inference_consumption")
    payload = row["payload"]
    snapshot_row = repository.get_record(snapshot_id)
    if (payload.get("schema") != SCHEMA or row["entity"] != run_id
            or payload.get("run_id") != run_id or payload.get("snapshot_id") != snapshot_id
            or not snapshot_row or snapshot_row["kind"] != "run_snapshot"
            or snapshot_row["entity"] != run_id
            or snapshot_row["payload_hash"] != payload.get("snapshot_hash")):
        raise RevisionConflict("consumption_run_binding_invalid")
    body = json.loads(load_input_object(repository, payload["input_object"]))
    if (body.get("schema") != SCHEMA or body.get("run_id") != run_id
            or body.get("snapshot_id") != snapshot_id
            or body.get("snapshot_hash") != snapshot_row["payload_hash"]
            or body.get("run_as_of") != snapshot_row["payload"]["run_as_of"]
            or body.get("fixture_id") != (body.get("entry") or {}).get("fixture_id")):
        raise RevisionConflict("consumption_native_object_binding_invalid")
    errors = []
    calculated = None
    try:
        if execution_fingerprint() != body["execution_fingerprint"]:
            raise ValueError("consumption_native_loaded_code_mismatch")
        calculated = _recompute(repository, snapshot_row["payload"], body["model_manifest"],
                                body["entry"], body["market"], body["features"],
                                base_dir=repository.path.parents[2])
        if digest(calculated) != digest(body["calculated"]):
            raise ValueError("consumption_native_numeric_mismatch")
        recorded = parse_time(row["recorded_at"])
        if (not recorded or not parse_time(body["run_as_of"]) <= recorded
                < parse_time(calculated["fixture"]["kickoff"])):
            raise ValueError("consumption_native_receipt_after_kickoff")
    except (ValueError, TypeError, KeyError, OSError, AttributeError) as exc:
        errors.append(str(exc))
    # The currently supported package explicitly defines internal-only risk and
    # no joint score distribution. Its complete 1X2 workflow can be verified,
    # but certification does not silently authorize a new publication contract.
    production_errors = list(errors)
    if not errors:
        documents, _ = read_documents(repository.path.parents[2], body["model_manifest"]["components"])
        if documents["risk"]["method"] == "internal_only":
            production_errors.append("native_model_risk_internal_only")
        if "joint_distribution" not in documents["model"]:
            production_errors.append("native_model_joint_distribution_not_supported")
    return {"payload": {**payload, "observation_complete": not errors},
            "arguments": {}, "call_boundaries": {}, "transforms": {},
            "native_recomputed": not errors, "calculated": calculated,
            "native_errors": errors, "production_qualified": not production_errors,
            "qualification_errors": production_errors}


def native_prediction_result(base_dir, frozen, identity, *, manifest, current_odds,
                             home_team, away_team, match_time, realtime):
    """命名包走原生全流程；绝不把候选系数交给旧融合模型。"""
    snapshot = frozen["snapshot"]
    result = {"home_team": home_team, "away_team": away_team, "league_code": snapshot["league"],
              "match_date": snapshot["match_date"], "match_time": match_time,
              "run_id": snapshot["run_id"], "snapshot_id": frozen["record_id"],
              "run_as_of": snapshot["run_as_of"], "fixture_id": identity.get("fixture_id"),
              "model_manifest": manifest, "market_snapshot": current_odds, "realtime": realtime,
              "_artifact_base_dir": str(base_dir), "mode": "LIVE_CANDIDATE",
              "prediction_blocked": True, "blocked_reason": "native_model_risk_internal_only",
              "final_probabilities": {}, "predicted_scores": [], "persisted": False}
    try:
        repository = RevisionRepository(base_dir)
        if snapshot["analysis_context"].get("native_model_feature_error"):
            raise ValueError(snapshot["analysis_context"]["native_model_feature_error"])
        fixture_row = repository.get_record(identity.get("fixture_record_id"))
        if fixture_row is None:
            raise ValueError("consumption_fixture_reference_missing")
        reference, checked = execute_native_inference(base_dir, frozen,
            fixture_id=identity["fixture_id"],
            fixture_reference={key: fixture_row[key] for key in ("record_id", "payload_hash")},
            manifest=manifest,
            market_reference=(current_odds or {}).get("evidence_record"),
            feature_references=snapshot["analysis_context"].get("feature_evidence"))
        result["inference_consumption"] = reference
        result["inference_consumption_gate"] = {
            "passed": checked["production_qualified"],
            "observation_complete": checked["payload"]["observation_complete"],
            "native_recomputed": checked["native_recomputed"],
            "errors": checked["qualification_errors"]}
    except (ValueError, TypeError, KeyError, OSError, AttributeError) as exc:
        result["blocked_reason"] = "native_model_execution_unqualified"
        result["inference_consumption_gate"] = {
            "passed": False, "observation_complete": False, "native_recomputed": False,
            "errors": [str(exc)]}
    from domain.publication import validate_for_publication
    validate_for_publication(result)
    return result
