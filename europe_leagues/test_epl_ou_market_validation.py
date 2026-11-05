"""英超未经日期外市场基准验收的模型EV不能成为报价概率。"""

from copy import deepcopy
from datetime import date, timedelta
import tempfile
from types import SimpleNamespace
import unittest

from domain.actuarial_calibration import (
    SCHEMA, actuarial_display, authorized, build_calibration, market_totals_mean,
    totals_distribution, totals_value, validate_rows,
)
from domain.inference import InferencePipelineService
from domain.postprocess import PredictionPostprocessService
from models import PoissonModel


class EPLMarketValidationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.service = InferencePipelineService(
            league_config={}, team_manager=None, odds_reference=None, upset_analyzer=None,
            model_fusion=None, poisson_model=PoissonModel(), weight_adjuster=None,
            league_ou_learning=None, base_dir=tmp.name,
            postprocess_service=PredictionPostprocessService({}, base_dir=tmp.name),
            match_intelligence_engine=SimpleNamespace(
                _apply_market_resonance_to_over_under=lambda **kw: (kw["over_under"], {})),
        )
        self.market = {
            "欧赔": {"final": {"home": 2.2, "draw": 3.3, "away": 3.1}},
            "亚值": {"final": {"handicap": -.25, "home_water": .9, "away_water": .95}},
            "大小球": {"initial": {"line": 2.5, "over": 1.9, "under": 1.9},
                      "final": {"line": 2.5, "over": 1.8, "under": 2.0},
                      "companies": [{"company": "Bet365",
                                     "final": {"line": 2.5, "over": 1.9, "under": 1.9}}]},
        }
        evidence = {
            "source": "current_season_goals_shrunk", "sample_size": 10,
            "history_cutoff_exclusive": "2026-10-01", "latest_history_date": "2026-09-30",
        }
        self.context = {"attack_defense_evidence": {"home": evidence, "away": evidence}}

    def build(self, calibration=None, market=None, league="premier_league"):
        return self.service.build_real_market_over_under(
            home_lambda=3, away_lambda=2, league_code=league,
            current_odds=market or self.market, realtime_context_applied=deepcopy(self.context),
            analysis_context={"as_of_date": "2026-10-01",
                              "actuarial_calibration": calibration or {}},
            match_intelligence={},
        )

    def gate(self, **updates):
        gate = {
            "schema": SCHEMA, "kind": "totals", "league": "premier_league",
            "passed": True, "parameter": .9, "validation_count": 30, "validation_days": 5,
            "market_benchmark_passed": True, "market_validation_count": 30,
            "market_validation_days": 5, "trade_passed": False,
        }
        gate.update(updates)
        return {"schema": SCHEMA, "league": "premier_league",
                "history_cutoff_exclusive": "2026-10-01", "totals": gate}

    def test_unvalidated_model_edge_is_retained_but_price_ev_is_nonpositive(self):
        ou, _ = self.build()
        expected = market_totals_mean(self.market["大小球"], 2.5)
        self.assertAlmostEqual(ou["total_lambda"], expected["total_lambda"])
        self.assertAlmostEqual(ou["over"], .5, places=10)
        self.assertGreater(ou["unvalidated_model_value"]["over"]["expected_net_return"], 0)
        self.assertGreater(ou["actuarial_calibration"]["base_total_lambda"], ou["total_lambda"])
        ou, guard = self.service.finalize_over_under_decision(
            over_under=ou, current_odds=self.market, league_code="premier_league")
        self.assertFalse(guard["commit"])
        self.assertLess(ou["actuarial_value"]["over"]["expected_net_return"], 0)
        self.assertLess(ou["actuarial_value"]["under"]["expected_net_return"], 0)
        self.assertEqual(ou["actuarial_candidate_pick"]["source"], "unvalidated_model_value")
        self.assertEqual(ou["actuarial_candidate_pick"]["status"], "prematch_shadow_only")
        self.assertIn("仅供验收", actuarial_display({"over_under": ou}))

    def test_old_model_improvement_without_market_validation_cannot_authorize_prices(self):
        for updates in ({"market_benchmark_passed": False},
                        {"market_validation_count": 29},
                        {"market_validation_days": 4}):
            with self.subTest(updates=updates):
                calibration = self.gate(**updates)
                self.assertFalse(authorized(calibration, "totals",
                                            league="premier_league", cutoff="2026-10-01"))
                ou, _ = self.build(calibration)
                self.assertFalse(ou["actuarial_calibration"]["applied"])
                self.assertEqual(ou["pricing_validation"]["basis"], "same_line_market_baseline")

    def test_valid_market_gate_uses_candidate_base_and_calibrated_parameter(self):
        ou, _ = self.build(self.gate())
        self.assertTrue(ou["actuarial_calibration"]["applied"])
        self.assertEqual(ou["pricing_validation"]["basis"], "validated_model")
        self.assertAlmostEqual(ou["total_lambda"],
                               ou["actuarial_calibration"]["base_total_lambda"] * .9)

    def test_mismatched_cutoff_cannot_unlock_model_prices(self):
        calibration = self.gate()
        calibration["history_cutoff_exclusive"] = "2026-10-02"
        ou, _ = self.build(calibration)
        self.assertEqual(ou["pricing_validation"]["basis"], "same_line_market_baseline")

    def test_company_at_another_line_is_not_a_valid_market_reference(self):
        market = deepcopy(self.market)
        market["大小球"]["companies"][0]["final"]["line"] = 2.75
        ou, _ = self.build(market=market)
        self.assertFalse(ou["available"])
        self.assertEqual(ou["reason"], "missing_same_company_same_line_quote")

    def test_model_candidate_and_market_price_survive_frozen_archive_compaction(self):
        from result_manager import ResultManager
        ou, _ = self.build()
        ou, _ = self.service.finalize_over_under_decision(
            over_under=ou, current_odds=self.market, league_code="premier_league")
        payload = {"over_under": ou}
        frozen = ResultManager._prediction_version_snapshot(payload)
        compact = ResultManager._compact_archive_full_prediction(payload)
        for stored in (frozen["over_under"], compact["over_under"]):
            self.assertEqual(stored["unvalidated_model_value"], ou["unvalidated_model_value"])
            self.assertEqual(stored["actuarial_candidate_pick"], ou["actuarial_candidate_pick"])
            self.assertEqual(stored["pricing_validation"], ou["pricing_validation"])
            self.assertEqual(stored["actuarial_calibration"]["base_total_lambda"],
                             ou["unvalidated_model_value"]["total_lambda"])

    def test_other_leagues_keep_existing_distribution(self):
        for league in ("la_liga", "serie_a", "bundesliga", "ligue_1"):
            with self.subTest(league=league):
                ou, _ = self.build(league=league)
                self.assertNotIn("pricing_validation", ou)
                self.assertAlmostEqual(ou["total_lambda"],
                                       ou["actuarial_calibration"]["base_total_lambda"])

    def test_price_inverse_matches_integer_quarter_and_half_stake_contract(self):
        for line in (2, 2.25, 2.5, 2.75, 3):
            with self.subTest(line=line):
                market = {"companies": [{"company": "Bet365", "final": {
                    "line": line, "over": .9, "under": .8, "format": "hong_kong"}}]}
                mean = market_totals_mean(market, line)
                distribution = totals_distribution(mean["total_lambda"], line)
                self.assertAlmostEqual(distribution["over"]["nonpush_stake_share"],
                                       (1 / 1.9) / (1 / 1.9 + 1 / 1.8), places=10)
                value = totals_value({"total_lambda": mean["total_lambda"], "line": line}, market)
                for side in ("over", "under"):
                    self.assertLess(value[side]["expected_net_return"], 0)

    def rows(self, market_total):
        return [{"date": (date(2026, 8, 1) + timedelta(days=i)).isoformat(),
                 "league": "premier_league", "goals": 2, "total": 3,
                 "market_total": market_total} for i in range(65)]

    def test_daily_model_improvement_that_loses_to_market_is_rejected(self):
        gate = validate_rows(self.rows(2), "premier_league", "totals")
        self.assertEqual(gate["validation_count"], 35)
        self.assertLess(gate["nll_cluster_upper95"], 0)
        self.assertGreater(gate["market_nll_cluster_upper95"], 0)
        self.assertFalse(gate["passed"])
        self.assertFalse(gate["market_benchmark_passed"])

    def test_market_pairing_must_cover_every_validation_record(self):
        rows = self.rows(5)
        rows[-1]["market_total"] = None
        gate = validate_rows(rows, "premier_league", "totals")
        self.assertEqual(gate["market_validation_count"], 34)
        self.assertFalse(gate["passed"])

    def test_daily_model_can_pass_both_self_and_market_probability_benchmarks(self):
        gate = validate_rows(self.rows(5), "premier_league", "totals")
        self.assertTrue(gate["passed"])
        self.assertTrue(gate["market_benchmark_passed"])
        self.assertEqual(gate["market_validation_count"], 35)
        self.assertLess(gate["market_nll_cluster_upper95"], 0)
        self.assertFalse(gate["trade_passed"])

    def test_learning_reads_frozen_model_base_not_market_fallback_mean(self):
        market = self.market["大小球"]
        benchmark = market_totals_mean(market, 2.5)["total_lambda"]
        archive = {}
        for i in range(65):
            day = (date(2026, 8, 1) + timedelta(days=i)).isoformat()
            match_id = str(12345670 + i)
            archive[match_id] = {
                "match_id": match_id, "league": "premier_league", "match_date": day,
                "home_team": "A", "away_team": "B", "actual_score": "1-1",
                "actual_winner": "draw",
                "prematch_prediction": {
                    "evidence_schema": 1, "generated_at": day+"T08:00:00",
                    "recorded_at": day+"T09:00:00", "kickoff_at": day+"T20:00:00",
                    "market_quality_gate": {"passed": True},
                    "over_under": {
                        "total_lambda": benchmark, "line": 2.5, "market": market,
                        "actuarial_calibration": {"schema": SCHEMA, "base_total_lambda": 3},
                        "pricing_validation": {"basis": "same_line_market_baseline"},
                    },
                },
            }
        calibration = build_calibration(
            archive, league="premier_league", match_date="2026-10-10")
        gate = calibration["totals"]
        self.assertEqual(gate["sample_count"], 65)
        self.assertLess(gate["nll_cluster_upper95"], 0)
        self.assertGreater(gate["market_nll_cluster_upper95"], 0)
        self.assertFalse(gate["passed"])


if __name__ == "__main__":
    unittest.main()
