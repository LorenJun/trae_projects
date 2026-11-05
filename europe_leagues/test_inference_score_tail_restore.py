import unittest

from domain.inference_scores import _InferenceScoresMixin


class TestLeagueDirectionalScoreTailRestore(unittest.TestCase):
    def test_existing_high_line_gate_restores_five_goal_candidate_after_mix(self):
        directional = [("2-1", .12), ("3-2", .08), ("2-0", .06)]
        distribution = {"2-1": .12, "1-1": .11, "1-0": .10, "3-2": .08, "2-0": .06}
        mixed = _InferenceScoresMixin._mix_cross_direction_scores(directional, distribution)
        self.assertNotIn("3-2", dict(mixed))
        final, diag = _InferenceScoresMixin._restore_league_directional_score_tail(
            mixed, directional, league_code="serie_a", score_probs=distribution,
            over_under={"line": 3.25, "over": .53, "under": .47, "ou_neutral": True},
        )
        self.assertTrue(diag["applied"])
        self.assertEqual(final[0][0], "2-1")
        self.assertEqual(final[-1][0], "3-2")
        self.assertEqual(diag["high_total_reason"], "league_or_market_high_total_tail")

    def test_neutral_low_line_does_not_force_high_tail_after_mix(self):
        directional = [("2-1", .12), ("3-2", .08), ("2-0", .06)]
        distribution = {"2-1": .12, "1-1": .11, "1-0": .10, "3-2": .08, "2-0": .06}
        mixed = _InferenceScoresMixin._mix_cross_direction_scores(directional, distribution)
        final, diag = _InferenceScoresMixin._restore_league_directional_score_tail(
            mixed, directional, league_code="serie_a", score_probs=distribution,
            over_under={"line": 2.5, "over": .49, "under": .51, "ou_neutral": True},
        )
        self.assertFalse(diag["applied"])
        self.assertEqual(final, mixed)

    def test_restores_la_liga_directional_tail_without_changing_top1(self):
        final_scores = [("1-0", 0.40), ("0-0", 0.33), ("0-1", 0.27)]
        directional_scores = [("1-0", 0.50), ("0-0", 0.30), ("1-1", 0.20)]

        scores, diag = _InferenceScoresMixin._restore_league_directional_score_tail(
            final_scores,
            directional_scores,
            league_code="la_liga",
        )

        self.assertTrue(diag["applied"])
        self.assertEqual([score for score, _ in scores], ["1-0", "0-0", "1-1"])

    def test_does_not_change_premier_league_cross_direction_mix(self):
        final_scores = [("1-2", 0.40), ("1-1", 0.33), ("2-2", 0.27)]
        directional_scores = [("1-2", 0.50), ("1-3", 0.30), ("0-2", 0.20)]

        scores, diag = _InferenceScoresMixin._restore_league_directional_score_tail(
            final_scores,
            directional_scores,
            league_code="premier_league",
        )

        self.assertFalse(diag["applied"])
        self.assertEqual(scores, final_scores)

    def test_protects_laliga_draw_tail_when_directional_scores_would_drop_it(self):
        final_scores = [("2-1", 0.40), ("1-1", 0.35), ("0-0", 0.25)]
        directional_scores = [("2-1", 0.50), ("3-1", 0.30), ("2-0", 0.20)]

        scores, diag = _InferenceScoresMixin._restore_league_directional_score_tail(
            final_scores,
            directional_scores,
            league_code="la_liga",
        )

        self.assertTrue(diag["applied"])
        self.assertEqual([score for score, _ in scores], ["2-1", "1-1", "3-1"])
        self.assertEqual(diag["draw_protected"], "1-1")

    def test_adds_bundesliga_high_total_tail_without_changing_top1(self):
        final_scores = [("2-1", 0.45), ("1-1", 0.35), ("1-0", 0.20)]
        directional_scores = [("2-1", 0.50), ("3-1", 0.28), ("2-0", 0.22)]

        scores, diag = _InferenceScoresMixin._restore_league_directional_score_tail(
            final_scores,
            directional_scores,
            league_code="bundesliga",
            score_probs={"2-1": 0.12, "1-1": 0.10, "1-0": 0.09, "3-1": 0.06, "3-2": 0.04},
            over_under={"line": 3.0, "over": 0.53, "under": 0.47},
        )

        self.assertTrue(diag["applied"])
        self.assertEqual(scores[0][0], "2-1")
        self.assertIn(scores[-1][0], {"3-1", "3-2"})
        self.assertTrue(diag["high_total_tail"])

    def test_does_not_protect_draw_tail_for_away_anchor(self):
        final_scores = [("1-2", 0.40), ("1-1", 0.35), ("0-0", 0.25)]
        directional_scores = [("1-2", 0.50), ("0-2", 0.30), ("0-1", 0.20)]

        scores, diag = _InferenceScoresMixin._restore_league_directional_score_tail(
            final_scores,
            directional_scores,
            league_code="ligue_1",
        )

        self.assertTrue(diag["applied"])
        self.assertEqual([score for score, _ in scores], ["1-2", "0-2", "0-1"])
        self.assertEqual(diag["draw_protected"], "")

    def test_does_not_add_high_total_tail_without_market_or_league_gate(self):
        final_scores = [("2-1", 0.45), ("1-1", 0.35), ("1-0", 0.20)]
        directional_scores = [("2-1", 0.50), ("3-1", 0.28), ("2-0", 0.22)]

        scores, diag = _InferenceScoresMixin._restore_league_directional_score_tail(
            final_scores,
            directional_scores,
            league_code="serie_a",
            score_probs={"2-1": 0.12, "1-1": 0.10, "1-0": 0.09, "3-1": 0.06},
            over_under={"line": 2.25, "over": 0.49, "under": 0.51},
        )

        self.assertFalse(diag["applied"])
        self.assertEqual(scores, final_scores)


if __name__ == "__main__":
    unittest.main()


class TestDrawFillerThreePlusReplacement(unittest.TestCase):
    def test_home_top3_replaces_1_1_with_directional_three_plus(self):
        from domain.inference_rules.scores import _replace_draw_filler_with_three_plus
        top = [("1-0", .12), ("1-1", .11), ("2-0", .10)]
        probs = {"1-0": .12, "1-1": .11, "2-0": .10, "2-1": .09, "0-1": .07, "3-0": .05}
        final, diag = _replace_draw_filler_with_three_plus(top, probs, "主胜")
        self.assertTrue(diag["applied"])
        self.assertEqual([s for s, _ in final], ["1-0", "2-1", "2-0"])

    def test_draw_direction_and_existing_three_plus_keep_top3(self):
        from domain.inference_rules.scores import _replace_draw_filler_with_three_plus
        probs = {"1-1": .12, "0-0": .1, "2-2": .05, "3-1": .05}
        draw_top = [("1-1", .12), ("0-0", .1), ("1-0", .09)]
        self.assertEqual(_replace_draw_filler_with_three_plus(draw_top, probs, "平局")[0], draw_top)
        home_top = [("2-1", .12), ("1-1", .11), ("3-1", .05)]
        final, diag = _replace_draw_filler_with_three_plus(home_top, probs, "主胜")
        self.assertEqual(final, home_top)
        self.assertEqual(diag["reason"], "three_plus_already_present")
