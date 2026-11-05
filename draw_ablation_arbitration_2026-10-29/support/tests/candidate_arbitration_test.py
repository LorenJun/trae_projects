import sys
import unittest

sys.path.insert(0, "/Users/bytedance/trae_projects/europe_leagues")
from domain.adjustment_ledger import AdjustmentLedger
from domain.candidate_arbitration import CandidateArbitrationLedger


class TestCandidateArbitration(unittest.TestCase):
    def ledger(self, budget=.10):
        return CandidateArbitrationLedger(
            {"home_win": .36, "draw": .34, "away_win": .30},
            migration_budget=budget)

    def candidate(self, ledger, **extra):
        return ledger.apply(stage="review", source_group="review_learning",
                            candidate={"home_win": .32, "draw": .30, "away_win": .38},
                            **extra)

    def test_compare_before_single_commit_and_restore(self):
        ledger = self.ledger()
        self.candidate(ledger)
        self.assertEqual(ledger.snapshot()["flip_count"], 0)
        ledger.arbitrate_decision(stage="final_draw_proximity_decision",
                                 candidate_top="draw", source_group="draw_market_confirmation",
                                 independent=False, evidence=["qualified_market_support"])
        p, selected, audit = ledger.finalize_candidates()
        self.assertEqual(selected, "draw")
        self.assertEqual(p, ledger.baseline)
        self.assertEqual(audit["candidate_count"], 2)
        self.assertEqual(ledger.snapshot()["flip_count"], 1)
        restored = AdjustmentLedger.from_snapshot(ledger.snapshot())
        self.assertEqual(restored.decision_top, "draw")
        _, entry = restored.arbitrate_decision(
            stage="later", source_group="other", candidate_top="away_win")
        self.assertEqual(entry["reason"], "second_flip_blocked")

    def test_probability_commit_respects_budget(self):
        ledger = self.ledger()
        self.candidate(ledger)
        _, selected, audit = ledger.finalize_candidates()
        self.assertEqual(selected, "away_win")
        self.assertTrue(audit["commitment"]["accepted"])
        self.assertLessEqual(ledger.migration_used, ledger.migration_budget)
        AdjustmentLedger.from_snapshot(ledger.snapshot(exact=True))

    def test_zero_budget_rejects_decision_and_probability(self):
        ledger = self.ledger(0)
        self.candidate(ledger)
        ledger.arbitrate_decision(stage="final_draw_proximity_decision",
                                 source_group="draw_market_confirmation", candidate_top="draw")
        _, selected, audit = ledger.finalize_candidates()
        self.assertEqual(selected, "home_win")
        self.assertIsNone(audit["commitment"])

    def test_locked_does_not_commit_pending_candidates(self):
        ledger = self.ledger()
        self.candidate(ledger)
        _, selected, audit = ledger.finalize_candidates(locked=True)
        self.assertEqual(selected, "home_win")
        self.assertEqual(audit["candidates"][0]["reason"], "experience_gate_locked")

    def test_unauthorized_direction_is_not_collected(self):
        for permission in ({"allow_flip": False}, {"allowed_flip_target": "draw"}):
            ledger = self.ledger()
            self.candidate(ledger, **permission)
            _, selected, audit = ledger.finalize_candidates()
            self.assertEqual(audit["candidate_count"], 0)
            self.assertEqual(selected, "home_win")

    def test_source_already_applied_is_not_counted_again(self):
        ledger = self.ledger()
        self.candidate(ledger)
        ledger.apply(stage="review_retry", source_group="review_learning",
                     candidate={"home_win": .37, "draw": .33, "away_win": .30})
        _, selected, audit = ledger.finalize_candidates()
        self.assertEqual(selected, "home_win")
        self.assertEqual(audit["candidates"][0]["reason"], "duplicate_source")

    def test_repeated_candidate_source_has_one_evidence_slot(self):
        ledger = self.ledger()
        self.candidate(ledger)
        self.candidate(ledger)
        _, _, audit = ledger.finalize_candidates()
        self.assertEqual(audit["candidate_count"], 1)
        self.assertEqual(ledger.snapshot()["flip_count"], 1)

    def test_cannot_finalize_twice(self):
        ledger = self.ledger()
        ledger.finalize_candidates()
        with self.assertRaisesRegex(ValueError, "already_finalized"):
            ledger.finalize_candidates()


if __name__ == "__main__":
    unittest.main()
