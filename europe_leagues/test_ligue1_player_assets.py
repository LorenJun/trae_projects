import unittest
from pathlib import Path

from generate_player_data import LEAGUES as GENERATED_LEAGUES
from player_manager import LEAGUES as MANAGED_LEAGUES


EXPECTED_LIGUE1_TEAMS = {
    "巴黎圣日耳曼",
    "马赛",
    "摩纳哥",
    "尼斯",
    "里尔",
    "里昂",
    "斯特拉斯堡",
    "朗斯",
    "布雷斯特",
    "图卢兹",
    "欧塞尔",
    "雷恩",
    "特鲁瓦",
    "昂热",
    "勒阿弗尔",
    "洛里昂",
    "巴黎FC",
    "勒芒",
}


class Ligue1PlayerAssetsTest(unittest.TestCase):
    def test_helper_league_lists_match_current_sot_teams(self):
        self.assertEqual(set(GENERATED_LEAGUES["ligue_1"]["teams"]), EXPECTED_LIGUE1_TEAMS)
        self.assertEqual(set(MANAGED_LEAGUES["ligue_1"]["teams"]), EXPECTED_LIGUE1_TEAMS)

    def test_player_directory_matches_current_sot_teams(self):
        players_dir = Path(__file__).resolve().parent / "ligue_1" / "players"
        team_files = {path.stem for path in players_dir.glob("*.json")}
        self.assertEqual(team_files, EXPECTED_LIGUE1_TEAMS)


if __name__ == "__main__":
    unittest.main()
