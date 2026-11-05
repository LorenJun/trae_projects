"""采集、调度恢复、API负载和备份演练，网络仅访问临时本地服务。"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from wsgiref.simple_server import make_server, WSGIRequestHandler

from app.api_server import application, LocalThreadingServer
import daily_auto_predict as scheduler
from domain.actuarial_calibration import authorized, SCHEMA
from domain.evidence_records import record_schedule_capture
from domain.prediction_evidence import BEIJING
from storage.backup import backup_ledger, restore_ledger, verify_ledger
from storage.fixtures import FixtureRepository
from storage.frozen_inputs import bind_snapshot, release_snapshot, snapshot_state
from storage.revisions import RevisionRepository
from test_v2_contracts import qualified_fixture, isolate_acceptance_dependency, write_fixture_artifacts


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        pass


class RuntimeIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.records = RevisionRepository(self.root)
        self.clock = datetime.now(BEIJING)

    def schedule(self):
        return {"league_code": "la_liga", "date": (self.clock + timedelta(days=1)).date().isoformat(),
                "source_url": "https://m.okooo.com/soccer/league/31",
                "date_click": {"clicked": True}, "matches": [
                    {"match_id": "123", "home_team": "A", "away_team": "B",
                     "kickoff_time": "20:00", "status": "待进行", "raw_text": "A 20:00 B"}]}

    def capture(self, payload):
        return record_schedule_capture(self.root, payload, raw_uri=self.root / "schedule.json")

    def test_capture_maps_verified_row_and_same_identity_refresh_does_not_revise(self):
        payload = self.schedule()
        first = self.capture(payload)
        second = self.capture(payload)
        self.assertTrue(first["passed"])
        self.assertEqual(first["mappings"][0]["fixture_id"], second["mappings"][0]["fixture_id"])
        self.assertEqual(len(self.records.history("fixture", first["mappings"][0]["fixture_id"])), 1)
        self.assertEqual(len(self.records.list_records("schedule_evidence")), 2)

    def test_capture_rejects_failed_date_wrong_host_and_missing_time(self):
        original = self.schedule()
        for field, value in (("date_click", {"clicked": False}), ("source_url", "https://example.com"),
                             ("date", "invalid")):
            with self.subTest(field=field):
                result = self.capture({**original, field: value})
                self.assertFalse(result["passed"])
                self.assertEqual(result["mappings"], [])
        payload = deepcopy(original)
        payload["matches"][0]["kickoff_time"] = ""
        self.assertFalse(self.capture(payload)["passed"])
        self.assertEqual(self.records.list_records("fixture"), [])

    def test_capture_duplicate_and_reverse_identity_require_verification(self):
        payload = self.schedule()
        duplicates = {**payload, "matches": payload["matches"] * 2}
        self.assertFalse(self.capture(duplicates)["passed"])
        first = self.capture(payload)
        reversed_row = deepcopy(payload)
        reversed_row["matches"][0].update(home_team="B", away_team="A")
        result = self.capture(reversed_row)
        self.assertFalse(result["passed"])
        self.assertEqual(result["errors"][0]["reason"], "provider_identity_change_requires_manual_proof")
        self.assertEqual(len(self.records.history("fixture", first["mappings"][0]["fixture_id"])), 1)

    def test_capture_reschedule_cancels_registered_dag_and_preserves_mapping(self):
        from storage.run_dag import RunDAG
        payload = self.schedule()
        first = self.capture(payload)
        fixture_id = first["mappings"][0]["fixture_id"]
        now = datetime.now(BEIJING)
        dag = RunDAG(self.root)
        dag.create(run_id="run", as_of=now.isoformat(), deadline=(now + timedelta(hours=1)).isoformat(),
                   inputs={"fixture_id": fixture_id}, nodes={"predict": []})
        changed = deepcopy(payload)
        changed["matches"][0]["kickoff_time"] = "21:00"
        second = self.capture(changed)
        self.assertTrue(second["passed"])
        self.assertEqual(fixture_id, second["mappings"][0]["fixture_id"])
        self.assertEqual(second["mappings"][0]["fixture_revision"], 2)
        self.assertEqual(dag.execute("run", "predict", lambda *_a, **_k: {})["status"], "CANCELLED")

    def test_scheduler_restart_reuses_blocked_outcome_without_fetch(self):
        now = self.clock
        later = now + timedelta(hours=2)
        match = {"league": "la_liga", "home_team": "A", "away_team": "B",
                 "match_id": "fixture", "match_date": later.date().isoformat(),
                 "match_time": later.strftime("%H:%M"), "kickoff": later.replace(second=0, microsecond=0)}
        with patch.object(scheduler, "BASE_DIR", self.root), \
                patch.object(scheduler, "now_beijing", return_value=now), \
                patch.object(scheduler, "_predict_once",
                             return_value=scheduler.PredictOutcome("blocked", None, "missing_quote")) as fetch:
            with scheduler.scheduled_batch("prematch"):
                first = scheduler.run_prediction(match)
            with scheduler.scheduled_batch("prematch"):
                second = scheduler.run_prediction(match)
        self.assertEqual(first, second)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(len(self.records.list_records("dag_run")), 1)
        self.assertEqual(self.records.list_records("scheduler_outcome")[0]["payload"]["reason"], "missing_quote")

    def test_scheduler_new_slot_refreshes_again(self):
        now = self.clock
        later = now + timedelta(hours=2)
        match = {"league": "la_liga", "home_team": "A", "away_team": "B", "match_id": "fixture",
                 "match_date": later.date().isoformat(), "match_time": later.strftime("%H:%M"),
                 "kickoff": later.replace(second=0, microsecond=0)}
        with patch.object(scheduler, "BASE_DIR", self.root), \
                patch.object(scheduler, "_predict_once",
                             return_value=scheduler.PredictOutcome("blocked", None, "missing_quote")) as fetch:
            for clock in (now, now + timedelta(minutes=10)):
                with patch.object(scheduler, "now_beijing", return_value=clock), \
                        scheduler.scheduled_batch("prematch"):
                    scheduler.run_prediction(match)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(len(self.records.list_records("dag_run")), 2)

    def test_backup_restore_preserves_each_revision_and_rejects_overwrite(self):
        self.records.append("result", "A", {"score": "1-0"})
        self.records.append("result", "A", {"score": "1-1"})
        self.records.append("result", "A", {"score": "1-0"})
        source = self.root / "backup.sqlite3"
        snapshot = backup_ledger(self.root, source)
        restored_root = self.root / "restored"
        restored = restore_ledger(source, restored_root)
        self.assertEqual(snapshot["records"], 3)
        self.assertFalse(restored["sot_switched"])
        original = self.records.history("result", "A")
        recovered = RevisionRepository(restored_root).history("result", "A")
        self.assertEqual(original, recovered)
        with self.assertRaises(FileExistsError):
            restore_ledger(source, restored_root)
        with self.assertRaises(FileExistsError):
            backup_ledger(self.root, source)

    def test_backup_rejects_corrupt_chain_and_leaves_no_destination(self):
        self.records.append("result", "A", {"score": "1-0"})
        connection = sqlite3.connect(self.records.path)
        connection.execute("DROP TRIGGER immutable_update")
        connection.execute("UPDATE revisions SET payload='{}'")
        connection.commit()
        connection.close()
        destination = self.root / "bad.sqlite3"
        with self.assertRaisesRegex(ValueError, "chain"):
            backup_ledger(self.root, destination)
        self.assertFalse(destination.exists())

    def test_registered_calibration_allows_prior_cutoff_but_rejects_replaced_body(self):
        verifier = isolate_acceptance_dependency(self)
        clock = datetime(2030, 1, 2, 12, tzinfo=BEIJING)
        _, _, manifest = qualified_fixture(clock)
        model = {"schema": SCHEMA, "league": "test_league", "history_cutoff_exclusive": "2030-01-01",
                 "draw": {"passed": True, "schema": SCHEMA, "league": "test_league",
                          "kind": "draw", "validation_count": 30, "validation_days": 5, "parameter": .1}}
        manifest["parameters"] = {"actuarial_calibration": model}
        write_fixture_artifacts(manifest, self.root)
        bind_snapshot({"record_id": "fixture", "base_dir": str(self.root),
                       "snapshot": {"files": {}, "run_as_of": clock.isoformat()}})
        try:
            snapshot_state()["manifest"] = manifest
            self.assertTrue(authorized(model, "draw", league="test_league", cutoff="2030-01-02"))
            self.assertTrue(verifier.called)
            replaced = deepcopy(model)
            replaced["draw"]["parameter"] = .2
            self.assertFalse(authorized(replaced, "draw", league="test_league", cutoff="2030-01-02"))
            self.assertFalse(authorized(model, "draw", league="test_league", cutoff="2029-12-31"))
        finally:
            release_snapshot()
        self.assertFalse(authorized(model, "draw", league="test_league", cutoff="2030-01-02"))

    def test_api_local_concurrent_health_and_sse_do_not_create_database(self):
        token = "temporary-load-token"
        app = application(self.root, {hashlib.sha256(token.encode()).hexdigest(): "reader"})
        app.per_minute = 200
        server = make_server("127.0.0.1", 0, app, server_class=LocalThreadingServer,
                             handler_class=QuietHandler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            endpoint = f"http://127.0.0.1:{server.server_port}"
            def request(index):
                req = Request(endpoint + "/v1/health", headers={"Authorization": "Bearer " + token})
                with urlopen(req, timeout=5) as response:
                    return response.status, json.load(response)
            with ThreadPoolExecutor(max_workers=8) as pool:
                replies = list(pool.map(request, range(120)))
            self.assertEqual(len(replies), 120)
            self.assertTrue(all(code == 200 and body["status"] == "ready" for code, body in replies))
            req = Request(endpoint + "/v1/events", headers={"Authorization": "Bearer " + token})
            with urlopen(req, timeout=5) as response:
                self.assertIn(b"connected", response.read())
            self.assertFalse(self.records.path.exists())
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_api_concurrent_limit_is_exact(self):
        token = "temporary-token"
        app = application(self.root, {hashlib.sha256(token.encode()).hexdigest(): "reader"})
        app.per_minute = 10
        def request(index):
            codes = []
            app({"HTTP_AUTHORIZATION": "Bearer " + token, "REQUEST_METHOD": "GET",
                 "PATH_INFO": "/v1/health"}, lambda status, headers: codes.append(int(status[:3])))
            return codes[0]
        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(request, range(80)))
        self.assertEqual(codes.count(200), 10)
        self.assertEqual(codes.count(429), 70)
        self.assertFalse(self.records.path.exists())


if __name__ == "__main__":
    unittest.main()
