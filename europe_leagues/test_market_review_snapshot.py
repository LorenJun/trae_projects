import unittest

from domain.market_review import build_market_review_snapshot
from domain.postprocess import PredictionPostprocessService
from domain.review_learning import PredictionReviewLearningService


class MarketReviewSnapshotTest(unittest.TestCase):
    def test_builds_structured_market_review_snapshot(self):
        snapshot = build_market_review_snapshot(
            {
                "market_snapshot": {
                    "欧赔": {
                        "initial": {"home": 2.05, "draw": 3.4, "away": 3.6},
                        "final": {"home": 1.82, "draw": 3.55, "away": 4.2},
                    },
                    "亚值": {
                        "initial": {"handicap_value": -0.25, "home_water": 0.94, "away_water": 0.92},
                        "final": {"handicap_value": -0.75, "home_water": 0.86, "away_water": 1.04},
                    },
                    "大小球": {
                        "initial": {"line": 2.5, "over": 0.96, "under": 0.90},
                        "final": {"line": 2.75, "over": 0.92, "under": 0.96},
                    },
                    "凯利": {
                        "final": {"home": 0.91, "draw": 0.95, "away": 0.98},
                    },
                }
            }
        )

        self.assertTrue(snapshot["available"])
        self.assertEqual(snapshot["euro"]["direction"], "home")
        self.assertEqual(snapshot["asian"]["direction"], "home")
        self.assertEqual(snapshot["asian"]["handicap_move"], "home_deepen")
        self.assertEqual(snapshot["totals"]["direction"], "over")
        self.assertEqual(snapshot["kelly"]["lowest"], "home")
        self.assertEqual(snapshot["alignment"], "euro_asian_same_direction")
        self.assertLess(snapshot["euro"]["odds_delta"]["home"], 0)
        self.assertEqual(snapshot["asian"]["line_delta"], -0.5)

    def test_review_learning_prefers_direct_market_review_snapshot(self):
        service = PredictionReviewLearningService(base_dir=".")
        snapshot = {
            "available": True,
            "euro": {"final": {"home": 1.8, "draw": 3.5, "away": 4.5}, "direction": "home"},
            "asian": {"final": {"handicap_value": -0.75}, "direction": "home", "handicap_move": "home_deepen"},
            "totals": {"direction": "over"},
            "alignment": "euro_asian_same_direction",
        }

        meta = service._match_market_meta({"market_review_snapshot": snapshot}, {})
        review_snapshot = service._match_market_review_snapshot({"market_review_snapshot": snapshot}, meta)

        self.assertEqual(meta["asian_line"], -0.75)
        self.assertEqual(meta["euro_home"], 1.8)
        self.assertIs(review_snapshot, snapshot)

    def test_postprocess_applies_market_movement_review_bucket(self):
        service = PredictionPostprocessService({}, base_dir=".")
        current_odds = {
            "欧赔": {
                "initial": {"home": 2.05, "draw": 3.4, "away": 3.6},
                "final": {"home": 1.82, "draw": 3.55, "away": 4.2},
            },
            "亚值": {
                "initial": {"handicap_value": -0.25, "home_water": 0.94, "away_water": 0.92},
                "final": {"handicap_value": -0.75, "home_water": 0.86, "away_water": 1.04},
            },
        }

        adjusted, diag = service.apply_review_outcome_adjustment(
            final_probabilities={"home_win": 0.46, "draw": 0.29, "away_win": 0.25},
            league_code="premier_league",
            strength_diff=12,
            asian_handicap={"final": {"handicap_value": -0.75}},
            current_odds=current_odds,
            review_learning={
                "available": True,
                "market_movement_outcome_review": {
                    "home:home:home:home_deepen:euro_asian_same_direction": {
                        "sample_count": 5,
                        "miss_count": 3,
                        "miss_rate": 0.6,
                        "recommended_draw_shift": 0.01,
                        "recommended_upset_shift": 0.012,
                    }
                },
            },
        )

        self.assertIn("review-market-movement-correction", diag["signals"])
        self.assertEqual(
            diag["market_movement_review"]["matched_key"],
            "home:home:home:home_deepen:euro_asian_same_direction",
        )
        self.assertLess(adjusted["home_win"], 0.46)
        self.assertGreater(adjusted["draw"], 0.29)
        self.assertGreater(adjusted["away_win"], 0.25)

    def test_postprocess_keeps_three_sample_market_bucket_confidence_only(self):
        service = PredictionPostprocessService({}, base_dir=".")
        current_odds = {
            "欧赔": {
                "initial": {"home": 2.05, "draw": 3.4, "away": 3.6},
                "final": {"home": 1.82, "draw": 3.55, "away": 4.2},
            },
            "亚值": {
                "initial": {"handicap_value": -0.25, "home_water": 0.94, "away_water": 0.92},
                "final": {"handicap_value": -0.75, "home_water": 0.86, "away_water": 1.04},
            },
        }
        adjusted, diag = service.apply_review_outcome_adjustment(
            final_probabilities={"home_win": 0.46, "draw": 0.29, "away_win": 0.25},
            league_code="bundesliga",
            strength_diff=12,
            asian_handicap={"final": {"handicap_value": -0.75}},
            current_odds=current_odds,
            review_learning={
                "available": True,
                "market_movement_outcome_review": {
                    "home:home:home:home_deepen:euro_asian_same_direction": {
                        "sample_count": 3,
                        "miss_count": 3,
                        "miss_rate": 1.0,
                        "recommended_draw_shift": 0.02,
                        "recommended_upset_shift": 0.02,
                    }
                },
            },
        )
        self.assertFalse(diag["market_movement_review"]["qualified"])
        self.assertNotIn("review-market-movement-correction", diag["signals"])

    def test_postprocess_premier_home_stable_market_rebounds_to_draw(self):
        service = PredictionPostprocessService({}, base_dir=".")
        current_odds = {
            "欧赔": {
                "initial": {"home": 2.42, "draw": 3.3, "away": 3.05},
                "final": {"home": 2.28, "draw": 3.35, "away": 3.18},
            },
            "亚值": {
                "initial": {"handicap_value": -0.25, "home_water": 0.94, "away_water": 0.92},
                "final": {"handicap_value": -0.25, "home_water": 0.88, "away_water": 0.98},
            },
            "大小球": {
                "initial": {"line": 2.5, "over": 0.96, "under": 0.90},
                "final": {"line": 2.75, "over": 0.92, "under": 0.96},
            },
        }

        adjusted, diag = service.apply_review_outcome_adjustment(
            final_probabilities={"home_win": 0.351, "draw": 0.321, "away_win": 0.328},
            league_code="premier_league",
            strength_diff=3,
            asian_handicap={"final": {"handicap_value": -0.25}},
            current_odds=current_odds,
            review_learning={
                "available": True,
                "market_movement_outcome_review": {
                    "home:home:home:stable:euro_asian_same_direction": {
                        "sample_count": 8,
                        "miss_count": 8,
                        "miss_rate": 1.0,
                        "draw_miss_count": 8,
                        "draw_miss_rate": 1.0,
                        "opposite_miss_count": 0,
                        "opposite_miss_rate": 0.0,
                        "recommended_draw_shift": 0.022,
                        "recommended_upset_shift": 0.0,
                    }
                },
            },
        )

        self.assertIn("review-league-premier-home-stable-draw-rebound", diag["signals"])
        self.assertGreater(adjusted["draw"], adjusted["home_win"])

    def test_postprocess_bundesliga_away_market_rebounds_to_home(self):
        service = PredictionPostprocessService({}, base_dir=".")
        current_odds = {
            "欧赔": {
                "initial": {"home": 3.0, "draw": 3.35, "away": 2.28},
                "final": {"home": 2.72, "draw": 3.45, "away": 2.45},
            },
            "亚值": {
                "initial": {"handicap_value": -0.25, "home_water": 0.96, "away_water": 0.90},
                "final": {"handicap_value": -0.25, "home_water": 0.88, "away_water": 0.98},
            },
            "大小球": {
                "initial": {"line": 2.75, "over": 0.96, "under": 0.90},
                "final": {"line": 2.75, "over": 0.92, "under": 0.96},
            },
        }

        adjusted, diag = service.apply_review_outcome_adjustment(
            final_probabilities={"home_win": 0.342, "draw": 0.312, "away_win": 0.346},
            league_code="bundesliga",
            strength_diff=-6,
            asian_handicap={"final": {"handicap_value": -0.25}},
            current_odds=current_odds,
            review_learning={
                "available": True,
                "market_movement_outcome_review": {
                    "away:home:home:stable:euro_asian_same_direction": {
                        "sample_count": 8,
                        "miss_count": 8,
                        "miss_rate": 1.0,
                        "draw_miss_count": 0,
                        "draw_miss_rate": 0.0,
                        "opposite_miss_count": 8,
                        "opposite_miss_rate": 1.0,
                        "recommended_draw_shift": 0.0,
                        "recommended_upset_shift": 0.02,
                    }
                },
            },
        )

        self.assertIn("review-league-bundesliga-away-market-home-rebound", diag["signals"])
        self.assertGreater(adjusted["home_win"], adjusted["away_win"])

    def test_review_learning_shrinks_league_market_bucket_and_exposes_tiers(self):
        service = PredictionReviewLearningService(base_dir=".")
        sample = {
            "predicted_winner": "home",
            "actual_winner": "draw",
            "euro_move_direction": "home",
            "asian_move_direction": "home",
            "asian_handicap_move": "stable",
            "totals_move_direction": "over",
            "market_alignment": "euro_asian_same_direction",
            "home_team": "主队",
            "away_team": "客队",
            "actual_score": "1-1",
        }
        overall = service._build_market_movement_outcome_review([sample] * 10)
        league = service._build_market_movement_outcome_review([sample] * 5, "premier_league", overall)
        key = "home:home:home:stable:euro_asian_same_direction"
        bucket = league[key]
        self.assertEqual(bucket["adjustment_tier"], "light_adjustment")
        self.assertTrue(bucket["allow_probability_adjustment"])
        self.assertFalse(bucket["allow_direction_flip"])
        self.assertEqual(bucket["shrinkage"]["prior_scope"], "overall_same_bucket")
        self.assertGreater(bucket["posterior_rates"]["draw_miss_rate"], 0.9)


if __name__ == "__main__":
    unittest.main()
