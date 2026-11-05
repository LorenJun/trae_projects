"""Synthetic chronological fixtures verify gates, not real-world model gains."""

from copy import deepcopy
from datetime import date, timedelta
import unittest

from domain.fusion_learning import (
    fit_convex_weights, load_fusion_records, mixture, paired_quality, validated_fusion_weights,
)


def frozen_archive(count=120):
    archive = {}
    for i in range(count):
        day = (date(2026, 5, 1) + timedelta(days=i//5)).isoformat()
        archive[str(i)] = {
            "league": "serie_a", "match_date": day, "actual_winner": "home",
            "prematch_prediction": {
                "evidence_schema": 1,
                "generated_at": day+"T18:00:00+08:00",
                "recorded_at": day+"T18:01:00+08:00",
                "kickoff_at": day+"T20:00:00+08:00",
                "market_quality_gate": {"passed": True},
                "model_predictions": {
                    "elo": {"home_win": .8, "draw": .1, "away_win": .1},
                    "poisson": {"home_win": .34, "draw": .33, "away_win": .33},
                },
                "model_fusion_analysis": {
                    "stage1_model_only": {"home_win": .45, "draw": .275, "away_win": .275},
                    "stage2_market_fusion": {"market_probs": {
                        "home_win": .5, "draw": .25, "away_win": .25}},
                },
            },
        }
    return archive


class TestFusionLearning(unittest.TestCase):
    prior = {"elo": .5, "poisson": .45, "ensemble": .05}

    def test_empty_fit_keeps_prior(self):
        self.assertEqual(fit_convex_weights([], {"elo": 1}), {"elo": 1})

    def test_fit_uses_labels_and_stays_on_simplex(self):
        rows = [{"models": {"elo":[.8,.1,.1],"poisson":[.34,.33,.33]}, "actual":0} for _ in range(20)]
        fitted = fit_convex_weights(rows, {"elo": .5, "poisson": .5})
        self.assertGreater(fitted["elo"], .5)
        self.assertAlmostEqual(sum(fitted.values()), 1)
        self.assertGreaterEqual(fitted["poisson"], .25)
        reversed_rows = deepcopy(rows)
        for row in reversed_rows:
            row["actual"] = 2
        self.assertLess(fit_convex_weights(reversed_rows, {"elo":.5,"poisson":.5})["elo"], .5)

    def test_mixture_probabilities(self):
        self.assertEqual(mixture({"a":.25,"b":.75}, {"a":[1,0,0],"b":[0,1,0]}), [.25,.75,0])

    def test_quality_rejects_one_day_and_accepts_consistent_days(self):
        rows = [("2026-05-01", [.4,.3,.3], [.6,.2,.2], 0)]*100
        self.assertFalse(paired_quality(rows)["passed"])
        rows = [(str(i), [.4,.3,.3], [.6,.2,.2], 0) for i in range(10)]
        self.assertTrue(paired_quality(rows)["passed"])
        self.assertFalse(paired_quality([])["passed"])

    def test_more_hits_cannot_hide_bad_probability_loss(self):
        rows = [(str(i), [.4,.3,.3], [.34,.33,.33], 0) for i in range(10)]
        result = paired_quality(rows)
        self.assertFalse(result["passed"])
        self.assertEqual(result["top1_hits_delta"], 0)
        self.assertGreater(result["nll_delta"], 0)

    def test_small_certified_sample_cannot_authorize_weights(self):
        weights, diag = validated_fusion_weights(
            frozen_archive(40), league="serie_a", cutoff="2026-06-01", base_weights=self.prior)
        self.assertIsNone(weights)
        self.assertEqual(diag["sample_count"], 40)
        self.assertFalse(diag["enabled"])

    def test_expanding_fit_never_includes_same_day_and_flattens_ensemble(self):
        weights, diag = validated_fusion_weights(
            frozen_archive(), league="serie_a", cutoff="2026-06-01", base_weights=self.prior)
        self.assertTrue(diag["enabled"])
        self.assertEqual(weights["ensemble"], 0)
        self.assertGreater(weights["elo"], .5)
        self.assertAlmostEqual(sum(weights.values()), 1)
        self.assertEqual(diag["expanding_folds"][0]["training_samples"], 60)
        self.assertEqual(diag["expanding_folds"][0]["validation_samples"], 5)
        self.assertEqual(diag["expanding_folds"][0]["date"], "2026-05-13")

    def test_mutable_predictions_and_current_day_do_not_train(self):
        archive = frozen_archive()
        original, _ = load_fusion_records(archive, "serie_a", "2026-05-13", ("elo","poisson"))
        self.assertEqual(len(original), 60)
        for entry in archive.values():
            entry["full_prediction"] = {"model_predictions":{"elo":{"home_win":1,"draw":0,"away_win":0}}}
            if entry["match_date"] >= "2026-05-13":
                entry["prematch_prediction"]["model_predictions"]["elo"] = {"home_win":0,"draw":0,"away_win":1}
        self.assertEqual(original, load_fusion_records(archive,"serie_a","2026-05-13",("elo","poisson"))[0])

    def test_missing_component_or_postkickoff_cannot_train(self):
        archive = frozen_archive()
        archive["0"]["prematch_prediction"]["model_predictions"].pop("elo")
        archive["1"]["prematch_prediction"]["recorded_at"] = "2026-05-01T20:01:00+08:00"
        archive["2"]["league"] = "la_liga"
        records, excluded = load_fusion_records(archive,"serie_a","2026-06-01",("elo","poisson"))
        self.assertEqual(len(records),117)
        self.assertEqual(excluded["post_kickoff"],1)

    def test_stronger_market_blocks_weaker_fusion_even_if_it_beats_old_model(self):
        archive = frozen_archive()
        for entry in archive.values():
            entry["prematch_prediction"]["model_fusion_analysis"]["stage2_market_fusion"]["market_probs"] = {
                "home_win":.9,"draw":.05,"away_win":.05}
        weights, diag = validated_fusion_weights(
            archive,league="serie_a",cutoff="2026-06-01",base_weights=self.prior)
        self.assertIsNone(weights)
        self.assertTrue(diag["fusion_baseline_validation"]["passed"])
        self.assertFalse(diag["market_baseline_validation"]["passed"])

    def test_holdout_failures_block_historical_fit(self):
        archive = frozen_archive()
        for i in range(60,120):
            archive[str(i)]["actual_winner"] = "away"
        weights, diag = validated_fusion_weights(
            archive,league="serie_a",cutoff="2026-06-01",base_weights=self.prior)
        self.assertIsNone(weights)
        self.assertFalse(diag["enabled"])


if __name__ == "__main__":
    unittest.main()
