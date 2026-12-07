from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import sqlite3
import unittest
from unittest.mock import patch

from storage.archive import PredictionArchiveStore
from storage.sot_persistence import SotPersistenceFacade
from storage.sot_store import SotConflictError


def complete_market(captured_at: str):
    return {
        "captured_at": captured_at,
        "欧赔": {
            "initial": {"home": 2.2, "draw": 3.25, "away": 3.4},
            "final": {"home": 2.1, "draw": 3.2, "away": 3.5},
        },
        "亚值": {
            "final": {
                "handicap_value": -0.25,
                "home_water": 1.91,
                "away_water": 1.95,
            }
        },
        "大小球": {"final": {"line": 2.5, "over": 1.92, "under": 1.94}},
    }


class SotRuntimeTest(unittest.TestCase):
    def prediction(self, match_id="fixture-1", **changes):
        return {
            "match_id": match_id, "league": "premier_league",
            "match_date": "2026-11-12", "match_time": "20:00",
            "home_team": match_id, "away_team": "乙队",
            "prediction": "主胜", "predicted_winner": "home",
            "market_snapshot": complete_market("2026-11-12T18:59:00+08:00"),
            "as_of_time": "2026-11-12T19:00:00+08:00",
            "over_under": {"line": 2.5, "over": .6, "under": .4},
            **changes,
        }

    def primary(self, folder):
        facade = SotPersistenceFacade(folder)
        facade.save_state(mode="dual_write")
        facade.store().set_metadata("machine_sot", "true")
        facade.save_state(mode="sqlite_primary", machine_sot=True)
        return facade

    def test_invalid_evidence_clocks_are_audited_without_freezing(self):
        cases = [
            {"as_of_time": "invalid-date"},
            {"as_of_time": "2026-11-12"},
            {"as_of_time": "2026-11-12T20:00:00+08:00"},
            {"as_of_time": "2026-11-12T20:01:00+08:00"},
            {"as_of_time": "2026-11-12T18:58:00+08:00"},
            {"generated_at": "invalid-date"},
            {"generated_at": "2026-11-12T20:01:00+08:00"},
            {"market_snapshot": complete_market("")},
        ]
        for changes in cases:
            with self.subTest(changes=changes), TemporaryDirectory() as folder:
                facade = self.primary(folder)
                receipt = facade.record_prediction_entry(self.prediction(**changes))
                self.assertEqual(receipt["status"], "audit_only")
                connection = facade.store().read_connection()
                try:
                    self.assertEqual(connection.execute(
                        "SELECT COUNT(*) FROM prediction_versions WHERE status='frozen_prematch'"
                    ).fetchone()[0], 0)
                finally:
                    connection.close()
                self.assertEqual(facade.store().summary()["blocked_prediction_audits"], 1)
                if "market_snapshot" in changes:
                    self.assertEqual(receipt["captured_at"], None)

    def test_direct_store_rejects_invalid_decision_time_even_with_snapshot_flags(self):
        with TemporaryDirectory() as folder:
            facade = self.primary(folder)
            receipt = facade.record_prediction_entry(self.prediction())
            for time in ("invalid", "2026-11-12T20:01:00+08:00", "2026-11-12T18:58:00+08:00"):
                with self.subTest(time=time), self.assertRaises(SotConflictError):
                    facade.store().freeze_prediction(
                        match_id=receipt["match_id"], market_snapshot_id=receipt["snapshot_id"],
                        as_of_time=time, decision={"prediction": "客胜"}, model_version="test",
                        policy_hash=time, storage_mode="runtime_only",
                    )

    def test_result_view_clears_stale_payload_and_keeps_frozen_original(self):
        for status in ("pending", "quarantined", "missing"):
            with self.subTest(status=status), TemporaryDirectory() as folder:
                facade = self.primary(folder)
                receipt = facade.record_prediction_entry(self.prediction(
                    actual_score="2-1", actual_winner="home", actual_result="主胜",
                    status="completed", full_prediction={"actual_score": "2-1", "actual_winner": "home"},
                ))
                facade.record_result({"match_id": receipt["match_id"], "actual_score": "2-1",
                                      "actual_winner": "home"})
                self.assertEqual(facade.load_archive_view()["fixture-1"]["actual_score"], "2-1")
                with facade.store().transaction() as connection:
                    if status == "missing":
                        connection.execute("DELETE FROM results")
                    else:
                        connection.execute(
                            "UPDATE results SET status=?,home_score=NULL,away_score=NULL,winner=NULL",
                            (status,),
                        )
                entry = facade.load_archive_view()["fixture-1"]
                for current in (entry, entry["full_prediction"]):
                    self.assertNotIn("actual_score", current)
                    self.assertNotIn("actual_winner", current)
                self.assertEqual(entry["result_status"], "pending" if status == "missing" else status)
                connection = facade.store().read_connection()
                try:
                    original = json.loads(connection.execute(
                        "SELECT decision_payload_json FROM prediction_versions"
                    ).fetchone()[0])
                    self.assertEqual(original["actual_score"], "2-1")
                finally:
                    connection.close()

    def test_primary_save_requires_explicit_revision_and_protects_decisions(self):
        with TemporaryDirectory() as folder:
            facade = self.primary(folder)
            facade.record_prediction_entry(self.prediction())
            archive_store = PredictionArchiveStore(folder)
            entry = archive_store.load()
            entry["fixture-1"]["runtime_profile"] = {"dimension_schema_version": "new"}
            entry["fixture-1"]["full_prediction"] = {
                "league_code": "premier_league", "realtime": {"okooo": {"snapshot_dir": "英超"}},
            }
            with self.assertRaisesRegex(RuntimeError, "explicit_metadata_revision"):
                archive_store.save(entry)
            archive_store.save_metadata(entry)
            self.assertEqual(archive_store.load()["fixture-1"]["runtime_profile"],
                             {"dimension_schema_version": "new"})
            with self.assertRaisesRegex(SotConflictError, "version_conflict"):
                entry["fixture-1"]["runtime_profile"] = {"dimension_schema_version": "stale"}
                archive_store.save_metadata(entry)
            modified = archive_store.load()
            modified["fixture-1"]["prediction"] = "客胜"
            with self.assertRaisesRegex(SotConflictError, "frozen_archive_field_change"):
                archive_store.save_metadata(modified)
            connection = facade.store().read_connection()
            try:
                original = json.loads(connection.execute(
                    "SELECT decision_payload_json FROM prediction_versions"
                ).fetchone()[0])
                self.assertNotIn("runtime_profile", original)
                self.assertEqual(connection.execute(
                    "SELECT COUNT(*) FROM archive_metadata_revisions"
                ).fetchone()[0], 1)
            finally:
                connection.close()
            with self.assertRaises(sqlite3.IntegrityError):
                with facade.store().transaction() as connection:
                    connection.execute("DELETE FROM archive_metadata_revisions")

    def test_runtime_profile_migration_updates_primary_and_is_idempotent(self):
        from result_manager import ResultManager
        with TemporaryDirectory() as folder:
            facade = self.primary(folder)
            facade.record_prediction_entry(self.prediction())
            manager = ResultManager(folder)
            first = manager.migrate_prediction_archive_runtime_profiles()
            self.assertEqual(first["migrated_records"], 1)
            view = PredictionArchiveStore(folder).load()["fixture-1"]
            self.assertEqual(view["runtime_profile"], manager._normalized_prediction_runtime_profile())
            self.assertEqual(manager.migrate_prediction_archive_runtime_profiles()["migrated_records"], 0)
            manager._save_prediction_archive(manager._load_prediction_archive())
            self.assertEqual(json.loads(PredictionArchiveStore(folder).path.read_text())["fixture-1"]["runtime_profile"],
                             view["runtime_profile"])

    def test_runtime_only_result_is_written_to_primary_before_compatibility_export(self):
        from result_manager import ResultManager
        with TemporaryDirectory() as folder:
            facade = self.primary(folder)
            facade.record_prediction_entry(self.prediction("100123", external_match_id="100123"))
            manager = ResultManager(folder)
            manager.save_runtime_only_result({"external_match_id": "100123"}, 2, 1,
                                             refresh_derivatives=False)
            entry = PredictionArchiveStore(folder).load()["100123"]
            self.assertEqual(entry["actual_score"], "2-1")
            self.assertEqual(json.loads(PredictionArchiveStore(folder).path.read_text())["100123"]["actual_score"], "2-1")

    def test_sqlite_only_changes_refresh_consumers_and_cache_hashes(self):
        from domain.recent_review import _load_prediction_archive
        from domain.review_learning import PredictionReviewLearningService
        from domain.favorite_confidence_learner import refresh_favorite_confidence_rows
        from domain.operation_weight_learner import refresh_operation_weights
        from runtime.memory_samples import _memory_source_state
        from runtime.rag_store import _rag_source_state
        from storage.archive import archive_source_bytes
        from storage._jsonio import atomic_write_json
        with TemporaryDirectory() as folder:
            facade = self.primary(folder)
            archive_path = PredictionArchiveStore(folder).path
            atomic_write_json(archive_path, {})
            before = (_memory_source_state(folder), _rag_source_state(folder))
            facade.record_prediction_entry(self.prediction())
            self.assertEqual(list(_load_prediction_archive(folder)), ["fixture-1"])
            lookup = PredictionReviewLearningService(folder)._load_archive_ou_prob_lookup()
            self.assertTrue(lookup)
            after = (_memory_source_state(folder), _rag_source_state(folder))
            self.assertNotEqual(before[0], after[0])
            self.assertNotEqual(before[1], after[1])
            expected_hash = hashlib.sha256(archive_source_bytes(folder)).hexdigest()
            refreshed = refresh_favorite_confidence_rows(facade.paths)
            self.assertEqual(json.loads(Path(refreshed["path"]).read_text())["archive_hash"], expected_hash)
            self.assertEqual(refresh_operation_weights(facade.paths)["scope"]["archive_hash"], expected_hash)
            with facade.store().transaction() as connection:
                connection.execute("UPDATE matches SET identity_status='conflict'")
            quarantined = (_memory_source_state(folder), _rag_source_state(folder))
            self.assertNotEqual(after[0], quarantined[0])
            self.assertNotEqual(after[1], quarantined[1])
            self.assertEqual(_load_prediction_archive(folder)["fixture-1"]["historical_eligibility"],
                             "quarantined")
            refreshed = refresh_favorite_confidence_rows(facade.paths)
            self.assertTrue(refreshed["refreshed"])
            self.assertNotEqual(json.loads(Path(refreshed["path"]).read_text())["archive_hash"], expected_hash)
            self.assertNotEqual(refresh_operation_weights(facade.paths)["scope"]["archive_hash"], expected_hash)
            self.assertEqual(json.loads(archive_path.read_text()), {})

    def test_export_concurrent_write_is_left_pending_and_next_export_is_complete(self):
        from storage._jsonio import atomic_write_json
        with TemporaryDirectory() as folder:
            facade = self.primary(folder)
            facade.record_prediction_entry(self.prediction())
            target = facade.paths.runtime_file("export.json")
            atomic_write_json(target, {"stale": {"actual_score": "9-9"}})

            def write_with_concurrent_prediction(path, archive):
                facade.record_prediction_entry(self.prediction("fixture-2"))
                atomic_write_json(path, archive)

            with patch("storage.sot_persistence.atomic_write_json", side_effect=write_with_concurrent_prediction):
                exported = facade.export_archive(target)
            self.assertEqual(exported["record_count"], 1)
            self.assertEqual(set(json.loads(target.read_text())), {"fixture-1"})
            self.assertEqual(facade.store().summary()["pending_outbox"], 1)
            self.assertEqual(exported["output_hash"], hashlib.sha256(target.read_bytes()).hexdigest())
            self.assertEqual(facade.export_archive(target)["record_count"], 2)
            self.assertEqual(facade.store().summary()["pending_outbox"], 0)
            self.assertEqual(facade.export_archive(target)["record_count"], 2)

    def test_export_write_failure_does_not_acknowledge(self):
        with TemporaryDirectory() as folder:
            facade = self.primary(folder)
            facade.record_prediction_entry(self.prediction())
            with patch("storage.sot_persistence.atomic_write_json", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(OSError, "disk full"):
                    facade.export_archive()
            self.assertEqual(facade.store().summary()["pending_outbox"], 1)
            connection = facade.store().read_connection()
            try:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM export_manifests").fetchone()[0], 0)
            finally:
                connection.close()

    def test_export_ack_failure_rolls_back_manifest_and_can_retry(self):
        with TemporaryDirectory() as folder:
            facade = self.primary(folder)
            facade.record_prediction_entry(self.prediction())
            with facade.store().transaction() as connection:
                connection.execute(
                    "CREATE TRIGGER test_ack_failure BEFORE UPDATE ON outbox_events "
                    "BEGIN SELECT RAISE(ABORT,'ack_failed'); END"
                )
            with self.assertRaisesRegex(sqlite3.IntegrityError, "ack_failed"):
                facade.export_archive()
            self.assertEqual(facade.store().summary()["pending_outbox"], 1)
            with facade.store().transaction() as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM export_manifests").fetchone()[0], 0)
                connection.execute("DROP TRIGGER test_ack_failure")
            facade.export_archive()
            self.assertEqual(facade.store().summary()["pending_outbox"], 0)

    def test_shadow_mode_does_not_create_database(self):
        with TemporaryDirectory() as folder:
            facade = SotPersistenceFacade(folder)
            result = facade.record_capture(payload={"raw": True})
            self.assertEqual(result["status"], "disabled")
            self.assertFalse(
                Path(folder, ".okooo-scraper/runtime/prediction_sot_candidate.sqlite3").exists()
            )

    def test_dual_write_freezes_prediction_records_result_and_reads_primary(self):
        with TemporaryDirectory() as folder:
            facade = SotPersistenceFacade(folder)
            facade.save_state(mode="dual_write")
            market = complete_market("2026-11-11T10:00:00+08:00")
            prediction = {
                "match_id": "premier_league_20261112_甲队_乙队",
                "internal_match_id": "premier_league_20261112_甲队_乙队",
                "external_match_id": "1001",
                "teams_match_id": "premier_league_20261112_甲队_乙队",
                "league": "premier_league",
                "match_date": "2026-11-12",
                "match_time": "20:00",
                "home_team": "甲队",
                "away_team": "乙队",
                "prediction": "主胜",
                "predicted_winner": "home",
                "confidence": 0.62,
                "final_probabilities": {
                    "home": 0.62,
                    "draw": 0.23,
                    "away": 0.15,
                },
                "market_snapshot": market,
                "as_of_time": "2026-11-11T10:00:00+08:00",
                "model_version": "test@1",
                "policy_hash": "policy-1",
                "storage_mode": "league_sot",
            }
            frozen = facade.record_prediction_entry(prediction)
            self.assertEqual(frozen["status"], "frozen_prematch")

            result = facade.record_result(
                {
                    "match_id": prediction["match_id"],
                    "external_match_id": "1001",
                    "teams_match_id": prediction["teams_match_id"],
                    "league": "premier_league",
                    "match_date": "2026-11-12",
                    "match_time": "20:00",
                    "home_team": "甲队",
                    "away_team": "乙队",
                    "actual_score": "2-1",
                    "actual_winner": "home",
                }
            )
            self.assertEqual(result["result_version"], 1)

            store = facade.store()
            store.set_metadata("machine_sot", "true")
            facade.save_state(mode="sqlite_primary", machine_sot=True)
            archive = PredictionArchiveStore(folder).load()
            entry = archive[prediction["match_id"]]
            self.assertEqual(entry["prediction"], "主胜")
            self.assertEqual(entry["actual_score"], "2-1")
            self.assertEqual(entry["actual_result"], "主胜")

            exported = facade.export_archive()
            self.assertEqual(exported["record_count"], 1)
            self.assertEqual(store.summary()["pending_outbox"], 1)
            connection = store.read_connection()
            try:
                self.assertEqual([row[0] for row in connection.execute(
                    "SELECT event_type FROM outbox_events WHERE status='pending'")],
                    ["result.derivatives"])
            finally:
                connection.close()
            facade.export_archive()
            self.assertEqual(store.summary()["pending_outbox"], 1)

    def test_incomplete_market_is_audit_only_and_quarantined(self):
        with TemporaryDirectory() as folder:
            facade = SotPersistenceFacade(folder)
            facade.save_state(mode="dual_write")
            market = complete_market("2026-11-11T10:00:00+08:00")
            market["大小球"] = {"final": {}}
            result = facade.record_prediction_entry(
                {
                    "match_id": "match-2",
                    "external_match_id": "1002",
                    "league": "la_liga",
                    "match_date": "2026-11-12",
                    "match_time": "20:00",
                    "home_team": "丙队",
                    "away_team": "丁队",
                    "prediction": "平局",
                    "predicted_winner": "draw",
                    "market_snapshot": market,
                    "as_of_time": "2026-11-11T10:00:00+08:00",
                }
            )
            self.assertEqual(result["status"], "audit_only")
            summary = facade.store().summary()
            self.assertEqual(summary["prediction_versions"], 1)
            self.assertEqual(summary["blocked_prediction_audits"], 1)
            self.assertEqual(summary["quality_events"], 1)

    def test_json_rollback_restores_legacy_archive_reads(self):
        with TemporaryDirectory() as folder:
            store = PredictionArchiveStore(folder)
            store.save({"legacy": {"match_id": "legacy", "prediction": "客胜"}})
            facade = SotPersistenceFacade(folder)
            facade.save_state(mode="json_rollback", reason="test")
            self.assertEqual(store.load()["legacy"]["prediction"], "客胜")


if __name__ == "__main__":
    unittest.main()
