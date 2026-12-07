"""daily_auto_predict 调度器单元测试。

覆盖此前零测试的关键调度逻辑：
- 配置加载（文件默认值 + 环境变量覆盖 + 损坏回退）
- 单场预测结果分类与瞬时故障重试（run_prediction / _predict_once）
- prematch 去重 TTL 清理（prune_prematch_state）
- nightly 固定边界窗口右界（nightly_window_end：隔日 cutoff:00，隔天场次不提前预测）
- nightly 窗口左界回溯（nightly_window_start：兜底吸收周末 18:30/19:30 早场的开球压线边界碰撞）
- 赛日闸门 fail-open（is_match_day_now）
- 运行汇总卡片（RunSummary / build_summary_card / send_summary_card）

所有测试不触碰网络：subprocess 与飞书发送均被 patch 或注入 fake。
"""

import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from unittest import mock

import daily_auto_predict as dap

# 静音调度器 logger，避免测试输出被预期内的 WARNING/ERROR 噪声淹没。
logging.getLogger("daily_auto_predict").setLevel(logging.CRITICAL)
from daily_auto_predict import (
    PredictOutcome,
    RunSummary,
    SchedulerConfig,
    build_summary_card,
    is_match_day_now,
    load_scheduler_config,
    nightly_window_end,
    nightly_window_start,
    prune_prematch_state,
    run_prediction,
    send_summary_card,
)


def _match(home="A", away="B", league="la_liga", date="2026-08-25", time="20:00"):
    return {
        "league": league,
        "league_name": "西甲",
        "match_date": date,
        "match_time": time,
        "home_team": home,
        "away_team": away,
        "match_id": f"{league}_{date.replace('-', '')}_{home}_{away}",
    }


def _proc(stdout="", stderr="", returncode=0):
    return subprocess.CompletedProcess(args=["x"], returncode=returncode, stdout=stdout, stderr=stderr)


def _ok_json(**data):
    payload = {"success": True, "data": {"home_team": "A", "away_team": "B", **data}}
    return json.dumps(payload, ensure_ascii=False)


class PrematchDeliveryWorkerTests(unittest.TestCase):
    def test_review_does_not_lock_new_deliveries_and_cards_take_priority(self):
        from runtime.prematch_delivery import PrematchDeliveries

        first = _match(home="First")
        second = _match(home="Second")
        third = _match(home="Third")
        for match in (first, second, third):
            match["kickoff"] = dap.now_beijing() + timedelta(hours=1)
        webhook = "https://example.invalid/hook"
        events = []

        def send_card(league, date, data, destination, **kwargs):
            events.append(("card", data[0]["home_team"]))
            return {"status": "ACCEPTED"}

        def send_screenshot(league, date, data, destination, **kwargs):
            events.append(("screenshot", data[0]["home_team"]))
            return {"status": "ACCEPTED"}

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(dap, "BASE_DIR", Path(tmp)), \
                mock.patch.object(dap, "_webhook_ready", return_value=True), \
                mock.patch.object(dap, "require_current_code"), \
                mock.patch.object(dap, "load_prematch_state", return_value={}), \
                mock.patch.object(dap, "save_prematch_state"), \
                mock.patch.object(dap, "send_league_card", side_effect=send_card), \
                mock.patch.object(dap, "build_and_send_web_screenshot", side_effect=send_screenshot):
            queue = PrematchDeliveries(tmp)
            for match in (first, second):
                queue.register(match, {"home_team": match["home_team"]}, webhook)

            def review():
                events.append(("review", "start"))
                queue.register(third, {"home_team": third["home_team"]}, webhook)
                self.assertEqual(dap.run_prematch_deliveries(webhook, include_review=False), 0)
                events.append(("review", "finish"))

            with mock.patch.object(dap, "_review_prematch_deliveries", side_effect=review) as run_review:
                self.assertEqual(dap.run_prematch_deliveries(webhook), 0)
            run_review.assert_called_once()
            self.assertFalse(queue.pending(webhook))
        self.assertEqual(events, [
            ("card", "First"), ("card", "Second"), ("screenshot", "First"),
            ("screenshot", "Second"), ("review", "start"), ("card", "Third"),
            ("screenshot", "Third"), ("review", "finish"),
        ])


