"""逐日研究的时间隔离、低比分守恒、稳定调参及误报统计。"""
from copy import deepcopy
import math
import unittest

from domain.research_draw_models import (
    auc, bounded_rho, describe_arm, distribution, enrich, exact_score_probability,
    fit_score, model_probability, score_lambdas, stable_tune, tune_full, tune_rho,
)
from domain.research_walkforward import fit
import test_research_walkforward
from scripts.research_native_walkforward import queue


class ResearchDrawModelsTest(unittest.TestCase):
    def rows(self):
        document = test_research_walkforward.ResearchWalkforwardTest().history()
        document["dates"] += [{**document["dates"][i % 5], "id": str(i),
            "datetime": f"2026-09-{i:02d} 12:00:00",
            "goals": {"h": str(i % 3), "a": str((i + 1) % 3)}} for i in range(6, 19)]
        finished, rows, _ = queue(document, league="la_liga", cutoff="2026-09-20")
        return finished, [enrich(row, finished) for row in rows]

    def test_enrich_current_and_same_day_results_never_change_features(self):
        finished, rows = self.rows()
        target = rows[-1]
        changed = deepcopy(finished)
        changed[-1]["xg"] = [900., 800.]
        changed[-1]["goals"] = [9, 8]
        changed.append({**changed[-1], "id": "earlier_same_day", "kickoff": "2026-09-18T01:00:00+00:00"})
        actual = enrich(target, changed)
        self.assertEqual(actual["enriched_features"], target["enriched_features"])
        self.assertEqual(actual["denominator_ids"], target["denominator_ids"])
        self.assertLess(actual["feature_max_day"], target["date"])
        self.assertNotIn(target["id"], actual["denominator_ids"])

    def test_enrich_venue_shrink_history_ids_and_league_boundary(self):
        finished, rows = self.rows()
        target = rows[0]
        self.assertEqual(target["enriched_history_ids"]["home"], ["1", "2", "3"])
        self.assertEqual(target["denominator_ids"], ["1", "2", "3"])
        self.assertEqual(len(target["enriched_features"]), 11)
        self.assertAlmostEqual(target["score_offsets"][0], 1.2)
        self.assertAlmostEqual(target["score_offsets"][1], .8)
        with self.assertRaisesRegex(ValueError, "missing_or_cross_league_history"):
            enrich(rows[-1], [{**old, "league": "ligue_1"} for old in finished])

    def test_stable_tune_sparse_defaults_and_prior_cannot_erase_model(self):
        previous = [{"model_prob": [.1, .8, .1], "prior": [.8, .1, .1], "label": 0}
                    for _ in range(12)]
        self.assertEqual(stable_tune(previous[:11])["weight"], 1)
        fitted = stable_tune(previous)
        self.assertGreater(fitted["weight"], .9)
        self.assertEqual(fitted, stable_tune(previous))
        self.assertGreaterEqual(fitted["temperature"], .8)

    def test_enriched_softmax_and_goal_conversion_use_training_only(self):
        _, rows = self.rows()
        model = fit([{**r, "features": r["enriched_features"]} for r in rows[:-1]])
        prob = model_probability(model, rows[-1]["enriched_features"])
        self.assertAlmostEqual(sum(prob), 1)
        self.assertEqual(len(model["means"]), 11)
        score = fit_score(rows[:-1])
        target = deepcopy(rows[-1])
        target["goals"] = [100, 99]
        self.assertEqual(score_lambdas(score, target), score_lambdas(score, rows[-1]))
        self.assertNotIn(target["id"], score["training_ids"])
        self.assertTrue(all(.049 <= lam <= 10 for lam in score_lambdas(score, target)))

    def test_dc_four_cells_preserve_mass_and_poisson_marginals(self):
        for lambdas in ([.3, .6], [1.2, 1.1], [4., 3.], [9.9, 9.8]):
            independent = distribution(lambdas)
            for rho in (-.25, .25):
                correlated = distribution(lambdas, rho)
                self.assertAlmostEqual(sum(correlated["prob"]), 1, places=12)
                self.assertLess(correlated["tail_mass"], 3e-12)
                self.assertTrue(all(p >= 0 for line in correlated["cells"] for p in line))
                for side in (0, 1):
                    def marginal(d):
                        c = d["cells"]
                        return [sum(line) for line in c] if side == 0 else [
                            sum(line[j] for line in c) for j in range(len(c[0]))]
                    for a, b in zip(marginal(independent), marginal(correlated)):
                        self.assertAlmostEqual(a, b, places=12)

    def test_dc_negative_rho_changes_only_four_low_cells_and_exact_probability(self):
        independent, correlated = distribution([1.2, 1.1]), distribution([1.2, 1.1], -.1)
        self.assertGreater(correlated["low_draw_prob"], independent["low_draw_prob"])
        self.assertLess(correlated["cells"][0][1], independent["cells"][0][1])
        self.assertEqual(correlated["cells"][2][2], independent["cells"][2][2])
        self.assertAlmostEqual(correlated["cells"][1][1],
                               exact_score_probability([1.2, 1.1], [1, 1], -.1), places=14)

    def test_bounded_rho_rejects_invalid_and_keeps_all_low_cells_positive(self):
        for lambdas in ([.1, .1], [5., 4.]):
            for rho in (-10, 10):
                r = bounded_rho(lambdas, rho)
                self.assertTrue(all(exact_score_probability(lambdas, goals, r) > 0
                                    for goals in ([0, 0], [0, 1], [1, 0], [1, 1])))
        for lambdas in ([0., 1.], [math.nan, 1.], [-1., 1.]):
            with self.assertRaisesRegex(ValueError, "invalid_score_parameters"):
                bounded_rho(lambdas, 0)

    def test_rho_uses_past_score_likelihood_and_can_select_either_sign(self):
        previous = [{"lambdas": [1., 1.], "goals": [1, 1]} for _ in range(24)]
        self.assertEqual(tune_rho(previous[:23])["rho"], 0)
        self.assertLess(tune_rho(previous)["rho"], 0)
        self.assertGreater(tune_rho([{**r, "goals": [0, 1]} for r in previous])["rho"], 0)
        self.assertLess(abs(tune_rho(previous)["rho"]), .25)

    def test_full_blend_sparse_default_and_proper_loss_tuning(self):
        previous = [{"dc_prob": [.8, .1, .1], "feature_prob": [.1, .8, .1], "label": 0}
                    for _ in range(24)]
        self.assertEqual(tune_full(previous[:23]), .5)
        self.assertGreater(tune_full(previous), .5)
        self.assertLess(tune_full(previous), 1)

    def test_describe_arm_draw_false_positives_and_tied_auc(self):
        rows = [{"label": label, "goals": [1, 1], "arms": {"test": {"prob": p}}}
                for label, p in [(1, [.1, .8, .1]), (0, [.1, .8, .1]),
                                 (1, [.8, .1, .1]), (2, [.1, .1, .8])]]
        result = describe_arm(rows, "test")
        self.assertEqual((result["draw_tp"], result["draw_fp"], result["draw_fn"]), (1, 1, 1))
        self.assertEqual(result["draw_precision"], .5)
        self.assertEqual(result["draw_auc"], .5)
        self.assertEqual(result["draw_average_precision"], .5)
        self.assertEqual(auc([{"p": .3, "y": i % 2} for i in range(4)], "p", lambda r: r["y"]), .5)


if __name__ == "__main__":
    unittest.main()
