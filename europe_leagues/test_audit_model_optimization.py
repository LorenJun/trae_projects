"""审计缺口的回归；合成数据仅验证约束，不证明实战收益。"""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from domain.model_validation import build_model_evaluation
from domain.prediction_evidence import certified_evaluation_entries
from domain.selection_policy import build_selection_policy
from result_manager import ResultManager
from test_model_validation import archive_fixture


class TestAuditModelOptimization(unittest.TestCase):
    def test_memory_uses_standalone_markers_and_multiline_entries(self):
        with tempfile.TemporaryDirectory() as root:
            manager = ResultManager(str(Path(root) / "europe_leagues"))
            manager.paths.memory_file.write_text(
                "说明：<!-- prediction-memory:start --> 和 <!-- prediction-memory:end -->\n"
                "<!-- prediction-memory:start -->\n"
                "- [serie_a|2026-10-01|A|B] 2026-10-01 意甲 A vs B | MatchID: 12345678\n"
                "  预测: 客胜 (55%) | 比分: 0-1 > 1-1 > 0-2 | 大小球: 中性 2.5\n"
                "  ■ 赛果: 平局 1-1\n"
                "  · MatchID: 12345678 | 记忆ID: serie_a|2026-10-01|A|B | 更新时间: 2026-10-02\n"
                "<!-- prediction-memory:end -->\n", encoding="utf-8",
            )
            rows = list(manager._iter_memory_prediction_entries())
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["external_match_id"], "12345678")
            self.assertEqual(rows[0]["predicted_winner"], "away")
            self.assertEqual(rows[0]["actual_winner"], "draw")
            self.assertEqual(rows[0]["predicted_scores"], ["0-1", "1-1", "0-2"])
            self.assertIsNone(rows[0]["predicted_ou"])

    def test_six_column_market_review_does_not_become_fixture(self):
        with tempfile.TemporaryDirectory() as root:
            manager = ResultManager(root)
            path = Path(manager._teams_md_path("serie_a"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                "| 2026-10-01 | 20:00 | A | 1-0 | B | 预测:主胜 |\n"
                "| 2026-10-01 | A vs B | 1-0 | 主胜 | 升盘 | 复盘 |\n",
                encoding="utf-8",
            )
            rows = list(manager._iter_teams_rows())
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["home_team"], "A")

    def test_duplicate_versions_use_earliest_frozen_not_winning_version(self):
        first = deepcopy(archive_fixture()["0"])
        first.update(external_match_id="12345678", actual_score="1-0")
        first["prematch_prediction"]["final_probabilities"] = {
            "home_win": .1, "draw": .2, "away_win": .7,
        }
        later = deepcopy(first)
        later["prematch_prediction"]["recorded_at"] = "2026-10-01T18:02:00+08:00"
        later["prematch_prediction"]["final_probabilities"] = {
            "home_win": .7, "draw": .2, "away_win": .1,
        }
        archive = {"later": later, "first": first}
        original = deepcopy(archive)
        rows, excluded = certified_evaluation_entries(archive, before_date="2026-10-02")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1]["final_probabilities"]["away_win"], .7)
        self.assertEqual(excluded["duplicate_match_versions"], 1)
        self.assertEqual(archive, original)
        evidence = build_model_evaluation(archive, before_date="2026-10-02")
        self.assertEqual(evidence["certified_sample_count"], 1)
        self.assertEqual(evidence["by_league"]["serie_a"]["models"]["final"]["top1_hits"], 0)

    def test_conflicting_settled_facts_exclude_both_versions(self):
        first = deepcopy(archive_fixture()["0"])
        first.update(external_match_id="12345678", actual_score="1-0")
        second = deepcopy(first)
        second.update(actual_score="0-1", actual_winner="away")
        rows, exclusions = certified_evaluation_entries(
            {"first": first, "second": second}, before_date="2026-10-02",
        )
        self.assertEqual(rows, [])
        self.assertEqual(exclusions["result_identity_conflict"], 2)

    def test_each_daily_fold_has_exclusive_prior_date_training(self):
        result = build_model_evaluation(archive_fixture(), before_date="2026-10-05")
        validation = result["by_league"]["serie_a"]["model_validation"]["elo"]
        self.assertTrue(validation["enabled"])
        self.assertEqual(
            [(fold["match_date"], fold["prior_sample_count"]) for fold in validation["expanding_daily_folds"]],
            [("2026-10-02", 10), ("2026-10-03", 20), ("2026-10-04", 30)],
        )

    def test_last_day_regression_cannot_hide_in_positive_holdout_total(self):
        archive = archive_fixture()
        for index in range(30, 40):
            archive[str(index)]["prematch_prediction"]["model_predictions"]["elo"] = {
                "home_win": .39, "draw": .31, "away_win": .30,
            }
        evidence = build_model_evaluation(archive, before_date="2026-10-05")
        validation = evidence["by_league"]["serie_a"]["model_validation"]["elo"]
        self.assertLess(validation["holdout"]["nll_delta"], 0)
        self.assertGreater(validation["expanding_daily_folds"][-1]["validation"]["nll_delta"], 0)
        self.assertFalse(validation["enabled"])

    def test_model_market_disagreement_requires_market_direction_cover(self):
        result = {
            "prediction": "主胜",
            "final_probabilities": {"home_win": .65, "draw": .15, "away_win": .20},
            "market_snapshot": {"欧赔": {"final": {"home": 3.5, "draw": 3.2, "away": 2.0}}},
        }
        policy = build_selection_policy(result)
        self.assertTrue(policy["model_market_disagreement"])
        self.assertFalse(policy["single_allowed"])
        self.assertEqual(set(policy["required_cover_codes"]), {"3", "1", "0"})
        self.assertTrue(policy["tail_audit"]["market_draw_protection"])
        self.assertTrue(any("背离" in reason for reason in policy["reasons"]))

    def test_freeze_includes_selection_and_alert_policy(self):
        result = {
            "selection_policy": {"required_cover_codes": ["3", "1"], "forbid_single": True},
            "important_upset_alert": {"forbid_single": True},
        }
        frozen = ResultManager._prediction_version_snapshot(result)
        result["selection_policy"]["required_cover_codes"].append("0")
        self.assertEqual(frozen["selection_policy"]["required_cover_codes"], ["3", "1"])
        self.assertEqual(frozen["important_upset_alert"], {"forbid_single": True})
