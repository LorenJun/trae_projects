"""历史单源的真实原文闭包、消费窗口、目标ID匹配和备份回归。"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from domain.historical_native import SCHEMA, record_historical_identity
from domain.native_qualification import record_native_leaf, verify_native_identity, verify_native_leaf
from domain.evidence_dependencies import feature_dependency_gate
from domain.feature_transforms import record_native_feature, verify_feature_transform
from scripts.capture_understat_history import capture_history_case
from scripts.complete_production_data import complete_events
from storage.backup import backup_ledger, restore_ledger, verify_ledger
from storage.revisions import RevisionRepository
from test_native_fixture_helpers import native_clock, native_sources, native_target


class HistoricalNativeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repository = RevisionRepository(self.tmp.name)
        self.at = datetime(2035, 10, 2, 12, tzinfo=timezone.utc)
        self.fixture = {"fixture_id": "la_liga:understat:1900", "league": "la_liga",
            "season": "2035-36", "home_team": "A", "away_team": "B",
            "kickoff": "2035-10-01T12:00:00+00:00", "status": "finished"}
        _, self.source, _, self.event = native_sources(
            self.repository, self.fixture, at=self.at)

    def identity(self, fixture=None):
        with native_clock(self.at):
            return record_historical_identity(self.repository, fixture or self.fixture,
                source_response=self.source, provider_id=self.event)

    def leaf(self, kind="xg_evidence"):
        identity = self.identity()
        with native_clock(self.at):
            return record_native_leaf(self.repository, identity, kind=kind)

    def test_single_original_qualifies_xg_and_result_without_second_source(self):
        with patch("domain.source_capture.capture_sofascore_event_page",
                   side_effect=AssertionError("second source must not be accessed")), native_clock(self.at):
            report = capture_history_case(self.tmp.name,
                understat_reference=self.source, understat_event_id=self.event)
        self.assertFalse(report["cross_source_identity_verified"])
        self.assertFalse(report["independent_90minute_score_verified"])
        self.assertEqual(report["score_period"], "provider_unspecified")
        for kind, ref in report["leaves"].items():
            row = self.repository.get_record(ref["record_id"])
            checked = verify_native_leaf(self.repository, row, as_of=self.at.isoformat(),
                                         cutoff_date="2035-10-02")
            self.assertEqual(checked["qualification_mode"], SCHEMA)
            self.assertIsNone(checked["corroborating_fact"])
            self.assertEqual(len(checked["bindings"]), 3)
            self.assertTrue(feature_dependency_gate(self.repository, ref,
                as_of=self.at.isoformat(), cutoff_date="2035-10-02")["passed"])
            self.assertEqual(row["recorded_at"], self.at.isoformat())
            if kind == "xg_evidence":
                self.assertEqual(row["payload"]["home_xg"], 1.2)
            else:
                self.assertEqual(checked["label"], 0)
        self.assertEqual(self.repository.list_records("model_activation"), [])
        self.assertEqual(self.repository.list_records("published_prediction"), [])

    def test_same_day_and_future_availability_are_rejected(self):
        ref = self.leaf()
        for before, cutoff in ((self.at.isoformat(), "2035-10-01"),
                               ((self.at - timedelta(seconds=1)).isoformat(), "2035-10-02")):
            self.assertFalse(feature_dependency_gate(
                self.repository, ref, as_of=before, cutoff_date=cutoff)["passed"])

    def test_identity_id_time_season_name_status_conflicts_roll_back(self):
        for change in ({"home_team": "Alias"}, {"season": "2034-35"},
                       {"kickoff": "2035-10-01T13:00:00+00:00"},
                       {"status": "scheduled"}, {"league": "ligue_1"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.identity({**self.fixture, **change})
        self.assertEqual(self.repository.list_records("fixture_evidence"), [])
        with native_clock(self.at), self.assertRaises(ValueError):
            record_historical_identity(self.repository, self.fixture,
                source_response=self.source, provider_id="missing-event")

    def test_cannot_use_single_history_schema_for_unfinished_target(self):
        future = {**self.fixture, "kickoff": "2035-10-03T12:00:00+00:00", "status": "scheduled"}
        _, source, _, event = native_sources(self.repository, future, at=self.at,
                                             under_changes={"isResult": False})
        with native_clock(self.at), self.assertRaises(ValueError):
            record_historical_identity(self.repository, future, source_response=source, provider_id=event)

    def test_forged_team_alias_second_source_and_values_are_rejected(self):
        ref = self.leaf()
        row = self.repository.get_record(ref["record_id"])
        for change in ({"home_xg": 999}, {"source_id": "fake"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_native_leaf(self.repository, {**row, "payload": {**row["payload"], **change}},
                                   as_of=self.at.isoformat())
        original = self.repository.get_record(row["payload"]["source_identity"]["record_id"])["payload"]
        for change in ({"native_home_team_id": "999"}, {"alias_binding": {}},
                       {"corroborating_source": self.source}):
            with native_clock(self.at):
                forged = self.repository.append("fixture_evidence", "forged", {**original, **change})
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_native_identity(self.repository, forged, self.fixture, before=self.at.isoformat())

    def test_source_hash_is_rechecked(self):
        ref = self.leaf()
        altered = {**self.source, "payload_hash": "0" * 64}
        row = self.repository.get_record(ref["record_id"])
        with self.assertRaises(ValueError):
            verify_native_leaf(self.repository, {**row, "payload": {
                **row["payload"], "source_response": altered}}, as_of=self.at.isoformat())
        source_row = self.repository.get_record(self.source["record_id"])
        with patch.object(self.repository, "get_record", side_effect=lambda rid:
            {**source_row, "payload": {**source_row["payload"], "raw_sha256": "0" * 64}}
            if rid == self.source["record_id"] else RevisionRepository.get_record(self.repository, rid)):
            with self.assertRaises(ValueError):
                verify_native_leaf(self.repository, row, as_of=self.at.isoformat())

    def test_team_means_and_league_rate_use_target_understat_ids(self):
        ref = self.leaf()
        target_fixture = {**self.fixture, "fixture_id": "future",
                          "kickoff": "2035-10-03T12:00:00+00:00", "status": "scheduled"}
        target, identity = native_target(self.repository, target_fixture, at=self.at)
        expected = {"home_xg_for_mean": 1.2, "home_xg_against_mean": .7,
                    "away_xg_for_mean": .7, "away_xg_against_mean": 1.2,
                    "home_attack": 1.2 / .95}
        for name, value in expected.items():
            with native_clock(self.at):
                feature = record_native_feature(self.repository, feature_name=name,
                    target_fixture=target, target_identity=identity, dependencies=[ref],
                    window_start="2035-09-01", provider_version="native-1",
                    **({"population_source": self.source} if name == "home_attack" else {}))
            row = self.repository.get_record(feature["record_id"])
            checked = verify_feature_transform(self.repository, row, as_of=self.at.isoformat(),
                                               cutoff_date="2035-10-03")
            self.assertAlmostEqual(checked["value"], value)
            self.assertTrue(feature_dependency_gate(self.repository, feature,
                as_of=self.at.isoformat(), cutoff_date="2035-10-03")["passed"])
        with TemporaryDirectory() as directory:
            backup = Path(directory) / "copy.sqlite3"
            backup_ledger(self.tmp.name, backup)
            restored_dir = Path(directory) / "restored"
            restore_ledger(backup, restored_dir)
            restored = RevisionRepository(restored_dir)
            self.assertTrue(feature_dependency_gate(restored, feature,
                as_of=self.at.isoformat(), cutoff_date="2035-10-03")["passed"])

    def test_changed_understat_id_cannot_match_by_same_display_name(self):
        ref = self.leaf()
        future = {**self.fixture, "fixture_id": "future",
                  "kickoff": "2035-10-03T12:00:00+00:00", "status": "scheduled"}
        sofa, under, sofa_id, under_id = native_sources(self.repository, future, at=self.at,
            sofa_changes={"status": {"type": "notstarted"}},
            under_changes={"isResult": False, "h": {"id": "999", "title": "A"}})
        from domain.native_qualification import record_native_identity
        from storage.fixtures import FixtureRepository
        with native_clock(self.at):
            identity = record_native_identity(self.repository, future, source_response=sofa,
                provider_id=sofa_id, corroborating_source=under, corroborating_event_id=under_id)
            target = FixtureRepository(self.tmp.name).revise(future, provider="sofascore",
                provider_id=sofa_id, evidence_id=identity["record_id"], now=self.at.isoformat(), key="future")
            with self.assertRaisesRegex(ValueError, "identity_conflict"):
                record_native_feature(self.repository, feature_name="home_xg_for_mean",
                    target_fixture=target, target_identity=identity, dependencies=[ref],
                    window_start="2035-09-01", provider_version="native-1")

    def test_backup_restores_single_source_leaves_and_rejects_bad_mapping(self):
        refs = [self.leaf(kind) for kind in ("xg_evidence", "result_evidence")]
        with TemporaryDirectory() as directory:
            backup = Path(directory) / "copy.sqlite3"
            backup_ledger(self.tmp.name, backup)
            restore_ledger(backup, Path(directory) / "restored")
            restored = RevisionRepository(Path(directory) / "restored")
            for ref in refs:
                self.assertEqual(self.repository.get_record(ref["record_id"]),
                                 restored.get_record(ref["record_id"]))
                self.assertTrue(feature_dependency_gate(restored, ref,
                    as_of=self.at.isoformat(), cutoff_date="2035-10-02")["passed"])
        original = self.repository.get_record(self.identity()["record_id"])["payload"]
        with native_clock(self.at):
            self.repository.append("fixture_evidence", "forged", {**original, "native_home_team_id": "999"})
        with self.assertRaisesRegex(ValueError, "backup_native_history"):
            verify_ledger(self.repository.path)

    def test_batch_history_needs_no_discovery_or_browser(self):
        with native_clock(self.at), patch("scripts.complete_production_data.capture",
                 side_effect=AssertionError("network must not be used")):
            complete_events(None, self.repository, Path(self.tmp.name), [{
                "league": "la_liga", "native_event_id": self.event, "understat_source": self.source}], 1)
        import json
        output = json.loads((Path(self.tmp.name) / "single_source_history_completion.json").read_text())
        self.assertEqual(output["la_liga:" + self.event]["status"], "IDENTITY_AND_LEAVES_QUALIFIED")


if __name__ == "__main__":
    unittest.main()
