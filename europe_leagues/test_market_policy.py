import unittest
from pathlib import Path

from domain.market_policy import MarketPolicyResolver


class MarketPolicyResolverTest(unittest.TestCase):
    def setUp(self):
        self.resolver = MarketPolicyResolver(str(Path(__file__).resolve().parent))

    def test_resolve_serie_a_policy_uses_fullseason_id(self):
        resolved = self.resolver.resolve('serie_a')
        self.assertEqual(resolved['policy_id'], 'serie-a-market-v2_fullseason')
        self.assertEqual(resolved['policy_version'], 3)
        self.assertIn('国际米兰', resolved['strong_teams'])
        self.assertEqual(resolved['market_specialization']['primary_market'], 'ah')

    def test_apply_match_context_promotes_strong_away_deep(self):
        resolved = self.resolver.apply_match_context(
            league_code='serie_a',
            home_team='维罗纳',
            away_team='国际米兰',
            handicap_bucket='1',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_away')
        self.assertEqual(meta['matched_rule_id'], 'strong_away_deep')
        self.assertEqual(meta['matched_rule_grade'], 'S')
        self.assertEqual(meta['primary_market'], 'ah')
        self.assertEqual(meta['secondary_markets'], ['1x2', 'top3'])
        self.assertFalse(meta['caution'])
        self.assertFalse(meta['avoid'])

    def test_apply_match_context_promotes_strong_away_three_quarter(self):
        resolved = self.resolver.apply_match_context(
            league_code='serie_a',
            home_team='萨索洛',
            away_team='尤文图斯',
            handicap_bucket='0.75',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['matched_rule_id'], 'strong_away_three_quarter')
        self.assertEqual(meta['matched_rule_grade'], 'A')
        self.assertEqual(meta['primary_market'], 'ah')

    def test_apply_match_context_keeps_mid_lower_half_ball_as_selective(self):
        resolved = self.resolver.apply_match_context(
            league_code='serie_a',
            home_team='莱切',
            away_team='热那亚',
            handicap_bucket='0.5',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'mid_lower_clash')
        self.assertEqual(meta['matched_rule_id'], 'mid_lower_half_ball')
        self.assertEqual(meta['matched_rule_grade'], 'B')
        self.assertEqual(meta['primary_market'], '1x2')

    def test_apply_match_context_downgrades_strong_home_very_deep(self):
        resolved = self.resolver.apply_match_context(
            league_code='serie_a',
            home_team='国际米兰',
            away_team='维罗纳',
            handicap_bucket='1.5+',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_home')
        self.assertEqual(meta['matched_downgrade_rule_id'], 'strong_home_very_deep')
        self.assertTrue(meta['caution'])
        self.assertTrue(meta['avoid'])

    def test_apply_match_context_downgrades_strong_vs_strong(self):
        resolved = self.resolver.apply_match_context(
            league_code='serie_a',
            home_team='国际米兰',
            away_team='尤文图斯',
            handicap_bucket='0.5',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_vs_strong')
        self.assertEqual(meta['matched_downgrade_rule_id'], 'strong_vs_strong_broad')
        self.assertTrue(meta['caution'])
        self.assertTrue(meta['avoid'])

    def test_resolve_la_liga_policy_uses_fullseason_id(self):
        resolved = self.resolver.resolve('la_liga')
        self.assertEqual(resolved['policy_id'], 'la-liga-market-v1_fullseason')
        self.assertEqual(resolved['policy_version'], 1)
        self.assertIn('巴塞罗那', resolved['strong_teams'])
        self.assertEqual(resolved['market_specialization']['primary_market'], '1x2')

    def test_resolve_bundesliga_policy_uses_fullseason_id(self):
        resolved = self.resolver.resolve('bundesliga')
        self.assertEqual(resolved['policy_id'], 'bundesliga-market-v1_fullseason')
        self.assertEqual(resolved['policy_version'], 1)
        self.assertIn('拜仁慕尼黑', resolved['strong_teams'])
        self.assertEqual(resolved['market_specialization']['primary_market'], '1x2')

    def test_resolve_premier_league_policy_uses_fullseason_id(self):
        resolved = self.resolver.resolve('premier_league')
        self.assertEqual(resolved['policy_id'], 'premier-league-market-v1_fullseason')
        self.assertEqual(resolved['policy_version'], 1)
        self.assertIn('曼城', resolved['strong_teams'])
        self.assertEqual(resolved['market_specialization']['primary_market'], '1x2')

    def test_resolve_ligue_1_policy_uses_fullseason_id(self):
        resolved = self.resolver.resolve('ligue_1')
        self.assertEqual(resolved['policy_id'], 'ligue-1-market-v1_fullseason')
        self.assertEqual(resolved['policy_version'], 1)
        self.assertIn('巴黎圣日耳曼', resolved['strong_teams'])
        self.assertEqual(resolved['market_specialization']['primary_market'], '1x2')

    def test_apply_match_context_promotes_la_liga_strong_home_deep(self):
        resolved = self.resolver.apply_match_context(
            league_code='la_liga',
            home_team='巴塞罗那',
            away_team='瓦伦西亚',
            handicap_bucket='1.25',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_home')
        self.assertEqual(meta['matched_rule_id'], 'strong_home_deep_direction')
        self.assertEqual(meta['matched_rule_grade'], 'S')
        self.assertEqual(meta['primary_market'], '1x2')

    def test_apply_match_context_promotes_bundesliga_strong_home_one_quarter(self):
        resolved = self.resolver.apply_match_context(
            league_code='bundesliga',
            home_team='拜仁慕尼黑',
            away_team='奥格斯堡',
            handicap_bucket='1.25',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_home')
        self.assertEqual(meta['matched_rule_id'], 'strong_home_one_quarter')
        self.assertEqual(meta['matched_rule_grade'], 'A')
        self.assertEqual(meta['primary_market'], '1x2')

    def test_apply_match_context_promotes_premier_league_strong_home_very_deep(self):
        resolved = self.resolver.apply_match_context(
            league_code='premier_league',
            home_team='曼城',
            away_team='狼队',
            handicap_bucket='1.5+',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_home')
        self.assertEqual(meta['matched_rule_id'], 'strong_home_very_deep')
        self.assertEqual(meta['matched_rule_grade'], 'S')
        self.assertEqual(meta['primary_market'], '1x2')

    def test_apply_match_context_promotes_la_liga_strong_away_sharp_ah(self):
        resolved = self.resolver.apply_match_context(
            league_code='la_liga',
            home_team='马略卡',
            away_team='皇家马德里',
            handicap_bucket='0.75',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_away')
        self.assertEqual(meta['matched_rule_id'], 'strong_away_sharp_ah')
        self.assertEqual(meta['matched_rule_grade'], 'A')
        self.assertEqual(meta['primary_market'], 'ah')

    def test_apply_match_context_downgrades_la_liga_mid_lower(self):
        resolved = self.resolver.apply_match_context(
            league_code='la_liga',
            home_team='赫塔费',
            away_team='奥萨苏纳',
            handicap_bucket='0.25',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'mid_lower_clash')
        self.assertEqual(meta['matched_downgrade_rule_id'], 'mid_lower_broad')
        self.assertTrue(meta['caution'])
        self.assertTrue(meta['avoid'])

    def test_apply_match_context_promotes_bundesliga_mid_lower_three_quarter(self):
        resolved = self.resolver.apply_match_context(
            league_code='bundesliga',
            home_team='圣保利',
            away_team='科隆',
            handicap_bucket='0.75',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'mid_lower_clash')
        self.assertEqual(meta['matched_rule_id'], 'mid_lower_three_quarter')
        self.assertEqual(meta['matched_rule_grade'], 'A-')
        self.assertEqual(meta['primary_market'], '1x2')

    def test_apply_match_context_downgrades_bundesliga_strong_away_shallow(self):
        resolved = self.resolver.apply_match_context(
            league_code='bundesliga',
            home_team='圣保利',
            away_team='拜仁慕尼黑',
            handicap_bucket='0.25',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_away')
        self.assertEqual(meta['matched_downgrade_rule_id'], 'strong_away_shallow')
        self.assertTrue(meta['caution'])
        self.assertTrue(meta['avoid'])

    def test_apply_match_context_downgrades_premier_league_strong_home_shallow(self):
        resolved = self.resolver.apply_match_context(
            league_code='premier_league',
            home_team='阿森纳',
            away_team='富勒姆',
            handicap_bucket='0.5',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_home')
        self.assertEqual(meta['matched_downgrade_rule_id'], 'strong_home_shallow')
        self.assertTrue(meta['caution'])
        self.assertTrue(meta['avoid'])

    def test_apply_match_context_promotes_ligue_1_strong_home_one_ball(self):
        resolved = self.resolver.apply_match_context(
            league_code='ligue_1',
            home_team='巴黎圣日耳曼',
            away_team='南特',
            handicap_bucket='1',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_home')
        self.assertEqual(meta['matched_rule_id'], 'strong_home_one_ball_direction')
        self.assertEqual(meta['matched_rule_grade'], 'A')
        self.assertEqual(meta['primary_market'], '1x2')
        self.assertEqual(meta['secondary_markets'], ['top3', 'over_under', 'ah'])
        self.assertFalse(meta['caution'])
        self.assertFalse(meta['avoid'])

    def test_apply_match_context_promotes_ligue_1_strong_home_deep(self):
        resolved = self.resolver.apply_match_context(
            league_code='ligue_1',
            home_team='巴黎圣日耳曼',
            away_team='勒阿弗尔',
            handicap_bucket='1.25',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_home')
        self.assertEqual(meta['matched_rule_id'], 'strong_home_deep_direction')
        self.assertEqual(meta['matched_rule_grade'], 'S')
        self.assertEqual(meta['primary_market'], '1x2')
        self.assertEqual(meta['secondary_markets'], ['over_under', 'ah'])

    def test_apply_match_context_promotes_ligue_1_mid_lower_medium(self):
        resolved = self.resolver.apply_match_context(
            league_code='ligue_1',
            home_team='欧塞尔',
            away_team='图卢兹',
            handicap_bucket='0.5',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'mid_lower_clash')
        self.assertEqual(meta['matched_rule_id'], 'mid_lower_selective_medium')
        self.assertEqual(meta['matched_rule_grade'], 'B-')
        self.assertEqual(meta['primary_market'], '1x2')

    def test_apply_match_context_downgrades_ligue_1_mid_lower_quarter(self):
        resolved = self.resolver.apply_match_context(
            league_code='ligue_1',
            home_team='欧塞尔',
            away_team='图卢兹',
            handicap_bucket='0.25',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'mid_lower_clash')
        self.assertEqual(meta['matched_downgrade_rule_id'], 'mid_lower_flat_or_quarter')
        self.assertTrue(meta['caution'])
        self.assertTrue(meta['avoid'])

    def test_apply_match_context_downgrades_ligue_1_strong_vs_strong(self):
        resolved = self.resolver.apply_match_context(
            league_code='ligue_1',
            home_team='马赛',
            away_team='摩纳哥',
            handicap_bucket='0.5',
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_vs_strong')
        self.assertEqual(meta['matched_downgrade_rule_id'], 'strong_vs_strong_broad_soft')
        self.assertTrue(meta['caution'])
        self.assertFalse(meta['avoid'])

    def test_default_league_falls_back_to_default_contract(self):
        resolved = self.resolver.apply_match_context(
            league_code='friendly',
            home_team='巴西',
            away_team='日本',
            handicap_bucket='0.25',
        )
        meta = resolved['market_specialization']
        self.assertEqual(resolved['policy_id'], 'market-default-v1')
        self.assertEqual(meta['primary_market'], '1x2')
        self.assertEqual(meta['matched_rule_id'], '')
        self.assertFalse(meta['caution'])
        self.assertFalse(meta['avoid'])

    def test_dynamic_percentile_promotes_non_static_team_for_current_season(self):
        resolved = self.resolver.apply_match_context(
            league_code='premier_league',
            home_team='升班马A',
            away_team='富勒姆',
            handicap_bucket='1.25',
            match_date='2026-09-20',
            home_strength={'strength_percentile': 0.88, 'strength_source': 'rating_signal'},
            away_strength={'strength_percentile': 0.42, 'strength_source': 'rating_signal'},
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'strong_home')
        self.assertEqual(meta['dynamic_tier_profile']['season'], '2026-27')
        self.assertEqual(meta['dynamic_tier_profile']['home']['source'], 'dynamic_percentile')
        self.assertFalse(meta['dynamic_tier_profile']['static_fallback_used'])

    def test_dynamic_percentile_can_demote_stale_static_strong_team(self):
        resolved = self.resolver.apply_match_context(
            league_code='premier_league',
            home_team='曼城',
            away_team='富勒姆',
            handicap_bucket='0.5',
            match_date='2026-09-20',
            home_strength={'strength_percentile': 0.61},
            away_strength={'strength_percentile': 0.40},
        )
        meta = resolved['market_specialization']
        self.assertEqual(meta['tier'], 'mid_lower_clash')
        self.assertFalse(meta['dynamic_tier_profile']['home']['is_strong'])

    def test_dynamic_context_combines_as_of_elo_and_points_percentiles(self):
        resolved = self.resolver.apply_match_context(
            league_code='la_liga',
            home_team='赫塔费',
            away_team='奥萨苏纳',
            handicap_bucket='0.75',
            match_date='2026-05-10',
            dynamic_context={
                'home': {'elo_percentile': 0.82, 'points_percentile': 0.78},
                'away': {'elo_percentile': 0.45, 'points_percentile': 0.40},
            },
        )
        profile = resolved['market_specialization']['dynamic_tier_profile']
        self.assertEqual(resolved['market_specialization']['tier'], 'strong_home')
        self.assertEqual(profile['season'], '2025-26')
        self.assertEqual(profile['home']['confidence'], 'high')


if __name__ == '__main__':
    unittest.main()
