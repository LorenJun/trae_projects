import tempfile
import unittest

from app.cli import _prepare_predict_match_runtime
from data_collector import OKOOO_SCHEDULE_LEAGUE_NAMES
from domain.constants import competition_display_name, normalize_competition_code
from domain.fourteen_issue_prediction import _resolve_mode
from domain.market_quality import enforce_full_real_market_gate
from domain.postprocess import PredictionPostprocessService
from enhanced_prediction_workflow import LEAGUE_CONFIG
from okooo_fetch_daily_schedule import _league_code
from okooo_save_snapshot import _mobile_league_url, _normalize_okooo_league_name
from runtime.rag_store import _build_summary
from runtime.result_sync import register_prediction_result_sync


class CompetitionRegistryTest(unittest.TestCase):
    def test_requested_competitions_have_stable_codes_and_model_configs(self):
        expected = {
            "英超": "premier_league",
            "西甲": "la_liga",
            "意甲": "serie_a",
            "德甲": "bundesliga",
            "法甲": "ligue_1",
            "世界杯": "world_cup",
            "欧冠": "champions_league",
            "欧国联": "uefa_nations_league",
            "国家队": "international",
        }
        for alias, code in expected.items():
            with self.subTest(alias=alias):
                self.assertEqual(normalize_competition_code(alias), code)
                self.assertIn(code, LEAGUE_CONFIG)
                self.assertEqual(LEAGUE_CONFIG[code]["name"], competition_display_name(code))

    def test_nations_league_runtime_is_independent_archive_only_bucket(self):
        prepared = _prepare_predict_match_runtime("欧国联", {}, no_write=False)
        self.assertEqual(prepared["runtime_league_code"], "uefa_nations_league")
        self.assertFalse(prepared["reference_only"])
        self.assertTrue(prepared["archive_only"])
        self.assertEqual(prepared["analysis_context"]["competition_type"], "uefa_nations_league")
        self.assertEqual(prepared["analysis_context"]["okooo_league_name_override"], "欧国联")

    def test_generic_international_can_use_explicit_okooo_competition_hint(self):
        prepared = _prepare_predict_match_runtime(
            "国家队",
            {},
            no_write=False,
            league_hint="世预赛",
        )
        self.assertEqual(prepared["runtime_league_code"], "international")
        self.assertEqual(prepared["analysis_context"]["okooo_league_name_override"], "世预赛")
        self.assertTrue(prepared["archive_only"])

    def test_okooo_routes_nations_league_without_friendly_alias(self):
        self.assertEqual(_normalize_okooo_league_name("uefa_nations_league"), "欧国联")
        self.assertEqual(_mobile_league_url("uefa_nations_league"), "https://m.okooo.com/saishi/2589/")
        self.assertEqual(_league_code("欧国联"), "uefa_nations_league")
        self.assertEqual(_league_code("欧冠"), "champions_league")
        self.assertEqual(OKOOO_SCHEDULE_LEAGUE_NAMES["world_cup"], "世界杯")
        self.assertEqual(OKOOO_SCHEDULE_LEAGUE_NAMES["champions_league"], "欧冠")
        self.assertEqual(OKOOO_SCHEDULE_LEAGUE_NAMES["uefa_nations_league"], "欧国联")

    def test_fourteen_issue_routes_europa_alias_to_formal_engine(self):
        self.assertEqual(
            _resolve_mode("欧罗巴"),
            {
                "mode": "formal",
                "league_code": "europa_league",
                "league_name": "欧罗巴",
            },
        )

    def test_archive_only_result_sync_keeps_nations_league_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            entry = register_prediction_result_sync(
                temp_dir,
                {
                    "match_id": "1317001",
                    "external_match_id": "1317001",
                    "league_code": "uefa_nations_league",
                    "match_date": "2026-09-27",
                    "match_time": "02:45",
                    "home_team": "英格兰",
                    "away_team": "西班牙",
                    "prediction": "主胜",
                    "confidence": 0.45,
                },
            )
        self.assertEqual(entry["league_code"], "uefa_nations_league")
        self.assertEqual(entry["league_name"], "欧国联")

    def test_rag_summary_normalizes_english_outcome_codes(self):
        summary = _build_summary(
            [
                {"actual_result": "home", "actual_score": "2-0"},
                {"actual_result": "draw", "actual_score": "1-1"},
                {"actual_result": "away_win", "actual_score": "0-1"},
            ],
            [],
            [],
        )
        self.assertEqual(summary["completed_similar_case_count"], 3)
        self.assertAlmostEqual(summary["home_win_rate"], 1 / 3, places=4)
        self.assertAlmostEqual(summary["draw_rate"], 1 / 3, places=4)
        self.assertAlmostEqual(summary["away_win_rate"], 1 / 3, places=4)

    def test_missing_kelly_initial_is_explicitly_unavailable(self):
        snapshot = PredictionPostprocessService.build_market_snapshot(
            {"凯利": {"final": {"home": 0.92, "draw": 0.96, "away": 1.01}}}
        )
        self.assertTrue(snapshot["凯利"]["available"])
        self.assertEqual(snapshot["凯利"]["initial_status"], "unavailable")
        self.assertEqual(
            snapshot["凯利"]["initial_unavailable_reason"],
            "source_does_not_expose_initial_kelly",
        )

    def test_null_kelly_initial_is_explicitly_unavailable(self):
        snapshot = PredictionPostprocessService.build_market_snapshot(
            {
                "凯利": {
                    "initial": {"home": None, "draw": None, "away": None},
                    "final": {"home": 0.92, "draw": 0.96, "away": 1.01},
                }
            }
        )
        self.assertTrue(snapshot["凯利"]["available"])
        self.assertEqual(snapshot["凯利"]["initial_status"], "unavailable")

    def test_market_gate_replaces_advice_with_no_bet_message(self):
        result = {
            "prediction": "主胜",
            "confidence": 0.6,
            "final_probabilities": {"home_win": 0.6, "draw": 0.25, "away_win": 0.15},
            "top_scores": [["2-0", 0.2]],
            "live_betting_advice": "旧建议",
        }
        enforce_full_real_market_gate(result, market_snapshot={})
        self.assertTrue(result["prediction_blocked"])
        self.assertIn("禁止下注", result["live_betting_advice"])


if __name__ == "__main__":
    unittest.main()