class AutoPredictLockTest(unittest.TestCase):
    _PROBE = """
import fcntl
import sys

with open(sys.argv[1], "a+", encoding="utf-8") as lock_file:
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(2)
"""

    @classmethod
    def _probe(cls, lock_path: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-c", cls._PROBE, str(lock_path)],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_real_cross_process_contention_and_release(self):
        with tempfile.TemporaryDirectory() as td:
            lock_path = Path(td) / "auto_predict.lock"
            with dap.scheduler_run_lock("nightly", lock_path) as acquired:
                self.assertTrue(acquired)
                metadata = json.loads(lock_path.read_text(encoding="utf-8"))
                self.assertEqual(metadata["pid"], os.getpid())
                self.assertEqual(metadata["mode"], "nightly")
                self.assertTrue(metadata["acquired_at"])
                self.assertEqual(self._probe(lock_path).returncode, 2)

            self.assertEqual(self._probe(lock_path).returncode, 0)

    def test_main_contention_skips_both_runners(self):
        with mock.patch.object(sys, "argv", ["daily_auto_predict.py", "--mode", "prematch"]), \
             mock.patch.object(dap, "_resolve_webhook", return_value=""), \
             mock.patch.object(dap, "scheduler_run_lock") as lock, \
             mock.patch.object(dap, "run_nightly") as nightly, \
             mock.patch.object(dap, "run_prematch") as prematch:
            lock.return_value.__enter__.return_value = False
            lock.return_value.__exit__.return_value = False
            result = dap.main()

        self.assertEqual(result, 0)
        nightly.assert_not_called()
        prematch.assert_not_called()

    def test_main_lock_io_error_fails_closed(self):
        with mock.patch.object(sys, "argv", ["daily_auto_predict.py", "--mode", "nightly"]), \
             mock.patch.object(dap, "_resolve_webhook", return_value=""), \
             mock.patch.object(dap, "scheduler_run_lock", side_effect=OSError("read-only")), \
             mock.patch.object(dap, "run_nightly") as nightly:
            result = dap.main()

        self.assertEqual(result, 1)
        nightly.assert_not_called()


class NightlyOrderingTest(unittest.TestCase):
    def test_nightly_review_contention_reports_unavailable_without_waiting(self):
        now = dap.parse_kickoff("2026-08-25", "18:00")
        summary = RunSummary(mode="nightly", hit=1, predicted=1, cards_sent=1)
        batch = dap.NightlySummary(summary, now, now + timedelta(hours=12),
                                   "fixture window", SchedulerConfig())
        with tempfile.TemporaryDirectory() as root, \
             mock.patch.object(dap, "BASE_DIR", Path(root)), \
             mock.patch.object(dap, "start_loop_cycle") as start, \
             mock.patch.object(dap, "send_summary_card") as send:
            review_lock = Path(root) / "runtime" / "nightly_review.lock"
            with dap.scheduler_run_lock("nightly_review", review_lock) as acquired:
                self.assertTrue(acquired)
                dap.finish_nightly_summary("fixture", batch, review=True)
        start.assert_not_called()
        send.assert_called_once()
        self.assertEqual(summary.loop_status, "unknown")
        self.assertEqual(summary.status(), "watch")
        self.assertEqual(summary.delivery_status(), "healthy")

    def test_nightly_supplement_and_review_release_shared_lock(self):
        clock = [dap.parse_kickoff("2026-08-25", "18:00")]
        matches = [
            _match("Late", league="premier_league", time="23:00"),
            _match("Early", league="serie_a", time="20:30"),
            _match("Middle", league="premier_league", time="21:00"),
        ]
        for match in matches:
            match["kickoff"] = dap.parse_kickoff(match["match_date"], match["match_time"])
        events = []

        def predict(match, config):
            events.append(match["home_team"])
            return PredictOutcome("ok", {"home_team": match["home_team"],
                                        "away_team": match["away_team"]}, "")

        def deliver(*args, **kwargs):
            self.assertEqual(AutoPredictLockTest._probe(lock_path).returncode, 2)
            events.append("delivery")
            return True

        @contextmanager
        def local_browser():
            yield
            clock[0] = matches[1]["kickoff"]
            events.append("browser_closed")

        def review(started_at, window_end):
            self.assertIsNone(dap._scheduled_batch.get())
            self.assertEqual(AutoPredictLockTest._probe(lock_path).returncode, 0)
            self.assertEqual(AutoPredictLockTest._probe(review_lock_path).returncode, 2)
            self.assertLess(started_at, window_end)
            events.append("review")
            return cycle

        def summarize(summary, *args):
            self.assertEqual(summary.loop_status, "watch")
            self.assertEqual(summary.predicted, 3)
            self.assertEqual(AutoPredictLockTest._probe(lock_path).returncode, 0)
            self.assertEqual(AutoPredictLockTest._probe(review_lock_path).returncode, 0)
            events.append("summary")

        def supplement(league, date, rows, webhook):
            self.assertIsNone(dap._scheduled_batch.get())
            self.assertEqual(AutoPredictLockTest._probe(lock_path).returncode, 0)
            events.append((league, date, [row["home_team"] for row in rows]))
            raise OSError("fixture: failed to generate supplement")

        with tempfile.TemporaryDirectory() as root, \
             mock.patch.object(dap, "BASE_DIR", Path(root)), \
             mock.patch.object(sys, "argv", ["daily_auto_predict.py", "--mode", "nightly"]), \
             mock.patch.object(dap, "AUTO_PREDICT_LOCK_FILE", Path(root) / "auto_predict.lock"), \
             mock.patch.object(dap, "_resolve_webhook", return_value="fixture"), \
             mock.patch.object(dap, "CONFIG", SchedulerConfig()), \
             mock.patch("okooo_save_snapshot.local_chrome_batch", local_browser), \
             mock.patch.object(dap, "now_beijing", side_effect=lambda: clock[0]), \
             mock.patch.object(dap, "ResultManager"), \
             mock.patch.object(dap, "sync_postponed_schedules", return_value=0), \
             mock.patch.object(dap, "sync_upcoming_schedules", return_value=0), \
             mock.patch.object(dap, "refresh_matchdays", return_value=[]), \
             mock.patch.object(dap, "start_loop_cycle", side_effect=review), \
             mock.patch.object(dap, "emit_loop_report", return_value="watch") as emit, \
             mock.patch.object(dap, "service_due_prematches"), \
             mock.patch.object(dap, "iter_upcoming_matches", return_value=matches), \
             mock.patch.object(dap, "run_prediction", side_effect=predict), \
             mock.patch.object(dap, "send_league_card", side_effect=deliver) as card, \
             mock.patch.object(dap, "build_and_send_web_screenshot", side_effect=supplement) as screenshot, \
             mock.patch.object(dap, "send_summary_card", side_effect=summarize), \
             mock.patch.object(dap.logger, "exception") as log_failure:
            lock_path = dap.AUTO_PREDICT_LOCK_FILE
            review_lock_path = Path(root) / "runtime" / "nightly_review.lock"
            cycle = object()
            self.assertEqual(dap.main(), 0)
            # A repeated nightly run uses the accepted checkpoints without another supplement.
            self.assertEqual(dap.main(), 0)

        self.assertEqual(events, ["Early", "delivery", "Middle", "delivery",
                                  "Late", "delivery", "browser_closed",
                                  ("premier_league", "2026-08-25", ["Middle", "Late"]),
                                  "review", "summary", "browser_closed", "review", "summary"])
        self.assertEqual([m["home_team"] for m in card.call_args_list[0].args[2]],
                         ["Early"])
        self.assertEqual(card.call_count, 3)
        screenshot.assert_called_once()
        log_failure.assert_called_once()
        self.assertEqual(emit.call_args_list, [mock.call(cycle, predicted=3)] * 2)

    def test_long_batch_services_due_window_and_sends_early_card_immediately(self):
        clock = [dap.parse_kickoff("2026-08-25", "18:00")]
        matches = [_match("Early", league="serie_a", time="19:30"),
                   _match("Late", time="23:00")]
        for match in matches:
            match["kickoff"] = dap.parse_kickoff(match["match_date"], match["match_time"])
        events = []

        def predict(match, config):
            events.append("predict:" + match["home_team"])
            clock[0] += timedelta(minutes=8 if match["home_team"] == "Early" else 26)
            return PredictOutcome("ok", {"home_team": match["home_team"],
                                        "away_team": match["away_team"]}, "")

        def deliver(name, date, rows, webhook, **kwargs):
            events.append("card:" + rows[0]["home_team"])
            return True

        def prematch(webhook, config, *, service_only):
            self.assertTrue(service_only)
            self.assertEqual(dap._scheduled_batch.get()["checkpoint"], "T-1h")
            self.assertEqual(clock[0].strftime("%H:%M"), "18:34")
            events.append("prematch:Early")
            return 0

        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(dap, "BASE_DIR", Path(td)), \
             mock.patch.object(dap, "now_beijing", side_effect=lambda: clock[0]), \
             mock.patch.object(dap, "ResultManager"), \
             mock.patch.object(dap, "sync_postponed_schedules", return_value=0), \
             mock.patch.object(dap, "sync_upcoming_schedules", return_value=0), \
             mock.patch.object(dap, "refresh_matchdays", return_value=[]), \
             mock.patch.object(dap, "start_loop_cycle", return_value=None), \
             mock.patch.object(dap, "iter_upcoming_matches", return_value=matches), \
             mock.patch.object(dap, "load_prematch_state", return_value={}), \
             mock.patch.object(dap, "load_prematch_retries", return_value={}), \
             mock.patch.object(dap, "run_prematch", side_effect=prematch) as service, \
             mock.patch.object(dap, "run_prediction", side_effect=predict), \
             mock.patch.object(dap, "send_league_card", side_effect=deliver), \
             mock.patch.object(dap, "build_and_send_web_screenshot", return_value=True), \
             mock.patch.object(dap, "send_summary_card"), \
             dap.scheduled_batch("nightly"):
            dap.run_nightly("", SchedulerConfig())
            self.assertEqual(dap._scheduled_batch.get()["checkpoint"], "nightly_window")
        self.assertEqual(events, ["predict:Early", "card:Early", "predict:Late",
                                  "card:Late", "prematch:Early"])
        service.assert_called_once()

    def test_embedded_accepted_card_skips_stale_nightly_match_after_kickoff(self):
        from runtime.prematch_delivery import PrematchDeliveries
        clock = [dap.parse_kickoff("2026-08-25", "18:00")]
        match = _match("AlreadySent", time="18:10")
        match["kickoff"] = dap.parse_kickoff(match["match_date"], match["match_time"])
        summary = []
        with tempfile.TemporaryDirectory() as root:
            deliveries = PrematchDeliveries(root)
            key = deliveries.register(match, {"home_team": "AlreadySent"}, "fixture")
            deliveries.update(key, "card", status="ACCEPTED")
            def service(*args):
                clock[0] = match["kickoff"] + timedelta(minutes=1)
            with mock.patch.object(dap, "BASE_DIR", Path(root)), \
                 mock.patch.object(dap, "now_beijing", side_effect=lambda: clock[0]), \
                 mock.patch.object(dap, "ResultManager"), \
                 mock.patch.object(dap, "sync_postponed_schedules", return_value=0), \
                 mock.patch.object(dap, "sync_upcoming_schedules", return_value=0), \
                 mock.patch.object(dap, "refresh_matchdays", return_value=[]), \
                 mock.patch.object(dap, "start_loop_cycle", return_value=None), \
                 mock.patch.object(dap, "iter_upcoming_matches", return_value=[match]), \
                 mock.patch.object(dap, "service_due_prematches", side_effect=service), \
                 mock.patch.object(dap, "run_prediction") as predict, \
                 mock.patch.object(dap, "send_league_card") as card, \
                 mock.patch.object(dap, "send_summary_card",
                                   side_effect=lambda s, *a: summary.append(s)):
                dap.run_nightly("fixture", SchedulerConfig())
            predict.assert_not_called()
            card.assert_not_called()
            self.assertEqual(summary[0].predicted, 1)
            self.assertEqual(summary[0].blocked, [])
            self.assertEqual(summary[0].cached_cards, 1)
            self.assertEqual(summary[0].cards_sent, 0)
            changed = {**match, "kickoff": match["kickoff"] + timedelta(hours=1)}
            self.assertEqual(deliveries.card_checkpoints([changed], "fixture"), {})
            self.assertEqual(deliveries.card_checkpoints([match], "other"), {})
            deliveries.update(key, "card", status="PENDING")
            deliveries.update(key, "screenshot", status="ACCEPTED")
            self.assertEqual(deliveries.card_checkpoints([match], "fixture"), {})

    def test_failed_immediate_delivery_is_reported_once_without_late_reclassification(self):
        now = dap.parse_kickoff("2026-08-25", "18:00")
        match = _match("Missed", time="20:30")
        match["kickoff"] = dap.parse_kickoff(match["match_date"], match["match_time"])
        summaries = []
        with tempfile.TemporaryDirectory() as root, \
             mock.patch.object(dap, "BASE_DIR", Path(root)), \
             mock.patch.object(dap, "now_beijing", return_value=now), \
             mock.patch.object(dap, "ResultManager"), \
             mock.patch.object(dap, "sync_postponed_schedules", return_value=0), \
             mock.patch.object(dap, "sync_upcoming_schedules", return_value=0), \
             mock.patch.object(dap, "refresh_matchdays", return_value=[]), \
             mock.patch.object(dap, "start_loop_cycle", return_value=None), \
             mock.patch.object(dap, "iter_upcoming_matches", return_value=[match]), \
             mock.patch.object(dap, "service_due_prematches"), \
             mock.patch.object(dap, "run_prediction",
                               return_value=PredictOutcome("ok", {"home_team": "Missed"}, "")), \
             mock.patch.object(dap, "send_league_card",
                               return_value={"status": "UNKNOWN", "error": "TimeoutError"}) as card, \
             mock.patch.object(dap, "build_and_send_web_screenshot") as screenshot, \
             mock.patch.object(dap, "send_summary_card",
                               side_effect=lambda s, *a: summaries.append(s)):
            dap.run_nightly("fixture", SchedulerConfig())
        card.assert_called_once()
        screenshot.assert_not_called()
        summary = summaries[0]
        self.assertEqual(summary.predicted, 1)
        self.assertEqual(summary.blocked, [])
        self.assertEqual(summary.cards_failed, 1)
        self.assertEqual(len(summary.delivery_errors), 1)
        self.assertIn("卡片交付异常", str(dap.build_summary_card(summary, now, "fixture")))

    def test_prediction_budget_reserves_time_for_delivery(self):
        now = dap.parse_kickoff("2026-08-25", "18:00")
        match = _match("Near", time="18:03")
        match["kickoff"] = dap.parse_kickoff(match["match_date"], match["match_time"])
        with mock.patch.object(dap, "now_beijing", return_value=now), \
             mock.patch.object(dap, "_predict_once",
                               return_value=PredictOutcome("ok", {}, "")) as predict:
            dap._run_prediction_attempts(match, SchedulerConfig(delivery_reserve_seconds=60))
        self.assertEqual(predict.call_args.args[1], 120)

    def test_boundary_service_preserves_sent_blocked_and_opening_guards(self):
        now = dap.parse_kickoff("2026-08-25", "18:35")
        matches = [_match(name, time=hour) for name, hour in
                   [("Sent", "19:30"), ("Blocked", "19:30"), ("Started", "18:30"),
                    ("Later", "22:00")]]
        for m in matches:
            m["kickoff"] = dap.parse_kickoff(m["match_date"], m["match_time"])
        state = {matches[0]["match_id"]: now.isoformat()}
        pending = {matches[1]["match_id"]: {"kickoff": matches[1]["kickoff"].isoformat(),
                                           "remaining": 0}}
        with mock.patch.object(dap, "now_beijing", return_value=now), \
             mock.patch.object(dap, "ResultManager"), \
             mock.patch.object(dap, "iter_upcoming_matches", return_value=matches), \
             mock.patch.object(dap, "load_prematch_state", return_value=state), \
             mock.patch.object(dap, "load_prematch_retries", return_value=pending), \
             mock.patch.object(dap, "run_prematch") as service:
            dap.service_due_prematches("", SchedulerConfig(), set())
        service.assert_not_called()

    def test_embedded_prematch_sends_and_freezes_without_background_observations(self):
        now = dap.parse_kickoff("2026-08-25", "18:35")
        match = _match("Early", time="19:30")
        match["kickoff"] = dap.parse_kickoff(match["match_date"], match["match_time"])
        outcome = PredictOutcome("ok", {"home_team": "Early", "away_team": "B"}, "")
        with tempfile.TemporaryDirectory() as root, \
             mock.patch.object(dap, "BASE_DIR", Path(root)), \
             mock.patch.object(dap, "now_beijing", return_value=now), \
             mock.patch.object(dap, "ResultManager"), \
             mock.patch.object(dap, "iter_upcoming_matches", return_value=[match]), \
             mock.patch.object(dap, "load_prematch_state", return_value={}), \
             mock.patch.object(dap, "load_prematch_retries", return_value={}), \
             mock.patch.object(dap, "save_prematch_retries"), \
             mock.patch.object(dap, "save_prematch_state") as state, \
             mock.patch.object(dap, "run_prediction", return_value=outcome) as predict, \
             mock.patch("domain.prematch_freeze.freeze_prematch", return_value=None) as freeze, \
             mock.patch.object(dap, "send_league_card", return_value=True) as card, \
             mock.patch.object(dap, "build_and_send_web_screenshot", return_value=False), \
             mock.patch.object(dap, "observe_prematch_information") as observe, \
             mock.patch.object(dap, "review_decision_freezes") as review, \
             mock.patch("domain.prematch_increment.review") as shadow_review:
            dap.run_prematch("", SchedulerConfig(), service_only=True)
        predict.assert_called_once_with(match, mock.ANY)
        freeze.assert_called_once()
        self.assertEqual(freeze.call_args.args[-1], now)
        self.assertEqual(state.call_args.args[0], {match["match_id"]: now.isoformat()})
        card.assert_called_once()
        observe.assert_not_called()
        review.assert_not_called()
        shadow_review.assert_not_called()


class PrematchRepairTest(unittest.TestCase):
    def setUp(self):
        from contextlib import ExitStack
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.root = Path(root)
        for attr, value in (("BASE_DIR", self.root),
                            ("PREMATCH_STATE_FILE", self.root / "sent.json"),
                            ("PREMATCH_RETRY_FILE", self.root / "retry.json")):
            self.stack.enter_context(mock.patch.object(dap, attr, value))
        self.clock = dap.parse_kickoff("2099-01-01", "18:35")
        self.stack.enter_context(mock.patch.object(dap, "now_beijing", side_effect=lambda: self.clock))
        self.stack.enter_context(mock.patch.object(dap, "require_current_code", return_value={}))
        self.stack.enter_context(mock.patch.object(dap, "ResultManager"))
        self.stack.enter_context(mock.patch("domain.prematch_freeze.freeze_prematch"))
        self.stack.enter_context(mock.patch.object(dap, "send_summary_card"))
        self.review = self.stack.enter_context(mock.patch("domain.prematch_increment.review", return_value={}))
        self.stack.enter_context(mock.patch.object(dap, "review_decision_freezes"))
        self.observe = self.stack.enter_context(mock.patch.object(dap, "observe_prematch_information"))

    def match(self, home, hour):
        m = _match(home, date="2099-01-01", time=hour)
        m["kickoff"] = dap.parse_kickoff(m["match_date"], hour)
        return m

    def test_newly_due_match_is_selected_without_waiting_for_screenshots(self):
        matches = [self.match("Early", "19:30"), self.match("Later", "19:40")]
        events = []
        def predict(m, config):
            events.append(m["home_team"])
            self.clock += timedelta(minutes=6)
            return PredictOutcome("ok", {"home_team": m["home_team"]}, "")
        def card(*args, **options):
            options["on_prepared"]("card-" + args[2][0]["home_team"])
            return {"status": "ACCEPTED"}
        with mock.patch.object(dap, "iter_upcoming_matches", return_value=matches), \
             mock.patch.object(dap, "run_prediction", side_effect=predict), \
             mock.patch.object(dap, "send_league_card", side_effect=card), \
             mock.patch.object(dap, "build_and_send_web_screenshot",
                               side_effect=AssertionError("must be deferred")):
            dap.run_prematch("fixture", service_only=True)
        self.assertEqual(events, ["Early", "Later"])
        self.assertEqual(set(dap.load_prematch_state()), {m["match_id"] for m in matches})
        self.review.assert_not_called()

    def test_last_retry_survives_controlled_code_reload(self):
        m = self.match("Retry", "19:30")
        original = {m["match_id"]: {"kickoff": m["kickoff"].isoformat(),
                                   "remaining": 1, "reason": "timeout"}}
        dap.save_prematch_retries(original)
        with mock.patch.object(dap, "iter_upcoming_matches", return_value=[m]), \
             mock.patch.object(dap, "run_prediction", side_effect=dap.SourceChanged(["changed.py"])):
            with self.assertRaises(dap.SourceChanged):
                dap.run_prematch("fixture", service_only=True)
        self.assertEqual(dap.load_prematch_retries(), original)
        with mock.patch.object(dap, "iter_upcoming_matches", return_value=[m]), \
             mock.patch.object(dap, "run_prediction",
                 return_value=PredictOutcome("transient", None, "timeout")) as predict:
            dap.run_prematch("fixture", service_only=True)
            dap.run_prematch("fixture", service_only=True)
        predict.assert_called_once()
        self.assertEqual(dap.load_prematch_retries()[m["match_id"]]["remaining"], 0)

    def test_unknown_receipt_prevents_new_prediction_even_without_sent_state(self):
        m = self.match("Unknown", "19:30")
        with mock.patch.object(dap, "iter_upcoming_matches", return_value=[m]), \
             mock.patch.object(dap, "run_prediction",
                 return_value=PredictOutcome("ok", {"home_team": "Unknown"}, "")) as predict, \
             mock.patch.object(dap, "send_league_card", return_value={"status": "UNKNOWN"}) as send:
            dap.run_prematch("fixture", service_only=True)
            dap.run_prematch("fixture", service_only=True)
        predict.assert_called_once()
        send.assert_called_once()
        self.assertEqual(dap.load_prematch_state(), {})

    def test_accepted_receipt_survives_legacy_state_write_failure(self):
        m = self.match("Accepted", "19:30")
        with mock.patch.object(dap, "iter_upcoming_matches", return_value=[m]), \
             mock.patch.object(dap, "run_prediction",
                 return_value=PredictOutcome("ok", {"home_team": "Accepted"}, "")) as predict, \
             mock.patch.object(dap, "send_league_card", return_value={"status": "ACCEPTED"}), \
             mock.patch.object(dap, "save_prematch_state", side_effect=OSError("disk")):
            dap.run_prematch("fixture", service_only=True)
            dap.run_prematch("fixture", service_only=True)
        predict.assert_called_once()

    def test_worker_failure_isolated_and_same_outbox_resumed_after_restart(self):
        from runtime.prematch_delivery import PrematchDeliveries
        queue = PrematchDeliveries(self.root)
        m = self.match("Image", "19:30")
        key = queue.register(m, {"home_team": "Image"}, "fixture")
        def interrupted(entry, **options):
            options["on_prepared"]("fixed-outbox")
            raise dap.SourceChanged(["changed.py"])
        with self.assertRaises(dap.SourceChanged):
            queue.attempt(key, "card", interrupted)
        resumed = mock.Mock(return_value={"status": "UNKNOWN"})
        PrematchDeliveries(self.root).attempt(key, "card", resumed)
        self.assertEqual(resumed.call_args.kwargs["resume_outbox_id"], "fixed-outbox")
        queue.attempt(key, "card", resumed)
        resumed.assert_called_once()
        def image_failure(*args, **options):
            raise ValueError("render failure")
        for _ in range(5):
            queue.attempt(key, "screenshot", image_failure)
        self.assertEqual(queue.read()[key]["card"]["status"], "UNKNOWN")
        self.assertEqual(queue.read()[key]["screenshot"]["status"], "CANCELLED")
        self.assertEqual(queue.read()[key]["screenshot"]["attempts"], 3)

    def test_terminal_worker_does_not_rewrite_old_sent_time(self):
        from runtime.prematch_delivery import PrematchDeliveries
        queue = PrematchDeliveries(self.root)
        m = self.match("Old", "19:30")
        key = queue.register(m, {"home_team": "Old"}, "fixture")
        for kind in ("card", "screenshot"):
            queue.update(key, kind, status="ACCEPTED", received_at="2098-12-01T00:00:00+00:00")
        with mock.patch.object(dap, "save_prematch_state") as save, \
             mock.patch.object(dap, "require_current_code") as guard, \
             mock.patch.object(dap, "send_league_card") as send:
            dap.run_prematch_deliveries("fixture")
        guard.assert_not_called()
        save.assert_not_called()
        send.assert_not_called()

    def test_migration_preserves_body_unknown_outbox_and_receipt(self):
        from runtime.prematch_delivery import PrematchDeliveries
        from storage._jsonio import atomic_write_json
        queue = PrematchDeliveries(self.root)
        key = queue.register(self.match("Legacy", "19:30"), {"nested": "x" * 100000}, "fixture")
        old = queue.read()
        body = queue.load_data(old[key])
        old[key]["data"] = body
        del old[key]["data_ref"]
        old[key]["card"] = {"status": "UNKNOWN", "attempts": 1, "outbox_id": "immutable"}
        old[key]["screenshot"] = {"status": "ACCEPTED", "attempts": 1, "received_at": "original"}
        atomic_write_json(queue.path, old)
        migrated = queue.read()
        self.assertLess(queue.path.stat().st_size, 2000)
        self.assertEqual(queue.load_data(migrated[key]), body)
        self.assertEqual(migrated[key]["card"], old[key]["card"])
        self.assertEqual(migrated[key]["screenshot"], old[key]["screenshot"])
        self.assertEqual(queue.pending("fixture"), [])
        sender = mock.Mock()
        self.assertFalse(queue.attempt(key, "card", sender)["attempted_delivery"])
        sender.assert_not_called()

    def test_changed_body_blocks_remote_attempt(self):
        from runtime.prematch_delivery import PrematchDeliveries
        queue = PrematchDeliveries(self.root)
        key = queue.register(self.match("Changed", "19:30"), {"value": 1}, "fixture")
        ref = queue.read()[key]["data_ref"]
        (queue.objects / (ref + ".json")).write_text('{"value": 2}')
        sender = mock.Mock()
        with self.assertRaisesRegex(ValueError, "data_hash_conflict"):
            queue.attempt(key, "card", sender)
        sender.assert_not_called()
        self.assertEqual(queue.read()[key]["card"]["attempts"], 0)

    def test_concurrent_attempts_send_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from runtime.prematch_delivery import PrematchDeliveries
        queue = PrematchDeliveries(self.root)
        key = queue.register(self.match("Concurrent", "19:30"), {"value": 1}, "fixture")
        sender = mock.Mock(return_value={"status": "ACCEPTED"})
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(PrematchDeliveries(self.root).attempt, key, "card", sender)
                       for _ in range(2)]
            outcomes = [f.result(timeout=5) for f in futures]
        sender.assert_called_once()
        self.assertEqual(sum(o["attempted_delivery"] for o in outcomes), 1)
        self.assertEqual(outcomes[0]["received_at"], outcomes[1]["received_at"])


