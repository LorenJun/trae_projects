import json
import shutil
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from domain.live import LiveRefreshService
from domain.odds import HistoricalOddsReference
from domain.persistence import PredictionPersistenceService
from domain.postprocess import PredictionPostprocessService
from domain.prediction_evidence import certified_prediction, prematch_status
from enhanced_prediction_workflow import EnhancedPredictor, validate_schedule_cache_payload
from import_players_from_csv import import_csv
from result_manager import ResultManager
from runtime.memory_samples import (
    build_prediction_memory_samples,
    load_prediction_memory_samples,
    sync_prediction_memory_samples,
)
from runtime.paths import EuropeLeaguesPaths


class PredictionPersistenceSideEffectTest(unittest.TestCase):
    def setUp(self):
        # 此组隔离验证写入顺序/身份装配，历史夹具不是可发布输入。
        # 真实质量/时序/终审边界由 test_publication_boundary 独立验证。
        gate = patch("domain.publication.validate_for_publication", side_effect=lambda result, **kwargs: result)
        gate.start()
        self.addCleanup(gate.stop)
        # 编排器直接导入的终审别名也在测试侧隔离；不把旧夹具当生产资格。
        workflow_gate = patch("enhanced_prediction_workflow.validate_for_publication",
                              side_effect=lambda result, **kwargs: result)
        workflow_gate.start()
        self.addCleanup(workflow_gate.stop)
        snapshot_dir = tempfile.TemporaryDirectory()
        self.addCleanup(snapshot_dir.cleanup)
        self.fixture_root = snapshot_dir.name
        shutil.copytree(Path(__file__).parent / "config", Path(self.fixture_root) / "config")
        from domain.evidence_records import freeze_run_inputs
        frozen = patch("domain.evidence_records.freeze_run_inputs",
                       side_effect=lambda base_dir, **kwargs: freeze_run_inputs(snapshot_dir.name, **kwargs))
        frozen.start()
        self.addCleanup(frozen.stop)
        publisher = patch("domain.publisher.Publisher.freeze", return_value={
            "published": True, "record_id": "isolated-publication",
            "semantic_hash": "isolated-hash"})
        publisher.start()
        self.addCleanup(publisher.stop)

    def test_teams_rows_expose_external_match_id_from_note(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base_dir = Path(temp_dir)
            league_dir = base_dir / "premier_league"
            league_dir.mkdir(parents=True)
            (league_dir / "teams_2026-27.md").write_text(
                "| 2026-08-29 | 19:30 | 利物浦 | 2-2 | 诺丁汉森林 | 已结束 MatchID:1331784 |\n",
                encoding="utf-8",
            )

            rows = list(ResultManager(str(base_dir))._iter_teams_rows())

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["external_match_id"], "1331784")

    def test_persist_prediction_batch_archives_updates_memory_registers_result_sync_and_refreshes_accuracy(self):
        class DummyResultManager:
            def __init__(self):
                self.refresh_count = 0

            def _find_existing_teams_match_id(self, league_code, match_date, home_team, away_team):
                return f"{league_code}_{match_date.replace('-', '')}_{home_team}_{away_team}"

            def _runtime_only_match_id(self, external_match_id, league_code, match_date, home_team, away_team):
                return external_match_id or f"{league_code}_{match_date.replace('-', '')}_{home_team}_{away_team}"

            def save_prediction_from_enhanced(self, result, league_code):
                events.append(("archive", result["home_team"], result["away_team"], league_code))
                return {}

            def update_accuracy_stats(self):
                self.refresh_count += 1
                return {"overall": {}}

        manager = DummyResultManager()
        service = PredictionPersistenceService(base_dir="/tmp", cache=None, result_manager=manager)
        events = []

        def fake_update_memory(result, sync_derivatives=True):
            events.append(("memory", result["home_team"], result["away_team"], sync_derivatives))

        def fake_register(base_dir, result):
            events.append(("sync", base_dir, result["home_team"], result["away_team"]))
            return dict(result)

        with patch.object(service, "update_prediction_memory", side_effect=fake_update_memory) as mock_memory, patch(
            "domain.persistence.register_prediction_result_sync", side_effect=fake_register
        ) as mock_register, patch("domain.persistence.sync_prediction_memory_samples") as mock_samples, patch(
            "domain.persistence.sync_rag_index"
        ) as mock_rag, patch.object(manager, "update_accuracy_stats", wraps=manager.update_accuracy_stats) as mock_refresh:
            summary = service.persist_prediction_batch(
                [
                    {"match_id": "a", "match_date": "2026-05-18", "home_team": "阿森纳", "away_team": "切尔西", "prediction": "主胜"},
                    {"match_id": "b", "match_date": "2026-05-18", "home_team": "曼联", "away_team": "利物浦", "prediction": "平局"},
                ],
                "premier_league",
            )

        self.assertEqual(manager.refresh_count, 1)
        mock_refresh.assert_called_once_with()
        self.assertEqual(mock_memory.call_count, 2)
        self.assertEqual(mock_register.call_count, 2)
        mock_samples.assert_called_once_with("/tmp", limit=100)
        mock_rag.assert_called_once_with("/tmp", limit=200)
        self.assertEqual(
            events,
            [
                ("archive", "阿森纳", "切尔西", "premier_league"),
                ("memory", "阿森纳", "切尔西", False),
                ("sync", "/tmp", "阿森纳", "切尔西"),
                ("archive", "曼联", "利物浦", "premier_league"),
                ("memory", "曼联", "利物浦", False),
                ("sync", "/tmp", "曼联", "利物浦"),
            ],
        )
        self.assertTrue(summary["accuracy_refreshed"])
        self.assertTrue(summary["persisted"]["batch_mode"])
        self.assertTrue(summary["persisted"]["archived"])
        self.assertTrue(summary["persisted"]["memory_updated"])
        self.assertTrue(summary["persisted"]["result_sync_registered"])
        self.assertEqual(summary["persisted"]["archive_count"], 2)
        self.assertEqual(summary["persisted"]["memory_update_count"], 2)
        self.assertEqual(summary["persisted"]["result_sync_registration_count"], 2)

    def test_persist_prediction_batch_uses_ligue1_canonical_ids(self):
        archived_payloads = []
        registered_payloads = []

        class DummyResultManager:
            def __init__(self):
                self.refresh_count = 0

            def _find_existing_teams_match_id(self, league_code, match_date, home_team, away_team):
                return f"{league_code}_{match_date.replace('-', '')}_{home_team}_{away_team}"

            def _runtime_only_match_id(self, external_match_id, league_code, match_date, home_team, away_team):
                return external_match_id or f"{league_code}_{match_date.replace('-', '')}_{home_team}_{away_team}"

            def save_prediction_from_enhanced(self, result, league_code):
                archived_payloads.append(
                    {
                        "league_code": league_code,
                        "internal_match_id": result["internal_match_id"],
                        "teams_match_id": result["teams_match_id"],
                        "storage_mode": result["storage_mode"],
                    }
                )
                return {}

            def update_accuracy_stats(self):
                self.refresh_count += 1
                return {"overall": {}}

        manager = DummyResultManager()
        service = PredictionPersistenceService(base_dir="/tmp", cache=None, result_manager=manager)

        with patch.object(service, "update_prediction_memory"), patch(
            "domain.persistence.register_prediction_result_sync",
            side_effect=lambda base_dir, result: (registered_payloads.append(dict(result)) or dict(result)),
        ), patch("domain.persistence.sync_prediction_memory_samples"), patch("domain.persistence.sync_rag_index"):
            summary = service.persist_prediction_batch(
                [
                    {
                        "match_id": "okooo-1327001",
                        "match_date": "2026-05-18",
                        "home_team": "里昂",
                        "away_team": "朗斯",
                        "prediction": "客胜",
                        "confidence": 0.34,
                        "strength_diff": -6.5,
                        "market_snapshot": {
                            "欧赔": {"final": {"home": 2.95, "draw": 3.28, "away": 2.31}},
                            "亚值": {"final": {"handicap_value": 0.25}},
                        },
                    }
                ],
                "ligue_1",
            )

        self.assertEqual(manager.refresh_count, 1)
        self.assertEqual(len(archived_payloads), 1)
        self.assertEqual(archived_payloads[0]["league_code"], "ligue_1")
        self.assertEqual(archived_payloads[0]["internal_match_id"], "ligue_1_20260518_里昂_朗斯")
        self.assertEqual(archived_payloads[0]["teams_match_id"], "ligue_1_20260518_里昂_朗斯")
        self.assertEqual(archived_payloads[0]["storage_mode"], "league_sot")
        self.assertEqual(len(registered_payloads), 1)
        self.assertEqual(registered_payloads[0]["league_code"], "ligue_1")
        self.assertEqual(registered_payloads[0]["league_name"], "法甲")
        self.assertEqual(registered_payloads[0]["teams_match_id"], "ligue_1_20260518_里昂_朗斯")
        self.assertIn("strength_diff", registered_payloads[0])
        self.assertIn("asian_line", registered_payloads[0])
        self.assertIn("euro_closing_odds", registered_payloads[0])
        self.assertTrue(summary["accuracy_refreshed"])
        self.assertTrue(summary["persisted"]["archived"])
        self.assertTrue(summary["persisted"]["memory_updated"])
        self.assertTrue(summary["persisted"]["result_sync_registered"])

    def test_persist_prediction_batch_skips_invalid_items_and_counts_runtime_only_archives(self):
        class DummyResultManager:
            def __init__(self):
                self.refresh_count = 0

            def _find_existing_teams_match_id(self, league_code, match_date, home_team, away_team):
                return ""

            def _runtime_only_match_id(self, external_match_id, league_code, match_date, home_team, away_team):
                return external_match_id or f"{league_code}_{match_date.replace('-', '')}_{home_team}_{away_team}"

            def save_prediction_from_enhanced(self, result, league_code):
                archived_ids.append(result["internal_match_id"])
                return {}

            def update_accuracy_stats(self):
                self.refresh_count += 1
                return {"overall": {}}

        manager = DummyResultManager()
        service = PredictionPersistenceService(base_dir="/tmp", cache=None, result_manager=manager)
        archived_ids = []
        memory_calls = []
        sync_calls = []

        def fake_update_memory(result, sync_derivatives=True):
            memory_calls.append((result["internal_match_id"], sync_derivatives))

        def fake_register(base_dir, result):
            sync_calls.append(result["internal_match_id"])
            return dict(result)

        with patch.object(service, "update_prediction_memory", side_effect=fake_update_memory), patch(
            "domain.persistence.register_prediction_result_sync", side_effect=fake_register
        ), patch("domain.persistence.sync_prediction_memory_samples") as mock_samples, patch(
            "domain.persistence.sync_rag_index"
        ) as mock_rag:
            summary = service.persist_prediction_batch(
                [
                    None,
                    {"prediction_blocked": True, "home_team": "跳过主队", "away_team": "跳过客队", "prediction": "主胜"},
                    {"home_team": "缺日期主队", "away_team": "缺日期客队"},
                    {"match_id": "runtime-1", "match_date": "2026-05-19", "home_team": "罗马", "away_team": "勒沃库森", "prediction": "平局"},
                ],
                "europa_league",
            )

        self.assertEqual(manager.refresh_count, 1)
        self.assertEqual(archived_ids, ["runtime-1"])
        self.assertEqual(memory_calls, [("runtime-1", False)])
        self.assertEqual(sync_calls, ["runtime-1"])
        mock_samples.assert_called_once_with("/tmp", limit=100)
        mock_rag.assert_called_once_with("/tmp", limit=200)
        self.assertTrue(summary["persisted"]["archived"])
        self.assertEqual(summary["persisted"]["archive_count"], 1)
        self.assertEqual(summary["persisted"]["memory_update_count"], 1)
        self.assertEqual(summary["persisted"]["result_sync_registration_count"], 1)

    def test_persist_prediction_batch_records_derivative_sync_error_without_raising(self):
        class DummyResultManager:
            def update_accuracy_stats(self):
                return {"overall": {}}

            def _find_existing_teams_match_id(self, league_code, match_date, home_team, away_team):
                return f"{league_code}_{match_date.replace('-', '')}_{home_team}_{away_team}"

            def _runtime_only_match_id(self, external_match_id, league_code, match_date, home_team, away_team):
                return external_match_id or f"{league_code}_{match_date.replace('-', '')}_{home_team}_{away_team}"

            def save_prediction_from_enhanced(self, result, league_code):
                return {}

        service = PredictionPersistenceService(base_dir="/tmp", cache=None, result_manager=DummyResultManager())

        with patch.object(service, "update_prediction_memory") as mock_memory, patch(
            "domain.persistence.register_prediction_result_sync", side_effect=lambda base_dir, result: dict(result)
        ), patch("domain.persistence.sync_prediction_memory_samples", side_effect=RuntimeError("sync failed")), patch(
            "domain.persistence.sync_rag_index"
        ) as mock_rag:
            summary = service.persist_prediction_batch(
                [
                    {"match_id": "a", "match_date": "2026-05-18", "home_team": "阿森纳", "away_team": "切尔西", "prediction": "主胜"},
                ],
                "premier_league",
            )

        mock_memory.assert_called_once_with(
            {"match_id": "a", "match_date": "2026-05-18", "home_team": "阿森纳", "away_team": "切尔西", "prediction": "主胜", "external_match_id": "", "internal_match_id": "premier_league_20260518_阿森纳_切尔西", "teams_match_id": "premier_league_20260518_阿森纳_切尔西", "storage_mode": "league_sot", "league_code": "premier_league", "league": "premier_league", "league_name": "英超", "predicted_winner": "home", "persisted": {"enabled": True, "archived": True, "memory_updated": True, "memory_status": {"status": "updated"}, "result_sync_registered": True}},
            sync_derivatives=False,
        )
        mock_rag.assert_not_called()
        self.assertEqual(summary["persisted"]["error"], "sync failed")

    def test_generate_prediction_report_uses_batch_level_side_effects_only(self):
        predictor = EnhancedPredictor.__new__(EnhancedPredictor)

        class DummySnapshotRepository:
            def get_matches_from_odds_snapshots(self, league_code, match_date):
                return [{"home_team": "阿斯顿维拉", "away_team": "利物浦", "current_odds": {}}]

            def get_matches_from_odds_history(self, league_code, match_date):
                return []

            def fill_missing_current_odds(self, league_code, match_date, matches):
                return matches

        class DummyReportingService:
            def get_sample_matches(self, league_code):
                return []

        class DummyLiveRefreshService:
            def __init__(self):
                self.calls = []

            def refresh_report_match_odds(self, **kwargs):
                self.calls.append(kwargs)
                return kwargs["current_odds"] or {}

        class DummyPersistenceService:
            def __init__(self):
                self.batch_calls = []

            def persist_prediction_batch(self, predictions, league_code):
                self.batch_calls.append((league_code, len(predictions)))
                return {
                    "prediction_count": len(predictions),
                    "accuracy_refreshed": True,
                    "persisted": {
                        "enabled": True,
                        "archived": False,
                        "memory_updated": True,
                        "result_sync_registered": True,
                        "batch_mode": True,
                        "memory_update_count": len(predictions),
                        "result_sync_registration_count": len(predictions),
                    },
                }

        class DummyWriteback:
            def __init__(self):
                self.calls = []

            def teams_file_path(self, league_code):
                self.calls.append(("path", league_code))
                return "/tmp/premier_league_teams.md"

            def write_predictions(self, league_code, match_date, predictions):
                self.calls.append(("write_batch", league_code, match_date, len(predictions)))
                return 1

        predict_calls = []

        def fake_predict_match(home_team, away_team, league_code, match_date, **kwargs):
            predict_calls.append(kwargs)
            return {"home_team": home_team, "away_team": away_team, "prediction": "主胜"}

        predictor.snapshot_repository = DummySnapshotRepository()
        predictor.reporting_service = DummyReportingService()
        predictor.live_refresh_service = DummyLiveRefreshService()
        predictor.persistence_service = DummyPersistenceService()
        predictor.writeback = DummyWriteback()
        predictor.predict_match = fake_predict_match
        predictor._load_schedule_matches = lambda _league_code, _match_date: {"status": "missing", "reason": "schedule_cache_missing", "matches": []}

        with patch("enhanced_prediction_workflow.os.path.exists", return_value=True):
            report = predictor.generate_prediction_report(
                "premier_league",
                "2026-05-16",
                persist=True,
                write_teams=True,
            )

        self.assertEqual(len(predict_calls), 1)
        self.assertFalse(predict_calls[0]["persist"])
        self.assertEqual(predictor.live_refresh_service.calls[0]["match_id"], "")
        self.assertEqual(predictor.live_refresh_service.calls[0]["match_time"], "")
        self.assertEqual(predictor.writeback.calls, [("path", "premier_league"), ("write_batch", "premier_league", "2026-05-16", 1)])
        self.assertEqual(predictor.persistence_service.batch_calls, [("premier_league", 1)])
        self.assertTrue(report["teams_updated"])
        self.assertEqual(report["teams_file"], "/tmp/premier_league_teams.md")
        self.assertTrue(report["accuracy_refreshed"])
        self.assertTrue(report["persisted"]["memory_updated"])
        self.assertTrue(report["persisted"]["result_sync_registered"])
        self.assertEqual(report["persisted"]["memory_update_count"], 1)
        self.assertEqual(report["persisted"]["result_sync_registration_count"], 1)

    def test_generate_prediction_report_does_not_mark_teams_updated_when_writeback_changes_zero_rows(self):
        predictor = EnhancedPredictor.__new__(EnhancedPredictor)

        class DummySnapshotRepository:
            def get_matches_from_odds_snapshots(self, league_code, match_date):
                return [{"home_team": "阿斯顿维拉", "away_team": "利物浦", "current_odds": {}}]

            def get_matches_from_odds_history(self, league_code, match_date):
                return []

            def fill_missing_current_odds(self, league_code, match_date, matches):
                return matches

        class DummyReportingService:
            def get_sample_matches(self, league_code):
                return []

        class DummyLiveRefreshService:
            def refresh_report_match_odds(self, **kwargs):
                return kwargs["current_odds"] or {}

        class DummyPersistenceService:
            def persist_prediction_batch(self, predictions, league_code):
                return {
                    "prediction_count": len(predictions),
                    "accuracy_refreshed": True,
                    "persisted": {
                        "enabled": True,
                        "archived": False,
                        "memory_updated": True,
                        "result_sync_registered": True,
                    },
                }

        class DummyWriteback:
            def __init__(self):
                self.calls = []

            def teams_file_path(self, league_code):
                self.calls.append(("path", league_code))
                return "/tmp/premier_league_teams.md"

            def write_predictions(self, league_code, match_date, predictions):
                self.calls.append(("write_batch", league_code, match_date, len(predictions)))
                return 0

        predictor.snapshot_repository = DummySnapshotRepository()
        predictor.reporting_service = DummyReportingService()
        predictor.live_refresh_service = DummyLiveRefreshService()
        predictor.persistence_service = DummyPersistenceService()
        predictor.writeback = DummyWriteback()
        predictor.predict_match = lambda home_team, away_team, league_code, match_date, **kwargs: {
            "home_team": home_team,
            "away_team": away_team,
            "prediction": "主胜",
        }
        predictor._load_schedule_matches = lambda _league_code, _match_date: {"status": "missing", "reason": "schedule_cache_missing", "matches": []}

        with patch("enhanced_prediction_workflow.os.path.exists", return_value=True):
            report = predictor.generate_prediction_report(
                "premier_league",
                "2026-05-16",
                persist=True,
                write_teams=True,
            )

        self.assertEqual(predictor.writeback.calls, [("path", "premier_league"), ("write_batch", "premier_league", "2026-05-16", 1)])
        self.assertFalse(report["teams_updated"])
        self.assertIsNone(report["teams_file"])
        self.assertTrue(report["accuracy_refreshed"])

    def test_generate_prediction_report_no_write_skips_batch_side_effects(self):
        predictor = EnhancedPredictor.__new__(EnhancedPredictor)

        class DummySnapshotRepository:
            def get_matches_from_odds_snapshots(self, league_code, match_date):
                return [{"home_team": "阿斯顿维拉", "away_team": "利物浦", "current_odds": {}}]

            def get_matches_from_odds_history(self, league_code, match_date):
                return []

            def fill_missing_current_odds(self, league_code, match_date, matches):
                return matches

        class DummyReportingService:
            def get_sample_matches(self, league_code):
                return []

        class DummyLiveRefreshService:
            def refresh_report_match_odds(self, **kwargs):
                return kwargs["current_odds"] or {}

        class DummyPersistenceService:
            def persist_prediction_batch(self, predictions, league_code):
                raise AssertionError("should not persist batch when no_write")

        class DummyWriteback:
            def teams_file_path(self, league_code):
                return "/tmp/premier_league_teams.md"

            def write_predictions(self, league_code, match_date, predictions):
                raise AssertionError("should not write teams when no_write")

        predict_calls = []

        def fake_predict_match(home_team, away_team, league_code, match_date, **kwargs):
            predict_calls.append(kwargs)
            return {"home_team": home_team, "away_team": away_team, "prediction": "主胜"}

        predictor.snapshot_repository = DummySnapshotRepository()
        predictor.reporting_service = DummyReportingService()
        predictor.live_refresh_service = DummyLiveRefreshService()
        predictor.persistence_service = DummyPersistenceService()
        predictor.writeback = DummyWriteback()
        predictor.predict_match = fake_predict_match
        predictor._load_schedule_matches = lambda _league_code, _match_date: {"status": "missing", "reason": "schedule_cache_missing", "matches": []}

        with patch("enhanced_prediction_workflow.os.path.exists", return_value=True):
            report = predictor.generate_prediction_report(
                "premier_league",
                "2026-05-16",
                persist=False,
                write_teams=False,
            )

        self.assertEqual(len(predict_calls), 1)
        self.assertFalse(predict_calls[0]["persist"])
        self.assertFalse(report["teams_updated"])
        self.assertFalse(report["accuracy_refreshed"])
        self.assertEqual(report["persisted"], {"enabled": False, "archived": False, "memory_updated": False, "result_sync_registered": False})

    def test_generate_prediction_report_prefers_schedule_matches_over_snapshot_count(self):
        predictor = EnhancedPredictor.__new__(EnhancedPredictor)

        class DummySnapshotRepository:
            def __init__(self):
                self.fill_calls = []
                self.snapshot_calls = 0
                self.history_calls = 0

            def get_matches_from_odds_snapshots(self, league_code, match_date):
                self.snapshot_calls += 1
                return [{"home_team": "仅快照场", "away_team": "不应被使用", "current_odds": {}}]

            def get_matches_from_odds_history(self, league_code, match_date):
                self.history_calls += 1
                return []

            def fill_missing_current_odds(self, league_code, match_date, matches):
                self.fill_calls.append((league_code, match_date, len(matches)))
                enriched = []
                for index, match in enumerate(matches, start=1):
                    clone = dict(match)
                    clone["current_odds"] = {"source": f"filled-{index}"}
                    enriched.append(clone)
                return enriched

        class DummyReportingService:
            def get_sample_matches(self, league_code):
                raise AssertionError("sample matches should not be used when schedule exists")

        class DummyLiveRefreshService:
            def refresh_report_match_odds(self, **kwargs):
                return kwargs["current_odds"] or {}

        class DummyPersistenceService:
            def persist_prediction_batch(self, predictions, league_code):
                return {
                    "prediction_count": len(predictions),
                    "accuracy_refreshed": True,
                    "persisted": {
                        "enabled": True,
                        "archived": False,
                        "memory_updated": True,
                        "result_sync_registered": True,
                        "batch_mode": True,
                        "memory_update_count": len(predictions),
                        "result_sync_registration_count": len(predictions),
                    },
                }

        class DummyWriteback:
            def teams_file_path(self, league_code):
                return "/tmp/la_liga_teams.md"

            def write_predictions(self, league_code, match_date, predictions):
                return len(predictions)

        predict_calls = []

        def fake_predict_match(home_team, away_team, league_code, match_date, **kwargs):
            predict_calls.append(
                {
                    "home_team": home_team,
                    "away_team": away_team,
                    "match_time": kwargs.get("match_time"),
                    "match_id": kwargs.get("match_id"),
                    "current_odds": kwargs.get("current_odds"),
                    "persist": kwargs.get("persist"),
                }
            )
            return {"home_team": home_team, "away_team": away_team, "prediction": "主胜"}

        predictor.snapshot_repository = DummySnapshotRepository()
        predictor.reporting_service = DummyReportingService()
        predictor.live_refresh_service = DummyLiveRefreshService()
        predictor.persistence_service = DummyPersistenceService()
        predictor.writeback = DummyWriteback()
        predictor.predict_match = fake_predict_match
        predictor._load_schedule_matches = lambda _league_code, _match_date: {
            "status": "valid",
            "reason": "ok",
            "matches": [
                {"home_team": f"主队{i}", "away_team": f"客队{i}", "match_time": f"0{i}:00", "match_id": f"m{i}"}
                for i in range(1, 11)
            ],
        }

        with patch("enhanced_prediction_workflow.os.path.exists", return_value=True):
            report = predictor.generate_prediction_report(
                "la_liga",
                "2026-05-18",
                persist=True,
                write_teams=True,
            )

        self.assertEqual(report["prediction_count"], 10)
        self.assertEqual(len(predict_calls), 10)
        self.assertEqual(predictor.snapshot_repository.fill_calls, [("la_liga", "2026-05-18", 10)])
        self.assertEqual(predictor.snapshot_repository.snapshot_calls, 0)
        self.assertEqual(predictor.snapshot_repository.history_calls, 0)
        self.assertEqual(predict_calls[0]["current_odds"], {"source": "filled-1"})
        self.assertEqual(predict_calls[-1]["match_id"], "m10")
        self.assertTrue(all(call["persist"] is False for call in predict_calls))

    def test_load_schedule_matches_reads_runtime_schedule_before_snapshot_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base_dir = Path(temp_dir).resolve()
            predictor = EnhancedPredictor.__new__(EnhancedPredictor)
            predictor.base_dir = str(base_dir)
            predictor.paths = EuropeLeaguesPaths.from_base_dir(base_dir)
            schedule_dir = predictor.paths.schedules_dir / "la_liga"
            schedule_dir.mkdir(parents=True, exist_ok=True)
            (schedule_dir / "2026-05-18.json").write_text(
                json.dumps(
                    {
                        "matches": [
                            {
                                "match_id": "1326947",
                                "home_team": "巴塞罗那",
                                "away_team": "皇家贝蒂斯",
                                "kickoff_time": "03:15",
                            },
                            {
                                "match_id": "1326948",
                                "home_team": "埃尔切",
                                "away_team": "赫塔费",
                                "time": "01:00",
                            },
                        ]
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            result = predictor._load_schedule_matches("la_liga", "2026-05-18")

        self.assertEqual(result["status"], "valid")
        self.assertEqual(
            result["matches"],
            [
                {
                    "home_team": "巴塞罗那",
                    "away_team": "皇家贝蒂斯",
                    "match_time": "03:15",
                    "match_id": "1326947",
                    "current_odds": None,
                    "_source": "okooo_schedule",
                },
                {
                    "home_team": "埃尔切",
                    "away_team": "赫塔费",
                    "match_time": "01:00",
                    "match_id": "1326948",
                    "current_odds": None,
                    "_source": "okooo_schedule",
                },
            ],
        )

    def test_load_schedule_matches_falls_back_to_unfinished_teams_rows_for_match_date(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base_dir = Path(temp_dir).resolve()
            predictor = EnhancedPredictor.__new__(EnhancedPredictor)
            predictor.base_dir = str(base_dir)
            predictor.paths = EuropeLeaguesPaths.from_base_dir(base_dir)
            predictor.team_alias_map = {}
            teams_dir = base_dir / "la_liga"
            teams_dir.mkdir(parents=True, exist_ok=True)
            predictor.paths.teams_file("la_liga").write_text(
                "\n".join(
                    [
                        "### 第37轮",
                        "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                        "|-----|------|-----|------|-----|------|",
                        "| 2026-05-18 | 01:00 | 埃尔切 | - | 赫塔费 | 进行中 |",
                        "| 2026-05-18 | 03:15 | 巴塞罗那 | - | 皇家贝蒂斯 | 进行中；预测:主胜 |",
                        "| 2026-05-18 | 22:00 | 已完赛主队 | 2-1 | 已完赛客队 | 已结束 |",
                        "",
                        "### 第38轮",
                        "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                        "|-----|------|-----|------|-----|------|",
                        "| 2026-05-25 | 03:00 | 比利亚雷亚尔 | - | 马德里竞技 | 进行中 |",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            result = predictor._load_schedule_matches("la_liga", "2026-05-18")

        self.assertEqual(result["status"], "missing")
        self.assertEqual(
            result["matches"],
            [
                {
                    "home_team": "埃尔切",
                    "away_team": "赫塔费",
                    "match_time": "01:00",
                    "current_odds": None,
                    "_source": "teams_markdown",
                },
                {
                    "home_team": "巴塞罗那",
                    "away_team": "皇家贝蒂斯",
                    "match_time": "03:15",
                    "current_odds": None,
                    "_source": "teams_markdown",
                },
            ],
        )

    def test_load_schedule_matches_invalid_cache_uses_teams_markdown_only(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base_dir = Path(temp_dir).resolve()
            predictor = EnhancedPredictor.__new__(EnhancedPredictor)
            predictor.base_dir = str(base_dir)
            predictor.paths = EuropeLeaguesPaths.from_base_dir(base_dir)
            predictor.team_alias_map = {
                "premier_league": {
                    "布伦特": "布伦特福德",
                    "维拉": "阿斯顿维拉",
                }
            }
            schedule_dir = predictor.paths.schedules_dir / "premier_league"
            schedule_dir.mkdir(parents=True, exist_ok=True)
            (schedule_dir / "2026-05-24.json").write_text(
                json.dumps(
                    {
                        "date": "2026-05-24",
                        "date_click": {"clicked": False},
                        "matches": [
                            {"home_team": "利物浦", "away_team": "布伦特", "raw_text": "第1轮 利物浦 完 4:2 伯恩茅斯"}
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            predictor.paths.teams_file("premier_league").parent.mkdir(parents=True, exist_ok=True)
            predictor.paths.teams_file("premier_league").write_text(
                "\n".join(
                    [
                        "### 第38轮（收官轮）",
                        "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                        "|-----|------|-----|------|-----|------|",
                        "| 2026-05-24 | 23:00 | 利物浦 | - | 布伦特福德 | 进行中 |",
                        "| 2026-05-24 | 23:00 | 曼城 | - | 阿斯顿维拉 | 进行中 |",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            result = predictor._load_schedule_matches("premier_league", "2026-05-24")

        self.assertEqual(result["status"], "invalid")
        self.assertEqual(result["reason"], "date_click_failed")
        self.assertEqual(
            result["matches"],
            [
                {
                    "home_team": "利物浦",
                    "away_team": "布伦特福德",
                    "match_time": "23:00",
                    "current_odds": None,
                    "_source": "teams_markdown",
                },
                {
                    "home_team": "曼城",
                    "away_team": "阿斯顿维拉",
                    "match_time": "23:00",
                    "current_odds": None,
                    "_source": "teams_markdown",
                },
            ],
        )

    def test_validate_schedule_cache_payload_rejects_embedded_date_mismatch_rows(self):
        result = validate_schedule_cache_payload(
            {
                "date": "2026-05-24",
                "date_click": {"clicked": True},
                "matches": [
                    {"home_team": "利物浦", "away_team": "布伦特福德", "raw_text": "05-23 利物浦 vs 布伦特福德"}
                ],
            },
            league_code="premier_league",
            match_date="2026-05-24",
            alias_map={},
        )

        self.assertEqual(result["status"], "invalid")
        self.assertEqual(result["reason"], "no_valid_rows")

    def test_generate_prediction_report_invalid_cache_does_not_use_weaker_fallbacks(self):
        predictor = EnhancedPredictor.__new__(EnhancedPredictor)

        class DummySnapshotRepository:
            def __init__(self):
                self.fill_calls = []
                self.snapshot_calls = 0
                self.history_calls = 0

            def get_matches_from_odds_snapshots(self, league_code, match_date):
                self.snapshot_calls += 1
                return [{"home_team": "错误快照", "away_team": "不应使用", "current_odds": {}}]

            def get_matches_from_odds_history(self, league_code, match_date):
                self.history_calls += 1
                return [{"home_team": "错误历史", "away_team": "不应使用", "current_odds": {}}]

            def fill_missing_current_odds(self, league_code, match_date, matches):
                self.fill_calls.append((league_code, match_date, len(matches)))
                return matches

        class DummyReportingService:
            def get_sample_matches(self, league_code):
                raise AssertionError("sample matches should not be used when invalid cache is present")

        class DummyLiveRefreshService:
            def refresh_report_match_odds(self, **kwargs):
                return kwargs["current_odds"] or {}

        predictor.snapshot_repository = DummySnapshotRepository()
        predictor.reporting_service = DummyReportingService()
        predictor.live_refresh_service = DummyLiveRefreshService()
        predictor.persistence_service = SimpleNamespace(
            persist_prediction_batch=lambda predictions, league_code: {
                "prediction_count": len(predictions),
                "accuracy_refreshed": True,
                "persisted": {"enabled": True, "archived": False, "memory_updated": True, "result_sync_registered": True},
            }
        )
        predictor.writeback = SimpleNamespace(
            teams_file_path=lambda league_code: "/tmp/premier_league_teams.md",
            write_predictions=lambda league_code, match_date, predictions: len(predictions),
        )
        predictor.predict_match = lambda home_team, away_team, league_code, match_date, **kwargs: {
            "home_team": home_team,
            "away_team": away_team,
            "prediction": "主胜",
        }
        predictor._load_schedule_matches = lambda _league_code, _match_date: {
            "status": "invalid",
            "reason": "date_click_failed",
            "matches": [],
        }

        with patch("enhanced_prediction_workflow.os.path.exists", return_value=True):
            report = predictor.generate_prediction_report(
                "premier_league",
                "2026-05-24",
                persist=True,
                write_teams=True,
            )

        self.assertEqual(report["prediction_count"], 0)
        self.assertEqual(report["schedule_source_status"], "invalid")
        self.assertEqual(report["schedule_source_reason"], "date_click_failed")
        self.assertEqual(predictor.snapshot_repository.snapshot_calls, 0)
        self.assertEqual(predictor.snapshot_repository.history_calls, 0)
        self.assertEqual(predictor.snapshot_repository.fill_calls, [])

    def test_predict_match_writes_single_league_sot_prediction_to_teams_file(self):
        predictor = EnhancedPredictor.__new__(EnhancedPredictor)
        predictor.base_dir = self.fixture_root
        predictor.runtime_profile = {"profile": "test"}

        class DummyCache:
            def get(self, *_args, **_kwargs):
                return None

        class DummyLiveRefreshService:
            def prepare_prediction_inputs(self, **_kwargs):
                return {
                    "match_date": "2099-05-16",
                    "analysis_context": {},
                    "current_odds": {
                        "欧赔": {"final": {"home": 2.1, "draw": 3.2, "away": 3.5}},
                        "亚值": {
                            "final": {
                                "handicap_value": -0.25,
                                "home_water": 1.91,
                                "away_water": 1.95,
                            }
                        },
                        "大小球": {"final": {"line": 2.5, "over": 1.92, "under": 1.94}},
                    },
                    "realtime": {"context_applied": {}},
                    "cache_params": {"k": "v"},
                }

        class DummyReviewLearningService:
            def build_prediction_context(self, **_kwargs):
                return {"available": False, "league_review": {"league_tags": []}}

        class DummyInferenceService:
            def run(self, **_kwargs):
                return {
                    "applied_weights": {},
                    "home_strength": {},
                    "away_strength": {},
                    "match_intelligence": {},
                    "strength_diff": 0.1,
                    "final_probabilities": {"home_win": 0.5, "draw": 0.3, "away_win": 0.2},
                    "ranked_probabilities": [("主胜", 0.5), ("平局", 0.3), ("客胜", 0.2)],
                    "main_prediction": "主胜",
                    "confidence": 0.5,
                    "historical_odds_reference": {},
                    "upset_potential": {},
                    "top_scores": [("1-0", 0.12), ("1-1", 0.11)],
                    "total_goals": {},
                    "home_lambda": 1.4,
                    "away_lambda": 0.9,
                    "over_under": {"available": True, "line": 2.5, "over": 0.45, "under": 0.55},
                    "fusion_result": {},
                    "lightweight_rag_decision": {},
                }

        class DummyRagService:
            def retrieve_match_memory(self, **_kwargs):
                return {"summary": {}, "similar_cases": [], "market_cases": [], "upset_cases": []}

            def build_lightweight_decision(self, **_kwargs):
                return {}

        class DummyPostprocessService:
            def build_market_snapshot(self, _current_odds):
                return {}

            def build_prediction_result(self, **kwargs):
                generated_at = datetime.now().isoformat()
                return {
                    "timestamp": generated_at,
                    "market_snapshot": {**kwargs["current_odds"],
                                        "captured_at": generated_at},
                    "match_id": "1296096",
                    "league_code": kwargs["league_code"],
                    "league_name": "英超",
                    "match_date": kwargs["match_date"],
                    "match_time": kwargs["match_time"],
                    "home_team": kwargs["home_team"],
                    "away_team": kwargs["away_team"],
                    "prediction": "主胜",
                    "predicted_winner": "home",
                    "confidence": kwargs["confidence"],
                    "final_probabilities": kwargs["final_probabilities"],
                    "top_scores": kwargs["top_scores"],
                    "over_under": kwargs["over_under"],
                    "realtime": kwargs["realtime"],
                    "analysis_context": kwargs["analysis_context"],
                    "runtime_profile": kwargs["runtime_profile"],
                    "league_strategy": kwargs.get("league_strategy") or kwargs["realtime"].get("context_applied", {}).get("league_strategy", {}),
                    "market_specialization": kwargs.get(
                        "market_specialization",
                        kwargs["analysis_context"].get("market_specialization", {}),
                    ),
                    "market_grade": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("grade", "standard"),
                    "recommended_market": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("primary_market", "1x2"),
                    "recommended_secondary_markets": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("secondary_markets", []),
                    "market_caution": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("caution", False),
                    "market_avoid": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("avoid", False),
                    "market_note": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("summary", ""),
                }

        class DummyPersistenceService:
            def __init__(self):
                self.calls = []

            def persist_prediction(self, cache_name, cache_params, result, league_code):
                self.calls.append((cache_name, cache_params, league_code, result["home_team"], result["away_team"]))
                result["storage_mode"] = "league_sot"
                result["teams_match_id"] = "premier_league_20260516_阿斯顿维拉_利物浦"
                result["persisted"] = {"enabled": True, "archived": True, "memory_updated": True}
                return result

        class DummyWriteback:
            def __init__(self):
                self.calls = []

            def teams_file_path(self, league_code):
                self.calls.append(("path", league_code))
                return "/tmp/premier_league_teams.md"

            def write_prediction(self, league_code, result):
                self.calls.append(("write", league_code, result["home_team"], result["away_team"]))
                return 1

        predictor.cache = DummyCache()
        predictor.live_refresh_service = DummyLiveRefreshService()
        predictor.review_learning_service = DummyReviewLearningService()
        predictor.inference_service = DummyInferenceService()
        predictor.rag_service = DummyRagService()
        predictor.postprocess_service = DummyPostprocessService()
        predictor.persistence_service = DummyPersistenceService()
        predictor.writeback = DummyWriteback()

        with patch("enhanced_prediction_workflow.os.path.exists", return_value=True), patch(
            "scripts.build_accuracy_dashboard.build_dashboard", autospec=True
        ) as build_dashboard:
            result = predictor.predict_match(
                home_team="阿斯顿维拉",
                away_team="利物浦",
                league_code="premier_league",
                match_date="2099-05-16",
                match_time="20:00",
                force_refresh_odds=False,
                persist=True,
            )

        build_dashboard.assert_called_once_with(base_dir=self.fixture_root)
        self.assertEqual(result["storage_mode"], "league_sot")
        self.assertEqual(result["market_specialization"]["league_code"], "premier_league")
        self.assertEqual(result["market_specialization"]["policy_id"], "premier-league-market-v1_fullseason")
        self.assertEqual(result["market_specialization"]["policy_version"], 1)
        self.assertEqual(result["league_strategy"]["league_code"], "premier_league")
        self.assertEqual(result["league_strategy"]["status"], "stabilizing")
        self.assertIn("利物浦", result["market_specialization"]["strong_teams"])
        self.assertEqual(result["market_specialization"]["market_specialization"]["tier"], "strong_away")
        self.assertEqual(result["market_specialization"]["market_specialization"]["handicap_bucket"], "缺失")
        self.assertEqual(result["market_specialization"]["market_specialization"]["matched_rule_id"], "")
        self.assertEqual(result["market_grade"], "specialized")
        self.assertEqual(result["recommended_market"], "1x2")
        self.assertEqual(result["recommended_secondary_markets"], ["top3", "over_under", "ah"])
        self.assertFalse(result["market_caution"])
        self.assertFalse(result["market_avoid"])
        self.assertEqual(result["market_note"], "英超全赛季口径下，最稳定的结构是强主深盘方向盘，尤其 1.25+；超深盘可附带 Top3 / 大小球，高位客深盘只作为选择性 AH 补充，浅盘与大多数均势盘默认降级。")
        self.assertEqual(
            predictor.writeback.calls,
            [
                ("path", "premier_league"),
                ("write", "premier_league", "阿斯顿维拉", "利物浦"),
            ],
        )

    def test_predict_match_only_calls_prepare_prediction_inputs_once_for_totals_handling(self):
        predictor = EnhancedPredictor.__new__(EnhancedPredictor)
        predictor.base_dir = self.fixture_root
        predictor.runtime_profile = {"profile": "test"}

        class DummyCache:
            def get(self, *_args, **_kwargs):
                return None

        class CountingLiveRefreshService:
            def __init__(self):
                self.prepare_calls = 0

            def prepare_prediction_inputs(self, **_kwargs):
                self.prepare_calls += 1
                return {
                    "match_date": "2026-05-16",
                    "analysis_context": {},
                    "current_odds": {
                        "欧赔": {"final": {"home": 2.1, "draw": 3.2, "away": 3.5}},
                        "亚值": {
                            "final": {
                                "handicap_value": -0.25,
                                "home_water": 1.91,
                                "away_water": 1.95,
                            }
                        },
                        "大小球": {"final": {"line": 2.5, "over": 1.92, "under": 1.94}},
                    },
                    "realtime": {
                        "okooo": {"refreshed": True},
                        "context_applied": {"okooo_totals_fetch": {"attempted": True, "ok": True}},
                    },
                    "cache_params": {"k": "v"},
                }

        class DummyReviewLearningService:
            def build_prediction_context(self, **_kwargs):
                return {"available": False, "league_review": {"league_tags": []}}

        class DummyInferenceService:
            def run(self, **_kwargs):
                return {
                    "applied_weights": {},
                    "home_strength": {},
                    "away_strength": {},
                    "match_intelligence": {},
                    "strength_diff": 0.1,
                    "final_probabilities": {"home_win": 0.5, "draw": 0.3, "away_win": 0.2},
                    "ranked_probabilities": [("主胜", 0.5), ("平局", 0.3), ("客胜", 0.2)],
                    "main_prediction": "主胜",
                    "confidence": 0.5,
                    "historical_odds_reference": {},
                    "upset_potential": {},
                    "top_scores": [("1-0", 0.12), ("1-1", 0.11)],
                    "total_goals": {},
                    "home_lambda": 1.4,
                    "away_lambda": 0.9,
                    "over_under": {"available": True, "line": 2.5, "over": 0.45, "under": 0.55},
                    "fusion_result": {},
                    "lightweight_rag_decision": {},
                }

        class DummyRagService:
            def retrieve_match_memory(self, **_kwargs):
                return {"summary": {}, "similar_cases": [], "market_cases": [], "upset_cases": []}

            def build_lightweight_decision(self, **_kwargs):
                return {}

        class DummyPostprocessService:
            def build_market_snapshot(self, _current_odds):
                return {}

            def build_prediction_result(self, **kwargs):
                return {
                    "match_id": "1296096",
                    "league_code": kwargs["league_code"],
                    "league_name": "英超",
                    "match_date": kwargs["match_date"],
                    "match_time": kwargs["match_time"],
                    "home_team": kwargs["home_team"],
                    "away_team": kwargs["away_team"],
                    "prediction": "主胜",
                    "predicted_winner": "home",
                    "confidence": kwargs["confidence"],
                    "final_probabilities": kwargs["final_probabilities"],
                    "top_scores": kwargs["top_scores"],
                    "over_under": kwargs["over_under"],
                    "realtime": kwargs["realtime"],
                    "analysis_context": kwargs["analysis_context"],
                    "runtime_profile": kwargs["runtime_profile"],
                    "league_strategy": kwargs.get("league_strategy") or kwargs["realtime"].get("context_applied", {}).get("league_strategy", {}),
                    "market_specialization": kwargs.get(
                        "market_specialization",
                        kwargs["analysis_context"].get("market_specialization", {}),
                    ),
                    "market_grade": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("grade", "standard"),
                    "recommended_market": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("primary_market", "1x2"),
                    "recommended_secondary_markets": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("secondary_markets", []),
                    "market_caution": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("caution", False),
                    "market_avoid": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("avoid", False),
                    "market_note": kwargs.get("market_specialization", {}).get("market_specialization", {}).get("summary", ""),
                }

        class DummyPersistenceService:
            def persist_prediction(self, *_args, **_kwargs):
                raise AssertionError("persist should not be called when persist=False")

        class DummyWriteback:
            def teams_file_path(self, _league_code):
                raise AssertionError("teams writeback should not be used when persist=False")

        predictor.cache = DummyCache()
        predictor.live_refresh_service = CountingLiveRefreshService()
        predictor.review_learning_service = DummyReviewLearningService()
        predictor.inference_service = DummyInferenceService()
        predictor.rag_service = DummyRagService()
        predictor.postprocess_service = DummyPostprocessService()
        predictor.persistence_service = DummyPersistenceService()
        predictor.writeback = DummyWriteback()

        result = predictor.predict_match(
            home_team="阿斯顿维拉",
            away_team="利物浦",
            league_code="premier_league",
            match_date="2026-05-16",
            force_refresh_odds=True,
            persist=False,
        )

        self.assertEqual(predictor.live_refresh_service.prepare_calls, 1)
        self.assertIn("okooo_totals_fetch", result["realtime"]["context_applied"])
        self.assertEqual(result["market_specialization"]["league_code"], "premier_league")
        self.assertEqual(result["market_specialization"]["policy_id"], "premier-league-market-v1_fullseason")
        self.assertEqual(result["market_specialization"]["policy_version"], 1)
        self.assertEqual(result["league_strategy"]["league_code"], "premier_league")
        self.assertEqual(result["league_strategy"]["status"], "stabilizing")
        self.assertIn("利物浦", result["market_specialization"]["strong_teams"])
        self.assertEqual(result["market_specialization"]["market_specialization"]["tier"], "strong_away")
        self.assertEqual(result["market_specialization"]["market_specialization"]["handicap_bucket"], "缺失")
        self.assertEqual(result["market_specialization"]["market_specialization"]["matched_rule_id"], "")
        self.assertEqual(result["market_grade"], "specialized")
        self.assertEqual(result["recommended_market"], "1x2")
        self.assertEqual(result["recommended_secondary_markets"], ["top3", "over_under", "ah"])
        self.assertFalse(result["market_caution"])
        self.assertFalse(result["market_avoid"])
        self.assertEqual(result["market_note"], "英超全赛季口径下，最稳定的结构是强主深盘方向盘，尤其 1.25+；超深盘可附带 Top3 / 大小球，高位客深盘只作为选择性 AH 补充，浅盘与大多数均势盘默认降级。")

    def test_apply_market_staking_overlay_zeroes_stake_for_market_avoid(self):
        service = PredictionPostprocessService({}, None)
        staking = {
            "kelly": {
                "available": True,
                "recommended": {"outcome": "主胜", "method": "half_cap5", "fraction": 0.03},
                "by_outcome": {"主胜": {"full": 0.06, "half_cap5": 0.03, "quarter_cap3": 0.015}},
            },
            "recommended": {"outcome": "主胜", "method": "half_cap5", "fraction": 0.03},
        }
        result = service.apply_market_staking_overlay(
            staking,
            recommended_market="ah",
            market_caution=True,
            market_avoid=True,
        )
        self.assertFalse(result["kelly"]["available"])
        self.assertEqual(result["kelly"]["reason"], "market_avoid")
        self.assertEqual(result["recommended"], {})
        self.assertEqual(result["kelly"]["by_outcome"]["主胜"]["half_cap5"], 0.0)
        self.assertEqual(result["market_staking_overlay"]["mode"], "avoid")

    def test_apply_market_staking_overlay_scales_fraction_for_caution(self):
        service = PredictionPostprocessService({}, None)
        staking = {
            "kelly": {
                "available": True,
                "recommended": {"outcome": "客胜", "method": "half_cap5", "fraction": 0.04},
            },
            "recommended": {"outcome": "客胜", "method": "half_cap5", "fraction": 0.04},
        }
        result = service.apply_market_staking_overlay(
            staking,
            recommended_market="1x2",
            market_caution=True,
            market_avoid=False,
        )
        self.assertEqual(result["recommended"]["fraction"], 0.02)
        self.assertEqual(result["recommended"]["market_caution_scaled"], 0.5)
        self.assertEqual(result["market_staking_overlay"]["mode"], "caution")

    def test_paths_use_world_cup_specific_teams_filename(self):
        from runtime.paths import current_season

        with tempfile.TemporaryDirectory() as temp_dir:
            base_dir = Path(temp_dir).resolve()
            paths = EuropeLeaguesPaths.from_base_dir(base_dir)

            self.assertEqual(
                paths.teams_file("world_cup"),
                base_dir / "world_cup" / "teams_2026.md",
            )
            # 普通联赛按当前赛季拼接文件名（不硬编码某一赛季），避免赛季切换后测试过期。
            self.assertEqual(
                paths.teams_file("premier_league"),
                base_dir / "premier_league" / f"teams_{current_season()}.md",
            )

    def test_import_csv_supports_world_cup_roster_fields(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = Path(temp_dir) / "world_cup_players.csv"
            csv_path.write_text(
                "\n".join(
                    [
                        "league_code,team,player_name,player_name_cn,position,age,nationality,market_value,transfer_status,appearances,goals,assists,yellow_cards,red_cards,number,club,caps,announcement_date,source",
                        "world_cup,日本,Wataru Endo,远藤航,中场,33,日本,0,current,0,0,0,0,0,6,利物浦,68,2026-05-15,https://example.com/japan-squad",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            base_dir = Path(temp_dir) / "europe_leagues"
            team_file = base_dir / "world_cup" / "players" / "日本.json"
            with patch("import_players_from_csv.BASE_DIR", base_dir):
                written = import_csv(csv_path, None)
                self.assertEqual(written["world_cup/日本"], 1)
                payload = json.loads(team_file.read_text(encoding="utf-8"))
                self.assertEqual(payload["league"], "世界杯")
                self.assertEqual(payload["season"], "2026")
                self.assertEqual(payload["players"][0]["name"], "远藤航")
                self.assertEqual(payload["players"][0]["english_name"], "Wataru Endo")
                self.assertEqual(payload["players"][0]["number"], "6")
                self.assertEqual(payload["players"][0]["club"], "利物浦")
                self.assertEqual(payload["players"][0]["caps"], "68")
                self.assertEqual(payload["players"][0]["announcement_date"], "2026-05-15")
                self.assertEqual(payload["players"][0]["source"], "https://example.com/japan-squad")

    def test_world_cup_schedule_rows_keep_six_columns(self):
        teams_file = Path(__file__).resolve().parent / "world_cup" / "teams_2026.md"
        lines = teams_file.read_text(encoding="utf-8").splitlines()
        schedule_rows = [
            line for line in lines
            if line.startswith("| 2026-") and line.count("|") >= 7 and "-----" not in line
        ]
        self.assertGreater(len(schedule_rows), 50)
        for row in schedule_rows:
            cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
            self.assertEqual(len(cells), 6)


class PredictionArchiveEvidenceTest(unittest.TestCase):
    def _prediction(self):
        probabilities = {"home_win": 0.6, "draw": 0.25, "away_win": 0.15}
        return {
            "match_id": "1331784",
            "external_match_id": "1331784",
            "internal_match_id": "1331784",
            "league_code": "premier_league",
            "match_date": "2026-10-24",
            "match_time": "20:00",
            "home_team": "阿森纳",
            "away_team": "切尔西",
            "timestamp": "2026-10-23T10:00:00",
            "prediction": "主胜",
            "confidence": 0.6,
            "final_probabilities": deepcopy(probabilities),
            "top_scores": [["2-1", 0.2], ["1-0", 0.15]],
            "over_under": {"available": True, "line": 2.5, "over": 0.6, "under": 0.4},
            "market_quality_gate": {"passed": True, "checks": {"totals": True}},
            "market_snapshot": {"欧赔": {"终盘": {"主胜": 1.8}}},
            "selection_policy": {"recommended_outcomes": ["home"], "audit": {"accepted": True}},
            "betting_decision": {"recommended": {"market": "home", "stake": 0.02}},
            "important_upset_alert": {"active": False, "warning_labels": ["draw_risk"]},
            "value_divergence": {"home": {"edge": 0.04}},
            "lightweight_adjustment_audit": {"entries": [{"stage": "market", "accepted": True}]},
            "model_predictions": {"poisson": deepcopy(probabilities)},
            "model_fusion_analysis": {
                "stage1_model_only": deepcopy(probabilities),
                "stage2_market_fusion": {"market_probs": deepcopy(probabilities)},
                "final": deepcopy(probabilities),
            },
            "realtime": {
                "context_applied": {
                    "adjustment_ledger": {"entries": [{"before": deepcopy(probabilities)}]},
                    "score_candidate_audit": {"candidates": [{"score": "2-1"}]},
                    "outcome_probability_calibration": {
                        "applied": True, "reason": "calibrated", "pipeline_stage": "outcome",
                        "source": "walk_forward", "temperature": 1.1,
                        "sample_count": 10, "global_sample_count": 20,
                        "trained_until": "2026-10-22",
                        "before": deepcopy(probabilities), "after": deepcopy(probabilities),
                    },
                    "top1_confidence_calibration": {
                        "applied": False, "reason": "guarded", "pipeline_stage": "top1",
                        "source": "walk_forward", "guard_reason": "small_sample",
                        "handicap_depth_bucket": "shallow",
                        "before": deepcopy(probabilities), "after": deepcopy(probabilities),
                    },
                    "league_final_direction_guard": {
                        "applied": False, "reason": "no_change", "handicap_depth_bucket": "shallow",
                    },
                },
            },
        }

    def test_prediction_version_snapshot_nested_fields_are_independent_in_both_directions(self):
        paths = [
            ("market_snapshot", "欧赔", "终盘", "主胜"),
            ("selection_policy", "recommended_outcomes", 0),
            ("betting_decision", "recommended", "stake"),
            ("important_upset_alert", "warning_labels", 0),
            ("value_divergence", "home", "edge"),
            ("lightweight_adjustment_audit", "entries", 0, "accepted"),
            ("model_predictions", "poisson", "home_win"),
            ("model_fusion_analysis", "stage2_market_fusion", "market_probs", "home_win"),
            ("outcome_probability_calibration", "before", "home_win"),
            ("top1_confidence_calibration", "after", "draw"),
            ("league_final_direction_guard", "applied"),
            ("adjustment_ledger", "entries", 0, "before", "home_win"),
            ("score_candidate_audit", "candidates", 0, "score"),
            ("market_quality_gate", "checks", "totals"),
        ]
        for path in paths:
            with self.subTest(field=path[0]):
                source = self._prediction()
                context = source["realtime"]["context_applied"]
                expected = deepcopy(source.get(path[0], context.get(path[0])))
                snapshot = ResultManager._prediction_version_snapshot(source)
                self.assertEqual(snapshot[path[0]], expected)
                original = source[path[0]] if path[0] in source else context[path[0]]
                self.assertIsNot(snapshot[path[0]], original)
                nested = original
                for key in path[1:-1]:
                    nested = nested[key]
                nested[path[-1]] = "source_mutated"
                self.assertEqual(snapshot[path[0]], expected)

                source_after_mutation = deepcopy(source)
                nested = snapshot[path[0]]
                for key in path[1:-1]:
                    nested = nested[key]
                nested[path[-1]] = "snapshot_mutated"
                self.assertEqual(source, source_after_mutation)

    def test_prediction_version_snapshot_uses_full_prediction_without_mutating_it(self):
        full_prediction = self._prediction()
        original = deepcopy(full_prediction)
        snapshot = ResultManager._prediction_version_snapshot({
            "full_prediction": full_prediction,
            "confidence": 0.7,
            "selection_policy": {"recommended_outcomes": ["draw"]},
        })
        expected = ResultManager._prediction_version_snapshot(full_prediction)
        expected.update({"confidence": 0.7, "selection_policy": {"recommended_outcomes": ["draw"]}})
        self.assertEqual(snapshot, expected)
        snapshot["model_fusion_analysis"]["stage1_model_only"]["home_win"] = 0
        snapshot["outcome_probability_calibration"]["before"]["home_win"] = 0
        snapshot["lightweight_adjustment_audit"]["entries"].append({"accepted": False})
        self.assertEqual(full_prediction, original)

    def test_prediction_version_snapshot_omits_empty_values_but_preserves_false_and_zero(self):
        self.assertEqual(ResultManager._prediction_version_snapshot(None), {})
        self.assertEqual(ResultManager._prediction_version_snapshot([]), {})
        snapshot = ResultManager._prediction_version_snapshot({
            "market_snapshot": {}, "selection_policy": None, "betting_decision": "",
            "important_upset_alert": [], "confidence": 0, "market_avoid": False,
        })
        self.assertEqual(snapshot, {"confidence": 0, "market_avoid": False})

    def test_compact_full_prediction_keeps_frozen_audits_and_calibration_diagnostics(self):
        source = self._prediction()
        context = source["realtime"]["context_applied"]
        diagnostic_names = (
            "outcome_probability_calibration",
            "top1_confidence_calibration",
            "league_final_direction_guard",
        )
        expected_diagnostics = {name: deepcopy(context[name]) for name in diagnostic_names}
        for name in diagnostic_names:
            context[name]["raw_samples"] = [{"unneeded": True}]
        original = deepcopy(source)
        compact = ResultManager._compact_archive_full_prediction(source)
        self.assertEqual(source, original)
        for name in (
            "market_snapshot", "selection_policy", "betting_decision",
            "important_upset_alert", "value_divergence", "lightweight_adjustment_audit",
            "model_predictions", "model_fusion_analysis",
        ):
            with self.subTest(field=name):
                self.assertEqual(compact[name], source[name])
                self.assertIsNot(compact[name], source[name])
        compact_context = compact["realtime"]["context_applied"]
        for name, expected in expected_diagnostics.items():
            with self.subTest(diagnostic=name):
                self.assertEqual(compact_context[name], expected)
                self.assertNotIn("raw_samples", compact_context[name])
                self.assertEqual(ResultManager._prediction_version_snapshot(compact)[name], expected)
        compact["lightweight_adjustment_audit"]["entries"][0]["accepted"] = False
        compact["model_predictions"]["poisson"]["home_win"] = 0
        compact_context["outcome_probability_calibration"]["before"]["home_win"] = 0
        self.assertEqual(source, original)
        compact_before_mutation = deepcopy(compact)
        source["betting_decision"]["recommended"]["stake"] = 1
        context["top1_confidence_calibration"]["after"]["draw"] = 0
        self.assertEqual(compact, compact_before_mutation)

    def test_settled_prediction_cannot_be_overwritten_by_disguised_future_prematch(self):
        with tempfile.TemporaryDirectory() as temp_dir, patch("result_manager.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 10, 23, 11)
            manager = ResultManager(temp_dir)
            prediction = self._prediction()
            manager.save_prediction_from_enhanced(prediction, "premier_league")
            archive = manager._load_prediction_archive()
            previous = archive["1331784"]
            self.assertEqual(previous["prediction_evidence_status"], "verified_prematch")
            self.assertEqual(certified_prediction(previous), (previous["prematch_prediction"], "verified_prematch"))
            previous.update({"actual_winner": "home", "actual_score": "2-1"})
            manager._save_prediction_archive(archive)
            frozen = deepcopy(previous)

            replay = self._prediction()
            replay.update({
                "match_date": "2026-10-25", "match_time": "22:00",
                "home_team": "利物浦", "away_team": "曼联",
                "prediction": "客胜", "confidence": 0.8,
                "final_probabilities": {"home_win": 0.1, "draw": 0.1, "away_win": 0.8},
                "top_scores": [["0-3", 0.4]],
                "selection_policy": {"recommended_outcomes": ["away"]},
                "betting_decision": {"recommended": {"market": "away", "stake": 0.1}},
            })
            manager.save_prediction_from_enhanced(replay, "premier_league")
            archive = manager._load_prediction_archive()
            self.assertEqual(set(archive), {"1331784"})
            saved = archive["1331784"]
            self.assertTrue(replay["prediction_write_protected"])
            self.assertTrue(saved["prediction_write_protected"])
            self.assertEqual(saved["prediction_evidence_status"], "settled_prediction_write_protected")
            for field in (
                "prematch_prediction", "original_prediction", "applied_prediction",
                "match_id", "external_match_id", "internal_match_id", "teams_match_id",
                "match_date", "match_time", "home_team", "away_team", "league",
                "prediction", "predicted_winner", "predicted_scores", "top_scores",
                "confidence", "final_probabilities", "over_under", "predicted_ou",
                "selection_policy", "betting_decision", "note", "full_prediction", "realtime",
                "as_of_time", "model_version", "policy_hash", "actual_winner", "actual_score",
            ):
                with self.subTest(field=field):
                    self.assertEqual(saved[field], frozen[field])
            postmatch = saved["postmatch_prediction"]
            self.assertEqual(prematch_status(postmatch["applied_prediction"]), "verified_prematch")
            self.assertEqual(postmatch["match_date"], replay["match_date"])
            self.assertEqual(postmatch["home_team"], replay["home_team"])
            self.assertEqual(postmatch["away_team"], replay["away_team"])
            self.assertEqual(postmatch["predicted_winner"], "away")
            self.assertEqual(postmatch["applied_prediction"]["final_probabilities"], replay["final_probabilities"])
            self.assertNotIn("prematch_prediction", postmatch)
            self.assertEqual(certified_prediction(saved), (frozen["prematch_prediction"], "verified_prematch"))

    def test_settled_legacy_without_prematch_cannot_manufacture_certification(self):
        with tempfile.TemporaryDirectory() as temp_dir, patch("result_manager.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 10, 23, 11)
            manager = ResultManager(temp_dir)
            legacy = {
                "match_id": "1331784", "external_match_id": "1331784",
                "league": "premier_league", "match_date": "2026-10-22", "match_time": "20:00",
                "home_team": "阿森纳", "away_team": "切尔西",
                "prediction": "主胜", "predicted_winner": "home",
                "actual_winner": "home", "actual_score": "2-1",
            }
            manager._save_prediction_archive({"1331784": legacy})
            replay = self._prediction()
            manager.save_prediction_from_enhanced(replay, "premier_league")
            saved = manager._load_prediction_archive()["1331784"]
            for field, expected in legacy.items():
                with self.subTest(field=field):
                    self.assertEqual(saved[field], expected)
            self.assertTrue(replay["prediction_write_protected"])
            self.assertTrue(saved["prediction_write_protected"])
            self.assertEqual(saved["prediction_evidence_status"], "settled_prediction_write_protected")
            self.assertNotIn("prematch_prediction", saved)
            self.assertEqual(certified_prediction(saved), (None, "unverified_legacy"))
            postmatch = saved["postmatch_prediction"]
            self.assertEqual(postmatch["match_date"], replay["match_date"])
            self.assertEqual(prematch_status(postmatch["applied_prediction"]), "verified_prematch")
            self.assertEqual(postmatch["applied_prediction"]["market_quality_gate"]["passed"], True)
            self.assertNotIn("evidence_schema", saved["original_prediction"])


class PredictionMemoryCleanupTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_dir = Path(self.temp_dir.name) / "europe_leagues"
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        runtime_dir.mkdir(parents=True, exist_ok=True)
        self.memory_path = self.base_dir.parent / "MEMORY.md"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_update_prediction_memory_cleans_same_day_alias_split_duplicates(self):
        self.memory_path.write_text(
            "\n".join(
                [
                    "# Test Memory",
                    "",
                    "<!-- prediction-memory:start -->",
                    "- [la_liga|2026-05-18|巴萨|贝蒂斯] 2026-05-18 西甲 巴萨 vs 贝蒂斯 | MatchID: 1302913",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 3-1 > 2-0 | 大小球: 大球 2.25 (61.8%)",
                    "  · MatchID: 1302913 | 记忆ID: la_liga|2026-05-18|巴萨|贝蒂斯 | 更新时间: 2026-05-18 01:36:00",
                    "",
                    "- [la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯] 2026-05-18 西甲 巴塞罗那 vs 皇家贝蒂斯 | MatchID: la_liga_20260518_巴塞罗那_皇家贝蒂斯",
                    "  预测: 平局 (42.6%) | 比分: 0-0 > 1-1 | 大小球: 小球 3.5 (85.5%)",
                    "  · MatchID: la_liga_20260518_巴塞罗那_皇家贝蒂斯 | 记忆ID: la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯 | 更新时间: 2026-05-17 20:48:17",
                    "<!-- prediction-memory:end -->",
                    "",
                    "tail text",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        service = PredictionPersistenceService(base_dir=str(self.base_dir), cache=None, result_manager=None)
        service.update_prediction_memory(
            {
                "league_code": "la_liga",
                "league_name": "西甲",
                "match_date": "2026-05-18",
                "home_team": "巴塞罗那",
                "away_team": "皇家贝蒂斯",
                "prediction": "主胜",
                "match_id": "1302913",
                "memory_id": "1302913",
                "confidence": 0.62,
                "top_scores": [("2-1", 0.2), ("1-0", 0.1)],
                "over_under": {"available": False, "reason": "missing_real_market_line"},
            }
        )

        content = self.memory_path.read_text(encoding="utf-8")
        self.assertIn("<!-- prediction-memory:start -->", content)
        self.assertIn("<!-- prediction-memory:end -->", content)
        headlines = [
            line.strip()
            for line in content.splitlines()
            if line.strip().startswith("- [la_liga|2026-05-18|")
        ]
        self.assertEqual(len(headlines), 1)
        self.assertIn("la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯", content)
        self.assertNotIn("la_liga|2026-05-18|巴萨|贝蒂斯", content)
        self.assertIn("巴塞罗那 vs 皇家贝蒂斯", content)
        self.assertNotIn("巴萨 vs 贝蒂斯", content)

    def test_update_prediction_memory_keeps_completed_entry_on_repredict(self):
        self.memory_path.write_text(
            "\n".join(
                [
                    "# Test Memory",
                    "",
                    "<!-- prediction-memory:start -->",
                    "> 滚动预测准确率： 已完赛 1 场 | 胜平负 0.0% (0/1) | 比分 0.0% (0/1) | 大小球 0.0% (0/1)",
                    "",
                    "#### 已完赛",
                    "",
                    "- [world_cup|2026-06-20|土耳其|巴拉圭] 2026-06-20 世界杯 土耳其 vs 巴拉圭 | MatchID: 1315858",
                    "  预测: 主胜 (51.5%) | 比分: 2-1 > 1-2 > 2-2 | 大小球: 大球 2.25 (66.9%)",
                    "  ■ 赛果: 客胜 0-1",
                    "  · MatchID: 1315858 | 记忆ID: world_cup|2026-06-20|土耳其|巴拉圭 | 更新时间: 2026-06-20 16:18:55",
                    "<!-- prediction-memory:end -->",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        service = PredictionPersistenceService(base_dir=str(self.base_dir), cache=None, result_manager=None)
        service.update_prediction_memory(
            {
                "league_code": "world_cup",
                "league_name": "世界杯",
                "match_date": "2026-06-20",
                "home_team": "土耳其",
                "away_team": "巴拉圭",
                "prediction": "主胜",
                "match_id": "1315858",
                "memory_id": "1315858",
                "confidence": 0.547,
                "top_scores": [("2-1", 0.2), ("1-2", 0.1)],
                "over_under": {"available": False, "reason": "missing_real_market_line"},
            }
        )

        content = self.memory_path.read_text(encoding="utf-8")
        self.assertIn("#### 已完赛", content)
        self.assertNotIn("#### 未完赛", content)
        self.assertIn("■ 赛果: 客胜 0-1", content)
        self.assertIn("预测: 主胜 (51.5%)", content)
        self.assertNotIn("预测: 主胜 (54.7%)", content)

    def test_update_prediction_memory_prefers_real_match_id_over_synthetic_duplicate(self):
        self.memory_path.write_text(
            "\n".join(
                [
                    "# Test Memory",
                    "",
                    "<!-- prediction-memory:start -->",
                    "- [la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯] 2026-05-18 西甲 巴塞罗那 vs 皇家贝蒂斯 | MatchID: 1302913",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 1-0 | 大小球: 待补真实盘口",
                    "  · MatchID: 1302913 | 记忆ID: 1302913 | 更新时间: 2026-05-18 10:00:00",
                    "",
                    "- [la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯] 2026-05-18 西甲 巴塞罗那 vs 皇家贝蒂斯 | MatchID: la_liga_20260518_巴塞罗那_皇家贝蒂斯",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 1-0 | 大小球: 待补真实盘口",
                    "  · MatchID: la_liga_20260518_巴塞罗那_皇家贝蒂斯 | 记忆ID: la_liga_20260518_巴塞罗那_皇家贝蒂斯 | 更新时间: 2026-05-18 10:30:00",
                    "<!-- prediction-memory:end -->",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        service = PredictionPersistenceService(base_dir=str(self.base_dir), cache=None, result_manager=None)
        service.update_prediction_memory(
            {
                "league_code": "la_liga",
                "league_name": "西甲",
                "match_date": "2026-05-18",
                "home_team": "巴塞罗那",
                "away_team": "皇家贝蒂斯",
                "prediction": "主胜",
                "match_id": "1302913",
                "memory_id": "1302913",
                "confidence": 0.62,
                "top_scores": [("2-1", 0.2), ("1-0", 0.1)],
                "over_under": {"available": False, "reason": "missing_real_market_line"},
            }
        )

        content = self.memory_path.read_text(encoding="utf-8")
        headlines = [
            line.strip()
            for line in content.splitlines()
            if line.strip().startswith("- [la_liga|2026-05-18|")
        ]
        self.assertEqual(len(headlines), 1)
        self.assertIn("la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯", content)
        self.assertIn("巴塞罗那 vs 皇家贝蒂斯", content)
        self.assertIn("MatchID: 1302913", content)
        self.assertNotIn("MatchID: la_liga_20260518_巴塞罗那_皇家贝蒂斯", content)

    def test_update_prediction_memory_includes_league_learning_summary_from_accuracy_store(self):
        self.memory_path.write_text(
            "\n".join(
                [
                    "# Test Memory",
                    "",
                    "<!-- prediction-memory:start -->",
                    "> 滚动预测准确率： 暂无已完赛样本",
                    "",
                    "#### 未完赛",
                    "",
                    "<!-- prediction-memory:end -->",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        (runtime_dir / "accuracy_stats.json").write_text(
            json.dumps(
                {
                    "overall": {},
                    "by_league": {
                        "la_liga": {
                            "total_predictions": 18,
                            "win_accuracy": 61.1,
                            "score_accuracy": 27.8,
                            "ou_accuracy": 58.3,
                            "league_weight_factor": 1.031,
                            "confidence_adjustment": 0.012,
                            "weight_reason": "联赛近30天命中率高于全局基线，放大联赛学习调权",
                            "top_weight_drivers": [{"model": "elo", "score": 0.61}],
                        }
                    },
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        service = PredictionPersistenceService(base_dir=str(self.base_dir), cache=None, result_manager=None)
        service.update_prediction_memory(
            {
                "league_code": "la_liga",
                "league_name": "西甲",
                "match_date": "2026-05-19",
                "home_team": "皇家社会",
                "away_team": "比利亚雷亚尔",
                "prediction": "平局",
                "confidence": 0.44,
                "top_scores": [("1-1", 0.2), ("0-0", 0.1)],
                "over_under": {"available": False, "reason": "missing_real_market_line"},
            }
        )

        content = self.memory_path.read_text(encoding="utf-8")
        self.assertIn("◆ 联赛学习:", content)
        self.assertIn("样本18", content)
        self.assertIn("联赛权重1.000", content)
        self.assertIn("旧统计仅供诊断", content)
        self.assertNotIn("放大联赛学习调权", content)

    def test_update_prediction_memory_keeps_same_teams_on_different_dates(self):
        self.memory_path.write_text(
            "\n".join(
                [
                    "# Test Memory",
                    "",
                    "<!-- prediction-memory:start -->",
                    "- [la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯] 2026-05-18 西甲 巴塞罗那 vs 皇家贝蒂斯 | MatchID: 1302913",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 1-0 | 大小球: 待补真实盘口",
                    "  · MatchID: 1302913 | 记忆ID: 1302913 | 更新时间: 2026-05-18 10:00:00",
                    "",
                    "- [la_liga|2026-05-25|巴塞罗那|皇家贝蒂斯] 2026-05-25 西甲 巴塞罗那 vs 皇家贝蒂斯 | MatchID: 1303999",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 1-0 | 大小球: 待补真实盘口",
                    "  · MatchID: 1303999 | 记忆ID: 1303999 | 更新时间: 2026-05-25 10:00:00",
                    "<!-- prediction-memory:end -->",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        league_dir = self.base_dir / "la_liga"
        league_dir.mkdir(parents=True, exist_ok=True)
        (league_dir / "teams_2025-26.md").write_text(
            "\n".join(
                [
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-18 | 03:15 | 巴塞罗那 | - | 皇家贝蒂斯 | 进行中 |",
                    "| 2026-05-25 | 03:00 | 巴塞罗那 | - | 皇家贝蒂斯 | 进行中 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        service = PredictionPersistenceService(base_dir=str(self.base_dir), cache=None, result_manager=None)
        service.update_prediction_memory(
            {
                "league_code": "la_liga",
                "league_name": "西甲",
                "match_date": "2026-05-18",
                "home_team": "巴塞罗那",
                "away_team": "皇家贝蒂斯",
                "prediction": "主胜",
                "match_id": "1302913",
                "memory_id": "1302913",
                "confidence": 0.62,
                "top_scores": [("2-1", 0.2), ("1-0", 0.1)],
                "over_under": {"available": False, "reason": "missing_real_market_line"},
            }
        )

        content = self.memory_path.read_text(encoding="utf-8")
        self.assertIn("la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯", content)
        self.assertIn("la_liga|2026-05-25|巴塞罗那|皇家贝蒂斯", content)
        headlines = [line.strip() for line in content.splitlines() if line.strip().startswith("- [la_liga|")]
        self.assertEqual(len(headlines), 2)

    def test_update_prediction_memory_removes_entries_with_shifted_schedule_date(self):
        self.memory_path.write_text(
            "\n".join(
                [
                    "# Test Memory",
                    "",
                    "<!-- prediction-memory:start -->",
                    "- [la_liga|2026-05-17|巴塞罗那|皇家贝蒂斯] 2026-05-17 西甲 巴塞罗那 vs 皇家贝蒂斯 | MatchID: 1302913",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 1-0 | 大小球: 待补真实盘口",
                    "  · MatchID: 1302913 | 记忆ID: 1302913 | 更新时间: 2026-05-17 10:00:00",
                    "<!-- prediction-memory:end -->",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        league_dir = self.base_dir / "la_liga"
        league_dir.mkdir(parents=True, exist_ok=True)
        (league_dir / "teams_2025-26.md").write_text(
            "\n".join(
                [
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-18 | 03:15 | 巴塞罗那 | - | 皇家贝蒂斯 | 进行中 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        service = PredictionPersistenceService(base_dir=str(self.base_dir), cache=None, result_manager=None)
        service.update_prediction_memory(
            {
                "league_code": "la_liga",
                "league_name": "西甲",
                "match_date": "2026-05-18",
                "home_team": "巴塞罗那",
                "away_team": "皇家贝蒂斯",
                "prediction": "主胜",
                "match_id": "1302913",
                "memory_id": "1302913",
                "confidence": 0.62,
                "top_scores": [("2-1", 0.2), ("1-0", 0.1)],
                "over_under": {"available": False, "reason": "missing_real_market_line"},
            }
        )

        content = self.memory_path.read_text(encoding="utf-8")
        self.assertNotIn("la_liga|2026-05-17|巴塞罗那|皇家贝蒂斯", content)
        self.assertIn("la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯", content)
        headlines = [line.strip() for line in content.splitlines() if line.strip().startswith("- [la_liga|")]
        self.assertEqual(len(headlines), 1)

    def test_update_prediction_memory_removes_entries_not_in_schedule_truth(self):
        self.memory_path.write_text(
            "\n".join(
                [
                    "# Test Memory",
                    "",
                    "<!-- prediction-memory:start -->",
                    "- [la_liga|2026-05-25|巴塞罗那|皇家贝蒂斯] 2026-05-25 西甲 巴塞罗那 vs 皇家贝蒂斯 | MatchID: 1303999",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 1-0 | 大小球: 待补真实盘口",
                    "  · MatchID: 1303999 | 记忆ID: 1303999 | 更新时间: 2026-05-25 10:00:00",
                    "",
                    "- [la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯] 2026-05-18 西甲 巴塞罗那 vs 皇家贝蒂斯 | MatchID: 1302913",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 1-0 | 大小球: 待补真实盘口",
                    "  · MatchID: 1302913 | 记忆ID: 1302913 | 更新时间: 2026-05-18 10:00:00",
                    "<!-- prediction-memory:end -->",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        league_dir = self.base_dir / "la_liga"
        league_dir.mkdir(parents=True, exist_ok=True)
        (league_dir / "teams_2025-26.md").write_text(
            "\n".join(
                [
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-18 | 03:15 | 巴塞罗那 | - | 皇家贝蒂斯 | 进行中 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        service = PredictionPersistenceService(base_dir=str(self.base_dir), cache=None, result_manager=None)
        service.update_prediction_memory(
            {
                "league_code": "la_liga",
                "league_name": "西甲",
                "match_date": "2026-05-18",
                "home_team": "巴塞罗那",
                "away_team": "皇家贝蒂斯",
                "prediction": "主胜",
                "match_id": "1302913",
                "memory_id": "1302913",
                "confidence": 0.62,
                "top_scores": [("2-1", 0.2), ("1-0", 0.1)],
                "over_under": {"available": False, "reason": "missing_real_market_line"},
            }
        )

        content = self.memory_path.read_text(encoding="utf-8")
        self.assertIn("la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯", content)
        self.assertNotIn("la_liga|2026-05-25|巴塞罗那|皇家贝蒂斯", content)
        headlines = [line.strip() for line in content.splitlines() if line.strip().startswith("- [la_liga|")]
        self.assertEqual(len(headlines), 1)

    def test_update_prediction_memory_keeps_alias_form_when_fixture_exists_in_truth(self):
        self.memory_path.write_text(
            "\n".join(
                [
                    "# Test Memory",
                    "",
                    "<!-- prediction-memory:start -->",
                    "- [la_liga|2026-05-18|巴萨|贝蒂斯] 2026-05-18 西甲 巴萨 vs 贝蒂斯 | MatchID: 1302913",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 1-0 | 大小球: 待补真实盘口",
                    "  · MatchID: 1302913 | 记忆ID: la_liga|2026-05-18|巴萨|贝蒂斯 | 更新时间: 2026-05-18 10:00:00",
                    "<!-- prediction-memory:end -->",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        league_dir = self.base_dir / "la_liga"
        league_dir.mkdir(parents=True, exist_ok=True)
        (league_dir / "teams_2025-26.md").write_text(
            "\n".join(
                [
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-18 | 03:15 | 巴塞罗那 | - | 皇家贝蒂斯 | 进行中 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        service = PredictionPersistenceService(base_dir=str(self.base_dir), cache=None, result_manager=None)
        service.update_prediction_memory(
            {
                "league_code": "la_liga",
                "league_name": "西甲",
                "match_date": "2026-05-18",
                "home_team": "巴塞罗那",
                "away_team": "皇家贝蒂斯",
                "prediction": "主胜",
                "match_id": "1302913",
                "memory_id": "1302913",
                "confidence": 0.62,
                "top_scores": [("2-1", 0.2), ("1-0", 0.1)],
                "over_under": {"available": False, "reason": "missing_real_market_line"},
            }
        )

        content = self.memory_path.read_text(encoding="utf-8")
        self.assertIn("la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯", content)
        self.assertNotIn("la_liga|2026-05-18|巴萨|贝蒂斯", content)
        headlines = [line.strip() for line in content.splitlines() if line.strip().startswith("- [la_liga|")]
        self.assertEqual(len(headlines), 1)

    def test_update_prediction_memory_does_not_prune_runtime_only_competition_by_schedule_truth(self):
        self.memory_path.write_text(
            "\n".join(
                [
                    "# Test Memory",
                    "",
                    "<!-- prediction-memory:start -->",
                    "- [champions_league|2026-05-25|阿森纳|巴黎圣日耳曼] 2026-05-25 欧冠 阿森纳 vs 巴黎圣日耳曼 | MatchID: 5001",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 1-0 | 大小球: 待补真实盘口",
                    "  · MatchID: 5001 | 记忆ID: 5001 | 更新时间: 2026-05-25 10:00:00",
                    "<!-- prediction-memory:end -->",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        service = PredictionPersistenceService(base_dir=str(self.base_dir), cache=None, result_manager=None)
        service.update_prediction_memory(
            {
                "league_code": "champions_league",
                "league_name": "欧冠",
                "match_date": "2026-05-25",
                "home_team": "阿森纳",
                "away_team": "巴黎圣日耳曼",
                "prediction": "主胜",
                "match_id": "5001",
                "memory_id": "5001",
                "confidence": 0.62,
                "top_scores": [("2-1", 0.2), ("1-0", 0.1)],
                "over_under": {"available": False, "reason": "missing_real_market_line"},
            }
        )

        content = self.memory_path.read_text(encoding="utf-8")
        self.assertIn("champions_league|2026-05-25|阿森纳|巴黎圣日耳曼", content)
        headlines = [line.strip() for line in content.splitlines() if line.strip().startswith("- [champions_league|")]
        self.assertEqual(len(headlines), 1)

    def test_build_prediction_memory_samples_ignores_memory_markdown_and_uses_archive_ids(self):
        self.memory_path.write_text(
            "\n".join(
                [
                    "# Test Memory",
                    "",
                    "<!-- prediction-memory:start -->",
                    "- [la_liga|2026-05-18|巴萨|贝蒂斯] 2026-05-18 西甲 巴萨 vs 贝蒂斯 | MatchID: synthetic-id",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 1-0 | 大小球: 待补真实盘口",
                    "  · MatchID: synthetic-id | 记忆ID: multiline-memory-id | 更新时间: 2026-05-18 10:00:00",
                    "<!-- prediction-memory:end -->",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        archive_path = runtime_dir / "prediction_archive.json"
        archive_path.write_text(
            json.dumps(
                {
                    "1302913": {
                        "match_id": "1302913",
                        "league": "la_liga",
                        "match_date": "2026-05-18",
                        "home_team": "巴塞罗那",
                        "away_team": "皇家贝蒂斯",
                        "market_snapshot": {"欧赔": {}, "亚值": {}, "大小球": {}, "凯利": {}},
                        "archived_at": "2026-05-18T10:00:00",
                    }
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        payload = build_prediction_memory_samples(base_dir=str(self.base_dir))
        records = payload["records_by_league"]["la_liga"]
        sample_ids = {str(item.get("match_id") or "") for item in records}
        self.assertEqual(sample_ids, {"1302913"})

    def test_build_prediction_memory_samples_prefers_recent_archive_entries(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        archive_path = runtime_dir / "prediction_archive.json"
        archive_path.write_text(
            json.dumps(
                {
                    "m1": {
                        "match_id": "m1",
                        "league": "la_liga",
                        "match_date": "2026-05-10",
                        "home_team": "A",
                        "away_team": "B",
                        "market_snapshot": {"欧赔": {}, "亚值": {}, "大小球": {}, "凯利": {}},
                        "archived_at": "2026-05-10T08:00:00",
                    },
                    "m2": {
                        "match_id": "m2",
                        "league": "la_liga",
                        "match_date": "2026-05-11",
                        "home_team": "C",
                        "away_team": "D",
                        "market_snapshot": {"欧赔": {}, "亚值": {}, "大小球": {}, "凯利": {}},
                        "archived_at": "2026-05-11T08:00:00",
                    },
                    "m3": {
                        "match_id": "m3",
                        "league": "la_liga",
                        "match_date": "2026-05-12",
                        "home_team": "E",
                        "away_team": "F",
                        "market_snapshot": {"欧赔": {}, "亚值": {}, "大小球": {}, "凯利": {}},
                        "archived_at": "2026-05-12T08:00:00",
                    },
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        payload = build_prediction_memory_samples(base_dir=str(self.base_dir), limit=2)
        records = payload["records_by_league"]["la_liga"]
        self.assertEqual([item["match_id"] for item in records], ["m3", "m2"])
        self.assertEqual(payload["total_candidates"], 3)

    def test_build_prediction_memory_samples_excludes_quarantined_archive(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        archive_path = runtime_dir / "prediction_archive.json"
        archive_path.write_text(
            json.dumps(
                {
                    "eligible": {
                        "match_id": "eligible",
                        "league": "la_liga",
                        "match_date": "2026-05-10",
                        "market_snapshot": {"欧赔": {}, "亚值": {}, "大小球": {}},
                    },
                    "blocked": {
                        "match_id": "blocked",
                        "league": "la_liga",
                        "match_date": "2026-05-11",
                        "market_snapshot": {"欧赔": {}, "亚值": {}, "大小球": {}},
                        "historical_eligibility": "quarantined",
                        "historical_quarantine_reason": "unknown_prediction_time",
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        payload = build_prediction_memory_samples(base_dir=str(self.base_dir))
        records = payload["records_by_league"]["la_liga"]
        self.assertEqual([record["match_id"] for record in records], ["eligible"])
        self.assertEqual(payload["total_candidates"], 1)

    def test_build_prediction_memory_samples_matches_results_with_alias_normalization(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        archive_path = runtime_dir / "prediction_archive.json"
        archive_path.write_text(
            json.dumps(
                {
                    "1302913": {
                        "match_id": "1302913",
                        "league": "la_liga",
                        "match_date": "2026-05-18",
                        "home_team": "巴塞罗那",
                        "away_team": "皇家贝蒂斯",
                        "market_snapshot": {"欧赔": {}, "亚值": {}, "大小球": {}, "凯利": {}},
                        "archived_at": "2026-05-18T10:00:00",
                    }
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (self.base_dir / "okooo_team_aliases.json").write_text(
            json.dumps(
                {
                    "la_liga": {
                        "巴塞罗那": ["巴萨"],
                        "皇家贝蒂斯": ["贝蒂斯"],
                    }
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        teams_dir = self.base_dir / "la_liga"
        teams_dir.mkdir(parents=True, exist_ok=True)
        (teams_dir / "teams_2025-26.md").write_text(
            "\n".join(
                [
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-18 | 03:15 | 巴萨 | 2-1 | 贝蒂斯 | 已结束 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        payload = build_prediction_memory_samples(base_dir=str(self.base_dir))
        record = payload["records_by_league"]["la_liga"][0]
        self.assertEqual(record["actual_result"], "主胜")
        self.assertEqual(record["actual_score"], "2-1")

    def test_build_prediction_memory_samples_does_not_use_cross_league_alias_fallback(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        archive_path = runtime_dir / "prediction_archive.json"
        archive_path.write_text(
            json.dumps(
                {
                    "1302913": {
                        "match_id": "1302913",
                        "league": "la_liga",
                        "match_date": "2026-05-18",
                        "home_team": "巴塞罗那",
                        "away_team": "皇家贝蒂斯",
                        "market_snapshot": {"欧赔": {}, "亚值": {}, "大小球": {}, "凯利": {}},
                        "archived_at": "2026-05-18T10:00:00",
                    }
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (self.base_dir / "okooo_team_aliases.json").write_text(
            json.dumps(
                {
                    "premier_league": {
                        "巴塞罗那": ["巴萨"],
                        "皇家贝蒂斯": ["贝蒂斯"],
                    }
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        teams_dir = self.base_dir / "la_liga"
        teams_dir.mkdir(parents=True, exist_ok=True)
        (teams_dir / "teams_2025-26.md").write_text(
            "\n".join(
                [
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-18 | 03:15 | 巴萨 | 2-1 | 贝蒂斯 | 已结束 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        payload = build_prediction_memory_samples(base_dir=str(self.base_dir))
        record = payload["records_by_league"]["la_liga"][0]
        self.assertEqual(record["actual_result"], "")
        self.assertEqual(record["actual_score"], "")

    def test_build_prediction_memory_samples_overlays_results_without_memory_markdown(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        archive_path = runtime_dir / "prediction_archive.json"
        archive_path.write_text(
            json.dumps(
                {
                    "1302913": {
                        "match_id": "1302913",
                        "league": "la_liga",
                        "match_date": "2026-05-18",
                        "home_team": "巴塞罗那",
                        "away_team": "皇家贝蒂斯",
                        "market_snapshot": {"欧赔": {}, "亚值": {}, "大小球": {}, "凯利": {}},
                        "archived_at": "2026-05-18T10:00:00",
                    }
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        teams_dir = self.base_dir / "la_liga"
        teams_dir.mkdir(parents=True, exist_ok=True)
        (teams_dir / "teams_2025-26.md").write_text(
            "\n".join(
                [
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-18 | 03:15 | 巴塞罗那 | 2-1 | 皇家贝蒂斯 | 已结束 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        payload = build_prediction_memory_samples(base_dir=str(self.base_dir))
        record = payload["records_by_league"]["la_liga"][0]
        self.assertEqual(record["match_id"], "1302913")
        self.assertEqual(record["actual_result"], "主胜")
        self.assertEqual(record["actual_score"], "2-1")
        self.assertEqual(payload["completed_samples"], 1)

    def test_sync_prediction_memory_samples_refreshes_runtime_file_for_odds_consumer(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        archive_path = runtime_dir / "prediction_archive.json"
        archive_path.write_text(
            json.dumps(
                {
                    "1302913": {
                        "match_id": "1302913",
                        "league": "la_liga",
                        "match_date": "2026-05-18",
                        "home_team": "巴塞罗那",
                        "away_team": "皇家贝蒂斯",
                        "market_snapshot": {
                            "欧赔": {"final": {"home": 1.82, "draw": 3.55, "away": 4.4}},
                            "亚值": {"final": {"handicap_value": -0.75}},
                            "大小球": {},
                            "凯利": {}
                        },
                        "strength_diff": 13.0,
                        "asian_line": -0.75,
                        "euro_closing_odds": {"home": 1.82, "draw": 3.55, "away": 4.4},
                        "archived_at": "2026-05-18T10:00:00",
                        "actual_score": "2-1",
                        "actual_winner": "home",
                    }
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        payload = sync_prediction_memory_samples(base_dir=str(self.base_dir), limit=100)
        self.assertEqual(payload["completed_samples"], 1)

        ref = HistoricalOddsReference(["la_liga"], base_dir=str(self.base_dir))
        self.assertEqual(ref.memory_history_counts["la_liga"], 1)
        self.assertEqual(ref.get_league_record_count("la_liga"), 1)
        self.assertEqual(ref.records_by_league["la_liga"][0]["match_id"], "1302913")
        self.assertEqual(ref.records_by_league["la_liga"][0]["actual_result"], "主胜")
        self.assertIn("strength_diff", ref.records_by_league["la_liga"][0])
        self.assertIn("asian_line", ref.records_by_league["la_liga"][0])
        self.assertIn("euro_closing_odds", ref.records_by_league["la_liga"][0])

    def test_load_prediction_memory_samples_rebuilds_after_archive_change(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        archive_path = runtime_dir / "prediction_archive.json"
        base_entry = {
            "league": "la_liga",
            "match_date": "2026-05-18",
            "home_team": "巴塞罗那",
            "away_team": "皇家贝蒂斯",
            "market_snapshot": {
                "欧赔": {"final": {"home": 1.82, "draw": 3.55, "away": 4.4}},
                "亚值": {"final": {"handicap_value": -0.75}},
                "大小球": {"final": {"line": 2.5}},
            },
            "archived_at": "2026-05-18T10:00:00",
        }
        archive_path.write_text(
            json.dumps({"1302913": {"match_id": "1302913", **base_entry}}),
            encoding="utf-8",
        )
        first = sync_prediction_memory_samples(base_dir=str(self.base_dir), limit=100)
        self.assertEqual(first["total_candidates"], 1)

        archive_path.write_text(
            json.dumps(
                {
                    "1302913": {"match_id": "1302913", **base_entry},
                    "1302914": {
                        "match_id": "1302914",
                        **base_entry,
                        "home_team": "马德里竞技",
                        "away_team": "塞维利亚",
                        "archived_at": "2026-05-18T11:00:00",
                    },
                }
            ),
            encoding="utf-8",
        )
        refreshed = load_prediction_memory_samples(
            base_dir=str(self.base_dir), limit=100
        )

        self.assertEqual(refreshed["total_candidates"], 2)
        self.assertEqual(
            {
                row["match_id"]
                for rows in refreshed["records_by_league"].values()
                for row in rows
            },
            {"1302913", "1302914"},
        )

    def test_normalize_memory_entry_layout_promotes_embedded_prediction_lines(self):
        entry = "\n".join(
            [
                "- [la_liga|2026-05-15|皇家马德里|皇家奥维耶多] 2026-05-15 西甲 皇家马德里 vs 皇家奥维耶多 | MatchID: la_liga_20260515_皇家马德里_皇家奥维耶多",
                "  ◦ 欧赔: 1.22/6.31/10.04->1.25/6.06/9.53",
                "  ▲ 风险: 低(28) 客队抢分战意强于主队",
                "  【临场更新】预测: 皇马胜 (55.0%) | 比分: 2-0 > 1-0 > 1-1 | 大小球: 小球 3.25 (86.2%) | 亚盘: 客队+1.75",
                "  ■ 赛果: 主胜 2-0",
                "  · MatchID: la_liga_20260515_皇家马德里_皇家奥维耶多 | 记忆ID: la_liga|2026-05-15|皇家马德里|皇家奥维耶多 | 更新时间: 2026-05-17 22:26:12",
            ]
        )

        normalized = PredictionPersistenceService._normalize_memory_entry_layout(entry)
        ok, issues = PredictionPersistenceService._validate_memory_entry_field_order(normalized)

        self.assertIn("预测: 皇马胜 (55.0%) | 比分: 2-0 > 1-0 > 1-1 | 大小球: 小球 3.25 (86.2%) | 亚盘: 客队+1.75", normalized)
        self.assertTrue(ok)
        self.assertEqual(issues, [])

    def test_update_prediction_memory_only_rewrites_prediction_memory_block(self):
        before_prefix = "\n".join([
            "# Test Memory",
            "",
            "prefix line 1",
            "prefix line 2",
            "",
        ])
        after_suffix = "\n".join([
            "",
            "suffix line 1",
            "suffix line 2",
            "",
        ])
        self.memory_path.write_text(
            before_prefix
            + "\n".join(
                [
                    "<!-- prediction-memory:start -->",
                    "- [la_liga|2026-05-18|巴萨|贝蒂斯] 2026-05-18 西甲 巴萨 vs 贝蒂斯 | MatchID: 1302913",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 3-1 > 2-0 | 大小球: 大球 2.25 (61.8%)",
                    "  · MatchID: 1302913 | 记忆ID: la_liga|2026-05-18|巴萨|贝蒂斯 | 更新时间: 2026-05-18 01:36:00",
                    "",
                    "- [la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯] 2026-05-18 西甲 巴塞罗那 vs 皇家贝蒂斯 | MatchID: la_liga_20260518_巴塞罗那_皇家贝蒂斯",
                    "  预测: 平局 (42.6%) | 比分: 0-0 > 1-1 | 大小球: 小球 3.5 (85.5%)",
                    "  · MatchID: la_liga_20260518_巴塞罗那_皇家贝蒂斯 | 记忆ID: la_liga|2026-05-18|巴塞罗那|皇家贝蒂斯 | 更新时间: 2026-05-17 20:48:17",
                    "<!-- prediction-memory:end -->",
                ]
            )
            + after_suffix,
            encoding="utf-8",
        )

        service = PredictionPersistenceService(base_dir=str(self.base_dir), cache=None, result_manager=None)
        service.update_prediction_memory(
            {
                "league_code": "la_liga",
                "league_name": "西甲",
                "match_date": "2026-05-18",
                "home_team": "巴塞罗那",
                "away_team": "皇家贝蒂斯",
                "prediction": "主胜",
                "match_id": "1302913",
                "memory_id": "1302913",
                "confidence": 0.62,
                "top_scores": [("2-1", 0.2), ("1-0", 0.1)],
                "over_under": {"available": False, "reason": "missing_real_market_line"},
            }
        )

        content = self.memory_path.read_text(encoding="utf-8")
        self.assertIn("prefix line 1", content)
        self.assertIn("prefix line 2", content)
        self.assertIn("suffix line 1", content)
        self.assertIn("suffix line 2", content)

    def test_update_prediction_memory_canonicalizes_cup_aliases_via_global_alias_fallback(self):
        self.memory_path.write_text(
            "\n".join(
                [
                    "# Test Memory",
                    "",
                    "<!-- prediction-memory:start -->",
                    "- [champions_league|2026-05-06|阿森纳|马竞] 2026-05-06 欧冠 阿森纳 vs 马竞 | MatchID: 5001",
                    "  预测: 主胜 (45.0%) | 比分: 2-1 > 1-0 | 大小球: 待补真实盘口",
                    "  · MatchID: 5001 | 记忆ID: champions_league|2026-05-06|阿森纳|马竞 | 更新时间: 2026-05-08 18:53:27",
                    "<!-- prediction-memory:end -->",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        service = PredictionPersistenceService(base_dir=str(self.base_dir), cache=None, result_manager=None)
        service.update_prediction_memory(
            {
                "league_code": "champions_league",
                "league_name": "欧冠",
                "match_date": "2026-05-06",
                "home_team": "阿森纳",
                "away_team": "马德里竞技",
                "prediction": "主胜",
                "match_id": "5001",
                "memory_id": "5001",
                "confidence": 0.62,
                "top_scores": [("2-1", 0.2), ("1-0", 0.1)],
                "over_under": {"available": False, "reason": "missing_real_market_line"},
            }
        )

        content = self.memory_path.read_text(encoding="utf-8")
        self.assertIn("champions_league|2026-05-06|阿森纳|马德里竞技", content)
        self.assertIn("阿森纳 vs 马德里竞技", content)
        self.assertNotIn("champions_league|2026-05-06|阿森纳|马竞", content)
        self.assertNotIn("阿森纳 vs 马竞", content)


if __name__ == "__main__":
    unittest.main()
