import unittest

from domain.adjustment_ledger import AdjustmentLedger


class AdjustmentLedgerTest(unittest.TestCase):
    def test_probability_calibration_preserves_separate_draw_decision(self):
        ledger = AdjustmentLedger({"home_win": .40, "draw": .35, "away_win": .25})
        ledger.arbitrate_decision(stage="draw", candidate_top="draw", source_group="draw")
        _, entry = ledger.apply(stage="temperature", source_group="temperature",
                                candidate={"home_win": .42, "draw": .34, "away_win": .24},
                                allow_flip=False)
        self.assertTrue(entry["accepted"])
        self.assertEqual(ledger.decision_top, "draw")
        self.assertEqual(entry["top_before"], "draw")
        self.assertEqual(entry["top_after"], "draw")
        restored = AdjustmentLedger.from_snapshot(ledger.snapshot())
        self.assertEqual(restored.decision_top, "draw")
        _, rejected = restored.arbitrate_decision(
            stage="away", candidate_top="away_win", source_group="away")
        self.assertEqual(rejected["reason"], "second_flip_blocked")

    def test_snapshot_rejects_broken_decision_chain(self):
        ledger = AdjustmentLedger({"home_win": .40, "draw": .35, "away_win": .25})
        ledger.arbitrate_decision(stage="draw", candidate_top="draw", source_group="draw")
        ledger.apply(stage="temperature", source_group="temperature",
                     candidate={"home_win": .42, "draw": .34, "away_win": .24})
        snapshot = ledger.snapshot()
        snapshot["entries"][1]["top_before"] = "home_win"
        with self.assertRaisesRegex(ValueError, "ledger_decision"):
            AdjustmentLedger.from_snapshot(snapshot)

    def test_serie_a_bridge_is_adopted_by_applied_contract(self):
        from domain.inference_draw_guard import _DrawGuardMixin
        baseline = {"home_win": .35, "draw": .33, "away_win": .32}
        candidate, diag = _DrawGuardMixin._apply_draw_confirmation_guard(
            baseline, {"欧赔": {"final": {"home": 2.7, "draw": 2.8, "away": 2.9}}},
            {"line": 2.25, "under": .6, "over": .4}, {"market_signals": ["庄家有防平倾向"]},
            {"three_layer_context": {"handicap_depth_bucket": "level_ball"}},
            {"league_code": "serie_a"})
        self.assertIn("serie_a_shallow_draw_bridge", diag["signals"])
        self.assertTrue(diag["qualified"])
        self.assertTrue(diag["applied"])
        from domain.inference import InferencePipelineService
        candidate, _ = InferencePipelineService._apply_near_tie_stage_cap(
            before_prob=baseline, after_prob=candidate, stage_name="draw_confirmation_guard")
        ledger = AdjustmentLedger(baseline)
        adopted, entry = ledger.apply(stage="draw_guard", candidate=candidate,
                                      source_group="draw_guard")
        self.assertTrue(entry["accepted"])
        self.assertEqual(max(adopted, key=adopted.get), "draw")
        capped, _ = AdjustmentLedger(baseline, migration_budget=0).apply(
            stage="draw_guard", candidate=candidate, source_group="draw_guard")
        self.assertEqual(capped, baseline)

    def test_deduplicates_applied_source(self):
        ledger = AdjustmentLedger({"home_win": 0.5, "draw": 0.3, "away_win": 0.2})
        first, first_entry = ledger.apply(
            stage="review",
            candidate={"home_win": 0.47, "draw": 0.32, "away_win": 0.21},
            source_group="review_learning",
            evidence=["bucket-a"],
        )
        second, second_entry = ledger.apply(
            stage="review_retry",
            candidate={"home_win": 0.44, "draw": 0.34, "away_win": 0.22},
            source_group="review_learning",
            evidence=["bucket-a"],
        )
        self.assertTrue(first_entry["accepted"])
        self.assertFalse(second_entry["accepted"])
        self.assertEqual(second_entry["reason"], "duplicate_source")
        self.assertEqual(second, first)

    def test_caps_global_probability_migration(self):
        ledger = AdjustmentLedger(
            {"home_win": 0.6, "draw": 0.25, "away_win": 0.15},
            migration_budget=0.05,
        )
        adjusted, entry = ledger.apply(
            stage="large_shift",
            candidate={"home_win": 0.4, "draw": 0.35, "away_win": 0.25},
            source_group="market",
        )
        self.assertTrue(entry["budget_limited"])
        self.assertAlmostEqual(ledger.snapshot()["migration_used"], 0.05, places=6)
        self.assertAlmostEqual(adjusted["home_win"], 0.55, places=6)

    def test_allows_only_one_direction_flip(self):
        ledger = AdjustmentLedger({"home_win": 0.36, "draw": 0.34, "away_win": 0.30})
        first, first_entry = ledger.apply(
            stage="draw_guard",
            candidate={"home_win": 0.33, "draw": 0.37, "away_win": 0.30},
            source_group="draw_market",
        )
        second, second_entry = ledger.apply(
            stage="away_retry",
            candidate={"home_win": 0.31, "draw": 0.33, "away_win": 0.36},
            source_group="upset_review",
        )
        self.assertTrue(first_entry["accepted"])
        self.assertEqual(first_entry["top_after"], "draw")
        self.assertFalse(second_entry["accepted"])
        self.assertEqual(second_entry["reason"], "second_flip_blocked")
        self.assertEqual(second, first)

    def test_arbitrates_label_only_decisions_with_same_flip_rule(self):
        ledger = AdjustmentLedger({"home_win": 0.36, "draw": 0.34, "away_win": 0.30})
        selected, first = ledger.arbitrate_decision(
            stage="draw_promote",
            candidate_top="draw",
            source_group="draw_decision",
        )
        rejected, second = ledger.arbitrate_decision(
            stage="away_route",
            candidate_top="away_win",
            source_group="team_attribute_route",
        )
        self.assertTrue(first["accepted"])
        self.assertEqual(selected, "draw")
        self.assertFalse(second["accepted"])
        self.assertEqual(second["reason"], "second_flip_blocked")
        self.assertEqual(rejected, "draw")


if __name__ == "__main__":
    unittest.main()