class ObservationWindowTest(unittest.TestCase):
    def test_season_empty_window_checks_code_once_and_services_priority(self):
        clock = dap.parse_kickoff("2099-01-01", "12:00")
        matches = [dict(_match(str(i)), kickoff=clock + timedelta(days=i + 1))
                   for i in range(1305)]
        with tempfile.TemporaryDirectory() as root, \
             mock.patch.object(dap, "BASE_DIR", Path(root)), \
             mock.patch.object(dap, "now_beijing", return_value=clock), \
             mock.patch.object(dap, "require_current_code") as guard, \
             mock.patch.object(dap, "service_due_prematches") as service, \
             mock.patch.object(dap, "_predict_once") as predict, \
             mock.patch.object(dap, "load_prematch_state") as state:
            dap.observe_prematch_information(matches, set(), SchedulerConfig(), "fixture")
        guard.assert_called_once()
        service.assert_called_once()
        predict.assert_not_called()
        state.assert_not_called()

    def test_approaching_match_preempts_nearby_observation(self):
        clock = dap.parse_kickoff("2099-01-01", "12:00")
        matches = [dict(_match(str(i)), kickoff=clock + timedelta(minutes=m))
                   for i, m in enumerate((70, 110))]
        with tempfile.TemporaryDirectory() as root, \
             mock.patch.object(dap, "BASE_DIR", Path(root)), \
             mock.patch.object(dap, "now_beijing", return_value=clock), \
             mock.patch.object(dap, "require_current_code"), \
             mock.patch.object(dap, "service_due_prematches") as service, \
             mock.patch.object(dap, "load_prematch_state", return_value={}), \
             mock.patch.object(dap, "load_prematch_retries", return_value={}), \
             mock.patch.object(dap, "_predict_once") as predict:
            dap.observe_prematch_information(matches, set(), SchedulerConfig(), "fixture")
        service.assert_called_once()
        predict.assert_not_called()


