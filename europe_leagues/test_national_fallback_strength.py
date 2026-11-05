import json
import os
import tempfile
import unittest
from pathlib import Path

from domain.league_model_profile import LeagueModelProfileResolver
from domain.team_strength import TeamStrengthService


class NationalFallbackStrengthTests(unittest.TestCase):
    def setUp(self):
        self.svc = TeamStrengthService()

    def test_known_national_team_uses_fallback_not_flat_default(self):
        # 阿根廷在国家队兜底表里应得到差异化高强度，而非默认 50。
        res = self.svc.analyze_team_strength('friendly', '阿根廷')
        self.assertEqual(res['strength_source'], 'national_fallback')
        self.assertGreater(res['strength'], 80)
        self.assertGreater(res['attack'], 1.2)

    def test_weak_national_team_lower_than_strong(self):
        strong = self.svc.analyze_team_strength('friendly', '阿根廷')
        weak = self.svc.analyze_team_strength('friendly', '泰国')
        self.assertGreater(strong['strength'], weak['strength'])
        self.assertGreater(strong['attack'], weak['attack'])

    def test_two_unknown_teams_are_not_identical(self):
        # 之前所有未知球队都退回同一组默认值导致预测趋同；现在应区分开。
        a = self.svc.analyze_team_strength('friendly', '中国')
        b = self.svc.analyze_team_strength('friendly', '伊拉克')
        self.assertNotEqual(a['strength'], b['strength'])

    def test_truly_unknown_team_falls_back_to_flat_default(self):
        res = self.svc.analyze_team_strength('friendly', '不存在的队XYZ')
        self.assertEqual(res['strength_source'], 'flat_default')
        self.assertEqual(res['strength'], 50.0)

    def test_national_strength_table_exists(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'national_team_strength.json')
        self.assertTrue(os.path.exists(path))

    def test_profile_resolver_uses_premier_league_live_defaults(self):
        resolver = LeagueModelProfileResolver(os.path.dirname(os.path.abspath(__file__)))
        profile = resolver.resolve('premier_league')
        self.assertEqual(profile['profile_id'], 'premier_league_high_tempo_press_v2')
        self.assertEqual(profile['profile_version'], 2)
        self.assertEqual(profile['strategy_family'], 'premier_league')
        self.assertEqual(profile['xg_strength_weight'], 0.12)
        self.assertEqual(profile['lambda_recent_form_weight'], 0.32)

    def test_profile_resolver_keeps_five_leagues_independent(self):
        resolver = LeagueModelProfileResolver(os.path.dirname(os.path.abspath(__file__)))
        expected = {
            'premier_league': 'premier_league',
            'la_liga': 'la_liga',
            'serie_a': 'serie_a',
            'bundesliga': 'bundesliga',
            'ligue_1': 'ligue_1',
        }
        profiles = {league: resolver.resolve(league) for league in expected}
        self.assertEqual(
            {league: profile['strategy_family'] for league, profile in profiles.items()},
            expected,
        )
        self.assertEqual(len({profile['profile_id'] for profile in profiles.values()}), len(expected))

    def test_profile_resolver_allows_premier_league_override_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_dir = Path(temp_dir) / 'config'
            config_dir.mkdir(parents=True, exist_ok=True)
            (config_dir / 'league_model_profiles.json').write_text(
                json.dumps(
                    {
                        'premier_league': {
                            'profile_id': 'premier_league_diag_v1',
                            'xg_strength_weight': 0.15,
                            'lambda_recent_form_weight': 0.3,
                        }
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding='utf-8',
            )
            resolver = LeagueModelProfileResolver(temp_dir)
            profile = resolver.resolve('premier_league')
        self.assertEqual(profile['profile_id'], 'premier_league_diag_v1')
        self.assertEqual(profile['xg_strength_weight'], 0.15)
        self.assertEqual(profile['lambda_recent_form_weight'], 0.3)


if __name__ == '__main__':
    unittest.main()
