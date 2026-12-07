"""Synthetic graph execution and raw-evidence checks; no effect-estimation samples."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from collectors.okooo_pilot import capture_market
from domain.market_quality import assess_full_real_market, enforce_full_real_market_gate
from domain.prematch_pilot import run_market_pilot, run_risk_pilot
from storage.revisions import RevisionRepository
from test_international_return import evidence
from test_market_process import fixture
import test_market_capture_native as native_fixture


class TestPrematchPilot(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.kickoff = (self.now+timedelta(hours=2)).isoformat()
        self.snapshot = fixture(self.now.isoformat())
        self.snapshot["identity_proof"] = {"match_id": "123", "source": "synthetic"}
        self.realtime = {"okooo": {"refreshed": True}}

    def run_market(self, root, source=None, capture=None, **kwargs):
        return run_market_pilot(root, self.snapshot if source is None else source,
                                kwargs.pop("realtime", self.realtime),
                                kickoff=kwargs.pop("kickoff", self.kickoff),
                                capture=capture, **kwargs)

    def test_complete_market_never_retries_and_does_not_mutate_inputs(self):
        with TemporaryDirectory() as root:
            before = deepcopy(self.snapshot)
            capture = Mock(side_effect=AssertionError("must not refetch complete market"))
            result, audit = self.run_market(root, capture=capture)
            self.assertEqual(result, before)
            self.assertEqual(self.snapshot, before)
            self.assertEqual(audit["status"], "complete")
            self.assertFalse(audit["policy"]["production_qualified"])
            capture.assert_not_called()
            for ref in audit["event_references"]:
                record = RevisionRepository(root).get_record(ref["record_id"])
                self.assertEqual(record["kind"], "prematch_pilot_event")
                self.assertEqual(record["payload_hash"], ref["payload_hash"])

    def test_all_missing_markets_get_only_one_targeted_attempt(self):
        with TemporaryDirectory() as root:
            source = deepcopy(self.snapshot)
            for market in ("欧赔", "亚值", "大小球"):
                source.pop(market)
            capture = Mock(side_effect=RuntimeError("transient_capture_failure"))
            result, audit = self.run_market(root, source, capture)
            self.assertEqual([c.args[2] for c in capture.call_args_list], ["欧赔", "亚值", "大小球"])
            self.assertEqual(audit["attempts"], {"欧赔": 1, "亚值": 1, "大小球": 1})
            self.assertEqual(audit["status"], "pilot_market_budget_exhausted")
            gated = enforce_full_real_market_gate({"prediction": "主胜"}, market_snapshot=result)
            self.assertTrue(gated["prediction_blocked"])
            self.assertEqual(gated["final_probabilities"], {})
            self.assertEqual(result, source)

    def test_verification_stops_without_retry_even_with_usable_numbers(self):
        with TemporaryDirectory() as root:
            capture = Mock()
            _, audit = self.run_market(root, capture=capture,
                                      realtime={"okooo": {"refreshed": True, "verification_required": True}})
            self.assertEqual(audit["status"], "pilot_market_access_verification_required")
            capture.assert_not_called()

    def test_verification_on_missing_leg_stops_remaining_legs(self):
        with TemporaryDirectory() as root:
            source = deepcopy(self.snapshot)
            source.pop("欧赔")
            source.pop("大小球")
            capture = Mock(side_effect=ValueError("pilot_market_access_verification_required"))
            result, audit = self.run_market(root, source, capture)
            capture.assert_called_once()
            self.assertEqual(audit["attempts"], {"欧赔": 1})
            self.assertEqual(result, source)
            self.assertIn("verification", audit["status"])

    def test_missing_and_reached_kickoff_never_collect(self):
        for kickoff in ("", (self.now+timedelta(seconds=60)).isoformat()):
            with TemporaryDirectory() as root, self.subTest(kickoff=kickoff):
                capture = Mock()
                _, audit = self.run_market(root, capture=capture, kickoff=kickoff,
                                          clock=lambda: self.now)
                self.assertIn("kickoff", audit["status"])
                capture.assert_not_called()

    def test_failed_initial_refresh_cannot_reuse_complete_cache(self):
        with TemporaryDirectory() as root:
            capture = Mock()
            _, audit = self.run_market(root, capture=capture, realtime={"okooo": {"refreshed": False}})
            self.assertEqual(audit["status"], "pilot_initial_refresh_failed")
            capture.assert_not_called()

    def test_elapsed_deadline_stops_before_any_capture(self):
        with TemporaryDirectory() as root:
            capture = Mock()
            with patch("domain.prematch_pilot.time.monotonic", side_effect=[0., 121.]):
                _, audit = self.run_market(root, capture=capture)
            self.assertEqual(audit["status"], "pilot_elapsed_deadline")
            capture.assert_not_called()

    def test_cli_flag_reaches_predictor_and_reports_unexecuted_risk(self):
        from argparse import Namespace
        from app import cli
        args = Namespace(home_team="Home", away_team="Away", league="serie_a",
            date="2099-11-07", match_id="123", match_time="22:00", league_hint="",
            context_file="", no_write=True, json=True, okooo_driver="local-chrome",
            okooo_headed=False, prematch_pilot=True, market_repair_budget_id="resume-test")
        predictor = Mock()
        predictor.predict_match.return_value = {
            "prediction_blocked": True, "realtime": {"prematch_pilot": {"status": "missing_markets"}}}
        captured = {}
        with patch("domain.predictor.DomainPredictor", return_value=predictor), patch(
                "app.cli.load_analysis_context_file", return_value={}), patch(
                "app.cli.emit_response", side_effect=lambda payload, as_json: captured.update(payload)):
            cli.run_openclaw_predict_match(args)
        self.assertTrue(predictor.predict_match.call_args.kwargs["analysis_context"]["prematch_pilot"])
        self.assertEqual(predictor.predict_match.call_args.kwargs["analysis_context"][
            "market_repair_budget_id"], "resume-test")
        self.assertFalse(predictor.predict_match.call_args.kwargs["persist"])
        self.assertEqual(captured["data"]["prematch_pilot_market"]["status"], "missing_markets")
        self.assertEqual(captured["data"]["prematch_pilot_risk"]["reason"], "prediction_blocked")

    def test_blocked_public_diagnostics_never_expose_risk_probabilities_or_raw_bytes(self):
        from domain.publication import public_prediction
        source = {"prediction_blocked": True, "blocked_reason": "synthetic_missing_markets",
            "prematch_pilot_market": {"status": "missing_markets", "snapshot_path": "private",
                                     "attempts": {"大小球": 1}},
            "prematch_pilot_risk": {"status": "unknown", "raw_document": "private",
                "risk": {"wdl_probabilities": {"home_win": .99}, "important_tip": "private",
                         "asian_advice": "private", "forbid_single": True}}}
        output = public_prediction(source)
        self.assertNotIn("risk", output["prematch_pilot_risk"])
        self.assertNotIn("raw_document", output["prematch_pilot_risk"])
        self.assertNotIn("snapshot_path", output["prematch_pilot_market"])
        self.assertNotIn("final_probabilities", output)

    def test_wrong_match_or_capture_time_cannot_replace_market(self):
        for fault in ("identity", "old_capture", "future_capture"):
            with TemporaryDirectory() as root, self.subTest(fault=fault):
                source = deepcopy(self.snapshot)
                source.pop("大小球")
                def collect(_root, snapshot, market, *, check_deadline):
                    fresh = deepcopy(self.snapshot)
                    fresh["captured_at"] = datetime.now(timezone.utc).isoformat()
                    if fault == "identity":
                        fresh["match_id"] = "999"
                    else:
                        fresh["captured_at"] = (self.now+timedelta(
                            days=-1 if fault == "old_capture" else 1)).isoformat()
                    return fresh, "synthetic.json"
                capture = Mock(side_effect=collect)
                result, audit = self.run_market(root, source, capture)
                self.assertEqual(result, source)
                self.assertNotEqual(audit["status"], "complete")
                capture.assert_called_once()

    def test_only_missing_market_is_merged_with_immutable_raw_receipt(self):
        with TemporaryDirectory() as root:
            source = deepcopy(self.snapshot)
            source.pop("大小球")
            def collect(_root, snapshot, market, *, check_deadline):
                fresh = deepcopy(self.snapshot)
                fresh["captured_at"] = datetime.now(timezone.utc).isoformat()
                return fresh, "synthetic.json"
            capture = Mock(side_effect=collect)
            result, audit = self.run_market(root, source, capture)
            capture.assert_called_once()
            self.assertEqual(capture.call_args.args[2], "大小球")
            self.assertEqual(result["欧赔"]["final"], source["欧赔"]["final"])
            self.assertEqual(result["亚值"]["final"], source["亚值"]["final"])
            self.assertEqual(result["captured_at"], source["captured_at"])
            self.assertTrue(assess_full_real_market(result)["passed"])
            self.assertEqual(audit["status"], "complete")
            assembled = json.loads(Path(result["snapshot_path"]).read_text())
            self.assertIn("大小球", assembled["pilot_market_sources"])
            self.assertTrue(RevisionRepository(root).get_record(
                assembled["evidence_record"]["record_id"]))

    def test_late_capture_is_not_merged_even_when_complete(self):
        with TemporaryDirectory() as root:
            source = deepcopy(self.snapshot)
            source.pop("大小球")
            current = [self.now]
            def collect(_root, snapshot, market, *, check_deadline):
                current[0] = self.now+timedelta(hours=3)
                return self.snapshot, "synthetic.json"
            result, audit = self.run_market(root, source, collect, clock=lambda: current[0])
            self.assertEqual(result, source)
            self.assertEqual(audit["status"], "pilot_kickoff_deadline")

    def test_real_preserved_national_minutes_trigger_guard_without_probability_shift(self):
        with TemporaryDirectory() as root:
            projection, direction, context = evidence(root)
            context["status"] = "captured"
            before = deepcopy(projection)
            collect = Mock(return_value=context)
            _, review = run_risk_pilot(root, direction, projection, collect=collect)
            collect.assert_called_once_with(root, direction)
            self.assertEqual(review["status"], "verified")
            self.assertTrue(review["risk"]["forbid_single"])
            self.assertTrue(review["risk"]["deep_handicap"])
            self.assertEqual(review["risk"]["wdl_probabilities"], before["final_probabilities"])
            self.assertEqual(projection, before)
            self.assertFalse(review["probability_adjustment_applied"])
            self.assertEqual(review["travel"], "unknown")
            self.assertIn("market_review_snapshot", review["market_crosscheck"])
            from feishu_prediction_layout import new_information_lines
            lines = "\n".join(new_information_lines({"prematch_pilot_risk": review}))
            self.assertIn("禁止单胆", lines)
            self.assertIn("深盘", lines)
            self.assertIn("unknown", lines)

    def test_missing_national_evidence_remains_unknown(self):
        with TemporaryDirectory() as root:
            projection, direction, _ = evidence(root)
            collect = Mock(return_value={"status": "partial", "sources": []})
            _, review = run_risk_pilot(root, direction, projection, collect=collect)
            self.assertEqual(review["status"], "unknown")
            self.assertEqual(review["workload"], "missing_verified_player_load")
            self.assertFalse(review["risk"]["triggered"])
            self.assertEqual(review["arrival"], "unknown")
            from domain.publication import delivery_prediction
            output = delivery_prediction({"prediction_blocked": True,
                                          "prematch_pilot_risk": review})
            self.assertEqual(output["prematch_pilot_risk"]["callups"], "unknown")
            collect.assert_called_once()

    def test_national_binding_accepts_equivalent_timezone_and_rejects_other_instant(self):
        from domain.international_return import validate
        with TemporaryDirectory() as root:
            _, direction, context = evidence(root)
            target = deepcopy(direction["calculated"]["target"])
            from domain.prediction_evidence import BEIJING, parse_time
            instant = parse_time(target["kickoff"])
            target["kickoff"] = instant.astimezone(BEIJING).isoformat()
            validate(context, target)
            target["kickoff"] = (instant+timedelta(minutes=1)).isoformat()
            with self.assertRaises(ValueError):
                validate(context, target)

    def test_outer_prepare_never_recollects_completed_or_failed_pilot(self):
        from domain.prematch_information import prepare
        for review in ({"status": "verified"}, {"status": "unknown", "error": "capture_failed"}):
            with self.subTest(review=review), TemporaryDirectory() as root, patch(
                    "domain.prematch_information.collect") as collect:
                result = {"candidate_receipt": {"id": "synthetic"},
                          "prematch_pilot_risk": deepcopy(review)}
                before = deepcopy(result)
                self.assertIs(prepare(root, result), result)
                self.assertEqual(result, before)
                collect.assert_not_called()

    def test_corrupt_native_raw_bytes_are_rejected(self):
        with TemporaryDirectory() as root:
            projection, direction, context = evidence(root)
            context["status"] = "captured"
            Path(root, context["sources"][0]["raw_file"]).write_bytes(gzip.compress(b"bad"))
            _, review = run_risk_pilot(root, direction, projection,
                                       collect=Mock(return_value=context))
            self.assertEqual(review["status"], "unknown")
            self.assertIn("hash", review["error"])
            self.assertNotIn("risk", review)

    def test_national_verification_page_does_not_retry(self):
        with TemporaryDirectory() as root:
            projection, direction, _ = evidence(root)
            collect = Mock(return_value={"status": "access_blocked", "sources": []})
            _, review = run_risk_pilot(root, direction, projection, collect=collect)
            self.assertIn("access_blocked", review["error"])
            collect.assert_called_once()

    def test_live_preparation_selects_pilot_and_original_quality_gate_blocks_failure(self):
        from domain.live import LiveRefreshService
        from test_live_refresh_service import _DummyEwmaLearning
        with TemporaryDirectory() as root:
            service = LiveRefreshService(root, {"serie_a": {"name": "意甲"}}, _DummyEwmaLearning())
            def refresh(**kwargs):
                kwargs["realtime"]["okooo"].update(refreshed=True, refresh_status="complete")
                return deepcopy(self.snapshot)
            with patch.object(service, "hydrate_existing_snapshot_odds", return_value=self.snapshot), patch.object(
                    service, "refresh_live_snapshot", side_effect=refresh), patch.object(
                    service, "ensure_totals_if_needed") as old, patch(
                    "domain.prematch_pilot.run_market_pilot",
                    return_value=(self.snapshot, {"status": "pilot_kickoff_deadline"})) as graph, patch(
                    "domain.live.auto_enrich_team_context_if_enabled"):
                prepared = service.prepare_prediction_inputs(
                    home_team="Home", away_team="Away", league_code="serie_a", match_date="2099-11-07",
                    current_odds=None, match_id="123", force_refresh_odds=True, okooo_driver="local-chrome",
                    okooo_headed=False, match_time="22:00", analysis_context={"prematch_pilot": True})
            graph.assert_called_once()
            old.assert_not_called()
            self.assertFalse(prepared["realtime"]["okooo"]["refreshed"])
            result = enforce_full_real_market_gate({"prediction": "主胜"},
                market_snapshot=prepared["current_odds"], require_live_refresh=True,
                live_refresh_ok=prepared["realtime"]["okooo"]["refreshed"])
            self.assertTrue(result["prediction_blocked"])

    def test_collector_single_market_preserves_native_bytes_and_closes_session(self):
        import okooo_save_snapshot as browser
        source = deepcopy(self.snapshot)
        source["match_id"] = "12345"
        document = native_fixture.NativeMarketCaptureTest().phase_document(
            "大小球", ("1.9", "2.5", "1.9"), ("1.9", "2.5", "1.9"))
        document["first_seen_at"] = datetime.now(timezone.utc).isoformat()
        with TemporaryDirectory() as root, patch(
                "okooo_save_snapshot._ensure_local_chrome", return_value={"port": 1234}), patch(
                "okooo_save_snapshot.LocalChromeSession", autospec=True) as sessions, patch(
                "okooo_save_snapshot._open_ready"), patch(
                "okooo_save_snapshot._click_visible_text") as click, patch(
                "okooo_save_snapshot._page_blocked_now", return_value=False), patch(
                "okooo_save_snapshot._parse_totals_on_current_page",
                return_value=deepcopy(self.snapshot["大小球"])) as totals, patch(
                "okooo_save_snapshot._parse_asian_on_current_page") as asian, patch(
                "okooo_save_snapshot._parse_europe_on_current_page") as euro, patch(
                "okooo_save_snapshot._capture_current_quote_on_current_page", return_value=document):
            fresh, path = capture_market(root, source, "大小球", check_deadline=lambda: None)
            totals.assert_called_once()
            euro.assert_not_called()
            asian.assert_not_called()
            sessions.return_value.close.assert_called_once()
            self.assertEqual(click.call_count, 2)
            self.assertEqual(fresh["大小球"]["final"]["line"], 2.5)
            self.assertEqual(json.loads(Path(path).read_text())["大小球"]["current_quote_document"], document)


if __name__ == "__main__":
    unittest.main()
