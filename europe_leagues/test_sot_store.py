import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from scripts.migrate_sot_candidate import migrate
from storage.sot_store import SCHEMA_VERSION, SotConflictError, SotStore


class SotStoreTest(unittest.TestCase):
    def _store_with_match(self, root: Path) -> SotStore:
        store = SotStore(root / "candidate.sqlite3")
        with store.transaction() as connection:
            connection.execute(
                "INSERT INTO matches("
                "match_id,external_match_id,teams_match_id,league_code,"
                "match_date,kickoff_at,home_team,away_team,identity_status,"
                "created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "match-1",
                    "1001",
                    "premier_league_20261112_甲队_乙队",
                    "premier_league",
                    "2026-11-12",
                    "2026-11-12T20:00:00+08:00",
                    "甲队",
                    "乙队",
                    "verified",
                    "2026-11-11T00:00:00+00:00",
                    "2026-11-11T00:00:00+00:00",
                ),
            )
        return store

    def test_raw_capture_is_idempotent_and_append_only(self):
        with TemporaryDirectory() as folder:
            store = self._store_with_match(Path(folder))
            first = store.append_raw_capture(
                source_name="okooo",
                request_fingerprint="request-1",
                payload={"match_id": "1001", "odds": [2.0, 3.2, 3.6]},
                match_id="match-1",
                external_match_id="1001",
                captured_at="2026-11-11T10:00:00+08:00",
            )
            second = store.append_raw_capture(
                source_name="okooo",
                request_fingerprint="request-1",
                payload={"match_id": "1001", "odds": [2.0, 3.2, 3.6]},
                match_id="match-1",
                external_match_id="1001",
                captured_at="2026-11-11T10:00:00+08:00",
            )
            self.assertEqual(first, second)
            self.assertEqual(store.summary()["raw_captures"], 1)

            with self.assertRaises(sqlite3.IntegrityError):
                with store.transaction() as connection:
                    connection.execute(
                        "UPDATE raw_captures SET capture_status='changed' "
                        "WHERE capture_id=?",
                        (first,),
                    )

    def test_formal_prediction_requires_qualified_snapshot_and_is_frozen(self):
        with TemporaryDirectory() as folder:
            store = self._store_with_match(Path(folder))
            capture_id = store.append_raw_capture(
                source_name="okooo",
                request_fingerprint="request-1",
                payload={"market": "raw"},
                match_id="match-1",
                captured_at="2026-11-11T10:00:00+08:00",
            )
            blocked_snapshot = store.append_market_snapshot(
                match_id="match-1",
                capture_id=capture_id,
                payload={"market": "missing_totals"},
                captured_at="2026-11-11T10:00:00+08:00",
                euro_complete=True,
                asian_complete=True,
                totals_complete=False,
                is_prematch=True,
                normalizer_version="test",
            )
            with self.assertRaisesRegex(
                SotConflictError, "formal_prediction_requires_qualified_snapshot"
            ):
                store.freeze_prediction(
                    match_id="match-1",
                    market_snapshot_id=blocked_snapshot,
                    as_of_time="2026-11-11T10:01:00+08:00",
                    decision={"prediction": "主胜"},
                    model_version="test",
                    policy_hash="policy-1",
                    storage_mode="league_sot",
                )

            qualified_snapshot = store.append_market_snapshot(
                match_id="match-1",
                capture_id=capture_id,
                payload={"market": "complete"},
                captured_at="2026-11-11T10:02:00+08:00",
                euro_complete=True,
                asian_complete=True,
                totals_complete=True,
                is_prematch=True,
                normalizer_version="test",
            )
            prediction_id = store.freeze_prediction(
                match_id="match-1",
                market_snapshot_id=qualified_snapshot,
                as_of_time="2026-11-11T10:03:00+08:00",
                decision={
                    "prediction": "主胜",
                    "predicted_winner": "home",
                    "confidence": 0.6,
                    "probabilities": {"home": 0.6, "draw": 0.25, "away": 0.15},
                },
                model_version="test",
                policy_hash="policy-1",
                storage_mode="league_sot",
            )
            duplicate = store.freeze_prediction(
                match_id="match-1",
                market_snapshot_id=qualified_snapshot,
                as_of_time="2026-11-11T10:03:00+08:00",
                decision={
                    "prediction": "主胜",
                    "predicted_winner": "home",
                    "confidence": 0.6,
                    "probabilities": {"home": 0.6, "draw": 0.25, "away": 0.15},
                },
                model_version="test",
                policy_hash="policy-1",
                storage_mode="league_sot",
            )
            self.assertEqual(prediction_id, duplicate)
            summary = store.summary()
            self.assertEqual(summary["prediction_versions"], 1)
            self.assertEqual(summary["outbox_events"], 1)

            with self.assertRaises(sqlite3.IntegrityError):
                with store.transaction() as connection:
                    connection.execute(
                        "UPDATE prediction_versions SET prediction='平局' "
                        "WHERE prediction_id=?",
                        (prediction_id,),
                    )

    def test_result_write_uses_optimistic_version_and_outbox(self):
        with TemporaryDirectory() as folder:
            store = self._store_with_match(Path(folder))
            first = store.write_result(
                match_id="match-1",
                status="completed",
                home_score=2,
                away_score=0,
                winner="home",
                source_name="okooo",
                payload={"score": "2-0"},
                expected_previous_version=0,
            )
            self.assertEqual(first, 1)
            duplicate = store.write_result(
                match_id="match-1",
                status="completed",
                home_score=2,
                away_score=0,
                winner="home",
                source_name="okooo",
                payload={"score": "2-0"},
                expected_previous_version=0,
            )
            self.assertEqual(duplicate, 1)
            with self.assertRaisesRegex(SotConflictError, "result_version_conflict"):
                store.write_result(
                    match_id="match-1",
                    status="completed",
                    home_score=2,
                    away_score=1,
                    winner="home",
                    source_name="manual",
                    payload={"score": "2-1"},
                    expected_previous_version=0,
                )
            summary = store.summary()
            self.assertEqual(summary["results"], 1)
            self.assertEqual(summary["result_versions"], 1)
            self.assertEqual(summary["outbox_events"], 2)
            connection = store.read_connection()
            try:
                self.assertEqual({row[0] for row in connection.execute(
                    "SELECT event_type FROM outbox_events")},
                    {"result.recorded", "result.derivatives"})
            finally:
                connection.close()

    def test_derivative_enqueue_failure_rolls_back_result_and_version(self):
        with TemporaryDirectory() as folder:
            store = self._store_with_match(Path(folder))
            with store.transaction() as connection:
                connection.execute(
                    "CREATE TRIGGER fail_derivative BEFORE INSERT ON outbox_events "
                    "WHEN NEW.event_type='result.derivatives' "
                    "BEGIN SELECT RAISE(ABORT,'derivative_enqueue_failed'); END")
            with self.assertRaisesRegex(sqlite3.IntegrityError, "derivative_enqueue_failed"):
                store.write_result(match_id="match-1", status="completed", home_score=2,
                    away_score=0, winner="home", source_name="isolated", payload={"score": "2-0"},
                    expected_previous_version=0)
            summary = store.summary()
            self.assertEqual(summary["results"], 0)
            self.assertEqual(summary["result_versions"], 0)
            self.assertEqual(summary["outbox_events"], 0)

    def test_derivative_backfill_is_current_version_only_and_idempotent(self):
        with TemporaryDirectory() as folder:
            store = self._store_with_match(Path(folder))
            for away, previous in ((0, 0), (1, 1)):
                store.write_result(match_id="match-1", status="completed", home_score=2,
                    away_score=away, winner="home", source_name="isolated",
                    payload={"score": f"2-{away}"}, expected_previous_version=previous)
            with store.transaction() as connection:
                connection.execute("DELETE FROM outbox_events WHERE event_type='result.derivatives'")
                before_results = [tuple(row) for row in connection.execute("SELECT * FROM results")]
                before_versions = [tuple(row) for row in connection.execute("SELECT * FROM result_versions")]
            store.recover_result_derivative_events()
            self.assertEqual(store.metadata("result_derivatives_backfilled_v1"), "true")
            connection = store.read_connection()
            try:
                events = [dict(row) for row in connection.execute(
                    "SELECT * FROM outbox_events WHERE event_type='result.derivatives'")]
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0]["aggregate_version"], 2)
                self.assertEqual(events[0]["status"], "pending")
                self.assertEqual([tuple(row) for row in connection.execute("SELECT * FROM results")],
                                 before_results)
                self.assertEqual([tuple(row) for row in connection.execute("SELECT * FROM result_versions")],
                                 before_versions)
            finally:
                connection.close()
            store.mark_outbox_done(events[0]["event_id"])
            store.recover_result_derivative_events()
            store.mark_outbox_retry(events[0]["event_id"], "late concurrent failure")
            connection = store.read_connection()
            try:
                final = [dict(row) for row in connection.execute(
                    "SELECT * FROM outbox_events WHERE event_type='result.derivatives'")]
                self.assertEqual(len(final), 1)
                self.assertEqual(final[0]["status"], "done")
                self.assertEqual(final[0]["attempt_count"], 0)
                self.assertIsNone(final[0]["last_error"])
            finally:
                connection.close()


