"""赛前均值分母、绝对大小球市场锚与亚洲盘概率口径。"""

from copy import deepcopy
import tempfile
import unittest
from types import SimpleNamespace

from domain.inference import InferencePipelineService
from domain.postprocess import PredictionPostprocessService
from models import PoissonModel


class TestOUGoalCalibration(unittest.TestCase):
    def test_legacy_market_inverse_preserves_quarter_line_split_stakes(self):
        from domain.inference_rules.over_under import _implied_total_from_ou_line
        from domain.actuarial_calibration import totals_distribution
        for line, expected in ((2.25, 2.4175804566), (2.75, 2.9081937033)):
            mean = _implied_total_from_ou_line(line, .5, .5)
            self.assertAlmostEqual(mean, expected, places=8)
            self.assertAlmostEqual(totals_distribution(mean, line)["over"]["nonpush_stake_share"], .5)
        for line in (float("nan"), float("inf"), 2.3):
            self.assertIsNone(_implied_total_from_ou_line(line, .5, .5))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.service = InferencePipelineService(
            league_config={}, team_manager=None, match_intelligence_engine=SimpleNamespace(
                _apply_market_resonance_to_over_under=lambda **kw: (kw["over_under"], {"applied": False})),
            odds_reference=None, upset_analyzer=None, model_fusion=None,
            poisson_model=PoissonModel(), weight_adjuster=None, league_ou_learning=None,
            postprocess_service=PredictionPostprocessService({}, base_dir=temp.name),
            base_dir=temp.name,
        )
        self.market = {
            "欧赔": {"final": {"home": 2.2, "draw": 3.3, "away": 3.1}},
            "亚值": {"final": {"handicap": -.25, "home_water": .9, "away_water": .95}},
            "大小球": {"initial": {"line": 2.5, "over": 1.9, "under": 1.9},
                      "final": {"line": 2.5, "over": 1.9, "under": 1.9}},
        }
        self.evidence = {
            "source": "current_season_goals_shrunk", "sample_size": 10,
            "per_team_baseline": 1.65, "league_sample_size": 70,
            "history_cutoff_exclusive": "2026-10-01", "latest_history_date": "2026-09-30",
        }
        self.context = {
            "attack_defense_evidence": {"home": deepcopy(self.evidence), "away": deepcopy(self.evidence)},
            "goal_baseline": {"history_cutoff_exclusive": "2026-10-01"},
        }

    def calibrate(self, total=1.8, market=None, context=None, league="premier_league"):
        return self.service._calibrate_ou_goal_total(
            home_lambda=total * .6, away_lambda=total * .4,
            current_odds=self.market if market is None else market, league_code=league,
            analysis_context={"as_of_date": "2026-10-01"},
            realtime_context_applied=self.context if context is None else context,
        )

    def test_baseline_uses_the_same_dated_denominator_as_both_team_factors(self):
        strength = {"attack_defense_evidence": self.evidence}
        baseline, diag = self.service._resolve_goal_baseline(
            configured_baseline=1.3, home_strength=strength, away_strength=strength,
            match_date="2026-10-01")
        self.assertEqual(baseline, 1.65)
        self.assertTrue(diag["applied"])

    def test_baseline_rejects_same_day_future_or_mismatched_evidence(self):
        for key, value in (("latest_history_date", "2026-10-01"),
                           ("latest_history_date", "2026-10-02"),
                           ("history_cutoff_exclusive", "2026-10-02"),
                           ("per_team_baseline", float("nan")),
                           ("per_team_baseline", 1.8)):
            with self.subTest(key=key, value=value):
                away = deepcopy(self.evidence)
                away[key] = value
                baseline, diag = self.service._resolve_goal_baseline(
                    configured_baseline=1.3,
                    home_strength={"attack_defense_evidence": self.evidence},
                    away_strength={"attack_defense_evidence": away}, match_date="2026-10-01")
                self.assertEqual(baseline, 1.3)
                self.assertFalse(diag["applied"])

    def test_absolute_anchor_corrects_both_low_and_high_model_totals(self):
        for total in (1.5, 4.5):
            with self.subTest(total=total):
                h, a, diag = self.calibrate(total)
                self.assertLess(abs(h + a - diag["market_total"]), abs(total - diag["market_total"]))
                self.assertAlmostEqual(h / a, 1.5)
                self.assertAlmostEqual(diag["market_weight"], 1 / 3)
                self.assertFalse(diag["repeated_price_nudge"])

    def test_market_calibration_does_not_rescale_source_corrected_lambda_again(self):
        self.context["goal_baseline"].update(
            applied=True, configured_per_team_baseline=1.3, per_team_baseline=1.65)
        h, a, diag = self.calibrate()
        self.assertAlmostEqual(diag["baseline_corrected_total"], 1.8)
        self.assertEqual(diag["baseline_scale"], 1)
        self.assertAlmostEqual(h + a, diag["baseline_corrected_total"] * 2 / 3
                               + diag["market_total"] / 3)
        self.assertAlmostEqual(diag["model_total"], 1.8)

    def test_invalid_model_total_or_unresolvable_market_does_not_saturate_the_anchor(self):
        _, _, diag = self.calibrate(total=0)
        self.assertFalse(diag["applied"])
        market = deepcopy(self.market)
        market["大小球"]["final"]["line"] = 20
        h, a, diag = self.calibrate(market=market)
        self.assertFalse(diag["applied"])
        self.assertEqual(diag["reason"], "market_total_outside_supported_range")

    def test_missing_or_same_day_team_evidence_reduces_model_trust(self):
        for context in ({}, deepcopy(self.context)):
            context.get("attack_defense_evidence", {}).get("home", {})["latest_history_date"] = "2026-10-01"
            h, a, diag = self.calibrate(context=context)
            self.assertEqual(diag["team_sample_size"], 0)
            self.assertEqual(diag["market_weight"], .85)

    def test_real_market_gate_prevents_calibrating_incomplete_or_blocked_snapshots(self):
        for key in ("欧赔", "亚值", "大小球"):
            with self.subTest(key=key):
                market = deepcopy(self.market)
                market[key]["blocked"] = True
                h, a, diag = self.calibrate(market=market)
                self.assertFalse(diag["applied"])
                self.assertAlmostEqual(h + a, 1.8)

    def test_non_five_league_uses_existing_calibration(self):
        h, a, diag = self.calibrate(league="world_cup")
        self.assertFalse(diag["applied"])
        self.assertAlmostEqual(h + a, 1.8)

    def test_market_inverse_matches_integer_half_and_quarter_stake_settlement(self):
        for line in (2, 2.25, 2.5, 2.75, 3):
            with self.subTest(line=line):
                market = deepcopy(self.market)
                market["大小球"]["final"]["line"] = line
                h, a, diag = self.calibrate(market=market)
                expected = self.service.poisson_model.predict_over_under(
                    diag["market_total"] / 2, diag["market_total"] / 2, line=line)
                self.assertAlmostEqual(expected["over_raw"], expected["under_raw"], places=9)

    def test_calibrated_build_uses_combined_stake_shares_for_quarter_line(self):
        self.market["大小球"]["final"]["line"] = 2.25
        ou, diag = self.service.build_real_market_over_under(
            home_lambda=1.2, away_lambda=.8, current_odds=self.market,
            analysis_context={"as_of_date": "2026-10-01"}, match_intelligence={},
            realtime_context_applied=self.context, league_code="la_liga")
        self.assertTrue(diag["goal_total_calibration"]["applied"])
        self.assertAlmostEqual(ou["over"], ou["over_raw"] / (ou["over_raw"] + ou["under_raw"]))
        self.assertAlmostEqual(ou["over"] + ou["under"], 1)
        self.assertEqual(ou["probability_basis"], "nonpush_stake_share")
        self.assertNotEqual(ou["total_lambda"], 2)

    def test_final_water_is_included_once_when_absolute_anchor_is_applied(self):
        self.market["大小球"]["final"].update(over=1.65, under=2.2)
        h, a, diag = self.calibrate()
        ou, _ = self.service.build_real_market_over_under(
            home_lambda=1.08, away_lambda=.72, current_odds=self.market,
            analysis_context={"as_of_date": "2026-10-01"}, match_intelligence={},
            realtime_context_applied={**self.context, "market_ou_lambda_calibration": {"applied": True}},
            league_code="la_liga")
        expected = self.service.poisson_model.predict_over_under(h, a, line=2.5)
        self.assertAlmostEqual(ou["over"], expected["over"])
        self.assertGreater(diag["market_over_share"], .5)

    def test_share_only_resonance_cannot_inflate_conviction_probability(self):
        def inflated(**kwargs):
            ou = dict(kwargs["over_under"])
            ou.update(over=.99, under=.01)
            return ou, {"applied": True}
        self.service.match_intelligence_engine._apply_market_resonance_to_over_under = inflated
        ou, _ = self.service.build_real_market_over_under(
            home_lambda=1.08, away_lambda=.72, current_odds=self.market,
            analysis_context={"as_of_date": "2026-10-01"}, match_intelligence={},
            realtime_context_applied=self.context, league_code="la_liga")
        self.assertEqual(ou["probability_consistency"]["pre_conviction"]["candidate_over"], .99)
        self.assertLess(ou["over"], .5)
        self.assertEqual(ou["conviction"]["model_side"], "under")