class SchedulerConfigTest(unittest.TestCase):
    def test_defaults_when_file_missing(self):
        cfg = load_scheduler_config(Path("/nonexistent/xxx.json"), env={})
        self.assertEqual(cfg.predict_timeout_seconds, 360)
        self.assertEqual(cfg.prematch_min_minutes, 50)
        self.assertEqual(cfg.nightly_left_grace_minutes, 20)
        self.assertIn("la_liga", cfg.leagues)

    def test_file_overrides_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sched.json"
            p.write_text(json.dumps({
                "predict_timeout_seconds": 90,
                "prematch_min_minutes": 40,
                "leagues": ["serie_a"],
                "_comment": "ignored",
            }), encoding="utf-8")
            cfg = load_scheduler_config(p, env={})
        self.assertEqual(cfg.predict_timeout_seconds, 90)
        self.assertEqual(cfg.prematch_min_minutes, 40)
        self.assertEqual(cfg.leagues, ["serie_a"])

    def test_env_overrides_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sched.json"
            p.write_text(json.dumps({"predict_timeout_seconds": 90}), encoding="utf-8")
            cfg = load_scheduler_config(p, env={
                "SCHED_PREDICT_TIMEOUT_SECONDS": "45",
                "SCHED_PREDICT_RETRIES": "3",
                "SCHED_SEND_SUMMARY_CARD": "false",
                "SCHED_NIGHTLY_LEFT_GRACE_MINUTES": "35",
                "FEISHU_WEBHOOK_URL": "https://example/hook",
            })
        self.assertEqual(cfg.predict_timeout_seconds, 45)
        self.assertEqual(cfg.predict_retries, 3)
        self.assertFalse(cfg.send_summary_card)
        self.assertEqual(cfg.nightly_left_grace_minutes, 35)
        self.assertEqual(cfg.default_webhook, "https://example/hook")

    def test_corrupt_file_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sched.json"
            p.write_text("{not json", encoding="utf-8")
            cfg = load_scheduler_config(p, env={})
        self.assertEqual(cfg.predict_timeout_seconds, 360)

    def test_illegal_env_value_ignored(self):
        cfg = load_scheduler_config(Path("/nope.json"), env={"SCHED_PREDICT_TIMEOUT_SECONDS": "abc"})
        self.assertEqual(cfg.predict_timeout_seconds, 360)


