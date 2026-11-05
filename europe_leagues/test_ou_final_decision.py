"""复盘调权后的大小球最终出手资格。"""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from domain.inference import InferencePipelineService
from domain.postprocess import PredictionPostprocessService
from models import PoissonModel


class TestOUFinalDecision(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        config = Path(temp.name) / "config"
        config.mkdir()
        (config / "prediction_policy.json").write_text(json.dumps({
            "over_under": {"always_neutral": False, "min_conviction_margin": 0.3},
        }))
        self.service = InferencePipelineService(
            league_config={}, team_manager=None, match_intelligence_engine=None,
            odds_reference=None, upset_analyzer=None, model_fusion=None,
            poisson_model=PoissonModel(), weight_adjuster=None, league_ou_learning=None,
            postprocess_service=PredictionPostprocessService({}, base_dir=temp.name),
            base_dir=temp.name,
        )
        self.market = {
            "大小球": {
                "initial": {"line": 2.5, "over": 1.85, "under": 2.0},
                "final": {"line": 2.5, "over": 1.8, "under": 2.1},
            }
        }
        self.payload = {
            "available": True, "line": 2.5, "over": .7, "under": .3, "side": "大",
            "conviction": {"commit": True, "reason": "committed", "model_side": "over"},
        }

    def finalize(self, payload=None, market=None):
        return self.service.finalize_over_under_decision(
            over_under=self.payload if payload is None else payload,
            current_odds=self.market if market is None else market,
            league_code="premier_league",
        )

    def test_post_review_margin_below_policy_revokes_previous_commitment(self):
        self.payload.update(over=.6457966763, under=.3542033237)
        original = deepcopy(self.payload)
        adjusted, decision = self.finalize()
        self.assertFalse(decision["commit"])
        self.assertEqual(decision["reason"], "neutral_line_low_margin")
        self.assertTrue(adjusted["ou_neutral"])
        self.assertNotIn("side", adjusted)
        self.assertEqual(self.payload, original)

    def test_previously_abstained_match_is_not_reopened_by_review_shift(self):
        self.payload.update(ou_neutral=True, neutral_reason="no_market_corroboration")
        self.payload["conviction"]["commit"] = False
        adjusted, decision = self.finalize()
        self.assertFalse(decision["commit"])
        self.assertEqual(decision["reason"], "no_market_corroboration")
        self.assertTrue(adjusted["ou_neutral"])

    def test_changed_direction_requires_abstention_even_with_new_market_agreement(self):
        self.payload.update(over=.25, under=.75)
        market = deepcopy(self.market)
        for stage in ("initial", "final"):
            market["大小球"][stage].update(over=2.1, under=1.8)
        adjusted, decision = self.finalize(market=market)
        self.assertFalse(decision["commit"])
        self.assertEqual(decision["reason"], "post_review_direction_changed")
        self.assertNotIn("side", adjusted)

    def test_missing_price_distribution_revokes_legacy_commitment(self):
        adjusted, decision = self.finalize()
        self.assertFalse(decision["commit"])
        self.assertEqual(decision["reason"], "invalid_totals_distribution")
        self.assertNotIn("side", adjusted)
        self.assertEqual(adjusted["over"], .7)
        self.assertEqual(adjusted["under"], .3)
        self.assertAlmostEqual(decision["margin"], .4)
        self.assertTrue(decision["post_review_check"])

    def test_negative_ev_cannot_be_overridden_by_high_direction_share(self):
        self.payload['total_lambda'] = 1.5
        self.market['大小球']['companies'] = [{
            'company': 'Bet365', 'final': {'line': 2.5, 'over': 1.8, 'under': 2.1},
        }]
        self.payload['actuarial_calibration'] = {'applied': True, 'gate': {'trade_passed': True}}
        adjusted, decision = self.finalize()
        self.assertFalse(decision['commit'])
        self.assertEqual(decision['reason'], 'post_review_direction_changed')
        self.assertNotIn('actuarial_candidate_pick', adjusted)
        self.assertLess(adjusted['over'], .5)

    def test_positive_ev_requires_probability_and_return_evidence(self):
        self.payload['total_lambda'] = 3.8
        self.market['大小球']['companies'] = [{
            'company': 'Bet365', 'final': {'line': 2.5, 'over': 1.8, 'under': 2.1},
        }]
        adjusted, decision = self.finalize()
        self.assertFalse(decision['commit'])
        self.assertEqual(decision['reason'], 'unvalidated_ou_calibration')
        self.assertEqual(adjusted['actuarial_candidate_pick']['status'], 'prematch_shadow_only')
        self.payload['actuarial_calibration'] = {'applied': True, 'gate': {'trade_passed': False}}
        adjusted, decision = self.finalize()
        self.assertEqual(decision['reason'], 'unvalidated_ou_trade_return')
        self.payload['actuarial_calibration']['gate']['trade_passed'] = True
        adjusted, decision = self.finalize()
        self.assertTrue(decision['commit'])
        self.assertEqual(adjusted['side'], '大')

    def test_stakes_abstention_cannot_be_overridden_by_final_conviction(self):
        self.payload["stakes_neutral"] = True
        adjusted, decision = self.finalize()
        self.assertFalse(decision["commit"])
        self.assertEqual(decision["reason"], "stakes_neutral")
        self.assertTrue(adjusted["stakes_neutral"])

    def test_missing_initial_conviction_is_not_a_trade(self):
        self.payload.pop("conviction")
        adjusted, decision = self.finalize()
        self.assertFalse(decision["commit"])
        self.assertEqual(decision["reason"], "missing_pre_review_conviction")
        self.assertTrue(adjusted["ou_neutral"])

    def test_invalid_final_probabilities_do_not_keep_old_commitment(self):
        for over, under in ((1.1, -.1), (.8, .8), (float("nan"), .3)):
            with self.subTest(over=over, under=under):
                payload = deepcopy(self.payload)
                payload.update(over=over, under=under)
                adjusted, decision = self.finalize(payload)
                self.assertFalse(decision["commit"])
                self.assertEqual(decision["reason"], "invalid_ou_probs")
                self.assertTrue(adjusted["ou_neutral"])

    def test_display_conviction_and_ev_use_identical_split_stake_distribution(self):
        from domain.totals_settlement import settle_totals
        import math
        for line in (2, 2.25, 2.5, 2.75, 3):
            with self.subTest(line=line):
                payload = deepcopy(self.payload)
                payload.update(line=line, total_lambda=3.8, over=.99, under=.01)
                market = {"大小球": {"companies": [{
                    "company": "Bet365", "final": {"line": line, "over": 1.8, "under": 2.1},
                }]}}
                adjusted, _ = self.finalize(payload, market)
                p, win, loss = math.exp(-3.8), 0., 0.
                for goals in range(81):
                    units = settle_totals(goals, line, "over")["units"]
                    win += p * max(units, 0)
                    loss += p * max(-units, 0)
                    p *= 3.8 / (goals + 1)
                self.assertAlmostEqual(adjusted["over"], win / (win + loss), places=12)
                self.assertAlmostEqual(adjusted["over"] + adjusted["under"], 1, places=12)
                value = adjusted["actuarial_value"]["over"]
                self.assertAlmostEqual(value["expected_net_return"], win * .8 - loss, places=12)
                self.assertAlmostEqual(value["nonpush_stake_share"], adjusted["over"], places=12)
                self.assertEqual(payload["over"], .99)

    def test_consistent_distribution_does_not_reopen_prior_abstention(self):
        payload = deepcopy(self.payload)
        payload.update(total_lambda=4., ou_neutral=True, neutral_reason="no_market_corroboration")
        payload["conviction"]["commit"] = False
        adjusted, decision = self.finalize(payload)
        self.assertFalse(decision["commit"])
        self.assertEqual(decision["reason"], "no_market_corroboration")
        self.assertNotIn("side", adjusted)


if __name__ == "__main__":
    unittest.main()
