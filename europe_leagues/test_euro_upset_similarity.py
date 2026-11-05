import json
import tempfile
import unittest
from pathlib import Path

from domain.inference_upset import _UpsetMixin
from domain.inference_scores import _InferenceScoresMixin
from domain.inference_market import _MarketMixin
from domain.market_quality import assess_full_real_market
from domain.odds import parse_handicap_value
from domain.fourteen_issue_prediction import _parse_sfc_1x2_odds
from domain.upset_alert import UPSET_ALERT_REQUIRED_KEYS, build_important_upset_alert
from domain.upset import UpsetAnalyzer
from domain.writeback import build_prediction_note
from result_manager_archive import _RMArchiveMixin


class _MarketDummy(_MarketMixin):
    @staticmethod
    def _to_float(value):
        try:
            if value in (None, ""):
                return None
            return float(value)
        except Exception:
            return None

    @staticmethod
    def _parse_handicap_value(value):
        return parse_handicap_value(value)


class _ArchiveDummy(_RMArchiveMixin):
    @staticmethod
    def _normalize_persisted_market_context(payload):
        return {}


class EuroUpsetSimilarityTest(unittest.TestCase):
    def _analyzer(self) -> UpsetAnalyzer:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        cases = [
            {
                "案例ID": "case_1",
                "比赛日期": "2026-09-01",
                "联赛": "英超",
                "主队": "A",
                "客队": "B",
                "预测结果": "主胜",
                "实际结果": "客胜",
                "实际比分": "1-2",
                "爆冷等级": "重大爆冷",
                "爆冷类型": "弱队胜强队",
                "赔率变化": "欧赔初赔 1.82/3.55/4.40 -> 1.90/3.48/4.10",
            },
            {
                "案例ID": "case_2",
                "比赛日期": "2026-09-02",
                "联赛": "英超",
                "主队": "C",
                "客队": "D",
                "预测结果": "主胜",
                "实际结果": "客胜",
                "实际比分": "0-1",
                "爆冷等级": "中等爆冷",
                "爆冷类型": "弱队胜强队",
                "赔率变化": "欧赔初赔 1.80/3.58/4.45 -> 1.88/3.50/4.12",
            },
            {
                "案例ID": "case_3",
                "比赛日期": "2026-09-03",
                "联赛": "英超",
                "主队": "E",
                "客队": "F",
                "预测结果": "主胜",
                "实际结果": "主胜",
                "实际比分": "2-0",
                "爆冷等级": "微弱爆冷",
                "爆冷类型": "大球爆冷",
                "赔率变化": "欧赔初赔 1.84/3.50/4.35 -> 1.91/3.46/4.08",
            },
        ]
        (base / "爆冷案例库.json").write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
        return UpsetAnalyzer(base_dir=str(base), league_config={"premier_league": {"name": "英超"}})

    def test_parse_text_euro_odds_and_build_distribution(self):
        analyzer = self._analyzer()
        result = analyzer.assess_upset_potential(
            home_team="Home",
            away_team="Away",
            league_code="premier_league",
            strength_diff=12.0,
            home_strength={},
            away_strength={},
            predicted_outcome="主胜",
            confidence=0.52,
            european_odds={
                "initial": {"home": 1.81, "draw": 3.56, "away": 4.42},
                "final": {"home": 1.89, "draw": 3.49, "away": 4.11},
            },
        )
        similarity = result["euro_upset_similarity"]
        self.assertTrue(similarity["available"])
        self.assertEqual(similarity["sample_size"], 3)
        self.assertEqual(similarity["dominant_outcome"], "客胜")
        self.assertGreaterEqual(similarity["result_rates"]["客胜"], 0.6)
        self.assertEqual(similarity["recommended_action"], "hedge")
        self.assertIn("欧赔相似盘", " ".join(result["factors"]))

    def test_similarity_adjustment_moves_probability_towards_dominant_result(self):
        final_prob = {"home_win": 0.48, "draw": 0.27, "away_win": 0.25}
        adjusted, diag = _UpsetMixin._apply_euro_upset_similarity_adjustment(
            final_prob,
            upset_potential={
                "euro_upset_similarity": {
                    "available": True,
                    "sample_size": 3,
                    "avg_similarity": 0.88,
                    "dominant_outcome": "客胜",
                    "dominant_rate": 0.67,
                    "prediction_support_rate": 0.33,
                    "recommended_action": "hedge",
                    "hint": "结构化欧赔相似冷门盘3场",
                    "top_cases": [],
                }
            },
            current_prediction="主胜",
        )
        self.assertTrue(diag["applied"])
        self.assertLess(adjusted["home_win"], final_prob["home_win"])
        self.assertGreater(adjusted["away_win"], final_prob["away_win"])
        self.assertAlmostEqual(sum(adjusted.values()), 1.0)

    def test_laliga_home_pump_trap_raises_risk_and_moves_probability(self):
        analyzer = self._analyzer()
        analyzer.league_config["la_liga"] = {"name": "西甲"}
        asian = {
            "initial": {"handicap_value": -0.5, "home_water": 1.85, "away_water": 2.02},
            "final": {"handicap_value": -0.75, "home_water": 1.964, "away_water": 1.852},
        }
        euro = {
            "initial": {"home": 1.9267, "draw": 3.2863, "away": 3.9037},
            "final": {"home": 1.7737, "draw": 3.707, "away": 4.4253},
        }
        totals = {
            "initial": {"line": 2.5, "over": 1.9075, "under": 1.9175},
            "final": {"line": 2.75, "over": 1.8875, "under": 1.955},
        }
        result = analyzer.assess_upset_potential(
            home_team="西班牙人",
            away_team="埃尔切",
            league_code="la_liga",
            strength_diff=12.0,
            home_strength={},
            away_strength={},
            predicted_outcome="主胜",
            confidence=0.44,
            asian_handicap=asian,
            european_odds=euro,
            over_under_odds=totals,
        )
        trap = result["laliga_home_pump_away_over_trap"]
        self.assertTrue(trap["detected"])
        self.assertIn("主赔深压", " ".join(result["factors"]))
        self.assertGreaterEqual(result["index"], 40)

        adjusted, diag = _UpsetMixin._apply_laliga_home_pump_trap_adjustment(
            {"home_win": 0.44, "draw": 0.31, "away_win": 0.25},
            upset_potential=result,
            current_prediction="主胜",
        )
        self.assertTrue(diag["applied"])
        self.assertLess(adjusted["home_win"], 0.44)
        self.assertGreater(adjusted["away_win"], 0.25)

    def test_laliga_home_pump_trap_flip_requires_historical_miss_evidence(self):
        rejected = _UpsetMixin._qualify_laliga_home_pump_trap_flip(
            {
                "market_movement_review": {
                    "matched_key": "home:home:home:home_deepen:euro_asian_same_direction",
                    "matched": {"sample_count": 3, "miss_rate": 0.3333},
                }
            }
        )
        qualified = _UpsetMixin._qualify_laliga_home_pump_trap_flip(
            {
                "market_movement_review": {
                    "matched_key": "home:home:home:home_deepen:euro_asian_same_direction",
                    "matched": {"sample_count": 3, "miss_rate": 0.6667},
                }
            }
        )
        self.assertFalse(rejected["qualified"])
        self.assertEqual(rejected["reason"], "insufficient_historical_miss_evidence")
        self.assertTrue(qualified["qualified"])

    def test_laliga_home_pump_trap_adds_away_over_score_tail(self):
        top_scores = [("2-1", 0.42), ("1-1", 0.32), ("1-0", 0.26)]
        score_probs = {"1-3": 0.018, "2-3": 0.016, "1-2": 0.025, "2-1": 0.05}
        adjusted, diag = _InferenceScoresMixin._restore_league_directional_score_tail(
            top_scores,
            top_scores,
            league_code="la_liga",
            score_probs=score_probs,
            current_odds={"大小球": {"final": {"line": 2.75}}},
            upset_potential={"laliga_home_pump_away_over_trap": {"detected": True}},
            operation_pattern={},
        )
        self.assertTrue(diag["applied"])
        self.assertEqual(adjusted[-1][0], "1-3")
        self.assertEqual(diag["laliga_away_over_tail"], "1-3")

    def test_laliga_market_operation_does_not_treat_home_pump_as_genuine(self):
        market = _MarketDummy()
        euro = {
            "initial": {"home": 1.9267, "draw": 3.2863, "away": 3.9037},
            "final": {"home": 1.7737, "draw": 3.707, "away": 4.4253},
        }
        asian = {
            "initial": {"handicap_value": -0.5, "home_water": 1.85, "away_water": 2.0167},
            "final": {"handicap_value": -0.75, "home_water": 1.964, "away_water": 1.852},
        }
        sentiment = market.detect_market_movement_sentiment(euro, asian)
        operation = market.classify_market_operation_pattern(
            league_code="la_liga",
            european_odds=euro,
            asian_handicap=asian,
            ou_signal={"available": True, "signals": ["ou_line_up", "over_water_drop"], "final_line": 2.75},
            market_sentiment=sentiment,
        )
        self.assertEqual(operation["verdict"], "deceptive")
        self.assertEqual(
            operation["direction_handicap_matrix"]["verdict_dir"],
            "laliga_home_pump_away_over_trap",
        )
        self.assertIn(
            "laliga_line_up_high_water_euro_down_ou_up_away_over_trap",
            operation["deception_signals"],
        )

    def test_important_upset_alert_includes_actionable_strategy(self):
        alert = build_important_upset_alert(
            {
                "prediction": "主胜",
                "confidence": 0.44,
                "final_probabilities": {"home_win": 0.384, "draw": 0.331, "away_win": 0.285},
                "upset_potential": {
                    "index": 88.94,
                    "level": "高",
                    "factors": ["[西甲反打盘] 主赔深压+升盘高水+大小球升盘，防客胜大球尾部"],
                    "laliga_home_pump_away_over_trap": {"detected": True},
                },
                "laliga_home_pump_trap_adjustment": {"applied": True},
            }
        )
        self.assertTrue(alert["available"])
        for key in UPSET_ALERT_REQUIRED_KEYS:
            self.assertIn(key, alert)
        self.assertEqual(alert["schema_version"], "2026-09-19.v1")
        self.assertIn("重要爆冷提示", alert["title"])
        self.assertIn("主胜降胆", alert["strategy"])
        self.assertIn("防平/客", alert["strategy"])
        self.assertIn("重要爆冷提示", alert["display"]["note"])
        self.assertTrue(alert["display"]["advice"].startswith("冷门应对:"))
        self.assertEqual(alert["display"]["block_lines"][0], alert["title"])

    def test_prediction_note_persists_important_upset_strategy(self):
        note = build_prediction_note(
            {
                "prediction": "主胜",
                "confidence": 0.44,
                "final_probabilities": {"home_win": 0.44, "draw": 0.31, "away_win": 0.25},
                "top_scores": [("2-1", 0.05), ("1-1", 0.04), ("1-3", 0.02)],
                "upset_potential": {"level": "高", "index": 88.94},
                "important_upset_alert": build_important_upset_alert(
                    {
                        "prediction": "主胜",
                        "confidence": 0.44,
                        "final_probabilities": {"home_win": 0.44, "draw": 0.31, "away_win": 0.25},
                        "upset_potential": {
                            "level": "高",
                            "index": 88.94,
                            "laliga_home_pump_away_over_trap": {"detected": True},
                        },
                    }
                ),
                "match_id": "case-1",
            }
        )
        self.assertIn("冷门应对:高:", note)
        self.assertIn("主胜降胆", note)

    def test_archive_compaction_keeps_pre_match_evidence_fields(self):
        alert = build_important_upset_alert(
            {
                "prediction": "主胜",
                "confidence": 0.44,
                "final_probabilities": {"home_win": 0.44, "draw": 0.31, "away_win": 0.25},
                "upset_potential": {"level": "高", "index": 88.94},
            }
        )
        compacted = _ArchiveDummy._compact_archive_full_prediction(
            {
                "match_id": "case-1",
                "prediction": "主胜",
                "confidence": 0.44,
                "final_probabilities": {"home_win": 0.44, "draw": 0.31, "away_win": 0.25},
                "all_probabilities": {"主胜": 0.44, "平局": 0.31, "客胜": 0.25},
                "historical_odds_reference": {"available": True, "summary": {"sample_size": 3}},
                "important_upset_alert": alert,
                "euro_upset_similarity_adjustment": {"applied": True, "shift": 0.04},
                "laliga_home_pump_trap_adjustment": {"applied": True, "shift": 0.05},
                "dealer_operation_pattern": {"verdict": "deceptive"},
                "analysis_context": {"market": "test"},
                "match_intelligence": {"signals": ["test-signal"]},
            }
        )
        for key in (
            "final_probabilities",
            "all_probabilities",
            "historical_odds_reference",
            "important_upset_alert",
            "euro_upset_similarity_adjustment",
            "laliga_home_pump_trap_adjustment",
            "dealer_operation_pattern",
            "analysis_context",
            "match_intelligence",
        ):
            self.assertIn(key, compacted)

    def test_sfc_issue_1x2_odds_cannot_bypass_full_market_gate(self):
        odds = _parse_sfc_1x2_odds(
            "1 英超 09-19 22:00 [9]埃弗顿 VS 伊普斯[10] 胜 1.80 平 3.78 负 4.28 态度"
        )
        self.assertEqual(odds["欧赔"]["final"], {"home": 1.8, "draw": 3.78, "away": 4.28})
        quality = assess_full_real_market(odds)
        self.assertFalse(quality["passed"])
        self.assertEqual(quality["missing_markets"], ["亚值", "大小球"])


if __name__ == "__main__":
    unittest.main()
