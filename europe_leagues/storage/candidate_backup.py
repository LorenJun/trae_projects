"""候选追加记录的离线保全校验；不读取本地制品、不授予执行资格。"""
import hashlib
import json

from storage.input_objects import decode_input_object
from storage.revisions import digest

KINDS = {"candidate_plan", "candidate_attempt", "candidate_receipt", "candidate_acceptance"}


def verify_candidate_records(connection):
    """在备份事务快照复读闭包。代码版本可保全，重新执行仍须当前根匹配。"""
    from domain.candidate_execution import MODE, plan_schema, validate_documents
    from domain.model_manifest import COMPONENTS
    from domain.prediction_evidence import parse_time

    cache, checked, visiting = {}, set(), set()

    def fail(reason):
        raise ValueError("backup_candidate_" + reason)

    def get(record_id):
        if record_id not in cache:
            row = connection.execute(
                "SELECT kind,entity,payload_hash,payload,recorded_at FROM revisions WHERE record_id=?",
                (record_id,)).fetchone()
            if not row:
                fail("reference_missing")
            body = json.loads(row[3])
            if digest(body) != row[2] or not parse_time(row[4]):
                fail("reference_content_invalid")
            cache[record_id] = {"kind": row[0], "entity": row[1], "payload_hash": row[2],
                                "payload": body, "recorded_at": row[4], "record_id": record_id}
        return cache[record_id]

    def reference(ref, kind=None, *, parent=None):
        if not isinstance(ref, dict) or not isinstance(ref.get("record_id"), str):
            fail("reference_invalid")
        row = get(ref["record_id"])
        if (row["payload_hash"] != ref.get("payload_hash") or (kind and row["kind"] != kind)
                or any(key in ref and ref[key] != row[key] for key in ("kind", "entity"))
                or (parent and parse_time(row["recorded_at"]) > parse_time(parent["recorded_at"]))):
            fail("reference_binding_invalid")
        if row["kind"] == "input_object":
            if (row["entity"] != ref.get("raw_sha256")
                    or row["payload"].get("raw_bytes") != ref.get("raw_bytes")):
                fail("object_identity_invalid")
            decode_input_object(row["payload"])
        closure(row)
        return row

    def nested(value, parent):
        if isinstance(value, dict):
            if "record_id" in value:
                reference(value, parent=parent)
            else:
                for child in value.values():
                    nested(child, parent)
        elif isinstance(value, list):
            for child in value:
                nested(child, parent)

    def closure(row):
        key = row["record_id"]
        if key in visiting:
            fail("dependency_cycle")
        if key in checked:
            return
        if len(visiting) >= 64 or len(checked) >= 10000:
            fail("dependency_limit")
        visiting.add(key)
        body = row["payload"]
        # The reference closure is preservation only. Legacy/unverified
        # dependencies may be retained, never promoted to online evidence.
        nested(body, row)
        if row["kind"] == "fixture":
            proof = get(body.get("evidence_id"))
            if (proof["kind"] != "fixture_evidence"
                    or parse_time(proof["recorded_at"]) > parse_time(row["recorded_at"])):
                fail("fixture_proof_invalid")
            closure(proof)
        if row["kind"] == "market_evidence":
            raw_id = ((body.get("payload") or {}).get("market_chain_capture") or {}).get("raw_record_id")
            if raw_id:
                raw = get(raw_id)
                if (raw["kind"] != "raw_market_capture" or raw["entity"] != row["entity"]
                        or parse_time(raw["recorded_at"]) > parse_time(row["recorded_at"])):
                    fail("raw_market_binding_invalid")
                closure(raw)
        visiting.remove(key)
        checked.add(key)

    def unique(row):
        count = connection.execute(
            "SELECT COUNT(*) FROM revisions WHERE kind=? AND entity=?",
            (row["kind"], row["entity"])).fetchone()[0]
        if count != 1:
            fail("trial_history_invalid")

    def internal(row):
        body = row["payload"]
        if (body.get("schema") != 1 or body.get("mode") != MODE
                or body.get("scope") != "internal"):
            fail("internal_boundary_invalid")
        unique(row)
        return body

    plans = {}

    def plan(row):
        if row["record_id"] in plans:
            return plans[row["record_id"]]
        body = plan_schema(row["payload"])
        unique(row)
        if (row["entity"] != body["plan_id"]
                or parse_time(row["recorded_at"]) >= parse_time(body["windows"]["evaluation"]["start"])
                or set(body.get("artifact_objects") or {}) != set(COMPONENTS)
                or not isinstance(body.get("execution_fingerprint"), dict)):
            fail("plan_binding_invalid")
        documents = {}
        for name in COMPONENTS:
            item = reference(body["artifact_objects"][name], "input_object", parent=row)
            text = decode_input_object(item["payload"])
            if hashlib.sha256(text.encode()).hexdigest() != body["components"][name]["sha256"]:
                fail("artifact_bytes_invalid")
            documents[name] = json.loads(text)
        validate_documents(documents, input_schema=body["input_schema"])
        for entry in body["queue"]:
            fixture = reference(entry["fixture"], "fixture", parent=row)
            data = fixture["payload"]
            if (fixture["entity"] != entry["fixture_id"] or data.get("fixture_id") != entry["fixture_id"]
                    or data.get("league") != body["league"]
                    or not parse_time(data.get("kickoff"))
                    or parse_time(entry["deadline"]) >= parse_time(data["kickoff"])):
                fail("plan_fixture_invalid")
        plans[row["record_id"]] = body
        return body

    def attempt(row):
        body = internal(row)
        planned = plan(reference(body.get("plan"), "candidate_plan", parent=row))
        entry = next((entry for entry in planned["queue"]
                      if entry["fixture_id"] == body.get("fixture_id")), None)
        if (not entry or row["entity"] != planned["plan_id"] + ":" + body["fixture_id"]
                or body.get("status") not in ("FROZEN", "BLOCKED")
                or not isinstance(body.get("reasons"), list)):
            fail("attempt_identity_invalid")
        item = reference(body.get("input_object"), "input_object", parent=row)
        saved = json.loads(decode_input_object(item["payload"]))
        if (saved.get("schema") != 1 or saved.get("mode") != MODE or saved.get("scope") != "internal"
                or saved.get("plan") != body["plan"] or saved.get("fixture_id") != body["fixture_id"]
                or saved.get("run_as_of") != body.get("run_as_of")
                or saved.get("stake_fraction") != 0 or saved.get("production_delivery") is not False
                or not parse_time(body.get("run_as_of"))
                or parse_time(body["run_as_of"]) > parse_time(row["recorded_at"])):
            fail("attempt_object_invalid")
        if body["status"] == "FROZEN":
            calculated = saved.get("calculated") or {}
            fixture = calculated.get("fixture") or {}
            if (saved.get("execution_fingerprint") != planned["execution_fingerprint"]
                    or fixture.get("fixture_id") != entry["fixture_id"]
                    or not parse_time(fixture.get("kickoff"))
                    or not parse_time(entry["checkpoint_at"]) <= parse_time(body["run_as_of"])
                    <= parse_time(row["recorded_at"]) <= parse_time(entry["deadline"])
                    < parse_time(fixture["kickoff"])):
                fail("frozen_clock_or_root_invalid")
            reference(saved.get("market"), "market_evidence", parent=row)
            features = saved.get("features")
            if not isinstance(features, dict) or not features:
                fail("frozen_features_missing")
            for ref in features.values():
                reference(ref, "feature_evidence", parent=row)
        elif "calculated" in saved:
            fail("blocked_calculation_invalid")
        return body, saved, planned

    rows = connection.execute(
        "SELECT record_id FROM revisions WHERE kind IN (?,?,?,?) ORDER BY recorded_at,record_id",
        tuple(sorted(KINDS))).fetchall()
    for (record_id,) in rows:
        row = get(record_id)
        try:
            body = row["payload"]
            if row["kind"] == "candidate_plan":
                plan(row)
            elif row["kind"] == "candidate_attempt":
                attempt(row)
            elif row["kind"] == "candidate_receipt":
                body = internal(row)
                linked = reference(body.get("attempt"), "candidate_attempt", parent=row)
                attempt_body, saved, planned = attempt(linked)
                observed = parse_time(body.get("observed_at"))
                fixture = (saved.get("calculated") or {}).get("fixture") or {}
                entry = next(item for item in planned["queue"]
                             if item["fixture_id"] == attempt_body["fixture_id"])
                if (row["entity"] != linked["entity"] or attempt_body["status"] != "FROZEN"
                        or body.get("input_object") != attempt_body["input_object"]
                        or body.get("saved_at") != linked["recorded_at"]
                        or body.get("production_delivery") is not False or not observed
                        or not parse_time(linked["recorded_at"]) <= observed
                        <= parse_time(row["recorded_at"]) <= parse_time(entry["deadline"])
                        < parse_time(fixture.get("kickoff"))):
                    fail("receipt_clock_or_identity_invalid")
            else:
                body = internal(row)
                planned = plan(reference(body.get("plan"), "candidate_plan", parent=row))
                samples = body.get("samples")
                cutoff = parse_time(body.get("label_cutoff"))
                if (row["entity"] != planned["plan_id"] or type(body.get("trial")) is not int
                        or body["trial"] != 1 or body.get("production_delivery") is not False
                        or not isinstance(samples, list) or len(samples) != len(planned["queue"])
                        or not cutoff or not parse_time(planned["windows"]["evaluation"]["end"])
                        <= cutoff <= parse_time(row["recorded_at"])):
                    fail("acceptance_queue_or_clock_invalid")
                for sample, entry in zip(samples, planned["queue"]):
                    if (not isinstance(sample, dict) or set(sample) != {"fixture_id", "attempt", "result"}
                            or sample["fixture_id"] != entry["fixture_id"]):
                        fail("acceptance_sample_identity_invalid")
                    linked = reference(sample["attempt"], "candidate_attempt", parent=row)
                    attempt_body, _, _ = attempt(linked)
                    label = reference(sample["result"], "result_evidence", parent=row)
                    if (attempt_body["status"] != "FROZEN"
                            or attempt_body["plan"] != body["plan"]
                            or attempt_body["fixture_id"] != entry["fixture_id"]
                            or label["entity"] != entry["fixture_id"]
                            or parse_time(label["recorded_at"]) > cutoff):
                        fail("acceptance_sample_binding_invalid")
                    receipts = connection.execute(
                        "SELECT record_id FROM revisions WHERE kind='candidate_receipt' AND entity=?",
                        (linked["entity"],)).fetchall()
                    if len(receipts) != 1 or parse_time(get(receipts[0][0])["recorded_at"]) > parse_time(row["recorded_at"]):
                        fail("acceptance_receipt_missing")
            # BLOCKED attempts deliberately preserve the failed supplied refs.
            # Their input object is checked, without qualifying missing inputs.
        except (ValueError, KeyError, TypeError, OSError, OverflowError, StopIteration) as exc:
            if str(exc).startswith("backup_candidate_"):
                raise
            fail("contract_invalid:" + str(exc))
    return {"records": len(rows), "preservation_only": True, "execution_authorized": False}
