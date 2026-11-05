"""攻防独立性与赛前日期隔离。"""

import json
from pathlib import Path
import tempfile
import unittest

from domain.team_strength import TeamStrengthService
from ml_prediction_models import PoissonModel


class TestTeamStrengthTemporal(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.league = self.root / "premier_league"
        (self.league / "players").mkdir(parents=True)
        for name, goals in (("A", 20), ("B", 5)):
            (self.league / "players" / f"{name}.json").write_text(json.dumps({
                "available_at": "2026-09-01",
                "players": [{"stats": {"goals": goals}, "transfer_status": "current"}]
            }))
        self.service = TeamStrengthService(str(self.root))
        self.service.cache.enabled = False

    def write_history(self, extra=""):
        rows = [f"| 2026-09-{day:02} | 20:00 | A | 3-0 | B | |" for day in range(1, 7)]
        (self.league / "teams_2026-27.md").write_text("\n".join(rows) + "\n" + extra)

    def test_future_roster_uses_prior_goals_and_cutoff_specific_cache(self):
        self.write_history()
        path = self.league / "players" / "A.json"
        path.write_text(json.dumps({"available_at": "2026-10-02", "players": [
            {"stats": {"goals": 999}, "market_value": 999, "transfer_status": "current"}
        ]}))
        from runtime.cache import PredictionCache
        self.service.cache = PredictionCache(str(self.root / "cache"), enabled=True)
        self.assertIsNotNone(self.service.load_player_data("premier_league", "A"))
        historical = self.service.analyze_team_strength("premier_league", "A", "2026-10-01")
        self.assertEqual(historical["strength_source"], "historical_goals_prior")
        self.assertEqual(historical["total_value"], 0)
        self.assertGreater(historical["attack"], historical["defense"])
        self.assertIsNotNone(self.service.load_player_data(
            "premier_league", "A", reference_date="2026-10-03"))

    def test_ranks_exclude_future_other_teams_and_unknown_timestamps(self):
        for name, metadata in (("C", {"available_at": "2026-10-01"}),
                               ("D", {})):
            (self.league / "players" / f"{name}.json").write_text(json.dumps({
                **metadata, "players": [{"stats": {"goals": 15}}]}))
        ranks = self.service._league_signal_ranks("premier_league", "2026-10-01")
        self.assertEqual(ranks, {"B": 0.0, "A": 1.0})

    def test_rfc_timestamp_and_future_player_records_are_filtered(self):
        path = self.league / "players" / "A.json"
        path.write_text(json.dumps({
            "last_updated": "Tue, 08 Sep 2026 10:55:41 GMT",
            "players": [{"stats": {"goals": 2}},
                        {"available_at": "2026-10-02", "stats": {"goals": 999}}]}))
        data = self.service.load_player_data("premier_league", "A", "2026-10-01")
        self.assertEqual(len(data["players"]), 1)
        self.assertIsNone(self.service.load_player_data("premier_league", "A", "2026-09-08"))

    def test_strong_attack_and_defense_preserve_asymmetric_lambda(self):
        self.write_history()
        home = self.service.analyze_team_strength("premier_league", "A", "2026-10-01",
                                                  xg_blend_weight_override=0)
        away = self.service.analyze_team_strength("premier_league", "B", "2026-10-01",
                                                  xg_blend_weight_override=0)
        self.assertGreater(home["attack"], away["attack"])
        self.assertLess(home["defense"], away["defense"])
        h, a = PoissonModel(1.5).calculate_expected_goals(
            home["attack"], home["defense"], away["attack"], away["defense"])
        self.assertGreater(h / a, 1.12)

    def test_attack_signal_without_defensive_history_uses_neutral_defense(self):
        a = self.service.analyze_team_strength("premier_league", "A", "2026-10-01",
                                               xg_blend_weight_override=0)
        b = self.service.analyze_team_strength("premier_league", "B", "2026-10-01",
                                               xg_blend_weight_override=0)
        self.assertEqual(a["defense"], 1.0)
        self.assertEqual(b["defense"], 1.0)

    def test_same_day_and_future_scores_do_not_change_strength(self):
        self.write_history()
        before = self.service.analyze_team_strength("premier_league", "A", "2026-10-01",
                                                    xg_blend_weight_override=0)
        self.write_history("| 2026-10-01 | 20:00 | A | 0-20 | B | |\n"
                           "| 2026-10-02 | 20:00 | A | 0-20 | B | |\n")
        after = TeamStrengthService(str(self.root)).analyze_team_strength(
            "premier_league", "A", "2026-10-01", xg_blend_weight_override=0)
        self.assertEqual(before["attack"], after["attack"])
        self.assertEqual(before["defense"], after["defense"])

    def test_goal_factor_evidence_preserves_the_league_denominator_and_sample_count(self):
        self.write_history("| 2026-10-01 | 20:00 | A | 0-20 | B | |\n")
        team = self.service.analyze_team_strength(
            "premier_league", "A", "2026-10-01", xg_blend_weight_override=0)
        evidence = team["attack_defense_evidence"]
        self.assertEqual(evidence["per_team_baseline"], 1.5)
        self.assertEqual(evidence["league_sample_size"], 6)
        self.assertEqual(evidence["history_cutoff_exclusive"], "2026-10-01")

    def test_xg_denominator_excludes_other_teams_future_and_same_day(self):
        past = [{"date": f"2026-09-{i:02}", "xg_for": 2.0, "xga": 1.0} for i in range(1, 6)]
        teams = {"A": {"n": 7, "matches": past, "season_xg_for_avg": 50, "season_xga_avg": 50},
                 "B": {"n": 7, "matches": [
                     {"date": m["date"], "xg_for": 1.0, "xga": 2.0} for m in past
                 ] + [{"date": d, "xg_for": 100, "xga": 100}
                      for d in ("2026-10-01", "2026-10-02")],
                       "season_xg_for_avg": 80, "season_xga_avg": 80}}
        (self.league / "team_xg_understat.json").write_text(json.dumps({"teams": teams}))
        factors = self.service._team_xg_factors("premier_league", "A", "2026-10-01")
        self.assertAlmostEqual(factors["attack_factor"], 2 / 1.5)
        self.assertAlmostEqual(factors["defense_factor"], 1 / 1.5)

    def test_future_and_same_day_injury_records_are_excluded_for_date_cutoff(self):
        for updated in ("2026-10-02", "2026-10-01T12:00:00+08:00"):
            self.assertFalse(self.service._injury_record_fresh(
                {"last_updated": updated}, "2026-10-01"))
        self.assertTrue(self.service._injury_record_fresh(
            {"last_updated": "2026-09-30T15:00:00Z"}, "2026-10-01"))

    def test_injury_timestamp_converts_timezone_and_preserves_time(self):
        self.assertTrue(self.service._injury_record_fresh(
            {"last_updated": "2026-10-01T00:30:00Z"}, "2026-10-01T09:00:00+08:00"))
        self.assertFalse(self.service._injury_record_fresh(
            {"last_updated": "2026-10-01T02:00:00Z"}, "2026-10-01T09:00:00+08:00"))
        self.assertFalse(self.service._injury_record_fresh(
            {"last_updated": "2026-08-01"}, "2026-10-01"))
        self.assertFalse(self.service._injury_record_fresh({}, "2026-10-01"))
