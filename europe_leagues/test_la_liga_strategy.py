import unittest

from domain.league_strategies.la_liga.strategy import LaLigaStrategy
from domain.league_strategies.registry import LeagueStrategyRegistry
from domain.league_strategies.types import (
    InferencePolicyContext,
    InferencePolicyResult,
    OutcomeAdjustmentContext,
    OutcomeAdjustmentPlanResult,
    ScoreRerankContext,
    ScoreRerankResult,
)


class LaLigaStrategyTest(unittest.TestCase):
    def setUp(self):
        self.strategy = LaLigaStrategy()
        self.score_logic = self.strategy.score_logic

    def _context(
        self,
        *,
        league_code="la_liga",
        predicted_outcome_label="主胜",
        handicap_value=-0.5,
        ranked_probabilities=None,
        home_lambda=1.55,
        away_lambda=0.96,
        over_under=None,
        strength_diff=8,
        confidence=0.44,
    ):
        return ScoreRerankContext(
            league_code=league_code,
            predicted_outcome_label=predicted_outcome_label,
            ranked_probabilities=ranked_probabilities
            or [(predicted_outcome_label, confidence), ("平局", 0.31), ("客胜" if predicted_outcome_label == "主胜" else "主胜", 0.25)],
            home_lambda=home_lambda,
            away_lambda=away_lambda,
            over_under=over_under or {"line": 2.5, "over": 0.49, "under": 0.51},
            strength_diff=strength_diff,
            confidence=confidence,
            current_odds={
                "亚值": {"final": {"handicap_value": handicap_value}},
                "欧赔": {"final": {"home": 2.18, "draw": 3.28, "away": 3.44}},
            },
            review_learning={},
            match_intelligence={},
            upset_potential={},
            limit=3,
        )

    def test_registry_returns_la_liga_strategy(self):
        strategy = LeagueStrategyRegistry.get("la_liga")
        self.assertIsInstance(strategy, LaLigaStrategy)
        self.assertEqual(strategy.league_code, "la_liga")

    def test_status_marks_la_liga_schema_first_pass_kept(self):
        status = self.strategy.status()
        self.assertEqual(status.league_code, "la_liga")
        self.assertEqual(status.status, "stable")
        self.assertTrue(status.score_schema["enabled"])
        self.assertEqual(status.score_schema["state"], "kept_first_pass")
        self.assertIn("policy_overlay", status.score_schema["features"])
        self.assertIn("outcome_plan", status.score_schema["features"])
        self.assertIn("template_bias", status.score_schema["features"])
        self.assertIn("coverage_priority", status.score_schema["features"])

    def test_build_inference_policy_is_owned_by_la_liga(self):
        context = InferencePolicyContext(
            league_code="la_liga",
            analysis_context={},
            current_odds={},
            profile={},
            market_context={"handicap_depth_bucket": "level_ball"},
            base_recent_form_weight=0.18,
        )

        def fallback(_ctx):
            return InferencePolicyResult(policy={"xg_blend_weight": 0.3}, diag={"owner": "shared"})

        result = self.strategy.build_inference_policy(context, fallback=fallback)
        self.assertEqual(result.policy["xg_blend_weight"], 0.0)
        self.assertEqual(result.policy["outcome_policy_owner"], "la_liga")
        self.assertTrue(result.policy["outcome_stage_flip_permissions"]["review_outcome_adjustment"])
        self.assertEqual(result.policy["outcome_stage_flip_permissions"]["market_sentiment_adjustment"], "draw_only")
        self.assertTrue(result.policy["outcome_stage_flip_permissions"]["laliga_home_pump_trap_adjustment"])
        self.assertEqual(result.policy["laliga_home_pump_trap_flip_min_samples"], 3)
        self.assertEqual(result.policy["laliga_home_pump_trap_flip_min_miss_rate"], 0.45)
        self.assertEqual(result.policy["outcome_probability_temperature"], 0.80)
        self.assertEqual(result.diag["owner"], "strategy")

    def test_build_outcome_plan_owns_near_draw_lift(self):
        context = OutcomeAdjustmentContext(
            league_code="la_liga",
            probabilities={"home_win": 0.35, "draw": 0.33, "away_win": 0.32},
            top_key="home_win",
            strength_diff=1,
            current_odds={},
            asian_handicap={},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={
                "top_prob": 0.35,
                "top_lead": 0.02,
                "supports_upset": False,
                "handicap_depth_bucket": "level_shallow",
                "strength_gap_bucket": "balanced",
                "euro_support_bucket": "strong_support",
                "goal_pressure": "under",
                "ou_signal_names": [],
            },
            strategy_policy={},
        )

        def fallback(_ctx):
            return OutcomeAdjustmentPlanResult(
                plan={"draw_shift": 0.0, "away_shift": 0.0, "home_shift": 0.0},
                diag={"owner": "shared", "signals": []},
            )

        result = self.strategy.build_outcome_adjustment_plan(context, fallback=fallback)
        self.assertTrue(result.plan["la_liga_strategy_owned"])
        self.assertGreater(result.plan["draw_shift"], 0.02)
        self.assertIn("review-league-la-liga-near-draw-lift", result.diag["signals"])
        self.assertEqual(result.diag["owner"], "strategy")

    def test_build_outcome_plan_routes_false_draw_to_market_side(self):
        context = OutcomeAdjustmentContext(
            league_code="la_liga",
            probabilities={"home_win": 0.32, "draw": 0.38, "away_win": 0.30},
            top_key="draw",
            strength_diff=0,
            current_odds={},
            asian_handicap={},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={
                "top_prob": 0.38,
                "top_lead": 0.06,
                "supports_upset": False,
                "handicap_depth_bucket": "level_ball",
                "strength_gap_bucket": "balanced",
                "euro_support_bucket": "draw_guarded",
                "goal_pressure": "balanced",
                "ou_signal_names": [],
                "home_price": 2.50,
                "draw_price": 3.20,
                "away_price": 2.80,
            },
            strategy_policy={},
        )

        def fallback(_ctx):
            return OutcomeAdjustmentPlanResult(
                plan={"draw_shift": 0.0, "away_shift": 0.0, "home_shift": 0.0},
                diag={"owner": "shared", "signals": []},
            )

        result = self.strategy.build_outcome_adjustment_plan(context, fallback=fallback)
        self.assertEqual(result.plan["draw_to_side_target"], "home_win")
        self.assertEqual(result.plan["draw_to_side_relief_shift"], 0.024)

    def test_rerank_scores_passes_through_fallback_when_context_not_laliga(self):
        context = self._context(league_code="serie_a")

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("0-1", 0.40), ("0-2", 0.35), ("1-2", 0.25)],
                diag={"coverage_expansion_candidate": "0-2"},
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)
        self.assertEqual(result.top_scores[0][0], "0-1")
        self.assertIn("league_strategy", result.diag)

    def test_resolve_template_bias_cfg_uses_bucket_and_outcome(self):
        context = self._context(predicted_outcome_label="主胜", handicap_value=-0.5)
        template_bias = self.strategy.config_loader.load_template_bias()
        cfg = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context,
        )
        self.assertIn("template_factors", cfg)
        self.assertIn("preferred_scores", cfg)
        self.assertIn("deprioritized_scores", cfg)
        self.assertIn("1-0", cfg["preferred_scores"])

    def test_apply_template_bias_overlay_half_ball_home(self):
        context = self._context(predicted_outcome_label="主胜", handicap_value=-0.5)
        template_bias = self.strategy.config_loader.load_template_bias()
        cfg = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context,
        )
        top_scores = [
            ("1-1", 0.24),
            ("0-0", 0.22),
            ("1-0", 0.20),
            ("2-0", 0.18),
            ("2-1", 0.15),
            ("0-1", 0.12),
        ]
        adjusted, diag = self.score_logic.apply_template_bias_overlay(
            top_scores=top_scores,
            template_bias_cfg=cfg,
            context=context,
        )
        names = [score for score, _ in adjusted]
        self.assertTrue(diag["applied"])
        self.assertIn("score-template-bias:la_liga:0.5:主胜", diag["signals"])
        self.assertLess(names.index("1-0"), names.index("1-1"))
        self.assertLess(names.index("2-0"), names.index("0-0"))

    def test_apply_coverage_priority_for_half_ball_home(self):
        context = self._context(predicted_outcome_label="主胜", handicap_value=-0.5)
        template_bias = self.strategy.config_loader.load_template_bias()
        cfg = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context,
        )
        top_scores = [
            ("1-1", 0.24),
            ("0-0", 0.22),
            ("1-0", 0.20),
            ("2-0", 0.18),
            ("2-1", 0.15),
            ("0-1", 0.12),
        ]
        adjusted, diag = self.score_logic.apply_coverage_priority(
            top_scores=top_scores,
            template_bias_cfg=cfg,
            context=context,
        )
        names = [score for score, _ in adjusted]
        self.assertTrue(diag["applied"])
        self.assertIn("score-template-bias-coverage-priority", diag["signals"])
        self.assertEqual(names[0], "1-0")
        self.assertNotIn("0-0", names[:2])

    def test_rerank_scores_surfaces_laliga_strategy_diag(self):
        context = self._context(predicted_outcome_label="主胜", handicap_value=-0.5)

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("1-1", 0.24), ("0-0", 0.22), ("1-0", 0.20), ("2-0", 0.18), ("2-1", 0.15)],
                diag={"signals": []},
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)
        self.assertIn("league_strategy", result.diag)
        self.assertIn("la_liga_strategy", result.diag)
        self.assertTrue(result.diag["la_liga_strategy"]["template_bias_applied"])
        self.assertTrue(result.diag["la_liga_strategy"]["coverage_priority_applied"])


if __name__ == "__main__":
    unittest.main()
