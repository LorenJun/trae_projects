import unittest

from domain.intelligence import MatchIntelligenceEngine


class _DummyEwmaLearning:
    def __init__(self, by_team):
        self.by_team = by_team

    def get_team_ewma_features(self, league_code, team_name, match_date):
        return self.by_team.get(team_name, {})


class MatchIntelligenceNewSeasonProfileTest(unittest.TestCase):
    def test_new_season_profile_zero_regresses_without_evidence(self):
        engine = MatchIntelligenceEngine(team_ewma_learning=_DummyEwmaLearning({}))

        profile = engine._build_new_season_dynamic_profile(
            home_team="主队",
            away_team="客队",
            match_date="2026-09-20",
            analysis_context={},
            home_strength={"strength_source": "real"},
            away_strength={"strength_source": "real"},
            home_ctx={},
            away_ctx={},
            home_ewma={},
            away_ewma={},
            home_shape={"style": "unknown"},
            away_shape={"style": "unknown"},
        )

        self.assertFalse(profile["available"])
        self.assertEqual(profile["quant_delta"]["home_delta"], 0.0)
        self.assertEqual(profile["quant_delta"]["away_delta"], 0.0)
        self.assertEqual(profile["quant_delta"]["draw_delta"], 0.0)
        self.assertEqual(profile["quant_delta"]["over_under_delta"], 0.0)
        self.assertIn("europe_load_unobserved", profile["scenario_tags"])

    def test_new_season_profile_uses_tactics_form_injuries_and_europe_load(self):
        home_ewma = {
            "sample_size": 4,
            "ewma": {"points_5": 2.3, "gf_5": 1.9, "ga_5": 1.2},
            "recent_matches": [
                {"is_home": True, "points": 3, "team_goals": 2, "opp_goals": 0},
                {"is_home": True, "points": 3, "team_goals": 3, "opp_goals": 1},
                {"is_home": False, "points": 1, "team_goals": 1, "opp_goals": 1},
            ],
        }
        away_ewma = {
            "sample_size": 4,
            "ewma": {"points_5": 0.8, "gf_5": 1.4, "ga_5": 1.8},
            "recent_matches": [
                {"is_home": False, "points": 0, "team_goals": 1, "opp_goals": 2},
                {"is_home": False, "points": 1, "team_goals": 0, "opp_goals": 0},
                {"is_home": True, "points": 1, "team_goals": 2, "opp_goals": 2},
            ],
        }
        engine = MatchIntelligenceEngine(
            team_ewma_learning=_DummyEwmaLearning({"主队": home_ewma, "客队": away_ewma})
        )

        profile = engine._build_new_season_dynamic_profile(
            home_team="主队",
            away_team="客队",
            match_date="2026-09-20",
            analysis_context={
                "team_context": {
                    "home": {"recent": {"points": 10, "matches": 4}},
                    "away": {"recent": {"points": 3, "matches": 4}},
                },
                "europe_context": {
                    "away": {
                        "competition": "europa_league",
                        "rest_days": 3,
                        "played_midweek": True,
                        "rotation_risk": 0.7,
                    }
                },
            },
            home_strength={"strength_source": "real"},
            away_strength={
                "strength_source": "real",
                "injury_impact": {
                    "applied": True,
                    "attack_penalty": 0.08,
                    "defense_penalty": 0.04,
                },
            },
            home_ctx={"recent": {"points": 10, "matches": 4}},
            away_ctx={"recent": {"points": 3, "matches": 4}},
            home_ewma=home_ewma,
            away_ewma=away_ewma,
            home_shape={"formation": "4-3-3", "style": "attacking", "score": 0.0},
            away_shape={"formation": "5-4-1", "style": "defensive", "score": 0.0},
        )

        self.assertTrue(profile["available"])
        self.assertGreater(profile["quant_delta"]["home_delta"], 0.0)
        self.assertLess(profile["quant_delta"]["away_delta"], 0.0)
        self.assertGreater(profile["quant_delta"]["over_under_delta"], 0.0)
        self.assertIn("new_season_window", profile["scenario_tags"])
        self.assertIn("home_attacking_vs_away_low_block", profile["scenario_tags"])
        self.assertEqual(profile["competition_load"]["away"]["label"], "high")

    def test_build_match_intelligence_exposes_new_season_quant_adjustment(self):
        home_ewma = {"sample_size": 5, "ewma": {"points_5": 2.0, "gf_5": 1.8, "ga_5": 1.1}, "recent_matches": []}
        away_ewma = {"sample_size": 5, "ewma": {"points_5": 0.9, "gf_5": 1.2, "ga_5": 1.7}, "recent_matches": []}
        engine = MatchIntelligenceEngine(
            team_ewma_learning=_DummyEwmaLearning({"主队": home_ewma, "客队": away_ewma})
        )

        intel = engine._build_match_intelligence(
            league_code="premier_league",
            home_team="主队",
            away_team="客队",
            match_date="2026-09-20",
            analysis_context={
                "team_context": {
                    "home": {"recent": {"points": 9, "matches": 4}, "formations": [{"formation": "4-3-3"}]},
                    "away": {"recent": {"points": 3, "matches": 4}, "formations": [{"formation": "5-4-1"}]},
                }
            },
            current_odds=None,
            home_strength={"strength": 78.0, "strength_source": "real"},
            away_strength={"strength": 70.0, "strength_source": "real"},
        )

        self.assertIn("new_season_dynamic_profile", intel)
        self.assertGreater(intel["quant_adjustment"]["new_season_home_delta"], 0.0)
        self.assertGreaterEqual(intel["quant_adjustment"]["resonance_ou_delta"], 0.0)
        self.assertIn("home_attacking_vs_away_low_block", intel["scenario_tags"])


if __name__ == "__main__":
    unittest.main()
