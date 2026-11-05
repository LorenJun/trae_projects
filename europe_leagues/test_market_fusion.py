import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ml_prediction_models import MultiModelFusion
from domain.inference_lambda_calib import _LambdaCalibMixin
from domain.inference_market import _MarketMixin


def _base_kwargs():
    return dict(
        home_team='A', away_team='B',
        home_strength=70, away_strength=60,
        home_form=3, away_form=3,
        home_injuries=0, away_injuries=0,
        h2h_home_wins=1, h2h_away_wins=1, h2h_draws=1,
        home_motivation=80, away_motivation=75,
        home_xg=1.5, away_xg=1.1,
        home_attack=1.4, home_defense=0.9,
        away_attack=1.1, away_defense=1.0,
    )


class MarketFusionTests(unittest.TestCase):
    def setUp(self):
        self.fusion = MultiModelFusion()

    def test_no_market_probs_degrades_to_model_only(self):
        res = self.fusion.predict(**_base_kwargs())
        self.assertEqual(res['final'], res['model_only'])
        self.assertFalse(res['market_fusion']['applied'])
        self.assertEqual(res['market_fusion']['alpha'], 0.0)

    def test_market_convex_combination_matches_formula(self):
        market = {'home_win': 0.47, 'draw': 0.29, 'away_win': 0.24}
        alpha = 0.4
        res = self.fusion.predict(market_probs=market, market_alpha=alpha, **_base_kwargs())
        self.assertTrue(res['market_fusion']['applied'])
        model = res['market_fusion']['model_probs']
        for key in ('home_win', 'draw', 'away_win'):
            expected = (1 - alpha) * model[key] + alpha * market[key]
            self.assertAlmostEqual(res['final'][key], expected, places=6)

    def test_alpha_zero_skips_market(self):
        market = {'home_win': 0.47, 'draw': 0.29, 'away_win': 0.24}
        res = self.fusion.predict(market_probs=market, market_alpha=0.0, **_base_kwargs())
        self.assertFalse(res['market_fusion']['applied'])
        self.assertEqual(res['market_fusion']['alpha'], 0.0)
        # α=0 时市场不参与：final 为归一化后的模型分布（与 model_only 同向、和为1）
        self.assertAlmostEqual(sum(res['final'].values()), 1.0, places=6)
        mo_total = sum(res['model_only'].values())
        for key in ('home_win', 'draw', 'away_win'):
            self.assertAlmostEqual(res['final'][key], res['model_only'][key] / mo_total, places=6)

    def test_final_probabilities_sum_to_one(self):
        market = {'home_win': 0.5, 'draw': 0.3, 'away_win': 0.2}
        res = self.fusion.predict(market_probs=market, market_alpha=0.35, **_base_kwargs())
        self.assertAlmostEqual(sum(res['final'].values()), 1.0, places=6)

    def test_invalid_market_probs_degrades(self):
        res = self.fusion.predict(market_probs={'home_win': 0, 'draw': 0, 'away_win': 0},
                                  market_alpha=0.4, **_base_kwargs())
        self.assertFalse(res['market_fusion']['applied'])
        self.assertEqual(res['final'], res['model_only'])


class ExpertSystemTests(unittest.TestCase):
    def setUp(self):
        self.fusion = MultiModelFusion()

    def test_expert_carries_signals(self):
        res = self.fusion.predict(
            expert_signals={'home_suspensions': 1, 'away_key_available': False, 'intel_home_bias': 0.2},
            **_base_kwargs(),
        )
        expert = res['all_models']['expert']
        self.assertIn('expert_score', expert)
        self.assertIn('expert_factors', expert)
        self.assertAlmostEqual(sum(v for k, v in expert.items()
                                   if k in ('home_win', 'draw', 'away_win')), 1.0, places=6)

    def test_key_absence_shifts_probability_to_opponent(self):
        home_out = self.fusion._expert_system(
            70, 60, 3, 3, 0, 0,
            expert_signals={'home_key_available': False},
        )
        away_out = self.fusion._expert_system(
            70, 60, 3, 3, 0, 0,
            expert_signals={'away_key_available': False},
        )
        # 主队核心缺阵应较客队核心缺阵更不利于主胜
        self.assertLess(home_out['home_win'], away_out['home_win'])


