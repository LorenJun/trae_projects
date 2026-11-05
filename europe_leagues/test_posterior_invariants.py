"""后处理概率约束；不依赖球队名称或真实赛果。"""

import itertools
import unittest

from domain.adjustment_ledger import AdjustmentLedger
from domain.inference import InferencePipelineService


class PosteriorInvariantTest(unittest.TestCase):
    def test_caps_keep_anchor_above_both_other_outcomes(self):
        keys = ("home_win", "draw", "away_win")
        for ordering in itertools.permutations(keys):
            before = dict(zip(ordering, (0.354722241, 0.351001357, 0.294276402)))
            after = dict(zip(ordering, (0.326, 0.338, 0.336)))
            for cumulative in (False, True):
                with self.subTest(ordering=ordering, cumulative=cumulative):
                    if cumulative:
                        capped, diag = InferencePipelineService._apply_cumulative_near_tie_cap(
                            anchor_prob=before, current_prob=after)
                        margin = 0.0012
                    else:
                        capped, diag = InferencePipelineService._apply_near_tie_stage_cap(
                            before_prob=before, after_prob=after, stage_name="market_sentiment")
                        margin = 0.0008
                    self.assertTrue(diag["applied"])
                    self.assertAlmostEqual(sum(capped.values()), 1.0, places=12)
                    self.assertGreaterEqual(min(capped.values()), 0.0)
                    for rival in ordering[1:]:
                        self.assertGreaterEqual(capped[ordering[0]] - capped[rival], margin - 1e-12)
                    self.assertEqual(max(capped, key=capped.get), ordering[0])

    def test_decisive_stage_candidate_is_preserved_for_ledger_arbitration(self):
        before = {"home_win": .354722241, "away_win": .351001357, "draw": .294276402}
        after = {"home_win": .286322241, "away_win": .378361357, "draw": .335316402}
        adjusted, diag = InferencePipelineService._apply_near_tie_stage_cap(
            before_prob=before, after_prob=after, stage_name="market_sentiment")
        self.assertFalse(diag["applied"])
        self.assertEqual(diag["reason"], "post_stage_gap_is_decisive")
        self.assertEqual(max(adjusted, key=adjusted.get), "away_win")
        for key in after:
            self.assertAlmostEqual(adjusted[key], after[key], places=12)
        ledger = AdjustmentLedger(before, migration_budget=.01)
        accepted, entry = ledger.apply(
            stage="market_sentiment", candidate=adjusted, source_group="market_movement",
            allow_flip=False)
        self.assertFalse(entry["accepted"])
        self.assertEqual(accepted, ledger.baseline)

    def test_caps_preserve_unchanged_and_clear_pre_stage_leads(self):
        for before, after in (
            ({"home_win": .5, "draw": .3, "away_win": .2},
             {"home_win": .3, "draw": .5, "away_win": .2}),
            ({"home_win": .36, "draw": .35, "away_win": .29},
             {"home_win": .4, "draw": .32, "away_win": .28}),
        ):
            capped, diag = InferencePipelineService._apply_near_tie_stage_cap(
                before_prob=before, after_prob=after, stage_name="review")
            self.assertFalse(diag["applied"])
            for key in after:
                self.assertAlmostEqual(capped[key], after[key], places=12)

    def test_decision_route_rejects_probability_gap_over_budget(self):
        ledger = AdjustmentLedger({"home_win": .477418, "draw": .282786, "away_win": .239796})
        selected, entry = ledger.arbitrate_decision(
            stage="away_route", candidate_top="away_win",
            source_group="team_attribute_route", evidence=["away_form"])
        self.assertEqual(selected, "home_win")
        self.assertFalse(entry["accepted"])
        self.assertEqual(entry["reason"], "decision_migration_budget_exceeded")
        self.assertGreater(entry["attempted_migration"], ledger.migration_budget)
        self.assertEqual(ledger.snapshot()["flip_count"], 0)

    def test_nearby_decision_keeps_probability_values_and_records_cost(self):
        baseline = {"home_win": .36, "draw": .34, "away_win": .30}
        ledger = AdjustmentLedger(baseline)
        selected, entry = ledger.arbitrate_decision(
            stage="draw_promote", candidate_top="draw", source_group="draw_decision")
        self.assertEqual(selected, "draw")
        self.assertTrue(entry["accepted"])
        self.assertGreater(entry["attempted_migration"], 0)
        self.assertEqual(ledger.current, baseline)
        self.assertEqual(ledger.snapshot()["final_decision"], "draw")

    def test_decision_rejects_unknown_outcome(self):
        ledger = AdjustmentLedger({"home_win": .5, "draw": .3, "away_win": .2})
        selected, entry = ledger.arbitrate_decision(
            stage="route", candidate_top="unknown", source_group="route")
        self.assertFalse(entry["accepted"])
        self.assertEqual(entry["reason"], "invalid_outcome")
        self.assertEqual(selected, "home_win")

    def test_away_route_requires_european_away_advantage(self):
        inference = object.__new__(InferencePipelineService)
        forms = {
            "home": {"available": True, "recent_matches": [
                {"date": "2026-08-17", "team_goals": 0, "opp_goals": 2},
                {"date": "2026-08-24", "team_goals": 1, "opp_goals": 2}]},
            "away": {"available": True, "recent_matches": [
                {"date": "2026-08-17", "team_goals": 3, "opp_goals": 1},
                {"date": "2026-08-24", "team_goals": 2, "opp_goals": 0}]},
        }
        for initial, final, line, allowed in (
            ({"home": 1.86, "draw": 3.7, "away": 4.8},
             {"home": 1.82, "draw": 3.94, "away": 4.35}, -.75, False),
            ({"home": 4.35, "draw": 3.7, "away": 1.86},
             {"home": 4.8, "draw": 3.94, "away": 1.65}, .25, True),
        ):
            with self.subTest(allowed=allowed):
                ranked, main, _, diag = inference._apply_market_team_attribute_route(
                    league_code="serie_a", match_date="2026-09-05",
                    current_odds={"欧赔": {"initial": initial, "final": final},
                                  "亚值": {"final": {"handicap_value": line}}},
                    realtime={"context_applied": {"ewma_form": forms}},
                    ranked_probabilities=[("主胜", .36), ("客胜", .35), ("平局", .29)],
                    main_prediction="主胜", confidence=.36, experience_gate_locked=False)
                self.assertEqual(diag["applied"], allowed)
                self.assertEqual(main, "客胜" if allowed else "主胜")
                self.assertEqual(ranked[0][0], main)