class RunPredictionTest(unittest.TestCase):
    def test_child_retries_share_the_same_budget_identifier(self):
        with mock.patch.object(dap, "now_beijing",
                return_value=dap.parse_kickoff("2026-08-25", "18:00")), mock.patch.object(
                dap, "run_owned", side_effect=[
                    subprocess.TimeoutExpired(cmd="x", timeout=360),
                    _proc(stdout=_ok_json(main_prediction="主胜"))]) as run, mock.patch.object(
                dap.time, "sleep"):
            outcome = run_prediction({**_match(), "market_repair_budget_id": "stable-task"}, self.cfg)
        self.assertEqual(outcome.status, "ok")
        self.assertEqual([call.kwargs["env"]["PREDICT_MARKET_BUDGET_ID"]
                          for call in run.call_args_list], ["stable-task", "stable-task"])

    def setUp(self):
        self.cfg = SchedulerConfig(predict_retries=1, predict_retry_backoff_seconds=0.0)
        self.clock = mock.patch.object(dap, "now_beijing",
                                      return_value=dap.parse_kickoff("2026-08-25", "18:00"))
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def test_started_match_never_launches_predictor(self):
        with mock.patch.object(dap, "now_beijing", return_value=dap.parse_kickoff("2026-08-25", "20:00")), \
             mock.patch.object(dap, "run_owned") as run:
            out = run_prediction(_match(), self.cfg)
        self.assertEqual(out.status, "blocked")
        run.assert_not_called()

    def test_retry_stops_when_kickoff_passes(self):
        with mock.patch.object(dap, "now_beijing", side_effect=[
                dap.parse_kickoff("2026-08-25", "19:58"),
                dap.parse_kickoff("2026-08-25", "20:00")]), \
             mock.patch.object(dap, "run_owned",
                               side_effect=subprocess.TimeoutExpired(cmd="x", timeout=360)) as run, \
             mock.patch.object(dap.time, "sleep"):
            out = run_prediction(_match(), self.cfg)
        self.assertEqual(out.status, "blocked")
        self.assertEqual(run.call_count, 1)

    def test_empty_or_invalid_data_is_not_success(self):
        for data in ({}, [], "bad"):
            with self.subTest(data=data), mock.patch.object(dap, "run_owned",
                    return_value=_proc(stdout=json.dumps({"success": True, "data": data}))):
                self.assertEqual(run_prediction(_match(), self.cfg).status, "failed")

    def test_ok_outcome(self):
        with mock.patch.object(dap, "run_owned", return_value=_proc(stdout=_ok_json(main_prediction="主胜"))) as run:
            out = run_prediction(_match(), self.cfg)
        self.assertEqual(out.status, "ok")
        self.assertEqual(out.data.get("main_prediction"), "主胜")
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("--okooo-driver") + 1], "local-chrome")

    def test_blocked_not_retried(self):
        blocked = json.dumps({"success": True, "data": {"prediction_blocked": True, "blocked_reason": "无盘口"}})
        with mock.patch.object(dap, "run_owned", return_value=_proc(stdout=blocked)) as run:
            out = run_prediction(_match(), self.cfg)
        self.assertEqual(out.status, "blocked")
        self.assertEqual(run.call_count, 1)  # definitive，不重试

    def test_recoverable_market_failure_is_retried(self):
        failures = [
            {"market_fetch_failure": {"status": "incomplete_market", "retryable": True, "message": "抓取失败，需补抓"}},
            {"market_fetch_failure": {"status": "pilot_initial_refresh_failed", "retryable": True,
                                     "message": "capture_timeout"}},
            {"candidate_execution_error": "Fotmob ConnectTimeout",
             "candidate_execution_failure": {"provider": "fotmob", "status": "transient_error", "retryable": True}},
        ]
        for failure in failures:
            blocked = json.dumps({"success": True, "data": {"prediction_blocked": True, **failure}})
            with self.subTest(failure=failure), mock.patch.object(dap, "run_owned",
                    side_effect=[_proc(stdout=blocked), _proc(stdout=_ok_json())]) as run, \
                    mock.patch.object(dap.time, "sleep"):
                out = run_prediction(_match(), self.cfg)
                self.assertEqual(out.status, "ok")
                self.assertEqual(run.call_count, 2)
            with mock.patch.object(dap, "run_owned", return_value=_proc(stdout=blocked)) as run, \
                    mock.patch.object(dap.time, "sleep"):
                out = run_prediction(_match(), self.cfg)
                self.assertEqual(out.status, "transient")
                self.assertEqual(run.call_count, 2)

    def test_access_verification_is_reported_as_failure_without_immediate_retry(self):
        blocked = json.dumps({"success": True, "data": {
            "prediction_blocked": True,
            "market_fetch_failure": {"status": "verification_required", "retryable": False, "message": "访问验证，需恢复访问"},
            "candidate_execution_failure": {"provider": "fotmob", "status": "transient_error", "retryable": True},
        }})
        with mock.patch.object(dap, "run_owned", return_value=_proc(stdout=blocked)) as run:
            out = run_prediction(_match(), self.cfg)
        self.assertEqual(out.status, "failed")
        self.assertEqual(run.call_count, 1)
        self.assertIn("访问验证", out.reason)

    def test_failed_not_retried(self):
        failed = json.dumps({"success": False, "error": "boom"})
        with mock.patch.object(dap, "run_owned", return_value=_proc(stdout=failed)) as run:
            out = run_prediction(_match(), self.cfg)
        self.assertEqual(out.status, "failed")
        self.assertEqual(run.call_count, 1)

    def test_timeout_is_transient_and_retried(self):
        with mock.patch.object(dap, "run_owned",
                               side_effect=subprocess.TimeoutExpired(cmd="x", timeout=1)) as run, \
             mock.patch.object(dap.time, "sleep"):
            out = run_prediction(_match(), self.cfg)
        self.assertEqual(out.status, "transient")
        self.assertEqual(run.call_count, 2)  # 1 + predict_retries

    def test_transient_then_success(self):
        seq = [subprocess.TimeoutExpired(cmd="x", timeout=1), _proc(stdout=_ok_json())]
        with mock.patch.object(dap, "run_owned", side_effect=seq) as run, \
             mock.patch.object(dap.time, "sleep"):
            out = run_prediction(_match(), self.cfg)
        self.assertEqual(out.status, "ok")
        self.assertEqual(run.call_count, 2)

    def test_no_json_is_transient(self):
        with mock.patch.object(dap, "run_owned", return_value=_proc(stdout="no json here")), \
             mock.patch.object(dap.time, "sleep"):
            out = run_prediction(_match(), self.cfg)
        self.assertEqual(out.status, "transient")

    def test_bad_json_is_transient(self):
        with mock.patch.object(dap, "run_owned", return_value=_proc(stdout="{bad json")), \
             mock.patch.object(dap.time, "sleep"):
            out = run_prediction(_match(), self.cfg)
        self.assertEqual(out.status, "transient")


