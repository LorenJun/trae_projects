"""Permanent regressions for rolling denominators, docs and owned subprocesses."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from domain.live_validation import build_report, daily_cohorts
from runtime.processes import run_owned
from scripts.check_project_consistency import check, update_state
import okooo_save_snapshot as snapshot


class MaintenanceSafetyTest(unittest.TestCase):
    def test_daily_review_exit_and_dependency_gates_without_external_delivery(self):
        """模拟解释器记录调用，绝不执行真实业务或发送消息。"""
        script = Path(__file__).with_name("run_daily_review.sh").read_text()
        for review_exit, optional_exit, expected_calls in ((7, 0, 1), (0, 9, 6), (0, 0, 6)):
            with self.subTest(review=review_exit, optional=optional_exit), TemporaryDirectory() as directory:
                root = Path(directory)
                application = root / "europe_leagues"
                application.mkdir()
                fake_python = root / ".venv" / "bin" / "python3"
                fake_python.parent.mkdir(parents=True)
                fake_python.write_text(
                    '#!/bin/bash\nprintf "%s\\n" "$*" >> "' + str(root / "calls") + '"\n'
                    'if [[ "$*" == *sync-pending-results-review* ]]; then exit '
                    + str(review_exit) + '; fi\nexit ' + str(optional_exit) + '\n'
                )
                fake_python.chmod(0o755)
                isolated_script = application / "run_daily_review.sh"
                isolated_script.write_text(script)
                result = subprocess.run(["bash", str(isolated_script)], text=True,
                                        capture_output=True, timeout=10)
                self.assertEqual(result.returncode, review_exit, result.stderr)
                calls = (root / "calls").read_text().splitlines()
                self.assertEqual(len(calls), expected_calls)
                self.assertIn("sync-pending-results-review", calls[0])
                if review_exit:
                    self.assertIn("notifications skipped", (application / "auto_review_daily.log").read_text())
                else:
                    self.assertIn("sync-trial-reviews --json", calls[1])
                    self.assertIn("build_evidence_daily_report.py", calls[2])
                    self.assertIn("send_five_leagues_accuracy_card.py", calls[-1])
                    self.assertIn(f"trial feedback review end (exit {optional_exit})",
                                  (application / "auto_review_daily.log").read_text())

    def sample(self, fixture, day, **changes):
        return {"league": "la_liga", "mode": "CANDIDATE_FROZEN", "version": "v1",
                "model": "named_model", "arm": "A", "fixture_id": fixture, "day": day,
                "probabilities": {"home_win": .6, "draw": .2, "away_win": .2},
                "label": 0, **changes}

    def test_same_day_results_do_not_increase_prior_count(self):
        rows = [self.sample("1", "2026-11-01"), self.sample("2", "2026-11-01"),
                self.sample("3", "2026-11-02"), self.sample("4", "2026-11-02", arm="B"),
                self.sample("5", "2026-11-03")]
        result = daily_cohorts(rows, before_date="2026-11-03")
        arm_a = [row for row in result["daily_cohorts"] if row["arm"] == "A"]
        self.assertEqual([row["prior_samples"] for row in arm_a], [0, 2])
        self.assertEqual(result["exclusions"]["on_or_after_cutoff"], 1)
        self.assertEqual([row["prior_samples"] for row in result["daily_cohorts"]
                          if row["arm"] == "B"], [0])

    def test_duplicate_fixture_is_not_counted_twice_and_conflicts_reject(self):
        row = self.sample("1", "2026-11-01")
        result = daily_cohorts([row, row], before_date="2026-11-02")
        self.assertEqual(result["daily_cohorts"][0]["samples"], 1)
        with self.assertRaisesRegex(ValueError, "rolling_fixture_conflict"):
            daily_cohorts([row, {**row, "label": 2}], before_date="2026-11-02")

    def test_empty_ledger_does_not_create_database_or_claim_acceptance(self):
        with TemporaryDirectory() as directory:
            report = build_report(directory, before_date="2026-11-02",
                                  as_of="2026-11-02T12:00:00+08:00")
            self.assertEqual(report["status"], "INSUFFICIENT_LIVE_EVIDENCE")
            self.assertFalse(report["deployment_authorized"])
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_invalid_distribution_is_excluded_from_denominator(self):
        result = daily_cohorts([self.sample("1", "2026-11-01",
            probabilities={"home_win": float("nan"), "draw": .2, "away_win": .2})],
            before_date="2026-11-02")
        self.assertEqual(result["daily_cohorts"], [])
        self.assertEqual(result["exclusions"]["invalid_probability_or_label"], 1)

    def test_document_links_and_cli_options_are_checked_without_running_command(self):
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers().add_parser("predict-match")
        sub.add_argument("--league")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "README.md").write_text(
                "[缺失](missing.md)\n```bash\npython app/cli.py predict-match --stale x\n```\n"
                "```\n[示例](placeholder.md)\n```\n")
            result = check(root, cli_parser=parser)
            self.assertEqual({row["kind"] for row in result["errors"]},
                             {"missing_link", "unknown_option"})
            self.assertEqual(result["local_links"], 1)

    def test_inline_command_does_not_absorb_options_from_other_inline_example(self):
        parser = argparse.ArgumentParser()
        parser.add_subparsers().add_parser("predict-match")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "README.md").write_text(
                "`prediction_system.py predict-match` 或 `harness-run --pipeline test`\n")
            self.assertEqual(check(root, cli_parser=parser)["status"], "PASS")

    def test_owned_command_preserves_output_and_returncode(self):
        result = run_owned([sys.executable, "-c", "print('finished'); raise SystemExit(7)"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=3)
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout, "finished\n")

    def test_timeout_terminates_owned_command(self):
        with TemporaryDirectory() as directory:
            child_pid = Path(directory) / "child.pid"
            command = (
                "import subprocess,sys,time,pathlib; "
                "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'],"
                "start_new_session=True); "
                f"pathlib.Path({str(child_pid)!r}).write_text(str(child.pid)); "
                "print('markets_start',flush=True); time.sleep(30)"
            )
            sibling = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            try:
                with self.assertRaises(subprocess.TimeoutExpired) as caught:
                    run_owned([sys.executable, "-c", command], capture_output=True, timeout=2)
                self.assertIn(b"markets_start", caught.exception.output)
                self.assertEqual(caught.exception.owned_cleanup["status"], "complete")
                state = subprocess.run(
                    ["ps", "-p", child_pid.read_text(), "-o", "stat="],
                    capture_output=True, text=True).stdout.strip()
                self.assertTrue(not state or state.startswith("Z"), state)
                self.assertIsNone(sibling.poll())
            finally:
                sibling.terminate()
                sibling.wait(timeout=3)

    def test_browser_start_failure_has_attempt_stage_and_error_type(self):
        def unavailable(session):
            raise RuntimeError("Chrome binary missing")
        with patch.object(snapshot, "RETRY_DELAYS", [0]):
            result = snapshot._run_with_retries("test", "test", unavailable, lambda client: {})
        self.assertEqual(result["_attempts"][0]["stage"], "client_start")
        self.assertEqual(result["_attempts"][0]["error_type"], "RuntimeError")

    def test_browser_cleanup_failure_preserves_success_and_records_cleanup_error(self):
        class Browser:
            def close(self):
                raise OSError("close_failed")
        with patch.object(snapshot, "RETRY_DELAYS", [0]):
            result = snapshot._run_with_retries("test", "test", lambda session: Browser(),
                                                lambda client: {"found": True, "parsed": True})
        self.assertTrue(result["_attempts"][0]["success"])
        self.assertEqual(result["_attempts"][0]["cleanup_error"], "close_failed")

    def test_parent_exit_does_not_leave_child_holding_captured_output(self):
        command = ("import subprocess,sys; subprocess.Popen([sys.executable,'-c',"
                   "'import time; time.sleep(30)']); print('parent_complete')")
        with self.assertRaises(subprocess.TimeoutExpired):
            run_owned([sys.executable, "-c", command], capture_output=True, text=True, timeout=.2)

    def test_state_refresh_rejects_unverified_regression_before_writing(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "docs").mkdir()
            previous = {"source_layout": {"sources": 1, "counts": {}},
                        "code_regression": {"tests_run": 42}, "delivery_receipt": {"confirmed": False}}
            state = root / "docs/project_state_current.json"
            state.write_text(json.dumps(previous))
            (root / "docs/source_inventory.json").write_text(json.dumps({
                "files": [], "counts": {}, "formal_commands": []}))
            regression = root / "regression.json"
            regression.write_text(json.dumps({"status": "PASS", "shutdown_verified": False}))
            with self.assertRaisesRegex(ValueError, "regression_not_verified"):
                update_state(root, regression_report=regression)
            self.assertEqual(json.loads(state.read_text()), previous)
            update_state(root)
            current = json.loads(state.read_text())
            self.assertEqual(current["source_layout"]["sources"], 0)
            self.assertEqual(current["code_regression"], previous["code_regression"])
            self.assertEqual(current["delivery_receipt"], previous["delivery_receipt"])
