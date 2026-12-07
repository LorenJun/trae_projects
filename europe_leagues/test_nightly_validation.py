"""固定赛程分母与时间边界；所有账本均为隔离测试数据。"""
from datetime import datetime
import tempfile
import unittest
from unittest.mock import patch

from domain import nightly_validation as validation
from domain.prediction_evidence import BEIJING
from storage.revisions import RevisionRepository


def fixture(mid, kickoff, league="bundesliga"):
    clock = datetime.fromisoformat(kickoff).replace(tzinfo=BEIJING)
    return {"match_id": mid, "kickoff": clock, "league": league,
            "home_team": "测试主", "away_team": "测试客",
            "match_date": clock.date().isoformat()}


class TestNightlyValidation(unittest.TestCase):
    def test_register_complete_window_and_immutable_denominator(self):
        with tempfile.TemporaryDirectory() as base:
            matches = [fixture("early", "2030-01-01T18:30"),
                       fixture("overnight", "2030-01-02T03:30"),
                       fixture("outside", "2030-01-02T06:00")]
            clock = datetime(2030, 1, 1, 12, tzinfo=BEIJING)
            row = validation.register(base, "2030-01-01", matches, now=clock)
            self.assertEqual([m["match_id"] for m in row["payload"]["matches"]],
                             ["early", "overnight"])
            again = validation.register(base, "2030-01-01", matches[:1], now=clock)
            self.assertEqual(row["record_id"], again["record_id"])
            self.assertEqual(len(RevisionRepository(base).history(validation.KIND, "2030-01-01")), 1)

    def test_register_refuses_postkickoff_and_duplicate_members(self):
        with tempfile.TemporaryDirectory() as base:
            match = fixture("one", "2030-01-01T18:30")
            with self.assertRaisesRegex(ValueError, "must_precede_first_kickoff"):
                validation.register(base, "2030-01-01", [match], now=match["kickoff"])
            with self.assertRaisesRegex(ValueError, "duplicate_night_schedule_member"):
                validation.register(base, "2030-01-01", [match, match],
                                    now=datetime(2030, 1, 1, 12, tzinfo=BEIJING))

    def test_review_missing_prediction_stays_in_denominator(self):
        with tempfile.TemporaryDirectory() as base:
            row = validation.register(base, "2030-01-01",
                                      [fixture("one", "2030-01-02T03:30")],
                                      now=datetime(2030, 1, 1, 12, tzinfo=BEIJING))
            report = validation.review(base, row, as_of="2030-01-03T12:00:00+08:00")
            self.assertEqual(report["schedule_n"], 1)
            self.assertEqual(report["prediction_n"], 0)
            self.assertEqual(report["status_counts"], {"missing_valid_prediction": 1})
            self.assertIsNone(report["metrics"]["direction_hit_rate"])

    def test_automatic_registration_locks_all_members_and_audits_changes(self):
        with tempfile.TemporaryDirectory() as base:
            matches = [fixture("early", "2030-01-01T18:30"),
                       fixture("overnight", "2030-01-02T03:30")]
            clock = datetime(2030, 1, 1, 12, tzinfo=BEIJING)
            with patch.object(validation, "current_versions", return_value={"version": "one"}):
                rows = validation.register_upcoming(base, matches, now=clock)
                again = validation.register_upcoming(base, matches, now=clock)
                self.assertEqual(rows[0]["reference"], again[0]["reference"])
                validation.register_upcoming(base, matches+[fixture("new", "2030-01-01T20:30")],
                                             now=clock)
            history = RevisionRepository(base).history(validation.KIND, "2030-01-01")
            self.assertEqual(len(history), 2)
            self.assertEqual(history[-1]["payload"]["trial_versions"], {"version": "one"})
            self.assertEqual(len(history[-1]["payload"]["matches"]), 3)
            # 已开球后即使只剩凌晨场也不能缩减固定分母。
            validation.register_upcoming(base, matches[1:],
                                         now=datetime(2030, 1, 1, 22, tzinfo=BEIJING))
            self.assertEqual(len(RevisionRepository(base).history(validation.KIND, "2030-01-01")), 2)

    def test_automatic_registration_empty_and_late_nights_do_not_write(self):
        with tempfile.TemporaryDirectory() as base:
            clock = datetime(2030, 1, 1, 22, tzinfo=BEIJING)
            self.assertEqual(validation.register_upcoming(base, [], now=clock), [])
            result = validation.register_upcoming(base, [
                fixture("started", "2030-01-01T18:30"),
                fixture("later", "2030-01-02T03:30")], now=clock)
            self.assertEqual(result[0]["status"], "missed_preregistration")
            self.assertFalse(RevisionRepository(base).path.exists())

    def test_coverage_failed_attempt_uses_dag_identity_and_preserves_unknown_market(self):
        with tempfile.TemporaryDirectory() as base:
            match = fixture("one", "2030-01-02T03:30")
            validation.register(base, "2030-01-01", [match],
                                now=datetime(2030, 1, 1, 12, tzinfo=BEIJING))
            repository = RevisionRepository(base)
            repository.append("dag_run", "run", {"inputs": {"match_id": "one"}})
            repository.append("scheduler_outcome", "run", {
                "checkpoint": "T-1h", "status": "failed", "data": None, "reason": "network"})
            with patch.object(validation, "current_versions", return_value={
                    "leagues": {}, "shadow_policy_version": "test"}):
                result = validation.coverage(base, as_of="2030-01-03T12:00:00+08:00")
            self.assertTrue(result["rows"][0]["attempted"])
            self.assertEqual(result["rows"][0]["real_three_market"], "unknown")
            self.assertEqual(result["rows"][0]["attempt_reasons"], {"network": 1})
            self.assertEqual(result["leagues"]["bundesliga"]["current_version_scored_n"], 0)

    def test_validation_cohorts_do_not_merge_joint_schemas(self):
        from scripts.research.research_current_prediction_chain import validation_status
        with tempfile.TemporaryDirectory() as base:
            repository = RevisionRepository(base)
            for night in ("one", "two"):
                repository.append(validation.KIND, night, {})
            def reviewed(_base, registration, **_kwargs):
                schema = "v2" if registration["entity"] == "one" else "v1"
                row = {"league": "bundesliga", "match_date": "2000-01-01",
                       "match_id": schema, "joint_policy_schema": schema,
                       "candidate_trial_refs": {"authorization": {"record_id": "same"}},
                       "status": "scored", "direction_hits": 1, "first_score_hits": 0,
                       "top3_score_hits": 0, "draw_protection_hit": 0,
                       "actual": "1-0", "prediction": "主胜", "source": schema}
                return {"night": registration["entity"], "schedule_n": 1, "prediction_n": 1,
                        "scored_n": 1, "status_counts": {"scored": 1}, "rows": [row]}
            health = {"leagues": {"bundesliga": {"authorization": {"record_id": "same"},
                       "delivery_ready": True, "effective_at": "2000-01-01T00:00:00+08:00",
                       "joint_projection_policy": {"schema": "v2"}}}}
            with patch.object(validation, "review", side_effect=reviewed), \
                    patch.object(validation, "coverage", return_value={}), \
                    patch("domain.prematch_increment.report", return_value={}), \
                    patch("runtime.latest_accuracy.source_status", return_value={}):
                result = validation_status(base, health, repository)
            self.assertEqual(len(result["candidate_cohorts"]), 2)
            self.assertEqual(result["current_by_league"]["bundesliga"]["scored_n"], 1)
