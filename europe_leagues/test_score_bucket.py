import unittest
from copy import deepcopy

from domain.fourteen_issue_prediction import _score_summary
from domain.score_bucket import build_score_bucket, classify_total_goals_bucket
from result_manager_archive import _RMArchiveMixin


class _ArchiveHarness(_RMArchiveMixin):
    _json_clone = staticmethod(deepcopy)
    _normalize_persisted_market_context = staticmethod(lambda prediction: {})
    _compact_realtime_context = staticmethod(lambda realtime: {})


class ScoreBucketTest(unittest.TestCase):
    def test_champions_league_aggregates_total_goals_distribution(self):
        result = build_score_bucket(
            "champions_league",
            {
                "available": True,
                "buckets": {
                    "0": 0.05,
                    "1": 0.15,
                    "2": 0.25,
                    "3": 0.30,
                    "4": 0.15,
                    "5": 0.05,
                    "7+": 0.05,
                },
            },
        )

        self.assertTrue(result["available"])
        self.assertEqual(result["prediction"], "2-3")
        self.assertAlmostEqual(result["probability"], 0.55)
        self.assertEqual(result["buckets"], {"0-1": 0.2, "2-3": 0.55, "4+": 0.25})

    def test_other_leagues_remain_unchanged(self):
        result = build_score_bucket(
            "premier_league",
            {"available": True, "buckets": {"2": 1.0}},
        )
        self.assertEqual(result, {})

    def test_completed_score_bucket_boundaries(self):
        self.assertEqual(classify_total_goals_bucket(0), "0-1")
        self.assertEqual(classify_total_goals_bucket(1), "0-1")
        self.assertEqual(classify_total_goals_bucket(2), "2-3")
        self.assertEqual(classify_total_goals_bucket(3), "2-3")
        self.assertEqual(classify_total_goals_bucket(4), "4+")

    def test_fourteen_report_prefers_bucket_when_available(self):
        summary = _score_summary(
            {
                "league_code": "champions_league",
                "score_bucket": {
                    "available": True,
                    "label": "2-3球",
                    "probability": 0.55,
                },
                "top_scores": [["2-1", 0.12], ["1-1", 0.11]],
            }
        )
        self.assertEqual(summary, "比分桶 2-3球 (55.0%)")

    def test_fourteen_report_keeps_exact_scores_without_bucket(self):
        summary = _score_summary(
            {
                "league_code": "premier_league",
                "top_scores": [["2-1", 0.12], ["1-1", 0.11]],
            }
        )
        self.assertEqual(summary, "2-1 > 1-1")

    def test_archive_compaction_preserves_score_bucket(self):
        bucket = {
            "available": True,
            "scheme": "ucl_total_goals_v1",
            "prediction": "2-3",
            "probability": 0.55,
        }
        compact = _ArchiveHarness._compact_archive_full_prediction(
            {"league_code": "champions_league", "score_bucket": bucket}
        )
        self.assertEqual(compact["score_bucket"], bucket)


if __name__ == "__main__":
    unittest.main()
