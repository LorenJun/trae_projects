"""五项 P1 的离线回归；文件、时钟、浏览器及预测器均隔离。"""
from datetime import datetime, timedelta
from io import BytesIO
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import Mock, patch

from app.api import PredictionAPI
from domain.prediction_evidence import BEIJING
from result_manager import ResultManager
import okooo_save_snapshot as snapshot


class InferenceChainRegressionTest(unittest.TestCase):
    def test_xga_support_uses_opponent_conceded_goals(self):
        from types import SimpleNamespace
        from domain.inference_rules.xg import _detect_xg_overheat
        context = SimpleNamespace(
            XG_OVERHEAT_ENABLED=True, XG_OVERHEAT_LEAGUES={"premier_league"},
            XG_OVERHEAT_RECENT_N=6, XG_OVERHEAT_MARGIN_THRESHOLD=.3,
            _norm_xg_team=lambda team: team,
            _recent_xg_means=lambda rows, *args, **kwargs: rows,
            postprocess_service=SimpleNamespace(rank_outcomes=lambda p: [("主胜", .6)]))
        for home_xga, away_xga, margin, applied in ((.5, 2, .75, True), (2, .5, -.75, False)):
            context._load_team_xg = lambda league: {"Home": (1, home_xga), "Away": (1, away_xga)}
            result = _detect_xg_overheat(context, "premier_league", "Home", "Away",
                                        "2026-11-05", {"home_win": .6, "draw": .25, "away_win": .15})
            self.assertEqual(result["xg_margin"], margin)
            self.assertEqual(result["applied"], applied)

    def test_world_cup_excludes_target_day_future_and_invalid_dates(self):
        from enhanced_prediction_workflow import EnhancedPredictor
        markdown = ("### 小组赛第1轮\n"
                    "| 2026-06-11 | 20:00 | Home | 0-2 | Prior | - |\n"
                    "| 2026-06-18 | 20:00 | Home | 5-0 | Target | - |\n"
                    "| 2026-06-24 | 20:00 | Home | 4-0 | Future | - |\n"
                    "| invalid | 20:00 | Home | 4-0 | Unknown | - |\n")
        result = EnhancedPredictor._extract_world_cup_group_form(markdown, "Home", "2026-06-18")
        self.assertEqual(result["played"], 1)
        self.assertEqual(result["losses"], 1)
        self.assertEqual(result["gf"], 0)
        self.assertFalse(EnhancedPredictor._extract_world_cup_group_form(markdown, "Home", "invalid")["available"])

    def test_memory_review_counts_nonpush_stakes_and_excludes_neutral(self):
        from app.cli import _build_memory_review_summary
        entries = []
        for line, score in (("大球 2.75", "2-1"), ("大球 2.25", "1-1"), ("中性 大球 2.5", "2-1")):
            entries.append("- [premier_league|probe] 2026-11-04 20:00 Home vs Away\n"
                           f"  预测: 主胜 (60%) | 比分: 2-1 | 大小球: {line}\n"
                           f"  赛果: 主胜 {score}\n")
        result = _build_memory_review_summary(entries)
        self.assertEqual([item["ou_status"] for item in result["parsed_entries"]], ["半赢", "半输", "缺失"])
        self.assertEqual(result["ou_hits"], .5)
        self.assertEqual(result["ou_candidates"], 1)
        self.assertIn("走水份额 1", result["markdown"])

    def test_harness_preserves_blocked_artifact_and_stops_dependents(self):
        from harness.core import HarnessPipeline, PipelineStage
        downstream = Mock(return_value={})
        result = HarnessPipeline("probe", "predict", "test", [
            PipelineStage("predict", "prediction", lambda context: {
                "prediction_blocked": True, "blocked_reason": "missing_totals",
                "persisted": {"enabled": False}}, artifact_key="predict"),
            PipelineStage("delivery", "delivery", downstream)]).execute({})
        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["stages"][0]["error"], "missing_totals")
        self.assertFalse(result["artifacts"]["predict"]["persisted"]["enabled"])
        downstream.assert_not_called()


