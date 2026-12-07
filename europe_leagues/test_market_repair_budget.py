"""Durable repair allowance, concurrent claims, and default live-route coverage."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from domain.market_quality import enforce_full_real_market_gate
from domain.prematch_pilot import run_market_pilot
from storage.market_repair_budget import MarketRepairBudget
from storage.revisions import RevisionRepository
from test_market_process import fixture


class MarketRepairBudgetTest(unittest.TestCase):
    def test_completed_capture_survives_restart_without_claiming_refresh(self):
        with TemporaryDirectory() as root:
            first = self.budget(root, clock=lambda: self.now)
            first.claim("refresh")
            source = fixture(self.now.isoformat())
            realtime = {"okooo": {"refreshed": True}, "prematch_pilot": {"status": "complete"}}
            first.save_completed_capture(source, realtime)
            second = self.budget(root, clock=lambda: self.now + timedelta(seconds=30))
            self.assertEqual(second.completed_capture(), (source, realtime))
            self.assertEqual(second.state()["refreshes"], 1)
            recovered = second.completed_capture()
            recovered[0]["大小球"].clear()
            self.assertEqual(second.completed_capture(), (source, realtime))
            self.assertIsNone(self.budget(root, clock=lambda: self.now + timedelta(seconds=601)).completed_capture())
            first.stop("pilot_market_access_verification_required")
            self.assertIsNone(second.completed_capture())

    def test_incomplete_or_future_capture_cannot_create_resume_checkpoint(self):
        with TemporaryDirectory() as root:
            budget = self.budget(root, clock=lambda: self.now)
            source = fixture(self.now.isoformat())
            realtime = {"okooo": {"refreshed": True}}
            for change in (lambda s: s.pop("大小球"),
                           lambda s: s.update(identity_verified=False),
                           lambda s: s.update(captured_at=(self.now + timedelta(seconds=1)).isoformat())):
                invalid = deepcopy(source)
                change(invalid)
                budget.save_completed_capture(invalid, realtime)
                self.assertIsNone(budget.completed_capture())

    def test_live_retry_reuses_acquired_three_markets_and_preserves_timestamp(self):
        from domain.live import LiveRefreshService
        from test_live_refresh_service import _DummyEwmaLearning
        with TemporaryDirectory() as root:
            service = LiveRefreshService(root, {}, _DummyEwmaLearning())
            source = fixture(self.now.isoformat())
            def refresh(**kwargs):
                kwargs["repair_budget"].claim("refresh")
                kwargs["realtime"]["okooo"].update(refreshed=True, refresh_status="complete")
                return deepcopy(source)
            arguments = dict(home_team="Home", away_team="Away", league_code="serie_a",
                match_date="2099-11-07", match_time="22:00", match_id="123", current_odds=None,
                force_refresh_odds=True, okooo_driver="local-chrome", okooo_headed=False,
                analysis_context={"market_repair_budget_id": "resume"})
            with patch.object(service, "hydrate_existing_snapshot_odds", return_value=None), \
                    patch.object(service, "refresh_live_snapshot", side_effect=refresh) as capture, \
                    patch("domain.live.auto_enrich_team_context_if_enabled"):
                first = service.prepare_prediction_inputs(**arguments)
                second = service.prepare_prediction_inputs(**arguments)
            capture.assert_called_once()
            self.assertTrue(second["realtime"]["okooo"]["resumed_completed_capture"])
            self.assertEqual(first["current_odds"], second["current_odds"])
            self.assertEqual(second["current_odds"]["captured_at"], self.now.isoformat())
            self.assertTrue(second["realtime"]["okooo"]["refreshed"])

    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.binding = {"kickoff": (self.now + timedelta(hours=2)).isoformat(),
                        "match_id": "123", "home_team": "Home", "away_team": "Away"}

    def budget(self, root, **kwargs):
        return MarketRepairBudget(root, self.binding, run_id="same-task", **kwargs)

    def test_refresh_and_repair_counts_survive_reconstruction(self):
        with TemporaryDirectory() as root:
            first = self.budget(root)
            first.claim("refresh")
            first.start_repair()
            first.claim("大小球")
            first.finish("大小球")
            second = self.budget(root)
            second.claim("refresh")
            for leg in ("refresh", "大小球"):
                with self.assertRaisesRegex(ValueError, "budget_exhausted"):
                    second.claim(leg)
            self.assertEqual(second.state()["attempts"], {"大小球": 1})
            self.assertEqual(second.state()["refreshes"], 2)
            history = RevisionRepository(root).history(first.KIND, first.run_id)
            self.assertEqual(len(history), 6)

    def test_concurrent_workers_cannot_both_claim_same_leg(self):
        with TemporaryDirectory() as root:
            first, second = self.budget(root), self.budget(root)
            first.start_repair()
            def claim(budget):
                try:
                    budget.claim("欧赔")
                    return "claimed"
                except ValueError:
                    return "exhausted"
            with ThreadPoolExecutor(max_workers=2) as workers:
                outcomes = list(workers.map(claim, (first, second)))
            self.assertCountEqual(outcomes, ["claimed", "exhausted"])

    def test_concurrent_graph_cannot_poison_worker_that_owns_capture(self):
        with TemporaryDirectory() as root:
            source = fixture(self.now.isoformat())
            source["identity_proof"] = {"match_id": "123", "source": "synthetic"}
            source.pop("大小球")
            budget = self.budget(root)
            def capture(_root, _snapshot, _market, *, check_deadline):
                other, audit = run_market_pilot(root, source, {"okooo": {"refreshed": True}},
                    kickoff=self.binding["kickoff"], budget=self.budget(root),
                    capture=Mock(side_effect=AssertionError("duplicate capture")))
                self.assertEqual(audit["status"], "pilot_market_repair_in_progress")
                self.assertEqual(other, source)
                check_deadline()
                fresh = fixture(datetime.now(timezone.utc).isoformat())
                fresh["identity_proof"] = source["identity_proof"]
                return fresh, "synthetic.json"
            _, audit = run_market_pilot(root, source, {"okooo": {"refreshed": True}},
                kickoff=self.binding["kickoff"], budget=budget, capture=capture)
            self.assertEqual(audit["status"], "complete")
            self.assertFalse(budget.state()["stop"])
            self.assertFalse(budget.state()["inflight"])

    def test_deadline_and_terminal_state_do_not_reset(self):
        with TemporaryDirectory() as root:
            first = self.budget(root, clock=lambda: self.now)
            first.start_repair()
            second = self.budget(root, clock=lambda: self.now + timedelta(seconds=121))
            with self.assertRaisesRegex(ValueError, "elapsed_deadline"):
                second.check()
            first.stop("pilot_market_access_verification_required")
            with self.assertRaisesRegex(ValueError, "verification"):
                self.budget(root).claim("亚值")

    def test_same_budget_id_cannot_change_fixture(self):
        with TemporaryDirectory() as root:
            self.budget(root)
            with self.assertRaisesRegex(ValueError, "identity_conflict"):
                MarketRepairBudget(root, {**self.binding, "away_team": "Other"},
                                   run_id="same-task")

    def test_crash_after_claim_cannot_repeat_capture_on_restart(self):
        with TemporaryDirectory() as root:
            source = fixture(self.now.isoformat())
            source["identity_proof"] = {"match_id": "123", "source": "synthetic"}
            source.pop("大小球")
            capture = Mock(side_effect=SystemExit("worker killed"))
            with self.assertRaises(SystemExit):
                run_market_pilot(root, source, {"okooo": {"refreshed": True}},
                    kickoff=self.binding["kickoff"], capture=capture, budget=self.budget(root))
            result, audit = run_market_pilot(root, source, {"okooo": {"refreshed": True}},
                kickoff=self.binding["kickoff"], capture=capture, budget=self.budget(root))
            capture.assert_called_once()
            self.assertEqual(result, source)
            self.assertEqual(audit["status"], "pilot_market_budget_exhausted")
            self.assertEqual(audit["attempts"], {"大小球": 1})

    def test_default_live_route_repairs_once_and_resume_stops_before_refresh(self):
        from domain.live import LiveRefreshService
        from test_live_refresh_service import _DummyEwmaLearning
        with TemporaryDirectory() as root:
            service = LiveRefreshService(root, {}, _DummyEwmaLearning())
            source = fixture(self.now.isoformat())
            source["identity_proof"] = {"match_id": "123", "source": "synthetic"}
            source.pop("大小球")
            def refresh(**kwargs):
                kwargs["repair_budget"].claim("refresh")
                kwargs["realtime"]["okooo"].update(attempted=True, refreshed=True,
                                                   refresh_status="partial")
                return deepcopy(source)
            arguments = dict(home_team="Home", away_team="Away", league_code="serie_a",
                match_date="2099-11-07", match_time="22:00", match_id="123", current_odds=None,
                force_refresh_odds=True, okooo_driver="local-chrome", okooo_headed=False,
                analysis_context={"market_repair_budget_id": "resume"})
            with patch.object(service, "hydrate_existing_snapshot_odds", return_value=None), patch.object(
                    service, "refresh_live_snapshot", side_effect=refresh) as initial, patch.object(
                    service, "ensure_totals_if_needed") as old, patch(
                    "collectors.okooo_pilot.capture_market",
                    side_effect=RuntimeError("transient_capture_failure")) as capture, patch(
                    "domain.live.auto_enrich_team_context_if_enabled"):
                prepared = service.prepare_prediction_inputs(**arguments)
                resumed = service.prepare_prediction_inputs(**arguments)
            initial.assert_called_once()
            capture.assert_called_once()
            old.assert_not_called()
            self.assertNotIn("prematch_pilot", prepared["analysis_context"])
            self.assertFalse(resumed["realtime"]["okooo"]["retryable"])
            for inputs in (prepared, resumed):
                blocked = enforce_full_real_market_gate({"realtime": inputs["realtime"]},
                    market_snapshot=inputs["current_odds"], require_live_refresh=True,
                    live_refresh_ok=inputs["realtime"]["okooo"]["refreshed"])
                self.assertTrue(blocked["prediction_blocked"])
                self.assertFalse(blocked["market_fetch_failure"]["retryable"])

    def test_browser_requests_and_cdp_receive_use_remaining_seconds(self):
        import okooo_save_snapshot as browser
        session = browser.LocalChromeSession(1234)
        session.check_deadline = lambda: .25
        with patch.object(browser.requests, "put") as request:
            request.return_value.status_code = 200
            session._new_target("about:blank")
            self.assertEqual(request.call_args.kwargs["timeout"], .25)
        session.ws = Mock()
        session.ws.recv.return_value = '{"id":1,"result":{"ok":true}}'
        self.assertEqual(session._cdp("Page.enable"), {"ok": True})
        self.assertEqual(session.ws.settimeout.call_args.args, (.25,))
        session.check_deadline = Mock(side_effect=ValueError("pilot_elapsed_deadline"))
        with self.assertRaisesRegex(ValueError, "elapsed_deadline"):
            session._cdp("Page.enable")
        self.assertEqual(session.ws.send.call_count, 1)
