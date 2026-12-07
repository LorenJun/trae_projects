import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.repair_shadow_source_conflicts import repair


class RepairShadowSourceConflictsTest(unittest.TestCase):
    def _write_fixture(self, root: Path) -> None:
        runtime = root / ".okooo-scraper" / "runtime"
        schedules = root / ".okooo-scraper" / "schedules" / "premier_league"
        teams = root / "premier_league"
        runtime.mkdir(parents=True)
        schedules.mkdir(parents=True)
        teams.mkdir()
        (root / "okooo_team_aliases.json").write_text("{}", encoding="utf-8")
        (teams / "teams_2025-26.md").write_text(
            "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
            "|---|---|---|---|---|---|\n"
            "| 2026-05-10 | 00:30 | 曼城 | 3-0 | 布伦特福德 | 已结束 |\n"
            "| 2026-05-11 | 03:00 | 甲队 | 2-1 | 乙队 | 已结束 |\n"
            "| 2026-05-12 | 03:00 | 丙队 | 1-1 | 丁队 | 已结束 |\n",
            encoding="utf-8",
        )
        (schedules / "2026-05-10.json").write_text(
            json.dumps({
                "matches": [{
                    "match_id": "1296089",
                    "home_team": "曼城",
                    "away_team": "布伦特",
                }]
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        archive = {
            "1296089": {
                "match_id": "1296089",
                "external_match_id": "1296089",
                "league": "premier_league",
                "match_date": "2026-05-10",
                "home_team": "曼城",
                "away_team": "布伦特",
            },
            "premier_league_20260511_甲队_乙队": {
                "match_id": "premier_league_20260511_甲队_乙队",
                "teams_match_id": "premier_league_20260511_甲队_乙队",
                "external_match_id": "1296089",
                "league": "premier_league",
                "match_date": "2026-05-11",
                "home_team": "甲队",
                "away_team": "乙队",
                "market_review_snapshot": {
                    "available": True,
                    "euro": {
                        "initial": {"home": 2.0, "draw": 3.0, "away": 4.0},
                        "final": {"home": 1.9, "draw": 3.1, "away": 4.2},
                    },
                    "asian": {},
                    "totals": {},
                },
            },
        }
        registry = {
            "1296089": {
                "match_id": "1296089",
                "external_match_id": "1296089",
                "league_code": "premier_league",
                "match_date": "2026-05-10",
                "match_time": "00:30",
                "kickoff_at": "2026-05-10T00:30:00",
                "home_team": "曼城",
                "away_team": "布伦特",
                "last_prediction_timestamp": "2026-05-09T23:00:00",
                "status": "completed",
            },
            "premier_league_20260512_丙队_丁队": {
                "match_id": "premier_league_20260512_丙队_丁队",
                "teams_match_id": "premier_league_20260512_丙队_丁队",
                "league_code": "premier_league",
                "match_date": "2026-05-12",
                "match_time": "03:00",
                "home_team": "丙队",
                "away_team": "丁队",
                "status": "quarantined",
            },
            "premier_league_20260511_甲队_乙队": {
                "match_id": "premier_league_20260511_甲队_乙队",
                "teams_match_id": "premier_league_20260511_甲队_乙队",
                "league_code": "premier_league",
                "match_date": "2026-05-11",
                "match_time": "03:00",
                "home_team": "甲队",
                "away_team": "乙队",
                "status": "completed",
            },
        }
        samples = {"records_by_league": {}}
        for filename, payload in (
            ("prediction_archive.json", archive),
            ("result_sync_registry.json", registry),
            ("prediction_memory_odds_samples.json", samples),
        ):
            (runtime / filename).write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )

    def test_repairs_collision_time_and_finished_scores_idempotently(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_fixture(root)
            targets = {
                "collision_ids": {"1296089"},
                "identity_targets": set(),
            }
            dry_run = repair(root, issue_targets=targets)
            self.assertEqual(dry_run["counts"]["external_ids_detached"], 1)
            self.assertEqual(dry_run["counts"]["as_of_time_filled"], 1)
            self.assertEqual(dry_run["counts"]["scores_filled"], 2)
            self.assertEqual(dry_run["counts"]["mismatch_results_repaired"], 1)
            self.assertGreaterEqual(
                dry_run["counts"]["prediction_times_quarantined"], 1
            )
            self.assertEqual(dry_run["counts"]["markets_quarantined"], 1)

            applied = repair(root, apply=True, issue_targets=targets)
            self.assertGreater(applied["counts"]["field_changes"], 0)
            archive = json.loads(
                (root / ".okooo-scraper/runtime/prediction_archive.json").read_text()
            )
            registry = json.loads(
                (root / ".okooo-scraper/runtime/result_sync_registry.json").read_text()
            )
            self.assertEqual(
                archive["1296089"]["teams_match_id"],
                "premier_league_20260510_曼城_布伦特福德",
            )
            self.assertEqual(
                archive["1296089"]["as_of_time"], "2026-05-09T23:00:00"
            )
            self.assertEqual(
                archive["premier_league_20260511_甲队_乙队"]["external_match_id"], ""
            )
            self.assertEqual(registry["1296089"]["actual_score"], "3-0")
            self.assertEqual(
                registry["premier_league_20260511_甲队_乙队"]["actual_score"], "2-1"
            )
            repaired = registry["premier_league_20260512_丙队_丁队"]
            self.assertEqual(repaired["status"], "completed")
            self.assertEqual(repaired["actual_score"], "1-1")
            self.assertEqual(repaired["actual_winner"], "draw")
            quarantined = archive["premier_league_20260511_甲队_乙队"]
            self.assertEqual(quarantined["historical_eligibility"], "quarantined")
            self.assertEqual(
                quarantined["identity_repair_status"],
                "quarantined_missing_identity",
            )
            self.assertEqual(
                quarantined["prediction_storage_status"],
                "blocked_shadow_prediction",
            )

            second = repair(root, apply=True, issue_targets=targets)
            self.assertEqual(second["counts"]["field_changes"], 0)

    def test_repairs_wrong_external_id_and_quarantines_wrong_market_lineage(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_fixture(root)
            runtime = root / ".okooo-scraper" / "runtime"
            schedules = (
                root / ".okooo-scraper" / "schedules" / "premier_league"
            )
            teams = root / "premier_league" / "teams_2025-26.md"
            teams.write_text(
                teams.read_text(encoding="utf-8")
                + "| 2026-05-13 | 20:00 | 戊队 | 0-0 | 己队 | 已结束 |\n",
                encoding="utf-8",
            )
            (schedules / "2026-05-13.json").write_text(
                json.dumps({
                    "matches": [
                        {
                            "match_id": "1296090",
                            "home_team": "他队",
                            "away_team": "别队",
                        },
                        {
                            "match_id": "1296091",
                            "home_team": "戊队",
                            "away_team": "己队",
                        },
                    ]
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            archive_path = runtime / "prediction_archive.json"
            archive = json.loads(archive_path.read_text(encoding="utf-8"))
            archive["premier_league_20260513_戊队_己队"] = {
                "match_id": "premier_league_20260513_戊队_己队",
                "teams_match_id": "premier_league_20260513_戊队_己队",
                "external_match_id": "1296090",
                "league": "premier_league",
                "match_date": "2026-05-13",
                "home_team": "戊队",
                "away_team": "己队",
                "realtime": {"okooo": {"match_id": "1296090"}},
                "full_prediction": {
                    "external_match_id": "1296090",
                    "realtime": {"okooo": {"match_id": "1296090"}},
                },
            }
            archive_path.write_text(
                json.dumps(archive, ensure_ascii=False), encoding="utf-8"
            )

            applied = repair(
                root, apply=True,
                issue_targets={"collision_ids": set(), "identity_targets": set()},
            )
            self.assertEqual(applied["counts"]["external_ids_corrected"], 1)
            self.assertEqual(
                applied["counts"]["market_identity_quarantined"], 1
            )
            repaired = json.loads(archive_path.read_text(encoding="utf-8"))[
                "premier_league_20260513_戊队_己队"
            ]
            self.assertEqual(repaired["external_match_id"], "1296091")
            self.assertEqual(repaired["realtime"]["okooo"]["match_id"], "1296090")
            self.assertEqual(repaired["market_identity_status"], "quarantined")
            self.assertEqual(
                repaired["full_prediction"]["market_identity_status"],
                "quarantined",
            )

    def test_invalidates_postponed_completed_result(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_fixture(root)
            runtime = root / ".okooo-scraper" / "runtime"
            teams = root / "premier_league" / "teams_2025-26.md"
            teams.write_text(
                teams.read_text(encoding="utf-8")
                + "| 2026-06-20 | 20:00 | 戊队 | - | 己队 | "
                "未开赛 MatchID:1296092；延期改期 |\n",
                encoding="utf-8",
            )
            registry_path = runtime / "result_sync_registry.json"
            registry = json.loads(registry_path.read_text(encoding="utf-8"))
            registry["premier_league_20260513_戊队_己队"] = {
                "match_id": "premier_league_20260513_戊队_己队",
                "teams_match_id": "premier_league_20260513_戊队_己队",
                "external_match_id": "1296092",
                "league_code": "premier_league",
                "match_date": "2026-05-13",
                "match_time": "20:00",
                "home_team": "戊队",
                "away_team": "己队",
                "status": "completed",
                "actual_score": "0-0",
                "actual_winner": "draw",
                "result_synced_at": "2026-05-14T10:00:00",
                "last_error": "",
            }
            registry_path.write_text(
                json.dumps(registry, ensure_ascii=False), encoding="utf-8"
            )
            archive_path = runtime / "prediction_archive.json"
            archive = json.loads(archive_path.read_text(encoding="utf-8"))
            archive["premier_league_20260513_戊队_己队"] = {
                "match_id": "premier_league_20260513_戊队_己队",
                "teams_match_id": "premier_league_20260513_戊队_己队",
                "external_match_id": "1296092",
                "league": "premier_league",
                "match_date": "2026-05-13",
                "home_team": "戊队",
                "away_team": "己队",
                "actual_score": "0-0",
                "actual_winner": "draw",
                "full_prediction": {
                    "actual_score": "0-0",
                    "actual_winner": "draw",
                },
            }
            archive_path.write_text(
                json.dumps(archive, ensure_ascii=False), encoding="utf-8"
            )

            applied = repair(
                root, apply=True,
                issue_targets={"collision_ids": set(), "identity_targets": set()},
            )
            self.assertEqual(
                applied["counts"]["postponed_results_quarantined"], 2
            )
            repaired = json.loads(registry_path.read_text(encoding="utf-8"))[
                "premier_league_20260513_戊队_己队"
            ]
            self.assertEqual(repaired["status"], "pending")
            self.assertEqual(repaired["match_date"], "2026-06-20")
            self.assertEqual(repaired["actual_score"], "")
            self.assertEqual(repaired["actual_winner"], "")
            self.assertEqual(repaired["result_synced_at"], "")
            self.assertEqual(
                repaired["last_error"], "result_invalidated_by_teams_sot"
            )
            quarantined = json.loads(archive_path.read_text(encoding="utf-8"))[
                "premier_league_20260513_戊队_己队"
            ]
            self.assertEqual(quarantined["status"], "quarantined")
            self.assertEqual(quarantined["actual_score"], "")
            self.assertEqual(quarantined["actual_winner"], "")
            self.assertEqual(quarantined["match_date"], "2026-06-20")
            self.assertEqual(
                quarantined["teams_match_id"],
                "premier_league_20260620_戊队_己队",
            )
            self.assertEqual(
                quarantined["full_prediction"]["actual_score"], ""
            )
            self.assertEqual(
                quarantined["historical_quarantine_reason"],
                "fixture_postponed_or_cancelled",
            )


if __name__ == "__main__":
    unittest.main()
