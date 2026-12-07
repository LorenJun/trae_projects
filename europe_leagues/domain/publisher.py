"""同一公共 Envelope、追加发布修订和持久投递队列。无内置外发通道。"""
from copy import deepcopy
from datetime import datetime, timedelta
import json
from uuid import uuid4

from domain.prediction_evidence import BEIJING, parse_time
from domain.publication import public_prediction, validate_for_publication
from domain.model_manifest import validate_manifest
from storage.revisions import RevisionRepository, RevisionConflict, digest


class DeliveryPreparationUnavailable(RuntimeError):
    """消息发送前的本地/上传准备失败，可安全重做准备。"""


class Publisher:
    def __init__(self, base_dir):
        self.base_dir = base_dir
        self.records = RevisionRepository(base_dir)

    def freeze(self, result, *, key, now=None):
        clock = now or datetime.now(BEIJING)
        source = deepcopy(result)
        source["_artifact_base_dir"] = str(self.base_dir)
        validate_for_publication(source, now=clock)
        if not source["publication_gate"]["passed"]:
            return {"published": False, "envelope": public_prediction(source, now=clock)}
        gate = validate_manifest(source.get("model_manifest"), league=source.get("league_code"),
                                 as_of=source.get("run_as_of"), base_dir=self.base_dir)
        if not gate["passed"]:
            return {"published": False, "reason": "delivery_artifact_integrity_failed"}
        prediction_id = str(source.get("prediction_id") or source.get("run_id") or "")
        if not prediction_id or not key:
            raise ValueError("publication_identity_missing")
        envelope = public_prediction(source, now=clock)
        payload = {"source": source, "envelope": envelope, "published_at": clock.isoformat(),
                   "semantic_hash": digest(envelope)}
        with self.records.transaction() as connection:
            existing = connection.execute(
                "SELECT record_id,payload_hash FROM revisions WHERE record_id=?",
                (digest(["published_prediction", prediction_id, key]),)).fetchone()
            revision = self.records.append_in_transaction(
                connection, "published_prediction", prediction_id, payload, idempotency_key=key)
            connection.execute("""CREATE TABLE IF NOT EXISTS publication_current(
                prediction_id TEXT PRIMARY KEY, record_id TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)""")
            connection.execute("""CREATE TABLE IF NOT EXISTS fixture_publication_current(
                fixture_id TEXT PRIMARY KEY,prediction_id TEXT NOT NULL,record_id TEXT NOT NULL)""")
            if not existing:
                from domain.simulation_exposure import record_disabled_exposure
                record_disabled_exposure(self.records, connection, source, revision["record_id"])
                fixture_id = source.get("fixture_id")
                if fixture_id:
                    previous = connection.execute(
                        "SELECT prediction_id FROM fixture_publication_current WHERE fixture_id=?",
                        (fixture_id,)).fetchone()
                    if previous and previous[0] != prediction_id:
                        connection.execute("UPDATE publication_current SET revoked=1 WHERE prediction_id=?",
                                           (previous[0],))
                        self.records.append_in_transaction(connection, "revocation", previous[0],
                            {"reason": "fixture_prediction_superseded", "revoked_at": clock.isoformat(),
                             "replacement_prediction_id": prediction_id})
                    connection.execute("INSERT INTO fixture_publication_current VALUES(?,?,?) "
                        "ON CONFLICT(fixture_id) DO UPDATE SET prediction_id=excluded.prediction_id,"
                        "record_id=excluded.record_id", (fixture_id, prediction_id, revision["record_id"]))
                connection.execute("INSERT INTO publication_current VALUES(?,?,0) "
                                   "ON CONFLICT(prediction_id) DO UPDATE SET record_id=excluded.record_id,revoked=0",
                                   (prediction_id, revision["record_id"]))
        return {"published": True, **revision, "prediction_id": prediction_id,
                "semantic_hash": payload["semantic_hash"]}

    def revoke(self, prediction_id, *, reason, now=None):
        clock = now or datetime.now(BEIJING)
        if not reason:
            raise ValueError("revocation_reason_required")
        with self.records.transaction() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS publication_current(
                prediction_id TEXT PRIMARY KEY, record_id TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)""")
            row = connection.execute("SELECT record_id FROM publication_current WHERE prediction_id=?",
                                     (prediction_id,)).fetchone()
            if row is None:
                raise ValueError("publication_not_found")
            revision = self.records.append_in_transaction(
                connection, "revocation", prediction_id,
                {"reason": reason, "revoked_at": clock.isoformat(), "record_id": row[0]})
            connection.execute("UPDATE publication_current SET revoked=1 WHERE prediction_id=?", (prediction_id,))
        return revision

    def envelope(self, prediction_id, *, record_id=None, now=None):
        clock = now or datetime.now(BEIJING)
        with self.records.transaction() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS publication_current(
                prediction_id TEXT PRIMARY KEY, record_id TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)""")
            current = connection.execute("SELECT record_id,revoked FROM publication_current WHERE prediction_id=?",
                                         (prediction_id,)).fetchone()
        if not current:
            return None
        chosen = record_id or current[0]
        with self.records.transaction() as connection:
            owner = connection.execute("SELECT kind,entity FROM revisions WHERE record_id=?", (chosen,)).fetchone()
        if not owner or owner != ("published_prediction", prediction_id):
            raise RevisionConflict("publication_record_identity_mismatch")
        payload = self.records.get(chosen)
        if not payload or "source" not in payload:
            raise RevisionConflict("publication_record_invalid")
        is_current = chosen == current[0] and not current[1]
        source = deepcopy(payload["source"])
        source["_artifact_base_dir"] = str(self.base_dir)
        if not is_current:
            source["revoked"] = True
        validate_for_publication(source, now=clock)
        gate = validate_manifest(source.get("model_manifest"), league=source.get("league_code"),
                                 as_of=source.get("run_as_of"), base_dir=self.base_dir)
        if not gate["passed"]:
            from domain.market_quality import block_prediction
            block_prediction(source, "delivery_artifact_integrity_failed")
        stored = payload.get("envelope") or {}
        if (stored.get("selection_decision") and not source.get("prediction_blocked")
                and source.get("publication_gate", {}).get("passed")):
            from domain.selection_decision import verified
            if digest(stored) != payload["semantic_hash"]:
                raise RevisionConflict("publication_envelope_hash_conflict")
            verified(stored)
            result = deepcopy(stored)
        else:
            result = public_prediction(source, now=clock)
        result.update(prediction_id=prediction_id, publication_record_id=chosen,
                      is_current=is_current and not result["prediction_blocked"],
                      semantic_hash=payload["semantic_hash"], published_at=payload["published_at"])
        return result

    def enqueue(self, publication, *, channel, key):
        if not publication.get("published") or not channel or not key:
            raise ValueError("qualified_publication_required")
        payload = {"prediction_id": publication["prediction_id"], "record_id": publication["record_id"],
                   "channel": channel}
        outbox_id = digest(["delivery", key])
        with self.records.transaction() as connection:
            self.records.append_in_transaction(connection, "delivery_request", outbox_id, payload,
                                               idempotency_key=key)
            connection.execute("""CREATE TABLE IF NOT EXISTS outbox(
                id TEXT PRIMARY KEY, payload TEXT NOT NULL, status TEXT NOT NULL,
                attempt INTEGER NOT NULL DEFAULT 0, lease_until TEXT, error TEXT)""")
            connection.execute("INSERT OR IGNORE INTO outbox(id,payload,status) VALUES(?,?,'PENDING')",
                               (outbox_id, json.dumps(payload, ensure_ascii=False)))
        return outbox_id

    def enqueue_aggregate(self, entries, *, channel, key, metadata, now=None):
        """冻结汇总成员引用；无资格成员只允许冻结阻断公共对象。"""
        from domain.publication import delivery_prediction
        if not entries or not channel or not key or not isinstance(metadata, dict):
            raise ValueError("aggregate_identity_missing")
        members = []
        for entry in entries:
            source = entry.get("result") or {}
            envelope = delivery_prediction(source, base_dir=self.base_dir, now=now)
            reference = envelope.get("publication_record_id")
            if not envelope.get("prediction_blocked") and not (
                    reference and envelope.get("is_current") and envelope.get("prediction_id")):
                raise ValueError("aggregate_unpublished_prediction")
            member = {"slot": entry.get("slot"), "league_name": entry.get("league_name"),
                      "mode": entry.get("mode")}
            if envelope.get("candidate_delivery_status") == "complete":
                member["trial_refs"] = deepcopy(envelope["candidate_trial_refs"])
                member["candidate_envelope"] = deepcopy(envelope)
            elif not envelope.get("prediction_blocked"):
                member.update(prediction_id=envelope["prediction_id"], record_id=reference)
            else:
                member["blocked_envelope"] = {key: deepcopy(envelope[key]) for key in (
                    "prediction_id", "run_id", "fixture_id", "home_team", "away_team",
                    "league_code", "match_date", "match_time", "prediction_blocked", "blocked_reason")
                    if key in envelope}
            members.append(member)
        payload = {"kind": "aggregate", "channel": channel, "members": members,
                   "metadata": deepcopy(metadata), "retry_policy": "no_remote_replay"}
        outbox_id = digest(["delivery", key])
        with self.records.transaction() as connection:
            self.records.append_in_transaction(connection, "delivery_request", outbox_id, payload,
                                               idempotency_key=key)
            connection.execute("""CREATE TABLE IF NOT EXISTS outbox(
                id TEXT PRIMARY KEY, payload TEXT NOT NULL, status TEXT NOT NULL,
                attempt INTEGER NOT NULL DEFAULT 0, lease_until TEXT, error TEXT)""")
            connection.execute("INSERT OR IGNORE INTO outbox(id,payload,status) VALUES(?,?,'PENDING')",
                               (outbox_id, json.dumps(payload, ensure_ascii=False)))
        return outbox_id

    def aggregate_envelope(self, payload, *, now=None):
        """任何合格成员被替代/撤销/过期都取消旧汇总，等待重新构建。"""
        entries = []
        for member in payload["members"]:
            envelope = member.get("blocked_envelope")
            if member.get("trial_refs"):
                from domain.league_trial_delivery import project
                try:
                    envelope = project(self.base_dir, {"candidate_trial_refs": member["trial_refs"]}, now=now)
                    if envelope is not None:
                        from domain.selection_decision import restore_candidate
                        envelope = restore_candidate(self.base_dir, envelope,
                                                     member.get("candidate_envelope"))
                except (ValueError, KeyError, TypeError, AttributeError, OSError, ImportError):
                    return None
                if not envelope or envelope.get("candidate_delivery_status") != "complete":
                    return None
            elif envelope is None:
                envelope = self.envelope(member["prediction_id"], record_id=member["record_id"], now=now)
                if not envelope or not envelope.get("is_current") or envelope.get("prediction_blocked"):
                    return None
            entries.append({key: member.get(key) for key in ("slot", "league_name", "mode")}
                           | {"result": deepcopy(envelope)})
        return {"kind": "aggregate", "entries": entries, "metadata": deepcopy(payload["metadata"])}

    def deliver(self, outbox_id, sender, *, authorized_channels, now=None):
        """sender须支持outbox_id幂等键；崩溃后重投，不能承诺外部exactly-once。"""
        clock = now or datetime.now(BEIJING)
        token = str(uuid4())
        with self.records.transaction() as connection:
            row = connection.execute("SELECT payload,status,lease_until FROM outbox WHERE id=?",
                                     (outbox_id,)).fetchone()
            if row is None:
                raise ValueError("delivery_not_found")
            payload, status, lease = json.loads(row[0]), row[1], parse_time(row[2])
            if status in ("DELIVERED", "ACCEPTED", "UNKNOWN", "CANCELLED"):
                return {"status": status}
            if payload["channel"] not in authorized_channels:
                raise PermissionError("delivery_channel_not_authorized")
            if status == "SENDING" and lease and lease > clock:
                return {"status": "BUSY"}
            if status == "SENDING" and payload.get("retry_policy") == "no_remote_replay":
                connection.execute("UPDATE outbox SET status='UNKNOWN',lease_until=NULL,error=? WHERE id=?",
                                   ("previous_remote_attempt_unconfirmed", outbox_id))
                self.records.append_in_transaction(connection, "delivery_event", outbox_id,
                    {"status": "UNKNOWN", "error": "previous_remote_attempt_unconfirmed",
                     "receipt": None, "at": clock.isoformat(), **payload})
                return {"status": "UNKNOWN"}
            connection.execute("UPDATE outbox SET status='SENDING',attempt=attempt+1,lease_until=?,error=? WHERE id=?",
                               ((clock + timedelta(minutes=2)).isoformat(), token, outbox_id))
        status, error, receipt = "CANCELLED", "publication_not_current_or_expired", None
        try:
            if payload.get("kind") == "aggregate":
                envelope = self.aggregate_envelope(payload, now=now or datetime.now(BEIJING))
            else:
                envelope = self.envelope(payload["prediction_id"], record_id=payload["record_id"],
                                         now=now or datetime.now(BEIJING))
                if envelope and (not envelope.get("is_current") or envelope["prediction_blocked"]):
                    envelope = None
            if envelope:
                response = sender(payload["channel"], envelope, idempotency_key=outbox_id)
                if (isinstance(response, dict) and response.get("accepted") is True
                        and response.get("confirmed") is False):
                    receipt = {"accepted": True, "confirmed": False}
                    status, error = "ACCEPTED", None
                elif (isinstance(response, dict) and response.get("confirmed") is True
                      and isinstance(response.get("receipt_id"), str)
                      and 0 < len(response["receipt_id"]) <= 500):
                    receipt = {"confirmed": True, "receipt_id": response["receipt_id"]}
                    status, error = "DELIVERED", None
                else:
                    raise ValueError("delivery_receipt_unconfirmed")
        except Exception as exc:
            uncertain = isinstance(exc, (TimeoutError, ConnectionError))
            status, error = ("RETRYABLE" if isinstance(exc, DeliveryPreparationUnavailable) else
                ("UNKNOWN" if payload.get("retry_policy") == "no_remote_replay" else "RETRYABLE")
                if uncertain else "CANCELLED"), type(exc).__name__
        with self.records.transaction() as connection:
            updated = connection.execute("UPDATE outbox SET status=?,lease_until=NULL,error=? WHERE id=? AND error=?",
                                         (status, error, outbox_id, token)).rowcount
            if not updated:
                raise RevisionConflict("delivery_lease_lost")
            self.records.append_in_transaction(connection, "delivery_event", outbox_id,
                {"status": status, "error": error, "receipt": receipt,
                 "at": clock.isoformat(), **payload})
        return {"status": status, "error": error}
