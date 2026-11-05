import unittest
from pathlib import Path

from domain.betting_decision import apply_betting_decision, build_betting_decision


BASE_DIR = str(Path(__file__).resolve().parent)


def _result(league="premier_league", primary_market="1x2", **market_flags):
    return {
        "league_code": league,
        "league_name": "英超联赛",
        "prediction": "主胜",
        "final_probabilities": {"home_win": 0.70, "draw": 0.20, "away_win": 0.10},
        "upset_potential": {"index": 20},
        "market_snapshot": {
            "欧赔": {"initial": {"home": 1.7, "draw": 3.8, "away": 5.0}, "final": {"home": 1.65, "draw": 3.9, "away": 5.2}},
            "亚值": {"final": {"handicap_value": -1.0, "home_water": 0.9, "away_water": 0.96}},
            "大小球": {"final": {"line": 2.75, "over": 0.91, "under": 0.95}},
        },
        "market_specialization": {
            "market_specialization": {
                "primary_market": primary_market,
                "grade": "S",
                **market_flags,
            }
        },
        "staking": {"recommended": {"outcome": "主胜", "fraction": 0.04}},
    }


class BettingDecisionTest(unittest.TestCase):
    def test_epl_high_grade_single_is_conservative_bet(self):
        decision = build_betting_decision(_result(), base_dir=BASE_DIR)
        self.assertEqual(decision["action"], "bet")
        self.assertTrue(decision["bet_allowed"])
        self.assertEqual(decision["recommended_market"], "1x2")
        self.assertEqual(decision["stake_cap"], 0.02)
        self.assertEqual(decision["market_trajectory"]["quality"], "partial")
        self.assertFalse(decision["probability_policy"]["adjustment_applied"])

    def test_serie_a_prohibited_1x2_is_shadow_only(self):
        decision = build_betting_decision(_result(league="serie_a"), base_dir=BASE_DIR)
        self.assertEqual(decision["action"], "shadow")
        self.assertFalse(decision["bet_allowed"])
        self.assertEqual(decision["recommended_market"], "ah")
        self.assertIn("1x2属于该联赛禁投市场", decision["reasons"])

    def test_market_avoid_forces_no_bet_and_clears_stake(self):
        result = _result(avoid=True)
        apply_betting_decision(result, base_dir=BASE_DIR)
        self.assertEqual(result["betting_decision"]["action"], "no_bet")
        self.assertEqual(result["staking"]["recommended"], {})
        self.assertEqual(result["staking"]["shadow_recommended"]["fraction"], 0.04)
        self.assertTrue(result["selection_policy"]["market_avoid"])
        self.assertEqual(result["selection_policy"]["action"], "avoid")
        self.assertTrue(result["important_upset_alert"]["market_avoid"])

    def test_stale_single_policy_cannot_bypass_updated_low_confidence(self):
        result = _result()
        result["final_probabilities"] = {"home_win": .44, "draw": .32, "away_win": .24}
        result["selection_policy"] = {
            "available": True, "action": "single_allowed", "single_allowed": True,
            "selection_codes": ["3"],
        }
        apply_betting_decision(result, base_dir=BASE_DIR)
        self.assertFalse(result["selection_policy"]["single_allowed"])
        self.assertFalse(result["betting_decision"]["bet_allowed"])
        self.assertEqual(result["betting_decision"]["action"], "no_bet")
        self.assertEqual(result["betting_decision"]["selection_codes"], result["selection_policy"]["selection_codes"])
        self.assertEqual(result["important_upset_alert"]["required_cover_codes"], result["selection_policy"]["required_cover_codes"])
        self.assertEqual(result["staking"]["recommended"], {})

    def test_incomplete_market_never_produces_executable_bet(self):
        result = _result()
        result["prediction_blocked"] = True
        result["blocked_reason"] = "missing_full_real_market:大小球"
        result["market_snapshot"]["大小球"] = {}
        decision = build_betting_decision(result, base_dir=BASE_DIR)
        self.assertEqual(decision["action"], "no_bet")
        self.assertFalse(decision["market_quality_passed"])

    def test_mandatory_three_way_cover_blocks_single_staking(self):
        result = _result()
        result["final_probabilities"] = {"home_win": .44, "draw": .30, "away_win": .26}
        apply_betting_decision(result, base_dir=BASE_DIR)
        self.assertEqual(result["selection_policy"]["action"], "triple_required")
        self.assertEqual(set(result["selection_policy"]["selection_codes"]), {"3", "1", "0"})
        self.assertEqual(result["betting_decision"]["action"], "no_bet")
        self.assertFalse(result["betting_decision"]["bet_allowed"])
        self.assertEqual(result["staking"]["recommended"], {})
        self.assertEqual(result["important_upset_alert"]["required_cover_codes"], result["selection_policy"]["selection_codes"])


if __name__ == "__main__":
    unittest.main()