class NightlyWindowEndTest(unittest.TestCase):
    """nightly 窗口右界 = 触发时刻之后最近的 cutoff:00（北京时间）。"""

    def _bj(self, y, mo, d, h, mi=0):
        from datetime import datetime
        return datetime(y, mo, d, h, mi, tzinfo=dap.BEIJING_TZ)

    def test_evening_trigger_maps_to_next_day_cutoff(self):
        # 周中 20:00 触发 -> 次日 06:00 截止
        now = self._bj(2026, 9, 10, 20, 0)
        end = nightly_window_end(now, 6)
        self.assertEqual((end.month, end.day, end.hour, end.minute), (9, 11, 6, 0))

    def test_weekend_1930_trigger_maps_to_next_day_cutoff(self):
        now = self._bj(2026, 9, 12, 19, 30)  # 周六 19:30
        end = nightly_window_end(now, 6)
        self.assertEqual((end.month, end.day, end.hour), (9, 13, 6))

    def test_trigger_before_cutoff_maps_to_same_day(self):
        # 异常早触发（如 03:00）-> 当日 06:00
        now = self._bj(2026, 9, 10, 3, 0)
        end = nightly_window_end(now, 6)
        self.assertEqual((end.month, end.day, end.hour), (9, 10, 6))

    def test_trigger_exactly_at_cutoff_rolls_forward(self):
        # 恰好 06:00 触发：candidate<=now -> 次日 06:00（不把窗口收成 0 长度）
        now = self._bj(2026, 9, 10, 6, 0)
        end = nightly_window_end(now, 6)
        self.assertEqual((end.month, end.day, end.hour), (9, 11, 6))

    def test_custom_cutoff_hour(self):
        now = self._bj(2026, 9, 10, 20, 0)
        end = nightly_window_end(now, 4)
        self.assertEqual((end.day, end.hour), (11, 4))

    def test_window_excludes_next_day_daytime_match(self):
        """核心诉求：20:00 触发时，次日 06:00 之后开赛的隔天场次落在窗口外。"""
        now = self._bj(2026, 9, 10, 20, 0)
        end = nightly_window_end(now, 6)
        tonight = self._bj(2026, 9, 10, 22, 45)      # 今晚场：在窗口内
        dawn = self._bj(2026, 9, 11, 3, 0)           # 次日凌晨场：在窗口内
        next_evening = self._bj(2026, 9, 11, 20, 0)  # 隔天晚场：窗口外
        self.assertTrue(now <= tonight < end)
        self.assertTrue(now <= dawn < end)
        self.assertFalse(now <= next_evening < end)


