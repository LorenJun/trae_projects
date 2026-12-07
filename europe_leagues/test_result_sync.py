import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from runtime.result_sync import (
    _fetch_match_result_direct_by_match_id,
    _match_finished_item,
    _merge_registry_entry,
    _resolve_external_match_id,
    migrate_result_sync_registry_match_ids,
    register_prediction_result_sync,
    sync_due_prediction_results,
)


class DummyResultManager:
    saved_calls = []
    refresh_count = 0

    def __init__(self, base_dir=None):
        self.base_dir = base_dir

    @classmethod
    def reset(cls):
        cls.saved_calls = []
        cls.refresh_count = 0

    def _refresh_result_derivatives(self):
        self.__class__.refresh_count += 1
        return {"accuracy_refreshed": True}

    def load_results(self):
        return []

    def save_result(self, identifier, home_score, away_score, league=None, date_override=None, force=False, *, refresh_derivatives=True):
        if refresh_derivatives:
            self._refresh_result_derivatives()
        self.__class__.saved_calls.append(
            {
                "identifier": identifier,
                "home_score": home_score,
                "away_score": away_score,
                "league": league,
                "date_override": date_override,
                "force": force,
            }
        )
        actual_winner = "home" if home_score > away_score else "away" if away_score > home_score else "draw"
        return {
            "match_id": "premier_league_20260510_西汉姆联_阿森纳",
            "actual_score": f"{home_score}-{away_score}",
            "actual_winner": actual_winner,
            "refresh": {"accuracy_refreshed": True, "review_learning_refreshed": True},
        }


