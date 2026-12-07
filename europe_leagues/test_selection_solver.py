import unittest
from domain.selection_solver import SelectionConstraints, solve_selection
from domain.selection_policy import build_selection_policy


class SelectionSolverTest(unittest.TestCase):
    def test_count_constraint_does_not_lock_second_direction(self):
        result = solve_selection(SelectionConstraints(
            minimum_count=2, mandatory_labels=("主胜",),
            ranking=("主胜", "客胜", "平局"), maximum_count=2))
        self.assertEqual(result["selections"], ["主胜", "客胜"])
        self.assertEqual(result["feasible_count"], 2)

    def test_hard_cover_overrides_ranking(self):
        result = solve_selection(SelectionConstraints(
            minimum_count=2, mandatory_labels=("主胜", "平局"),
            ranking=("主胜", "客胜", "平局"), maximum_count=2))
        self.assertEqual(result["selections"], ["主胜", "平局"])

    def test_conflict_does_not_expand_budget(self):
        result = solve_selection(SelectionConstraints(
            minimum_count=2, mandatory_labels=("主胜", "平局", "客胜"),
            ranking=("主胜", "平局", "客胜"), maximum_count=2))
        self.assertEqual(result["status"], "constraint_conflict")
        self.assertEqual(result["selections"], [])
        self.assertEqual(result["reason"], "mandatory_covers_exceed_budget")

    def test_empty_constraints_enumerate_all_seven_sets(self):
        result = solve_selection(SelectionConstraints(
            minimum_count=1, mandatory_labels=(), ranking=("客胜", "平局", "主胜")))
        self.assertEqual(result["feasible_count"], 7)
        self.assertEqual(result["selections"], ["客胜"])

    def test_invalid_constraints_are_explicit(self):
        for constraints in (
            SelectionConstraints(0, (), ()),
            SelectionConstraints(3, (), (), 2),
            SelectionConstraints(1, ("unknown",), ()),
            SelectionConstraints(1, (), ("unknown",)),
        ):
            self.assertEqual(solve_selection(constraints)["status"], "constraint_conflict")

    def test_production_and_trial_omission_caps_remain_unchanged(self):
        result = {"league_name": "英超",
                  "final_probabilities": {"home_win": .65, "draw": .22, "away_win": .13}}
        production = build_selection_policy(result)
        self.assertEqual(production["selections"], ["主胜"])
        self.assertEqual(production["tail_audit"]["limits"]["max_omitted_outcome_probability"], .25)
        result.update(selection_risk_profile="post_review_market_trial_v1",
                      issue_mode="market_trial", production_qualified=False)
        trial = build_selection_policy(result)
        self.assertEqual(trial["selections"], ["主胜", "平局"])
        self.assertEqual(trial["tail_audit"]["limits"]["max_omitted_outcome_probability"], .20)
        self.assertTrue(trial["tail_audit"]["unconfirmed_lineup_single_forbidden"])
        self.assertFalse(trial["selection_constraints"]["budget_relaxation_allowed"])
