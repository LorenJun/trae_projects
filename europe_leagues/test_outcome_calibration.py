from copy import deepcopy
import math
import unittest

from domain.outcome_calibration import (
    WalkForwardCalibrationState,
    apply_temperature,
    apply_top1_confidence,
    apply_walk_forward_top1_calibration,
    build_walk_forward_calibration,
    build_top1_calibration_from_archive,
    build_walk_forward_top1_calibration,
    fit_temperature,
)
from result_manager_archive import _RMArchiveMixin


class OutcomeCalibrationTest(unittest.TestCase):
    @staticmethod
    def _archive_entry(date="2026-08-01", league="ligue_1", actual="home"):
        return {
            "league": league,
            "match_date": date,
            "actual_winner": actual,
            "prematch_prediction": {
                "evidence_schema": 1,
                "generated_at": f"{date}T18:00:00+08:00",
                "recorded_at": f"{date}T18:05:00+08:00",
                "kickoff_at": f"{date}T20:00:00+08:00",
                "match_date": date,
                "market_quality_gate": {"passed": True},
                "outcome_probability_calibration": {"adjustment_ledger": {
                    "after": {"home_win": .44, "draw": .31, "away_win": .25}}},
                "final_probabilities": {
                    "home_win": 0.44,
                    "draw": 0.31,
                    "away_win": 0.25,
                },
                "analysis_context": {
                    "market_context": {"handicap_depth_bucket": "level_shallow"},
                },
            },
        }

    def test_temperature_scaling_preserves_argmax(self):
        probabilities = {"home_win": 0.46, "draw": 0.31, "away_win": 0.23}

        for temperature in (0.55, 0.8, 1.0, 1.25):
            calibrated = apply_temperature(probabilities, temperature)
            self.assertIsNotNone(calibrated)
            self.assertEqual(max(probabilities, key=probabilities.get), max(calibrated, key=calibrated.get))
            self.assertAlmostEqual(sum(calibrated.values()), 1.0)

    def test_fit_temperature_sharpens_underconfident_correct_predictions(self):
        records = [
            {
                "probabilities": {"home_win": 0.40, "draw": 0.31, "away_win": 0.29},
                "actual": "home",
            }
            for _ in range(12)
        ]

        temperature = fit_temperature(records)

        self.assertIsNotNone(temperature)
        self.assertLess(temperature, 1.0)
        self.assertGreaterEqual(temperature, 0.55)

    def test_small_league_sample_shrinks_log_temperature_toward_global(self):
        league_records = [
            {
                "league": "serie_a",
                "match_date": "2026-08-01",
                "probabilities": {"home_win": 0.40, "draw": 0.31, "away_win": 0.29},
                "actual": "home",
            }
            for _ in range(10)
        ]
        other_records = [
            {
                "league": "premier_league",
                "match_date": "2026-08-01",
                "probabilities": {"home_win": 0.80, "draw": 0.12, "away_win": 0.08},
                "actual": "draw",
            }
            for _ in range(30)
        ]
        history = league_records + other_records
        league_temperature = fit_temperature(league_records)
        global_temperature = fit_temperature(history)

        resolved = build_walk_forward_calibration(
            history,
            league="serie_a",
            fallback_temperature=0.8,
            trained_until="2026-08-01",
        )

        weight = 10.0 / 50.0
        expected = math.exp(
            weight * math.log(league_temperature)
            + (1.0 - weight) * math.log(global_temperature)
        )
        self.assertEqual(resolved["source"], "walk_forward_league_global_shrinkage")
        self.assertAlmostEqual(resolved["temperature"], expected, places=6)
        self.assertEqual(resolved["sample_count"], 10)
        self.assertEqual(resolved["global_sample_count"], 40)

    def test_walk_forward_state_excludes_all_same_day_results(self):
        state = WalkForwardCalibrationState()
        state.begin_date("2026-08-01")
        state.record(
            league="serie_a",
            match_date="2026-08-01",
            probabilities={"home_win": 0.4, "draw": 0.35, "away_win": 0.25},
            actual="home",
        )

        self.assertIsNone(state.calibration_for("serie_a", fallback_temperature=0.8))
        state.record(
            league="serie_a",
            match_date="2026-08-01",
            probabilities={"home_win": 0.3, "draw": 0.4, "away_win": 0.3},
            actual="draw",
        )
        self.assertIsNone(state.calibration_for("serie_a", fallback_temperature=0.8))

        state.begin_date("2026-08-02")
        calibration = state.calibration_for("serie_a", fallback_temperature=0.8)
        self.assertEqual(calibration["sample_count"], 2)
        self.assertEqual(calibration["trained_until"], "2026-08-01")

    def test_empty_history_uses_fixed_policy_fallback(self):
        resolved = build_walk_forward_calibration(
            [],
            league="ligue_1",
            fallback_temperature=0.8,
            trained_until="",
        )

        self.assertEqual(resolved["temperature"], 0.8)
        self.assertEqual(resolved["source"], "fixed_policy_fallback")
        self.assertEqual(resolved["sample_count"], 0)

    def test_top1_confidence_preserves_argmax_sum_and_cap(self):
        probabilities = {"home_win": 0.42, "draw": 0.33, "away_win": 0.25}

        calibrated = apply_top1_confidence(probabilities, 0.95)

        self.assertAlmostEqual(sum(calibrated.values()), 1.0)
        self.assertEqual(max(probabilities, key=probabilities.get), max(calibrated, key=calibrated.get))
        self.assertAlmostEqual(calibrated["home_win"], 0.85)
        self.assertAlmostEqual(
            calibrated["draw"] / calibrated["away_win"],
            probabilities["draw"] / probabilities["away_win"],
        )

    def test_top1_calibration_uses_global_until_league_group_is_mature(self):
        global_records = [
            {
                "league": "premier_league",
                "match_date": "2026-08-01",
                "top1_probabilities": {"home_win": 0.44, "draw": 0.31, "away_win": 0.25},
                "actual": "home" if index < 8 else "away",
                "guard_reason": "not_qualified",
                "handicap_depth_bucket": "level_shallow",
            }
            for index in range(24)
        ]
        ligue_records = [
            {
                "league": "ligue_1",
                "match_date": "2026-08-02",
                "top1_probabilities": {"home_win": 0.43, "draw": 0.32, "away_win": 0.25},
                "actual": "home",
                "guard_reason": "not_qualified",
                "handicap_depth_bucket": "level_shallow",
            }
            for _ in range(7)
        ]
        model = build_walk_forward_top1_calibration(
            global_records + ligue_records,
            league="ligue_1",
            trained_until="2026-08-02",
        )

        calibrated, diag = apply_walk_forward_top1_calibration(
            {"home_win": 0.43, "draw": 0.32, "away_win": 0.25},
            model,
            league="ligue_1",
            guard_reason="not_qualified",
            handicap_depth_bucket="level_shallow",
        )

        self.assertTrue(diag["applied"])
        self.assertEqual(diag["source"], "walk_forward_global_top1")
        self.assertEqual(diag["league_group_sample_count"], 0)
        self.assertEqual(max(calibrated, key=calibrated.get), "home_win")

    def test_top1_calibration_shrinks_mature_league_regime_to_global(self):
        global_records = [
            {
                "league": "premier_league",
                "match_date": "2026-08-01",
                "top1_probabilities": {"draw": 0.38, "home_win": 0.34, "away_win": 0.28},
                "actual": "draw" if index < 6 else "home",
                "guard_reason": "already_draw",
                "handicap_depth_bucket": "level_ball",
            }
            for index in range(24)
        ]
        ligue_records = [
            {
                "league": "ligue_1",
                "match_date": "2026-08-02",
                "top1_probabilities": {"draw": 0.39, "home_win": 0.33, "away_win": 0.28},
                "actual": "draw",
                "guard_reason": "ligue1_strong_draw_guard",
                "handicap_depth_bucket": "level_ball",
            }
            for _ in range(10)
        ]
        model = build_walk_forward_top1_calibration(
            global_records + ligue_records,
            league="ligue_1",
            trained_until="2026-08-02",
        )

        calibrated, diag = apply_walk_forward_top1_calibration(
            {"draw": 0.39, "home_win": 0.33, "away_win": 0.28},
            model,
            league="ligue_1",
            guard_reason="ligue1_strong_draw_guard",
            handicap_depth_bucket="level_ball",
        )

        self.assertTrue(diag["applied"])
        self.assertEqual(diag["source"], "walk_forward_league_regime_shrinkage")
        self.assertEqual(diag["league_group_sample_count"], 10)
        self.assertGreater(diag["raw_group_target_confidence"], diag["global_confidence"])
        self.assertLess(diag["raw_group_target_confidence"], diag["league_confidence"])
        self.assertLessEqual(abs(diag["target_confidence"] - 0.39), 0.25)
        self.assertEqual(max(calibrated, key=calibrated.get), "draw")

    def test_top1_calibration_does_not_raise_already_high_confidence(self):
        records = [
            {
                "league": "ligue_1",
                "match_date": "2026-08-01",
                "top1_probabilities": {"home_win": 0.62, "draw": 0.22, "away_win": 0.16},
                "actual": "home",
                "guard_reason": "not_qualified",
                "handicap_depth_bucket": "level_deep",
            }
            for _ in range(24)
        ]
        model = build_walk_forward_top1_calibration(
            records,
            league="ligue_1",
            trained_until="2026-08-01",
        )

        calibrated, diag = apply_walk_forward_top1_calibration(
            {"home_win": 0.62, "draw": 0.22, "away_win": 0.16},
            model,
            league="ligue_1",
            guard_reason="not_qualified",
            handicap_depth_bucket="level_deep",
        )

        self.assertTrue(diag["upward_guard_applied"])
        self.assertAlmostEqual(calibrated["home_win"], 0.62)

    def test_top1_walk_forward_state_excludes_same_day_results(self):
        state = WalkForwardCalibrationState()
        state.begin_date("2026-08-01")
        for _ in range(24):
            state.record(
                league="ligue_1",
                match_date="2026-08-01",
                probabilities={"home_win": 0.42, "draw": 0.33, "away_win": 0.25},
                top1_probabilities={"home_win": 0.46, "draw": 0.30, "away_win": 0.24},
                actual="home",
                guard_reason="not_qualified",
                handicap_depth_bucket="level_shallow",
            )

        self.assertIsNone(state.top1_calibration_for("ligue_1"))
        state.begin_date("2026-08-02")
        model = state.top1_calibration_for("ligue_1")
        self.assertEqual(model["global_sample_count"], 24)
        self.assertEqual(model["trained_until"], "2026-08-01")

    def test_archive_model_strictly_excludes_cutoff_date_and_future(self):
        archive = {}
        for index in range(28):
            date = (
                "2026-08-01" if index < 20
                else "2026-08-02" if index < 24
                else "2026-08-04"
            )
            archive[str(index)] = self._archive_entry(
                date=date,
                league="ligue_1" if index % 2 else "premier_league",
            )

        before_second_date = build_top1_calibration_from_archive(
            archive,
            league="ligue_1",
            match_date="2026-08-02",
        )
        after_second_date = build_top1_calibration_from_archive(
            archive,
            league="ligue_1",
            match_date="2026-08-03",
        )

        self.assertIsNone(before_second_date)
        self.assertEqual(after_second_date["global_sample_count"], 24)
        self.assertEqual(after_second_date["trained_until"], "2026-08-02")
        self.assertEqual(after_second_date["cutoff_date"], "2026-08-03")
        self.assertEqual(
            after_second_date["evidence_scope"],
            "frozen_verified_prematch_full_market",
        )

    def test_archive_model_prefers_pre_top1_probabilities_and_diagnostic_dimensions(self):
        archive = {}
        for index in range(24):
            entry = self._archive_entry(actual="draw")
            entry["handicap_depth_bucket"] = "entry_fallback"
            entry["prematch_prediction"].update({
                "final_probabilities": {
                    "home_win": 0.70, "draw": 0.20, "away_win": 0.10,
                },
                "outcome_probability_calibration": {
                    "after": {"home_win": 0.48, "draw": 0.32, "away_win": 0.20},
                },
                "top1_confidence_calibration": {
                    "before": {"home_win": 0.31, "draw": 0.45, "away_win": 0.24},
                    "guard_reason": "ligue1_strong_draw_guard",
                    "handicap_depth_bucket": "level_ball",
                },
                "league_final_direction_guard": {
                    "reason": "wrong_fallback_reason",
                    "handicap_depth_bucket": "wrong_fallback_depth",
                },
            })
            archive[str(index)] = entry

        model = build_top1_calibration_from_archive(
            archive,
            league="ligue_1",
            match_date="2026-08-02",
        )

        self.assertEqual(model["probability_source_counts"], {"top1_before": 24})
        self.assertIn("bucket:0.4-0.5", model["global_groups"])
        self.assertNotIn("bucket:0.7-0.8", model["global_groups"])
        self.assertIn(
            "regime:ligue1_strong_draw_guard",
            model["league_groups"],
        )
        self.assertIn(
            "direction:draw|depth:level_ball",
            model["league_groups"],
        )

    def test_archive_model_ignores_mutated_full_prediction_and_entry_probabilities(self):
        archive = {str(index): self._archive_entry() for index in range(24)}
        expected = build_top1_calibration_from_archive(
            archive, league="ligue_1", match_date="2026-08-02",
        )
        self.assertIsNotNone(expected)
        frozen = deepcopy(archive["0"]["prematch_prediction"])
        for entry in archive.values():
            entry["final_probabilities"] = {
                "home_win": 0.05, "draw": 0.05, "away_win": 0.90,
            }
            entry["full_prediction"] = {
                "final_probabilities": dict(entry["final_probabilities"]),
                "realtime": {
                    "context_applied": {
                        "top1_confidence_calibration": {
                            "before": {"home_win": 0.05, "draw": 0.90, "away_win": 0.05},
                            "guard_reason": "mutated_guard",
                            "handicap_depth_bucket": "mutated_depth",
                        },
                    },
                },
            }

        actual = build_top1_calibration_from_archive(
            archive, league="ligue_1", match_date="2026-08-02",
        )

        self.assertEqual(actual, expected)
        self.assertEqual(actual["probability_source_counts"], {"temperature_ledger_after": 24})
        self.assertEqual(archive["0"]["prematch_prediction"], frozen)

    def test_archive_excludes_unknown_calibration_entry(self):
        archive = {str(i): self._archive_entry() for i in range(24)}
        for entry in archive.values():
            entry["prematch_prediction"]["outcome_probability_calibration"] = {
                "after": {"home_win": .8, "draw": .1, "away_win": .1}}
        self.assertIsNone(build_top1_calibration_from_archive(
            archive, league="ligue_1", match_date="2026-08-02"))

    def test_archive_uses_post_budget_temperature_not_raw_candidate(self):
        archive = {str(i): self._archive_entry() for i in range(24)}
        for entry in archive.values():
            version = entry["prematch_prediction"]
            version["outcome_probability_calibration"]["after"] = {
                "home_win": .8, "draw": .1, "away_win": .1}
        model = build_top1_calibration_from_archive(
            archive, league="ligue_1", match_date="2026-08-02")
        self.assertEqual(model["probability_source_counts"], {"temperature_ledger_after": 24})
        self.assertNotIn("bucket:0.8-0.9", model["global_groups"])

    def test_archive_model_filters_uncertified_evidence_without_mutable_fallback(self):
        valid_archive = {str(index): self._archive_entry() for index in range(24)}
        expected = build_top1_calibration_from_archive(
            valid_archive, league="ligue_1", match_date="2026-08-02",
        )
        self.assertIsNotNone(expected)
        invalid_entries = {}
        for field in ("evidence_schema", "generated_at", "recorded_at", "kickoff_at",
                      "market_quality_gate"):
            entry = self._archive_entry()
            del entry["prematch_prediction"][field]
            invalid_entries[f"missing_{field}"] = entry
        for name, updates in {
            "legacy_schema": {"evidence_schema": 0},
            "malformed_time": {"generated_at": "not-a-time"},
            "reversed_time": {"generated_at": "2026-08-01T18:10:00+08:00"},
            "recorded_at_kickoff": {"recorded_at": "2026-08-01T20:00:00+08:00"},
            "post_kickoff": {
                "generated_at": "2026-08-01T20:01:00+08:00",
                "recorded_at": "2026-08-01T20:02:00+08:00",
            },
            "bad_market": {"market_quality_gate": {"passed": False}},
            "market_not_boolean": {"market_quality_gate": {"passed": "true"}},
        }.items():
            entry = self._archive_entry()
            entry["prematch_prediction"].update(updates)
            invalid_entries[name] = entry
        conflict = self._archive_entry()
        conflict["identity_conflicts"] = ["match_id_mismatch"]
        invalid_entries["identity_conflict"] = conflict
        mismatched_date = self._archive_entry()
        mismatched_date["match_date"] = "2026-07-31"
        invalid_entries["match_date_mismatch"] = mismatched_date
        missing_frozen = self._archive_entry()
        del missing_frozen["prematch_prediction"]
        invalid_entries["missing_frozen"] = missing_frozen

        for name, entry in invalid_entries.items():
            with self.subTest(evidence=name):
                entry["full_prediction"] = deepcopy(
                    valid_archive["0"]["prematch_prediction"],
                )
                entry["final_probabilities"] = {
                    "home_win": 0.05, "draw": 0.05, "away_win": 0.90,
                }
                rejected_only = {
                    str(index): deepcopy(entry) for index in range(24)
                }
                self.assertIsNone(build_top1_calibration_from_archive(
                    rejected_only, league="ligue_1", match_date="2026-08-02",
                ))
                mixed = dict(valid_archive)
                mixed.update({f"rejected_{key}": value
                              for key, value in rejected_only.items()})
                self.assertEqual(build_top1_calibration_from_archive(
                    mixed, league="ligue_1", match_date="2026-08-02",
                ), expected)

    def test_compact_archive_context_preserves_calibration_training_evidence(self):
        realtime = {
            "context_applied": {
                "outcome_probability_calibration": {
                    "applied": True,
                    "source": "walk_forward",
                    "before": {"home_win": 0.44, "draw": 0.31, "away_win": 0.25},
                    "after": {"home_win": 0.47, "draw": 0.30, "away_win": 0.23},
                    "unused_detail": "drop",
                },
                "top1_confidence_calibration": {
                    "applied": True,
                    "before": {"home_win": 0.47, "draw": 0.30, "away_win": 0.23},
                    "after": {"home_win": 0.55, "draw": 0.255, "away_win": 0.195},
                    "guard_reason": "not_qualified",
                    "handicap_depth_bucket": "level_shallow",
                    "unused_detail": "drop",
                },
                "league_final_direction_guard": {
                    "applied": False,
                    "reason": "not_qualified",
                    "handicap_depth_bucket": "level_shallow",
                    "unused_detail": "drop",
                },
            },
        }

        compact = _RMArchiveMixin._compact_realtime_context(realtime)
        context = compact["context_applied"]

        self.assertEqual(
            context["top1_confidence_calibration"]["before"],
            {"home_win": 0.47, "draw": 0.30, "away_win": 0.23},
        )
        self.assertFalse(context["league_final_direction_guard"]["applied"])
        self.assertNotIn("unused_detail", context["outcome_probability_calibration"])
        self.assertNotIn("unused_detail", context["top1_confidence_calibration"])


if __name__ == "__main__":
    unittest.main()
