"""Selection risk regressions; historical outcomes never feed policy decisions."""

from copy import deepcopy
import unittest

from domain.selection_policy import build_selection_policy
from domain.upset_alert import build_important_upset_alert
from domain.football_pool import build_renjiu_portfolio


def result(p=(.566, .279, .155), league="德甲"):
    return {"league_name": league, "final_probabilities": dict(zip(("home_win", "draw", "away_win"), p))}


def fusion():
    return {
        "two_stage": True,
        "stage1_model_only": {"home_win": .43, "draw": .278, "away_win": .292},
        "stage2_market_fusion": {
            "applied": True,
            "market_probs": {"home_win": .60, "draw": .25, "away_win": .15},
        },
    }


class UpsetTailCoverageTest(unittest.TestCase):
    def test_credible_model_runner_up_cannot_disappear_under_market_fusion(self):
        payload = result()
        payload["model_fusion_analysis"] = fusion()
        original = deepcopy(payload)
        policy = build_selection_policy(payload)
        self.assertEqual(set(policy["selection_codes"]), {"3", "1", "0"})
        self.assertTrue(policy["tail_audit"]["model_runner_up_protection"])
        self.assertEqual(payload, original)
        payload["selection_policy"] = policy
        alert = build_important_upset_alert(payload)
        self.assertTrue(alert["available"])
        self.assertEqual(alert["required_cover_codes"], policy["required_cover_codes"])
        self.assertIn("独立模型", alert["display"]["note"])
        self.assertIn("3/1/0", alert["strategy"])

    def test_model_signal_requires_complete_valid_applied_two_stage_evidence(self):
        for change in (
            {"two_stage": False},
            {"stage2_market_fusion": {"applied": False}},
            {"stage1_model_only": {"home_win": .4, "draw": .2}},
            {"stage1_model_only": {"home_win": .4, "draw": .2, "away_win": float("nan")}},
            {"stage1_model_only": {"home_win": 43, "draw": 27.8, "away_win": 29.2}},
            {"stage2_market_fusion": {"applied": True, "market_probs": None}},
        ):
            with self.subTest(change=change):
                payload = result()
                payload["model_fusion_analysis"] = {**fusion(), **change}
                policy = build_selection_policy(payload)
                self.assertFalse(policy["tail_audit"]["model_runner_up_protection"])
                self.assertEqual(policy["selection_codes"], ["3", "1"])

    def test_home_away_symmetry_and_league_isolation(self):
        for p, expected in (((.557, .239, .204), {"3", "0"}), ((.204, .239, .557), {"3", "0"})):
            policy = build_selection_policy(result(p, "瑞超"))
            self.assertEqual(set(policy["selection_codes"]), expected)
            self.assertEqual(policy["scenario"], "high_variance_two_ends")
            ordinary = build_selection_policy(result(p, "英超"))
            self.assertIn("1", ordinary["selection_codes"])
            self.assertEqual(len(ordinary["selection_codes"]), 2)

    def test_draw_above_limit_survives_two_end_protection(self):
        policy = build_selection_policy(result((.54, .26, .20), "瑞超"))
        self.assertEqual(set(policy["selection_codes"]), {"3", "1", "0"})

    def test_omission_limit_and_single_limit_are_independent(self):
        for p, expected in (
            ((.60, .25, .15), ["3"]),
            ((.60, .250001, .149999), ["3", "1"]),
            ((.599999, .25, .150001), ["3", "1"]),
            ((.60, .15, .25), ["3"]),
            ((.60, .149999, .250001), ["3", "0"]),
        ):
            with self.subTest(p=p):
                policy = build_selection_policy(result(p))
                self.assertEqual(policy["selection_codes"], expected)
                self.assertTrue(policy["tail_audit"]["mandatory_covers_passed"])

    def test_shallow_divergence_requires_draw_even_when_third(self):
        payload = result((.65, .10, .25))
        payload.update(
            market_snapshot={"亚值": {"final": {"handicap_value": -.25}}},
            market_review_snapshot={"alignment": "euro_asian_divergence"},
        )
        self.assertEqual(build_selection_policy(payload)["selection_codes"], ["3", "1"])
        payload["market_snapshot"]["亚值"]["final"]["handicap_value"] = -.5
        self.assertEqual(build_selection_policy(payload)["selection_codes"], ["3"])

    def test_policy_never_reads_result_or_same_day_learning_fields(self):
        payload = result()
        baseline = build_selection_policy(payload)
        for winner in ("home", "draw", "away"):
            modified = {**payload, "actual_winner": winner, "actual_score": "0-9", "postmatch_review": {"winner": winner}}
            self.assertEqual(build_selection_policy(modified), baseline)
        payload["prediction_blocked"] = True
        self.assertFalse(build_selection_policy(payload)["available"])

    def test_old_single_policy_cannot_bypass_new_tail_constraints(self):
        predictions = []
        for slot in range(1, 10):
            home = slot % 2 == 1
            payload = result((.95, .03, .02) if home else (.02, .03, .95))
            payload["selection_policy"] = {
                "available": True, "action": "single_allowed", "single_allowed": True,
                "primary": "主胜" if home else "客胜", "selection_codes": ["3" if home else "0"],
                "risk_index": 10, "top_probability": .95,
            }
            predictions.append({"slot": slot, "league_name": ("英超", "西甲", "德甲", "法甲")[slot % 4], "result": payload})
        predictions[0]["result"]["final_probabilities"] = result()["final_probabilities"]
        predictions[0]["result"]["model_fusion_analysis"] = fusion()
        failed = build_renjiu_portfolio(predictions, budget=4)
        self.assertFalse(failed["available"])
        self.assertEqual(failed["minimum_legal_cost"], 6)
        self.assertEqual(failed["additional_budget_required"], 2)
        ticket = build_renjiu_portfolio(predictions, budget=6)
        self.assertTrue(ticket["available"])
        self.assertEqual(set(ticket["picks"][0]["selections"]), {"3", "1", "0"})
        self.assertEqual(ticket["picks"][0]["remaining_probability"], 0)
        self.assertEqual(ticket["picks"][0]["tail_audit"]["omitted_probabilities"], {})


if __name__ == "__main__":
    unittest.main()
