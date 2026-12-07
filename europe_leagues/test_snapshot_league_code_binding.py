from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from okooo_live_snapshot import LEAGUE_CODE_TO_CN
from okooo_save_snapshot import _league_slug
from storage.fixtures import FixtureRepository

BJ = timezone(timedelta(hours=8))


class SnapshotLeagueCodeBindingTest(unittest.TestCase):
    """Refresh passes the Chinese league label; the snapshot must carry the project code."""

    def test_five_leagues_bind_with_snapshot_league_code(self):
        kickoff = datetime.now(BJ) + timedelta(hours=2)
        for i, code in enumerate(("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp:
                snapshot = {"captured_at": (kickoff-timedelta(hours=1)).isoformat(),
                            "identity_verified": True, "match_id": str(1336000+i),
                            "league_code": _league_slug(LEAGUE_CODE_TO_CN[code]),
                            "home_team": "A", "away_team": "B", "match_date": kickoff.date().isoformat()}
                result = FixtureRepository(Path(tmp)).bind_current_target(
                    snapshot, league=code, home="A", away="B", kickoff=kickoff.isoformat(),
                    as_of=(kickoff-timedelta(minutes=55)).isoformat())
                self.assertEqual(result["reason"], "current_fixture_fields_bound")
                self.assertTrue(result["passed"])
                self.assertTrue(result["fixture_record_id"])
                self.assertFalse(result["additional_identity_proof_required"])

    def test_new_binding_visible_after_actual_registration_only(self):
        clock = datetime.now(BJ)
        kickoff = clock + timedelta(hours=2)
        snapshot = {"captured_at": (clock-timedelta(minutes=1)).isoformat(),
                    "identity_verified": True, "match_id": "1336393",
                    "league_code": "bundesliga", "home_team": "汉堡",
                    "away_team": "门兴格拉德巴赫", "match_date": kickoff.date().isoformat()}
        with tempfile.TemporaryDirectory() as tmp:
            repository = FixtureRepository(tmp)
            result = repository.bind_current_target(
                snapshot, league="bundesliga", home="汉堡", away="门兴格拉德巴赫",
                kickoff=kickoff.isoformat(), as_of=clock.isoformat())
            self.assertTrue(result["passed"])
            self.assertIsNone(repository.resolve("okooo", "1336393", as_of=clock.isoformat()))
            resolved = repository.prediction_identity(
                provider="okooo", provider_id="1336393", league="bundesliga",
                home="汉堡", away="门兴格拉德巴赫", kickoff=kickoff.isoformat(),
                as_of=result["checked_at"])
            self.assertTrue(resolved["passed"])
            self.assertEqual(resolved["fixture_record_id"], result["fixture_record_id"])
            conflict = repository.bind_current_target(
                {**snapshot, "away_team": "另一球队"}, league="bundesliga",
                home="汉堡", away="另一球队", kickoff=kickoff.isoformat(),
                as_of=result["checked_at"])
            self.assertFalse(conflict["passed"])
            self.assertEqual(conflict["reason"], "fixture_mapping_identity_or_status_conflict")

    def test_registration_crossing_kickoff_blocks(self):
        clock = datetime.now(BJ)
        kickoff = clock + timedelta(hours=1)
        snapshot = {"captured_at": clock.isoformat(), "identity_verified": True,
                    "match_id": "123", "league_code": "la_liga", "home_team": "A",
                    "away_team": "B", "match_date": kickoff.date().isoformat()}
        with tempfile.TemporaryDirectory() as tmp:
            repository = FixtureRepository(tmp)
            original = repository.records.get_record
            def recorded_after_start(record_id):
                row = original(record_id)
                if row is None:
                    return None
                return {**row, "recorded_at": (kickoff+timedelta(seconds=1)).isoformat()}
            with patch.object(repository.records, "get_record", side_effect=recorded_after_start):
                result = repository.bind_current_target(
                    snapshot, league="la_liga", home="A", away="B",
                    kickoff=kickoff.isoformat(), as_of=clock.isoformat())
            self.assertFalse(result["passed"])
            self.assertEqual(result["reason"], "current_fixture_binding_after_kickoff")

    def test_missing_snapshot_distinct_from_identity_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = FixtureRepository(tmp).bind_current_target(
                {}, league="la_liga", home="A", away="B",
                kickoff="2026-11-08T22:00", as_of="2026-11-08T21:00")
            self.assertFalse(result["passed"])
            self.assertEqual(result["reason"], "current_fixture_snapshot_missing")

    def test_selected_route_preserves_refresh_failure_for_scheduler(self):
        from contextlib import ExitStack
        from enhanced_prediction_workflow import EnhancedPredictor
        from daily_auto_predict import _predict_once
        import json
        import subprocess
        predictor = EnhancedPredictor.__new__(EnhancedPredictor)
        for status, retryable, expected in (
                ("fetch_failed", True, "transient"),
                ("verification_required", False, "failed")):
            with self.subTest(status=status), ExitStack() as stack:
                stack.enter_context(patch("domain.league_market_runtime.selected_route",
                                          return_value={"record_id": "route"}))
                stack.enter_context(patch("domain.league_market_runtime.prediction_result",
                                          return_value={"prediction_blocked": True,
                                                        "blocked_reason": "league_market_candidate_execution_blocked"}))
                for module in ("league_score_runtime", "league_totals_runtime",
                               "league_clean_shot_runtime", "paired_odds_trial"):
                    stack.enter_context(patch("domain."+module+".attach",
                                              side_effect=lambda root, result: result))
                result = predictor._predict_selected_route(
                    "/tmp", {"passed": False, "reason": "current_fixture_snapshot_missing"},
                    league_code="bundesliga", match_date="2026-11-07", current_odds={},
                    home_team="汉堡", away_team="门兴格拉德巴赫", match_time="03:30",
                    realtime={"okooo": {"refreshed": False, "refresh_status": status,
                                       "retryable": retryable,
                                       "errors": [{"error": "actual_capture_failure"}]}},
                    analysis_context={})
                self.assertEqual(result["market_fetch_failure"]["message"], "actual_capture_failure")
                completed = subprocess.CompletedProcess(
                    [], 0, stdout=json.dumps({"success": True, "data": result}), stderr="")
                stack.enter_context(patch("daily_auto_predict.run_owned", return_value=completed))
                outcome = _predict_once(
                    {"league": "bundesliga", "home_team": "汉堡", "away_team": "门兴格拉德巴赫",
                     "match_date": "2026-11-07", "match_time": "03:30"}, 60)
                self.assertEqual(outcome.status, expected)
                self.assertEqual(outcome.reason, "actual_capture_failure")

    def test_missing_league_code_still_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = FixtureRepository(Path(tmp)).bind_current_target(
                {"captured_at": "2026-11-08T21:00:00+08:00", "identity_verified": True,
                 "match_id": "1", "home_team": "A", "away_team": "B", "match_date": "2026-11-08"},
                league="la_liga", home="A", away="B", kickoff="2026-11-08T22:00",
                as_of="2026-11-08T21:05:00+08:00")
            self.assertEqual(result["reason"], "fixture_mapping_identity_or_status_conflict")


if __name__ == "__main__":
    unittest.main()
