import unittest

from domain.inference import InferencePipelineService
from domain.league_strategies.bundesliga.strategy import BundesligaStrategy
from domain.league_strategies.registry import LeagueStrategyRegistry
from domain.postprocess import PredictionPostprocessService
from domain.league_strategies.types import (
    InferencePolicyContext,
    InferencePolicyResult,
    OutcomeAdjustmentContext,
    OutcomeAdjustmentPlanResult,
)


class BundesligaStrategyTest(unittest.TestCase):
    def setUp(self):
        self.strategy = BundesligaStrategy()

    @staticmethod
    def _fallback(_context):
        return OutcomeAdjustmentPlanResult(
            plan={"draw_shift": 0.0, "away_shift": 0.0, "home_shift": 0.0},
            diag={"owner": "shared", "signals": []},
        )

    def test_registry_returns_bundesliga_strategy(self):
        strategy = LeagueStrategyRegistry.get("bundesliga")
        self.assertIsInstance(strategy, BundesligaStrategy)

    def test_inference_policy_owns_outcomes_and_blocks_cross_side_flips(self):
        context = InferencePolicyContext(
            league_code="bundesliga",
            analysis_context={},
            current_odds={},
            profile={},
            market_context={"handicap_depth_bucket": "level_ball"},
            base_recent_form_weight=0.3,
        )

        result = self.strategy.build_inference_policy(
            context,
            fallback=lambda _context: InferencePolicyResult(
                policy={"handicap_depth_bucket": "level_ball"},
                diag={"owner": "shared"},
            ),
        )

        self.assertEqual(result.policy["outcome_policy_owner"], "bundesliga")
        self.assertFalse(result.policy["draw_promote_enabled"])
        self.assertEqual(
            result.policy["outcome_stage_flip_permissions"]["review_outcome_adjustment"],
            "draw_only",
        )
        self.assertEqual(
            result.policy["outcome_stage_flip_permissions"]["market_sentiment_adjustment"],
            "draw_only",
        )
        self.assertEqual(result.policy["outcome_probability_temperature"], 0.95)
        self.assertFalse(result.policy["outcome_walk_forward_calibration_enabled"])

    def test_probability_temperature_sharpens_without_changing_direction(self):
        probabilities = {"home_win": 0.46, "draw": 0.30, "away_win": 0.24}

        calibrated, diag = InferencePipelineService._apply_outcome_temperature_calibration(
            probabilities,
            0.95,
        )

        self.assertTrue(diag["applied"])
        self.assertTrue(diag["argmax_preserved"])
        self.assertEqual(diag["before_top"], "home_win")
        self.assertEqual(diag["after_top"], "home_win")
        self.assertGreater(calibrated["home_win"], probabilities["home_win"])
        self.assertAlmostEqual(sum(calibrated.values()), 1.0)

    def test_neutral_probability_temperature_is_noop(self):
        probabilities = {"home_win": 0.46, "draw": 0.30, "away_win": 0.24}

        calibrated, diag = InferencePipelineService._apply_outcome_temperature_calibration(
            probabilities,
            1.0,
        )

        self.assertFalse(diag["applied"])
        self.assertEqual(calibrated, probabilities)

    def test_strong_away_without_draw_evidence_blocks_review_rollback(self):
        context = self._outcome_context(
            probabilities={"home_win": 0.24, "draw": 0.25, "away_win": 0.51},
            top_key="away_win",
            strength_diff=-42,
            runtime_context={
                "top_prob": 0.51,
                "top_lead": 0.26,
                "handicap_depth_bucket": "level_medium",
                "strength_gap_bucket": "huge",
                "euro_support_bucket": "strong_support",
                "goal_pressure": "balanced",
                "current_market_review": {
                    "euro": {"direction": "away"},
                    "asian": {"direction": "home"},
                    "totals": {"direction": "over"},
                    "alignment": "euro_asian_divergence",
                },
            },
        )

        result = self.strategy.build_outcome_adjustment_plan(context, fallback=self._fallback)

        self.assertFalse(result.plan["review_flip_policy"])
        self.assertEqual(result.plan["outcome_policy_owner"], "bundesliga")
        self.assertTrue(result.diag["strong_away_rollback_gate"]["active"])
        self.assertFalse(result.diag["strong_away_rollback_gate"]["draw_exception"])

    def test_strong_away_level_ball_partial_divergence_can_recede_to_draw(self):
        probabilities = {"home_win": 0.289, "draw": 0.227, "away_win": 0.484}
        context = self._outcome_context(
            probabilities=probabilities,
            top_key="away_win",
            strength_diff=-21.43,
            runtime_context={
                "top_prob": 0.484,
                "top_lead": 0.195,
                "handicap_depth_bucket": "level_ball",
                "strength_gap_bucket": "huge",
                "euro_support_bucket": "strong_support",
                "goal_pressure": "balanced",
                "current_market_review": {
                    "euro": {"direction": "away"},
                    "asian": {"direction": "balanced"},
                    "totals": {"direction": "over"},
                    "alignment": "euro_asian_partial_divergence",
                },
            },
        )

        result = self.strategy.build_outcome_adjustment_plan(context, fallback=self._fallback)

        self.assertEqual(result.plan["review_flip_policy"], "draw_only")
        self.assertGreater(result.plan["draw_shift"], 0.12)
        self.assertIn(
            "review-league-bundesliga-strong-away-shallow-draw",
            result.diag["signals"],
        )

    def test_high_variance_score_cover_keeps_close_secondary_outcome(self):
        service = PredictionPostprocessService({})

        scores, diag = service.rerank_top_scores(
            [("2-1", 0.22), ("1-1", 0.21), ("1-0", 0.20), ("2-2", 0.19)],
            "主胜",
            league_code="bundesliga",
            ranked_probabilities=[("主胜", 0.42), ("平局", 0.32), ("客胜", 0.26)],
            home_lambda=1.8,
            away_lambda=1.3,
            over_under={"line": 3.0, "over": 0.52, "under": 0.48},
            strength_diff=4.0,
            confidence=0.42,
            current_odds={},
            review_learning={},
            return_diag=True,
            limit=3,
        )

        self.assertIn("score-bundesliga-high-variance-cover", diag["signals"])
        self.assertTrue(any(score in {"1-1", "2-2"} for score, _ in scores))

    @staticmethod
    def _outcome_context(*, probabilities, top_key, strength_diff, runtime_context):
        return OutcomeAdjustmentContext(
            league_code="bundesliga",
            probabilities=probabilities,
            top_key=top_key,
            strength_diff=strength_diff,
            current_odds={},
            asian_handicap={},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context=runtime_context,
            strategy_policy={},
        )


if __name__ == "__main__":
    unittest.main()