class P1ResultTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "europe_leagues"
        (self.root / "la_liga").mkdir(parents=True)
        self.path = self.root / "la_liga" / "teams_2026-27.md"
        self.path.write_text(
            "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
            "| 2026-10-29 | 21:00 | Alpha | - | Beta | 预测:主胜 信心:0.61 |\n"
        )
        self.manager = ResultManager(base_dir=str(self.root))

    def test_reverse_identity_rejected_without_runtime_fallback_even_force(self):
        before = self.path.read_bytes()
        for force in (False, True):
            with self.subTest(force=force):
                with self.assertRaisesRegex(ValueError, "reverse_match_identity_unverified"):
                    self.manager.save_result(
                        "Beta vs Alpha", 2, 0, league="la_liga",
                        date_override="2026-10-29", force=force, refresh_derivatives=False)
                self.assertEqual(self.path.read_bytes(), before)
                self.assertEqual(self.manager.prediction_archive_store.load(), {})

    def test_direct_asymmetric_score_and_winner_stay_aligned(self):
        result = self.manager.save_result(
            "Alpha vs Beta", 2, 0, league="la_liga",
            date_override="2026-10-29", refresh_derivatives=False)
        self.assertEqual(result["actual_score"], "2-0")
        self.assertEqual(result["actual_winner"], "home")
        self.assertIn("| Alpha | 2-0 | Beta |", self.path.read_text())

    def test_concurrent_score_updates_preserve_both_matches(self):
        from concurrent.futures import ThreadPoolExecutor
        self.path.write_text(self.path.read_text() +
                             "| 2026-10-29 | 22:00 | Gamma | - | Delta | - |\n")
        managers = [ResultManager(base_dir=str(self.root)) for _ in range(2)]
        def update(args):
            manager, home, away, hg, ag = args
            return manager._update_teams_row_score_by_team_names(
                home, away, hg, ag, league="la_liga", date_override="2026-10-29")
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(update, [(managers[0], "Alpha", "Beta", 2, 0),
                                   (managers[1], "Gamma", "Delta", 1, 3)]))
        text = self.path.read_text()
        self.assertIn("| Alpha | 2-0 | Beta |", text)
        self.assertIn("| Gamma | 1-3 | Delta |", text)

    def test_reanalysis_protected_archive_does_not_change_teams(self):
        mid = self.manager._match_id_for_teams_row("la_liga", "2026-10-29", "Alpha", "Beta")
        previous = {
            "match_id": mid, "teams_match_id": mid, "league": "la_liga",
            "match_date": "2026-10-29", "match_time": "21:00",
            "home_team": "Alpha", "away_team": "Beta",
            "predicted_winner": "home", "prediction": "主胜",
            "actual_score": "0-2", "actual_winner": "away",
            "applied_prediction": {"predicted_winner": "home"},
        }
        self.manager.prediction_archive_store.save({mid: previous})
        replay = {"generated_at": "2026-10-30T12:00:00", "matches": [{
            "match_id": mid, "league": "la_liga", "match_date": "2026-10-29",
            "match_time": "21:00", "home_team": "Alpha", "away_team": "Beta",
            "baseline": {"predicted_winner": "主胜", "predicted_winner_key": "home"},
            "replay": {"predicted_winner": "客胜", "predicted_winner_key": "away",
                       "predicted_scores": ["0-2"],
                       "final_probabilities": {"home_win": .2, "draw": .2, "away_win": .6},
                       "confidence": .6},
        }]}
        source = self.root / "reanalysis_results_la_liga.json"
        source.write_text(json.dumps(replay))
        before = self.path.read_bytes()
        report = self.manager.apply_reanalysis_predictions(input_path=str(source))
        self.assertEqual(report["applied"][0]["teams_updated"], 0)
        self.assertEqual(report["applied"][0]["status"], "audit_only")
        self.assertEqual(report["applied_count"], 0)
        self.assertEqual(self.path.read_bytes(), before)
        archived = self.manager.prediction_archive_store.load()[mid]
        self.assertEqual(archived["predicted_winner"], "home")
        self.assertEqual(archived["postmatch_prediction"]["predicted_winner"], "away")


