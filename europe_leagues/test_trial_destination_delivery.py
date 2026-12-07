"""Offline delivery identity checks with an in-memory revision repository."""
import hashlib
import json
import multiprocessing
import socket
import tempfile
import time
import unittest
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from domain.fourteen_market_trial import BEIJING, verify_pages
from send_fourteen_issue_card import deliver_trial_report
from storage.revisions import digest


class TrialDestinationDeliveryTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="trial-destination-")
        self.addCleanup(self.temporary.cleanup)
        self.root = self.temporary.name
        self.records = {}
        repository = Mock(spec=["get_record"])
        repository.get_record.side_effect = self.records.get
        self.addCleanup(patch.stopall)
        patch("storage.revisions.RevisionRepository", return_value=repository).start()
        patch.object(socket.socket, "connect", side_effect=AssertionError("network forbidden")).start()
        patch("sqlite3.connect", side_effect=AssertionError("database forbidden")).start()
        self.response = Mock(spec=requests.Response)
        self.response.status_code = 200
        self.response.json.return_value = {"code": 0}
        self.post = patch("requests.post", return_value=self.response).start()
        self.render = patch("send_fourteen_issue_card._render_issue_card", return_value={}).start()
        self.clock = datetime.now(BEIJING) - timedelta(seconds=1)
        self.report = self.make_report()

    def record(self, kind, entity, payload):
        record_id = f"record-{len(self.records)}"
        row = {"record_id": record_id, "kind": kind, "entity": entity,
               "payload": payload, "payload_hash": digest(payload),
               "recorded_at": self.clock.isoformat()}
        self.records[record_id] = row
        return {key: row[key] for key in ("record_id", "payload_hash")}

    def make_report(self, run_id="run", split_nights=False):
        directory = Path(self.root) / ".okooo-scraper/snapshots/runtime_only/trial_runs/29999" / run_id
        directory.mkdir(parents=True)
        report = {"issue": "29999", "run_id": run_id, "evidence_dir": str(directory),
                  "execution_policy": "user_authorized_issue_market_trial_v1",
                  "production_qualified": False, "generated_at": self.clock.isoformat(),
                  "state": "complete", "match_count": 14, "success_count": 14,
                  "blocked_count": 0, "error_count": 0, "predictions": []}
        fixtures = []
        for slot in range(1, 15):
            fixture = {"issue": "29999", "slot": slot, "match_id": str(slot),
                       "league_name": "\u6b27\u56fd\u8054" if slot <= 7 or split_nights else "\u82f1\u51a0",
                       "home_team": "Home", "away_team": "Away",
                       "match_date": "2099-11-05" if split_nights and slot > 7 else "2099-11-04",
                       "match_time": "18:00"}
            fixtures.append(fixture)
            dom = ('<div class="match-nav-content"><a href="/team/f1/">Home</a>'
                   f'<span class="date">{fixture["match_date"]} 18:00</span>'
                   '<a href="/team/f2/">Away</a></div>'
                   '<script>var matchStatusGlobal="-1";</script>')
            snapshot = {"match_id": str(slot), "captured_at": self.clock.isoformat()}
            for market, final in (
                ("\u6b27\u8d54", {"home": 2., "draw": 3.3, "away": 3.5}),
                ("\u4e9a\u503c", {"home_water": 1.9, "away_water": 1.9, "handicap_value": -.25}),
                ("\u5927\u5c0f\u7403", {"over": 1.9, "under": 1.9, "line": 2.5}),
            ):
                snapshot[market] = {"found": True, "final": final, "current_quote_document": {
                    "status": 200, "from_cache": False, "body": dom, "observed_dom": dom,
                    "raw_sha256": hashlib.sha256(dom.encode()).hexdigest(),
                    "observed_dom_sha256": hashlib.sha256(dom.encode()).hexdigest(),
                    "observation_url": f"https://m.okooo.com/match/odds.php?MatchID={slot}",
                    "first_seen_at": self.clock.isoformat()}}
            snapshot_path = directory / f"{slot}.json"
            snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
            result = {**{key: value for key, value in fixture.items() if key != "slot"},
                      "issue_slot": slot, "production_qualified": False,
                      "timestamp": self.clock.isoformat(), "market_snapshot": snapshot,
                      "snapshot_path": str(snapshot_path),
                      "snapshot_sha256": hashlib.sha256(snapshot_path.read_bytes()).hexdigest(),
                      "source_page_checks": verify_pages(snapshot, fixture, base_dir=self.root)}
            decision_path = directory / f"decision_{slot}.json"
            decision_path.write_text(json.dumps(result), encoding="utf-8")
            report["predictions"].append({**fixture, "result": result,
                "decision_sha256": hashlib.sha256(decision_path.read_bytes()).hexdigest()})
        report["trial_run_reference"] = self.record("fourteen_issue_trial_run", run_id,
            {"issue": "29999", "run_id": run_id, "generated_at": report["generated_at"],
             "matches": fixtures})
        for item, fixture in zip(report["predictions"], fixtures):
            item["decision_reference"] = self.record("fourteen_issue_trial_decision",
                f"{run_id}:{item['slot']}", {"run_reference": report["trial_run_reference"],
                                      "fixture": fixture, "result": item["result"]})
        return report

    def deliver(self, destination="https://a.invalid/secret-A", scope=None, report=None):
        return deliver_trial_report(report or self.report, destination, base_dir=self.root,
                                    match_date="fixture", scope_date=scope)

    def receipt(self, outcome):
        path = Path(outcome["receipt_path"])
        return path, json.loads(path.read_text(encoding="utf-8"))

    def test_other_destination_performs_its_own_post_and_keeps_secrets_out_of_receipts(self):
        first = self.deliver()
        second = self.deliver("https://b.invalid/secret-B")
        self.assertEqual((first["status"], second["status"]), ("ACCEPTED", "ACCEPTED"))
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual([call.args[0] for call in self.post.call_args_list],
                         ["https://a.invalid/secret-A", "https://b.invalid/secret-B"])
        self.assertNotEqual(first["receipt_path"], second["receipt_path"])
        for outcome in (first, second):
            path, receipt = self.receipt(outcome)
            self.assertEqual(receipt["run_reference"], self.report["trial_run_reference"])
            self.assertEqual(len(receipt["members"]), 14)
            self.assertEqual(receipt["members"][0]["decision_reference"],
                             self.report["predictions"][0]["decision_reference"])
            self.assertNotIn("secret-", path.read_text())
            self.assertNotIn(".invalid", path.read_text())

    def test_fully_accepted_scope_aliases_do_not_post_again(self):
        self.deliver()
        for scope in ("remaining", "2099-11-04", "night:2099-11-04"):
            self.assertEqual(self.deliver(scope=scope)["status"], "ACCEPTED")
        self.assertEqual(self.post.call_count, 1)

    def test_partial_accepted_overlap_blocks_unposted_members_without_claiming_acceptance(self):
        self.assertEqual(self.deliver(scope="night:2099-11-04")["status"], "ACCEPTED")
        outcome = self.deliver(scope="remaining")
        self.assertEqual(outcome["status"], "BLOCKED")
        self.assertEqual(outcome["remaining_slots"], list(range(8, 15)))
        self.assertEqual(self.post.call_count, 1)

    def test_unknown_partial_overlap_does_not_repost_or_fake_accept_remaining_members(self):
        self.post.side_effect = requests.exceptions.Timeout("secret-not-for-log")
        first = self.deliver(scope="night:2099-11-04")
        self.assertEqual(first["status"], "UNKNOWN")
        self.post.side_effect = None
        outcome = self.deliver(scope="remaining")
        self.assertEqual(outcome["status"], "UNKNOWN")
        self.assertEqual(outcome["remaining_slots"], list(range(8, 15)))
        self.assertEqual(self.post.call_count, 1)
        self.assertNotIn("secret-", self.receipt(first)[0].read_text())

    def test_unknown_destination_does_not_block_a_different_destination(self):
        self.post.side_effect = requests.exceptions.Timeout("not-for-log")
        self.assertEqual(self.deliver()["status"], "UNKNOWN")
        self.post.side_effect = None
        self.assertEqual(self.deliver("https://b.invalid/secret-B")["status"], "ACCEPTED")
        self.assertEqual(self.post.call_count, 2)

    def test_disjoint_night_scopes_send_only_their_actual_members(self):
        report = self.make_report(run_id="split", split_nights=True)
        first = self.deliver(report=report, scope="night:2099-11-04")
        second = self.deliver(report=report, scope="night:2099-11-05")
        self.assertEqual((first["status"], second["status"]), ("ACCEPTED", "ACCEPTED"))
        self.assertEqual([member["slot"] for member in self.receipt(first)[1]["members"]],
                         list(range(1, 8)))
        self.assertEqual([member["slot"] for member in self.receipt(second)[1]["members"]],
                         list(range(8, 15)))
        self.assertEqual(self.post.call_count, 2)
        overlap = self.deliver(report=report, scope="remaining")
        self.assertEqual(overlap["status"], "ACCEPTED")
        self.assertEqual(len(overlap["receipt_paths"]), 2)
        self.assertEqual(self.post.call_count, 2)

    def test_different_runs_keep_independent_delivery_identity(self):
        self.assertEqual(self.deliver()["status"], "ACCEPTED")
        other = self.make_report(run_id="other")
        self.assertEqual(self.deliver(report=other)["status"], "ACCEPTED")
        self.assertEqual(self.post.call_count, 2)

    def test_unknown_scope_allows_only_a_disjoint_explicit_night_scope(self):
        report = self.make_report(run_id="split-unknown", split_nights=True)
        self.post.side_effect = requests.exceptions.Timeout("not-for-log")
        self.assertEqual(self.deliver(report=report, scope="night:2099-11-04")["status"], "UNKNOWN")
        self.post.side_effect = None
        second = self.deliver(report=report, scope="night:2099-11-05")
        self.assertEqual(second["status"], "ACCEPTED")
        self.assertEqual([member["slot"] for member in self.receipt(second)[1]["members"]],
                         list(range(8, 15)))
        outcome = self.deliver(report=report, scope="remaining")
        self.assertEqual(outcome["status"], "UNKNOWN")
        self.assertEqual(self.post.call_count, 2)

    def test_sending_after_receipt_commit_interruption_is_unknown_on_restart(self):
        from domain.fourteen_market_trial import _atomic_write
        writes = 0

        def interrupt_final_write(path, text):
            nonlocal writes
            writes += 1
            if writes == 2:
                raise OSError("simulated receipt commit interruption")
            return _atomic_write(path, text)

        with patch("domain.fourteen_market_trial._atomic_write", side_effect=interrupt_final_write):
            with self.assertRaises(OSError):
                self.deliver()
        self.assertEqual(self.deliver(scope="remaining")["status"], "UNKNOWN")
        self.assertEqual(self.post.call_count, 1)

    def test_legacy_receipts_are_unknown_for_any_destination_and_remain_unchanged(self):
        directory = Path(self.report["evidence_dir"])
        for status in ("accepted", "unknown", "retryable", "cancelled"):
            with self.subTest(status=status):
                path = directory / "feishu_delivery.json"
                text = json.dumps({"status": status, "run_id": "run"})
                path.write_text(text)
                self.assertEqual(self.deliver()["status"], "UNKNOWN")
                self.assertEqual(self.deliver("https://b.invalid/secret-B")["status"], "UNKNOWN")
                self.assertEqual(path.read_text(), text)
        self.post.assert_not_called()

    def test_receipt_binding_changes_never_reuse_acceptance_or_repost(self):
        first = self.deliver()
        path, original = self.receipt(first)
        for key, value in (("run_reference", {}), ("members", []),
                           ("destination_digest", digest("https://b.invalid/secret-B"))):
            with self.subTest(key=key):
                path.write_text(json.dumps({**original, key: value}))
                self.assertEqual(self.deliver()["status"], "UNKNOWN")
                self.assertEqual(self.post.call_count, 1)
        path.write_text(json.dumps(original))

    def test_accepted_repeat_checks_complete_report_and_frozen_files_after_expiry(self):
        first = self.deliver()
        future = datetime(2100, 1, 1, tzinfo=BEIJING)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return future.astimezone(tz) if tz else future.replace(tzinfo=None)

        with patch("domain.fourteen_market_trial.datetime", Clock), patch(
                "send_fourteen_issue_card.datetime", Clock):
            self.assertEqual(self.deliver()["status"], "ACCEPTED")
            changed = deepcopy(self.report)
            changed["predictions"].pop()
            self.assertNotEqual(self.deliver(report=changed)["status"], "ACCEPTED")
            changed = deepcopy(self.report)
            changed["predictions"][0]["decision_reference"]["payload_hash"] = "changed"
            self.assertNotEqual(self.deliver(report=changed)["status"], "ACCEPTED")
            Path(self.report["predictions"][0]["result"]["snapshot_path"]).write_text("{}")
            self.assertNotEqual(self.deliver()["status"], "ACCEPTED")
        self.assertEqual(self.post.call_count, 1)
        self.assertEqual(self.receipt(first)[1]["status"], "accepted")

    def test_cancelled_is_not_accepted_and_does_not_automatically_retry(self):
        self.response.json.return_value = {"code": 1}
        self.assertEqual(self.deliver()["status"], "CANCELLED")
        self.assertEqual(self.deliver()["status"], "CANCELLED")
        self.assertEqual(self.post.call_count, 1)

    def test_only_rate_limit_retries_and_attempts_remain_bounded(self):
        self.response.status_code = 429
        with patch("domain.external_delivery.time.sleep"):
            self.assertEqual(self.deliver()["status"], "RETRYABLE")
        self.assertEqual(self.post.call_count, 3)
        self.response.status_code = 200
        self.assertEqual(self.deliver("https://b.invalid/secret-B")["status"], "ACCEPTED")
        self.assertEqual(self.post.call_count, 4)

    def test_rate_limit_budget_survives_restarts_and_scope_aliases(self):
        self.response.status_code = 429
        with patch("domain.external_delivery.time.sleep"):
            first = self.deliver()
            for scope in (None, "remaining", "2099-11-04", "night:2099-11-04"):
                outcome = self.deliver(scope=scope)
                self.assertEqual(outcome["status"], "BLOCKED")
                self.assertEqual(outcome["error"], "trial_delivery_attempts_exhausted")
        self.assertEqual(first["status"], "RETRYABLE")
        self.assertEqual(self.post.call_count, 3)
        self.assertEqual(self.receipt(first)[1]["attempt_count"], 3)

    def test_partial_rate_limit_overlap_cannot_reset_member_budget(self):
        self.response.status_code = 429
        with patch("domain.external_delivery.time.sleep"):
            first = self.deliver(scope="night:2099-11-04")
            outcome = self.deliver(scope="remaining")
        self.assertEqual(self.receipt(first)[1]["attempt_count"], 3)
        self.assertEqual(outcome["status"], "BLOCKED")
        self.assertEqual(outcome["exhausted_slots"], list(range(1, 8)))
        self.assertEqual(self.post.call_count, 3)

    def test_disjoint_members_and_runs_have_their_own_rate_limit_budget(self):
        report = self.make_report(run_id="rate-split", split_nights=True)
        self.response.status_code = 429
        with patch("domain.external_delivery.time.sleep"):
            first = self.deliver(report=report, scope="night:2099-11-04")
            second = self.deliver(report=report, scope="night:2099-11-05")
            third = self.deliver()
        self.assertEqual([self.receipt(outcome)[1]["attempt_count"]
                          for outcome in (first, second, third)], [3, 3, 3])
        self.assertEqual(self.post.call_count, 9)
        self.assertEqual(self.deliver(report=report, scope="remaining")["status"], "BLOCKED")
        self.assertEqual(self.post.call_count, 9)

    def test_uncounted_retryable_receipts_never_grant_a_new_budget(self):
        first = self.deliver()
        path, original = self.receipt(first)
        self.post.reset_mock()
        for schema in ("fourteen_trial_delivery_v1", "fourteen_trial_delivery_v2"):
            with self.subTest(schema=schema):
                prior = {key: value for key, value in original.items() if key != "attempt_count"}
                prior.update(schema=schema, status="retryable")
                text = json.dumps(prior)
                path.write_text(text)
                self.assertEqual(self.deliver()["status"], "UNKNOWN")
                self.assertEqual(self.deliver(scope="remaining")["status"], "UNKNOWN")
                self.assertEqual(path.read_text(), text)
        self.post.assert_not_called()

    def test_sending_commit_deadline_failure_cleans_unposted_state(self):
        from domain.fourteen_market_trial import _atomic_write

        for kickoff_gate in (False, True):
            for previous_post in (False, True):
                with self.subTest(kickoff_gate=kickoff_gate, previous_post=previous_post):
                    if kickoff_gate:
                        self.clock = datetime(2099, 11, 4, 17, 59, 29, tzinfo=BEIJING)
                    current = [self.clock if kickoff_gate else
                               self.clock + timedelta(seconds=3599)]
                    before = None

                    class Clock(datetime):
                        @classmethod
                        def now(cls, tz=None):
                            return current[0].astimezone(tz) if tz else current[0].replace(tzinfo=None)

                    def delayed_write(path, text):
                        _atomic_write(path, text)
                        if json.loads(text)["status"] == "sending":
                            current[0] += timedelta(seconds=2)

                    with patch("domain.fourteen_market_trial.datetime", Clock), patch(
                            "send_fourteen_issue_card.datetime", Clock):
                        report = self.make_report(run_id=f"commit-{kickoff_gate}-{previous_post}")
                        if previous_post:
                            self.response.status_code = 429
                            with patch("domain.external_delivery.time.sleep",
                                       side_effect=RuntimeError("restart")):
                                with self.assertRaisesRegex(RuntimeError, "restart"):
                                    self.deliver(report=report)
                            path = next(Path(report["evidence_dir"]).glob("feishu_delivery*.json"))
                            before = path.read_text()
                        self.post.reset_mock()
                        self.response.status_code = 200
                        with patch("domain.fourteen_market_trial._atomic_write",
                                   side_effect=delayed_write):
                            reason = "deadline_reached" if kickoff_gate else "refresh_expired"
                            with self.assertRaisesRegex(ValueError, f"trial_delivery_{reason}"):
                                self.deliver(report=report)
                        self.post.assert_not_called()
                        paths = list(Path(report["evidence_dir"]).glob("feishu_delivery*.json"))
                        if previous_post:
                            self.assertEqual(len(paths), 1)
                            self.assertEqual(paths[0].read_text(), before)
                            self.assertEqual(json.loads(before)["attempt_count"], 1)
                        else:
                            self.assertEqual(paths, [])
                        current[0] -= timedelta(seconds=2)
                        resumed = self.deliver(report=report, scope="remaining")
                        self.assertEqual(resumed["status"], "ACCEPTED")
                        self.assertEqual(self.post.call_count, 1)

    def test_cross_scope_resume_consumes_only_remaining_attempts(self):
        self.response.status_code = 429
        with patch("domain.external_delivery.time.sleep", side_effect=RuntimeError("restart")):
            with self.assertRaisesRegex(RuntimeError, "restart"):
                self.deliver(scope="night:2099-11-04")
        with patch("domain.external_delivery.time.sleep"):
            outcome = self.deliver(scope="remaining")
        self.assertEqual(outcome["status"], "BLOCKED")
        self.assertEqual(self.receipt(outcome)[1]["attempt_count"], 2)
        self.assertEqual(self.post.call_count, 3)
        self.assertEqual(self.deliver(scope="remaining")["status"], "BLOCKED")
        self.assertEqual(self.post.call_count, 3)

    def test_invalid_attempt_counts_fail_closed_without_overwriting_receipts(self):
        first = self.deliver()
        path, original = self.receipt(first)
        self.post.reset_mock()
        for count in (None, True, 0, -1, 4, "1", 1.5):
            with self.subTest(count=count):
                text = json.dumps({**original, "status": "retryable", "attempt_count": count})
                path.write_text(text)
                self.assertEqual(self.deliver()["status"], "UNKNOWN")
                self.assertEqual(path.read_text(), text)
        self.post.assert_not_called()

    def test_uncounted_retryable_blocks_only_its_bound_members(self):
        for schema in ("fourteen_trial_delivery_v1", "fourteen_trial_delivery_v2"):
            with self.subTest(schema=schema):
                report = self.make_report(run_id=schema, split_nights=True)
                first = self.deliver(report=report, scope="night:2099-11-04")
                path, original = self.receipt(first)
                prior = {key: value for key, value in original.items() if key != "attempt_count"}
                prior.update(schema=schema, status="retryable")
                text = json.dumps(prior)
                path.write_text(text)
                self.post.reset_mock()
                self.assertEqual(self.deliver(report=report, scope="remaining")["status"], "UNKNOWN")
                self.post.assert_not_called()
                second = self.deliver(report=report, scope="night:2099-11-05")
                self.assertEqual(second["status"], "ACCEPTED")
                self.assertEqual([member["slot"] for member in self.receipt(second)[1]["members"]],
                                 list(range(8, 15)))
                self.assertEqual(self.post.call_count, 1)
                self.assertEqual(path.read_text(), text)

    def test_bound_v1_terminal_receipts_preserve_their_original_semantics(self):
        first = self.deliver()
        path, original = self.receipt(first)
        self.post.reset_mock()
        for status, expected in (("accepted", "ACCEPTED"), ("sending", "UNKNOWN"),
                                 ("unknown", "UNKNOWN"), ("cancelled", "CANCELLED")):
            with self.subTest(status=status):
                prior = {key: value for key, value in original.items() if key != "attempt_count"}
                prior.update(schema="fourteen_trial_delivery_v1", status=status)
                text = json.dumps(prior)
                path.write_text(text)
                self.assertEqual(self.deliver()["status"], expected)
                self.assertEqual(path.read_text(), text)
        self.post.assert_not_called()

    def test_retryable_restart_still_verifies_frozen_files(self):
        self.response.status_code = 429
        with patch("domain.external_delivery.time.sleep", side_effect=RuntimeError("restart")):
            with self.assertRaisesRegex(RuntimeError, "restart"):
                self.deliver()
        path = next(Path(self.report["evidence_dir"]).glob("feishu_delivery*.json"))
        text = path.read_text()
        Path(self.report["predictions"][0]["result"]["snapshot_path"]).write_text("{}")
        self.response.status_code = 200
        self.assertEqual(self.deliver(scope="remaining")["status"], "UNKNOWN")
        self.assertEqual(self.post.call_count, 1)
        self.assertEqual(path.read_text(), text)

    def test_final_post_check_uses_exact_refresh_and_kickoff_boundaries(self):
        from domain.fourteen_market_trial import _atomic_write

        for kickoff_gate in (False, True):
            for past_boundary in (False, True):
                with self.subTest(kickoff_gate=kickoff_gate, past_boundary=past_boundary):
                    self.clock = datetime(2099, 11, 4, 17, 59, 29, tzinfo=BEIJING)
                    current = [self.clock]

                    class Clock(datetime):
                        @classmethod
                        def now(cls, tz=None):
                            return current[0].astimezone(tz) if tz else current[0].replace(tzinfo=None)

                    def write_at_boundary(path, text):
                        _atomic_write(path, text)
                        if json.loads(text)["status"] == "sending":
                            seconds = 1 if kickoff_gate else 3600
                            current[0] = self.clock + timedelta(seconds=seconds)
                            if past_boundary:
                                current[0] += timedelta(microseconds=1)

                    with patch("domain.fourteen_market_trial.datetime", Clock), patch(
                            "send_fourteen_issue_card.datetime", Clock):
                        # Refresh-only cases use the following night's far-away kickoff.
                        report = self.make_report(
                            run_id=f"boundary-{kickoff_gate}-{past_boundary}", split_nights=True)
                        self.post.reset_mock()
                        with patch("domain.fourteen_market_trial._atomic_write",
                                   side_effect=write_at_boundary):
                            scope = "night:2099-11-04" if kickoff_gate else "night:2099-11-05"
                            if kickoff_gate or past_boundary:
                                reason = "deadline_reached" if kickoff_gate else "refresh_expired"
                                with self.assertRaisesRegex(ValueError, f"trial_delivery_{reason}"):
                                    self.deliver(report=report, scope=scope)
                                self.post.assert_not_called()
                                self.assertEqual(list(Path(report["evidence_dir"]).glob(
                                    "feishu_delivery*.json")), [])
                            else:
                                self.assertEqual(self.deliver(report=report, scope=scope)["status"],
                                                 "ACCEPTED")
                                self.assertEqual(self.post.call_count, 1)

    def test_encoded_payload_size_is_checked_before_sending_receipt_or_post(self):
        self.render.return_value = {"content": "\u4e2d" * 7000}
        with self.assertRaisesRegex(ValueError, "webhook_payload_too_large"):
            self.deliver()
        self.post.assert_not_called()
        self.assertEqual(list(Path(self.report["evidence_dir"]).glob("feishu_delivery*.json")), [])

    def test_render_and_rate_limit_wait_cannot_extend_original_refresh_deadline(self):
        for limit in (False, True):
            with self.subTest(rate_limit=limit):
                current = [self.clock + timedelta(seconds=3599)]

                class Clock(datetime):
                    @classmethod
                    def now(cls, tz=None):
                        return current[0].astimezone(tz) if tz else current[0].replace(tzinfo=None)

                def advance(*args, **kwargs):
                    current[0] = self.clock + timedelta(seconds=3601)
                    return {}

                self.post.reset_mock()
                self.response.status_code = 429 if limit else 200
                with patch("domain.fourteen_market_trial.datetime", Clock), patch(
                        "send_fourteen_issue_card.datetime", Clock), patch(
                        "send_fourteen_issue_card._render_issue_card",
                        return_value={}) as render, patch(
                        "domain.external_delivery.time.sleep", side_effect=advance):
                    if not limit:
                        render.side_effect = advance
                    with self.assertRaisesRegex(ValueError, "trial_delivery_refresh_expired"):
                        self.deliver()
                self.assertEqual(self.post.call_count, 1 if limit else 0)
                for path in Path(self.report["evidence_dir"]).glob("feishu_delivery*.json"):
                    self.assertEqual(json.loads(path.read_text())["status"], "retryable")
                    path.unlink()

    def test_cross_scope_processes_share_lock_and_each_decision_posts_once(self):
        context = multiprocessing.get_context("fork")
        start = context.Event()
        results = context.Queue()
        marker = Path(self.root) / "posts"

        def post(*args, **kwargs):
            with marker.open("a") as stream:
                stream.write("post\n")
            time.sleep(.15)
            return {"accepted": True, "confirmed": False}

        def worker(scope):
            start.wait(5)
            try:
                results.put(self.deliver(scope=scope)["status"])
            except BaseException as exc:
                results.put(type(exc).__name__)

        with patch("domain.external_delivery._post_webhook", side_effect=post):
            processes = [context.Process(target=worker, args=(scope,))
                         for scope in (None, "remaining")]
            try:
                for process in processes:
                    process.start()
                start.set()
                for process in processes:
                    process.join(10)
                    self.assertEqual(process.exitcode, 0)
                self.assertEqual([results.get(timeout=2) for _ in processes],
                                 ["ACCEPTED", "ACCEPTED"])
                self.assertEqual(marker.read_text().splitlines(), ["post"])
            finally:
                for process in processes:
                    if process.is_alive():
                        process.terminate()
                        process.join(5)
                results.close()
                results.join_thread()


if __name__ == "__main__":
    unittest.main()
