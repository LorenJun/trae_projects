"""本地交付恢复、模拟零仓位与脱敏观测；全部为隔离数据。"""
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import daily_auto_predict as scheduler
from domain.local_delivery import workspace_sender
from domain.operational_evidence import operational_report
from domain.prediction_evidence import BEIJING
from domain.publisher import Publisher
from domain.simulation_exposure import exposure_report
from storage.revisions import RevisionRepository, RevisionConflict, digest
from test_v2_contracts import qualified_fixture, isolate_acceptance_dependency


def append_in_worker(root):
    RevisionRepository(root).append("concurrent", "same", {"value": 1}, idempotency_key="same")


class DeliveryOperationsTest(unittest.TestCase):
    def setUp(self):
        self.acceptance_verifier = isolate_acceptance_dependency(self)
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.clock = datetime.now(BEIJING)
        self.records = RevisionRepository(self.root)

    def source(self):
        snapshot, policy, manifest = qualified_fixture(self.clock)
        for component in manifest["components"].values():
            path = self.root / component["path"]
            path.write_bytes(b"fixture-only")
            component["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        from domain.betting_decision import SCHEMA_VERSION
        kickoff = (self.clock + timedelta(hours=2)).replace(second=0, microsecond=0)
        return {"fixture_id": "fixture-only", "run_id": "run-only",
                "run_as_of": self.clock.isoformat(), "timestamp": self.clock.isoformat(),
                "match_date": kickoff.date().isoformat(), "match_time": kickoff.strftime("%H:%M"),
                "league_code": "test_league", "home_team": "A", "away_team": "B",
                "market_snapshot": snapshot, "market_chain_policy": policy, "model_manifest": manifest,
                "final_probabilities": {"home_win": .4, "draw": .3, "away_win": .3},
                "betting_decision": {"schema_version": SCHEMA_VERSION, "action": "no_bet"},
                "expires_at": (self.clock + timedelta(minutes=10)).isoformat()}

    def publication(self):
        publisher = Publisher(self.root)
        reference = publisher.freeze(self.source(), key="one", now=self.clock)
        self.assertTrue(reference["published"], reference)
        self.assertTrue(self.acceptance_verifier.called)
        return publisher, reference

    def test_workspace_receipt_restores_once_and_never_sends_external(self):
        publisher, reference = self.publication()
        outbox = publisher.enqueue(reference, channel="workspace", key="workspace-one")
        sender = workspace_sender(self.root)
        first = publisher.deliver(outbox, sender, authorized_channels={"workspace"}, now=self.clock)
        second = Publisher(self.root).deliver(outbox, sender, authorized_channels={"workspace"}, now=self.clock)
        self.assertEqual(first["status"], "DELIVERED")
        self.assertEqual(second["status"], "DELIVERED")
        files = list((self.root / ".okooo-scraper/runtime/public_deliveries").iterdir())
        self.assertEqual(len(files), 1)
        value = json.loads(files[0].read_text())
        self.assertEqual(value["publication_record_id"], reference["record_id"])
        self.assertFalse(value["simulation"]["enabled"])
        self.assertEqual(value["simulation"]["stake_fraction"], 0)
        self.assertEqual(len(self.records.list_records("delivery_event")), 1)

    def test_workspace_replay_checks_existing_body_and_channel(self):
        publisher, reference = self.publication()
        envelope = publisher.envelope(reference["prediction_id"], now=self.clock)
        sender, key = workspace_sender(self.root), digest("one")
        sender("workspace", envelope, idempotency_key=key)
        with self.assertRaises(RevisionConflict):
            sender("workspace", {**envelope, "home_team": "changed"}, idempotency_key=key)
        with self.assertRaises(ValueError):
            sender("feishu_card", envelope, idempotency_key=key)
        with self.assertRaises(ValueError):
            sender("workspace", envelope, idempotency_key="../../bad")

    def test_revoked_publication_cancels_queued_local_delivery(self):
        publisher, reference = self.publication()
        outbox = publisher.enqueue(reference, channel="workspace", key="revoke")
        publisher.revoke(reference["prediction_id"], reason="fixture_changed", now=self.clock)
        result = publisher.deliver(outbox, workspace_sender(self.root),
                                   authorized_channels={"workspace"}, now=self.clock)
        self.assertEqual(result["status"], "CANCELLED")
        self.assertFalse((self.root / ".okooo-scraper/runtime/public_deliveries").exists())

    def test_render_channels_use_same_reference_and_never_record_sent(self):
        from domain.publication import delivery_prediction
        _, reference = self.publication()
        source = {**self.source(), "publication_record": reference}
        values = [delivery_prediction(source, base_dir=self.root, now=self.clock, channel=channel)
                  for channel in ("html", "report", "feishu_card")]
        self.assertTrue(all(value["is_current"] for value in values))
        self.assertEqual(len({value["semantic_hash"] for value in values}), 1)
        self.assertEqual(len(self.records.list_records("delivery_request")), 3)
        self.assertEqual(self.records.list_records("delivery_event"), [])

    def test_unqualified_history_does_not_adjust_probabilities(self):
        from domain.inference import InferencePipelineService
        service = object.__new__(InferencePipelineService)
        baseline = {"home_win": .42, "draw": .30, "away_win": .28}
        adjusted, diagnostic = service.apply_live_outcome_adjustment(
            league_code="la_liga", final_prob=baseline,
            current_odds={"欧赔": {"final": {"home": 1.96, "draw": 3.30, "away": 4.10}},
                          "凯利": {"final": {"draw": .97}}},
            historical_odds_reference={"available": True,
                "summary": {"result_rates": {"平局": .8}},
                "market_alignment": {"aligned_count": 20, "avg_alignment_score": .99,
                                     "dominant_direction": "draw"}})
        self.assertEqual(adjusted, baseline)
        self.assertFalse(diagnostic["applied"])

    def test_zero_exposure_is_idempotent_and_correlated_by_fixture(self):
        self.publication()
        Publisher(self.root).freeze(self.source(), key="one", now=self.clock)
        report = exposure_report(self.records)
        self.assertEqual(report["records"], 1)
        self.assertEqual(report["same_fixture_exposure"], {"fixture-only": 0})
        self.assertEqual(report["total_fraction"], 0)
        self.assertFalse(report["parlay_value_available"])

    def test_operational_report_measures_wall_time_without_exception_body(self):
        self.records.append("dag_event", "run:predict",
            {"status": "RUNNING", "token": "t", "at": self.clock.isoformat()})
        self.records.append("dag_event", "run:predict",
            {"status": "FAILED", "token": "t", "at": (self.clock + timedelta(seconds=3)).isoformat(),
             "error": "https://private.invalid?token=do-not-output"})
        report = operational_report(self.records)
        self.assertEqual(report["node_timings"]["predict"]["p95_seconds"], 3)
        self.assertEqual(report["node_status_counts"], {"FAILED": 1})
        self.assertNotIn("do-not-output", json.dumps(report))
        self.assertFalse(report["p95_is_load_acceptance"])

    def test_scheduler_restores_publish_and_local_delivery_without_refetch(self):
        _, reference = self.publication()
        source = {**self.source(), "publication_record": reference}
        kickoff = datetime.fromisoformat(source["match_date"] + "T" + source["match_time"]).replace(tzinfo=BEIJING)
        match = {"league": "test_league", "home_team": "A", "away_team": "B",
                 "match_id": "123", "fixture_id": "fixture-only", "match_date": source["match_date"],
                 "match_time": source["match_time"], "kickoff": kickoff}
        with patch.object(scheduler, "BASE_DIR", self.root), \
                patch.object(scheduler, "now_beijing", return_value=self.clock), \
                patch.object(scheduler, "_predict_once",
                             return_value=scheduler.PredictOutcome("ok", source, "")) as fetch:
            for _ in range(2):
                with scheduler.scheduled_batch("prematch"):
                    outcome = scheduler.run_prediction(match)
                    self.assertEqual(outcome.status, "ok", outcome.reason)
        self.assertEqual(fetch.call_count, 1)
        self.assertTrue(fetch.call_args.args[0]["market_repair_budget_id"])
        run = self.records.list_records("dag_run")[0]["payload"]
        self.assertNotEqual(fetch.call_args.args[0]["market_repair_budget_id"],
                            self.records.list_records("dag_run")[0]["entity"])
        self.assertEqual(set(run["nodes"]), {"schedule", "predict", "publish", "deliver_workspace"})
        requests = self.records.list_records("delivery_request")
        self.assertEqual({row["payload"]["channel"] for row in requests},
                         {"workspace", "html", "report", "feishu_card", "fourteen_card"})
        self.assertEqual(len(self.records.list_records("delivery_event")), 1)

    def test_cross_slot_prediction_retries_preserve_market_budget_id(self):
        source = self.source()
        match = {"league": "test_league", "home_team": "A", "away_team": "B",
                 "match_id": "123", "fixture_id": "fixture-only",
                 "match_date": source["match_date"], "match_time": source["match_time"]}
        clock = [self.clock]
        with patch.object(scheduler, "BASE_DIR", self.root), patch.object(
                scheduler, "now_beijing", side_effect=lambda: clock[0]), patch.object(
                scheduler, "_predict_once",
                return_value=scheduler.PredictOutcome("blocked", None, "missing")) as fetch:
            for minutes in (0, 10):
                clock[0] = self.clock + timedelta(minutes=minutes)
                with scheduler.scheduled_batch("prematch"):
                    self.assertEqual(scheduler.run_prediction(match).status, "blocked")
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(fetch.call_args_list[0].args[0]["market_repair_budget_id"],
                         fetch.call_args_list[1].args[0]["market_repair_budget_id"])
        self.assertEqual(len(self.records.list_records("dag_run")), 2)

    def test_parallel_process_append_preserves_single_revision(self):
        self.records.append("seed", "schema", {})
        with get_context("spawn").Pool(4) as pool:
            pool.map(append_in_worker, [str(self.root)] * 12)
        self.assertEqual(len(self.records.history("concurrent", "same")), 1)


if __name__ == "__main__":
    unittest.main()
