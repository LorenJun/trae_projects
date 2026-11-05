"""联赛优化的近期时序、赛果归并与写回边界验证。"""

from copy import deepcopy
import tempfile
import unittest
from unittest.mock import Mock, patch

from domain.features import TeamEWMALearning
from domain.persistence import PredictionPersistenceService
from result_manager import ResultManager


class TestLeagueOptimizationIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.manager = ResultManager(self.temp.name)

    def test_latest_match_has_larger_ewma_weight(self):
        learning = TeamEWMALearning(self.temp.name)
        learning.cache = Mock()
        learning.cache.get.return_value = None
        rows = [
            {"date": f"2026-10-{17 - i:02}", "points": 3 if i == 0 else 0,
             "team_goals": 5 if i == 0 else 0, "opp_goals": 0 if i == 0 else 5,
             "opponent": "B", "is_home": True, "score": "5-0" if i == 0 else "0-5"}
            for i in range(5)
        ]
        with patch.object(learning, "_iter_finished_team_matches", return_value=rows):
            result = learning.get_team_ewma_features("serie_a", "A", "2026-10-18")
        self.assertEqual(result["ewma"]["points_5"], 1.0)
        self.assertEqual(result["ewma"]["gf_5"], 1.667)
        self.assertEqual(result["ewma"]["ga_5"], 3.333)
        self.assertEqual(result["recent_matches"][0]["date"], "2026-10-17")

    def test_sot_empty_score_clears_archive_settlement_both_orders(self):
        archive = {"actual_score": "4-3", "actual_winner": "home", "source_presence": ["archive"]}
        sot = {"actual_score": "-", "actual_winner": None, "source_presence": ["teams_sot"]}
        for first, second in ((archive, sot), (sot, archive)):
            current = deepcopy(first)
            self.manager._merge_accuracy_sample(current, second)
            self.assertEqual(current["actual_score"], "-")
            self.assertIsNone(current["actual_winner"])

    def test_external_id_merges_same_day_alias_without_joining_score_lists(self):
        sample = {"league": "bundesliga", "match_date": "2026-10-17",
                  "home_team": "法兰克", "away_team": "A", "external_match_id": "1336362",
                  "actual_score": "1-0", "predicted_scores": ["1-0"], "source_presence": ["archive"]}
        row = {**sample, "home_team": "法兰克福", "source_presence": ["teams_sot"]}
        result = self.manager._deduplicate_accuracy_samples({"archive": sample, "sot": row})
        self.assertEqual(len(result), 1)
        self.assertEqual(result["archive"]["predicted_scores"], ["1-0"])

    def test_postmatch_archive_stops_memory_and_registry_writes(self):
        service = PredictionPersistenceService(self.temp.name, None, self.manager)
        result = {"match_id": "12345678", "home_team": "A", "away_team": "B",
                  "match_date": "2020-10-17", "match_time": "20:00",
                  "timestamp": "2026-10-18T18:00", "prediction": "客胜"}
        archive = {"12345678": {"prematch_prediction": {"prediction": "主胜"},
                               "prediction": "主胜", "predicted_winner": "home"}}
        self.manager._save_prediction_archive(archive)
        with patch.object(service, "update_prediction_memory") as memory, \
                patch("domain.persistence.register_prediction_result_sync") as registry:
            saved = service._persist_prediction_side_effects(
                result, "friendly", register_result_sync=True, sync_derivatives=True)
        self.assertTrue(saved["prediction_blocked"])
        self.assertEqual(saved["persisted"]["skipped_reason"], "missing_full_real_market:欧赔,亚值,大小球")
        memory.assert_not_called()
        registry.assert_not_called()
