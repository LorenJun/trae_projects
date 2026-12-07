"""持久化发布、修订、恢复与API边界；全部为隔离测试夹具。"""
from copy import deepcopy
from datetime import datetime, timedelta
from io import BytesIO
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.api import PredictionAPI
from domain.feature_registry import FeatureRegistry, FeatureSpec, market_residual_probabilities
from domain.prediction_evidence import BEIJING
from domain.publisher import Publisher
from domain.risk_support import optimal_simulation_fraction, similarity_support
from storage.fixtures import FixtureRepository
from storage.migration import import_archive
from storage.revisions import RevisionConflict, RevisionRepository, digest
from storage.run_dag import RunDAG
from test_v2_contracts import qualified_fixture, isolate_acceptance_dependency


class LifecycleTest(unittest.TestCase):
    def setUp(self):
        self.acceptance_verifier = isolate_acceptance_dependency(self)
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.clock = datetime(2030, 1, 1, 18, tzinfo=BEIJING)
        self.records = RevisionRepository(self.root)
        self.publisher = Publisher(self.root)

    def qualified(self):
        snapshot, policy, manifest = qualified_fixture(self.clock)
        for component in manifest["components"].values():
            path = self.root / component["path"]
            path.write_bytes(b"fixture-artifact")
            component["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        from domain.betting_decision import SCHEMA_VERSION
        return {
            "fixture_id": "isolated-fixture",
            "run_id": "fixture-run", "run_as_of": self.clock.isoformat(),
            "timestamp": self.clock.isoformat(), "match_date": "2030-01-01",
            "match_time": "20:00", "league_code": "test_league", "home_team": "A",
            "away_team": "B", "market_snapshot": snapshot, "market_chain_policy": policy,
            "model_manifest": manifest, "final_probabilities": {
                "home_win": .4, "draw": .3, "away_win": .3},
            "betting_decision": {"schema_version": SCHEMA_VERSION, "action": "no_bet"},
            "expires_at": (self.clock + timedelta(minutes=10)).isoformat(),
        }

    def publish(self):
        result = self.publisher.freeze(self.qualified(), key="publish", now=self.clock)
        self.assertTrue(result["published"], result)
        self.assertTrue(self.acceptance_verifier.called)
        return result

    def test_publication_restart_and_idempotent_freeze(self):
        first = self.publish()
        repeated = self.publisher.freeze(self.qualified(), key="publish", now=self.clock)
        self.assertEqual(first["record_id"], repeated["record_id"])
        restored = Publisher(self.root).envelope("fixture-run", now=self.clock)
        self.assertEqual(restored["status"], "HOLD")
        self.assertTrue(restored["is_current"])
        self.assertEqual(restored["semantic_hash"], first["semantic_hash"])

    def test_expiry_revocation_and_artifact_mutation_hide_conclusions(self):
        self.publish()
        expired = self.publisher.envelope("fixture-run", now=self.clock + timedelta(minutes=10))
        self.assertTrue(expired["prediction_blocked"])
        self.assertNotIn("final_probabilities", expired)
        self.publisher.revoke("fixture-run", reason="fixture_rescheduled", now=self.clock)
        revoked = self.publisher.envelope("fixture-run", now=self.clock)
        self.assertFalse(revoked["is_current"])
        self.assertNotIn("final_probabilities", revoked)
        # 对另一个独立已发布版本验证制品实际散列复检。
        source = self.qualified()
        source["run_id"] = "another-run"
        self.publisher.freeze(source, key="another", now=self.clock)
        (self.root / "model.bin").write_bytes(b"changed")
        self.assertTrue(self.publisher.envelope("another-run", now=self.clock)["prediction_blocked"])

    def test_outbox_retry_restart_idempotency_and_authorization(self):
        publication = self.publish()
        item = self.publisher.enqueue(publication, channel="local-test", key="send")
        self.assertEqual(item, self.publisher.enqueue(publication, channel="local-test", key="send"))
        with self.assertRaises(PermissionError):
            self.publisher.deliver(item, lambda *_a, **_k: {}, authorized_channels=[], now=self.clock)
        calls = []
        def sender(channel, envelope, *, idempotency_key):
            calls.append(idempotency_key)
            if len(calls) == 1:
                raise ConnectionError("injected")
            return {"confirmed": True, "receipt_id": "test"}
        self.assertEqual(self.publisher.deliver(item, sender, authorized_channels=["local-test"],
                                               now=self.clock)["status"], "RETRYABLE")
        restarted = Publisher(self.root)
        self.assertEqual(restarted.deliver(item, sender, authorized_channels=["local-test"],
                                          now=self.clock)["status"], "DELIVERED")
        self.assertEqual(restarted.deliver(item, sender, authorized_channels=["local-test"],
                                          now=self.clock)["status"], "DELIVERED")
        self.assertEqual(calls, [item, item])
        altered = {**publication, "record_id": "other"}
        with self.assertRaises(RevisionConflict):
            self.publisher.enqueue(altered, channel="local-test", key="send")

    def test_revoked_queue_never_invokes_sender(self):
        item = self.publisher.enqueue(self.publish(), channel="test", key="send")
        self.publisher.revoke("fixture-run", reason="cancelled", now=self.clock)
        def forbidden(*_args, **_kwargs):
            self.fail("撤销项不得调用发送器")
        self.assertEqual(self.publisher.deliver(item, forbidden, authorized_channels=["test"],
                                               now=self.clock)["status"], "CANCELLED")

    def test_cross_prediction_record_reference_is_rejected(self):
        first = self.publish()
        source = self.qualified()
        source["run_id"] = "second-run"
        self.publisher.freeze(source, key="second", now=self.clock)
        with self.assertRaisesRegex(RevisionConflict, "identity_mismatch"):
            self.publisher.envelope("second-run", record_id=first["record_id"], now=self.clock)

    def test_replaying_revoked_publication_never_restores_it(self):
        self.publish()
        self.publisher.revoke("fixture-run", reason="cancelled", now=self.clock)
        self.publisher.freeze(self.qualified(), key="publish", now=self.clock)
        self.assertFalse(self.publisher.envelope("fixture-run", now=self.clock)["is_current"])

    def test_fixture_new_run_supersedes_previous_run(self):
        source = self.qualified()
        source["fixture_id"] = "stable-fixture"
        self.publisher.freeze(source, key="first", now=self.clock)
        source["run_id"] = "new-run"
        self.publisher.freeze(source, key="second", now=self.clock)
        self.assertFalse(self.publisher.envelope("fixture-run", now=self.clock)["is_current"])
        self.assertTrue(self.publisher.envelope("new-run", now=self.clock)["is_current"])

    def test_invalid_receipt_is_terminal_and_not_saved_as_arbitrary_payload(self):
        item = self.publisher.enqueue(self.publish(), channel="test", key="bad-receipt")
        result = self.publisher.deliver(item, lambda *_a, **_k: {
            "confirmed": True, "private": "injected"}, authorized_channels=["test"], now=self.clock)
        self.assertEqual(result["status"], "CANCELLED")

    def test_fixture_revisions_require_exact_verified_identity(self):
        fixtures = FixtureRepository(self.root)
        fixture = {"league": "test", "season": "2026-27", "home_team": "A", "away_team": "B",
                   "kickoff": self.clock.isoformat(), "status": "scheduled"}
        proof = self.records.append("fixture_evidence", "test", {
            "verified": True, "available_at": self.clock.isoformat(), "fixture": fixture})
        first = fixtures.revise(fixture, provider="test", provider_id="1",
                                evidence_id=proof["record_id"], now=self.clock, key="first")
        changed = {**fixture, "home_team": "B", "away_team": "A",
                   "fixture_id": first["fixture_id"]}
        with self.assertRaisesRegex(ValueError, "identity_mismatch"):
            fixtures.revise(changed, provider="test", provider_id="1",
                            evidence_id=proof["record_id"], now=self.clock, key="second")
        next_clock = self.clock + timedelta(minutes=1)
        second_proof = self.records.append("fixture_evidence", "test", {
            "verified": True, "available_at": next_clock.isoformat(), "fixture": changed})
        second = fixtures.revise(changed, provider="test", provider_id="1",
                                 evidence_id=second_proof["record_id"], now=next_clock, key="second")
        self.assertEqual(first["fixture_id"], second["fixture_id"])
        self.assertEqual(len(self.records.history("fixture", first["fixture_id"])), 2)
        self.assertEqual(fixtures.resolve("test", "1", as_of=self.clock)["fixture_revision"], 1)

    def test_dag_resume_conflict_dependency_and_cached_output(self):
        dag = RunDAG(self.root)
        dag.create(run_id="run", as_of=self.clock, deadline=self.clock + timedelta(hours=1),
                   inputs={"x": 1}, nodes={"input": [], "infer": ["input"]})
        self.assertEqual(dag.execute("run", "infer", lambda *_a, **_k: None,
                                    now=self.clock)["status"], "DEPENDENCY_WAIT")
        with self.assertRaises(RevisionConflict):
            dag.create(run_id="run", as_of=self.clock, deadline=self.clock + timedelta(hours=1),
                       inputs={"x": 2}, nodes={"input": [], "infer": ["input"]})
        calls = []
        def step(inputs, *, idempotency_key):
            calls.append(idempotency_key)
            return {"value": inputs["x"]}
        dag.execute("run", "input", step, now=self.clock)
        RunDAG(self.root).execute("run", "input", step, now=self.clock)
        self.assertEqual(calls, ["run:input"])
        self.assertEqual(dag.execute("run", "infer", step, now=self.clock)["status"], "SUCCEEDED")

    def test_dag_retries_only_transient_and_enforces_deadline(self):
        dag = RunDAG(self.root)
        dag.create(run_id="run", as_of=self.clock, deadline=self.clock + timedelta(minutes=1),
                   inputs={}, nodes={"transient": [], "verify": []})
        def timeout(*_a, **_k):
            raise TimeoutError("test")
        self.assertEqual(dag.execute("run", "transient", timeout, now=self.clock)["status"], "RETRYABLE")
        self.assertEqual(dag.execute("run", "transient", timeout, now=self.clock)["status"], "WAIT")
        self.assertEqual(dag.execute("run", "transient", timeout,
                                    now=self.clock + timedelta(seconds=8))["status"], "FAILED")
        def verification(*_a, **_k):
            raise ValueError("access_verification_required")
        self.assertEqual(dag.execute("run", "verify", verification, now=self.clock)["status"], "FAILED")
        dag.create(run_id="expired", as_of=self.clock, deadline=self.clock + timedelta(seconds=1),
                   inputs={}, nodes={"input": []})
        self.assertEqual(dag.execute("expired", "input", timeout,
                                    now=self.clock + timedelta(seconds=1))["status"], "CANCELLED")

    def test_code_reload_cancels_old_dag_and_does_not_leave_running_lease(self):
        from runtime.code_version import SourceChanged
        dag = RunDAG(self.root)
        dag.create(run_id="old", as_of=self.clock, deadline=self.clock + timedelta(hours=1),
                   inputs={"code_sha256": "old"}, nodes={"step": []})
        def changed(*args, **kwargs):
            raise SourceChanged(["changed.py"])
        with self.assertRaises(SourceChanged):
            dag.execute("old", "step", changed, now=self.clock)
        self.assertEqual(dag.execute("old", "step", changed, now=self.clock)["status"], "CANCELLED")
        with self.records.transaction() as connection:
            row = connection.execute("SELECT lease_until,token FROM dag_nodes WHERE run_id='old'").fetchone()
        self.assertEqual(tuple(row), (None, None))
        dag.create(run_id="new", as_of=self.clock, deadline=self.clock + timedelta(hours=1),
                   inputs={"code_sha256": "new"}, nodes={"step": []})
        self.assertEqual(dag.execute("new", "step", lambda *a, **k: {"fresh": True},
                                    now=self.clock)["status"], "SUCCEEDED")

    def test_dag_success_cache_expires_and_cancellation_fences_running_node(self):
        dag = RunDAG(self.root)
        dag.create(run_id="cache", as_of=self.clock, deadline=self.clock + timedelta(seconds=1),
                   inputs={}, nodes={"step": []})
        dag.execute("cache", "step", lambda *_a, **_k: {"probability": .9}, now=self.clock)
        result = dag.execute("cache", "step", lambda *_a, **_k: None,
                             now=self.clock + timedelta(seconds=1))
        self.assertEqual(result["status"], "CANCELLED")
        self.assertNotIn("output", result)
        dag.create(run_id="cancel", as_of=self.clock, deadline=self.clock + timedelta(hours=1),
                   inputs={}, nodes={"step": []})
        def cancelled(*_a, **_k):
            RunDAG(self.root).cancel("cancel", reason="fixture_changed")
            return {"probability": .9}
        with self.assertRaisesRegex(RevisionConflict, "lease_lost"):
            dag.execute("cancel", "step", cancelled, now=self.clock)
        self.assertEqual(dag.execute("cancel", "step", cancelled, now=self.clock)["status"], "CANCELLED")

    def test_dag_honors_retry_after(self):
        dag = RunDAG(self.root)
        dag.create(run_id="delay", as_of=self.clock, deadline=self.clock + timedelta(hours=1),
                   inputs={}, nodes={"step": []})
        def delayed(*_a, **_k):
            error = ConnectionError("rate limited")
            error.retry_after = 60
            raise error
        self.assertEqual(dag.execute("delay", "step", delayed, now=self.clock)["status"], "RETRYABLE")
        self.assertEqual(dag.execute("delay", "step", delayed,
                                    now=self.clock + timedelta(seconds=59))["status"], "WAIT")
        self.assertEqual(dag.execute("delay", "step", delayed,
                                    now=self.clock + timedelta(seconds=60))["status"], "FAILED")

    def test_migration_reentrant_keeps_hash_and_unknown_qualification(self):
        source = self.root / "archive.json"
        payload = {"match": {"prematch_prediction": {"probability": .7}}}
        source.write_text(json.dumps(payload))
        first, second = import_archive(self.root, source), import_archive(self.root, source)
        self.assertEqual(first["records"], second["records"])
        self.assertFalse(first["sot_switched"])
        restored = self.records.get(first["records"][0]["record_id"])
        self.assertEqual(restored["original_hash"], digest(payload["match"]))
        self.assertFalse(restored["live_qualification"])

    def api_request(self, app, path, *, token="operator", method="GET", body=None, key="same", cursor=None):
        raw = json.dumps(body).encode() if body is not None else b""
        environ = {"PATH_INFO": path, "REQUEST_METHOD": method, "wsgi.input": BytesIO(raw),
                   "CONTENT_LENGTH": str(len(raw)), "HTTP_AUTHORIZATION": "Bearer " + token,
                   "HTTP_IDEMPOTENCY_KEY": key}
        if cursor is not None:
            environ["HTTP_LAST_EVENT_ID"] = str(cursor)
        statuses = []
        response = b"".join(app(environ, lambda status, headers: statuses.append(status)))
        return int(statuses[0].split()[0]), response

    def api(self, predictor, *, limit=30):
        return PredictionAPI(self.root, token_roles={
            hashlib.sha256(role.encode()).hexdigest(): role for role in ("reader", "operator")},
            predictor=predictor, publisher=self.publisher, per_minute=limit)

    def test_api_auth_permissions_schema_idempotency_and_rate_limit(self):
        calls = []
        def predict(inputs):
            calls.append(inputs)
            return {"prediction_blocked": True, "blocked_reason": "test",
                    "blocked_shadow_prediction": {"probability": .99}}
        app = self.api(predict)
        self.assertEqual(self.api_request(app, "/v1/events", token="invalid")[0], 401)
        self.assertEqual(self.api_request(app, "/v1/evidence/test", token="reader")[0], 403)
        body = {"home_team": "A", "away_team": "B", "league": "premier_league",
                "date": "2035-01-01", "match_time": "20:00"}
        self.assertEqual(self.api_request(app, "/v1/runs", token="reader", method="POST", body=body)[0], 403)
        self.assertEqual(self.api_request(app, "/v1/runs", method="POST", body={**body, "url": "http://x"})[0], 422)
        first = self.api_request(app, "/v1/runs", method="POST", body=body)
        repeated = self.api_request(app, "/v1/runs", method="POST", body=body)
        self.assertEqual(first[0], 202)
        self.assertEqual(repeated[0], 202)
        self.assertNotIn(b".99", first[1])
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.api_request(app, "/v1/runs", method="POST",
                                         body={**body, "home_team": "C"})[0], 409)
        limited = self.api(predict, limit=1)
        self.api_request(limited, "/v1/events")
        self.assertEqual(self.api_request(limited, "/v1/events")[0], 429)

    def test_sse_resume_uses_persistent_sequence(self):
        self.records.append("dag_event", "x", {"status": "SUCCEEDED"})
        app = self.api(lambda _: None)
        code, first = self.api_request(app, "/v1/events")
        self.assertEqual(code, 200)
        cursor = int(first.decode().splitlines()[0].removeprefix("id: "))
        self.records.append("dag_event", "x", {"status": "FAILED"})
        code, next_response = self.api_request(app, "/v1/events", cursor=cursor)
        self.assertGreater(int(next_response.decode().splitlines()[0].removeprefix("id: ")), cursor)

    def test_feature_missing_and_residual_identity(self):
        registry = FeatureRegistry([FeatureSpec("real_xg", "goals", "v1", "understat")])
        frozen = registry.snapshot({"real_xg": 2.1}, {}, as_of=self.clock.isoformat(),
                                   cutoff_date="2030-01-01", provider_version="fixture")
        self.assertIsNone(frozen["features"]["real_xg"]["value"])
        self.assertFalse(frozen["passed"])
        market = [.4, .3, .3]
        for actual, expected in zip(market_residual_probabilities(market, [0, 0, 0], scale=1), market):
            self.assertAlmostEqual(actual, expected, places=14)

    def test_support_ess_and_simulation_default_off(self):
        rows = [{"league": "test", "rules": "90_minutes", "phase": "T-1h", "weight": weight,
                 "event_time": "2029-01-01T00:00:00+08:00", "match_date": "2029-01-01",
                 "first_seen_at": "2029-01-01T00:00:00+08:00",
                 "available_at": "2029-01-02T00:00:00+08:00", "verified": True}
                for weight in (1, 1, 10)]
        support = similarity_support(rows, league="test", rules="90_minutes", phase="T-1h",
            cutoff_date="2030-01-01", as_of=self.clock, policy={"qualified": True, "minimum_n": 3, "minimum_ess": 3})
        self.assertAlmostEqual(support["ess"], 144 / 102)
        self.assertFalse(support["probability_adjustment_authorized"])
        returns = [(.6, 1), (.4, -1)]
        self.assertEqual(optimal_simulation_fraction(returns, single_cap=.1, remaining_day_cap=.05), 0)
        self.assertAlmostEqual(optimal_simulation_fraction(
            returns, single_cap=.1, remaining_day_cap=.05, enabled=True), .05)


if __name__ == "__main__":
    unittest.main()
