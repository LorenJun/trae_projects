"""真实账本与临时SoT演练；不授予生产模型资格。"""
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from domain.feature_registry import FeatureRegistry, FeatureSpec
from domain.prediction_evidence import BEIJING
from domain.schedule_coverage import full_schedule_coverage
from storage.fixtures import FixtureRepository
from storage.revisions import RevisionRepository
from test_native_fixture_helpers import native_leaf, native_clock, native_target
from domain.feature_transforms import record_native_feature


class ProductionEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.records = RevisionRepository(self.root)
        self.clock = datetime(2030, 1, 2, 12, tzinfo=BEIJING)

    def feature(self, **changes):
        payload = {
            "feature_name": "home_attack", "source_family": "team_strength",
            "league": "la_liga",
            "transform_version": "v2-observed", "provider_version": "schema-1",
            "fixture_id": "fixture-A", "value": 1.2, "verified": True,
            "match_date": "2030-01-01",
            "event_time": "2030-01-01T18:00:00+08:00",
            "first_seen_at": "2030-01-02T10:00:00+08:00",
            "available_at": "2030-01-02T11:00:00+08:00",
        }
        payload.update(changes)
        if "dependencies" not in payload:
            payload["dependencies"] = [self.native_history()]
        with native_clock(datetime(2030, 1, 2, 11, tzinfo=BEIJING)):
            return self.records.append("feature_evidence", "fixture-A:home_attack", payload)

    def native_history(self):
        return native_leaf(self.records, {"fixture_id": "history", "league": "la_liga",
            "season": "2029-30", "home_team": "A", "away_team": "B",
            "kickoff": "2030-01-01T18:00:00+08:00", "status": "finished"},
            at=datetime(2030, 1, 2, 10, tzinfo=BEIJING))

    def snapshot(self, reference):
        registry = FeatureRegistry([
            FeatureSpec("home_attack", "relative_rate", "v2-observed", "team_strength")])
        return registry.snapshot(
            {"home_attack": 1.2}, {"home_attack": reference},
            as_of=self.clock.isoformat(), cutoff_date="2030-01-02",
            provider_version="schema-1", repository=self.records, fixture_id="fixture-A")

    def test_feature_accepts_matching_immutable_reference(self):
        target, identity = native_target(self.records, {
            **self.fixture(), "fixture_id": "fixture-A"},
            at=datetime(2030, 1, 2, 11, tzinfo=BEIJING))
        dependency = native_leaf(self.records, {"fixture_id": "history", "league": "la_liga",
            "season": "2029-30", "home_team": "A", "away_team": "B",
            "kickoff": "2030-01-01T18:00:00+08:00", "status": "finished"},
            at=datetime(2030, 1, 2, 10, tzinfo=BEIJING), kind="xg_evidence")
        with native_clock(datetime(2030, 1, 2, 11, tzinfo=BEIJING)):
            feature = record_native_feature(self.records, feature_name="home_xg_for_mean",
                target_fixture=target, target_identity=identity, dependencies=[dependency],
                window_start="2029-12-01", provider_version="schema-1")
        registry = FeatureRegistry([FeatureSpec("home_xg_for_mean", "expected_goals_per_match",
                                                "native_history_mean_v1", "native_team_history")])
        result = registry.snapshot({"home_xg_for_mean": 1.2}, {"home_xg_for_mean": feature},
            as_of=self.clock.isoformat(), cutoff_date="2030-01-02", provider_version="schema-1",
            repository=self.records, fixture_id="fixture-A")
        self.assertTrue(result["passed"])
        self.assertEqual(result["features"]["home_xg_for_mean"]["value"], 1.2)

    def test_feature_rejects_other_fixture_late_and_same_day(self):
        for changes in (
            {"fixture_id": "fixture-B"}, {"available_at": "2030-01-02T13:00:00+08:00"},
            {"match_date": "2030-01-02"}, {"value": 1.3},
            {"provider_version": "schema-2"}, {"transform_version": "other"},
        ):
            with self.subTest(changes=changes):
                self.assertFalse(self.snapshot(self.feature(**changes))["passed"])

    def test_feature_rejects_caller_supplied_body_and_wrong_hash(self):
        self.assertFalse(self.snapshot({"verified": True, "value": 1.2})["passed"])
        reference = self.feature()
        self.assertFalse(self.snapshot({**reference, "payload_hash": "wrong"})["passed"])

    def test_feature_rejects_missing_dependency_closure(self):
        self.assertFalse(self.snapshot(self.feature(dependencies=[]))["passed"])

    def test_feature_rejects_unqualified_dependency_despite_verified_parent(self):
        dependency = self.records.append("result_evidence", "history", {
            "verified": False, "match_date": "2030-01-01",
            "event_time": "2030-01-01T18:00:00+08:00",
            "first_seen_at": "2030-01-02T10:00:00+08:00",
            "available_at": "2030-01-02T11:00:00+08:00"})
        self.assertFalse(self.snapshot(self.feature(dependencies=[dependency]))["passed"])

    def test_feature_rejects_same_day_dependency_despite_prior_parent(self):
        dependency = self.records.append("result_evidence", "history", {
            "verified": True, "match_date": "2030-01-02",
            "event_time": "2030-01-02T08:00:00+08:00",
            "first_seen_at": "2030-01-02T10:00:00+08:00",
            "available_at": "2030-01-02T11:00:00+08:00"})
        self.assertFalse(self.snapshot(self.feature(dependencies=[dependency]))["passed"])

    def test_feature_rejects_wrong_dependency_hash(self):
        dependency = self.records.append("result_evidence", "history", {
            "verified": True, "match_date": "2030-01-01",
            "event_time": "2030-01-01T18:00:00+08:00",
            "first_seen_at": "2030-01-02T10:00:00+08:00",
            "available_at": "2030-01-02T11:00:00+08:00"})
        self.assertFalse(self.snapshot(self.feature(
            dependencies=[{**dependency, "payload_hash": "wrong"}]))["passed"])

    def test_feature_rejects_cross_league_or_dependency_available_after_transform(self):
        for change, reason in (
            ({"league": "other"}, "dependency_league_mismatch"),
            ({"available_at": "2030-01-02T12:00:00+08:00"}, "dependency_available_after_parent"),
            ({"verified": 1}, "dependency_unavailable"),
        ):
            with self.subTest(change=change):
                dependency = self.records.append("result_evidence", "history", {
                    "verified": True, "league": "test", "match_date": "2030-01-01",
                    "event_time": "2030-01-01T18:00:00+08:00",
                    "first_seen_at": "2030-01-02T10:00:00+08:00",
                    "available_at": "2030-01-02T11:00:00+08:00", **change})
                result = self.snapshot(self.feature(dependencies=[dependency]))
                self.assertFalse(result["passed"])
                self.assertIn(reason, result["features"]["home_attack"]["dependency_gate"]["errors"])

    def fixture(self):
        return {"league": "la_liga", "season": "2029-30", "home_team": "A",
                "away_team": "B", "kickoff": "2030-01-02T20:00:00+08:00",
                "status": "scheduled"}

    def proof(self, fixture, **changes):
        payload = {"verified": True, "fixture": deepcopy(fixture),
                   "available_at": (self.clock - timedelta(hours=1)).isoformat()}
        payload.update(changes)
        return self.records.append("fixture_evidence", "okooo:123", payload)

    def test_fixture_rejects_evidence_recorded_after_revision_clock(self):
        # 新取得正文不能通过自报旧available_at用于过去的映射。
        past = datetime(2020, 1, 1, tzinfo=BEIJING)
        fixture = self.fixture()
        proof = self.proof(fixture, available_at=past.isoformat())
        with self.assertRaisesRegex(ValueError, "evidence"):
            FixtureRepository(self.root).revise(
                fixture, provider="okooo", provider_id="123", evidence_id=proof["record_id"],
                now=past.isoformat(), key="old-asof")

    def test_fixture_resolution_preserves_versions(self):
        fixtures = FixtureRepository(self.root)
        original = self.fixture()
        proof = self.proof(original)
        first = fixtures.revise(
            original, provider="okooo", provider_id="123", evidence_id=proof["record_id"],
            now=self.clock.isoformat(), key="first")
        revised = {**original, "kickoff": "2030-01-03T20:00:00+08:00"}
        proof = self.proof(revised)
        later = self.clock + timedelta(hours=1)
        second = fixtures.revise(
            revised, provider="okooo", provider_id="123", evidence_id=proof["record_id"],
            now=later.isoformat(), key="second")
        self.assertEqual(first["fixture_id"], second["fixture_id"])
        self.assertEqual(fixtures.resolve("okooo", "123", as_of=self.clock.isoformat())["fixture_revision"], 1)
        self.assertEqual(fixtures.resolve("okooo", "123", as_of=later.isoformat())["fixture_revision"], 2)

    def test_fixture_prediction_rejects_status_and_reverse_identity(self):
        fixtures = FixtureRepository(self.root)
        fixture = self.fixture()
        proof = self.proof(fixture)
        fixtures.revise(fixture, provider="okooo", provider_id="123",
                        evidence_id=proof["record_id"], now=self.clock.isoformat(), key="first")
        query = dict(provider="okooo", provider_id="123", league="la_liga",
                     home="A", away="B", kickoff=fixture["kickoff"], as_of=self.clock.isoformat())
        self.assertTrue(fixtures.prediction_identity(**query)["passed"])
        self.assertFalse(fixtures.prediction_identity(**{**query, "home": "B", "away": "A"})["passed"])

    def test_readonly_queries_do_not_create_missing_database(self):
        self.assertIsNone(self.records.get_record("absent"))
        self.assertEqual(self.records.history("fixture", "absent"), [])
        self.assertEqual(self.records.list_records("fixture"), [])
        self.assertFalse(self.records.path.exists())

    def test_readonly_query_during_uncommitted_writer_sees_prior_revision(self):
        reference = self.records.append("fixture", "A", {"value": 1})
        writer = sqlite3.connect(self.records.path)
        self.addCleanup(writer.close)
        writer.execute("BEGIN IMMEDIATE")
        self.assertEqual(self.records.get_record(reference["record_id"])["payload"], {"value": 1})
        writer.rollback()

    def coverage(self, rows):
        source = self.root / "teams.md"
        source.write_text("temporary-source", encoding="utf-8")
        with patch("result_manager.ResultManager._iter_teams_rows", return_value=iter(rows)), \
                patch("result_manager.ResultManager._teams_md_path", return_value=str(source)):
            return full_schedule_coverage(self.root, {}, before_date="2030-01-02",
                                          as_of=self.clock.isoformat())

    def row(self):
        return {"match_id": "la_liga_20300101_A_B", "external_match_id": "123",
                "league": "la_liga", "match_date": "2030-01-01", "match_time": "20:00",
                "home_team": "A", "away_team": "B", "score_text": "1-1",
                "source_path": str(self.root / "teams.md")}

    def test_coverage_duplicate_same_key_is_visible_and_denominator_unique(self):
        row = self.row()
        result = self.coverage([row, deepcopy(row)])
        self.assertEqual(result["duplicate_schedule_rows"], [row["match_id"]])
        self.assertEqual(result["leagues"]["la_liga"]["past_schedule"], 1)
        self.assertEqual(result["leagues"]["la_liga"]["season_schedule"], 1)
        self.assertEqual(result["status"], "partial")

    def test_coverage_future_rows_not_counted_as_unpredicted(self):
        past = self.row()
        future = {**past, "match_date": "2030-01-03", "match_id": "future", "score_text": "-"}
        result = self.coverage([past, future])
        league = result["leagues"]["la_liga"]
        self.assertEqual(league["season_schedule"], 2)
        self.assertEqual(league["past_schedule"], 1)
        self.assertEqual(league["unpredicted"], 1)
        self.assertEqual(league["confirmed_score"], 1)
        self.assertEqual(league["v2_eligible_records"], 0)
        self.assertFalse(result["deployment_authorized"])

    def test_coverage_missing_score_keeps_four_required_checks(self):
        result = self.coverage([{**self.row(), "score_text": "-"}])
        item = result["missing_results"][0]
        self.assertEqual(item["status"], "verification_required")
        self.assertEqual(item["required_checks"],
                         ["match_identity", "match_status", "schedule_time", "page_layout"])
        self.assertEqual(result["checkpoint_metrics"], [])


if __name__ == "__main__":
    unittest.main()
