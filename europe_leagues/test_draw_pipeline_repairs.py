"""日期、平局表达与不可变学习的业务合同验证。"""

from copy import deepcopy
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime
from pathlib import Path

from domain.conditional_outcome import fit, predict, authorize
from domain.inference import InferencePipelineService
from domain.review_learning import PredictionReviewLearningService
from domain.xg_data import crosscheck_fixtures, matchup_xg, team_table
from result_manager import ResultManager
from storage import PredictionArchiveStore
from runtime.result_sync import _load_registry, _save_registry
from domain.prediction_evidence import persistence_time_gate
from domain.live import LiveRefreshService
from domain.postprocess import PredictionPostprocessService
from okooo_live_snapshot import extract_current_odds
import multiprocessing


def _concurrent_archive_commit(root, key, barrier):
    store = PredictionArchiveStore(root)
    archive = store.load()
    archive[key] = {"prediction": "平局"}
    barrier.wait(timeout=10)
    store.save(archive)


class DrawPipelineRepairsTest(unittest.TestCase):
    def test_two_processes_commit_without_losing_either_prediction(self):
        with tempfile.TemporaryDirectory() as root:
            context = multiprocessing.get_context("spawn")
            barrier = context.Barrier(3)
            processes = [context.Process(target=_concurrent_archive_commit, args=(root, key, barrier))
                         for key in ("a", "b")]
            for process in processes:
                process.start()
            try:
                barrier.wait(timeout=10)
                for process in processes:
                    process.join(timeout=10)
                    self.assertEqual(process.exitcode, 0)
                self.assertEqual(set(PredictionArchiveStore(root).load()), {"a", "b"})
            finally:
                for process in processes:
                    if process.is_alive():
                        process.terminate()
                        process.join(timeout=2)

    def test_stale_archive_writers_preserve_new_match_result_and_first_freeze(self):
        with tempfile.TemporaryDirectory() as root:
            store = PredictionArchiveStore(root)
            store.save({"a": {"prediction": "主胜"}})
            review, prediction = store.load(), store.load()
            review["a"].update(actual_winner="draw", actual_score="1-1",
                               prematch_prediction={"prediction": "主胜"})
            review["b"] = {"prediction": "平局"}
            store.save(review)
            prediction["a"]["prediction"] = "客胜"
            prediction["a"]["prematch_prediction"] = {"prediction": "客胜"}
            prediction["c"] = {"prediction": "主胜"}
            store.save(prediction)
            result = store.load()
            self.assertEqual(set(result), {"a", "b", "c"})
            self.assertEqual(result["a"]["actual_score"], "1-1")
            self.assertEqual(result["a"]["prematch_prediction"]["prediction"], "主胜")

    def test_stale_registry_commit_cannot_undo_completed_or_new_queue_item(self):
        with tempfile.TemporaryDirectory() as root:
            _save_registry(root, {"a": {"status": "pending", "check_count": 1}})
            first, second = _load_registry(root), _load_registry(root)
            first["a"].update(status="completed", actual_score="0-0")
            first["b"] = {"status": "pending"}
            _save_registry(root, first)
            second["a"].update(status="fetch_failed", check_count=2)
            _save_registry(root, second)
            self.assertEqual(_load_registry(root)["a"]["status"], "completed")
            self.assertEqual(_load_registry(root)["a"]["actual_score"], "0-0")
            self.assertIn("b", _load_registry(root))

    def test_kickoff_rechecked_and_missing_or_late_capture_rejected(self):
        result = {"match_date": "2026-10-28", "match_time": "20:00",
                  "timestamp": "2026-10-28T19:58",
                  "market_snapshot": {"captured_at": "2026-10-28T19:57", "identity_verified": True}}
        self.assertTrue(persistence_time_gate(
            result, now=datetime(2026, 10, 28, 19, 59), require_identity=True)["passed"])
        self.assertEqual(persistence_time_gate(
            result, now=datetime(2026, 10, 28, 20))["reason"], "prediction_crossed_kickoff")
        result["market_snapshot"]["captured_at"] = "2026-10-28T20:00"
        self.assertFalse(persistence_time_gate(result, now=datetime(2026, 10, 28, 19, 59))["passed"])
        result["market_snapshot"] = {"captured_at": "2026-10-28T19:57"}
        self.assertEqual(persistence_time_gate(result, now=datetime(2026, 10, 28, 19, 59),
            require_identity=True)["reason"], "unverified_market_identity")

    def test_report_refresh_failure_cannot_hydrate_cache(self):
        service = LiveRefreshService("/unused", {}, None)
        with patch.object(service, "hydrate_existing_snapshot_odds") as hydrate, \
                patch.object(service, "refresh_live_snapshot") as refresh:
            result = service.prepare_prediction_inputs(home_team="H", away_team="A",
                league_code="la_liga", match_date="2026-10-28", current_odds=None,
                match_id="12345", force_refresh_odds=False, okooo_driver="local-chrome",
                okooo_headed=False, match_time="20:00", analysis_context={"report_refresh_failed": True})
        hydrate.assert_not_called()
        refresh.assert_not_called()
        self.assertEqual(result["current_odds"], {})
        self.assertEqual(result["realtime"]["okooo"]["refresh_status"], "fetch_failed")

    def test_live_snapshot_metadata_reaches_next_day_persistence_gate(self):
        payload = {
            "match_id": "1328143", "captured_at": "2026-10-28T20:43:22",
            "identity_verified": True, "identity_source": "independent_schedule",
            "schedule": {"mid": "1328143", "text": "2026-10-29 AC米兰 01:30 博洛尼亚"},
        }
        result = {
            "match_date": "2026-10-29", "match_time": "01:30",
            "timestamp": "2026-10-28T20:46:00",
            "market_snapshot": PredictionPostprocessService.build_market_snapshot(
                extract_current_odds(payload)),
        }
        self.assertEqual(result["market_snapshot"]["match_id"], "1328143")
        self.assertEqual(result["market_snapshot"]["identity_source"], "independent_schedule")
        self.assertTrue(persistence_time_gate(
            result, now=datetime(2026, 10, 28, 20, 47), require_identity=True)["passed"])
        for bad_capture in (None, "2026-10-29T01:30:00"):
            with self.subTest(captured_at=bad_capture):
                payload["captured_at"] = bad_capture
                result["market_snapshot"] = PredictionPostprocessService.build_market_snapshot(
                    extract_current_odds(payload))
                self.assertFalse(persistence_time_gate(
                    result, now=datetime(2026, 10, 28, 20, 47), require_identity=True)["passed"])
        payload["captured_at"] = "2026-10-28T20:43:22"
        payload.pop("identity_verified")
        result["market_snapshot"] = PredictionPostprocessService.build_market_snapshot(
            extract_current_odds(payload))
        self.assertEqual(persistence_time_gate(
            result, now=datetime(2026, 10, 28, 20, 47), require_identity=True)["reason"],
            "unverified_market_identity")

    def form(self):
        return {"available": True, "history_cutoff_exclusive": "2026-10-01",
                "ewma": {"gf_5": 2., "ga_5": .5}, "windows": {"n5": 5},
                "recent_matches": [{"date": f"2026-09-{d:02}"} for d in range(1, 6)]}

    def recent(self, ctx):
        return object.__new__(InferencePipelineService)._apply_recent_form_lambda(
            league_code="la_liga", base_home_lambda=1.2, base_away_lambda=.8,
            per_team_baseline=1.3, home_advantage=1.12,
            analysis_context=ctx, match_date="2026-10-01")

    def test_recent_ewma_reaches_lambda_with_dated_sample_contract(self):
        ctx = {"ewma_form": {"home": self.form(), "away": self.form()}}
        h, a, diag = self.recent(ctx)
        self.assertTrue(diag["applied"])
        self.assertEqual(diag["sample"], 5)
        self.assertEqual(diag["source"], "chronological_ewma_v2")
        self.assertAlmostEqual(h, .8*1.2+.2*(2*.5/1.3*1.12))
        self.assertAlmostEqual(a, .8*.8+.2*(2*.5/1.3))

    def test_same_day_future_missing_and_negative_recent_data_are_rejected(self):
        for change in ("same", "future", "cutoff", "negative", "nan"):
            ctx = {"ewma_form": {"home": self.form(), "away": self.form()}}
            form = ctx["ewma_form"]["away"]
            if change in ("same", "future"):
                form["recent_matches"][0]["date"] = "2026-10-01" if change == "same" else "2026-10-02"
            elif change == "cutoff":
                form.pop("history_cutoff_exclusive")
            else:
                form["ewma"]["gf_5"] = -1 if change == "negative" else float("nan")
            h, a, diag = self.recent(ctx)
            self.assertFalse(diag["applied"])
            self.assertEqual((h, a), (1.2, .8))
        self.assertFalse(self.recent({"home_gf5": 10, "away_gf5": 10})[2]["applied"])

    def test_attribution_reads_execution_and_rejected_candidates(self):
        p = {"home_win": .5, "draw": .3, "away_win": .2}
        q = {"home_win": .55, "draw": .25, "away_win": .2}
        summary = InferencePipelineService._build_draw_mass_attribution_summary(
            league_code="premier_league", model_only_prob=p, fusion_prob=p,
            live_diag={"adjusted_probabilities": q}, review_diag={}, match_intel_diag={},
            real_ou_diag={}, draw_guard_diag={}, final_prob=q,
            execution_stages={"model_only": p, "market_fused": p, "review": q},
            adjustment_ledger={"entries": [
                {"stage": "review", "before": p, "after": q, "candidate": q, "accepted": True},
                {"stage": "intel", "before": q, "after": q, "candidate": p, "accepted": False},
            ]})
        self.assertEqual(summary["fusion_draw"], .3)
        self.assertEqual(summary["main_sink"], "review")
        self.assertEqual(summary["ledger_changes"][1]["draw_delta"], 0)

    def test_three_class_learner_can_rank_draw_first_and_ignores_future_other_leagues(self):
        rows = []
        for y in range(3):
            for i in range(30):
                rows.append({"date": f"2026-08-{i%28+1:02}", "league": "la_liga",
                             "y": y, "features": {"goal_total": 1.2 if y == 1 else 3.2,
                                                 "signed_goal_edge": 1 if y == 0 else -1 if y == 2 else 0}})
        artifact = fit(rows, league="la_liga", cutoff="2026-10-01")
        p = predict({"goal_total": 1.2, "signed_goal_edge": 0}, artifact,
                    league="la_liga", cutoff="2026-10-01")
        self.assertEqual(max(p, key=p.get), "draw")
        self.assertGreater(p["draw"], 1/3)
        self.assertAlmostEqual(sum(p.values()), 1)
        extra = [dict(r, date="2026-10-01", y=0) for r in rows]
        extra += [dict(r, league="serie_a", y=0) for r in rows]
        self.assertEqual(artifact, fit(rows+extra, league="la_liga", cutoff="2026-10-01"))
        with self.assertRaises(ValueError):
            predict({}, artifact, league="serie_a", cutoff="2026-10-01")
        self.assertFalse(authorize({}, league="la_liga", cutoff="2026-10-01")[0])

    def test_xg_datetime_crosscheck_and_prior_date_attack_defense(self):
        raw = {"dates": [{"id": "1", "isResult": True, "datetime": "2026-09-20 16:30:00",
                         "h": {"title": "H"}, "a": {"title": "A"},
                         "goals": {"h": "1", "a": "1"}, "xG": {"h": "1.3", "a": ".8"}}]}
        fact = {"date": "2026-09-21", "home": "H", "away": "A", "hg": 1, "ag": 1}
        accepted, audit = crosscheck_fixtures(raw, [fact], {"H": "H", "A": "A"})
        self.assertEqual(audit["accepted"], 1)
        self.assertEqual(crosscheck_fixtures(raw, [dict(fact, date="2026-09-20")],
                                           {"H": "H", "A": "A"})[1]["accepted"], 0)
        payload = team_table(accepted, {"season": "2025", "teams": {"old": {}}})
        self.assertIn("2025", payload["historical_seasons"])
        for team in payload["teams"]:
            payload["teams"][team]["matches"] *= 3
        p, diag = matchup_xg(payload, "H", "A", "2026-09-22")
        self.assertAlmostEqual(p[0], 1.3)
        self.assertAlmostEqual(p[1], .8)
        self.assertIsNone(matchup_xg(payload, "H", "A", "2026-09-21")[0])

    def test_reprediction_keeps_first_certified_freeze_and_learning_ignores_mutable_fields(self):
        day = "2026-09-20"
        version = {"evidence_schema": 1, "generated_at": day+"T18:00", "recorded_at": day+"T18:01",
                   "kickoff_at": day+"T20:00", "market_quality_gate": {"passed": True},
                   "predicted_winner": "draw", "top_scores": [["1-1", .2]]}
        with tempfile.TemporaryDirectory() as root:
            manager = ResultManager(root)
            entry = {"match_id": "m", "league": "la_liga", "match_date": day,
                     "home_team": "H", "away_team": "A", "applied_prediction": version}
            manager._archive_prediction(deepcopy(entry))
            second = deepcopy(entry)
            second["applied_prediction"].update(predicted_winner="home", recorded_at=day+"T18:05")
            manager._archive_prediction(second)
            stored = manager._load_prediction_archive()["m"]
            self.assertEqual(stored["prematch_prediction"], version)
            self.assertEqual(stored["latest_prematch_prediction"]["predicted_winner"], "home")
            stored.update(actual_score="1-1", actual_winner="draw", predicted_winner="away",
                          predicted_scores=["0-3"])
            service = PredictionReviewLearningService(root)
            with patch("result_manager.ResultManager._build_unified_prediction_samples",
                       return_value={"m": stored}):
                rows = service._load_completed_samples(days=30, as_of_date="2026-10-01")
            self.assertEqual(rows[0]["predicted_winner"], "draw")
            self.assertEqual(rows[0]["predicted_scores"], ["1-1"])
