"""盘口证据不足、日期隔离及同源共振的回归约束。"""

from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from domain.inference import InferencePipelineService
from domain.intelligence import MatchIntelligenceEngine
from domain.operation_weight_learner import OperationWeightLearner, refresh_operation_weights
from runtime.paths import EuropeLeaguesPaths
from test_temporal_market_integrity import _complete_market


class MarketEvidenceGatesTest(unittest.TestCase):
    @staticmethod
    def _entry(match_id, day="2026-10-20"):
        from test_prospective_validation import ProspectiveValidationTest
        row = ProspectiveValidationTest().entry(match_id, day)
        snapshot = _complete_market()
        snapshot["亚值"]["initial"] = {
            "handicap_value": -0.25, "home_water": 1.95, "away_water": 1.91,
        }
        snapshot.update(identity_verified=True, captured_at=day+"T12:00:00")
        row["prematch_prediction"]["market_snapshot"] = snapshot
        return row

    def test_resonance_draw_contribution_uses_one_channel(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = MatchIntelligenceEngine(
                directory, team_ewma_learning=SimpleNamespace(get_team_ewma_features=lambda *args: {}))
            kwargs = dict(
                league_code="ligue_1", home_team="H", away_team="A",
                match_date="2026-10-20", analysis_context={}, current_odds=None,
                home_strength={}, away_strength={},
            )
            with patch.object(engine, "_build_market_intelligence", return_value={}):
                baseline = engine._build_match_intelligence(**kwargs)["quant_adjustment"]
            expected = {
                "home_over_resonance": -.006, "away_over_resonance": -.006,
                "home_under_resonance": .008, "away_under_resonance": .008,
                "draw_guard": .012, "divergence": .01,
                "tempt_home_resonance": .01, "tempt_away_resonance": .01,
            }
            for label, delta in expected.items():
                with self.subTest(label=label), patch.object(
                    engine, "_build_market_intelligence",
                    return_value={"market_resonance": {"label": label}},
                ):
                    qa = engine._build_match_intelligence(**kwargs)["quant_adjustment"]
                    self.assertEqual(qa["draw_delta"], baseline["draw_delta"])
                    self.assertAlmostEqual(qa["resonance_prob_delta_draw"], delta)

    def test_totals_mapping_cannot_raise_or_lower_draw_without_validation(self):
        service = object.__new__(InferencePipelineService)
        probabilities = {"home_win": .5, "draw": .3, "away_win": .2}
        for line, over in ((2.0, .2), (3.5, .8)):
            with self.subTest(line=line):
                before = deepcopy(probabilities)
                result, diag = service.apply_real_totals_outcome_adjustment(
                    final_prob=probabilities, current_odds=_complete_market(),
                    over_under={"available": True, "line_source": "snapshot_final",
                                "line": line, "over": over, "under": 1-over},
                )
                self.assertEqual(result, before)
                self.assertEqual(probabilities, before)
                self.assertFalse(diag["applied"])
                self.assertEqual(diag["reason"], "unvalidated_totals_draw_mapping")
                self.assertNotEqual(diag["candidate_draw_delta"], 0)

    def test_sentiment_keeps_risk_signals_without_unvalidated_fade(self):
        service = object.__new__(InferencePipelineService)
        probabilities = {"home_win": .55, "draw": .27, "away_win": .18}
        result, diag = service.apply_market_sentiment_adjustment(
            final_prob=probabilities,
            sentiment={"detected": True, "luring_side": "home", "protect_side": "away",
                       "strength": .8, "signals": ["handicap_up_water_up"]},
        )
        self.assertEqual(result, probabilities)
        self.assertFalse(diag["applied"])
        self.assertEqual(diag["market_decision"], "insufficient_evidence")
        self.assertEqual(diag["signals"], ["handicap_up_water_up"])

    def test_archive_learning_uses_frozen_market_and_excludes_same_day(self):
        past = self._entry("999101")
        baseline = deepcopy(past["prematch_prediction"]["market_snapshot"])
        past["market_snapshot"] = {"欧赔": {"final": {"home": 100, "draw": 100, "away": 1.1}}}
        same_day = self._entry("999102", "2026-10-21")
        future = self._entry("999103", "2026-10-22")
        other = self._entry("999104")
        other["league"] = "serie_a"
        legacy = deepcopy(past)
        legacy["match_id"] = "999105"
        legacy["prematch_prediction"].pop("market_snapshot")
        missing_execution = self._entry("999106")
        missing_execution["prematch_prediction"].pop("execution_provenance")
        archive = {str(i): row for i, row in enumerate(
            (past, same_day, future, other, legacy, missing_execution))}
        original = deepcopy(archive)
        learner = OperationWeightLearner()
        with patch.object(learner, "learn", wraps=learner.learn) as fit:
            result = learner.learn_from_archive(
                archive, league_code="ligue_1", before_date="2026-10-21")
        self.assertEqual(result["sample_count"], 1)
        from domain.operation_weight_learner import extract_delta_vector
        expected = extract_delta_vector(baseline["欧赔"], baseline["亚值"])
        self.assertAlmostEqual(fit.call_args.args[0][0]["euro_fav_imp_move"],
                               expected["euro_fav_imp_move"], places=6)
        self.assertEqual(result["evidence_exclusions"]["on_or_after_cutoff"], 2)
        self.assertEqual(result["evidence_exclusions"]["other_league"], 1)
        self.assertEqual(result["evidence_exclusions"]["missing_verified_frozen_market"], 1)
        self.assertEqual(result["evidence_exclusions"]["missing_execution_provenance"], 1)
        self.assertFalse(result["production_authorized"])
        self.assertEqual(archive, original)

    def test_cache_scope_changes_with_date_league_and_archive_content(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = EuropeLeaguesPaths.from_base_dir(directory)
            paths.ensure_runtime_dir()
            archive_path = paths.runtime_file("prediction_archive.json")
            archive_path.write_text(json.dumps({"past": self._entry("999201")}))
            first = refresh_operation_weights(paths, league_code="ligue_1", before_date="2026-10-21")
            same_day = refresh_operation_weights(paths, league_code="ligue_1", before_date="2026-10-20")
            other = refresh_operation_weights(paths, league_code="serie_a", before_date="2026-10-21")
            archive_path.write_text(json.dumps({"later": self._entry("999202", "2026-10-21")}))
            changed = refresh_operation_weights(paths, league_code="ligue_1", before_date="2026-10-21")
            self.assertEqual(first["sample_count"], 1)
            self.assertEqual(same_day["sample_count"], 0)
            self.assertEqual(other["sample_count"], 0)
            self.assertEqual(changed["sample_count"], 0)
            self.assertNotEqual(first["scope"]["archive_hash"], changed["scope"]["archive_hash"])

    def test_frozen_market_requires_capture_before_prediction_and_full_quality(self):
        for failure in ("late_capture", "missing_identity", "missing_totals"):
            with self.subTest(failure=failure):
                row = self._entry("999301")
                snapshot = row["prematch_prediction"]["market_snapshot"]
                if failure == "late_capture":
                    snapshot["captured_at"] = "2026-10-20T12:03:00"
                elif failure == "missing_identity":
                    snapshot.pop("identity_verified")
                else:
                    snapshot.pop("大小球")
                result = OperationWeightLearner().learn_from_archive(
                    {"row": row}, league_code="ligue_1", before_date="2026-10-21")
                self.assertEqual(result["sample_count"], 0)
                self.assertFalse(result["production_authorized"])


if __name__ == "__main__":
    unittest.main()
