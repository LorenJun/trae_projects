"""Prematch identity/time and cross-competition coverage boundaries."""
from copy import deepcopy
import unittest

from domain.prematch_context import observe, cross_competition_load


def target():
    return {"kickoff": "2026-11-08T22:00:00+08:00", "home_id": "10", "away_id": "20",
            "team_id_namespace": "fotmob"}


def bundle():
    return {"captured_at": "2026-11-08T21:02:00+08:00", "source": "isolated-provider",
            "team_id_namespace": "fotmob",
            "coverage": {"start": "2026-10-25T00:00:00+08:00", "end": "2026-11-08T00:00:00+08:00",
                         "team_ids": ["10", "20"], "all_competitions": True,
                         "competition_ids": ["league", "europe"]},
            "events": [
                {"event_id": "L", "kickoff": "2026-11-01T22:00:00+08:00",
                 "team_ids": ["10", "30"], "competition_id": "league", "status": "finished"},
                {"event_id": "E", "kickoff": "2026-11-05T22:00:00+08:00",
                 "team_ids": ["20", "10"], "competition_id": "europe", "status": "finished"}]}


class PrematchContextTest(unittest.TestCase):
    clock = "2026-11-08T21:04:00+08:00"

    def test_observe_missing_inputs_are_not_zero_features(self):
        result = observe({}, target(), as_of=self.clock)
        self.assertFalse(result["lineup"]["available"])
        self.assertFalse(result["cross_competition_load"]["available"])
        self.assertIsNone(result["cross_competition_load"]["features"])
        self.assertFalse(result["probability_adjustment_applied"])

    def test_cross_competition_load_counts_real_ids_and_excludes_same_day(self):
        source = bundle()
        prior = deepcopy(source)
        baseline = cross_competition_load(source, target(), as_of=self.clock)
        self.assertEqual(source, prior)
        self.assertTrue(baseline["available"])
        self.assertEqual(baseline["features"]["home"]["fixtures_7d"], 2)
        self.assertEqual(baseline["features"]["away"]["fixtures_14d"], 1)
        self.assertAlmostEqual(baseline["features"]["home"]["days_since_previous_kickoff"], 3.)
        source["events"].append({"event_id": "same-day", "kickoff": "2026-11-08T12:00:00+08:00",
                                 "team_ids": ["10", "30"], "competition_id": "league", "status": "finished"})
        self.assertEqual(cross_competition_load(source, target(), as_of=self.clock)["features"],
                         baseline["features"])

    def test_cross_competition_load_incomplete_and_wrong_namespace_stay_unavailable(self):
        for edit in (
                lambda b: b.update(team_id_namespace="okooo"),
                lambda b: b["coverage"].update(all_competitions=False),
                lambda b: b["coverage"].update(start="2026-11-01T00:00:00+08:00"),
                lambda b: b.update(captured_at="2026-11-08T22:01:00+08:00"),
                lambda b: b["coverage"].update(team_ids=["10", "30"])):
            source = bundle()
            edit(source)
            result = cross_competition_load(source, target(), as_of=self.clock)
            self.assertFalse(result["available"])
            self.assertIsNone(result["features"])

    def test_cross_competition_load_duplicate_and_unresolved_matches_rejected(self):
        source = bundle()
        source["events"].append(deepcopy(source["events"][0]))
        self.assertEqual(cross_competition_load(source, target(), as_of=self.clock)["reason"],
                         "invalid_or_duplicate_schedule_event")
        source = bundle()
        source["events"][0]["status"] = "postponed"
        self.assertEqual(cross_competition_load(source, target(), as_of=self.clock)["reason"],
                         "unresolved_prior_fixture_status")

    def test_observe_t60_xi_only_and_capture_must_precede_inference(self):
        snapshot = {"match_id": "100", "home_team": "A", "away_team": "B", "lineup": {
            "captured_at": "2026-11-08T21:03:00+08:00", "match_id": "100", "source_teams": ["A", "B"],
            "home_starting_xi": [{"player_id": str(i)} for i in range(1, 12)],
            "away_starting_xi": [{"player_id": str(i)} for i in range(12, 23)]}}
        result = observe(snapshot, target(), as_of=self.clock)
        self.assertTrue(result["lineup"]["available"])
        self.assertFalse(result["lineup"]["model_consumed"])
        self.assertEqual(len(result["lineup"]["features"]["home_player_ids"]), 11)
        for captured in ("2026-11-08T20:59:00+08:00", "2026-11-08T21:05:00+08:00",
                         "2026-11-08T22:00:00+08:00"):
            snapshot["lineup"]["captured_at"] = captured
            self.assertFalse(observe(snapshot, target(), as_of=self.clock)["lineup"]["available"])

    def test_observe_incomplete_and_predicted_xi_not_confirmed(self):
        snapshot = {"match_id": "100", "home_team": "A", "away_team": "B", "lineup": {
            "captured_at": "2026-11-08T21:03:00+08:00", "match_id": "100", "lineup_type": "predicted"}}
        self.assertFalse(observe(snapshot, target(), as_of=self.clock)["lineup"]["available"])

    def test_observe_predicted_source_flag_cannot_upgrade_confirmation(self):
        snapshot = {"match_id": "100", "home_team": "A", "away_team": "B", "lineup": {
            "captured_at": "2026-11-08T21:03:00+08:00", "match_id": "100",
            "lineup_type": "predicted", "confirmed": True}}
        self.assertFalse(observe(snapshot, target(), as_of=self.clock)["lineup"]["available"])