class ResultSyncAdmissionTest(unittest.TestCase):
    def test_blocked_prediction_is_not_registered(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            entry = register_prediction_result_sync(
                temp_dir,
                {
                    "match_id": "123456",
                    "prediction_blocked": True,
                    "blocked_reason": "missing_full_real_market:大小球",
                },
            )
            registry_path = (
                Path(temp_dir)
                / ".okooo-scraper"
                / "runtime"
                / "result_sync_registry.json"
            )

            self.assertEqual(entry, {})
            self.assertFalse(registry_path.exists())


class FrozenResultRecoveryTest(unittest.TestCase):
    def test_orphan_publication_recovers_after_kickoff_without_json_rewrite(self):
        from copy import deepcopy
        from test_freeze_scoring import FreezeScoringTest
        from domain.prematch_freeze import freeze_prematch
        from domain.selection_decision import sha
        from runtime.result_sync import recover_frozen_result_sync, _load_registry
        fixture = FreezeScoringTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        match = deepcopy(fixture.record["match"])
        match["match_id"] = "la_liga_20261108_A_B"
        match["kickoff"] = fixture.kickoff
        with patch("runtime.result_sync._save_registry", side_effect=OSError("disk unavailable")):
            path = freeze_prematch(fixture.base, match, "ok", "", fixture.source,
                                  fixture.kickoff-timedelta(minutes=58))
        original = path.read_bytes()
        damaged = json.loads(original)
        damaged["match"]["match_id"] = "la_liga_20261108_rejected_B"
        damaged["decision"]["match"] = deepcopy(damaged["match"])
        damaged["decision_sha256"] = sha(damaged["decision"])
        damaged["snapshot_sha256"] = "tampered"
        rejected = path.parent/"rejected.json"
        rejected.write_text(json.dumps(damaged))
        rejected_bytes = rejected.read_bytes()
        fixture.now = fixture.kickoff+timedelta(days=1)
        report = recover_frozen_result_sync(fixture.base)
        self.assertEqual(report["registered"], [match["match_id"]])
        self.assertIn(str(rejected.resolve()), [str(Path(p).resolve()) for p in report["rejected"]])
        self.assertEqual(report["errors"], [])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(rejected.read_bytes(), rejected_bytes)
        self.assertEqual(list(_load_registry(fixture.base)), [match["match_id"]])
        self.assertEqual(recover_frozen_result_sync(fixture.base)["registered"], [])
        from runtime.result_sync import _resolve_frozen_native_result
        league = fixture.base/"la_liga"
        league.mkdir()
        teams = league/"teams_2026-27.md"
        teams.write_text("| 2026-11-08 | 22:00 | A | 0-1 | B | |\n")
        entry = _load_registry(fixture.base)[match["match_id"]]
        fact = fixture.fact | {"score_period": "normaltime"}
        with patch("domain.freeze_scoring.resolve_result", return_value=({"record_id": "raw"}, fact)) as resolve:
            admitted = _resolve_frozen_native_result(fixture.base, entry, now=fixture.now)
        resolve.assert_called_once()
        self.assertEqual((admitted["home_score"], admitted["away_score"]), (0, 1))
        for resolved in (None, ({"record_id": "raw"}, fixture.fact),
                         ({"record_id": "raw"}, fact | {"score": {"home": 1, "away": 0}})):
            with self.subTest(result=resolved), \
                    patch("domain.freeze_scoring.resolve_result", return_value=resolved) as resolve:
                self.assertIsNone(_resolve_frozen_native_result(fixture.base, entry, now=fixture.now))
            resolve.assert_called_once()


class DummyExistingResultManager(DummyResultManager):
    def load_results(self):
        return [{"match_id": "premier_league_20260510_西汉姆联_阿森纳"}]


class ResultSyncTest(unittest.TestCase):
    def test_completed_teams_score_without_native_proof_stays_pending(self):
        path = self.base_dir/".okooo-scraper/runtime/result_sync_registry.json"
        registry = json.loads(path.read_text())
        for entry in registry.values():
            entry["result_only"] = True
        path.write_text(json.dumps(registry))
        teams = self.base_dir/"premier_league/teams_2025-26.md"
        teams.write_text(teams.read_text().replace("| - |", "| 2-1 |").replace("进行中；", ""))
        with patch("result_manager.ResultManager", DummyResultManager), \
                patch("runtime.result_sync._resolve_frozen_native_result", return_value=None) as native, \
                patch("runtime.result_sync._fetch_match_by_match_id") as fetch, \
                patch("runtime.result_sync._fetch_finished_matches") as day:
            report = sync_due_prediction_results(self.base_dir, now=datetime(2026, 5, 11, 6))
        native.assert_called_once()
        self.assertEqual(report["updated_count"], 0)
        self.assertEqual(report["pending_count"], 1)
        self.assertEqual(DummyResultManager.saved_calls, [])
        self.assertEqual(next(iter(json.loads(path.read_text()).values()))["last_error"],
                         "verified_native_normaltime_result_pending")
        fetch.assert_not_called()
        day.assert_not_called()

    def test_default_paths_and_refresh_clock_are_used_only_without_explicit_now(self):
        from runtime.paths import get_default_paths
        path = self.base_dir/".okooo-scraper/runtime/result_sync_registry.json"
        registry = json.loads(path.read_text())
        target = {"id": "fotmob:123", "league": "premier_league", "season": "2026",
                  "kickoff": "2026-05-10T23:30:00+08:00", "home_id": "10", "away_id": "20"}
        for entry in registry.values():
            entry.update(result_only=True, native_result_target=target)
        before = datetime(2026, 5, 11, 6)
        after = before+timedelta(minutes=5)
        owner = self
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return owner.clock_time
        def captured(*args):
            owner.clock_time = after
        native_result = {"league_code": "premier_league", "date": "2026-05-10",
                         "home_score": 2, "away_score": 1,
                         "result_evidence": {"score_period": "normaltime", "result_reference": "checked"}}
        for explicit in (None, before):
            path.write_text(json.dumps(registry))
            self.clock_time = before
            with self.subTest(now=explicit), \
                    patch("runtime.result_sync.get_default_paths", return_value=get_default_paths(self.base_dir)), \
                    patch("runtime.result_sync.datetime", Clock), \
                    patch("result_manager.ResultManager", DummyResultManager), \
                    patch("domain.prematch_information.capture_results", side_effect=captured) as capture, \
                    patch("runtime.result_sync._resolve_frozen_native_result", return_value=native_result) as native:
                report = sync_due_prediction_results(now=explicit)
            expected = after if explicit is None else before
            self.assertEqual(report["checked_at"], expected.isoformat())
            capture.assert_called_once_with(self.base_dir.resolve(), [{"payload": {"target": target}}])
            self.assertEqual(native.call_args.args[0], self.base_dir.resolve())
            self.assertEqual(native.call_args.kwargs["now"], expected)
            self.assertEqual(report["updated_count"], 1)
            self.assertEqual(DummyResultManager.saved_calls[-1]["home_score"], 2)

    def test_result_only_queue_keeps_unproven_scores_pending_without_legacy_fetch(self):
        path = self.base_dir/".okooo-scraper/runtime/result_sync_registry.json"
        registry = json.loads(path.read_text())
        for entry in registry.values():
            entry["result_only"] = True
        path.write_text(json.dumps(registry))
        DummyResultManager.reset()
        with patch("result_manager.ResultManager", DummyResultManager), \
                patch("runtime.result_sync._fetch_match_by_match_id") as fetch, \
                patch("runtime.result_sync._fetch_finished_matches") as day:
            report = sync_due_prediction_results(self.base_dir, now=datetime(2026, 5, 11, 6),
                                                 match_ids=set(registry))
        self.assertEqual(report["updated_count"], 0)
        self.assertEqual(report["pending_count"], 1)
        self.assertEqual(DummyResultManager.saved_calls, [])
        fetch.assert_not_called()
        day.assert_not_called()

    def test_verified_native_result_precedes_legacy_network_lookup(self):
        path = self.base_dir/".okooo-scraper/runtime/result_sync_registry.json"
        registry = json.loads(path.read_text())
        for entry in registry.values():
            entry["result_only"] = True
        path.write_text(json.dumps(registry))
        DummyResultManager.reset()
        native = {"league_code": "premier_league", "date": "2026-05-10",
                  "home_score": 2, "away_score": 1,
                  "result_evidence": {"score_period": "normaltime", "result_reference": "checked"}}
        with patch("result_manager.ResultManager", DummyResultManager), \
                patch("runtime.result_sync._resolve_frozen_native_result", return_value=native), \
                patch("runtime.result_sync._fetch_match_by_match_id") as fetch:
            report = sync_due_prediction_results(self.base_dir, now=datetime(2026, 5, 11, 6),
                                                 match_ids=set(registry))
        self.assertEqual(report["updated_count"], 1)
        self.assertEqual(DummyResultManager.saved_calls[0]["home_score"], 2)
        current = json.loads(path.read_text())
        self.assertEqual(next(iter(current.values()))["result_evidence"], native["result_evidence"])
        fetch.assert_not_called()

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_dir = Path(self.temp_dir.name)
        (self.base_dir / "premier_league").mkdir(parents=True, exist_ok=True)
        (self.base_dir / "world_cup").mkdir(parents=True, exist_ok=True)
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        runtime_dir.mkdir(parents=True, exist_ok=True)
        (self.base_dir / "premier_league" / "teams_2025-26.md").write_text(
            "\n".join(
                [
                    "### 第36轮",
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-10 | 23:30 | 西汉姆联 | - | 阿森纳 | 进行中；预测:主胜 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        registry_payload = {
            "premier_league_20260510_西汉姆联_阿森纳": {
                "match_id": "premier_league_20260510_西汉姆联_阿森纳",
                "external_match_id": "",
                "teams_match_id": "premier_league_20260510_西汉姆联_阿森纳",
                "league_code": "premier_league",
                "league_name": "英超",
                "match_date": "2026-05-10",
                "match_time": "",
                "home_team": "西汉姆联",
                "away_team": "阿森纳",
                "prediction": "主胜",
                "confidence": 0.41,
                "registered_at": "2026-05-09T20:09:05.111041",
                "kickoff_source": "fallback_end_of_day",
                "kickoff_at": "2026-05-10T23:59:00",
                "due_at": "2026-05-11T03:59:00",
                "status": "pending",
                "last_prediction_timestamp": "2026-05-09T20:09:04.790761",
                "check_count": 0,
                "last_checked_at": "",
                "result_synced_at": "",
                "last_error": "",
            }
        }
        (runtime_dir / "result_sync_registry.json").write_text(
            json.dumps(registry_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        DummyResultManager.reset()

    def tearDown(self):
        self.temp_dir.cleanup()

    def _write_due_queue(self):
        path = self.base_dir / ".okooo-scraper/runtime/result_sync_registry.json"
        template = next(iter(json.loads(path.read_text(encoding="utf-8")).values()))
        registry = {}
        rows = []
        for index, away in enumerate(("阿森纳", "切尔西", "利物浦")):
            match_id = f"premier_league_20260510_西汉姆联_{away}"
            registry[match_id] = dict(
                template, match_id=match_id, teams_match_id=match_id,
                away_team=away, due_at=f"2026-05-11T0{index + 1}:00:00",
            )
            rows.append(f"| 2026-05-10 | 20:00 | 西汉姆联 | - | {away} | 预测:主胜 |")
        (self.base_dir / "premier_league/teams_2025-26.md").write_text(
            "\n".join(rows) + "\n", encoding="utf-8",
        )
        path.write_text(json.dumps(registry, ensure_ascii=False), encoding="utf-8")
        return path

    def test_bounded_batches_refresh_once_and_report_unchecked_queue(self):
        self._write_due_queue()
        finished = [
            {"league_code": "premier_league", "date": "2026-05-10",
             "home_team": "西汉姆联", "away_team": away,
             "home_score": 2, "away_score": 1, "status": "已结束"}
            for away in ("阿森纳", "切尔西", "利物浦")
        ]
        with patch("runtime.result_sync._fetch_match_by_match_id", return_value=None), patch(
            "runtime.result_sync._fetch_finished_matches", return_value=finished,
        ) as fetch, patch("result_manager.ResultManager", DummyResultManager):
            report = sync_due_prediction_results(
                str(self.base_dir), now=datetime(2026, 5, 11, 12),
                limit=1, max_batches=2,
            )
        self.assertEqual(report["total_due_count"], 3)
        self.assertEqual(report["due_count"], 2)
        self.assertEqual(report["batch_count"], 2)
        self.assertEqual(report["updated_count"], 2)
        self.assertEqual(report["remaining_due_count"], 1)
        self.assertEqual(report["unprocessed_due_count"], 1)
        self.assertEqual(DummyResultManager.refresh_count, 1)
        fetch.assert_called_once()

    def test_unavailable_results_are_checked_once_and_next_run_advances(self):
        path = self._write_due_queue()
        with patch("runtime.result_sync._fetch_match_by_match_id", return_value=None), patch(
            "runtime.result_sync._fetch_finished_matches", return_value=[],
        ), patch("result_manager.ResultManager", DummyResultManager):
            first = sync_due_prediction_results(
                str(self.base_dir), now=datetime(2026, 5, 11, 12),
                limit=1, max_batches=2,
            )
            second = sync_due_prediction_results(
                str(self.base_dir), now=datetime(2026, 5, 11, 13), limit=1,
            )
        self.assertEqual(first["remaining_due_count"], 3)
        self.assertEqual(first["unprocessed_due_count"], 1)
        self.assertTrue(second["updates"][0]["match_id"].endswith("利物浦"))
        registry = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual([entry["check_count"] for entry in registry.values()], [1, 1, 1])
        self.assertEqual(DummyResultManager.refresh_count, 0)

    def test_zero_limit_reports_due_backlog_without_fetching(self):
        self._write_due_queue()
        with patch("runtime.result_sync._fetch_match_by_match_id") as fetch:
            report = sync_due_prediction_results(
                str(self.base_dir), now=datetime(2026, 5, 11, 12), limit=0,
            )
        self.assertEqual(report["due_count"], 0)
        self.assertEqual(report["remaining_due_count"], 3)
        self.assertEqual(report["unprocessed_due_count"], 3)
        fetch.assert_not_called()

    def test_resolve_external_match_id_ignores_internal_match_id_fallback(self):
        payload = {
            "match_id": "world_cup_20260612_墨西哥_南非",
            "external_match_id": "",
            "full_prediction": {"match_id": "123456", "external_match_id": ""},
        }
        self.assertEqual(_resolve_external_match_id(payload), "")

    def test_fetch_match_result_direct_by_match_id_rejects_non_digit_id(self):
        self.assertIsNone(
            _fetch_match_result_direct_by_match_id(
                base_dir=str(self.base_dir),
                external_match_id="world_cup_20260612_墨西哥_南非",
            )
        )

    def test_sync_due_results_refreshes_schedule_from_teams_and_auto_updates(self):
        with patch("runtime.result_sync._fetch_match_by_match_id", return_value=None), patch(
            "runtime.result_sync._fetch_finished_matches",
            return_value=[
                {
                    "league_code": "premier_league",
                    "date": "2026-05-10",
                    "home_team": "西汉姆联",
                    "away_team": "阿森纳",
                    "home_score": 0,
                    "away_score": 1,
                    "status": "已结束",
                }
            ],
        ), patch("result_manager.ResultManager", DummyResultManager):
            report = sync_due_prediction_results(
                base_dir=str(self.base_dir),
                now=datetime(2026, 5, 11, 11, 0, 0),
                limit=20,
            )

        self.assertEqual(report["due_count"], 1)
        self.assertEqual(report["updated_count"], 1)
        self.assertEqual(
            DummyResultManager.saved_calls,
            [
                {
                    "identifier": "西汉姆联 vs 阿森纳",
                    "home_score": 0,
                    "away_score": 1,
                    "league": "premier_league",
                    "date_override": "2026-05-10",
                    "force": False,
                }
            ],
        )
        registry = json.loads(
            (self.base_dir / ".okooo-scraper" / "runtime" / "result_sync_registry.json").read_text(encoding="utf-8")
        )
        entry = registry["premier_league_20260510_西汉姆联_阿森纳"]
        self.assertEqual(entry["match_time"], "23:30")
        self.assertEqual(entry["kickoff_source"], "scheduled_time")
        self.assertEqual(entry["due_at"], "2026-05-11T03:30:00")
        self.assertEqual(entry["status"], "completed")
        self.assertEqual(entry["actual_score"], "0-1")

    def test_sync_prefers_team_date_match_over_conflicting_external_match_id(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        registry_payload = json.loads((runtime_dir / "result_sync_registry.json").read_text(encoding="utf-8"))
        registry_payload["premier_league_20260510_西汉姆联_阿森纳"]["external_match_id"] = "wrong-external-id"
        (runtime_dir / "result_sync_registry.json").write_text(
            json.dumps(registry_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        DummyResultManager.reset()

        with patch(
            "runtime.result_sync._fetch_finished_matches",
            return_value=[
                {
                    "match_id": "day-match",
                    "league_code": "premier_league",
                    "date": "2026-05-10",
                    "home_team": "西汉姆联",
                    "away_team": "阿森纳",
                    "home_score": 0,
                    "away_score": 1,
                    "status": "已结束",
                }
            ],
        ), patch(
            "runtime.result_sync._fetch_match_by_match_id",
            return_value={
                "match_id": "wrong-external-id",
                "league_code": "premier_league",
                "date": "2026-05-10",
                "home_team": "别的主队",
                "away_team": "别的客队",
                "home_score": 9,
                "away_score": 9,
                "status": "已结束",
            },
        ), patch("result_manager.ResultManager", DummyResultManager):
            report = sync_due_prediction_results(
                base_dir=str(self.base_dir),
                now=datetime(2026, 5, 11, 11, 0, 0),
                limit=20,
            )

        self.assertEqual(report["updated_count"], 1)
        self.assertEqual(DummyResultManager.saved_calls[0]["home_score"], 0)
        self.assertEqual(DummyResultManager.saved_calls[0]["away_score"], 1)

    def test_match_finished_item_rejects_match_id_hit_with_wrong_teams(self):
        entry = {
            "external_match_id": "wrong-external-id",
            "league_code": "premier_league",
            "home_team": "西汉姆联",
            "away_team": "阿森纳",
        }
        finished = [
            {
                "match_id": "wrong-external-id",
                "league_code": "premier_league",
                "home_team": "别的主队",
                "away_team": "别的客队",
                "home_score": 9,
                "away_score": 9,
                "status": "已结束",
            }
        ]

        matched = _match_finished_item(entry, finished)

        self.assertIsNone(matched)

    def test_sync_prefers_direct_match_result_before_wrong_day_feed(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        registry_payload = json.loads((runtime_dir / "result_sync_registry.json").read_text(encoding="utf-8"))
        registry_payload["premier_league_20260510_西汉姆联_阿森纳"]["external_match_id"] = "1326947"
        (runtime_dir / "result_sync_registry.json").write_text(
            json.dumps(registry_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        DummyResultManager.reset()

        with patch(
            "runtime.result_sync._fetch_match_by_match_id",
            return_value={
                "match_id": "1326947",
                "league_code": "premier_league",
                "date": "2026-05-10",
                "home_team": "西汉姆联",
                "away_team": "阿森纳",
                "home_score": 2,
                "away_score": 0,
                "status": "已结束",
            },
        ) as direct_fetch, patch(
            "runtime.result_sync._fetch_finished_matches",
            return_value=[
                {
                    "match_id": "wrong-day-match",
                    "league_code": "premier_league",
                    "date": "2026-05-10",
                    "home_team": "别的主队",
                    "away_team": "别的客队",
                    "home_score": 9,
                    "away_score": 9,
                    "status": "已结束",
                }
            ],
        ) as day_fetch, patch("result_manager.ResultManager", DummyResultManager):
            report = sync_due_prediction_results(
                base_dir=str(self.base_dir),
                now=datetime(2026, 5, 11, 11, 0, 0),
                limit=20,
            )

        self.assertEqual(report["updated_count"], 1)
        self.assertEqual(DummyResultManager.saved_calls[0]["home_score"], 2)
        self.assertEqual(DummyResultManager.saved_calls[0]["away_score"], 0)
        direct_fetch.assert_called_once()
        day_fetch.assert_not_called()

    def test_register_prediction_result_sync_prefers_canonical_teams_match_id(self):
        entry = register_prediction_result_sync(
            str(self.base_dir),
            {
                "match_id": "1326947",
                "external_match_id": "1326947",
                "internal_match_id": "premier_league_20260510_西汉姆联_阿森纳",
                "league_code": "premier_league",
                "league_name": "英超",
                "match_date": "2026-05-10",
                "match_time": "23:30",
                "home_team": "西汉姆联",
                "away_team": "阿森纳",
                "prediction": "主胜",
                "confidence": 0.41,
            },
        )

        self.assertEqual(entry["match_id"], "premier_league_20260510_西汉姆联_阿森纳")
        self.assertEqual(entry["teams_match_id"], "premier_league_20260510_西汉姆联_阿森纳")
        self.assertEqual(entry["external_match_id"], "1326947")

        registry = json.loads(
            (self.base_dir / ".okooo-scraper" / "runtime" / "result_sync_registry.json").read_text(encoding="utf-8")
        )
        self.assertIn("premier_league_20260510_西汉姆联_阿森纳", registry)
        self.assertNotIn("1326947", registry)

    def test_register_prediction_result_sync_prefers_ligue1_canonical_teams_match_id(self):
        (self.base_dir / "ligue_1").mkdir(parents=True, exist_ok=True)
        (self.base_dir / "ligue_1" / "teams_2025-26.md").write_text(
            "\n".join(
                [
                    "### 第34轮",
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-18 | 03:00 | 里昂 | 0-4 | 朗斯 | 已结束；预测:客胜 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        entry = register_prediction_result_sync(
            str(self.base_dir),
            {
                "match_id": "1327991",
                "external_match_id": "1327991",
                "internal_match_id": "ligue_1_20260518_里昂_朗斯",
                "league_code": "ligue_1",
                "league_name": "法甲",
                "match_date": "2026-05-18",
                "match_time": "03:00",
                "home_team": "里昂",
                "away_team": "朗斯",
                "prediction": "客胜",
                "confidence": 0.34,
            },
        )

        self.assertEqual(entry["match_id"], "ligue_1_20260518_里昂_朗斯")
        self.assertEqual(entry["teams_match_id"], "ligue_1_20260518_里昂_朗斯")
        self.assertEqual(entry["league_name"], "法甲")
        self.assertEqual(entry["external_match_id"], "1327991")
        self.assertNotIn("strength_diff", entry)
        self.assertNotIn("asian_line", entry)
        self.assertNotIn("euro_closing_odds", entry)

        registry = json.loads(
            (self.base_dir / ".okooo-scraper" / "runtime" / "result_sync_registry.json").read_text(encoding="utf-8")
        )
        self.assertIn("ligue_1_20260518_里昂_朗斯", registry)
        self.assertNotIn("1327991", registry)

    def test_register_prediction_result_sync_keeps_normalized_market_context_when_present(self):
        entry = register_prediction_result_sync(
            str(self.base_dir),
            {
                "match_id": "1329001",
                "external_match_id": "1329001",
                "league_code": "premier_league",
                "league_name": "英超",
                "match_date": "2026-05-10",
                "match_time": "23:30",
                "home_team": "西汉姆联",
                "away_team": "阿森纳",
                "prediction": "主胜",
                "confidence": 0.41,
                "strength_diff": -8.5,
                "asian_line": 0.25,
                "handicap_depth_bucket": "level_shallow",
                "euro_closing_odds": {"home": 3.15, "draw": 3.35, "away": 2.22},
            },
        )

        self.assertEqual(entry["strength_diff"], -8.5)
        self.assertEqual(entry["asian_line"], 0.25)
        self.assertEqual(entry["handicap_depth_bucket"], "level_shallow")
        self.assertEqual(entry["euro_closing_odds"], {"home": 3.15, "draw": 3.35, "away": 2.22})

        registry = json.loads(
            (self.base_dir / ".okooo-scraper" / "runtime" / "result_sync_registry.json").read_text(encoding="utf-8")
        )
        stored = registry["premier_league_20260510_西汉姆联_阿森纳"]
        self.assertEqual(stored["strength_diff"], -8.5)
        self.assertEqual(stored["asian_line"], 0.25)
        self.assertEqual(stored["handicap_depth_bucket"], "level_shallow")
        self.assertEqual(stored["euro_closing_odds"], {"home": 3.15, "draw": 3.35, "away": 2.22})

    def test_refresh_registry_schedule_from_teams_falls_back_to_team_match_when_date_shifted_later(self):
        teams_file = self.base_dir / "premier_league" / "teams_2025-26.md"
        teams_file.write_text(
            "\n".join(
                [
                    "### 第36轮",
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-11 | 00:30 | 西汉姆联 | - | 阿森纳 | 进行中；预测:主胜 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        register_prediction_result_sync(
            str(self.base_dir),
            {
                "match_id": "premier_league_20260510_西汉姆联_阿森纳",
                "teams_match_id": "premier_league_20260510_西汉姆联_阿森纳",
                "league_code": "premier_league",
                "league_name": "英超",
                "match_date": "2026-05-10",
                "match_time": "23:30",
                "home_team": "西汉姆联",
                "away_team": "阿森纳",
                "prediction": "主胜",
                "confidence": 0.41,
            },
        )

        registry = json.loads(
            (self.base_dir / ".okooo-scraper" / "runtime" / "result_sync_registry.json").read_text(encoding="utf-8")
        )
        entry = registry["premier_league_20260510_西汉姆联_阿森纳"]
        self.assertEqual(entry["match_date"], "2026-05-11")
        self.assertEqual(entry["match_time"], "00:30")
        self.assertEqual(entry["kickoff_at"], "2026-05-11T00:30:00")
        self.assertEqual(entry["due_at"], "2026-05-11T04:30:00")

    def test_refresh_registry_schedule_from_teams_rejects_multiple_nearby_candidates(self):
        teams_file = self.base_dir / "premier_league" / "teams_2025-26.md"
        teams_file.write_text(
            "\n".join(
                [
                    "### 第36轮",
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-09 | 20:00 | 西汉姆联 | - | 阿森纳 | 进行中；预测:主胜 |",
                    "| 2026-05-11 | 00:30 | 西汉姆联 | - | 阿森纳 | 进行中；预测:主胜 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        register_prediction_result_sync(
            str(self.base_dir),
            {
                "match_id": "premier_league_20260510_西汉姆联_阿森纳",
                "teams_match_id": "premier_league_20260510_西汉姆联_阿森纳",
                "league_code": "premier_league",
                "league_name": "英超",
                "match_date": "2026-05-10",
                "match_time": "23:30",
                "home_team": "西汉姆联",
                "away_team": "阿森纳",
                "prediction": "主胜",
                "confidence": 0.41,
            },
        )

        registry = json.loads(
            (self.base_dir / ".okooo-scraper" / "runtime" / "result_sync_registry.json").read_text(encoding="utf-8")
        )
        entry = registry["premier_league_20260510_西汉姆联_阿森纳"]
        self.assertEqual(entry["match_date"], "2026-05-10")
        self.assertEqual(entry["match_time"], "23:30")

    def test_refresh_registry_schedule_from_teams_rejects_large_date_gap(self):
        teams_file = self.base_dir / "premier_league" / "teams_2025-26.md"
        teams_file.write_text(
            "\n".join(
                [
                    "### 第36轮",
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-12 | 00:30 | 西汉姆联 | - | 阿森纳 | 进行中；预测:主胜 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        register_prediction_result_sync(
            str(self.base_dir),
            {
                "match_id": "premier_league_20260510_西汉姆联_阿森纳",
                "teams_match_id": "premier_league_20260510_西汉姆联_阿森纳",
                "league_code": "premier_league",
                "league_name": "英超",
                "match_date": "2026-05-10",
                "match_time": "23:30",
                "home_team": "西汉姆联",
                "away_team": "阿森纳",
                "prediction": "主胜",
                "confidence": 0.41,
            },
        )

        registry = json.loads(
            (self.base_dir / ".okooo-scraper" / "runtime" / "result_sync_registry.json").read_text(encoding="utf-8")
        )
        entry = registry["premier_league_20260510_西汉姆联_阿森纳"]
        self.assertEqual(entry["match_date"], "2026-05-10")
        self.assertEqual(entry["match_time"], "23:30")

    def test_refresh_invalidates_completed_result_when_match_id_is_postponed(self):
        teams_file = self.base_dir / "premier_league" / "teams_2025-26.md"
        teams_file.write_text(
            "\n".join(
                [
                    "### 第36轮",
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-06-20 | 20:00 | 西汉姆联 | - | 阿森纳 | "
                    "未开赛 MatchID:1326947；延期改期：2026-05-10→2026-06-20 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        registry_path = (
            self.base_dir / ".okooo-scraper" / "runtime"
            / "result_sync_registry.json"
        )
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        entry = registry["premier_league_20260510_西汉姆联_阿森纳"]
        entry.update(
            external_match_id="1326947",
            status="completed",
            actual_score="0-0",
            actual_winner="draw",
            result_synced_at="2026-05-11T12:00:00",
        )
        registry_path.write_text(
            json.dumps(registry, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        result = sync_due_prediction_results(
            str(self.base_dir), now=datetime(2026, 5, 12), limit=20
        )

        self.assertEqual(result["due_count"], 0)
        repaired = json.loads(registry_path.read_text(encoding="utf-8"))[
            "premier_league_20260510_西汉姆联_阿森纳"
        ]
        self.assertEqual(repaired["status"], "pending")
        self.assertEqual(repaired["match_date"], "2026-06-20")
        self.assertEqual(repaired["match_time"], "20:00")
        self.assertEqual(repaired["actual_score"], "")
        self.assertEqual(repaired["actual_winner"], "")
        self.assertEqual(repaired["result_synced_at"], "")
        self.assertEqual(
            repaired["last_error"], "result_invalidated_by_teams_sot"
        )

    def test_merge_registry_entry_prefers_later_schedule_source(self):
        primary = {
            "match_date": "2026-05-10",
            "match_time": "20:00",
            "kickoff_at": "2026-05-10T20:00:00",
            "due_at": "2026-05-11T00:00:00",
            "league_code": "premier_league",
            "home_team": "西汉姆联",
            "away_team": "阿森纳",
            "teams_match_id": "premier_league_20260510_西汉姆联_阿森纳",
            "check_count": 1,
        }
        secondary = {
            "match_date": "2026-05-10",
            "match_time": "23:30",
            "kickoff_at": "2026-05-10T23:30:00",
            "due_at": "2026-05-11T03:30:00",
            "league_code": "premier_league",
            "home_team": "西汉姆联",
            "away_team": "阿森纳",
            "teams_match_id": "premier_league_20260510_西汉姆联_阿森纳",
            "check_count": 0,
        }

        merged = _merge_registry_entry(primary, secondary)

        self.assertEqual(merged["match_time"], "23:30")
        self.assertEqual(merged["kickoff_at"], "2026-05-10T23:30:00")
        self.assertEqual(merged["due_at"], "2026-05-11T03:30:00")

    def test_migrate_result_sync_registry_match_ids_repairs_invalid_teams_match_id(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        registry_payload = {
            "1326947": {
                "match_id": "1326947",
                "external_match_id": "1326947",
                "teams_match_id": "1326947",
                "internal_match_id": "1326947",
                "league_code": "premier_league",
                "league_name": "英超",
                "match_date": "2026-05-10",
                "match_time": "23:30",
                "home_team": "西汉姆联",
                "away_team": "阿森纳",
                "prediction": "主胜",
                "confidence": 0.41,
                "registered_at": "2026-05-09T20:09:05.111041",
                "kickoff_source": "scheduled_time",
                "kickoff_at": "2026-05-10T23:30:00",
                "due_at": "2026-05-11T03:30:00",
                "status": "pending",
                "last_prediction_timestamp": "2026-05-09T20:09:04.790761",
                "check_count": 0,
                "last_checked_at": "",
                "result_synced_at": "",
                "last_error": "",
            }
        }
        (runtime_dir / "result_sync_registry.json").write_text(
            json.dumps(registry_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        report = migrate_result_sync_registry_match_ids(str(self.base_dir))

        self.assertGreaterEqual(report["migrated_entries"], 1)
        registry = json.loads((runtime_dir / "result_sync_registry.json").read_text(encoding="utf-8"))
        self.assertIn("premier_league_20260510_西汉姆联_阿森纳", registry)
        entry = registry["premier_league_20260510_西汉姆联_阿森纳"]
        self.assertEqual(entry["teams_match_id"], "premier_league_20260510_西汉姆联_阿森纳")
        self.assertEqual(entry["external_match_id"], "1326947")
        self.assertNotIn("1326947", registry)

    def test_sync_due_results_recanonicalizes_stale_teams_match_id_and_completes(self):
        teams_file = self.base_dir / "premier_league" / "teams_2025-26.md"
        teams_file.write_text(
            "\n".join(
                [
                    "### 第36轮",
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-11 | 00:30 | 西汉姆联 | - | 阿森纳 | 进行中；预测:主胜 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        registry_payload = {
            "premier_league_20260510_西汉姆联_切尔西": {
                "match_id": "premier_league_20260510_西汉姆联_切尔西",
                "external_match_id": "",
                "teams_match_id": "premier_league_20260510_西汉姆联_切尔西",
                "league_code": "premier_league",
                "league_name": "英超",
                "match_date": "2026-05-10",
                "match_time": "23:30",
                "home_team": "西汉姆联",
                "away_team": "阿森纳",
                "prediction": "主胜",
                "confidence": 0.41,
                "registered_at": "2026-05-09T20:09:05.111041",
                "kickoff_source": "scheduled_time",
                "kickoff_at": "2026-05-10T23:30:00",
                "due_at": "2026-05-11T03:30:00",
                "status": "pending",
                "last_prediction_timestamp": "2026-05-09T20:09:04.790761",
                "check_count": 0,
                "last_checked_at": "",
                "result_synced_at": "",
                "last_error": "",
            }
        }
        (runtime_dir / "result_sync_registry.json").write_text(
            json.dumps(registry_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        DummyResultManager.reset()

        with patch("runtime.result_sync._fetch_match_by_match_id", return_value=None), patch(
            "runtime.result_sync._fetch_finished_matches",
            return_value=[
                {
                    "league_code": "premier_league",
                    "date": "2026-05-11",
                    "home_team": "西汉姆联",
                    "away_team": "阿森纳",
                    "home_score": 0,
                    "away_score": 1,
                    "status": "已结束",
                }
            ],
        ), patch("result_manager.ResultManager", DummyResultManager):
            report = sync_due_prediction_results(
                base_dir=str(self.base_dir),
                now=datetime(2026, 5, 11, 11, 0, 0),
                limit=20,
            )

        self.assertEqual(report["updated_count"], 1)
        self.assertTrue(report["updates"][0]["rekeyed"])
        registry = json.loads((runtime_dir / "result_sync_registry.json").read_text(encoding="utf-8"))
        self.assertIn("premier_league_20260511_西汉姆联_阿森纳", registry)
        self.assertNotIn("premier_league_20260510_西汉姆联_切尔西", registry)
        entry = registry["premier_league_20260511_西汉姆联_阿森纳"]
        self.assertEqual(entry["status"], "completed")
        self.assertEqual(entry["teams_match_id"], "premier_league_20260511_西汉姆联_阿森纳")
        self.assertEqual(entry["actual_score"], "0-1")

    def test_sync_due_results_marks_missing_teams_row_as_mismatch(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        registry_payload = {
            "premier_league_20260510_西汉姆联_切尔西": {
                "match_id": "premier_league_20260510_西汉姆联_切尔西",
                "external_match_id": "",
                "teams_match_id": "premier_league_20260510_西汉姆联_切尔西",
                "league_code": "premier_league",
                "league_name": "英超",
                "match_date": "2026-05-10",
                "match_time": "23:30",
                "home_team": "西汉姆联",
                "away_team": "切尔西",
                "prediction": "主胜",
                "confidence": 0.41,
                "registered_at": "2026-05-09T20:09:05.111041",
                "kickoff_source": "scheduled_time",
                "kickoff_at": "2026-05-10T23:30:00",
                "due_at": "2026-05-11T03:30:00",
                "status": "pending",
                "last_prediction_timestamp": "2026-05-09T20:09:04.790761",
                "check_count": 0,
                "last_checked_at": "",
                "result_synced_at": "",
                "last_error": "",
            }
        }
        (runtime_dir / "result_sync_registry.json").write_text(
            json.dumps(registry_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        DummyResultManager.reset()

        with patch("runtime.result_sync._fetch_match_by_match_id", return_value=None), patch(
            "runtime.result_sync._fetch_finished_matches",
            return_value=[],
        ), patch("result_manager.ResultManager", DummyResultManager):
            report = sync_due_prediction_results(
                base_dir=str(self.base_dir),
                now=datetime(2026, 5, 11, 11, 0, 0),
                limit=20,
            )

        self.assertEqual(report["updated_count"], 0)
        registry = json.loads((runtime_dir / "result_sync_registry.json").read_text(encoding="utf-8"))
        entry = registry["premier_league_20260510_西汉姆联_切尔西"]
        self.assertEqual(entry["status"], "mismatch")
        self.assertEqual(entry["last_error"], "teams_row_missing")
        self.assertEqual(DummyResultManager.saved_calls, [])

    def test_sync_due_results_marks_external_match_id_team_mismatch(self):
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        registry_payload = json.loads((runtime_dir / "result_sync_registry.json").read_text(encoding="utf-8"))
        registry_payload["premier_league_20260510_西汉姆联_阿森纳"]["external_match_id"] = "wrong-external-id"
        (runtime_dir / "result_sync_registry.json").write_text(
            json.dumps(registry_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        DummyResultManager.reset()

        with patch(
            "runtime.result_sync._fetch_match_by_match_id",
            return_value={
                "match_id": "wrong-external-id",
                "league_code": "premier_league",
                "date": "2026-05-10",
                "home_team": "别的主队",
                "away_team": "别的客队",
                "home_score": 9,
                "away_score": 9,
                "status": "已结束",
            },
        ), patch(
            "runtime.result_sync._fetch_finished_matches",
            return_value=[],
        ), patch("result_manager.ResultManager", DummyResultManager):
            report = sync_due_prediction_results(
                base_dir=str(self.base_dir),
                now=datetime(2026, 5, 11, 11, 0, 0),
                limit=20,
            )

        self.assertEqual(report["updated_count"], 0)
        registry = json.loads((runtime_dir / "result_sync_registry.json").read_text(encoding="utf-8"))
        entry = registry["premier_league_20260510_西汉姆联_阿森纳"]
        self.assertEqual(entry["status"], "mismatch")
        self.assertEqual(entry["last_error"], "external_match_id_team_mismatch")
        self.assertEqual(DummyResultManager.saved_calls, [])

    def test_sync_due_results_closes_from_finished_teams_row_without_external_fetch(self):
        teams_file = self.base_dir / "premier_league" / "teams_2025-26.md"
        teams_file.write_text(
            "\n".join(
                [
                    "### 第36轮",
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-10 | 23:30 | 西汉姆联 | 0-1 | 阿森纳 | 已完赛；预测:主胜 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        DummyResultManager.reset()

        with patch("runtime.result_sync._fetch_match_by_match_id", return_value=None) as direct_fetch, patch(
            "runtime.result_sync._fetch_finished_matches",
            return_value=[],
        ) as day_fetch, patch("result_manager.ResultManager", DummyResultManager):
            report = sync_due_prediction_results(
                base_dir=str(self.base_dir),
                now=datetime(2026, 5, 11, 11, 0, 0),
                limit=20,
            )

        self.assertEqual(report["updated_count"], 1)
        self.assertEqual(DummyResultManager.saved_calls[0]["home_score"], 0)
        self.assertEqual(DummyResultManager.saved_calls[0]["away_score"], 1)
        direct_fetch.assert_not_called()
        day_fetch.assert_not_called()

    def test_sync_due_results_retries_mismatch_when_teams_row_now_finished(self):
        teams_file = self.base_dir / "premier_league" / "teams_2025-26.md"
        teams_file.write_text(
            "\n".join(
                [
                    "### 第36轮",
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-10 | 23:30 | 西汉姆联 | 2-0 | 阿森纳 | 已完赛；预测:主胜 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        registry_payload = json.loads((runtime_dir / "result_sync_registry.json").read_text(encoding="utf-8"))
        registry_payload["premier_league_20260510_西汉姆联_阿森纳"]["status"] = "mismatch"
        registry_payload["premier_league_20260510_西汉姆联_阿森纳"]["last_error"] = "external_match_id_team_mismatch"
        (runtime_dir / "result_sync_registry.json").write_text(
            json.dumps(registry_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        DummyResultManager.reset()

        with patch("runtime.result_sync._fetch_match_by_match_id", return_value=None), patch(
            "runtime.result_sync._fetch_finished_matches",
            return_value=[],
        ), patch("result_manager.ResultManager", DummyResultManager):
            report = sync_due_prediction_results(
                base_dir=str(self.base_dir),
                now=datetime(2026, 5, 11, 11, 0, 0),
                limit=20,
            )

        self.assertEqual(report["updated_count"], 1)
        registry = json.loads((runtime_dir / "result_sync_registry.json").read_text(encoding="utf-8"))
        entry = registry["premier_league_20260510_西汉姆联_阿森纳"]
        self.assertEqual(entry["status"], "completed")
        self.assertEqual(entry["actual_score"], "2-0")

    def test_sync_due_results_prefers_finished_teams_row_over_wrong_external_match_id(self):
        teams_file = self.base_dir / "premier_league" / "teams_2025-26.md"
        teams_file.write_text(
            "\n".join(
                [
                    "### 第36轮",
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-10 | 23:30 | 西汉姆联 | 1-1 | 阿森纳 | 已完赛；预测:主胜 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        registry_payload = json.loads((runtime_dir / "result_sync_registry.json").read_text(encoding="utf-8"))
        registry_payload["premier_league_20260510_西汉姆联_阿森纳"]["external_match_id"] = "wrong-external-id"
        (runtime_dir / "result_sync_registry.json").write_text(
            json.dumps(registry_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        DummyResultManager.reset()

        with patch(
            "runtime.result_sync._fetch_match_by_match_id",
            return_value={
                "match_id": "wrong-external-id",
                "league_code": "premier_league",
                "date": "2026-05-10",
                "home_team": "别的主队",
                "away_team": "别的客队",
                "home_score": 9,
                "away_score": 9,
                "status": "已结束",
            },
        ) as direct_fetch, patch(
            "runtime.result_sync._fetch_finished_matches",
            return_value=[],
        ) as day_fetch, patch("result_manager.ResultManager", DummyResultManager):
            report = sync_due_prediction_results(
                base_dir=str(self.base_dir),
                now=datetime(2026, 5, 11, 11, 0, 0),
                limit=20,
            )

        self.assertEqual(report["updated_count"], 1)
        self.assertEqual(DummyResultManager.saved_calls[0]["home_score"], 1)
        self.assertEqual(DummyResultManager.saved_calls[0]["away_score"], 1)
        direct_fetch.assert_not_called()
        day_fetch.assert_not_called()

    def test_sync_due_results_existing_result_still_closes_from_finished_teams_row(self):
        teams_file = self.base_dir / "premier_league" / "teams_2025-26.md"
        teams_file.write_text(
            "\n".join(
                [
                    "### 第36轮",
                    "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |",
                    "|-----|------|-----|------|-----|------|",
                    "| 2026-05-10 | 23:30 | 西汉姆联 | 3-1 | 阿森纳 | 已完赛；预测:主胜 |",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        DummyExistingResultManager.reset()

        with patch("runtime.result_sync._fetch_match_by_match_id", return_value=None) as direct_fetch, patch(
            "runtime.result_sync._fetch_finished_matches",
            return_value=[],
        ) as day_fetch, patch("result_manager.ResultManager", DummyExistingResultManager):
            report = sync_due_prediction_results(
                base_dir=str(self.base_dir),
                now=datetime(2026, 5, 11, 11, 0, 0),
                limit=20,
            )

        self.assertEqual(report["updated_count"], 1)
        self.assertEqual(DummyExistingResultManager.saved_calls[0]["home_score"], 3)
        self.assertEqual(DummyExistingResultManager.saved_calls[0]["away_score"], 1)
        direct_fetch.assert_not_called()
        day_fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