class P1CollectorTest(unittest.TestCase):
    def test_source_identity_rejects_date_order_time_status_and_league_mismatch(self):
        source_url = "https://m.okooo.com/soccer/league/fixture/"
        browser = Mock(spec=["open", "eval_json"])
        browser.eval_json.return_value = {"u": source_url, "found": True, "year": 2026, "month": 10}
        def candidate(text):
            return {"match_id": "1328141", "schedule_row": {
                "text": text, "href": "https://m.okooo.com/match/history.php?MatchID=1328141"}}
        with patch.object(snapshot, "_mobile_league_url", return_value=source_url):
            valid = snapshot._certify_schedule_candidate(
                browser, candidate("2026-10-31 Alpha 21:00 Beta"),
                "英超", "Alpha", "Beta", "2026-10-31", "21:00", {})
            self.assertTrue(valid["identity_verified"])
            self.assertEqual(valid["identity_proof"]["kickoff_at"], "2026-10-31T21:00:00+08:00")
            for raw in ("2025-10-31 Alpha 21:00 Beta", "2026-10-31 Beta 21:00 Alpha",
                        "2026-10-31 Alpha 21:00 Other", "2026-10-31 Alpha 20:00 Beta",
                        "2026-10-31 Alpha 21:00 Beta 延期", "Alpha 21:00 Beta"):
                with self.subTest(raw=raw), self.assertRaises(RuntimeError):
                    snapshot._certify_schedule_candidate(
                        browser, candidate(raw), "英超", "Alpha", "Beta", "2026-10-31", "21:00", {})
            browser.eval_json.return_value = {"u": "https://m.okooo.com/wrong-league/"}
            with self.assertRaisesRegex(RuntimeError, "source_league"):
                snapshot._certify_schedule_candidate(
                    browser, candidate("2026-10-31 Alpha 21:00 Beta"),
                    "英超", "Alpha", "Beta", "2026-10-31", "21:00", {})

    def test_short_date_requires_independent_source_year_and_month(self):
        browser = Mock(spec=["eval_json"])
        browser.eval_json.return_value = {"u": "https://m.okooo.com/fixture/",
                                         "found": True, "year": 2026, "month": 10}
        candidate = {"match_id": "1", "schedule_row": {
            "text": "10-31 Alpha 21:00 Beta", "href": "https://m.okooo.com/match/history.php?MatchID=1"}}
        with patch.object(snapshot, "_mobile_league_url", return_value="https://m.okooo.com/fixture/"):
            result = snapshot._certify_schedule_candidate(
                browser, candidate, "英超", "Alpha", "Beta", "2026-10-31", "21:00", {})
            self.assertTrue(result["identity_verified"])
            browser.eval_json.return_value = {"u": "https://m.okooo.com/fixture/"}
            with self.assertRaisesRegex(RuntimeError, "source_full_date"):
                snapshot._certify_schedule_candidate(
                    browser, candidate, "英超", "Alpha", "Beta", "2026-10-31", "21:00", {})

    def test_strict_online_candidate_cannot_certify_wrong_fixture(self):
        browser = Mock(spec=["open", "eval_json"])
        browser.eval_json.return_value = {}
        with patch.object(snapshot, "_mobile_league_url", return_value=None), patch.object(
            snapshot, "_find_match_id_via_online_search",
            return_value={"match_id": "999", "schedule_row": {"text": "Alpha vs Other"}}
        ), patch.object(snapshot, "_find_rows_in_date_section", return_value={}), patch.object(
            snapshot, "_find_rows_fuzzy", return_value={}
        ), patch.object(snapshot, "_find_match_id_from_schedule_cache", return_value={}), patch.object(
            snapshot, "time"
        ):
            with self.assertRaises(RuntimeError):
                snapshot._find_match_id(
                    browser, "unknown_cup", "Alpha", "Beta",
                    "2026-10-31", "21:00", strict_identity=True)

    def test_chrome_never_borrows_another_collectors_process(self):
        response = Mock(spec=["ok", "json"])
        response.ok = True
        response.json.return_value = {"webSocketDebuggerUrl": "ws://another-owner"}
        proc = Mock(spec=["kill", "wait", "poll"])
        proc.poll.return_value = None
        with TemporaryDirectory() as scratch:
            profile = Path(scratch) / "profile"
            profile.mkdir()
            (profile / "DevToolsActivePort").write_text("43123\n/devtools/browser/own\n")
            with patch.object(snapshot.requests, "get", return_value=response), patch.object(
                snapshot.subprocess, "Popen", return_value=proc
            ) as launch, patch.object(snapshot.tempfile, "mkdtemp", return_value=str(profile)), patch.object(
                snapshot.atexit, "register"
            ) as register, patch.object(snapshot, "_wait_for_chrome_debug_port", return_value=True):
                meta = snapshot._ensure_local_chrome(9222, "/isolated/chrome", "ignored")
                self.assertTrue(meta["started_by_script"])
                self.assertEqual(meta["port"], 43123)
                self.assertIn("--remote-debugging-port=0", launch.call_args.args[0])
                self.assertTrue(launch.call_args.kwargs["start_new_session"])
                with patch.object(snapshot, "stop_owned_process") as stop:
                    register.call_args.args[0]()
                    stop.assert_called_once_with(proc)

    def test_first_owner_cleanup_cannot_kill_second_collectors_browser(self):
        with TemporaryDirectory() as scratch:
            profiles = [Path(scratch) / str(i) for i in range(2)]
            processes = [Mock(spec=["kill", "wait", "poll"]) for _ in profiles]
            for i, profile in enumerate(profiles):
                profile.mkdir()
                (profile / "DevToolsActivePort").write_text(f"{43123+i}\n/devtools/browser/{i}\n")
                processes[i].poll.return_value = None
            with patch.object(snapshot.tempfile, "mkdtemp", side_effect=[str(p) for p in profiles]), patch.object(
                snapshot.subprocess, "Popen", side_effect=processes
            ), patch.object(snapshot, "_wait_for_chrome_debug_port", return_value=True), patch.object(
                snapshot.atexit, "register"
            ) as cleanup:
                a = snapshot._ensure_local_chrome(9222, "/isolated/chrome", "ignored")
                b = snapshot._ensure_local_chrome(9222, "/isolated/chrome", "ignored")
                self.assertNotEqual(a["port"], b["port"])
                with patch.object(snapshot, "stop_owned_process") as stop:
                    cleanup.call_args_list[0].args[0]()
                    stop.assert_called_once_with(processes[0])
                    self.assertTrue(profiles[1].exists())
                    cleanup.call_args_list[1].args[0]()
                    self.assertEqual(stop.call_count, 2)

    def test_one_scheduled_batch_reuses_owned_browser_and_closes_on_exception(self):
        with TemporaryDirectory() as scratch:
            profile = Path(scratch) / "profile"
            profile.mkdir()
            (profile / "DevToolsActivePort").write_text("43123\n/devtools/browser/own\n")
            process = Mock(spec=["kill", "wait", "poll"])
            process.poll.return_value = None
            with patch.object(snapshot.tempfile, "mkdtemp", return_value=str(profile)), \
                    patch.object(snapshot.subprocess, "Popen", return_value=process) as launch, \
                    patch.object(snapshot, "_wait_for_chrome_debug_port", return_value=True), \
                    patch.object(snapshot.atexit, "register"), patch.object(snapshot.atexit, "unregister"), \
                    patch.object(snapshot, "stop_owned_process") as stop:
                with self.assertRaisesRegex(ValueError, "injected"):
                    with snapshot.local_chrome_batch():
                        a = snapshot._ensure_local_chrome(9222, "/isolated/chrome", "ignored")
                        b = snapshot._ensure_local_chrome(9333, "/isolated/chrome", "different")
                        self.assertEqual(a, b)
                        launch.assert_called_once()
                        process.kill.assert_not_called()
                        raise ValueError("injected")
                stop.assert_called_once_with(process)
                self.assertFalse(profile.exists())
                self.assertIsNone(snapshot._CHROME_BATCH.get())


