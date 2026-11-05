"""冻结证据、逐日验收与默认权重保护的集成回归（合成样本不代表实战收益）。"""

from copy import deepcopy
from datetime import date, timedelta
import tempfile
import unittest
from unittest.mock import patch

from domain.model_validation import build_model_evaluation
from domain.lineup_quality import assess_lineup, lineup_reference_time
from enhanced_prediction_workflow import DynamicWeightAdjuster, MultiModelFusion
from storage.archive import PredictionArchiveStore


def archive_fixture():
    archive = {}
    baseline = {"home_win": .4, "draw": .3, "away_win": .3}
    improved = {"home_win": .6, "draw": .2, "away_win": .2}
    for index in range(40):
        day = (date(2026, 10, 1) + timedelta(days=index // 10)).isoformat()
        archive[str(index)] = {
            "league": "serie_a", "match_date": day, "actual_winner": "home",
            "prematch_prediction": {
                "evidence_schema": 1, "generated_at": f"{day}T18:00:00+08:00",
                "recorded_at": f"{day}T18:01:00+08:00", "kickoff_at": f"{day}T20:00:00+08:00",
                "market_quality_gate": {"passed": True},
                "final_probabilities": improved, "model_predictions": {"elo": improved},
                "model_fusion_analysis": {"stage2_market_fusion": {"market_probs": baseline}},
                "lightweight_adjustment_audit": {
                    "entries": [{"stage": "handicap", "before": baseline, "candidate": improved}]
                },
            },
        }
    return archive


class TestModelValidation(unittest.TestCase):
    def test_historical_lineup_reference_rejects_later_captured_data(self):
        reference = lineup_reference_time("2020-10-01", "2026-10-23T20:00:00+08:00")
        self.assertEqual(reference, "2020-10-01T00:00:00+08:00")
        quality = assess_lineup({
            "found": True, "confirmed": True, "match_id": "one",
            "captured_at": "2026-10-23T19:00:00+08:00",
        }, as_of_time=reference, match_id="one")
        self.assertFalse(quality["allowed"])
        self.assertEqual(quality["reason"], "future_lineup")

    def test_measured_pair_requires_improvement_in_both_prior_windows(self):
        evidence = build_model_evaluation(archive_fixture(), before_date="2026-10-05")
        league = evidence["by_league"]["serie_a"]
        validation = league["model_validation"]["elo"]
        self.assertEqual(evidence["certified_sample_count"], 40)
        self.assertTrue(validation["enabled"])
        self.assertEqual(validation["train"]["sample_count"], 20)
        self.assertEqual(validation["holdout"]["sample_count"], 20)
        self.assertLess(validation["holdout"]["brier_delta"], 0)
        self.assertTrue(league["lightweight_stages"]["handicap"]["enabled"])

    def test_same_day_and_postkickoff_and_mutable_fields_do_not_train(self):
        archive = archive_fixture()
        original = build_model_evaluation(archive, before_date="2026-10-04")
        self.assertEqual(original["certified_sample_count"], 30)
        for entry in archive.values():
            entry["full_prediction"] = {
                "model_predictions": {"elo": {"home_win": 1., "draw": 0., "away_win": 0.}}
            }
        self.assertEqual(original, build_model_evaluation(archive, before_date="2026-10-04"))
        archive["0"]["prematch_prediction"]["recorded_at"] = "2026-10-01T20:01:00+08:00"
        evidence = build_model_evaluation(archive, before_date="2026-10-04")
        self.assertEqual(evidence["certified_sample_count"], 29)
        self.assertEqual(evidence["excluded_evidence"]["post_kickoff"], 1)
        self.assertFalse(evidence["by_league"]["serie_a"]["model_validation"]["elo"]["enabled"])

    def test_holdout_regression_blocks_training_improvement(self):
        archive = archive_fixture()
        for index in range(20, 40):
            version = archive[str(index)]["prematch_prediction"]
            version["model_predictions"]["elo"] = {"home_win": .1, "draw": .4, "away_win": .5}
        result = build_model_evaluation(archive, before_date="2026-10-05")
        validation = result["by_league"]["serie_a"]["model_validation"]["elo"]
        self.assertLess(validation["train"]["nll_delta"], 0)
        self.assertGreater(validation["holdout"]["nll_delta"], 0)
        self.assertFalse(validation["enabled"])

    def test_one_day_cannot_authorize_even_with_large_sample(self):
        archive = archive_fixture()
        for entry in archive.values():
            entry["match_date"] = "2026-10-01"
            version = entry["prematch_prediction"]
            for key in ("generated_at", "recorded_at", "kickoff_at"):
                version[key] = "2026-10-01" + version[key][10:]
        result = build_model_evaluation(archive, before_date="2026-10-05")
        self.assertFalse(result["by_league"]["serie_a"]["model_validation"]["elo"]["enabled"])

    def test_malformed_and_nonfinite_market_cannot_fabricate_metrics(self):
        entry = deepcopy(archive_fixture()["0"])
        version = entry["prematch_prediction"]
        version["model_fusion_analysis"] = []
        version["model_predictions"] = []
        version["market_snapshot"] = {"欧赔": {"final": {"home": float("inf"), "draw": 3, "away": 4}}}
        version["lightweight_adjustment_audit"]["entries"] = [None, {}]
        result = build_model_evaluation({"bad": None, "one": entry}, before_date="2026-10-05")
        self.assertEqual(result["excluded_evidence"]["invalid_record"], 1)
        self.assertEqual(result["excluded_evidence"]["invalid_stage"], 2)
        self.assertNotIn("market", result["by_league"]["serie_a"]["models"])

    def test_weights_without_cutoff_ignore_legacy_heuristics(self):
        adjuster = DynamicWeightAdjuster("/nonexistent/accuracy_stats.json")
        adjuster.accuracy_history = {"by_league": {"serie_a": {
            "total_predictions": 500, "model_accuracy": {"elo": 1, "poisson": 0},
            "confidence_adjustment": .08, "league_weight_factor": 2,
        }}}
        baseline = MultiModelFusion.base_weights_for_league("serie_a")
        self.assertEqual(adjuster.get_adjusted_weights("serie_a"), baseline)
        diagnostics = adjuster.get_adjustment_diagnostics("serie_a")
        self.assertFalse(diagnostics["has_enough_samples"])
        self.assertEqual(diagnostics["confidence_adjustment"], 0)
        self.assertEqual(diagnostics["league_weight_factor"], 1)
        self.assertEqual(diagnostics["league_total_predictions"], 0)
        self.assertEqual(diagnostics["legacy_total_predictions_diagnostic_only"], 500)

    def test_single_component_accuracy_cannot_authorize_conditional_fusion_weights(self):
        with tempfile.TemporaryDirectory() as root:
            store = PredictionArchiveStore(root)
            store.save(archive_fixture())
            adjuster = DynamicWeightAdjuster(str(store.path.with_name("accuracy_stats.json")))
            baseline = MultiModelFusion.base_weights_for_league("serie_a")
            early = adjuster.get_adjusted_weights("serie_a", match_date="2026-10-03")
            self.assertEqual(set(early), set(baseline))
            for name, weight in baseline.items():
                self.assertAlmostEqual(early[name], weight, places=12)
                if weight == 0:
                    self.assertEqual(early[name], 0)
            diag = adjuster.get_adjustment_diagnostics("serie_a", match_date="2026-10-05")
            self.assertFalse(diag["has_enough_samples"])
            self.assertEqual(set(diag["final_weights"]), set(baseline))
            for name, weight in baseline.items():
                self.assertAlmostEqual(diag["final_weights"][name], weight, places=12)
                if weight == 0:
                    self.assertEqual(diag["final_weights"][name], 0)
            self.assertEqual(diag["conditional_fusion_learning"]["sample_count"], 0)
            self.assertTrue(diag["measured_model_validation"]["elo"]["enabled"])

    def test_historical_training_cannot_restore_retired_models(self):
        with tempfile.TemporaryDirectory() as root:
            store = PredictionArchiveStore(root)
            store.save(archive_fixture())
            adjuster = DynamicWeightAdjuster(str(store.path.with_name("accuracy_stats.json")))
            stale = {"elo": .25, "logistic_regression": .25, "bayesian": .25, "ensemble": .25}
            with patch("domain.fusion_learning.validated_fusion_weights",
                       return_value=(stale, {"enabled": True})):
                weights = adjuster.get_adjusted_weights("serie_a", "2026-10-05")
            self.assertEqual(weights["elo"], .5)
            for name in ("logistic_regression", "ensemble"):
                self.assertEqual(weights[name], 0)
            self.assertGreater(weights["bayesian"], 0)

    def test_retirement_is_explicit_and_does_not_claim_certified_gain(self):
        adjuster = DynamicWeightAdjuster("/nonexistent/accuracy_stats.json")
        diag = adjuster.get_adjustment_diagnostics("serie_a")
        self.assertEqual(set(diag["retired_components"]), {"ensemble", "logistic_regression"})
        self.assertFalse(diag["retirement_is_certified_gain"])
        self.assertFalse(diag["has_enough_samples"])
        self.assertEqual(adjuster.get_adjusted_weights("la_liga"),
                         MultiModelFusion.base_weights_for_league("la_liga"))


if __name__ == "__main__":
    unittest.main()
