import unittest

from domain.inference import InferencePipelineService
from domain.league_strategies.premier_league.strategy import PremierLeagueStrategy
from domain.league_strategies.registry import LeagueStrategyRegistry
from domain.league_strategies.serie_a.strategy import SerieAStrategy
from domain.league_strategies.types import (
    InferencePolicyContext,
    InferencePolicyResult,
    OutcomeAdjustmentContext,
    OutcomeAdjustmentPlanResult,
    RetryReviewContext,
    RetryReviewResult,
    ScorePreserveContext,
    ScorePreserveResult,
    ScoreRerankContext,
    ScoreRerankResult,
)


class PremierLeagueStrategyTest(unittest.TestCase):
    def setUp(self):
        self.strategy = PremierLeagueStrategy()

    def test_registry_returns_premier_league_strategy(self):
        strategy = LeagueStrategyRegistry.get("premier_league")
        self.assertIsInstance(strategy, PremierLeagueStrategy)
        self.assertEqual(strategy.league_code, "premier_league")

    def test_inference_policy_blocks_cross_side_flips_and_legacy_draw_promote(self):
        context = InferencePolicyContext(
            league_code="premier_league",
            analysis_context={},
            current_odds=None,
            profile={},
            market_context={"handicap_depth_bucket": "level_shallow"},
            base_recent_form_weight=0.3,
        )

        def fallback(ctx):
            return InferencePolicyResult(
                policy={"handicap_depth_bucket": "level_shallow"},
                diag={},
            )

        result = self.strategy.build_inference_policy(context, fallback=fallback)

        self.assertEqual(result.policy["outcome_policy_owner"], "premier_league")
        self.assertFalse(result.policy["draw_promote_enabled"])
        self.assertEqual(
            result.policy["outcome_stage_flip_permissions"]["live_outcome_adjustment"],
            "draw_only",
        )
        self.assertTrue(
            result.policy["outcome_stage_flip_permissions"]["final_direction_arbitration"]
        )

    def test_review_flip_requires_independent_signal_for_level_ball_home(self):
        context = OutcomeAdjustmentContext(
            league_code="premier_league",
            probabilities={"home_win": 0.371, "draw": 0.298, "away_win": 0.331},
            top_key="home_win",
            strength_diff=-3.15,
            current_odds={},
            asian_handicap={"final": {"handicap_value": 0.0}},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={
                "top_prob": 0.371,
                "top_lead": 0.04,
                "supports_upset": False,
                "handicap_depth_bucket": "level_ball",
                "premier_home_draw_relief": {},
            },
            strategy_policy={},
        )

        result = self.strategy.build_outcome_adjustment_plan(
            context,
            fallback=lambda ctx: OutcomeAdjustmentPlanResult(
                plan={"draw_shift": 0.08, "away_shift": 0.0, "home_shift": 0.0},
                diag={"signals": ["review-fragile-home-favorite-correction"]},
            ),
        )

        self.assertFalse(result.plan["review_flip_policy"])
        self.assertEqual(result.plan["outcome_policy_owner"], "premier_league")

    def test_review_flip_protects_clear_away_strength_edge(self):
        context = OutcomeAdjustmentContext(
            league_code="premier_league",
            probabilities={"home_win": 0.369, "draw": 0.251, "away_win": 0.380},
            top_key="away_win",
            strength_diff=-22.1,
            current_odds={},
            asian_handicap={"final": {"handicap_value": -0.25}},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={
                "top_prob": 0.380,
                "top_lead": 0.011,
                "supports_upset": False,
                "handicap_depth_bucket": "level_shallow",
                "premier_home_draw_relief": {},
            },
            strategy_policy={},
        )

        result = self.strategy.build_outcome_adjustment_plan(
            context,
            fallback=lambda ctx: OutcomeAdjustmentPlanResult(
                plan={"draw_shift": 0.08, "away_shift": 0.0, "home_shift": 0.0},
                diag={"signals": ["tie-bias-detector-force-draw"]},
            ),
        )

        self.assertFalse(result.plan["review_flip_policy"])

    def test_build_outcome_adjustment_plan_applies_home_draw_relief(self):
        context = OutcomeAdjustmentContext(
            league_code="premier_league",
            probabilities={"home_win": 0.3744446917, "draw": 0.3328760689, "away_win": 0.2926792393},
            top_key="home_win",
            strength_diff=7,
            current_odds={"欧赔": {"final": {"home": 2.58, "draw": 3.38, "away": 2.74}}},
            asian_handicap={"final": {"handicap_value": -0.25}},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={
                "top_prob": 0.3744446917,
                "top_lead": 0.0415686228,
                "supports_upset": False,
                "pressure_side": "",
                "favored_side": "",
                "risk_score": 0.0,
                "motivation_min_score": 8.0,
                "handicap_depth_bucket": "level_shallow",
                "euro_support_bucket": "fragile_support",
                "scenario_name": "balanced_draw_guard",
                "premier_home_draw_relief": {
                    "enabled": True,
                    "draw_shift": 0.03,
                    "balanced_away_floor": 0.026,
                    "allowed_buckets": ["level_ball", "level_shallow", "level_medium", "unknown"],
                    "home_prob_max": 0.38,
                    "draw_prob_min": 0.33,
                    "away_prob_min": 0.25,
                    "max_draw_ratio_vs_away": 1.0,
                },
            },
            strategy_policy={},
            call_reason="primary",
        )

        def fallback(ctx):
            return OutcomeAdjustmentPlanResult(plan={"draw_shift": 0.012, "away_shift": 0.022, "home_shift": 0.0}, diag={"signals": []})

        result = self.strategy.build_outcome_adjustment_plan(context, fallback=fallback)
        self.assertGreaterEqual(result.plan["draw_shift"], 0.022)
        self.assertGreaterEqual(result.plan["away_shift"], 0.022)
        self.assertIn("review-league-premier-home-draw-relief", result.diag["signals"])

    def test_build_outcome_adjustment_plan_enables_follow_through_after_away_support(self):
        context = OutcomeAdjustmentContext(
            league_code="premier_league",
            probabilities={"home_win": 0.397, "draw": 0.327, "away_win": 0.276},
            top_key="home_win",
            strength_diff=2,
            current_odds={"欧赔": {"final": {"home": 2.58, "draw": 3.16, "away": 2.94}}},
            asian_handicap={"final": {"handicap_value": 0.0}},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={
                "top_prob": 0.397,
                "top_lead": 0.07,
                "supports_upset": True,
                "pressure_side": "home",
                "favored_side": "away",
                "risk_score": 13.4,
                "motivation_min_score": 8.0,
                "handicap_depth_bucket": "level_ball",
                "euro_support_bucket": "unknown",
                "scenario_name": "balanced_draw_guard",
                "premier_home_draw_relief": {
                    "enabled": True,
                    "draw_shift": 0.03,
                    "strong_away_shift": 0.026,
                    "balanced_away_floor": 0.022,
                    "allowed_buckets": ["level_ball", "level_shallow", "level_medium", "unknown"],
                    "home_prob_max": 0.41,
                    "draw_prob_min": 0.33,
                    "away_prob_min": 0.25,
                    "max_draw_ratio_vs_away": 1.0,
                    "follow_through": {
                        "enabled": True,
                        "draw_away_gap_max": 0.04,
                        "max_trim": 0.02,
                        "target_margin": 0.001,
                    },
                },
            },
            strategy_policy={},
            call_reason="primary",
        )

        def fallback(ctx):
            return OutcomeAdjustmentPlanResult(plan={"draw_shift": 0.0, "away_shift": 0.0, "home_shift": 0.0}, diag={"signals": []})

        result = self.strategy.build_outcome_adjustment_plan(context, fallback=fallback)
        self.assertTrue(result.plan["follow_through_active"])
        self.assertEqual(result.plan["follow_through_draw_away_gap_max"], 0.04)
        self.assertEqual(result.plan["follow_through_max_trim"], 0.02)
        self.assertEqual(result.plan["follow_through_target_margin"], 0.001)
        self.assertIn("review-league-premier-away-upset-support", result.diag["signals"])

    def test_build_outcome_adjustment_plan_sets_skip_tie_force_for_level_ball_conflict(self):
        context = OutcomeAdjustmentContext(
            league_code="premier_league",
            probabilities={"home_win": 0.392, "draw": 0.333, "away_win": 0.275},
            top_key="home_win",
            strength_diff=0,
            current_odds={"欧赔": {"final": {"home": 2.54, "draw": 3.42, "away": 2.82}}},
            asian_handicap={"final": {"handicap_value": 0.0}},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={
                "top_prob": 0.392,
                "top_lead": 0.059,
                "supports_upset": True,
                "pressure_side": "home",
                "favored_side": "away",
                "risk_score": 15.68,
                "motivation_min_score": 8.0,
                "handicap_depth_bucket": "level_ball",
                "euro_support_bucket": "unknown",
                "scenario_name": "balanced_draw_guard",
                "premier_home_draw_relief": {
                    "enabled": True,
                    "draw_shift": 0.03,
                    "strong_away_shift": 0.026,
                    "allowed_buckets": ["level_ball", "level_shallow", "level_medium", "unknown"],
                    "home_prob_max": 0.41,
                    "draw_prob_min": 0.29,
                    "away_prob_min": 0.25,
                    "max_draw_ratio_vs_away": 1.0,
                },
            },
            strategy_policy={},
            call_reason="primary",
        )

        def fallback(ctx):
            return OutcomeAdjustmentPlanResult(
                plan={"draw_shift": 0.0, "away_shift": 0.0, "home_shift": 0.0},
                diag={"signals": ["review-fragile-home-favorite-correction", "review-motivation-risk-correction"]},
            )

        result = self.strategy.build_outcome_adjustment_plan(context, fallback=fallback)
        self.assertTrue(result.plan["suppress_tie_force"])
        self.assertIn("review-league-premier-home-draw-relief", result.diag["signals"])

    def test_resolve_retry_review_marks_strong_away_motivation_case_eligible(self):
        context = RetryReviewContext(
            league_code="premier_league",
            final_probabilities={"home_win": 0.4325, "draw": 0.3166, "away_win": 0.2508},
            review_outcome_signals=[],
            motivation_risk={
                "available": True,
                "supports_upset": True,
                "pressure_side": "home",
                "favored_side": "away",
                "score": 14.22,
            },
            preliminary_upset_potential={
                "available": True,
                "motivation_risk": {"available": True, "supports_upset": True, "pressure_side": "home", "favored_side": "away", "score": 14.22},
                "handicap_strength_mismatch": {"mismatch_detected": False},
            },
            top_label="主胜",
            top_lead=0.1159,
            home_prob=0.4325,
            draw_prob=0.3166,
            away_prob=0.2508,
        )

        def fallback(ctx):
            return RetryReviewResult(eligible=False, retry_upset_signal=None, diag={})

        result = self.strategy.resolve_retry_review(context, fallback=fallback)
        self.assertTrue(result.eligible)
        self.assertTrue(result.diag["strong_away_motivation"])
        self.assertFalse(result.diag["has_premier_away_support"])

    def test_resolve_preserve_scores_keeps_top3_for_home_ceiling_retention(self):
        context = ScorePreserveContext(
            league_code="premier_league",
            main_prediction="主胜",
            top_scores=[("2-1", 0.30), ("3-1", 0.26), ("1-0", 0.21)],
            review_score_diag={
                "signals": ["score-premier-home-ceiling-retention"],
            },
            score_probs={},
        )

        def fallback(ctx):
            return ScorePreserveResult()

        result = self.strategy.resolve_preserve_scores(context, fallback=fallback)
        self.assertEqual(result.preserve_top_n, 3)
        self.assertTrue(result.lock_preserved_order)
        self.assertEqual(result.preserve_scores, ["2-1", "3-1", "1-0"])
        self.assertEqual(result.diag["premier_league_strategy"]["preserve_case"], "home_ceiling_retention")

    def test_resolve_preserve_scores_keeps_top2_for_home_open_coverage(self):
        context = ScorePreserveContext(
            league_code="premier_league",
            main_prediction="主胜",
            top_scores=[("2-1", 0.31), ("3-0", 0.24), ("1-0", 0.20)],
            review_score_diag={
                "signals": ["score-home-open-coverage-priority"],
            },
            score_probs={},
        )

        def fallback(ctx):
            return ScorePreserveResult()

        result = self.strategy.resolve_preserve_scores(context, fallback=fallback)
        self.assertEqual(result.preserve_top_n, 2)
        self.assertTrue(result.lock_preserved_order)
        self.assertEqual(result.preserve_scores, ["2-1", "3-0"])
        self.assertEqual(result.diag["premier_league_strategy"]["preserve_case"], "home_open_coverage")

    def test_resolve_preserve_scores_keeps_top2_for_draw_zero_zero_retention(self):
        context = ScorePreserveContext(
            league_code="premier_league",
            main_prediction="平局",
            top_scores=[("1-1", 0.28), ("0-0", 0.22), ("2-1", 0.17)],
            review_score_diag={
                "signals": ["score-premier-draw-zero-zero-retention"],
            },
            score_probs={},
        )

        def fallback(ctx):
            return ScorePreserveResult()

        result = self.strategy.resolve_preserve_scores(context, fallback=fallback)
        self.assertEqual(result.preserve_top_n, 2)
        self.assertTrue(result.lock_preserved_order)
        self.assertEqual(result.preserve_scores, ["1-1", "0-0"])
        self.assertEqual(result.diag["premier_league_strategy"]["preserve_case"], "draw_zero_zero_retention")

    def test_resolve_preserve_scores_falls_back_for_other_league(self):
        context = ScorePreserveContext(
            league_code="la_liga",
            main_prediction="主胜",
            top_scores=[("1-0", 0.4), ("2-0", 0.3)],
            review_score_diag={"signals": ["score-premier-home-ceiling-retention"]},
            score_probs={},
        )

        def fallback(ctx):
            return ScorePreserveResult(preserve_top_n=1, lock_preserved_order=False, preserve_scores=["1-0"])

        result = self.strategy.resolve_preserve_scores(context, fallback=fallback)
        self.assertEqual(result.preserve_top_n, 1)
        self.assertFalse(result.lock_preserved_order)
        self.assertEqual(result.preserve_scores, ["1-0"])

    def test_rerank_scores_applies_home_ceiling_retention(self):
        context = ScoreRerankContext(
            league_code="premier_league",
            predicted_outcome_label="主胜",
            ranked_probabilities=[("主胜", 0.4008), ("平局", 0.3346), ("客胜", 0.2646)],
            home_lambda=1.3149,
            away_lambda=1.1879,
            over_under={
                "over": 0.4628,
                "under": 0.5372,
                "line": 2.5,
            },
            strength_diff=0,
            confidence=0.4008,
            current_odds={},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={},
            limit=3,
        )

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("1-0", 0.26), ("2-1", 0.23), ("2-0", 0.20)],
                diag={
                    "signals": ["score-market-low-tempo-guard", "score-review-conservative-correction"],
                    "open_match": False,
                    "double_pick": False,
                    "low_tempo_guard": True,
                    "secondary_gap": 0.0662,
                    "line": 2.5,
                    "over_prob": 0.4628,
                    "under_prob": 0.5372,
                    "market_initial_line": 3.25,
                    "market_final_line": 2.5,
                    "league_ou_learning": {
                        "recent_avg_goals": 2.95,
                        "over25_rate": 0.65,
                        "over35_rate": 0.35,
                        "btts_rate": 0.6,
                    },
                    "ranked_adjusted": [("3-2", 0.09), ("3-1", 0.16), ("4-2", 0.04)],
                },
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)
        self.assertEqual([score for score, _ in result.top_scores], ["2-1", "4-2", "1-0"])
        self.assertIn("score-premier-home-ceiling-retention", result.diag["signals"])
        self.assertTrue(result.diag["premier_league_strategy"]["home_ceiling_retention_applied"])

    def test_rerank_scores_applies_home_open_coverage_priority(self):
        context = ScoreRerankContext(
            league_code="premier_league",
            predicted_outcome_label="主胜",
            ranked_probabilities=[("主胜", 0.39), ("平局", 0.34), ("客胜", 0.27)],
            home_lambda=1.92,
            away_lambda=1.08,
            over_under={"over": 0.58, "under": 0.42, "line": 3.0},
            strength_diff=0,
            confidence=0.39,
            current_odds={},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={},
            limit=3,
        )

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("2-1", 0.31), ("1-1", 0.26), ("1-0", 0.21)],
                diag={
                    "signals": [],
                    "open_match": True,
                    "double_pick": True,
                    "low_tempo_guard": False,
                    "secondary_gap": 0.05,
                    "coverage_profile": {
                        "all_low_templates": True,
                        "same_total_layer": True,
                    },
                    "coverage_expansion_candidate": "3-1",
                    "handicap_depth_bucket": "level_medium",
                    "line": 3.0,
                    "over_prob": 0.58,
                    "under_prob": 0.42,
                    "motivation_risk": {"supports_upset": False},
                    "ranked_adjusted": [("3-1", 0.16), ("3-0", 0.12)],
                },
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)
        self.assertEqual([score for score, _ in result.top_scores], ["2-1", "3-1", "1-0"])
        self.assertIn("score-home-open-coverage-priority", result.diag["signals"])

    def test_rerank_scores_applies_home_open_clean_sheet_preference(self):
        context = ScoreRerankContext(
            league_code="premier_league",
            predicted_outcome_label="主胜",
            ranked_probabilities=[("主胜", 0.39), ("平局", 0.34), ("客胜", 0.27)],
            home_lambda=2.05,
            away_lambda=0.92,
            over_under={"over": 0.44, "under": 0.56, "line": 3.25},
            strength_diff=0,
            confidence=0.39,
            current_odds={},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={},
            limit=3,
        )

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("2-1", 0.31), ("1-1", 0.26), ("2-0", 0.21)],
                diag={
                    "signals": [],
                    "open_match": True,
                    "double_pick": True,
                    "low_tempo_guard": False,
                    "secondary_gap": 0.05,
                    "coverage_profile": {
                        "all_low_templates": True,
                        "same_total_layer": True,
                    },
                    "coverage_expansion_candidate": "3-1",
                    "handicap_depth_bucket": "level_very_deep",
                    "line": 3.25,
                    "over_prob": 0.44,
                    "under_prob": 0.56,
                    "motivation_risk": {"supports_upset": False},
                    "ranked_adjusted": [("3-1", 0.16), ("3-0", 0.14)],
                },
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)
        self.assertEqual([score for score, _ in result.top_scores], ["2-1", "3-0", "2-0"])
        self.assertIn("score-home-open-clean-sheet-preference", result.diag["signals"])
        self.assertIn("score-home-open-coverage-priority", result.diag["signals"])

    def test_rerank_scores_applies_draw_zero_zero_retention(self):
        context = ScoreRerankContext(
            league_code="premier_league",
            predicted_outcome_label="平局",
            ranked_probabilities=[("平局", 0.3523), ("主胜", 0.3406), ("客胜", 0.3071)],
            home_lambda=1.52,
            away_lambda=1.43,
            over_under={"over": 0.27735, "under": 0.72265, "line": 3.0},
            strength_diff=0,
            confidence=0.3523,
            current_odds={},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={},
            limit=3,
        )

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("1-0", 0.18), ("1-1", 0.16), ("2-1", 0.13)],
                diag={
                    "signals": [],
                    "open_match": True,
                    "double_pick": True,
                    "secondary_label": "主胜",
                    "line": 3.0,
                    "over_prob": 0.27735,
                    "under_prob": 0.72265,
                    "motivation_risk": {"supports_upset": True, "pressure_side": "home"},
                    "ranked_adjusted": [("0-0", 0.15)],
                },
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)
        self.assertEqual([score for score, _ in result.top_scores][:2], ["1-1", "0-0"])
        self.assertIn("score-premier-draw-zero-zero-retention", result.diag["signals"])
        self.assertTrue(result.diag["premier_league_strategy"]["draw_zero_zero_retention_applied"])

    def test_rerank_scores_falls_back_for_other_league(self):
        context = ScoreRerankContext(
            league_code="la_liga",
            predicted_outcome_label="主胜",
            ranked_probabilities=[("主胜", 0.45), ("平局", 0.30), ("客胜", 0.25)],
            home_lambda=1.2,
            away_lambda=0.8,
            over_under=None,
            strength_diff=5,
            confidence=0.45,
            current_odds={},
            review_learning={},
            match_intelligence={},
            upset_potential={},
            runtime_context={},
            limit=3,
        )

        def fallback(ctx):
            return ScoreRerankResult(top_scores=[("1-0", 0.4), ("2-0", 0.35), ("2-1", 0.25)], diag={"signals": []})

        result = self.strategy.rerank_scores(context, fallback=fallback)
        self.assertEqual([score for score, _ in result.top_scores], ["1-0", "2-0", "2-1"])
        self.assertIn("league_strategy", result.diag)
        self.assertNotIn("score-premier-home-ceiling-retention", result.diag.get("signals", []))


