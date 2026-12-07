"""赛前版本、别名合并和模型诊断回归。"""

from copy import deepcopy
import tempfile
import unittest

from domain.prediction_evidence import (
    build_diagnostics,
    certified_prediction,
    historical_eligibility,
    prematch_status,
    probabilities,
)
from result_manager import ResultManager


class TestPredictionEvidence(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.manager = ResultManager(self.temp.name)
        self.version = {
            "evidence_schema": 1,
            "generated_at": "2026-10-17T19:00:00",
            "recorded_at": "2026-10-17T19:01:00",
            "kickoff_at": "2026-10-17T20:00:00",
            "market_quality_gate": {"passed": True},
            "final_probabilities": {"home_win": .6, "draw": .2, "away_win": .2},
            "top_scores": [["1-0", .3], ["2-0", .2]],
            "over_under": {"line": 2.25, "over": .6, "under": .4},
        }

    def sample(self, version=None):
        return {
            "league": "serie_a",
            "match_date": "2026-10-17",
            "actual_score": "1-0",
            "actual_winner": "home",
            "predicted_winner": "home",
            "prematch_prediction": deepcopy(self.version if version is None else version),
        }

    def test_certified_prediction_requires_generated_recorded_kickoff_order(self):
        cases = [
            ("2026-10-17T19:00:00", "2026-10-17T19:00:00", "verified_prematch"),
            ("2026-10-17T19:00:00", "2026-10-17T19:01:00", "verified_prematch"),
            ("2026-10-17T19:02:00", "2026-10-17T19:01:00", "invalid_time_order"),
            ("2026-10-17T19:00:00", "2026-10-17T20:00:00", "post_kickoff"),
            ("2026-10-17T20:00:00", "2026-10-17T20:00:00", "post_kickoff"),
            ("2026-10-17T20:01:00", "2026-10-17T20:02:00", "post_kickoff"),
        ]
        for generated, recorded, expected in cases:
            with self.subTest(generated=generated, recorded=recorded):
                sample = self.sample()
                version = sample["prematch_prediction"]
                version.update(generated_at=generated, recorded_at=recorded)
                prediction, status = certified_prediction(sample)
                self.assertEqual(status, expected)
                if expected == "verified_prematch":
                    self.assertIs(prediction, version)
                else:
                    self.assertIsNone(prediction)

    def test_certified_prediction_uses_beijing_match_date_and_strict_cutoff(self):
        sample = self.sample()
        sample["match_date"] = "2026-10-18"
        sample["prematch_prediction"].update(
            generated_at="2026-10-17T15:00:00+00:00",
            recorded_at="2026-10-17T15:01:00+00:00",
            kickoff_at="2026-10-17T16:30:00+00:00",
        )
        prediction, status = certified_prediction(sample, before_date="2026-10-19")
        self.assertIs(prediction, sample["prematch_prediction"])
        self.assertEqual(status, "verified_prematch")
        for cutoff in ("2026-10-18", "2026-10-17"):
            with self.subTest(cutoff=cutoff):
                self.assertEqual(
                    certified_prediction(sample, before_date=cutoff),
                    (None, "on_or_after_cutoff"),
                )
        self.assertEqual(
            certified_prediction(sample, before_date="not-a-date"),
            (None, "invalid_cutoff"),
        )
        for match_date in ("2026-10-17", "", None):
            with self.subTest(match_date=match_date):
                sample["match_date"] = match_date
                self.assertEqual(
                    certified_prediction(sample), (None, "match_date_mismatch")
                )

    def test_certified_prediction_rejects_identity_conflicts_and_malformed_versions(self):
        sample = self.sample()
        sample["identity_conflicts"] = ["conflicting score"]
        self.assertEqual(certified_prediction(sample), (None, "identity_conflict"))
        for entry in (None, [], "malformed"):
            with self.subTest(entry=entry):
                self.assertEqual(certified_prediction(entry), (None, "identity_conflict"))
        for version in (None, [], "malformed", {}, {"evidence_schema": 0}):
            with self.subTest(version=version):
                sample = self.sample()
                sample["prematch_prediction"] = version
                self.assertEqual(certified_prediction(sample), (None, "unverified_legacy"))

    def test_historical_quarantine_is_a_hard_training_gate(self):
        cases = (
            ({"historical_eligibility": "quarantined",
              "historical_quarantine_reason": "unknown_prediction_time"},
             "unknown_prediction_time"),
            ({"prediction_storage_status": "blocked_shadow_prediction"},
             "blocked_shadow_prediction"),
            ({"market_quality_status": "incomplete_three_market"},
             "incomplete_three_market"),
            ({"market_identity_status": "quarantined",
              "market_quarantine_reason": "external_match_id_fixture_mismatch"},
             "external_match_id_fixture_mismatch"),
            ({"status": "quarantined"}, "quarantined_result"),
            ({"identity_repair_status": "quarantined_missing_identity"},
             "quarantined_missing_identity"),
        )
        for metadata, expected in cases:
            with self.subTest(metadata=metadata):
                sample = self.sample()
                sample.update(metadata)
                self.assertEqual(historical_eligibility(sample), (False, expected))
                self.assertEqual(certified_prediction(sample), (None, expected))

        one_stable_identity = self.sample()
        one_stable_identity.update(
            identity_repair_status="quarantined_missing_identity",
            identity_quarantine_reason="missing:external_match_id",
            teams_match_id="serie_a_20261017_A_B",
        )
        self.assertEqual(
            historical_eligibility(one_stable_identity), (True, "eligible")
        )

    def test_certified_prediction_gate_requires_dict_and_literal_true(self):
        for gate in (None, [], True, "passed", {}, {"passed": False},
                     {"passed": 1}, {"passed": "true"}):
            with self.subTest(gate=gate):
                sample = self.sample()
                sample["prematch_prediction"]["market_quality_gate"] = gate
                sample["market_quality_gate"] = {"passed": True}
                self.assertEqual(
                    certified_prediction(sample), (None, "prematch_missing_market_gate")
                )

    def test_certified_prediction_never_backfills_from_mutable_full_prediction(self):
        for missing in ("prematch_prediction", "generated_at", "recorded_at",
                        "kickoff_at", "market_quality_gate"):
            with self.subTest(missing=missing):
                sample = self.sample()
                sample.update(deepcopy(self.version))
                sample["full_prediction"] = deepcopy(self.version)
                sample["original_prediction"] = deepcopy(self.version)
                if missing == "prematch_prediction":
                    sample.pop(missing)
                    expected = "unverified_legacy"
                else:
                    sample["prematch_prediction"].pop(missing)
                    expected = (
                        "prematch_missing_market_gate"
                        if missing == "market_quality_gate" else "missing_time"
                    )
                self.assertEqual(certified_prediction(sample), (None, expected))
                result = build_diagnostics({"one": sample}, as_of_date="2026-10-18")
                self.assertEqual(result["evidence_status"], {expected: 1})
                self.assertEqual(result["by_league"]["serie_a"]["certified_models"], {})

    def test_diagnostics_uses_certification_for_rejected_records(self):
        samples = {}
        for name, field, value in (
            ("order", "generated_at", "2026-10-17T19:02:00"),
            ("late", "recorded_at", "2026-10-17T20:00:00"),
            ("gate", "market_quality_gate", {"passed": 1}),
            ("date", "kickoff_at", "2026-10-18T20:00:00"),
        ):
            samples[name] = self.sample()
            samples[name]["prematch_prediction"][field] = value
        samples["conflict"] = self.sample()
        samples["conflict"]["identity_conflicts"] = ["different match"]
        expected = {}
        for sample in samples.values():
            version, status = certified_prediction(sample, before_date="2026-10-19")
            self.assertIsNone(version)
            expected[status] = expected.get(status, 0) + 1
        result = build_diagnostics(samples, as_of_date="2026-10-19")
        self.assertEqual(result["evidence_status"], expected)
        league = result["by_league"]["serie_a"]
        self.assertEqual(league["settled_samples"], 5)
        self.assertEqual(league["certified_models"], {})
        self.assertEqual(league["paired_baseline_to_final"], {})
        self.assertEqual(league["daily_validation"], [])
        self.assertEqual(result["identity_audit"], [["different match"]])

    def test_diagnostics_skips_malformed_records_unsettled_and_same_day(self):
        samples = {"valid": self.sample(), "none": None, "list": [], "text": "bad"}
        samples["unsettled"] = self.sample()
        samples["unsettled"]["actual_winner"] = "unknown"
        samples["same_day"] = self.sample()
        samples["same_day"]["match_date"] = "2026-10-18"
        result = build_diagnostics(samples, as_of_date="2026-10-18")
        self.assertEqual(
            result["evidence_status"], {"verified_prematch": 1, "invalid_record": 3}
        )
        league = result["by_league"]["serie_a"]
        self.assertEqual(league["settled_samples"], 1)
        self.assertEqual(league["certified_models"]["final"]["sample_count"], 1)
        self.assertFalse(result["weight_changes_applied"])

    def test_diagnostics_invalid_probabilities_cannot_use_mutable_fallback(self):
        invalid = [
            None, [], {}, {"home_win": .6, "draw": .4},
            {"home_win": float("nan"), "draw": .2, "away_win": .2},
            {"home_win": float("inf"), "draw": .2, "away_win": .2},
            {"home_win": -.1, "draw": .5, "away_win": .6},
            {"home_win": 1.1, "draw": 0, "away_win": 0},
            {"home_win": .2, "draw": .2, "away_win": .2},
            {"home_win": "bad", "draw": .2, "away_win": .2},
        ]
        for value in invalid:
            with self.subTest(probabilities=value):
                self.assertIsNone(probabilities(value))
                sample = self.sample()
                version = sample["prematch_prediction"]
                version["final_probabilities"] = value
                version["model_predictions"] = {
                    "elo": deepcopy(self.version["final_probabilities"]),
                    "invalid": value,
                }
                sample["final_probabilities"] = deepcopy(self.version["final_probabilities"])
                sample["full_prediction"] = deepcopy(self.version)
                result = build_diagnostics({"one": sample}, as_of_date="2026-10-18")
                league = result["by_league"]["serie_a"]
                self.assertEqual(set(league["certified_models"]), {"elo"})
                self.assertEqual(league["paired_baseline_to_final"], {})
                self.assertEqual(league["daily_validation"], [])

    def test_diagnostics_frozen_fields_cannot_be_polluted_by_mutable_replay(self):
        sample = self.sample()
        version = sample["prematch_prediction"]
        baseline = {"home_win": .2, "draw": .2, "away_win": .6}
        version["model_predictions"] = {"elo": baseline}
        version["model_fusion_analysis"] = {
            "stage1_model_only": baseline,
            "stage2_market_fusion": {"market_probs": baseline},
            "final": self.version["final_probabilities"],
        }
        version["adjustment_ledger"] = {"entries": [{
            "stage": "market", "before": baseline,
            "after": self.version["final_probabilities"], "accepted": True,
        }]}
        frozen = deepcopy(version)
        expected = build_diagnostics({"one": sample}, as_of_date="2026-10-18")
        replay = deepcopy(version)
        replay.update(
            final_probabilities=baseline, model_predictions={"replay_only": baseline},
            top_scores=[["0-1", .9]],
            over_under={"line": .5, "over": .1, "under": .9},
            model_fusion_analysis={}, adjustment_ledger={},
            market_quality_gate={"passed": False},
        )
        sample.update(deepcopy(replay))
        for field in ("full_prediction", "original_prediction", "postmatch_prediction"):
            sample[field] = deepcopy(replay)
        actual = build_diagnostics({"one": sample}, as_of_date="2026-10-18")
        self.assertEqual(actual, expected)
        self.assertEqual(version, frozen)
        league = actual["by_league"]["serie_a"]
        self.assertEqual(league["certified_models"]["final"]["top1_hits"], 1)
        self.assertEqual(league["paired_baseline_to_final"]["elo"]["top1_delta_points"], 100)
        self.assertEqual(league["stage_local_changes"]["market"]["top1_delta_points"], 100)
        self.assertEqual(league["certified_score_top3"], {"sample_count": 1, "hits": 1})
        self.assertEqual(league["certified_ou_settlement"], {"loss": 1})

    def test_time_requires_recorded_before_kickoff(self):
        self.assertEqual(prematch_status(self.version), "verified_prematch")
        self.version["recorded_at"] = self.version["kickoff_at"]
        self.assertEqual(prematch_status(self.version), "post_kickoff")
        self.version["recorded_at"] = "2026-10-17T11:01:00+00:00"
        self.assertEqual(prematch_status(self.version), "verified_prematch")
        self.version.pop("generated_at")
        self.assertEqual(prematch_status(self.version), "missing_time")
        self.assertEqual(prematch_status({"as_of_time": "2026-10-17T19:00"}), "unverified_legacy")

    def test_probability_rejects_missing_and_nonfinite(self):
        self.assertIsNone(probabilities({"home_win": .6, "draw": .4}))
        self.assertIsNone(probabilities({"home_win": float("nan"), "draw": .2, "away_win": .2}))

    def test_diagnostics_pairs_same_matches_and_quarter_settlement(self):
        version = deepcopy(self.version)
        version["model_predictions"] = {
            "elo": {"home_win": .2, "draw": .2, "away_win": .6}
        }
        samples = {
            "one": {"league": "serie_a", "match_date": "2026-10-17", "actual_score": "1-1",
                    "actual_winner": "draw", "predicted_winner": "home", "prematch_prediction": version},
            "old": {"league": "serie_a", "match_date": "2026-10-16", "actual_winner": "home",
                    "predicted_winner": "away"},
        }
        result = build_diagnostics(samples, as_of_date="2026-10-18")
        league = result["by_league"]["serie_a"]
        self.assertEqual(result["evidence_status"]["unverified_legacy"], 1)
        self.assertEqual(league["certified_models"]["elo"]["sample_count"], 1)
        self.assertEqual(league["paired_baseline_to_final"]["elo"]["before"]["sample_count"], 1)
        self.assertEqual(league["certified_ou_settlement"], {"half_loss": 1})
        self.assertEqual(league["daily_validation"][0]["prior_sample_count"], 0)
        earlier = build_diagnostics(samples, as_of_date="2026-10-17")
        self.assertEqual(earlier["evidence_status"], {"unverified_legacy": 1})

    def test_save_keeps_models_and_freezes_prematch_on_postmatch(self):
        future = {
            "match_id": "12345678", "home_team": "A", "away_team": "B",
            "match_date": "2099-10-17", "match_time": "20:00",
            "timestamp": "2026-10-17T19:00",
            "prediction": "主胜", "confidence": .6,
            "final_probabilities": self.version["final_probabilities"],
            "top_scores": [["1-0", .3]],
            "model_predictions": {"elo": self.version["final_probabilities"]},
            "market_quality_gate": {"passed": True},
        }
        self.manager.save_prediction_from_enhanced(future, "friendly")
        first = self.manager._load_prediction_archive()["12345678"]
        self.assertEqual(first["prematch_prediction"]["model_predictions"], future["model_predictions"])
        self.assertEqual(first["prematch_prediction"]["market_quality_gate"], {"passed": True})
        archive = self.manager._load_prediction_archive()
        archive["12345678"]["actual_score"] = "1-0"
        archive["12345678"]["actual_winner"] = "home"
        self.manager._save_prediction_archive(archive)
        second = deepcopy(future)
        second.update(match_date="2020-10-17", timestamp="2026-10-17T21:00", prediction="客胜")
        self.manager.save_prediction_from_enhanced(second, "friendly")
        latest = self.manager._load_prediction_archive()["12345678"]
        self.assertEqual(latest["prediction"], "主胜")
        self.assertEqual(latest["actual_score"], "1-0")
        self.assertEqual(latest["prematch_prediction"], first["prematch_prediction"])
        self.assertEqual(latest["original_prediction"], first["original_prediction"])
        self.assertEqual(latest["postmatch_prediction"]["prediction"], "客胜")

    def test_missing_timestamp_not_certified(self):
        self.manager.save_prediction_from_enhanced({
            "match_id": "12345678", "match_date": "2099-10-17", "match_time": "20:00",
            "home_team": "A", "away_team": "B", "prediction": "主胜"
        }, "friendly")
        entry = self.manager._load_prediction_archive()["12345678"]
        self.assertNotIn("prematch_prediction", entry)
        self.assertEqual(entry["prediction_evidence_status"], "missing_time")
        self.assertNotEqual(entry["as_of_time"], "2099-10-17T20:00:00")

    def test_alias_dedup_does_not_expand_score_candidates(self):
        self.manager.team_alias_map = {"serie_a": {"博洛尼": "博洛尼亚"}}
        first = {"league": "serie_a", "match_date": "2026-10-17", "home_team": "博洛尼",
                 "away_team": "尤文图斯", "predicted_winner": "home", "predicted_scores": ["1-0"],
                 "actual_score": "1-0", "source_presence": ["archive"]}
        second = {**first, "home_team": "博洛尼亚", "predicted_scores": ["2-0"]}
        result = self.manager._deduplicate_accuracy_samples({"a": first, "b": second})
        self.assertEqual(len(result), 1)
        self.assertEqual(result["a"]["predicted_scores"], ["1-0"])
        self.assertTrue(result["a"]["identity_conflicts"])

    def test_conflicting_scores_not_silently_merged(self):
        first = {"league": "serie_a", "match_date": "2026-10-17", "home_team": "A",
                 "away_team": "B", "actual_score": "1-0"}
        second = {**first, "actual_score": "2-0"}
        result = self.manager._deduplicate_accuracy_samples({"a": first, "b": second})
        self.assertEqual(len(result), 2)
        self.assertTrue(all(s["identity_conflicts"] for s in result.values()))