class P1APITest(unittest.TestCase):
    def test_queue_delay_crossing_deadline_never_enters_predictor(self):
        with TemporaryDirectory() as scratch:
            clock = [datetime(2030, 1, 1, 18, tzinfo=BEIJING)]
            class Clock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return clock[0]
            class DelayedLock:
                def __enter__(self):
                    clock[0] += timedelta(minutes=7)
                def __exit__(self, *args):
                    return False
            predictor = Mock(spec=lambda inputs: None)
            app = PredictionAPI(
                scratch, token_roles={hashlib.sha256(b"operator").hexdigest(): "operator"},
                predictor=predictor, publisher=Mock(spec=["envelope"]))
            app.predict_lock = DelayedLock()
            body = json.dumps({"home_team": "Alpha", "away_team": "Beta", "league": "la_liga",
                               "date": "2030-01-01", "match_time": "20:00"}).encode()
            with patch("app.api.datetime", Clock), patch("storage.run_dag.datetime", Clock):
                result = app({"REQUEST_METHOD": "POST", "PATH_INFO": "/v1/runs",
                              "HTTP_AUTHORIZATION": "Bearer operator", "HTTP_IDEMPOTENCY_KEY": "queued",
                              "CONTENT_LENGTH": str(len(body)), "wsgi.input": BytesIO(body)}, lambda *_: None)
            self.assertEqual(json.loads(b"".join(result))["status"], "CANCELLED")
            predictor.assert_not_called()

    def test_slow_prediction_same_key_cannot_take_over_at_121_seconds(self):
        with TemporaryDirectory() as scratch:
            clock = [datetime(2030, 1, 1, 18, tzinfo=BEIJING)]

            class Clock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return clock[0] if tz else clock[0].replace(tzinfo=None)

            entered, release = Event(), Event()
            calls, first = [], []

            def predictor(inputs):
                calls.append(dict(inputs))
                entered.set()
                if len(calls) == 1 and not release.wait(5):
                    raise TimeoutError("test_worker_not_released")
                return {"prediction_blocked": True}

            roles = {hashlib.sha256(b"operator").hexdigest(): "operator"}
            publisher = Mock(spec=["envelope"])
            a = PredictionAPI(scratch, token_roles=roles, predictor=predictor, publisher=publisher)
            b = PredictionAPI(scratch, token_roles=roles, predictor=predictor, publisher=publisher)
            body = json.dumps({"home_team": "Alpha", "away_team": "Beta", "league": "la_liga",
                               "date": "2030-01-01", "match_time": "20:00"}).encode()

            def request(app):
                statuses = []
                result = app({
                    "REQUEST_METHOD": "POST", "PATH_INFO": "/v1/runs",
                    "HTTP_AUTHORIZATION": "Bearer operator", "HTTP_IDEMPOTENCY_KEY": "slow",
                    "CONTENT_LENGTH": str(len(body)), "wsgi.input": BytesIO(body),
                }, lambda status, headers: statuses.append(status))
                return statuses[0], json.loads(b"".join(result))

            with patch("app.api.datetime", Clock), patch("storage.run_dag.datetime", Clock):
                worker = Thread(target=lambda: first.append(request(a)))
                worker.start()
                try:
                    self.assertTrue(entered.wait(5))
                    clock[0] += timedelta(seconds=121)
                    second = request(b)
                    self.assertEqual(second[1]["status"], "WAIT")
                    self.assertEqual(len(calls), 1)
                finally:
                    release.set()
                    worker.join(5)
                self.assertFalse(worker.is_alive())
                self.assertEqual(first[0][1]["status"], "SUCCEEDED")
