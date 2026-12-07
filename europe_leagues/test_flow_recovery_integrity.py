"""隔离磁盘上的赛果、缓存与调度恢复回归；不联网、不发送消息。"""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import daily_auto_predict as scheduler
from domain.live import LiveRefreshService
from runtime import rag_store, result_sync
from scripts.sync_archive_actual_results import sync_archive_actual_results
from storage.archive import PredictionArchiveStore
from storage.revisions import RevisionRepository
from storage.sot_store import SotConflictError
import test_sot_runtime as sot_fixtures


class ResultAndRagIntegrityTest(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        helper = sot_fixtures.SotRuntimeTest()
        self.facade = helper.primary(self.root)
        self.mid = "premier_league_20261112_Home_Away"
        self.facade.record_prediction_entry(helper.prediction(
            self.mid, home_team="Home", away_team="Away", teams_match_id=self.mid,
            external_match_id="100123", storage_mode="league_sot"))
        self.result = {
            "match_id": self.mid, "teams_match_id": self.mid,
            "external_match_id": "100123", "league": "premier_league",
            "league_code": "premier_league", "match_date": "2026-11-12",
            "match_time": "20:00", "home_team": "Home", "away_team": "Away",
            "actual_score": "2-1", "actual_winner": "home",
        }
        self.facade.record_result(self.result)

    def test_withdrawn_teams_score_stays_pending_after_sync(self):
        teams = self.root / "premier_league/teams_2026-27.md"
        teams.parent.mkdir()
        teams.write_text(
            "| Date | Time | Home | Score | Away | Note |\n"
            "|-----|------|-----|------|-----|------|\n"
            "| 2026-11-12 | 20:00 | Home | - | Away | postponed |\n")
        registry = {self.mid: {
            **self.result, "status": "completed", "storage_mode": "league_sot"}}
        result_sync._save_registry(self.root, registry)
        with patch.object(result_sync, "_fetch_match_by_match_id", return_value=None), \
                patch.object(result_sync, "_fetch_finished_matches", return_value=[]):
            report = result_sync.sync_due_prediction_results(
                self.root, now=datetime(2026, 11, 24, 12))
        self.assertNotIn("already_completed", [row["reason"] for row in report["updates"]])
        self.assertEqual(result_sync._load_registry(self.root)[self.mid]["status"], "pending")
        archive = PredictionArchiveStore(self.root).load()[self.mid]
        self.assertEqual(archive["result_status"], "pending")
        self.assertNotIn("actual_score", archive)
        exported = json.loads(PredictionArchiveStore(self.root).path.read_text())
        self.assertNotIn("actual_score", exported[self.mid])
        connection = self.facade.store().read_connection()
        try:
            versions = connection.execute(
                "SELECT status,home_score,away_score FROM result_versions ORDER BY result_version"
            ).fetchall()
            self.assertEqual([tuple(row) for row in versions],
                             [("completed", 2, 1), ("pending", None, None)])
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM prediction_versions").fetchone()[0], 1)
        finally:
            connection.close()

    def test_revocation_is_idempotent_and_can_be_corrected(self):
        first = self.facade.revoke_result(self.result, reason="teams_score_removed")
        second = self.facade.revoke_result(self.result, reason="teams_score_removed")
        self.assertEqual(first["result_version"], second["result_version"])
        self.facade.record_result({**self.result, "actual_score": "0-1", "actual_winner": "away"})
        self.assertEqual(self.facade.load_archive_view()[self.mid]["actual_score"], "0-1")

    def test_concurrent_result_commit_prevents_stale_revocation(self):
        original = self.facade.store().current_result_version
        def concurrent_commit(mid):
            previous = original(mid)
            store.write_result(
                match_id=mid, status="completed", home_score=0, away_score=1, winner="away",
                source_name="test_concurrent_commit",
                payload={**self.result, "actual_score": "0-1", "actual_winner": "away"},
                expected_previous_version=previous)
            return previous
        store = self.facade.store()
        with patch.object(self.facade, "store", return_value=store), \
                patch.object(store, "current_result_version", side_effect=concurrent_commit):
            with self.assertRaises(SotConflictError):
                self.facade.revoke_result(self.result, reason="teams_score_removed")
        self.assertEqual(self.facade.load_archive_view()[self.mid]["actual_score"], "0-1")

    def rag_inputs(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        for name, value in (
                ("load_prediction_memory_samples", {"records_by_league": {}}),
                ("_annotate_elo_ratings", None), ("_odds_history_records", []),
                ("_snapshot_market_records", [])):
            stack.enter_context(patch.object(rag_store, name, return_value=value))
        return stack

    def test_rag_rebuild_binds_concurrent_result_to_actual_documents(self):
        stack = self.rag_inputs()
        original = rag_store._annotate_review_dimensions
        def commit_after_documents(documents, recent_days=30):
            original(documents, recent_days=recent_days)
            self.facade.record_result({**self.result, "actual_score": "0-1", "actual_winner": "away"})
        stack.enter_context(patch.object(rag_store, "_annotate_review_dimensions",
                                        side_effect=commit_after_documents))
        built = rag_store.build_hybrid_rag_index(self.root)
        scores = {case["actual_score"] for case in built["cases"]
                  if case.get("archive_key") == self.mid}
        self.assertEqual(scores, {"0-1"})
        self.assertEqual(built["registry"]["source_state"], rag_store._rag_source_state(self.root))
        with patch.object(rag_store, "build_hybrid_rag_index",
                          side_effect=AssertionError("stable cache should be reused")):
            self.assertEqual(rag_store.load_rag_cases(self.root)["cases"], built["cases"])

    def test_unstable_rag_sources_do_not_publish_documents(self):
        stack = self.rag_inputs()
        counter = [0]
        def update(documents, recent_days=30):
            counter[0] += 1
            self.facade.record_result({**self.result, "actual_score": f"{counter[0]}-0"})
        stack.enter_context(patch.object(rag_store, "_annotate_review_dimensions", side_effect=update))
        with self.assertRaisesRegex(RuntimeError, "rag_sources_changed"):
            rag_store.build_hybrid_rag_index(self.root)
        self.assertEqual(counter[0], 3)
        self.assertFalse(rag_store.rag_registry_path(self.root).exists())

    def test_manual_json_result_sync_refuses_primary_before_writing(self):
        archive = PredictionArchiveStore(self.root).path
        self.facade.export_archive(archive)
        before = archive.read_bytes()
        result = sync_archive_actual_results(str(self.root))
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(archive.read_bytes(), before)
        self.assertEqual(self.facade.store().current_result_version(self.mid), 1)


class SchedulerRecoveryIntegrityTest(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(TemporaryDirectory()))
        self.clock = datetime.now(scheduler.BEIJING_TZ).replace(
            minute=0, second=0, microsecond=0) + timedelta(hours=1)
        kickoff = self.clock + timedelta(minutes=60)
        self.match = {
            "league": "premier_league", "league_name": "fixture",
            "home_team": "A", "away_team": "B", "match_id": "fixture-only",
            "match_date": kickoff.date().isoformat(), "match_time": kickoff.strftime("%H:%M"),
            "kickoff": kickoff,
        }
        for name, value in (
                ("BASE_DIR", self.root), ("PREMATCH_STATE_FILE", self.root / "sent.json"),
                ("PREMATCH_RETRY_FILE", self.root / "retry.json"),
                ("now_beijing", lambda: self.clock)):
            self.stack.enter_context(patch.object(scheduler, name, value))
        self.stack.enter_context(patch.object(scheduler, "iter_upcoming_matches",
                                             return_value=[self.match]))
        for name in ("ResultManager", "register_validation_schedule", "require_current_code",
                     "send_summary_card"):
            self.stack.enter_context(patch.object(scheduler, name))
        self.stack.enter_context(patch("domain.prematch_freeze.freeze_prematch"))
        self.send = self.stack.enter_context(patch.object(scheduler, "send_league_card"))
        self.config = scheduler.SchedulerConfig(predict_retries=0)

    def run_poll(self):
        with scheduler.scheduled_batch("prematch"):
            scheduler.run_prematch("offline", self.config, service_only=True)

    def test_first_launch_persists_budget_and_cross_slot_interrupts_stop_at_three(self):
        with patch.object(scheduler, "_predict_once", side_effect=KeyboardInterrupt) as child:
            for _ in range(4):
                try:
                    self.run_poll()
                except KeyboardInterrupt:
                    pass
                self.assertIn(self.match["match_id"], scheduler.load_prematch_retries())
                self.clock += timedelta(minutes=10)
        self.assertEqual(child.call_count, 3)
        self.assertEqual(len(RevisionRepository(self.root).list_records("dag_run")), 3)
        self.assertEqual(scheduler.load_prematch_retries()[self.match["match_id"]]["remaining"], 0)
        self.send.assert_not_called()

    def test_live_node_lease_wait_does_not_charge_recovery_poll(self):
        with patch.object(scheduler, "_predict_once", side_effect=KeyboardInterrupt) as child:
            with self.assertRaises(KeyboardInterrupt):
                self.run_poll()
            before = scheduler.load_prematch_retries()[self.match["match_id"]]["remaining"]
            self.run_poll()
            self.run_poll()
        entry = scheduler.load_prematch_retries()[self.match["match_id"]]
        self.assertEqual(entry["remaining"], before)
        self.assertEqual(entry["reason"], "scheduler_predict_WAIT")
        self.assertEqual(child.call_count, 1)
        self.send.assert_not_called()

    def test_expired_same_slot_node_can_resume_within_match_budget(self):
        with patch.object(scheduler, "_predict_once", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_poll()
        records = RevisionRepository(self.root)
        with records.transaction() as connection:
            connection.execute("UPDATE dag_nodes SET lease_until=? WHERE node='predict'",
                               ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),))
        with patch.object(scheduler, "_predict_once",
                          return_value=scheduler.PredictOutcome("transient", None, "fetch_timeout")) as child:
            self.run_poll()
        self.assertEqual(child.call_count, 1)
        self.assertEqual(scheduler.load_prematch_retries()[self.match["match_id"]]["remaining"], 1)
        self.assertEqual(len(records.list_records("dag_run")), 1)


class ReportRefreshIntegrityTest(unittest.TestCase):
    def test_only_verified_live_report_receipt_reuses_refresh(self):
        from copy import deepcopy
        from types import SimpleNamespace
        with TemporaryDirectory() as root:
            service = LiveRefreshService(
                root, {"premier_league": {"name": "英超"}},
                SimpleNamespace(get_team_ewma_features=lambda **kwargs: {"available": False}))
            kickoff = datetime.now(scheduler.BEIJING_TZ) + timedelta(hours=3)
            day, minute = kickoff.strftime("%Y-%m-%d %H:%M").split()
            def snapshot(*args, **kwargs):
                market = sot_fixtures.complete_market(datetime.now(timezone.utc).isoformat())
                return ("fresh.json", {
                    **market, "match_id": "100123", "home_team": "Home", "away_team": "Away",
                    "match_date": day, "identity_verified": True,
                })
            request = dict(league_code="premier_league", match_date=day,
                           home_team="Home", away_team="Away", match_id="100123",
                           match_time=minute)
            with patch("domain.live.build_okooo_driver_chain", return_value=["offline"]), \
                    patch("domain.live.refresh_okooo_snapshot", side_effect=snapshot) as fetch, \
                    patch("domain.live.auto_enrich_team_context_if_enabled"):
                odds = service.refresh_report_match_odds(**request, current_odds=None)
                receipt = deepcopy(service.report_refresh_receipt)
                self.assertIsInstance(receipt, dict)
                prepared = service.prepare_prediction_inputs(
                    **request, current_odds=odds, force_refresh_odds=False,
                    okooo_driver="offline", okooo_headed=False,
                    analysis_context={"report_refresh_receipt": receipt})
                self.assertTrue(prepared["realtime"]["okooo"]["refreshed"])
                self.assertEqual(prepared["realtime"]["okooo"]["captured_at"], odds["captured_at"])
                fetch.assert_called_once()
                from domain.league_market_runtime import prediction_result
                with patch("domain.league_market_runtime.resolve_route", return_value={
                        "models": {"training_ids": {"market": ["sample"]}}}), \
                        patch("domain.fotmob_runtime.refresh_history",
                              side_effect=ValueError("provider_unavailable")) as history:
                    selected = prediction_result(
                        root, {}, {"passed": True}, **{
                            "league": request["league_code"], "match_date": day,
                            "home_team": "Home", "away_team": "Away", "match_time": minute,
                            "current_odds": prepared["current_odds"],
                            "realtime": prepared["realtime"],
                            "analysis_context": prepared["analysis_context"]})
                history.assert_called_once()
                self.assertEqual(selected["candidate_execution_error"], "provider_unavailable")
                changed = deepcopy(odds)
                changed["欧赔"]["final"]["home"] = 99
                rejected = service.prepare_prediction_inputs(
                    **request, current_odds=changed, force_refresh_odds=False,
                    okooo_driver="offline", okooo_headed=False,
                    analysis_context={"report_refresh_receipt": receipt})
                self.assertFalse(rejected["realtime"]["okooo"]["refreshed"])
                self.assertEqual(rejected["current_odds"], {})

    def test_nonempty_cached_report_odds_do_not_certify_live_refresh(self):
        from types import SimpleNamespace
        with TemporaryDirectory() as root:
            service = LiveRefreshService(root, {}, SimpleNamespace())
            odds = sot_fixtures.complete_market("2026-11-12T19:00:00+08:00")
            with patch.dict("os.environ", {"OKOOO_REFRESH_LIVE": "0"}):
                self.assertIs(service.refresh_report_match_odds(
                    league_code="premier_league", match_date="2099-01-01",
                    home_team="Home", away_team="Away", current_odds=odds), odds)
            self.assertIsNone(service.report_refresh_receipt)

    def test_invalid_time_identity_or_partial_market_has_no_report_receipt(self):
        from types import SimpleNamespace
        with TemporaryDirectory() as root:
            service = LiveRefreshService(root, {}, SimpleNamespace())
            for case in ("old_clock", "wrong_match", "partial"):
                def snapshot(*args, **kwargs):
                    market = sot_fixtures.complete_market(datetime.now(timezone.utc).isoformat())
                    market.update(match_id="100123", home_team="Home", away_team="Away",
                                  match_date="2099-01-01")
                    if case == "old_clock":
                        market["captured_at"] = "2026-11-12T19:00:00+08:00"
                    elif case == "wrong_match":
                        market["match_id"] = "999999"
                    else:
                        market.pop("大小球")
                    return ("fresh.json", market)
                with self.subTest(case=case), \
                        patch("domain.live.build_okooo_driver_chain", return_value=["offline"]), \
                        patch("domain.live.refresh_okooo_snapshot", side_effect=snapshot):
                    service.refresh_report_match_odds(
                        league_code="premier_league", match_date="2099-01-01",
                        home_team="Home", away_team="Away", match_id="100123", current_odds=None)
                    self.assertIsNone(service.report_refresh_receipt)

    def test_batch_report_passes_receipt_to_single_match_input_preparation(self):
        from types import SimpleNamespace
        from enhanced_prediction_workflow import EnhancedPredictor
        with TemporaryDirectory() as root:
            service = LiveRefreshService(root, {"premier_league": {"name": "英超"}},
                                         SimpleNamespace(get_team_ewma_features=lambda **kw: {}))
            kickoff = datetime.now(scheduler.BEIJING_TZ) + timedelta(hours=3)
            day, minute = kickoff.strftime("%Y-%m-%d %H:%M").split()
            observations = []
            runner = SimpleNamespace(
                live_refresh_service=service,
                snapshot_repository=SimpleNamespace(
                    fill_missing_current_odds=lambda league, date, matches: matches),
                writeback=SimpleNamespace(teams_file_path=lambda league: str(Path(root) / "teams.md")))
            def predict(home, away, league, date, **kwargs):
                prepared = service.prepare_prediction_inputs(
                    home_team=home, away_team=away, league_code=league, match_date=date,
                    current_odds=kwargs["current_odds"], match_id=kwargs["match_id"],
                    match_time=kwargs["match_time"], analysis_context=kwargs["analysis_context"],
                    force_refresh_odds=kwargs["force_refresh_odds"],
                    okooo_driver="offline", okooo_headed=False)
                observations.append(prepared)
                return {"prediction_blocked": True, "blocked_reason": "provider_unavailable"}
            runner.predict_match = predict
            def snapshot(*args, **kwargs):
                return ("fresh.json", {
                    **sot_fixtures.complete_market(datetime.now(timezone.utc).isoformat()),
                    "match_id": "100123", "home_team": "Home", "away_team": "Away", "match_date": day,
                })
            with patch("domain.live.build_okooo_driver_chain", return_value=["offline"]), \
                    patch("domain.live.refresh_okooo_snapshot", side_effect=snapshot) as fetch, \
                    patch("domain.live.auto_enrich_team_context_if_enabled"):
                report = EnhancedPredictor.generate_prediction_report(
                    runner, "premier_league", day, matches=[{
                        "home_team": "Home", "away_team": "Away",
                        "match_time": minute, "match_id": "100123"}],
                    persist=False, write_teams=False)
            self.assertEqual(report["prediction_count"], 1)
            self.assertTrue(observations[0]["realtime"]["okooo"]["refreshed"])
            fetch.assert_called_once()


if __name__ == "__main__":
    unittest.main()
