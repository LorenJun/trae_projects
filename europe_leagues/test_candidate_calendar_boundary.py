"""UTC晚场按北京时间核验盘口身份与整日特征隔离。"""
from datetime import datetime, timezone
from copy import deepcopy
import unittest

import test_candidate_evaluation as fixtures
from domain.candidate_execution import plan_schema
from domain.model_acceptance import _plan_schema
from domain.model_manifest import validate_manifest


class CandidateCalendarBoundaryTest(unittest.TestCase):
    register = fixtures.CandidateEvaluationTest.register
    inputs = fixtures.CandidateEvaluationTest.inputs
    freeze = fixtures.CandidateEvaluationTest.freeze

    def setUp(self):
        self.start = datetime(2035, 5, 1, 17, tzinfo=timezone.utc)
        fixtures.CandidateEvaluationTest.setUp(self)

    def test_beijing_market_date_accepts_utc_evening_fixture(self):
        sample = self.freeze(self.register(), 0, market_date="2035-05-02")
        self.assertEqual(sample["status"], "FROZEN")

    def test_utc_date_market_is_not_the_beijing_fixture_date(self):
        sample = self.freeze(self.register(), 0, market_date="2035-05-01")
        self.assertEqual(sample["status"], "BLOCKED")
        self.assertIn("candidate_market_identity_invalid", sample["reasons"])

    def test_prior_beijing_day_features_remain_eligible(self):
        sample = self.freeze(self.register(), 0, market_date="2035-05-02",
                             feature_date="2035-05-01")
        self.assertEqual(sample["status"], "FROZEN")

    def test_same_beijing_day_features_are_excluded(self):
        sample = self.freeze(self.register(), 0, market_date="2035-05-02",
                             feature_date="2035-05-02")
        self.assertEqual(sample["status"], "BLOCKED")
        self.assertTrue(any("candidate_features_unqualified" in reason for reason in sample["reasons"]))

    def plans(self, end, start):
        candidate = deepcopy(self.plan)
        candidate["windows"]["training"]["end"] = end
        candidate["windows"]["fusion_oof"]["start"] = start
        live = {
            "schema": 1, "plan_id": "calendar-only", "league": "test_league",
            "mode": "LIVE_FROZEN", "package_hash": "calendar-only",
            "windows": candidate["windows"], "fixture_ids": ["fixture-0"],
            "method": "expanding_walk_forward_same_day_exclusive",
            "stopping_rule": "complete_frozen_queue", "max_trials": 1,
            "min_samples": 1, "min_days": 1,
            "limits": {"top1_accuracy": 0, "nll": 10, "brier": 2},
        }
        return candidate, live

    def test_windows_on_same_beijing_day_are_rejected_by_both_protocols(self):
        candidate, live = self.plans("2035-04-14T23:00:00+00:00",
                                     "2035-04-15T01:00:00+00:00")
        for validator, plan in ((plan_schema, candidate), (_plan_schema, live)):
            with self.subTest(validator=validator.__name__):
                with self.assertRaisesRegex(ValueError, "window_invalid:fusion_oof"):
                    validator(plan)

    def test_windows_on_distinct_beijing_days_accept_same_utc_day(self):
        candidate, live = self.plans("2035-04-15T15:00:00+00:00",
                                     "2035-04-15T17:00:00+00:00")
        self.assertEqual(plan_schema(candidate), candidate)
        self.assertEqual(_plan_schema(live), live)

    def test_manifest_independently_rejects_same_beijing_day_windows(self):
        candidate, _ = self.plans("2035-04-14T23:00:00+00:00",
                                   "2035-04-15T01:00:00+00:00")
        manifest = {**candidate, "version": "calendar-only",
                    "activated_at": "2035-06-02T00:00:00+00:00",
                    "label_availability_cutoff": "2035-06-01T00:00:00+00:00"}
        gate = validate_manifest(manifest, league="test_league",
                                 as_of="2035-06-03T00:00:00+00:00")
        self.assertIn("manifest_window_invalid:fusion_oof", gate["errors"])


if __name__ == "__main__":
    unittest.main()
