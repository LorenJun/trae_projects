import json
import fcntl
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from domain.fourteen_market_trial import (
    analyze_authorized_issue, _atomic_write, _beijing_time, verify_pages, compare_market_basis,
)
from domain.lightweight_prediction import _build_over_under, _pick_top_scores
from domain.fourteen_issue_prediction import _ou_summary


class FourteenMarketTrialTest(unittest.TestCase):
    def fixtures(self):
        return {"issue": "29999", "notice_url": "https://m.okooo.com/sfc/",
                "matches": [{"issue": "29999", "slot": 1, "match_id": "123",
                             "league_name": "英冠", "home_team": "主队", "away_team": "客队",
                             "match_date": "2099-11-04", "match_time": "18:00"}]}

    def test_default_refresh_does_not_reuse_previous_result(self):
        payload = self.fixtures()
        previous = {"issue": "29999", "execution_policy": "user_authorized_issue_market_trial_v1",
                    "predictions": [{**payload["matches"][0], "mode": "market_trial",
                                     "result": {"source_page_checks": {"passed": True}}}]}
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "prediction.md"
            output.with_suffix(".json").write_text(json.dumps(previous))
            with patch("domain.fourteen_issue_prediction.load_issue_matches", return_value=payload), patch(
                "domain.fourteen_market_trial.subprocess.run",
                return_value=subprocess.CompletedProcess([], 1, "", "fetch unavailable"),
            ) as run:
                report = analyze_authorized_issue(base_dir=tmp, issue="29999",
                                                  output_path=str(output), write_output=False)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(report["success_count"], 0)

    def test_failed_collection_is_not_complete(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "domain.fourteen_issue_prediction.load_issue_matches", return_value=self.fixtures()
        ), patch("domain.fourteen_market_trial.subprocess.run",
                 return_value=subprocess.CompletedProcess([], 1, "", "fetch unavailable")):
            report = analyze_authorized_issue(base_dir=tmp, issue="29999", write_output=False)
        self.assertEqual(report["error_count"], 1)
        self.assertEqual(report["state"], "failed")

    def test_score_templates_do_not_claim_event_probabilities(self):
        scores = _pick_top_scores(probabilities={"home_win": .6, "draw": .25, "away_win": .15},
                                  prediction="主胜", handicap_value=-.5, home_water=1.9,
                                  away_water=1.9, ou_line=2.5, over_prob=.52, under_prob=.48)
        self.assertEqual(len(scores), 3)
        self.assertTrue(all(item[1] is None for item in scores))

    def test_asian_totals_prices_are_labelled_market_weights(self):
        for line in (2.0, 2.25, 2.5, 2.75, 3.0):
            with self.subTest(line=line):
                ou = _build_over_under({"大小球": {"final": {"line": line, "over": 1.9, "under": 2.0}}})
                self.assertAlmostEqual(ou["over"] + ou["under"], 1.0)
                self.assertEqual(ou.get("probability_semantics"), "price_implied_weight")
                self.assertIn("盘口权重", _ou_summary({"over_under": ou}))

    def test_output_preserves_previous_reports_and_unique_capture_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "prediction.md"
            output.write_text("previous report")
            old_json = '{"previous": true}'
            output.with_suffix(".json").write_text(old_json)
            with patch("domain.fourteen_issue_prediction.load_issue_matches", return_value=self.fixtures()), patch(
                "domain.fourteen_market_trial.subprocess.run",
                return_value=subprocess.CompletedProcess([], 1, "", "fetch unavailable")
            ) as run:
                first = analyze_authorized_issue(base_dir=tmp, issue="29999", output_path=str(output))
                second = analyze_authorized_issue(base_dir=tmp, issue="29999", output_path=str(output))
            self.assertNotEqual(first["evidence_dir"], second["evidence_dir"])
            saved = Path(first["evidence_dir"])
            self.assertEqual((saved / "previous_prediction.md").read_text(), "previous report")
            self.assertEqual((saved / "previous_prediction.json").read_text(), old_json)
            self.assertEqual(json.loads(output.with_suffix(".json").read_text())["run_id"], second["run_id"])
            commands = [call.args[0] for call in run.call_args_list]
            self.assertEqual(commands[0][commands[0].index("--out-dir") + 1], first["evidence_dir"])
            self.assertEqual(first["blocked_count"], 1)
            self.assertEqual(first["pending_slots"], [])

    def test_atomic_write_failure_keeps_complete_previous_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_text('{"old": true}')
            with patch("domain.fourteen_market_trial.os.replace", side_effect=OSError("disk unavailable")):
                with self.assertRaises(OSError):
                    _atomic_write(path, '{"new": true}')
            self.assertEqual(json.loads(path.read_text()), {"old": True})
            self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_concurrent_writer_is_rejected_before_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "prediction.md"
            with output.with_suffix(".lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with patch("domain.fourteen_issue_prediction.load_issue_matches") as load:
                    with self.assertRaisesRegex(ValueError, "trial_output_in_use"):
                        analyze_authorized_issue(base_dir=tmp, issue="29999", output_path=str(output))
                    load.assert_not_called()

    def test_explicit_resume_requires_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "domain.fourteen_issue_prediction.load_issue_matches", return_value=self.fixtures()
        ):
            with self.assertRaisesRegex(ValueError, "trial_resume_checkpoint_missing"):
                analyze_authorized_issue(base_dir=tmp, issue="29999", write_output=False, resume=True)

    def test_resume_rechecks_missing_evidence_and_collects_again(self):
        payload = self.fixtures()
        previous = {"issue": "29999", "execution_policy": "user_authorized_issue_market_trial_v1",
                    "predictions": [{**payload["matches"][0], "mode": "market_trial",
                                     "result": {"source_page_checks": {"passed": True},
                                                "snapshot_path": "/missing/frozen_snapshot.json"}}]}
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "prediction.md"
            output.with_suffix(".json").write_text(json.dumps(previous))
            with patch("domain.fourteen_issue_prediction.load_issue_matches", return_value=payload), patch(
                "domain.fourteen_market_trial.subprocess.run",
                return_value=subprocess.CompletedProcess([], 1, "", "fetch unavailable")
            ) as run:
                report = analyze_authorized_issue(base_dir=tmp, issue="29999",
                                                  output_path=str(output), write_output=False, resume=True)
            run.assert_called_once()
            self.assertEqual(report["success_count"], 0)
            self.assertIn("恢复证据失效", report["warnings"][-1])

    def test_access_block_lists_unexecuted_slots(self):
        payload = self.fixtures()
        payload["matches"].append({**payload["matches"][0], "slot": 2, "match_id": "456"})
        with tempfile.TemporaryDirectory() as tmp, patch(
            "domain.fourteen_issue_prediction.load_issue_matches", return_value=payload
        ), patch("domain.fourteen_market_trial.subprocess.run",
                 return_value=subprocess.CompletedProcess([], 1, "", "verification_required")) as run:
            report = analyze_authorized_issue(base_dir=tmp, issue="29999", write_output=False)
        run.assert_called_once()
        self.assertEqual(report["state"], "access_verification_required")
        self.assertEqual(report["pending_slots"], [2])
        self.assertEqual(report["blocked_count"], 1)

    def test_aware_capture_time_is_converted_instead_of_relabelled(self):
        self.assertEqual(_beijing_time("2026-11-04T09:00:00+00:00").hour, 17)
        self.assertEqual(_beijing_time("2026-11-04T17:00:00").hour, 17)

    def test_comparison_exposes_company_set_change_without_guessing_aliases(self):
        prior = {"亚值": {"companies": [{"company": "okooo:27"}, {"company": "okooo:84"}]}}
        current = {"亚值": {"companies": [{"company": "Bet365"}, {"company": "澳门彩票"}]}}
        comparison = compare_market_basis(prior, current)
        self.assertEqual(comparison["changed_markets"], ["亚值"])
        self.assertEqual(comparison["markets"]["欧赔"]["status"], "unverified_company_set")
        self.assertIn("不能全部归因", comparison["notice"])

    def test_comparison_ignores_row_order_but_retains_missing_identity_status(self):
        prior = {"欧赔": {"companies": [{"company": "okooo:27"}, {"company": "okooo:84"}]}}
        current = {"欧赔": {"companies": [{"company": "okooo:84"}, {"company": "okooo:27"}]}}
        comparison = compare_market_basis(prior, current)
        self.assertEqual(comparison["markets"]["欧赔"]["status"], "same_recorded_company_set")
        self.assertEqual(comparison["changed_markets"], [])
        self.assertEqual(comparison["markets"]["大小球"]["status"], "unverified_company_set")

    def test_resume_preserves_verified_result_after_json_round_trip(self):
        payload = self.fixtures()
        match = payload["matches"][0]
        match["match_date"] = "2020-11-04"
        dom = ('<div class="match-nav-content"><a href="/team/f1/">主队</a>'
               '<span class="date">2020-11-04 18:00</span><a href="/team/f2/">客队</a></div>'
               '<script>var matchStatusGlobal="-1";</script>')
        snapshot = {"match_id": "123", "captured_at": "2020-11-04T17:00:00+08:00"}
        for market, final in (
            ("欧赔", {"home": 2.0, "draw": 3.3, "away": 3.5}),
            ("亚值", {"home_water": 1.9, "away_water": 1.9, "handicap_value": -.25}),
            ("大小球", {"over": 1.9, "under": 1.9, "line": 2.5}),
        ):
            snapshot[market] = {"found": True, "final": final, "current_quote_document": {
                "status": 200, "from_cache": False, "body": dom, "observed_dom": dom,
                "raw_sha256": hashlib.sha256(dom.encode()).hexdigest(),
                "observed_dom_sha256": hashlib.sha256(dom.encode()).hexdigest(),
                "observation_url": "https://www.okooo.com/soccer/odds/?MatchID=123",
                "first_seen_at": snapshot["captured_at"],
            }}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.json"
            path.write_text(json.dumps(snapshot))
            result = {"source_page_checks": verify_pages(snapshot, match, base_dir=tmp),
                      "snapshot_path": str(path),
                      "snapshot_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                      "top_scores": [["1-0", .2]],
                      "over_under": {"available": True, "over": .52, "under": .48, "line": 2.5},
                      "persistence_time_gate": {"passed": True}}
            previous = {"issue": "29999", "execution_policy": "user_authorized_issue_market_trial_v1",
                        "predictions": [{**match, "mode": "market_trial", "result": result}]}
            output = Path(tmp) / "prediction.md"
            output.with_suffix(".json").write_text(json.dumps(previous))
            with patch("domain.fourteen_issue_prediction.load_issue_matches", return_value=payload), patch(
                "domain.fourteen_market_trial.subprocess.run"
            ) as run:
                report = analyze_authorized_issue(base_dir=tmp, issue="29999",
                                                  output_path=str(output), write_output=False, resume=True)
            run.assert_not_called()
            self.assertEqual(report["success_count"], 1)
            self.assertEqual(report["state"], "complete")
            restored = report["predictions"][0]["result"]
            self.assertEqual(restored["top_scores"], [["1-0", None]])
            self.assertEqual(restored["over_under"]["probability_semantics"], "price_implied_weight")
