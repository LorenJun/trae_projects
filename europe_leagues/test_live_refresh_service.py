import unittest
from unittest.mock import patch

from collectors.odds_snapshots import OddsSnapshotRepository
from domain.features import auto_enrich_team_context_if_enabled
from domain.live import LiveRefreshService
from domain.odds import auto_fetch_okooo_totals_if_needed


class _DummyEwmaLearning:
    def get_team_ewma_features(self, **_kwargs):
        return {"available": False}


class LiveRefreshServiceTest(unittest.TestCase):
    def test_capture_timeout_command_identity_flag_does_not_stop_shared_budget(self):
        import subprocess
        from datetime import datetime, timedelta, timezone
        from storage.market_repair_budget import MarketRepairBudget
        from domain.prematch_pilot import run_market_pilot
        now = datetime.now(timezone.utc)
        budget = MarketRepairBudget(self.root.name, {"kickoff": (now+timedelta(hours=2)).isoformat()})
        realtime = self.service.build_realtime("123", "local-chrome", False)
        with patch("domain.live.build_okooo_driver_chain", return_value=["local-chrome"]), patch(
                "domain.live.describe_unavailable_okooo_drivers", return_value=[]), patch(
                "domain.live.refresh_okooo_snapshot",
                side_effect=subprocess.TimeoutExpired(["snapshot", "--strict-identity"], 240)) as fetch:
            result = self.service.refresh_live_snapshot(
                league_code="serie_a", home_team="Home", away_team="Away",
                match_date="2099-11-07", current_odds={}, realtime=realtime,
                force_refresh_odds=True, okooo_driver="local-chrome", okooo_headed=False,
                match_time="22:00", match_id="123", repair_budget=budget)
        self.assertTrue(realtime["okooo"]["retryable"])
        self.assertEqual(realtime["okooo"]["refresh_status"], "capture_timeout")
        self.assertEqual(budget.state()["stop"], "")
        self.assertEqual(budget.state()["refreshes"], 1)
        _, pilot = run_market_pilot(self.root.name, result, realtime,
            kickoff=budget.state()["kickoff"], budget=budget)
        self.assertEqual(pilot["status"], "pilot_initial_refresh_failed")
        self.assertEqual(budget.state()["stop"], "")
        fetch.assert_called_once()

    def test_snapshot_collision_returns_bytes_for_actual_fresh_payload(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from okooo_live_snapshot import _normalize_snapshot_file, _canonical_snapshot_path
        with TemporaryDirectory() as root:
            fresh = Path(root) / "12345.json"
            fresh.write_text(json.dumps({"match_id": "12345"}))
            canonical = Path(_canonical_snapshot_path(str(fresh), "Home", "Away"))
            canonical.write_text(json.dumps({"match_id": "111"}))
            returned = _normalize_snapshot_file(str(fresh), home_team="Home", away_team="Away")
            self.assertEqual(json.loads(Path(returned).read_text())["match_id"], "12345")
            self.assertEqual(json.loads(canonical.read_text())["match_id"], "111")

    def setUp(self):
        from tempfile import TemporaryDirectory
        self.root = TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.service = LiveRefreshService(
            base_dir=self.root.name,
            league_config={"premier_league": {"name": "英超"}},
            team_ewma_learning=_DummyEwmaLearning(),
        )

    def test_sfc_full_names_require_ordered_schedule_binding(self):
        from copy import deepcopy
        payload = {
            "match_id": "1336386", "match_date": "2026-10-31",
            "identity_verified": True, "identity_source": "independent_schedule",
            "identity_proof": {
                "match_id": "1336386", "league": "德甲",
                "home_team": "埃尔沃斯堡", "away_team": "美因茨",
                "kickoff_at": "2026-10-31T03:30:00+08:00", "status": "scheduled",
                "source_url": "https://m.okooo.com/soccer/league/54/",
                "raw_text": "10-31 03:30 埃尔沃斯堡 VS 美因茨",
            },
        }
        arguments = dict(home_team="埃沃斯", away_team="美因茨", match_id="1336386",
                         match_date="2026-10-31", match_time="03:30",
                         league_code="bundesliga", league_name="德甲")
        aliases = {"bundesliga": {"埃沃斯": "埃尔沃斯堡", "埃尔沃斯堡": "埃尔沃斯堡"}}
        with patch("collectors.aliasing.load_team_alias_map", return_value=aliases):
            self.assertEqual(self.service.verified_sfc_teams(payload, **arguments),
                             ("埃尔沃斯堡", "美因茨"))
            for key, value in (("match_id", "999"), ("league", "西甲"),
                               ("home_team", "美因茨"), ("away_team", "埃尔沃斯堡"),
                               ("kickoff_at", "2026-11-01T03:30:00+08:00"),
                               ("kickoff_at", "2026-10-31T04:00:00+08:00"),
                               ("status", "finished"), ("raw_text", "")):
                bad = deepcopy(payload)
                bad["identity_proof"][key] = value
                with self.subTest(key=key, value=value):
                    self.assertIsNone(self.service.verified_sfc_teams(bad, **arguments))
            for key, value in (("match_id", "999"), ("match_date", "2026-11-01"),
                               ("identity_verified", False), ("identity_source", "request")):
                bad = deepcopy(payload)
                bad[key] = value
                self.assertIsNone(self.service.verified_sfc_teams(bad, **arguments))

    def test_historical_replay_skips_live_team_context(self):
        analysis_context = {"as_of_date": "2026-08-30"}
        realtime_context = {}

        with patch("domain.features.build_match_team_context") as mock_build:
            auto_enrich_team_context_if_enabled(
                base_dir="/tmp",
                league_code="premier_league",
                home_team="热刺",
                away_team="纽卡斯尔联",
                analysis_context=analysis_context,
                realtime_context_applied=realtime_context,
            )

        mock_build.assert_not_called()
        self.assertNotIn("team_context", analysis_context)
        self.assertEqual(
            realtime_context["team_context"]["skipped"],
            "historical_replay_requires_frozen_team_context",
        )

    def test_blocked_or_empty_snapshot_is_not_a_successful_refresh(self):
        for verification in (False, True):
            with self.subTest(verification=verification):
                payload = {
                    "match_id": "1296096", "home_team": "阿斯顿维拉",
                    "away_team": "利物浦", "match_date": "2026-05-16",
                    **{key: {"blocked": True, "verification_required": True, "error": "ttl_circuit_open"}
                       if verification else {"found": False}
                       for key in ("欧赔", "亚值", "大小球")},
                }
                realtime = self.service.build_realtime("1296096", "local-chrome", False)
                with patch("domain.live.build_okooo_driver_chain", return_value=["local-chrome"]), patch(
                    "domain.live.describe_unavailable_okooo_drivers", return_value=[]
                ), patch("domain.live.refresh_okooo_snapshot", return_value=("/tmp/failed.json", payload)):
                    self.service.refresh_live_snapshot(
                        league_code="premier_league", home_team="阿斯顿维拉", away_team="利物浦",
                        match_date="2026-05-16", current_odds=None, realtime=realtime,
                        force_refresh_odds=True, okooo_driver="local-chrome", okooo_headed=False,
                        match_time="", match_id="1296096",
                    )
                self.assertFalse(realtime["okooo"]["refreshed"])
                self.assertEqual(realtime["okooo"]["verification_required"], verification)
                self.assertEqual(realtime["okooo"]["retryable"], not verification)
                self.assertTrue(realtime["okooo"]["errors"])
                if verification:
                    self.assertEqual(realtime["okooo"]["errors"][0]["market_errors"]["欧赔"], "ttl_circuit_open")

    def test_historical_replay_keeps_supplied_frozen_team_context(self):
        frozen = {"home": {"avg_possession": 51.0}, "away": {"avg_possession": 49.0}}
        analysis_context = {"as_of_date": "2026-08-30", "team_context": frozen}

        with patch("domain.features.build_match_team_context") as mock_build:
            auto_enrich_team_context_if_enabled(
                base_dir="/tmp",
                league_code="premier_league",
                home_team="热刺",
                away_team="纽卡斯尔联",
                analysis_context=analysis_context,
                realtime_context_applied={},
            )

        mock_build.assert_not_called()
        self.assertIs(analysis_context["team_context"], frozen)

    def test_refresh_live_snapshot_does_not_pollute_realtime_when_snapshot_mismatch(self):
        realtime = self.service.build_realtime("1296096", "driver-a", False)
        current_odds = {"欧赔": {"final": {"home": 1.8}}}
        mismatch_payload = {
            "match_id": "wrong-id",
            "home_team": "其他主队",
            "away_team": "其他客队",
            "match_date": "2026-05-16",
            "欧赔": {"final": {"home": 2.1, "draw": 3.2, "away": 3.6}},
        }
        matching_payload = {
            "match_id": "1296096",
            "home_team": "阿斯顿维拉",
            "away_team": "利物浦",
            "match_date": "2026-05-16",
            "欧赔": {"final": {"home": 1.9, "draw": 3.5, "away": 3.9}},
            "亚值": {"final": {"home": 0.92, "away": 0.96}},
            "大小球": {"found": True, "final": {"line": 2.5}},
        }

        with patch("domain.live.build_okooo_driver_chain", return_value=["driver-a", "driver-b"]), patch(
            "domain.live.describe_unavailable_okooo_drivers", return_value=[]
        ), patch(
            "domain.live.refresh_okooo_snapshot",
            side_effect=[("/tmp/mismatch.json", mismatch_payload), ("/tmp/match.json", matching_payload)],
        ):
            merged = self.service.refresh_live_snapshot(
                league_code="premier_league",
                home_team="阿斯顿维拉",
                away_team="利物浦",
                match_date="2026-05-16",
                current_odds=current_odds,
                realtime=realtime,
                force_refresh_odds=True,
                okooo_driver="driver-a",
                okooo_headed=False,
                match_time="",
                match_id="1296096",
            )

        self.assertTrue(realtime["okooo"]["refreshed"])
        self.assertEqual(realtime["okooo"]["snapshot_path"], "/tmp/match.json")
        self.assertEqual(realtime["okooo"]["match_id"], "1296096")
        self.assertEqual(realtime["okooo"]["driver"], "driver-b")
        self.assertEqual(realtime["okooo"]["errors"][0]["error"], "snapshot_payload_mismatch")
        self.assertEqual(merged["snapshot_path"], "/tmp/match.json")
        self.assertEqual(merged["match_id"], "1296096")

    def test_prepare_prediction_inputs_allows_snapshot_hydrate_when_force_refresh_odds_false(self):
        payload = {
            "match_id": "1296096",
            "home_team": "阿斯顿维拉",
            "away_team": "利物浦",
            "match_date": "2026-05-16",
            "大小球": {"found": True, "final": {"line": 2.5}},
            "欧赔": {"final": {"home": 1.9, "draw": 3.4, "away": 3.8}},
        }

        with patch("domain.live.find_snapshot_for_match", return_value=("/tmp/existing.json", payload)), patch(
            "domain.live.auto_enrich_team_context_if_enabled", return_value=None
        ):
            prepared = self.service.prepare_prediction_inputs(
                home_team="阿斯顿维拉",
                away_team="利物浦",
                league_code="premier_league",
                match_date="2026-05-16",
                current_odds={},
                match_id="1296096",
                force_refresh_odds=False,
                okooo_driver="local-chrome",
                okooo_headed=False,
                match_time="",
                analysis_context={},
            )

        self.assertEqual(prepared["current_odds"]["match_id"], "1296096")
        self.assertEqual(prepared["current_odds"]["snapshot_path"], "/tmp/existing.json")
        self.assertEqual(prepared["realtime"]["okooo"]["snapshot_path"], "/tmp/existing.json")
        self.assertEqual(prepared["realtime"]["context_applied"]["existing_snapshot_odds"]["ok"], True)
        self.assertEqual(prepared["realtime"]["context_applied"]["okooo_totals_fetch"]["skipped"], "force_refresh_odds=False")

    def test_hydrate_existing_snapshot_odds_uses_team_fallback_without_match_id(self):
        realtime = self.service.build_realtime("", "local-chrome", False)
        payload = {
            "match_id": "1296096",
            "home_team": "阿斯顿维拉",
            "away_team": "利物浦",
            "match_date": "2026-05-16",
            "大小球": {"found": True, "final": {"line": 3.5}},
            "欧赔": {"final": {"home": 1.9, "draw": 3.4, "away": 3.8}},
        }

        with patch("domain.live.find_snapshot_for_match", return_value=("/tmp/existing.json", payload)) as mock_find:
            merged = self.service.hydrate_existing_snapshot_odds(
                league_code="premier_league",
                current_odds={},
                realtime=realtime,
                match_id="",
                home_team="阿斯顿维拉",
                away_team="利物浦",
                match_date="2026-05-16",
            )

        self.assertEqual(mock_find.call_args.kwargs["match_id"], "")
        self.assertEqual(merged["大小球"]["final"]["line"], 3.5)
        self.assertEqual(merged["snapshot_path"], "/tmp/existing.json")
        self.assertEqual(realtime["context_applied"]["existing_snapshot_odds"]["ok"], True)
        self.assertEqual(realtime["okooo"]["match_id"], "1296096")

    def test_hydrate_existing_snapshot_odds_recovers_market_from_state_excerpt(self):
        realtime = self.service.build_realtime("1324786", "local-chrome", False)
        payload = {
            "match_id": "1324786",
            "home_team": "比利时",
            "away_team": "突尼斯",
            "match_date": "2026-06-06",
            "欧赔": {
                "blocked": True,
                "_state_excerpt": "99家平均\t1.275.1210.83\t1.315.188.96\t>",
            },
            "亚值": {
                "blocked": True,
                "_state_excerpt": "平均指数\t1.88球半1.90\t1.87球半2.09\t",
            },
        }

        with patch("domain.live.find_snapshot_for_match", return_value=("/tmp/existing.json", payload)):
            merged = self.service.hydrate_existing_snapshot_odds(
                league_code="world_cup",
                current_odds={},
                realtime=realtime,
                match_id="1324786",
                home_team="比利时",
                away_team="突尼斯",
                match_date="2026-06-06",
            )

        self.assertEqual(merged["欧赔"]["initial"], {"home": 1.27, "draw": 5.12, "away": 10.83})
        self.assertEqual(merged["欧赔"]["final"], {"home": 1.31, "draw": 5.18, "away": 8.96})
        self.assertEqual(merged["亚值"]["initial"]["handicap_text"], "球半")
        self.assertEqual(merged["亚值"]["final"]["handicap"], -1.5)
        self.assertEqual(merged["亚值"]["final"]["away_water"], 2.09)

    def test_odds_snapshot_repository_recovers_market_from_state_excerpt(self):
        current_odds = OddsSnapshotRepository.extract_current_odds_live_snapshot(
            {
                "match_id": "1324786",
                "欧赔": {
                    "blocked": True,
                    "_state_excerpt": "99家平均\t1.275.1210.83\t1.315.188.96\t>",
                },
                "亚值": {
                    "blocked": True,
                    "_state_excerpt": "平均指数\t1.88球半1.90\t1.87球半2.09\t",
                },
            }
        )

        self.assertEqual(current_odds["欧赔"]["final"]["home"], 1.31)
        self.assertEqual(current_odds["亚值"]["final"]["handicap_text"], "球半")
        self.assertEqual(current_odds["亚值"]["company_mode"], "average_row_fallback")
        self.assertTrue(current_odds["欧赔"]["blocked"])
        self.assertTrue(current_odds["亚值"]["blocked"])
        self.assertEqual(current_odds["market_fetch_status"]["欧赔"]["status"], "verification_required")
        self.assertEqual(current_odds["market_fetch_status"]["亚值"]["status"], "verification_required")
        self.assertEqual(current_odds["market_fetch_status"]["大小球"]["status"], "unavailable")
        self.assertEqual(current_odds["market_coverage"]["coverage_label"], "none")

    def test_prepare_prediction_inputs_skips_network_refresh_and_totals_fetch_when_force_refresh_odds_false(self):
        with patch.object(self.service, "refresh_live_snapshot", wraps=self.service.refresh_live_snapshot) as mock_refresh, patch.object(
            self.service, "ensure_totals_if_needed", wraps=self.service.ensure_totals_if_needed
        ) as mock_totals, patch("domain.live.find_snapshot_for_match", return_value=None), patch(
            "domain.live.auto_enrich_team_context_if_enabled", return_value=None
        ):
            prepared = self.service.prepare_prediction_inputs(
                home_team="阿斯顿维拉",
                away_team="利物浦",
                league_code="premier_league",
                match_date="2026-05-16",
                current_odds={"欧赔": {"final": {"home": 1.9}}},
                match_id="1296096",
                force_refresh_odds=False,
                okooo_driver="local-chrome",
                okooo_headed=False,
                match_time="",
                analysis_context={},
            )

        self.assertEqual(mock_refresh.call_count, 1)
        self.assertEqual(mock_totals.call_count, 1)
        self.assertFalse(prepared["realtime"]["okooo"]["attempted"])
        self.assertFalse(prepared["realtime"]["context_applied"]["okooo_totals_fetch"]["attempted"])
        self.assertEqual(prepared["realtime"]["context_applied"]["okooo_totals_fetch"]["skipped"], "force_refresh_odds=False")

    def test_prepare_prediction_inputs_refresh_uses_hydrated_match_id(self):
        payload = {
            "match_id": "1300083",
            "home_team": "门兴格拉德巴赫",
            "away_team": "霍芬海姆",
            "match_date": "2099-05-17",
            "大小球": {"found": True, "final": {"line": 3.5}},
        }

        with patch("domain.live.find_snapshot_for_match", return_value=("/tmp/existing.json", payload)), patch.object(
            self.service, "refresh_live_snapshot", return_value={"match_id": "1300083"}
        ) as mock_refresh, patch.object(
            self.service, "ensure_totals_if_needed", return_value={"match_id": "1300083"}
        ), patch("domain.live.auto_enrich_team_context_if_enabled", return_value=None):
            prepared = self.service.prepare_prediction_inputs(
                home_team="门兴格拉德巴赫",
                away_team="霍芬海姆",
                league_code="bundesliga",
                match_date="2099-05-17",
                current_odds={},
                match_id="1300078",
                force_refresh_odds=True,
                okooo_driver="local-chrome",
                okooo_headed=False,
                match_time="22:00",
                analysis_context={},
            )

        self.assertEqual(mock_refresh.call_args.kwargs["match_id"], "1300083")
        self.assertEqual(prepared["realtime"]["okooo"]["match_id"], "1300083")

    def test_prepare_prediction_inputs_passes_friendly_lookup_override(self):
        with patch("domain.live.find_snapshot_for_match", return_value=None), patch.object(
            self.service, "refresh_live_snapshot", return_value={}
        ) as mock_refresh, patch.object(
            self.service, "ensure_totals_if_needed", return_value={}
        ) as mock_totals, patch("domain.live.auto_enrich_team_context_if_enabled", return_value=None):
            self.service.prepare_prediction_inputs(
                home_team="比利时",
                away_team="突尼斯",
                league_code="friendly",
                match_date="2099-06-06",
                current_odds={},
                match_id="",
                force_refresh_odds=True,
                okooo_driver="local-chrome",
                okooo_headed=False,
                match_time="21:00",
                analysis_context={"competition_type": "friendly", "okooo_league_name_override": "友谊赛"},
            )

        self.assertEqual(mock_refresh.call_args.kwargs["league_name_override"], "友谊赛")
        mock_totals.assert_not_called()

    def test_refresh_report_match_odds_uses_driver_chain_instead_of_hardcoded_local_chrome(self):
        payload = {
            "match_id": "1296096",
            "home_team": "阿斯顿维拉",
            "away_team": "利物浦",
            "match_date": "2026-05-16",
            "欧赔": {"final": {"home": 1.9, "draw": 3.4, "away": 3.8}},
        }
        driver_calls = []

        def fake_refresh(*args, **kwargs):
            driver_calls.append((kwargs["driver"], kwargs.get("strict_identity"), kwargs.get("match_id"), kwargs.get("match_time")))
            if kwargs["driver"] == "driver-a":
                return None
            return "/tmp/report.json", payload

        with patch("domain.live.build_okooo_driver_chain", return_value=["driver-a", "driver-b"]), patch(
            "domain.live.refresh_okooo_snapshot", side_effect=fake_refresh
        ):
            result = self.service.refresh_report_match_odds(
                league_code="premier_league",
                match_date="2026-05-16",
                home_team="阿斯顿维拉",
                away_team="利物浦",
                current_odds={},
                okooo_driver="browser-use",
                okooo_headed=True,
            )

        self.assertEqual(
            driver_calls,
            [
                ("driver-a", True, "", ""),
                ("driver-b", True, "", ""),
            ],
        )
        self.assertEqual(result["match_id"], "1296096")

    def test_refresh_live_snapshot_skips_conflicting_match_id_when_current_odds_already_has_real_totals(self):
        realtime = self.service.build_realtime("1300080", "driver-a", False)
        current_odds = {
            "match_id": "1300080",
            "大小球": {"final": {"line": 3.75}},
        }
        conflicting_payload = {
            "match_id": "1300078",
            "home_team": "法兰克福",
            "away_team": "斯图加特",
            "match_date": "2026-05-16",
            "大小球": {"found": True, "final": {"line": 4.75}},
        }

        with patch("domain.live.build_okooo_driver_chain", return_value=["driver-a"]), patch(
            "domain.live.describe_unavailable_okooo_drivers", return_value=[]
        ), patch(
            "domain.live.refresh_okooo_snapshot", return_value=("/tmp/conflict.json", conflicting_payload)
        ):
            merged = self.service.refresh_live_snapshot(
                league_code="bundesliga",
                home_team="法兰克福",
                away_team="斯图加特",
                match_date="2026-05-16",
                current_odds=current_odds,
                realtime=realtime,
                force_refresh_odds=True,
                okooo_driver="driver-a",
                okooo_headed=False,
                match_time="",
                match_id="1300080",
            )

        self.assertIs(merged, current_odds)
        self.assertEqual(realtime["okooo"]["match_id"], "1300080")
        self.assertEqual(realtime["okooo"]["errors"][0]["error"], "snapshot_match_id_conflict")

    def test_refresh_report_match_odds_passes_explicit_match_context_in_strict_mode(self):
        payload = {
            "match_id": "1296096",
            "home_team": "阿斯顿维拉",
            "away_team": "利物浦",
            "match_date": "2026-05-16",
            "欧赔": {"final": {"home": 1.9, "draw": 3.4, "away": 3.8}},
        }
        refresh_kwargs = []

        def fake_refresh(*args, **kwargs):
            refresh_kwargs.append(kwargs)
            return "/tmp/report.json", payload

        with patch("domain.live.build_okooo_driver_chain", return_value=["driver-a"]), patch(
            "domain.live.refresh_okooo_snapshot", side_effect=fake_refresh
        ):
            result = self.service.refresh_report_match_odds(
                league_code="premier_league",
                match_date="2026-05-16",
                home_team="阿斯顿维拉",
                away_team="利物浦",
                current_odds={},
                match_id="1296096",
                match_time="03:00",
            )

        self.assertEqual(refresh_kwargs[0]["strict_identity"], True)
        self.assertEqual(refresh_kwargs[0]["match_id"], "1296096")
        self.assertEqual(refresh_kwargs[0]["match_time"], "03:00")
        self.assertEqual(result["match_id"], "1296096")

    def test_refresh_report_match_odds_prefer_existing_only_skips_when_market_content_is_real(self):
        with patch("domain.live.build_okooo_driver_chain", return_value=["driver-a"]), patch(
            "domain.live.refresh_okooo_snapshot", return_value=(
                "/tmp/report.json",
                {
                    "match_id": "1296096",
                    "home_team": "阿斯顿维拉",
                    "away_team": "利物浦",
                    "match_date": "2026-05-16",
                    "欧赔": {"final": {"home": 1.9, "draw": 3.4, "away": 3.8}},
                },
            )
        ) as mock_refresh:
            empty_shell = {"欧赔": {"initial": {}, "final": {}}}
            refreshed = self.service.refresh_report_match_odds(
                league_code="premier_league",
                match_date="2026-05-16",
                home_team="阿斯顿维拉",
                away_team="利物浦",
                current_odds=empty_shell,
                prefer_existing=True,
            )
            real_market = {"欧赔": {"final": {"home": 1.85, "draw": 3.5, "away": 4.1}}}
            reused = self.service.refresh_report_match_odds(
                league_code="premier_league",
                match_date="2026-05-16",
                home_team="阿斯顿维拉",
                away_team="利物浦",
                current_odds=real_market,
                prefer_existing=True,
            )

        self.assertEqual(mock_refresh.call_count, 1)
        self.assertEqual(refreshed["match_id"], "1296096")
        self.assertIs(reused, real_market)

    def test_auto_fetch_okooo_totals_if_needed_rejects_mismatched_snapshot_payload(self):
        current_odds = {"欧赔": {"final": {"home": 1.9}}}
        payload = {
            "match_id": "wrong-id",
            "home_team": "其他主队",
            "away_team": "其他客队",
            "match_date": "2026-05-16",
            "大小球": {"found": True, "final": {"line": 3.5}},
        }

        with patch("domain.odds.build_okooo_driver_chain", return_value=["driver-a"]), patch(
            "domain.odds.describe_unavailable_okooo_drivers", return_value=[]
        ), patch("domain.odds.refresh_okooo_snapshot", return_value=("/tmp/mismatch.json", payload)):
            merged, diag = auto_fetch_okooo_totals_if_needed(
                base_dir="/tmp",
                league_code="premier_league",
                league_name="英超",
                match_date="2026-05-16",
                home_team="阿斯顿维拉",
                away_team="利物浦",
                current_odds=current_odds,
                analysis_context={},
                to_float=LiveRefreshService.to_float,
                okooo_driver="local-chrome",
                okooo_headed=False,
                match_time="",
                match_id="1296096",
            )

        self.assertIs(merged, current_odds)
        self.assertFalse(diag["ok"])
        self.assertEqual(diag["error"], "snapshot payload mismatch")
        self.assertEqual(diag["payload_match_id"], "wrong-id")

    def test_auto_fetch_okooo_totals_if_needed_accepts_matching_snapshot_payload(self):
        current_odds = {"欧赔": {"final": {"home": 1.9}}}
        payload = {
            "match_id": "1296096",
            "home_team": "阿斯顿维拉",
            "away_team": "利物浦",
            "match_date": "2026-05-16",
            "大小球": {
                "found": True,
                "initial": {"line": 2.25},
                "final": {"line": 2.5},
                "companies": [{"name": "A"}],
            },
        }

        with patch("domain.odds.build_okooo_driver_chain", return_value=["driver-a"]), patch(
            "domain.odds.describe_unavailable_okooo_drivers", return_value=[]
        ), patch("domain.odds.refresh_okooo_snapshot", return_value=("/tmp/match.json", payload)):
            merged, diag = auto_fetch_okooo_totals_if_needed(
                base_dir="/tmp",
                league_code="premier_league",
                league_name="英超",
                match_date="2026-05-16",
                home_team="阿斯顿维拉",
                away_team="利物浦",
                current_odds=current_odds,
                analysis_context={},
                to_float=LiveRefreshService.to_float,
                okooo_driver="local-chrome",
                okooo_headed=False,
                match_time="",
                match_id="1296096",
            )

        self.assertTrue(diag["ok"])
        self.assertEqual(diag["source_snapshot"], "/tmp/match.json")
        self.assertEqual(merged["大小球"]["final"]["line"], 2.5)
        self.assertEqual(merged["大小球"]["initial"]["line"], 2.25)
        self.assertEqual(merged["大小球"]["companies"][0]["name"], "A")


if __name__ == "__main__":
    unittest.main()
