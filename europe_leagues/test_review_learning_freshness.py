import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from domain.review_learning import PredictionReviewLearningService
from domain.inference_market import _MarketMixin
from domain.operation_weight_learner import refresh_operation_weights


class ReviewLearningFreshnessTest(unittest.TestCase):
    def test_live_learning_default_cutoff_excludes_current_day(self):
        today = datetime.now().date()
        samples = {
            name: {"match_id": name, "match_date": day.isoformat(),
                   "actual_score": "1-0", "actual_winner": "home", "predicted_winner": "home"}
            for name, day in (("past", today - timedelta(days=1)), ("same-day", today))
        }
        for sample in samples.values():
            day = sample["match_date"]
            sample["prematch_prediction"] = {
                "evidence_schema": 1, "generated_at": day+"T18:00", "recorded_at": day+"T18:01",
                "kickoff_at": day+"T20:00", "predicted_winner": "home",
                "market_quality_gate": {"passed": True},
            }
        with tempfile.TemporaryDirectory() as temp_dir:
            service = PredictionReviewLearningService(temp_dir)
            with patch("result_manager.ResultManager._build_unified_prediction_samples", return_value=samples):
                rows = service._load_completed_samples(days=14)
            self.assertEqual([row["match_id"] for row in rows], ["past"])

    def test_ou_learning_uses_frozen_fields_and_excludes_same_day(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            service = PredictionReviewLearningService(temp_dir)
            archive_path = service.paths.runtime_file("prediction_archive.json")
            archive_path.parent.mkdir(parents=True, exist_ok=True)
            archive = {}
            for match_id, day, certified in (
                ("999101", "2026-10-17", True),
                ("999102", "2026-10-17", False),
                ("999103", "2026-10-18", True),
            ):
                entry = {
                    "match_id": match_id, "external_match_id": match_id,
                    "league": "serie_a", "match_date": day, "home_team": match_id,
                    "away_team": "A", "actual_score": "2-1", "actual_winner": "home",
                    "predicted_winner": "home", "predicted_scores": ["2-1"],
                    "predicted_ou": {"side": "大", "line": 2.5},
                    "over_under": {"line": 2.5, "over": .8, "under": .2},
                }
                if certified:
                    entry["prematch_prediction"] = {
                        "evidence_schema": 1, "generated_at": day + "T18:00",
                        "recorded_at": day + "T18:01", "kickoff_at": day + "T20:00",
                        "market_quality_gate": {"passed": True},
                        "predicted_winner": "home", "top_scores": [["1-0", .2]],
                        "over_under": {"line": 2.5, "over": .3, "under": .7},
                    }
                archive[match_id] = entry
            archive_path.write_text(json.dumps(archive), encoding="utf-8")
            rows = service._load_completed_samples(days=14, as_of_date="2026-10-18")
            self.assertEqual(len(rows), 1)
            verified = next(row for row in rows if row["ou_evidence_verified"])
            self.assertEqual(verified["predicted_ou"], {"side": "小", "line": 2.5})
            review = service._build_learning_context_bundle(rows)["over_under_review"]
            self.assertEqual(review["sample_count"], 1)
            self.assertEqual(review["miss_count"], 1)
            self.assertEqual(review["abstained_count"], 0)

    @staticmethod
    def _payload(updated_at):
        return {
            "updated_at": updated_at,
            "ou_settlement_schema": PredictionReviewLearningService.OU_SETTLEMENT_SCHEMA,
            "days": 30,
            "reviewed_sample_limit": 12,
            "learning_context": {},
            "outcome_stratified_review": {},
            "three_layer_outcome_review": {},
        }

    def test_stale_summary_is_refreshed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            service = PredictionReviewLearningService(temp_dir)
            path = service.summary_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            stale_at = datetime.now() - timedelta(hours=service.SUMMARY_MAX_AGE_HOURS + 1)
            path.write_text(json.dumps(self._payload(stale_at.isoformat())), encoding="utf-8")
            refreshed = {**self._payload(datetime.now().isoformat()), "refreshed": True}

            with patch.object(service, "refresh_summary", return_value=refreshed) as refresh:
                result = service.load_summary()

            self.assertIs(result, refreshed)
            refresh.assert_called_once_with(days=30, sample_limit=12)

    def test_fresh_summary_is_reused(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            service = PredictionReviewLearningService(temp_dir)
            path = service.summary_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = self._payload(datetime.now().isoformat())
            path.write_text(json.dumps(payload), encoding="utf-8")

            with patch.object(service, "refresh_summary") as refresh:
                result = service.load_summary()

            self.assertEqual(result, payload)
            refresh.assert_not_called()

    def test_old_ou_settlement_summary_is_rebuilt_even_when_fresh(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            service = PredictionReviewLearningService(temp_dir)
            path = service.summary_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = self._payload(datetime.now().isoformat())
            payload.pop("ou_settlement_schema")
            path.write_text(json.dumps(payload), encoding="utf-8")
            with patch.object(service, "refresh_summary", return_value={"rebuilt": True}) as refresh:
                self.assertEqual(service.load_summary(), {"rebuilt": True})
            refresh.assert_called_once_with(days=30, sample_limit=12)


class OperationWeightsFreshnessTest(unittest.TestCase):
    @staticmethod
    def _paths(runtime_dir):
        return type("Paths", (), {"runtime_file": lambda self, name: runtime_dir / name})()

    def test_stale_operation_weights_are_rebuilt_from_archive(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            runtime_dir = Path(temp_dir)
            path = runtime_dir / "operation_weights.json"
            archive_path = runtime_dir / "prediction_archive.json"
            archive_path.write_text(
                json.dumps(
                    {
                        "match": {
                            "actual_score": "2-0",
                            "market_snapshot": {
                                "欧赔": {
                                    "initial": {"home": 2.1, "draw": 3.2, "away": 3.8},
                                    "final": {"home": 1.9, "draw": 3.3, "away": 4.2},
                                },
                                "亚值": {
                                    "initial": {"handicap_value": -0.5, "home_water": 0.95},
                                    "final": {"handicap_value": -0.75, "home_water": 0.88},
                                },
                            },
                        }
                    }
                ),
                encoding="utf-8",
            )
            path.write_text(json.dumps({"weights": {"stale": {"reliability": 1.0}}}), encoding="utf-8")
            stale_at = time.time() - (_MarketMixin.OPERATION_WEIGHTS_MAX_AGE_DAYS + 1) * 86400
            os.utime(path, (stale_at, stale_at))

            payload = refresh_operation_weights(
                self._paths(runtime_dir),
                max_age_days=_MarketMixin.OPERATION_WEIGHTS_MAX_AGE_DAYS,
            )

            self.assertEqual(payload["sample_count"], 0)
            self.assertFalse(payload["production_authorized"])
            self.assertEqual(payload["evidence_exclusions"], {"missing_league_or_cutoff": 1})
            self.assertNotIn("stale", payload["weights"])
            self.assertIn("updated_at", payload)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), payload)

    def test_market_loader_uses_auto_refreshed_weights(self):
        service = _MarketMixin()
        paths = object()
        payload = {"weights": {"signal": {"reliability": 0.5}}}

        service.base_dir = "/tmp/isolated-market-loader"
        with patch("runtime.paths.EuropeLeaguesPaths.from_base_dir", return_value=paths) as resolve, patch(
            "domain.operation_weight_learner.refresh_operation_weights",
            return_value=payload,
        ) as refresh:
            weights = service._load_operation_weights("serie_a", "2026-10-18")

        self.assertEqual(weights, payload["weights"])
        resolve.assert_called_once_with(service.base_dir)
        refresh.assert_called_once_with(
            paths,
            max_age_days=service.OPERATION_WEIGHTS_MAX_AGE_DAYS,
            league_code="serie_a",
            before_date="2026-10-18",
        )


if __name__ == "__main__":
    unittest.main()