class NightlyWindowStartTest(unittest.TestCase):
    """窗口左界回溯：兜底吸收'开球正好压在触发时刻'的边界碰撞（周末 18:30/19:30 早场）。"""

    def _bj(self, y, mo, d, h, mi=0, s=0):
        from datetime import datetime
        return datetime(y, mo, d, h, mi, s, tzinfo=dap.BEIJING_TZ)

    def test_grace_shifts_start_back(self):
        now = self._bj(2026, 9, 12, 18, 0)  # 周六 18:00 触发
        start = nightly_window_start(now, 20)
        self.assertEqual((start.hour, start.minute), (17, 40))

    def test_zero_grace_is_no_op(self):
        now = self._bj(2026, 9, 12, 18, 0)
        self.assertEqual(nightly_window_start(now, 0), now)
        self.assertEqual(nightly_window_start(now), now)

    def test_negative_grace_treated_as_zero(self):
        now = self._bj(2026, 9, 12, 18, 0)
        self.assertEqual(nightly_window_start(now, -5), now)

    def test_kickoff_on_trigger_boundary_included_with_grace(self):
        """核心场景：19:30 开球、触发略晚于 19:30:00（启动延迟），左界回溯后仍进窗。"""
        now = self._bj(2026, 9, 12, 19, 30, 5)   # 触发晚了 5 秒
        start = nightly_window_start(now, 20)
        end = nightly_window_end(now, 6)
        kickoff_1930 = self._bj(2026, 9, 12, 19, 30)  # 19:30 整点开球
        # 无回溯：now > kickoff -> 被漏掉；有回溯：进窗
        self.assertFalse(now <= kickoff_1930 < end)
        self.assertTrue(start <= kickoff_1930 < end)

    def test_grace_does_not_pull_in_long_past_match(self):
        """回溯窗很短：早已开踢很久的比赛不会被卷进来。"""
        now = self._bj(2026, 9, 12, 20, 0)
        start = nightly_window_start(now, 20)   # 左界 19:40
        long_ago = self._bj(2026, 9, 12, 18, 30)  # 早开踢 90 分钟
        self.assertFalse(start <= long_ago)


class PrematchStateTest(unittest.TestCase):
    def test_nonobject_state_is_backed_up_instead_of_crashing_prematch(self):
        for content in ("[]", "null", '"legacy"'):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "state.json"
                path.write_text(content)
                with mock.patch.object(dap, "PREMATCH_STATE_FILE", path):
                    self.assertEqual(dap.load_prematch_state(), {})
                self.assertEqual(path.with_suffix(".json.corrupt").read_text(), content)
                self.assertFalse(path.exists())

    def test_legacy_naive_timestamp_uses_beijing_timezone(self):
        now = dap.now_beijing()
        naive = now.replace(tzinfo=None).isoformat()
        kept = prune_prematch_state({"legacy": naive, "aware": now.isoformat()}, ttl_days=2)
        self.assertEqual(kept, {"legacy": naive, "aware": now.isoformat()})

    def test_prune_drops_old_and_keeps_fresh(self):
        now = dap.now_beijing()
        state = {
            "fresh": now.isoformat(),
            "stale": (now - timedelta(days=5)).isoformat(),
            "bad": "not-a-date",
        }
        kept = prune_prematch_state(state, ttl_days=2)
        self.assertIn("fresh", kept)
        self.assertNotIn("stale", kept)
        self.assertNotIn("bad", kept)


