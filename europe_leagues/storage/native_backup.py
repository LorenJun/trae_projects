"""同一备份事务内保存原生事实闭包；旧变换只保全，不执行或授予资格。"""
import hashlib
import json
from pathlib import Path

from storage.input_objects import load_input_object
from storage.revisions import digest


class _SnapshotRecords:
    def __init__(self, connection):
        self.connection = connection
        self.cache = {}

    def get_record(self, record_id):
        if record_id not in self.cache:
            row = self.connection.execute(
                "SELECT kind,entity,revision,payload_hash,payload,recorded_at FROM revisions WHERE record_id=?",
                (record_id,)).fetchone()
            if row is None:
                return None
            payload = json.loads(row[4])
            if digest(payload) != row[3]:
                raise ValueError("backup_native_reference_hash_invalid")
            self.cache[record_id] = {
                "record_id": record_id, "kind": row[0], "entity": row[1], "revision": row[2],
                "payload_hash": row[3], "payload": payload, "recorded_at": row[5]}
        return self.cache[record_id]


def verify_native_records(connection):
    from domain.native_source_facts import VERSION, load_native_source_batch
    from domain.native_qualification import IDENTITY_SCHEMAS
    from domain.historical_native import SCHEMA, verify_historical_identity
    from domain.prediction_evidence import parse_time
    from domain.source_capture import load_source_response
    repository = _SnapshotRecords(connection)
    owners, counts = set(), {"batches": 0, "facts": 0, "current_transform_reparsed": 0,
                            "historical_transform_preserved": 0, "identities": 0, "leaves": 0,
                            "feature_transforms": 0}

    def reference(ref, kind, parent):
        row = repository.get_record(ref.get("record_id")) if isinstance(ref, dict) else None
        clock, recorded = parse_time(parent["recorded_at"]), parse_time((row or {}).get("recorded_at"))
        if (not row or row["kind"] != kind or row["payload_hash"] != ref.get("payload_hash")
                or any(key in ref and ref[key] != row[key] for key in ("kind", "entity"))
                or not clock or not recorded or recorded > clock):
            raise ValueError("backup_native_typed_reference_invalid")
        return row

    def source(ref, parent):
        row = reference(ref, "source_response", parent)
        _, metadata = load_source_response(repository, ref)
        reference(metadata["body_object"], "input_object", row)
        return row

    def identity(row):
        body = row["payload"]
        source(body.get("source_response"), row)
        if body.get("schema") == SCHEMA:
            fixture = {**body.get("fixture", {}), "fixture_id": body.get("fixture_id")}
            try:
                verify_historical_identity(repository, {
                    "record_id": row["record_id"], "payload_hash": row["payload_hash"]},
                    fixture, before=row["recorded_at"])
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError("backup_native_history_identity_invalid") from exc
        if body.get("schema") in IDENTITY_SCHEMAS:
            source(body.get("corroborating_source"), row)
            translations = body.get("translation_sources")
            if translations is not None:
                if not isinstance(translations, dict) or set(translations) != {"home", "away"}:
                    raise ValueError("backup_native_translation_binding_invalid")
                for ref in translations.values():
                    source(ref, row)
            teams = body.get("team_sources")
            if teams is not None:
                if not isinstance(teams, dict) or set(teams) != {"home", "away"}:
                    raise ValueError("backup_native_team_binding_invalid")
                for ref in teams.values():
                    source(ref, row)
            names = body.get("name_sources")
            if names is not None:
                if not isinstance(names, dict) or not names or not set(names) <= {"home", "away"}:
                    raise ValueError("backup_native_name_binding_invalid")
                for ref in names.values():
                    source(ref, row)
            if (not body.get("fixture_id") or not isinstance(body.get("fixture"), dict)
                    or body["source_response"]["record_id"] == body["corroborating_source"]["record_id"]):
                raise ValueError("backup_native_identity_binding_invalid")

    # Preserve every declared new identity and leaf, including those not yet
    # referenced by a candidate. Current qualification is rechecked by consumers.
    for (record_id,) in connection.execute(
            "SELECT record_id FROM revisions WHERE kind IN ('fixture_evidence','result_evidence','xg_evidence')"):
        row = repository.get_record(record_id)
        body = row["payload"]
        if row["kind"] == "fixture_evidence":
            if body.get("schema") in IDENTITY_SCHEMAS | {SCHEMA}:
                identity(row)
                counts["identities"] += 1
        elif body.get("source_identity") is not None:
            mapping = reference(body["source_identity"], "fixture_evidence", row)
            identity(mapping)
            source(body.get("source_response"), row)
            if (body["source_response"] != mapping["payload"].get("source_response")
                    or row["entity"] != mapping["payload"].get("fixture_id")):
                raise ValueError("backup_native_leaf_identity_binding_invalid")
            counts["leaves"] += 1
    for (record_id,) in connection.execute("SELECT record_id FROM revisions WHERE kind='feature_evidence'"):
        row = repository.get_record(record_id)
        body = row["payload"]
        if body.get("schema") != "native_feature_evidence_v1":
            continue
        code = reference(body.get("transform_object"), "input_object", row)
        raw = load_input_object(repository, body["transform_object"]).encode("utf-8")
        if hashlib.sha256(raw).hexdigest() != body.get("transform_sha256"):
            raise ValueError("backup_feature_transform_code_invalid")
        target = reference(body.get("target_fixture"), "fixture", row)
        mapping = None
        if body.get("target_identity"):
            mapping = reference(body["target_identity"], "fixture_evidence", target)
            identity(mapping)
        else:
            from domain.feature_transforms import _target_binding
            _target_binding(repository, body, target["payload"], before=target["recorded_at"])
        proof_id = target["payload"].get("evidence_id")
        proof = repository.get_record(proof_id)
        if proof_id is not None and not proof:
            raise ValueError("backup_feature_transform_target_invalid")
        if proof:
            reference({"record_id": proof_id, "payload_hash": proof["payload_hash"]},
                      "fixture_evidence", target)
        if ((proof and any(proof["payload"].get("fixture", {}).get(key) != target["payload"].get(key)
                for key in ("league", "season", "home_team", "away_team", "kickoff", "status")))
                or target["entity"] != body.get("fixture_id")
                or row["entity"] != body["fixture_id"] + ":" + body["feature_name"]):
            raise ValueError("backup_feature_transform_target_invalid")
        dependencies, receipt = body.get("dependencies"), body.get("receipt")
        if (not isinstance(dependencies, list) or not dependencies
                or not isinstance(receipt, dict) or receipt.get("queue_hash") != digest(dependencies)
                or receipt.get("value") != body.get("value")
                or receipt.get("unit") != body.get("unit")
                or receipt.get("match_date") != body.get("match_date")
                or receipt.get("sample_count") != len(dependencies)
                or not isinstance(receipt.get("bindings"), list)):
            raise ValueError("backup_feature_transform_receipt_invalid")
        for ref in dependencies:
            child = repository.get_record(ref.get("record_id")) if isinstance(ref, dict) else None
            if not child or child["kind"] not in ("result_evidence", "xg_evidence"):
                raise ValueError("backup_feature_transform_input_invalid")
            reference(ref, child["kind"], row)
        for ref in receipt["bindings"]:
            child = repository.get_record(ref.get("record_id")) if isinstance(ref, dict) else None
            if not child or child["kind"] not in (
                    "fixture", "fixture_evidence", "source_response", "input_object",
                    "result_evidence", "xg_evidence"):
                raise ValueError("backup_feature_transform_binding_invalid")
            reference(ref, child["kind"], row)
        bound_ids = [ref["record_id"] for ref in receipt["bindings"]]
        required = {target["record_id"]}
        if mapping:
            required.add(mapping["record_id"])
        if proof_id is not None:
            required.add(proof_id)
        if body.get("transform_version") == "native_league_xg_rate_v1":
            population = source(body.get("population_source"), row)
            required.update((population["record_id"], population["payload"]["body_object"]["record_id"]))
            if (receipt.get("population_scope") != "complete_captured_understat_window"
                    or receipt.get("exhaustive_league_history_proven") is not False
                    or not receipt.get("population_hash")
                    or type(receipt.get("team_sample_count")) is not int
                    or not 1 <= receipt["team_sample_count"] <= len(dependencies)):
                raise ValueError("backup_feature_population_receipt_invalid")
        for ref in dependencies:
            child = repository.get_record(ref["record_id"])
            required.add(child["record_id"])
            leaf_identity = reference(child["payload"].get("source_identity"), "fixture_evidence", child)
            required.add(leaf_identity["record_id"])
            for source_ref in (leaf_identity["payload"].get("source_response"),
                               leaf_identity["payload"].get("corroborating_source"),
                               *(leaf_identity["payload"].get("translation_sources") or {}).values(),
                               *(leaf_identity["payload"].get("name_sources") or {}).values(),
                               *(leaf_identity["payload"].get("team_sources") or {}).values()):
                if source_ref is None and leaf_identity["payload"].get("schema") == SCHEMA:
                    continue
                source_row = source(source_ref, leaf_identity)
                required.update((source_row["record_id"], source_row["payload"]["body_object"]["record_id"]))
        for source_ref in ((mapping["payload"].get("source_response"),
                           mapping["payload"].get("corroborating_source"),
                           *(mapping["payload"].get("translation_sources") or {}).values(),
                           *(mapping["payload"].get("name_sources") or {}).values(),
                           *(mapping["payload"].get("team_sources") or {}).values()) if mapping else ()):
            if source_ref is None and mapping["payload"].get("schema") == SCHEMA:
                continue
            source_row = source(source_ref, mapping)
            required.update((source_row["record_id"], source_row["payload"]["body_object"]["record_id"]))
        if (len(bound_ids) != len(set(bound_ids)) or set(bound_ids) != required
                or (mapping is not None and any(mapping["payload"].get("fixture", {}).get(key) != target["payload"].get(key)
                       for key in ("league", "season", "home_team", "away_team", "kickoff", "status")))):
            raise ValueError("backup_feature_transform_closure_invalid")
        counts["feature_transforms"] += 1
    current_transform = hashlib.sha256(
        (Path(__file__).resolve().parents[1] / "domain/native_source_facts.py").read_bytes()).hexdigest()
    for (record_id,) in connection.execute(
            "SELECT record_id FROM revisions WHERE kind='native_source_batch'"):
        item = repository.get_record(record_id)
        body = item["payload"]
        if (body.get("schema") != VERSION or body.get("canonical_identity_qualified") is not False
                or body.get("model_qualified") is not False):
            raise ValueError("backup_native_batch_scope_invalid")
        source_ref = body["source_response"]
        _, source = load_source_response(repository, source_ref)
        source_item = repository.get_record(source_ref["record_id"])
        transform = load_input_object(repository, body["transform_object"]).encode("utf-8")
        transform_item = repository.get_record(body["transform_object"]["record_id"])
        clock, recorded = parse_time(body.get("first_seen_at")), parse_time(item["recorded_at"])
        if (hashlib.sha256(transform).hexdigest() != body.get("transform_sha256")
                or item["entity"] != source_ref["record_id"] + ":" + VERSION
                or not clock or not recorded or clock > recorded
                or parse_time(source_item["recorded_at"]) > clock
                or parse_time(transform_item["recorded_at"]) > recorded
                or body.get("parsed_rows") != len(body["references"])):
            raise ValueError("backup_native_source_transform_or_clock_invalid")
        for ref in body["references"]:
            fact = repository.get_record(ref.get("record_id"))
            payload = (fact or {}).get("payload") or {}
            if (not fact or fact["kind"] != "native_source_fact"
                    or fact["payload_hash"] != ref.get("payload_hash")
                    or fact["record_id"] in owners or payload.get("source_response") != source_ref
                    or payload.get("provider") != source["provider"]
                    or payload.get("schema") != VERSION
                    or payload.get("transform_sha256") != body["transform_sha256"]
                    or payload.get("first_seen_at") != body["first_seen_at"]
                    or payload.get("model_qualified") is not False or payload.get("verified") is not False
                    or payload.get("qualification_scope") != "native_observation_only"
                    or not parse_time(fact["recorded_at"])
                    or not clock <= parse_time(fact["recorded_at"]) <= recorded):
                raise ValueError("backup_native_fact_binding_invalid")
            owners.add(fact["record_id"])
        counts["batches"] += 1
        if body["transform_sha256"] == current_transform:
            load_native_source_batch(repository, {
                "record_id": item["record_id"], "payload_hash": item["payload_hash"]})
            counts["current_transform_reparsed"] += 1
        else:
            # Old executable bytes are evidence only; never execute them.
            counts["historical_transform_preserved"] += 1
    facts = {row[0] for row in connection.execute(
        "SELECT record_id FROM revisions WHERE kind='native_source_fact'")}
    if facts != owners:
        raise ValueError("backup_native_orphan_fact")
    counts["facts"] = len(facts)
    return {**counts, "preservation_only": True, "model_qualification_authorized": False}