class EnsembleStackingTests(unittest.TestCase):
    def setUp(self):
        self.fusion = MultiModelFusion()


    def test_stacking_flag_set_with_accuracy(self):
        self.fusion.set_model_weights(self.fusion.LEGACY_MODEL_WEIGHTS)
        res = self.fusion.predict(
            model_accuracy={'poisson': 0.55, 'elo': 0.6},
            **_base_kwargs(),
        )
        self.assertTrue(res['all_models']['ensemble'].get('stacking_weighted'))

    def test_equal_weight_without_accuracy(self):
        with patch.object(self.fusion, "_ensemble_predict", side_effect=AssertionError("retired")):
            res = self.fusion.predict(**_base_kwargs())
        self.assertNotIn('ensemble', res['all_models'])

    def test_ensemble_excludes_self_expert_market(self):
        preds = {
            'poisson': {'home_win': 0.4, 'draw': 0.3, 'away_win': 0.3},
            'expert': {'home_win': 1.0, 'draw': 0.0, 'away_win': 0.0},
            'ensemble': {'home_win': 0.0, 'draw': 0.0, 'away_win': 1.0},
            'market': {'home_win': 0.0, 'draw': 1.0, 'away_win': 0.0},
        }
        out = self.fusion._ensemble_predict(preds)
        # 仅 poisson 应参与，结果等于 poisson
        self.assertAlmostEqual(out['home_win'], 0.4, places=6)
        self.assertAlmostEqual(out['away_win'], 0.3, places=6)

    def test_nested_average_is_flattened_without_an_extra_vote(self):
        self.fusion.set_model_weights(self.fusion.LEGACY_MODEL_WEIGHTS)
        res = self.fusion.predict(**_base_kwargs())
        models = res["all_models"]
        legacy = {key: sum(self.fusion.model_weights[name]*pred[key] for name,pred in models.items())
                  for key in ("home_win","draw","away_win")}
        for key in legacy:
            self.assertAlmostEqual(legacy[key],res["model_only"][key],places=6)
        audit = res["component_audit"]
        self.assertNotIn("ensemble",audit["effective_weights"])
        self.assertFalse(audit["ensemble_independent"])
        self.assertAlmostEqual(sum(audit["family_weights"].values()),1)

    def test_removed_component_cannot_return_through_ensemble_or_default_weight(self):
        weights = self.fusion.MODEL_WEIGHTS.copy()
        weights["elo"] = 0
        self.fusion.set_model_weights(weights)
        res = self.fusion.predict(**_base_kwargs())
        self.assertNotIn("elo",res["component_audit"]["effective_weights"])
        partial = MultiModelFusion({"poisson":1})
        values = partial._weighted_fusion({
            "poisson":{"home_win":.4,"draw":.3,"away_win":.3},
            "unknown":{"home_win":1,"draw":0,"away_win":0}})
        self.assertEqual(values,{"home_win":.4,"draw":.3,"away_win":.3})

    def test_drop_override_renormalizes_all_remaining_weights(self):
        res = self.fusion.predict(**_base_kwargs())
        effective = self.fusion._effective_weights(res["all_models"],{"poisson":0})
        self.assertNotIn("poisson",effective)
        self.assertAlmostEqual(sum(effective.values()),1)
        out = self.fusion._weighted_fusion(res["all_models"],{"poisson":0})
        self.assertAlmostEqual(sum(out.values()),1)

    def test_invalid_weights_cannot_enter_probability_fusion(self):
        for weights in ({"unknown":1},{"elo":-1},{"elo":float("nan")},{"elo":float("inf")}):
            with self.subTest(weights=weights),self.assertRaises(ValueError):
                MultiModelFusion(weights)
        zero = MultiModelFusion({"elo":0})
        self.assertEqual(zero.predict(**_base_kwargs())["model_only"],
                         {"home_win":1/3,"draw":1/3,"away_win":1/3})

    def test_nonfinite_market_and_alpha_are_rejected(self):
        for market,alpha in (({"home_win":float("nan"),"draw":.3,"away_win":.3},.4),
                             ({"home_win":.4,"draw":.3,"away_win":.3},float("nan"))):
            res = self.fusion.predict(market_probs=market,market_alpha=alpha,**_base_kwargs())
            self.assertFalse(res["market_fusion"]["applied"])
            self.assertEqual(res["final"],res["model_only"])

    def test_proxy_xg_and_untrained_rules_are_explicit(self):
        res = self.fusion.predict(xg_input_origin="lambda_proxy",**_base_kwargs())
        audit = res["component_audit"]
        self.assertEqual(audit["xg_input_origin"],"lambda_proxy")
        self.assertEqual(audit["random_forest_algorithm"],"handwritten_sigmoid_score")
        self.assertEqual(audit["logistic_regression_fit"],"fixed_coefficients")

    def test_flat_default_preserves_legacy_probabilities(self):
        flat = self.fusion.predict(**_base_kwargs())
        old = MultiModelFusion(self.fusion.LEGACY_MODEL_WEIGHTS).predict(**_base_kwargs())
        for key in ("home_win", "draw", "away_win"):
            self.assertAlmostEqual(flat["model_only"][key], old["model_only"][key], places=12)
        self.assertNotIn("ensemble", flat["all_models"])

    def test_serie_a_retired_model_is_not_executed_or_returned(self):
        self.fusion.set_model_weights(self.fusion.base_weights_for_league("serie_a"))
        with patch.object(self.fusion.models["logistic_regression"], "predict",
                          side_effect=AssertionError("retired LR")):
            res = self.fusion.predict(**_base_kwargs())
        for name in ("logistic_regression", "ensemble"):
            self.assertNotIn(name, res["all_models"])
            self.assertNotIn(name, res["component_audit"]["effective_weights"])
            self.assertIn(name, res["component_audit"]["disabled_components"])
        self.assertIn("bayesian", res["all_models"])
        self.assertAlmostEqual(sum(res["model_only"].values()), 1)

    def test_switching_leagues_restores_only_that_leagues_active_components(self):
        self.fusion.set_model_weights(self.fusion.base_weights_for_league("serie_a"))
        self.assertNotIn("logistic_regression", self.fusion.predict(**_base_kwargs())["all_models"])
        self.fusion.set_model_weights(self.fusion.base_weights_for_league("premier_league"))
        self.assertIn("logistic_regression", self.fusion.predict(**_base_kwargs())["all_models"])
        self.assertIn("bayesian", self.fusion.predict(**_base_kwargs())["all_models"])
        self.assertNotIn("ensemble", self.fusion.predict(**_base_kwargs())["all_models"])

    def test_validation_failure_keeps_league_retirement_and_resets_previous_weights(self):
        service = _MarketMixin()
        service.model_fusion = self.fusion
        service.model_fusion.set_model_weights({"elo": 1})
        service.weight_adjuster = SimpleNamespace(
            get_adjustment_diagnostics=lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("bad archive")))
        diag = service.apply_dynamic_weights("serie_a", "2026-10-28")
        self.assertIn("error", diag)
        expected = self.fusion.base_weights_for_league("serie_a")
        self.assertEqual(set(service.model_fusion.model_weights), set(expected))
        for name, weight in expected.items():
            self.assertAlmostEqual(service.model_fusion.model_weights[name], weight, places=12)
            if weight == 0:
                self.assertEqual(service.model_fusion.model_weights[name], 0)
        res = service.model_fusion.predict(**_base_kwargs())
        self.assertNotIn("logistic_regression", res["all_models"])
        self.assertIn("bayesian", res["all_models"])
        service.apply_dynamic_weights("la_liga", "2026-10-28")
        self.assertGreater(service.model_fusion.model_weights["logistic_regression"], 0)

