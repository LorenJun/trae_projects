import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from scripts.migrate_shadow_store import ensure_current_shadow_store, migrate
from storage.shadow_store import ShadowStore


class ShadowStoreMigrationTest(unittest.TestCase):
    def _write_sources(self, root: Path):
        runtime = root / ".okooo-scraper" / "runtime"
        runtime.mkdir(parents=True)
        archive = {
            "archive-a": {
                "match_id": "premier_league_20261110_甲队_乙队",
                "teams_match_id": "premier_league_20261110_甲队_乙队",
                "external_match_id": "123",
                "league": "premier_league",
                "match_date": "2026-11-10",
                "home_team": "甲队",
                "away_team": "乙队",
                "prediction": "主胜",
                "confidence": 0.6,
                "top_scores": [["1-0", 0.2], ["2-0", 0.1]],
                "archived_at": "2026-11-10T10:00:00",
                "market_review_snapshot": {
                    "available": True,
                    "euro": {
                        "initial": {"home": 2.0, "draw": 3.2, "away": 3.5},
                        "final": {"home": 1.9, "draw": 3.3, "away": 3.8},
                    },
                    "asian": {
                        "initial": {
                            "handicap_value": -0.5, "home_water": 1.9, "away_water": 1.9
                        },
                        "final": {
                            "handicap_value": -0.5, "home_water": 1.8, "away_water": 2.0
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
                "match_id": "premier_league_20261110_甲队_乙队",
                "teams_match_id": "premier_league_20261110_甲队_乙队",
                "external_match_id": "999",
                "league_code": "premier_league",
                "match_date": "2026-11-10",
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
            "updated_at": "2026-11-10",
            "limit": 10,
            "total_candidates": 1,
            "completed_samples": 1,
            "records_by_league": {
                "premier_league": [{
                    "match_id": "premier_league_20261110_甲队_乙队",
                    "match_date": "2026-11-10",
                    "home_team": "甲队",
                    "away_team": "乙队",
                    "prediction": "主胜",
                    "actual_score": "2-0",
                    "欧赔": {
                        "initial": {"home": 2, "draw": 3.2, "away": 3.5},
                        "final": {"home": 1.9, "draw": 3.3, "away": 3.8},
                    },
                    "亚值": {
                        "initial": {"handicap_value": -0.5, "home_water": 1.9, "away_water": 1.9},
                        "final": {"handicap_value": -0.5, "home_water": 1.8, "away_water": 2.0},
                    },
                    "大小球": {
                        "initial": {"line": 2.5, "over": 1.9, "under": 1.9},
                        "final": {"line": 2.5, "over": 1.8, "under": 2.0},
                    },
                }]
            },
        }
        for name, value in (
            ("prediction_archive.json", archive),
            ("result_sync_registry.json", registry),
            ("prediction_memory_odds_samples.json", samples),
        ):
            (runtime / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def test_migration_is_idempotent_and_preserves_unknown_time(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_sources(root)
            db = root / "shadow.sqlite3"
            first = migrate(root, db)
            second = migrate(root, db)

            self.assertEqual(first["database"], second["database"])
            self.assertTrue(second["idempotent_reuse"])
            self.assertEqual(first["database"]["matches"], 1)
            self.assertEqual(first["database"]["source_records"], 3)
            self.assertEqual(first["database"]["prediction_history"], 3)
            self.assertEqual(first["database"]["market_snapshot_history"], 2)
            self.assertEqual(first["database"]["three_market_complete"], 2)
            self.assertEqual(first["issues_by_type"]["identity_conflict"], 1)
            self.assertNotIn("external_id_collision", first["issues_by_type"])

            connection = sqlite3.connect(db)
            try:
                prediction = connection.execute(
                    "SELECT as_of_time,archived_at FROM predictions "
                    "WHERE source_name='prediction_archive'"
                ).fetchone()
                self.assertIsNone(prediction[0])
                self.assertEqual(prediction[1], "2026-11-10T10:00:00")
                external_id = connection.execute(
                    "SELECT external_match_id FROM matches"
                ).fetchone()[0]
                self.assertEqual(external_id, "123")
                schema_version = connection.execute(
                    "SELECT value FROM schema_metadata WHERE key='schema_version'"
                ).fetchone()[0]
                self.assertEqual(schema_version, "3")
                history = connection.execute(
                    "SELECT version,frozen,COUNT(*) FROM prediction_history "
                    "GROUP BY version,frozen"
                ).fetchone()
                self.assertEqual(history, (1, 1, 3))
            finally:
                connection.close()

    def test_rebuild_recreates_same_projection(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_sources(root)
            db = root / "shadow.sqlite3"
            first = migrate(root, db)
            rebuilt = migrate(root, db, rebuild=True)
            self.assertEqual(first["database"], rebuilt["database"])
            self.assertFalse(rebuilt["idempotent_reuse"])

    def test_ensure_current_rebuilds_after_source_change(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_sources(root)
            db = root / "shadow.sqlite3"
            first = ensure_current_shadow_store(root, db)
            current = ensure_current_shadow_store(root, db)
            self.assertTrue(first["rebuilt"])
            self.assertFalse(current["rebuilt"])

            registry_path = (
                root / ".okooo-scraper/runtime/result_sync_registry.json"
            )
            registry = json.loads(registry_path.read_text(encoding="utf-8"))
            registry["registry-a"]["result_synced_at"] = "2026-11-10T22:00:00"
            registry_path.write_text(
                json.dumps(registry, ensure_ascii=False), encoding="utf-8"
            )
            refreshed = ensure_current_shadow_store(root, db)
            self.assertTrue(refreshed["rebuilt"])
            self.assertNotEqual(
                first["source_bundle_hash"], refreshed["source_bundle_hash"]
            )
            self.assertEqual(refreshed["audit"]["quick_check"], "ok")

    def test_plain_migrate_rebuilds_changed_sources_and_removes_stale_current_rows(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_sources(root)
            db = root / "shadow.sqlite3"
            first = migrate(root, db)
            self.assertEqual(first["database"]["source_records"], 3)

            archive_path = root / ".okooo-scraper/runtime/prediction_archive.json"
            archive = json.loads(archive_path.read_text(encoding="utf-8"))
            archive["archive-a"]["prediction"] = "平局"
            archive_path.write_text(
                json.dumps(archive, ensure_ascii=False), encoding="utf-8"
            )
            samples_path = (
                root
                / ".okooo-scraper/runtime/prediction_memory_odds_samples.json"
            )
            samples = json.loads(samples_path.read_text(encoding="utf-8"))
            samples["records_by_league"] = {}
            samples["total_candidates"] = 0
            samples["completed_samples"] = 0
            samples_path.write_text(
                json.dumps(samples, ensure_ascii=False), encoding="utf-8"
            )

            refreshed = migrate(root, db)

            self.assertTrue(refreshed["automatic_rebuild"])
            self.assertTrue(refreshed["source_count_check"])
            self.assertEqual(refreshed["database"]["source_records"], 2)
            self.assertEqual(
                refreshed["database"]["sources"].get(
                    "prediction_memory_odds_samples", 0
                ),
                0,
            )
            connection = sqlite3.connect(db)
            try:
                prediction = connection.execute(
                    "SELECT prediction FROM predictions "
                    "WHERE source_name='prediction_archive' "
                    "AND source_key='archive-a'"
                ).fetchone()
                stale_current = connection.execute(
                    "SELECT COUNT(*) FROM predictions "
                    "WHERE source_name='prediction_memory_odds_samples'"
                ).fetchone()[0]
                archived_history = connection.execute(
                    "SELECT COUNT(*) FROM prediction_history "
                    "WHERE source_name='prediction_memory_odds_samples'"
                ).fetchone()[0]
            finally:
                connection.close()
            self.assertEqual(prediction, ("平局",))
            self.assertEqual(stale_current, 0)
            self.assertEqual(archived_history, 1)

    def test_duplicate_sample_match_ids_preserve_all_source_records(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_sources(root)
            samples_path = (
                root
                / ".okooo-scraper/runtime/prediction_memory_odds_samples.json"
            )
            samples = json.loads(samples_path.read_text(encoding="utf-8"))
            duplicate = dict(samples["records_by_league"]["premier_league"][0])
            duplicate["actual_score"] = "1-1"
            samples["records_by_league"]["premier_league"].append(duplicate)
            samples_path.write_text(
                json.dumps(samples, ensure_ascii=False), encoding="utf-8"
            )

            result = migrate(root, root / "shadow.sqlite3")
            self.assertEqual(result["database"]["source_records"], 4)
            self.assertNotIn("source_key_payload_conflict", result["issues_by_type"])

    def test_rebuild_preserves_and_increments_prediction_history(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_sources(root)
            db = root / "shadow.sqlite3"
            migrate(root, db)
            archive_path = root / ".okooo-scraper/runtime/prediction_archive.json"
            archive = json.loads(archive_path.read_text(encoding="utf-8"))
            archive["archive-a"]["prediction"] = "平局"
            archive_path.write_text(
                json.dumps(archive, ensure_ascii=False), encoding="utf-8"
            )

            rebuilt = migrate(root, db, rebuild=True)
            self.assertEqual(rebuilt["database"]["prediction_history"], 4)
            connection = sqlite3.connect(db)
            try:
                rows = connection.execute(
                    "SELECT version FROM prediction_history "
                    "WHERE source_name='prediction_archive' "
                    "AND source_key='archive-a' ORDER BY version"
                ).fetchall()
                projection_version = connection.execute(
                    "SELECT version FROM predictions "
                    "WHERE source_name='prediction_archive' "
                    "AND source_key='archive-a'"
                ).fetchone()[0]
            finally:
                connection.close()
            self.assertEqual(rows, [(1,), (2,)])
            self.assertEqual(projection_version, 2)
            reused = migrate(root, db)
            self.assertTrue(reused["idempotent_reuse"])
            self.assertEqual(
                reused["database"]["prediction_history"],
                rebuilt["database"]["prediction_history"],
            )

    def test_current_read_connection_rebuilds_stale_projection(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_sources(root)
            db = root / "shadow.sqlite3"
            migrate(root, db)
            archive_path = root / ".okooo-scraper/runtime/prediction_archive.json"
            archive = json.loads(archive_path.read_text(encoding="utf-8"))
            archive["archive-a"]["prediction"] = "客胜"
            archive_path.write_text(
                json.dumps(archive, ensure_ascii=False), encoding="utf-8"
            )

            connection = ShadowStore(db).current_read_connection(root)
            try:
                prediction = connection.execute(
                    "SELECT prediction,version FROM predictions "
                    "WHERE source_name='prediction_archive' "
                    "AND source_key='archive-a'"
                ).fetchone()
            finally:
                connection.close()
            self.assertEqual(tuple(prediction), ("客胜", 2))


if __name__ == "__main__":
    unittest.main()