class MatchDayGateTest(unittest.TestCase):
    def test_fail_open_when_file_missing(self):
        with mock.patch.object(dap, "MATCHDAYS_FILE", Path("/nonexistent/matchdays.txt")):
            self.assertTrue(is_match_day_now())

    def test_empty_file_means_no_matchday(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "md.txt"
            f.write_text("", encoding="utf-8")
            with mock.patch.object(dap, "MATCHDAYS_FILE", f):
                self.assertFalse(is_match_day_now())

    def test_today_in_file_is_matchday(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "md.txt"
            today = dap.now_beijing().date().isoformat()
            f.write_text(today + "\n", encoding="utf-8")
            with mock.patch.object(dap, "MATCHDAYS_FILE", f):
                self.assertTrue(is_match_day_now())

    def test_unrelated_date_not_matchday(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "md.txt"
            f.write_text("1999-01-01\n", encoding="utf-8")
            with mock.patch.object(dap, "MATCHDAYS_FILE", f):
                self.assertFalse(is_match_day_now())


class RunSummaryTest(unittest.TestCase):
    def test_zero_acceptance_is_degraded_even_when_review_loop_is_healthy(self):
        summary = RunSummary(mode="nightly", hit=1, loop_status="healthy")
        summary.record(_match(), PredictOutcome("deferred", None, "candidate_preflight"))
        self.assertEqual(summary.delivery_status(), "degraded")
        self.assertEqual(summary.status(), "degraded")
        self.assertEqual(summary.failed, [])

    def test_candidate_source_mismatch_precedes_access_check(self):
        match = _match()
        match["kickoff"] = dap.now_beijing() + timedelta(hours=2)
        league = match["league"]
        with mock.patch("domain.league_market_runtime.selected_route", return_value={"selected": True}), \
             mock.patch("domain.league_trial_activation.status", return_value={"leagues": {
                 league: {"delivery_ready": False, "error": "dependency_changed"}}}), \
             mock.patch("runtime.okooo_access.read_okooo_site_breaker") as access:
            outcome = dap._collection_preflight(match, SchedulerConfig())
        self.assertEqual(outcome, PredictOutcome("deferred", None, "candidate_preflight: dependency_changed"))
        access.assert_not_called()

    def test_status_escalation(self):
        s = RunSummary(mode="nightly")
        self.assertEqual(s.status(), "healthy")
        s.blocked.append(("[西甲] A vs B", "无盘口"))
        self.assertEqual(s.status(), "watch")
        s.failed.append(("[西甲] C vs D", "超时"))
        self.assertEqual(s.status(), "degraded")

    def test_loop_status_propagates(self):
        s = RunSummary(mode="nightly", loop_status="watch")
        self.assertEqual(s.status(), "watch")
        s2 = RunSummary(mode="nightly", loop_status="degraded")
        self.assertEqual(s2.status(), "degraded")

    def test_record_classifies(self):
        s = RunSummary(mode="nightly")
        s.record(_match("A", "B"), PredictOutcome("ok", {"x": 1}, ""))
        s.record(_match("C", "D"), PredictOutcome("blocked", None, "无盘口"))
        s.record(_match("E", "F"), PredictOutcome("transient", None, "超时"))
        self.assertEqual(s.predicted, 1)
        self.assertEqual(len(s.blocked), 1)
        self.assertEqual(len(s.failed), 1)

    def test_build_summary_card_shape(self):
        s = RunSummary(mode="nightly", hit=3, predicted=1, cards_sent=1, loop_status="watch")
        s.blocked.append(("[西甲] A vs B", "无盘口"))
        s.failed.append(("[英超] C vs D", "超时"))
        card = build_summary_card(s, dap.now_beijing(), "[08-25 20:00, 08-26 20:00)")
        self.assertIn("header", card)
        self.assertEqual(card["header"]["template"], "red")  # 有 failed -> degraded -> red
        self.assertTrue(any("elements" == k for k in card))

    def test_send_summary_skips_healthy_when_disabled(self):
        cfg = SchedulerConfig(send_summary_card=True, summary_card_on_healthy=False)
        s = RunSummary(mode="nightly", predicted=2, cards_sent=1)  # healthy
        with mock.patch.object(dap, "FeishuEnhancedSender") as sender:
            ok = send_summary_card(s, "https://hook", dap.now_beijing(), "win", cfg)
        self.assertFalse(ok)
        sender.assert_not_called()

    def test_send_summary_sends_when_degraded(self):
        cfg = SchedulerConfig(send_summary_card=True, summary_card_on_healthy=False)
        s = RunSummary(mode="nightly")
        s.failed.append(("[西甲] A vs B", "超时"))  # degraded
        instance = mock.Mock()
        instance.send_card.return_value = True
        with mock.patch.object(dap, "FeishuEnhancedSender", return_value=instance):
            ok = send_summary_card(s, "https://hook", dap.now_beijing(), "win", cfg)
        self.assertTrue(ok)
        instance.send_card.assert_called_once()

    def test_send_summary_disabled_entirely(self):
        cfg = SchedulerConfig(send_summary_card=False)
        s = RunSummary(mode="nightly")
        s.failed.append(("[西甲] A vs B", "超时"))
        with mock.patch.object(dap, "FeishuEnhancedSender") as sender:
            ok = send_summary_card(s, "https://hook", dap.now_beijing(), "win", cfg)
        self.assertFalse(ok)
        sender.assert_not_called()


class WebhookResolutionTest(unittest.TestCase):
    def test_cli_takes_priority(self):
        cfg = SchedulerConfig(default_webhook="https://config")
        got = dap._resolve_webhook("https://cli", cfg)
        self.assertEqual(got, "https://cli")

    def test_env_over_config(self):
        cfg = SchedulerConfig(default_webhook="https://config")
        with mock.patch.dict("os.environ", {"FEISHU_WEBHOOK_URL": "https://env"}):
            got = dap._resolve_webhook(None, cfg)
        self.assertEqual(got, "https://env")

    def test_config_fallback(self):
        cfg = SchedulerConfig(default_webhook="https://config")
        with mock.patch.dict("os.environ", {}, clear=True):
            got = dap._resolve_webhook(None, cfg)
        self.assertEqual(got, "https://config")

    def test_all_empty_returns_empty(self):
        cfg = SchedulerConfig(default_webhook="")
        with mock.patch.dict("os.environ", {}, clear=True):
            got = dap._resolve_webhook(None, cfg)
        self.assertEqual(got, "")

    def test_no_default_hardcoded_in_config(self):
        """回归：源码默认与入库 JSON 都不得再内联真实 webhook（机密不入库）。"""
        self.assertEqual(SchedulerConfig().default_webhook, "")


class WebhookDegradationTest(unittest.TestCase):
    def setUp(self):
        # 每个用例重置「只告警一次」的全局位，保证独立。
        dap._WEBHOOK_MISSING_WARNED = False

    def test_send_league_card_skips_without_webhook(self):
        with mock.patch.object(dap, "FeishuEnhancedSender") as sender:
            ok = dap.send_league_card("西甲", "2026-08-25", [_match()], "")
        self.assertFalse(ok)
        sender.assert_not_called()

    def test_send_summary_skips_without_webhook(self):
        cfg = SchedulerConfig(send_summary_card=True, summary_card_on_healthy=True)
        s = RunSummary(mode="nightly")
        s.failed.append(("[西甲] A vs B", "超时"))
        with mock.patch.object(dap, "FeishuEnhancedSender") as sender:
            ok = send_summary_card(s, "", dap.now_beijing(), "win", cfg)
        self.assertFalse(ok)
        sender.assert_not_called()

    def test_missing_webhook_warns_once(self):
        with mock.patch.object(dap.logger, "warning") as warn:
            self.assertFalse(dap._webhook_ready(""))
            self.assertFalse(dap._webhook_ready(""))
        self.assertEqual(warn.call_count, 1)


class PredictionHtmlPruneTest(unittest.TestCase):
    def _touch(self, d: Path, name: str, mtime: float):
        p = d / name
        p.write_text("x", encoding="utf-8")
        import os
        os.utime(p, (mtime, mtime))
        return p

    def test_keeps_recent_prunes_old_per_group(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # 5 份 prematch（保留最近 2），2 份 predictions（全保留），其它文件不动。
            for i in range(5):
                self._touch(d, f"m{i}_prematch.html", 1000 + i)
            self._touch(d, "2026-08-24_predictions.html", 2000)
            self._touch(d, "2026-08-25_predictions.html", 2001)
            keep_file = self._touch(d, "data_scraper.py", 3000)

            cfg = SchedulerConfig(keep_prediction_html=2)
            dap._prune_prediction_html(d, cfg)

            prematch = sorted(p.name for p in d.glob("*_prematch.html"))
            self.assertEqual(prematch, ["m3_prematch.html", "m4_prematch.html"])
            # predictions 未超阈值，全保留；无关文件不受影响。
            self.assertEqual(len(list(d.glob("*_predictions.html"))), 2)
            self.assertTrue(keep_file.exists())

    def test_keep_zero_disables_pruning(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for i in range(4):
                self._touch(d, f"m{i}_prematch.html", 1000 + i)
            dap._prune_prediction_html(d, SchedulerConfig(keep_prediction_html=0))
            self.assertEqual(len(list(d.glob("*_prematch.html"))), 4)

    def test_missing_dir_is_noop(self):
        # 不存在的目录不应抛异常。
        dap._prune_prediction_html(Path("/nonexistent/predictions"), SchedulerConfig(keep_prediction_html=5))


if __name__ == "__main__":
    unittest.main()
