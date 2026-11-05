import tempfile
import unittest
from unittest.mock import patch

from domain.market_quality import assess_full_real_market, enforce_full_real_market_gate
from domain.odds import HistoricalOddsReference
from domain.review_learning import PredictionReviewLearningService
from runtime.rag_store import retrieve_hybrid_context


def _complete_market():
    return {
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


class MarketQualityGateTest(unittest.TestCase):
    def test_complete_three_market_snapshot_passes(self):
        quality = assess_full_real_market(_complete_market())

        self.assertTrue(quality["passed"])
        self.assertEqual(quality["missing_markets"], [])

    def test_fetch_failure_and_access_verification_keep_distinct_causes(self):
        for verification in (False, True):
            with self.subTest(verification=verification):
                market = {
                    key: {"blocked": True, "verification_required": True} if verification else {}
                    for key in ("欧赔", "亚值", "大小球")
                }
                result = {
                    "prediction": "主胜", "confidence": 0.61,
                    "realtime": {"okooo": {"attempted": True, "refreshed": False}},
                }
                gated = enforce_full_real_market_gate(
                    result, market_snapshot=market, require_live_refresh=True, live_refresh_ok=False,
                )
                self.assertTrue(gated["prediction_blocked"])
                self.assertEqual(gated["final_probabilities"], {})
                self.assertEqual(gated["market_fetch_failure"]["retryable"], not verification)
                expected = "market_access_verification_required" if verification else "market_refresh_failed"
                self.assertTrue(gated["blocked_reason"].startswith(expected))

    def test_missing_market_blocks_and_preserves_shadow(self):
        market = _complete_market()
        market["大小球"]["final"] = {}
        result = {
            "prediction": "主胜",
            "predicted_winner": "home",
            "confidence": 0.61,
            "final_probabilities": {"home_win": 0.61, "draw": 0.23, "away_win": 0.16},
            "top_scores": [("2-0", 0.12)],
            "staking": {
                "kelly": {
                    "available": True,
                    "recommended": {"outcome": "主胜", "fraction": 0.03},
                }
            },
            "recommended_market": "1x2",
            "recommended_secondary_markets": ["over_under"],
            "important_upset_alert": {"available": True},
        }

        gated = enforce_full_real_market_gate(result, market_snapshot=market)

        self.assertTrue(gated["prediction_blocked"])
        self.assertEqual(gated["prediction"], "数据不完整")
        self.assertEqual(gated["final_probabilities"], {})
        self.assertEqual(gated["blocked_shadow_prediction"]["prediction"], "主胜")
        self.assertEqual(gated["blocked_shadow_prediction"]["top_scores"], [("2-0", 0.12)])
        self.assertEqual(gated["market_quality_gate"]["missing_markets"], ["大小球"])
        self.assertFalse(gated["staking"]["kelly"]["available"])
        self.assertEqual(gated["staking"]["kelly"]["recommended"], {})
        self.assertEqual(gated["recommended_market"], "")
        self.assertEqual(gated["recommended_secondary_markets"], [])
        self.assertTrue(gated["market_avoid"])
        self.assertFalse(gated["important_upset_alert"]["available"])

    def test_complete_market_is_blocked_when_live_refresh_is_required_but_failed(self):
        result = {
            "prediction": "主胜",
            "confidence": 0.61,
            "final_probabilities": {"home_win": 0.61, "draw": 0.23, "away_win": 0.16},
        }

        gated = enforce_full_real_market_gate(
            result,
            market_snapshot=_complete_market(),
            require_live_refresh=True,
            live_refresh_ok=False,
        )

        self.assertTrue(gated["prediction_blocked"])
        self.assertIn("实时盘口刷新", gated["market_quality_gate"]["missing_markets"])
        self.assertFalse(gated["market_quality_gate"]["checks"]["live_refresh"])

class HistoricalAsOfLearningTest(unittest.TestCase):
    def test_completed_samples_exclude_same_day_and_future_results(self):
        samples = {
            "past": {
                "match_id": "past",
                "match_date": "2026-09-10",
                "actual_score": "1-0",
                "actual_winner": "home",
                "predicted_winner": "home",
            },
            "same-day": {
                "match_id": "same-day",
                "match_date": "2026-09-20",
                "actual_score": "2-0",
                "actual_winner": "home",
                "predicted_winner": "home",
            },
            "future": {
                "match_id": "future",
                "match_date": "2026-09-21",
                "actual_score": "0-1",
                "actual_winner": "away",
                "predicted_winner": "away",
            },
            "too-old": {
                "match_id": "too-old",
                "match_date": "2026-08-01",
                "actual_score": "1-1",
                "actual_winner": "draw",
                "predicted_winner": "draw",
            },
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            service = PredictionReviewLearningService(temp_dir)
            for sample in samples.values():
                day = sample["match_date"]
                sample["prematch_prediction"] = {
                    "evidence_schema": 1, "generated_at": day+"T18:00",
                    "recorded_at": day+"T18:01", "kickoff_at": day+"T20:00",
                    "predicted_winner": sample["predicted_winner"],
                    "market_quality_gate": {"passed": True},
                }
            with patch(
                "result_manager.ResultManager._build_unified_prediction_samples",
                return_value=samples,
            ), patch.object(service, "_load_rag_market_lookup", return_value={}), patch.object(
                service, "_load_archive_ou_prob_lookup", return_value={}
            ):
                completed = service._load_completed_samples(days=30, as_of_date="2026-09-20")

        self.assertEqual([item["match_id"] for item in completed], ["past"])


class HistoricalOddsAsOfTest(unittest.TestCase):
    def test_similar_odds_exclude_same_day_and_future_samples(self):
        reference = HistoricalOddsReference.__new__(HistoricalOddsReference)
        reference.cache = type("NoCache", (), {"get": lambda *_a, **_k: None, "set": lambda *_a, **_k: None})()
        reference.memory_history_counts = {"premier_league": 0}
        current = _complete_market()
        common = {
            **current,
            "home_team": "历史主队",
            "away_team": "历史客队",
            "actual_score": "1-0",
            "actual_result": "主胜",
        }
        reference.records_by_league = {
            "premier_league": [
                {**common, "match_id": "past", "match_date": "2026-09-19"},
                {**common, "match_id": "same-day", "match_date": "2026-09-20"},
                {**common, "match_id": "future", "match_date": "2026-09-21"},
            ]
        }
        reference.feature_stats = {"premier_league": {}}

        result = reference.find_similar_matches(
            "premier_league",
            current,
            top_k=5,
            as_of_date="2026-09-20",
        )

        self.assertEqual([item["match_id"] for item in result["similar_matches"]], ["past"])
        self.assertEqual(result["league_history_count"], 1)


class RagAsOfTest(unittest.TestCase):
    def test_retrieval_excludes_same_day_future_and_unknown_dates(self):
        base = {
            "league_code": "premier_league",
            "league_name": "英超",
            "competition_bucket": "domestic_league",
            "home_team": "历史主队",
            "away_team": "历史客队",
            "prediction": "主胜",
            "actual_score": "1-0",
            "actual_result": "主胜",
            "case_type": "prediction_case",
            "text": "英超 历史主队 历史客队",
            "terms": ["英超", "历史主队", "历史客队"],
            "term_counts": {"英超": 1, "历史主队": 1, "历史客队": 1},
            "doc_length": 3,
            "completed": True,
        }
        documents = [
            {**base, "match_id": "past", "match_date": "2026-09-19"},
            {**base, "match_id": "same-day", "match_date": "2026-09-20"},
            {**base, "match_id": "future", "match_date": "2026-09-21"},
            {**base, "match_id": "unknown", "match_date": ""},
        ]
        index = {
            "document_count": len(documents),
            "avgdl": 3.0,
            "document_frequencies": {"英超": 4, "历史主队": 4, "历史客队": 4},
        }
        with patch("runtime.rag_store._load_rag_artifacts", return_value=({"cases": documents}, index)):
            result = retrieve_hybrid_context(
                None,
                league_code="premier_league",
                home_team="当前主队",
                away_team="当前客队",
                market_snapshot={},
                match_date="2026-09-20",
                top_k=5,
                min_score=0.0,
            )

        self.assertEqual([item["match_id"] for item in result["similar_cases"]], ["past"])
        self.assertEqual(result["summary"]["temporal_excluded_count"], 3)


if __name__ == "__main__":
    unittest.main()
