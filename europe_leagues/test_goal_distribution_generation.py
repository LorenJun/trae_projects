"""生成层守恒、尾部支持与独立赛前均值契约。"""

from copy import deepcopy
import unittest

from ml_prediction_models import DixonColesModel, PoissonModel
import test_ou_goal_calibration


class TestGoalDistributionGeneration(unittest.TestCase):
    def test_full_poisson_support_preserves_both_means_and_total_mass(self):
        for h, a in ((1.2, .8), (4.5, 2.2), (8., 3.)):
            with self.subTest(h=h, a=a):
                result = PoissonModel().predict_score_probability(h, a)
                scores = result["score_probs"]
                self.assertAlmostEqual(sum(scores.values()), 1, places=10)
                self.assertAlmostEqual(sum(int(s.split("-")[0])*p for s, p in scores.items()), h, places=9)
                self.assertAlmostEqual(sum(int(s.split("-")[1])*p for s, p in scores.items()), a, places=9)
                self.assertIn("7-0", scores)

    def test_dc_nonnegative_rho_bound_preserves_means_instead_of_clipping_cells(self):
        for rho in (-.8, .8):
            with self.subTest(rho=rho):
                scores = DixonColesModel(rho=rho).predict_with_dixon_coles(4., 2.)["score_probs"]
                self.assertTrue(all(p >= 0 for p in scores.values()))
                self.assertAlmostEqual(sum(scores.values()), 1, places=10)
                self.assertAlmostEqual(sum(int(s.split("-")[0])*p for s, p in scores.items()), 4, places=9)
                self.assertAlmostEqual(sum(int(s.split("-")[1])*p for s, p in scores.items()), 2, places=9)

    def test_independent_poisson_total_marginal_matches_ou_distribution(self):
        from domain.actuarial_calibration import poisson_mass
        scores = PoissonModel().predict_score_probability(4.5, 2.2)["score_probs"]
        marginal = {}
        for s, p in scores.items():
            g = sum(map(int, s.split("-")))
            marginal[g] = marginal.get(g, 0) + p
        for g, p in poisson_mass(6.7).items():
            self.assertAlmostEqual(marginal.get(g, 0), p, places=10)

    def fixture(self):
        f = test_ou_goal_calibration.TestOUGoalCalibration()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.context["goal_generation"] = {
            "source": "pre_market_team_lambda",
            "home_lambda": 1.6, "away_lambda": 1.,
            "history_cutoff_exclusive": "2026-10-01",
            "market_adjustments_included": False,
            "league_learning_included": False,
        }
        return f

    def test_ou_mean_does_not_reuse_downstream_market_or_learning_inflation(self):
        f = self.fixture()
        low = f.calibrate(total=1.5)
        high = f.calibrate(total=5.)
        self.assertAlmostEqual(sum(low[:2]), sum(high[:2]), places=10)
        self.assertEqual(low[2]["independent_team_total"], 2.6)
        self.assertEqual(high[2]["excluded_downstream_total"], 5.)
        self.assertEqual(high[2]["model_source"], "pre_market_team_lambda")

    def test_unverified_or_same_day_source_cannot_create_model_residual(self):
        f = self.fixture()
        for key, value in (("history_cutoff_exclusive", "2026-10-02"),
                           ("market_adjustments_included", True),
                           ("league_learning_included", True),
                           ("home_lambda", float("nan"))):
            with self.subTest(key=key):
                context = deepcopy(f.context)
                context["goal_generation"][key] = value
                h, a, diag = f.calibrate(context=context)
                self.assertEqual(diag["market_weight"], 1.)
                self.assertAlmostEqual(h + a, diag["market_total"], places=10)

    def test_source_requires_both_teams_dated_before_cutoff(self):
        f = self.fixture()
        f.context["attack_defense_evidence"]["home"]["latest_history_date"] = "2026-10-01"
        h, a, diag = f.calibrate()
        self.assertEqual(diag["team_sample_size"], 0)
        self.assertEqual(diag["market_weight"], 1.)
        self.assertAlmostEqual(h+a, diag["market_total"], places=10)

    def test_other_leagues_keep_their_own_calibrated_lambda_source(self):
        f = self.fixture()
        for league in ("serie_a", "bundesliga", "ligue_1"):
            with self.subTest(league=league):
                h, a, diag = f.calibrate(total=3.4, league=league)
                self.assertEqual(diag["model_source"], "caller_lambda_unverified")
                self.assertAlmostEqual(diag["baseline_corrected_total"], 3.4, places=10)
                self.assertAlmostEqual(h+a, 3.4*2/3 + diag["market_total"]/3, places=10)