class SotCandidateMigrationTest(unittest.TestCase):
    def _write_sources(self, root: Path) -> None:
        runtime = root / ".okooo-scraper/runtime"
        runtime.mkdir(parents=True)
        archive = {
            "archive-a": {
                "match_id": "premier_league_20261112_甲队_乙队",
                "teams_match_id": "premier_league_20261112_甲队_乙队",
                "external_match_id": "123",
                "league": "premier_league",
                "match_date": "2026-11-12",
                "match_time": "20:00",
                "home_team": "甲队",
                "away_team": "乙队",
                "prediction": "主胜",
                "as_of_time": "2026-11-11T10:00:00+08:00",
                "archived_at": "2026-11-11T10:00:00+08:00",
                "market_review_snapshot": {
                    "available": True,
                    "captured_at": "2026-11-11T09:59:00+08:00",
                    "euro": {
                        "initial": {"home": 2.0, "draw": 3.2, "away": 3.5},
                        "final": {"home": 1.9, "draw": 3.3, "away": 3.8},
                    },
                    "asian": {
                        "initial": {
                            "handicap_value": -0.5,
                            "home_water": 1.9,
                            "away_water": 1.9,
                        },
                        "final": {
                            "handicap_value": -0.5,
                            "home_water": 1.8,
                            "away_water": 2.0,
                        },
                    },
                    "totals": {
                        "initial": {"line": 2.5, "over": 1.9, "under": 1.9},
                        "final": {"line": 2.5, "over": 1.8, "under": 2.0},
                    },
                },
            }
        }
        registry = {
            "registry-a": {
                "match_id": "premier_league_20261112_甲队_乙队",
                "teams_match_id": "premier_league_20261112_甲队_乙队",
                "external_match_id": "123",
                "league_code": "premier_league",
                "match_date": "2026-11-12",
                "match_time": "20:00",
                "home_team": "甲队",
                "away_team": "乙队",
                "prediction": "主胜",
                "status": "completed",
                "actual_score": "2-0",
                "actual_winner": "主胜",
            }
        }
        samples = {
            "records_by_league": {
                "premier_league": [
                    {
                        "match_id": "premier_league_20261112_甲队_乙队",
                        "match_date": "2026-11-12",
                        "home_team": "甲队",
                        "away_team": "乙队",
                        "prediction": "主胜",
                        "actual_score": "2-0",
                    }
                ]
            }
        }
        for name, payload in (
            ("prediction_archive.json", archive),
            ("result_sync_registry.json", registry),
            ("prediction_memory_odds_samples.json", samples),
        ):
            (runtime / name).write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )

    def test_migration_is_read_only_idempotent_and_not_cut_over(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_sources(root)
            source_hashes = {
                path.name: path.read_bytes()
                for path in (root / ".okooo-scraper/runtime").glob("*.json")
            }
            db_path = root / "candidate.sqlite3"
            first = migrate(root, db_path)
            second = migrate(root, db_path)

            self.assertFalse(first["machine_sot_ready"])
            self.assertEqual(first["machine_sot"], "json")
            self.assertTrue(first["audit"]["source_count_check"])
            self.assertEqual(first["audit"]["quick_check"], "ok")
            self.assertEqual(first["audit"]["foreign_key_errors"], 0)
            self.assertFalse(first["audit"]["machine_sot"])
            self.assertEqual(first["database"]["legacy_source_records"], 3)
            self.assertEqual(
                first["database"]["prediction_versions"]
                - first["database"]["blocked_prediction_audits"],
                1,
            )
            self.assertTrue(second["idempotent_reuse"])
            for name, content in source_hashes.items():
                self.assertEqual(
                    (root / ".okooo-scraper/runtime" / name).read_bytes(),
                    content,
                )

            connection = sqlite3.connect(db_path)
            try:
                version = connection.execute(
                    "SELECT value FROM schema_metadata WHERE key='schema_version'"
                ).fetchone()[0]
                machine_sot = connection.execute(
                    "SELECT value FROM schema_metadata WHERE key='machine_sot'"
                ).fetchone()[0]
            finally:
                connection.close()
            self.assertEqual(version, str(SCHEMA_VERSION))
            self.assertEqual(machine_sot, "false")


if __name__ == "__main__":
    unittest.main()
