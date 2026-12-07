"""Crash recovery exercises real disk checkpoints; external prediction/send are fakes."""
from contextlib import ExitStack
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import daily_auto_predict as dap
from runtime.code_version import SourceChanged
from runtime.nightly_recovery import NightlyRecovery
from runtime.prematch_delivery import PrematchDeliveries
from storage.revisions import RevisionRepository, digest


def fixture(home="A", league="premier_league", time="04:00"):
    return {
        "match_id": league + "_20261124_" + home + "_B", "external_match_id": "123",
        "league": league, "league_name": league, "home_team": home, "away_team": "B",
        "match_date": "2026-11-24", "match_time": time,
        "kickoff": dap.parse_kickoff("2026-11-24", time),
    }


class NightlyRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.clock = dap.parse_kickoff("2026-11-23", "20:00")
        self.matches = [fixture("A"), fixture("C", league="la_liga")]
        self.store = NightlyRecovery(self.root)
        self.config = dap.SchedulerConfig(predict_retries=0)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        for name, value in (
            ("BASE_DIR", self.root), ("now_beijing", lambda: self.clock),
            ("iter_upcoming_matches", lambda manager: self.matches),
        ):
            self.stack.enter_context(patch.object(dap, name, value))
        for name in ("ResultManager", "service_due_prematches", "register_validation_schedule",
                     "refresh_matchdays", "sync_postponed_schedules", "sync_upcoming_schedules",
                     "start_loop_cycle", "emit_loop_report", "build_and_send_web_screenshot",
                     "require_current_code", "send_summary_card"):
            self.stack.enter_context(patch.object(
                dap, name, return_value=[] if name == "refresh_matchdays" else 0))
        self.predict = self.stack.enter_context(patch.object(
            dap, "run_prediction", side_effect=lambda m, c: dap.PredictOutcome(
                "ok", {"home_team": m["home_team"], "away_team": m["away_team"]}, "")))
        self.send = self.stack.enter_context(patch.object(
            dap, "send_league_card", return_value={"status": "ACCEPTED"}))

    def register(self):
        return self.store.register(self.clock - timedelta(minutes=20),
                                   dap.nightly_window_end(self.clock), self.matches, "hook")

    def test_midnight_recovers_one_fixture_per_poll_and_preserves_window(self):
        cycle = self.register()
        self.clock = dap.parse_kickoff("2026-11-24", "00:20")
        dap.service_nightly_recovery("hook", self.config)
        self.assertEqual(self.predict.call_count, 1)
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(self.store.read()[cycle]["end"], "2026-11-24T06:00:00+08:00")
        # Another poll can serve the other match; completed cycle then stays idle.
        self.clock += timedelta(minutes=10)
        dap.service_nightly_recovery("hook", self.config)
        self.clock += timedelta(minutes=10)
        dap.service_nightly_recovery("hook", self.config)
        self.assertEqual(self.predict.call_count, 2)
        self.assertEqual(self.send.call_count, 2)

    def test_transient_timeout_retries_in_new_slot_but_verification_stops(self):
        self.matches = self.matches[:1]
        self.predict.side_effect = [
            dap.PredictOutcome("transient", None, "timeout"),
            dap.PredictOutcome("failed", None, "verification_required"),
        ]
        dap.run_nightly("hook", self.config)
        dap.service_nightly_recovery("hook", self.config)
        self.assertEqual(self.predict.call_count, 1)
        self.clock += timedelta(minutes=10)
        dap.service_nightly_recovery("hook", self.config)
        self.clock += timedelta(minutes=10)
        dap.service_nightly_recovery("hook", self.config)
        self.assertEqual(self.predict.call_count, 2)
        self.send.assert_not_called()
        entry = next(iter(next(iter(self.store.read().values()))["matches"].values()))
        self.assertEqual(entry["status"], "FAILED")

    def test_source_change_leaves_recoverable_inventory_with_finite_budget(self):
        self.matches = self.matches[:1]
        self.predict.side_effect = SourceChanged("changed")
        for _ in range(3):
            with self.assertRaises(SourceChanged):
                if not self.store.read():
                    dap.run_nightly("hook", self.config)
                else:
                    dap.service_nightly_recovery("hook", self.config)
            self.clock += timedelta(minutes=10)
        dap.service_nightly_recovery("hook", self.config)
        self.assertEqual(self.predict.call_count, 3)
        entry = next(iter(next(iter(self.store.read().values()))["matches"].values()))
        self.assertEqual(entry["status"], "CANCELLED")
        self.send.assert_not_called()

    def test_unknown_delivery_never_repredicts_or_resends(self):
        self.matches = self.matches[:1]
        self.send.return_value = {"status": "UNKNOWN"}
        dap.run_nightly("hook", self.config)
        self.clock += timedelta(minutes=10)
        dap.service_nightly_recovery("hook", self.config)
        self.assertEqual(self.predict.call_count, 1)
        self.assertEqual(self.send.call_count, 1)

    def test_waiting_prediction_retains_pending_inventory_and_claim_budget(self):
        self.matches = self.matches[:1]
        self.predict.side_effect = lambda m, c: dap.PredictOutcome(
            "waiting", None, "scheduler_predict_WAIT")
        dap.run_nightly("hook", self.config)
        for _ in range(4):
            self.clock += timedelta(minutes=10)
            dap.service_nightly_recovery("hook", self.config)
        entry = next(iter(next(iter(self.store.read().values()))["matches"].values()))
        self.assertEqual(entry["status"], "PENDING")
        self.assertEqual(entry["attempts"], 0)
        self.send.assert_not_called()

    def test_preparation_retries_are_bounded_without_another_prediction(self):
        self.matches = self.matches[:1]
        self.send.return_value = {"status": "RETRYABLE", "error": "render_failed"}
        dap.run_nightly("hook", self.config)
        for _ in range(4):
            self.clock += timedelta(minutes=10)
            dap.service_nightly_recovery("hook", self.config)
        self.assertEqual(self.predict.call_count, 1)
        self.assertEqual(self.send.call_count, 3)
        entry = next(iter(next(iter(self.store.read().values()))["matches"].values()))
        self.assertEqual(entry["status"], "CANCELLED")

    def test_remote_acceptance_persisted_in_publisher_is_not_replayed_after_crash(self):
        from domain.publisher import Publisher
        self.matches = self.matches[:1]
        publisher = Publisher(self.root)
        channel = "feishu_webhook:" + digest("hook")
        payload = {"prediction_id": "p", "record_id": "r", "channel": channel,
                   "retry_policy": "no_remote_replay"}
        publisher.records.append("delivery_request", "original-outbox", payload)
        with publisher.records.transaction() as connection:
            connection.execute("CREATE TABLE outbox(id TEXT PRIMARY KEY,payload TEXT,status TEXT,"
                               "attempt INTEGER DEFAULT 0,lease_until TEXT,error TEXT)")
            connection.execute("INSERT INTO outbox(id,payload,status) VALUES(?,?,'PENDING')",
                               ("original-outbox", json.dumps(payload)))
        remote_calls = []
        def remote(*args, **kwargs):
            remote_calls.append(kwargs["idempotency_key"])
            return {"accepted": True, "confirmed": False}
        def send(*args, **kwargs):
            outbox = kwargs["resume_outbox_id"] or "original-outbox"
            kwargs["on_prepared"](outbox)
            outcome = publisher.deliver(outbox, remote, authorized_channels={channel}, now=self.clock)
            if len(remote_calls) == 1 and self.clock.hour == 20:
                raise SourceChanged("crashed after remote acceptance was committed")
            return outcome
        self.send.side_effect = send
        with patch.object(publisher, "envelope", return_value={
                "is_current": True, "prediction_blocked": False}):
            with self.assertRaises(SourceChanged):
                dap.run_nightly("hook", self.config)
            self.clock = self.matches[0]["kickoff"] + timedelta(minutes=1)
            dap.service_nightly_recovery("hook", self.config)
        self.assertEqual(remote_calls, ["original-outbox"])
        self.assertEqual(self.predict.call_count, 1)

    def test_prepared_outbox_is_pinned_when_process_exits_during_send(self):
        self.matches = self.matches[:1]
        def interrupted(*args, **kwargs):
            kwargs["on_prepared"]("original-outbox")
            raise SourceChanged("changed")
        self.send.side_effect = interrupted
        with self.assertRaises(SourceChanged):
            dap.run_nightly("hook", self.config)
        self.clock += timedelta(minutes=10)
        def resumed(*args, **kwargs):
            self.assertEqual(kwargs["resume_outbox_id"], "original-outbox")
            return {"status": "ACCEPTED"}
        self.send.side_effect = resumed
        dap.service_nightly_recovery("hook", self.config)
        self.assertEqual(self.predict.call_count, 1)
        self.assertEqual(self.send.call_count, 2)
        checkpoint = next(iter(PrematchDeliveries(self.root, "nightly").read().values()))
        self.assertEqual(checkpoint["card"]["status"], "ACCEPTED")

    def test_accepted_send_before_cycle_update_is_reused_without_remote_call(self):
        self.matches = self.matches[:1]
        original = NightlyRecovery.update
        def interrupt(store, cycle, key, **fields):
            if fields.get("status") == "ACCEPTED":
                raise SourceChanged("changed after acceptance")
            return original(store, cycle, key, **fields)
        with patch.object(NightlyRecovery, "update", interrupt):
            with self.assertRaises(SourceChanged):
                dap.run_nightly("hook", self.config)
        self.clock += timedelta(minutes=10)
        dap.service_nightly_recovery("hook", self.config)
        self.assertEqual(self.predict.call_count, 1)
        self.assertEqual(self.send.call_count, 1)

    def test_schedule_change_and_expiry_cancel_old_fixture(self):
        cycle = self.register()
        self.matches[0] = {**self.matches[0], "kickoff": self.matches[0]["kickoff"] + timedelta(hours=1)}
        candidates = self.store.candidates("hook", self.clock, self.matches)
        self.assertEqual(len(candidates), 1)
        self.clock = dap.parse_kickoff("2026-11-24", "06:00")
        self.assertEqual(self.store.candidates("hook", self.clock, self.matches), [])
        self.assertTrue(all(e["status"] == "CANCELLED"
                            for e in self.store.read()[cycle]["matches"].values()))

    def test_native_fixture_change_cancels_recovery_without_prediction(self):
        self.matches = self.matches[:1]
        cycle = self.register()
        self.matches[0] = {**self.matches[0], "external_match_id": "replacement"}
        self.assertEqual(self.store.candidates("hook", self.clock, self.matches), [])
        self.assertEqual(next(iter(self.store.read()[cycle]["matches"].values()))["status"], "CANCELLED")
        self.predict.assert_not_called()

    def test_accepted_checkpoint_is_preserved_when_recovery_runs_after_kickoff(self):
        self.matches = self.matches[:1]
        cycle = self.register()
        deliveries = PrematchDeliveries(self.root, "nightly")
        key = deliveries.register(self.matches[0], {"home_team": "A"}, "hook")
        deliveries.update(key, "card", status="ACCEPTED")
        self.clock = self.matches[0]["kickoff"] + timedelta(minutes=1)
        self.assertEqual(self.store.candidates("hook", self.clock, []), [])
        self.assertEqual(next(iter(self.store.read()[cycle]["matches"].values()))["status"], "ACCEPTED")
        self.predict.assert_not_called()
        self.send.assert_not_called()

    def test_match_expiring_during_t1h_service_is_reported_as_blocked(self):
        self.matches = self.matches[:1]
        summaries = []
        def advance(*args):
            self.clock = self.matches[0]["kickoff"]
        with patch.object(dap, "service_due_prematches", side_effect=advance), \
             patch.object(dap, "send_summary_card", side_effect=lambda s, *a: summaries.append(s)):
            dap.run_nightly("hook", self.config)
        self.assertEqual(summaries[0].status(), "degraded")
        self.assertEqual(len(summaries[0].blocked), 1)
        self.predict.assert_not_called()
        self.send.assert_not_called()

    def test_candidate_preflight_preserves_attempt_budget_and_pending_status(self):
        from runtime.okooo_access import open_okooo_site_breaker
        open_okooo_site_breaker(str(dap.BASE_DIR), reason="http_429")
        summaries = []
        with patch.object(dap, "send_summary_card", side_effect=lambda s, *a: summaries.append(s)):
            dap.run_nightly("hook", self.config)
        self.predict.assert_not_called()
        entries = next(iter(self.store.read().values()))["matches"].values()
        self.assertTrue(all(e["status"] == "PENDING" and e["attempts"] == 0 for e in entries))
        self.assertEqual(len(summaries[0].deferred), len(self.matches))

    def test_t1h_work_has_priority_and_destination_is_bound(self):
        self.register()
        self.clock = self.matches[0]["kickoff"] - timedelta(minutes=65)
        dap.service_nightly_recovery("hook", self.config)
        self.predict.assert_not_called()
        self.assertEqual(self.store.candidates("other-hook", self.clock, self.matches), [])

    def test_inventory_survives_interruption_before_network_sync(self):
        with patch.object(dap, "sync_postponed_schedules", side_effect=SourceChanged("changed")):
            with self.assertRaises(SourceChanged):
                dap.run_nightly("hook", self.config)
        self.assertEqual(len(next(iter(self.store.read().values()))["matches"]), 2)
        self.clock += timedelta(minutes=10)
        dap.service_nightly_recovery("hook", self.config)
        self.assertEqual(self.predict.call_count, 1)

    def test_same_cycle_restart_keeps_original_left_boundary(self):
        self.register()
        self.clock += timedelta(hours=4)
        cycle = self.register()
        self.assertEqual(self.store.read()[cycle]["start"], "2026-11-23T19:40:00+08:00")

    def test_main_runs_recovery_after_successful_prematch_under_shared_lock(self):
        events = []
        with patch.object(dap, "scheduler_run_lock") as lock, \
             patch.object(dap, "scheduled_batch") as batch, \
             patch("okooo_save_snapshot.local_chrome_batch"), \
             patch.object(dap, "run_prematch", side_effect=lambda w: events.append("prematch") or 0), \
             patch.object(dap, "service_nightly_recovery", side_effect=lambda w, c: events.append("recovery") or 0), \
             patch("sys.argv", ["daily_auto_predict.py", "--mode", "prematch", "--webhook", "hook"]):
            lock.return_value.__enter__.return_value = True
            self.assertEqual(dap.main(), 0)
        self.assertEqual(events, ["prematch", "recovery"])
        lock.assert_called_once_with("prematch")

    def test_legacy_acceptance_reconciled_from_immutable_receipt(self):
        records = RevisionRepository(self.root)
        records.append("scheduler_batch", "old-batch", {
            "mode": "nightly", "as_of": self.clock.isoformat()})
        envelope = {k: self.matches[0][k] for k in (
            "home_team", "away_team", "match_date", "match_time")}
        envelope.update(match_id="123", league_code="premier_league")
        payload = {"channel": "feishu_webhook:" + digest("hook"),
                   "metadata": {"league_name": "赛前提前·英超"},
                   "members": [{"candidate_envelope": envelope}]}
        records.append("delivery_request", "old-outbox", payload)
        records.append("delivery_event", "old-outbox", {**payload, "status": "ACCEPTED"})
        with records.transaction() as connection:
            connection.execute("CREATE TABLE outbox(id TEXT, status TEXT, payload TEXT)")
            connection.execute("INSERT INTO outbox VALUES(?,?,?)",
                               ("old-outbox", "ACCEPTED", json.dumps(payload)))
        self.clock += timedelta(hours=5)
        self.store.bootstrap_legacy("hook", self.clock, self.matches, 6, 20)
        candidates = self.store.candidates("hook", self.clock, self.matches)
        self.assertEqual([m[2]["home_team"] for m in candidates], ["C"])
        batch = next(iter(self.store.read().values()))
        accepted = [e for e in batch["matches"].values() if e["status"] == "ACCEPTED"]
        self.assertEqual(accepted[0]["outbox_id"], "old-outbox")
        self.assertTrue(batch["legacy_reconciled"])

    def test_interrupted_legacy_reconciliation_cannot_release_unverified_candidates(self):
        records = RevisionRepository(self.root)
        records.append("scheduler_batch", "old-batch", {
            "mode": "nightly", "as_of": self.clock.isoformat()})
        original = records._read_rows
        def interrupted(query, parameters=()):
            if query.startswith("SELECT id,status,payload"):
                raise SourceChanged("interrupted legacy reconciliation")
            return original(query, parameters)
        with records.transaction() as connection:
            connection.execute("CREATE TABLE outbox(id TEXT, status TEXT, payload TEXT)")
        with patch.object(RevisionRepository, "_read_rows", side_effect=interrupted):
            with self.assertRaises(SourceChanged):
                self.store.bootstrap_legacy("hook", self.clock, self.matches, 6, 20)
        self.assertEqual(self.store.candidates("hook", self.clock, self.matches), [])
        self.store.bootstrap_legacy("hook", self.clock, self.matches, 6, 20)
        self.assertEqual(len(self.store.candidates("hook", self.clock, self.matches)), 2)


if __name__ == "__main__":
    unittest.main()
