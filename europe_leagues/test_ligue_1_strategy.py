import unittest

from domain.league_strategies.ligue_1.strategy import Ligue1Strategy
from domain.league_strategies.registry import LeagueStrategyRegistry
from domain.league_strategies.types import (
    InferencePolicyContext,
    InferencePolicyResult,
    ScoreRerankContext,
    ScoreRerankResult,
)


class Ligue1StrategyTest(unittest.TestCase):
    def setUp(self):
        self.strategy = Ligue1Strategy()
        self.score_logic = self.strategy.score_logic

    def _context(
        self,
        *,
        league_code="ligue_1",
        predicted_outcome_label="主胜",
        handicap_value=-1.0,
        ranked_probabilities=None,
        home_lambda=1.42,
        away_lambda=0.76,
        over_under=None,
        strength_diff=10,
        confidence=0.48,
    ):
        return ScoreRerankContext(
            league_code=league_code,
            predicted_outcome_label=predicted_outcome_label,
            ranked_probabilities=ranked_probabilities
            or [(predicted_outcome_label, confidence), ("平局", 0.29), ("客胜", 0.23)],
            home_lambda=home_lambda,
            away_lambda=away_lambda,
            over_under=over_under or {"line": 2.25, "over": 0.44, "under": 0.56},
            strength_diff=strength_diff,
            confidence=confidence,
            current_odds={
                "亚值": {"final": {"handicap_value": handicap_value}},
                "欧赔": {"final": {"home": 1.92, "draw": 3.25, "away": 4.3}},
            },
            review_learning={},
            match_intelligence={},
            upset_potential={},
            limit=3,
        )

    def test_registry_returns_ligue1_strategy(self):
        strategy = LeagueStrategyRegistry.get("ligue_1")
        self.assertIsInstance(strategy, Ligue1Strategy)
        self.assertEqual(strategy.league_code, "ligue_1")

    def test_status_marks_ligue1_schema_paused(self):
        status = self.strategy.status()
        self.assertEqual(status.league_code, "ligue_1")
        self.assertEqual(status.status, "active")
        self.assertTrue(status.score_schema["enabled"])
        self.assertEqual(status.score_schema["state"], "guarded")
        self.assertIn("draw_follow_policy", status.score_schema["features"])
        self.assertIn("template_bias", status.score_schema["features"])
        self.assertIn("coverage_priority", status.score_schema["features"])

    def test_build_inference_policy_applies_ligue1_overlay(self):
        context = self._context()

        def fallback(ctx):
            return InferencePolicyResult(
                policy={
                    "handicap_depth_bucket": "level_shallow",
                    "recent_form_weight": 0.12,
                    "xg_blend_weight": 0.18,
                    "draw_promote_prob_min": 0.99,
                },
                diag={},
            )

        result = self.strategy.build_inference_policy(
            InferencePolicyContext(
                league_code="ligue_1",
                analysis_context={},
                current_odds=context.current_odds,
                profile={"strategy_family": "ligue_1"},
                market_context={},
                base_recent_form_weight=0.12,
            ),
            fallback=fallback,
        )
        self.assertEqual(result.policy["ablation_mode"], "ligue1_transition_draw_follow_v2")
        self.assertTrue(result.policy["ligue1_draw_follow_enabled"])
        self.assertEqual(result.policy["experience_gate_blend"], 0.34)
        self.assertEqual(result.policy["outcome_probability_temperature"], 0.80)
        self.assertTrue(result.policy["ligue1_review_cross_side_guard_enabled"])
        self.assertTrue(result.policy["ligue1_final_away_draw_retention_enabled"])
        self.assertEqual(result.policy["ligue1_final_away_draw_retention_gap_max"], 0.002)
        self.assertTrue(result.policy["ligue1_home_reversal_guard_enabled"])
        self.assertEqual(result.policy["ligue1_home_reversal_flip_min_samples"], 3)
        self.assertEqual(result.policy["ligue1_home_reversal_flip_min_miss_rate"], 0.45)
        self.assertTrue(result.policy["ligue1_strong_draw_guard_enabled"])
        self.assertEqual(result.policy["ligue1_strong_draw_high_prob_min"], 0.35)

    def test_rerank_scores_passes_through_fallback_when_context_not_ligue1(self):
        context = self._context(league_code="la_liga")

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("1-0", 0.40), ("2-0", 0.35), ("2-1", 0.25)],
                diag={"coverage_expansion_candidate": "2-0"},
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)
        self.assertEqual(result.top_scores[0][0], "1-0")
        self.assertIn("league_strategy", result.diag)

    def test_resolve_template_bias_cfg_uses_bucket_and_outcome(self):
        context = self._context(predicted_outcome_label="主胜", handicap_value=-1.0)
        template_bias = self.strategy.config_loader.load_template_bias()
        cfg = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context,
        )
        self.assertIn("template_factors", cfg)
        self.assertIn("preferred_scores", cfg)
        self.assertIn("deprioritized_scores", cfg)
        self.assertIn("1-0", cfg["preferred_scores"])

    def test_apply_template_bias_overlay_for_home_bucket(self):
        context = self._context(predicted_outcome_label="主胜", handicap_value=-1.0)
        template_bias = self.strategy.config_loader.load_template_bias()
        cfg = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context,
        )
        top_scores = [
            ("1-1", 0.25),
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
        self.assertIn("score-template-bias:ligue_1:1:主胜", diag["signals"])
        self.assertLess(names.index("1-0"), names.index("1-1"))
        self.assertLess(names.index("2-0"), names.index("0-0"))

    def test_apply_coverage_priority_for_home_bucket(self):
        context = self._context(predicted_outcome_label="主胜", handicap_value=-1.0)
        template_bias = self.strategy.config_loader.load_template_bias()
        cfg = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context,
        )
        top_scores = [
            ("1-1", 0.25),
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
        self.assertNotIn("1-1", names[:2])

    def test_rerank_scores_surfaces_ligue1_strategy_diag(self):
        context = self._context(predicted_outcome_label="主胜", handicap_value=-1.0)

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("1-1", 0.25), ("0-0", 0.22), ("1-0", 0.20), ("2-0", 0.18), ("2-1", 0.15)],
                diag={"signals": []},
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)
        self.assertIn("league_strategy", result.diag)
        self.assertIn("ligue_1_strategy", result.diag)
        self.assertTrue(result.diag["ligue_1_strategy"]["template_bias_applied"])
        self.assertTrue(result.diag["ligue_1_strategy"]["coverage_priority_applied"])


if __name__ == "__main__":
    unittest.main()