class SerieAStrategyTest(unittest.TestCase):
    def setUp(self):
        self.strategy = SerieAStrategy()
        self.score_logic = self.strategy.score_logic

    def _context(
        self,
        *,
        league_code="serie_a",
        predicted_outcome_label="客胜",
        handicap_value=-1.0,
        ranked_probabilities=None,
        home_lambda=0.88,
        away_lambda=1.26,
        over_under=None,
        strength_diff=-12,
        confidence=0.46,
    ):
        return ScoreRerankContext(
            league_code=league_code,
            predicted_outcome_label=predicted_outcome_label,
            ranked_probabilities=ranked_probabilities
            or [("客胜", 0.46), ("平局", 0.31), ("主胜", 0.23)],
            home_lambda=home_lambda,
            away_lambda=away_lambda,
            over_under=over_under or {"line": 2.25, "over": 0.43, "under": 0.57},
            strength_diff=strength_diff,
            confidence=confidence,
            current_odds={
                "亚值": {"final": {"handicap_value": handicap_value}},
                "欧赔": {"final": {"home": 3.1, "draw": 3.05, "away": 2.18}},
            },
            review_learning={},
            match_intelligence={},
            upset_potential={},
            limit=3,
        )

    def test_registry_returns_serie_a_strategy(self):
        strategy = LeagueStrategyRegistry.get("serie_a")
        self.assertIsInstance(strategy, SerieAStrategy)
        self.assertEqual(strategy.league_code, "serie_a")

    def test_build_inference_policy_applies_probability_calibration(self):
        context = InferencePolicyContext(
            league_code="serie_a",
            analysis_context={},
            current_odds={},
            profile={},
            market_context={"handicap_depth_bucket": "level_shallow"},
            base_recent_form_weight=0.3,
        )

        result = self.strategy.build_inference_policy(
            context,
            fallback=lambda _ctx: InferencePolicyResult(
                policy={"handicap_depth_bucket": "level_shallow"},
                diag={},
            ),
        )

        self.assertEqual(result.policy["outcome_probability_temperature"], 0.80)

    def test_status_marks_serie_a_schema_kept(self):
        status = self.strategy.status()
        self.assertEqual(status.league_code, "serie_a")
        self.assertEqual(status.status, "stable")
        self.assertTrue(status.score_schema["enabled"])
        self.assertEqual(status.score_schema["state"], "kept")
        self.assertIn("template_bias", status.score_schema["features"])
        self.assertIn("coverage_priority", status.score_schema["features"])
        self.assertIn("tail_rescue", status.score_schema["features"])

    def test_rerank_scores_passes_through_fallback_when_context_not_serie_a(self):
        context = self._context(league_code="la_liga")

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("1-0", 0.40), ("2-0", 0.35), ("2-1", 0.25)],
                diag={"coverage_expansion_candidate": "2-0"},
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)
        self.assertEqual(result.top_scores[0][0], "1-0")
        self.assertIn("league_strategy", result.diag)

    def test_rerank_scores_preserves_existing_legacy_diag_keys(self):
        context = self._context()

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("0-1", 0.40), ("0-2", 0.35), ("1-2", 0.25)],
                diag={
                    "coverage_expansion_candidate": "0-2",
                    "signals": ["score-review-coverage-expansion"],
                    "allowed_outcomes": ["客胜", "平局"],
                },
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)
        self.assertEqual(result.diag["coverage_expansion_candidate"], "0-2")
        self.assertIn("score-review-coverage-expansion", result.diag["signals"])
        self.assertEqual(result.diag["allowed_outcomes"], ["客胜", "平局"])
        self.assertIn("league_strategy", result.diag)
        self.assertIn("serie_a_strategy", result.diag)

    def test_resolve_template_bias_cfg_uses_bucket_and_outcome(self):
        context = self._context(predicted_outcome_label="客胜", handicap_value=-1.0)
        template_bias = self.strategy.config_loader.load_template_bias()

        cfg = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context,
        )

        self.assertIn("template_factors", cfg)
        self.assertIn("preferred_scores", cfg)
        self.assertIn("deprioritized_scores", cfg)
        self.assertIn("0-2", cfg["preferred_scores"])

    def test_apply_template_bias_overlay_downweights_draw_templates(self):
        context = self._context()
        template_bias = self.strategy.config_loader.load_template_bias()
        cfg = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context,
        )

        top_scores = [
            ("1-1", 0.24),
            ("0-0", 0.22),
            ("0-1", 0.21),
            ("0-2", 0.18),
            ("1-2", 0.16),
            ("2-1", 0.14),
        ]

        adjusted, diag = self.score_logic.apply_template_bias_overlay(
            top_scores=top_scores,
            template_bias_cfg=cfg,
            context=context,
        )

        names = [score for score, _ in adjusted]
        self.assertTrue(diag["applied"])
        self.assertIn("score-template-bias:serie_a:1:客胜", diag["signals"])
        self.assertLess(names.index("0-2"), names.index("1-1"))
        self.assertLess(names.index("1-2"), names.index("0-0"))

    def test_apply_template_bias_overlay_uses_bucket_specific_cfg(self):
        context_1 = self._context(predicted_outcome_label="客胜", handicap_value=-1.0)
        context_125 = self._context(predicted_outcome_label="客胜", handicap_value=-1.25)
        template_bias = self.strategy.config_loader.load_template_bias()

        cfg_1 = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context_1,
        )
        cfg_125 = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context_125,
        )

        self.assertNotEqual(cfg_1, cfg_125)
        self.assertEqual(cfg_1["template_factors"]["0-2"], 1.2)
        self.assertEqual(cfg_1["template_factors"]["1-2"], 1.12)
        self.assertEqual(cfg_125["template_factors"]["0-2"], 1.24)

    def test_apply_coverage_priority_prefers_configured_tail_scores(self):
        context = self._context()
        template_bias = self.strategy.config_loader.load_template_bias()
        cfg = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context,
        )

        top_scores = [
            ("0-1", 0.40),
            ("1-1", 0.35),
            ("0-2", 0.20),
            ("1-2", 0.18),
            ("0-0", 0.16),
        ]

        adjusted, diag = self.score_logic.apply_coverage_priority(
            top_scores=top_scores,
            template_bias_cfg=cfg,
            context=context,
        )

        names = [score for score, _ in adjusted]
        self.assertTrue(diag["applied"])
        self.assertIn("score-template-bias-coverage-priority", diag["signals"])
        self.assertLess(names.index("0-2"), names.index("1-1"))
        self.assertLess(names.index("1-2"), names.index("0-0"))

    def test_apply_coverage_priority_pushes_down_deprioritized_scores(self):
        context = self._context()
        template_bias = self.strategy.config_loader.load_template_bias()
        cfg = self.score_logic.resolve_template_bias_cfg(
            template_bias_by_league=template_bias,
            context=context,
        )

        top_scores = [
            ("1-1", 0.40),
            ("0-0", 0.35),
            ("0-2", 0.20),
            ("1-2", 0.18),
            ("2-1", 0.16),
        ]

        adjusted, diag = self.score_logic.apply_coverage_priority(
            top_scores=top_scores,
            template_bias_cfg=cfg,
            context=context,
        )

        names = [score for score, _ in adjusted]
        self.assertTrue(diag["applied"])
        self.assertNotIn("1-1", names[:2])
        self.assertNotIn("0-0", names[:2])

    def test_resolve_tail_rescue_candidates_uses_coverage_candidate_first(self):
        context = self._context()
        rescue_diag = self.score_logic.resolve_tail_rescue_candidates(
            top_scores=[("0-1", 0.40), ("0-2", 0.35), ("1-2", 0.25)],
            context=context,
            legacy_diag={"coverage_expansion_candidate": "0-2"},
            template_bias_cfg={},
        )

        self.assertTrue(rescue_diag["applied"])
        self.assertEqual(rescue_diag["tail_rescue_candidates"], ["0-2"])
        self.assertIn("score-strategy-tail-rescue", rescue_diag["signals"])

    def test_resolve_tail_rescue_candidates_adds_preferred_tail_when_available(self):
        context = self._context()
        rescue_diag = self.score_logic.resolve_tail_rescue_candidates(
            top_scores=[("0-1", 0.40), ("0-3", 0.22), ("1-3", 0.18)],
            context=context,
            legacy_diag={"coverage_expansion_candidate": ""},
            template_bias_cfg={"preferred_scores": ["0-2", "0-3", "1-3"]},
        )

        self.assertTrue(rescue_diag["applied"])
        self.assertIn("0-3", rescue_diag["tail_rescue_candidates"])

    def test_resolve_tail_rescue_candidates_ignores_non_tail_scores(self):
        context = self._context()
        rescue_diag = self.score_logic.resolve_tail_rescue_candidates(
            top_scores=[("1-0", 0.40), ("2-1", 0.35), ("2-0", 0.25)],
            context=context,
            legacy_diag={"coverage_expansion_candidate": "2-0"},
            template_bias_cfg={"preferred_scores": ["2-0", "1-0"]},
        )

        self.assertFalse(rescue_diag["applied"])
        self.assertEqual(rescue_diag["tail_rescue_candidates"], [])

    def test_apply_after_legacy_rerank_returns_merged_result(self):
        context = self._context()
        score_bias = self.strategy.config_loader.load_score_bias()
        template_bias = self.strategy.config_loader.load_template_bias()

        overlay = self.score_logic.apply_after_legacy_rerank(
            top_scores=[
                ("1-1", 0.24),
                ("0-0", 0.22),
                ("0-1", 0.21),
                ("0-2", 0.18),
                ("1-2", 0.16),
                ("2-1", 0.14),
            ],
            context=context,
            legacy_diag={"coverage_expansion_candidate": "0-2"},
            score_bias_cfg=score_bias,
            template_bias_cfg=template_bias,
        )

        self.assertIn("top_scores", overlay)
        self.assertIn("signals", overlay)
        self.assertIn("template_bias_applied", overlay)
        self.assertIn("coverage_priority_applied", overlay)
        self.assertIn("tail_rescue_candidates", overlay)
        self.assertTrue(overlay["template_bias_applied"])
        self.assertTrue(overlay["coverage_priority_applied"])
        self.assertEqual(overlay["tail_rescue_candidates"], ["0-2", "1-2"])

    def test_rerank_scores_surfaces_tail_rescue_candidates_in_strategy_diag(self):
        context = self._context()

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("0-1", 0.40), ("0-2", 0.35), ("1-2", 0.25)],
                diag={"coverage_expansion_candidate": "0-2"},
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)

        self.assertIn("league_strategy", result.diag)
        self.assertIn("serie_a_strategy", result.diag)
        self.assertEqual(
            result.diag["serie_a_strategy"]["tail_rescue_candidates"],
            ["0-2", "1-2"],
        )

    def test_rerank_scores_sets_template_bias_and_priority_flags(self):
        context = self._context()

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[
                    ("1-1", 0.24),
                    ("0-0", 0.22),
                    ("0-1", 0.21),
                    ("0-2", 0.18),
                    ("1-2", 0.16),
                    ("2-1", 0.14),
                ],
                diag={"coverage_expansion_candidate": "0-2"},
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)

        strategy_diag = result.diag["serie_a_strategy"]
        self.assertTrue(strategy_diag["template_bias_applied"])
        self.assertTrue(strategy_diag["coverage_priority_applied"])
        self.assertEqual(strategy_diag["phase"], "overlay_v1")

    def test_rerank_scores_does_not_apply_strategy_to_other_league(self):
        context = self._context(league_code="la_liga")

        def fallback(ctx):
            return ScoreRerankResult(
                top_scores=[("1-0", 0.40), ("2-0", 0.35), ("2-1", 0.25)],
                diag={"coverage_expansion_candidate": "2-0"},
            )

        result = self.strategy.rerank_scores(context, fallback=fallback)

        self.assertEqual(result.top_scores[0][0], "1-0")
        self.assertIn("league_strategy", result.diag)
        self.assertNotIn("serie_a_strategy", result.diag)

    def test_resolve_preserve_scores_uses_tail_rescue_candidates(self):
        context = ScorePreserveContext(
            league_code="serie_a",
            main_prediction="客胜",
            top_scores=[("0-1", 0.40), ("0-2", 0.35), ("1-2", 0.25)],
            review_score_diag={
                "coverage_expansion_candidate": "",
                "tail_rescue_candidates": ["0-3", "1-3"],
            },
            score_probs={},
        )

        def fallback(ctx):
            return ScorePreserveResult()

        result = self.strategy.resolve_preserve_scores(context, fallback=fallback)
        self.assertEqual(result.preserve_top_n, 2)
        self.assertTrue(result.lock_preserved_order)
        self.assertEqual(result.preserve_scores, ["0-3", "1-3"])


if __name__ == "__main__":
    unittest.main()