class HistoricalRatingCutoffTests(unittest.TestCase):
    def service(self,updated="2026-10-20",processed="2026-10-20"):
        bank = {"serie_a":{"A":{"updated":updated},"B":{"updated":updated}},
                "_processed_matches":{"fixture":processed}}
        service = _LambdaCalibMixin()
        service.rating_service = SimpleNamespace(
            store=SimpleNamespace(load=lambda:bank),
            get_ratings=lambda league,team:{"elo":1600.,"glicko":1590.,"games":10})
        return service

    def test_prior_rating_provenance_is_accepted(self):
        service = self.service()
        result = service._resolve_historical_ratings("serie_a","A","B",match_date="2026-10-21")
        self.assertEqual(result["home"]["elo"],1600.)
        self.assertEqual(service._historical_ratings_diagnostic["reason"],"prior_dates_only")

    def test_future_same_day_and_undated_contributions_are_rejected(self):
        for day in ("2026-10-21","2026-10-22",True,"bad-date"):
            with self.subTest(day=day):
                service = self.service(processed=day)
                self.assertIsNone(service._resolve_historical_ratings(
                    "serie_a","A","B",match_date="2026-10-21"))

    def test_future_or_missing_team_metadata_is_rejected(self):
        for day in ("2026-10-21","",None):
            with self.subTest(day=day):
                service = self.service(updated=day)
                self.assertIsNone(service._resolve_historical_ratings(
                    "serie_a","A","B",match_date="2026-10-21"))


if __name__ == '__main__':
    unittest.main()
