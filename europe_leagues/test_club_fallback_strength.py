import os
import unittest

from domain.team_strength import TeamStrengthService


class ClubFallbackStrengthTests(unittest.TestCase):
    def setUp(self):
        self.svc = TeamStrengthService()

    def test_club_fallback_table_exists(self):
        path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), 'data', 'club_fallback_strength.json'
        )
        self.assertTrue(os.path.exists(path))

    def test_promoted_team_without_player_file_uses_club_fallback(self):
        # 埃尔沃斯堡/帕德博恩从 2.Bundesliga 升上，understat 既无本级别本赛季数据、
        # 又从未覆盖其低级别历史，缺 players 文件；应走俱乐部兜底而非坍缩到 flat_default(50)。
        for team in ('埃尔沃斯堡', '帕德博恩'):
            res = self.svc.analyze_team_strength('bundesliga', team)
            self.assertEqual(res['strength_source'], 'club_fallback', team)
            self.assertLess(res['strength'], 50.0, team)
            self.assertLess(res['attack'], 1.0, team)
            self.assertLess(res['defense'], 1.0, team)

    def test_empty_players_file_also_uses_club_fallback(self):
        # 沙尔克04 有档案但 players 为空，同样不应停在 flat_default(50)。
        res = self.svc.analyze_team_strength('bundesliga', '沙尔克04')
        self.assertEqual(res['strength_source'], 'club_fallback')
        self.assertLess(res['strength'], 50.0)

    def test_promoted_bottom_below_weakest_data_backed_team(self):
        # 兜底强度应落在联赛底部：低于现存最弱的数据驱动队（汉堡）。
        promoted = self.svc.analyze_team_strength('bundesliga', '埃尔沃斯堡')
        weakest_data = self.svc.analyze_team_strength('bundesliga', '汉堡')
        self.assertEqual(weakest_data['strength_source'], 'rating_signal')
        self.assertLess(promoted['strength'], weakest_data['strength'])

    def test_data_backed_team_not_overridden_by_fallback(self):
        # 有真实数据的队不受兜底表影响。
        res = self.svc.analyze_team_strength('bundesliga', '拜仁慕尼黑')
        self.assertEqual(res['strength_source'], 'rating_signal')
        self.assertGreater(res['strength'], 80)

    def test_unknown_team_still_flat_default(self):
        res = self.svc.analyze_team_strength('bundesliga', '不存在的队XYZ')
        self.assertEqual(res['strength_source'], 'flat_default')
        self.assertEqual(res['strength'], 50.0)


if __name__ == '__main__':
    unittest.main()
