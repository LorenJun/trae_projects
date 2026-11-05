import unittest

from scripts.build_accuracy_dashboard import collect_dashboard_data, render_html


class BuildAccuracyDashboardTest(unittest.TestCase):
    def test_render_html_includes_expanded_market_filters_and_labels(self):
        sample = {
            'generated_at': '2026-07-31 12:00:00',
            'days': 30,
            'overall': {
                'total': 1,
                'correct': 1,
                'win_accuracy': 100.0,
                'score_accuracy': 100.0,
                'correct_score': 1,
                'total_score': 1,
                'ou_accuracy': 100.0,
                'total_ou': 1,
                'correct_ou': 1,
            },
            'groups': {
                'five': {'total': 1, 'correct': 1, 'win_accuracy': 100.0, 'correct_score': 1, 'total_score': 1, 'score_accuracy': 100.0, 'correct_ou': 1, 'total_ou': 1, 'ou_accuracy': 100.0},
                'others': {'total': 0, 'correct': 0, 'win_accuracy': 0.0, 'correct_score': 0, 'total_score': 0, 'score_accuracy': 0.0, 'correct_ou': 0, 'total_ou': 0, 'ou_accuracy': 0.0},
            },
            'by_league': [
                {'code': 'serie_a', 'group': 'five', 'name': '意甲', 'short': '意甲', 'order': 2, 'total': 1, 'correct': 1, 'win_accuracy': 100.0, 'score_accuracy': 100.0, 'ou_accuracy': 100.0, 'total_ou': 1}
            ],
            'matches': [
                {
                    'match_id': 'm1',
                    'league': 'serie_a',
                    'group': 'five',
                    'league_short': '意甲',
                    'league_name': '意甲联赛',
                    'league_order': 2,
                    'date': '2026-05-11',
                    'time': '03:00',
                    'home': '国际米兰',
                    'away': '维罗纳',
                    'predicted_winner': 'home',
                    'predicted_winner_label': '国际米兰 胜',
                    'actual_winner': 'home',
                    'actual_winner_label': '国际米兰 胜',
                    'win_hit': True,
                    'predicted_scores': ['2-0', '1-0', '3-0'],
                    'actual_score': '2-0',
                    'score_hit': True,
                    'has_score': True,
                    'ou_pred_label': '大2.5',
                    'ou_actual_label': '2球·小',
                    'ou_status': 'miss',
                    'market_grade': 'S',
                    'market_style': 'strong-home-deep-direction',
                    'recommended_market': 'ah',
                    'recommended_secondary_markets': ['1x2', 'top3'],
                    'market_caution': False,
                    'market_avoid': False,
                    'market_note': '强队客场深盘，优先 AH。',
                }
            ],
            'schedule': [],
            'market_effects': {
                'all': {'matches': 1, 'win_accuracy': 100.0, 'score_accuracy': 100.0, 'ou_accuracy': 0.0, 'win_delta': 0.0, 'score_delta': 0.0, 'ou_delta': 0.0},
                'grade_s': {'matches': 1, 'win_accuracy': 100.0, 'score_accuracy': 100.0, 'ou_accuracy': 0.0, 'win_delta': 0.0, 'score_delta': 0.0, 'ou_delta': 0.0},
                'grade_a': {'matches': 0, 'win_accuracy': 0.0, 'score_accuracy': 0.0, 'ou_accuracy': 0.0, 'win_delta': -100.0, 'score_delta': -100.0, 'ou_delta': 0.0},
                'ah_primary': {'matches': 1, 'win_accuracy': 100.0, 'score_accuracy': 100.0, 'ou_accuracy': 0.0, 'win_delta': 0.0, 'score_delta': 0.0, 'ou_delta': 0.0},
                'one_x_two_primary': {'matches': 0, 'win_accuracy': 0.0, 'score_accuracy': 0.0, 'ou_accuracy': 0.0, 'win_delta': -100.0, 'score_delta': -100.0, 'ou_delta': 0.0},
                'top3_secondary': {'matches': 1, 'win_accuracy': 100.0, 'score_accuracy': 100.0, 'ou_accuracy': 0.0, 'win_delta': 0.0, 'score_delta': 0.0, 'ou_delta': 0.0},
                'style_strong_home': {'matches': 1, 'win_accuracy': 100.0, 'score_accuracy': 100.0, 'ou_accuracy': 0.0, 'win_delta': 0.0, 'score_delta': 0.0, 'ou_delta': 0.0},
                'style_deep_direction': {'matches': 0, 'win_accuracy': 0.0, 'score_accuracy': 0.0, 'ou_accuracy': 0.0, 'win_delta': -100.0, 'score_delta': -100.0, 'ou_delta': 0.0},
                'caution_tagged': {'matches': 0, 'win_accuracy': 0.0, 'score_accuracy': 0.0, 'ou_accuracy': 0.0, 'win_delta': -100.0, 'score_delta': -100.0, 'ou_delta': 0.0},
                'avoid_tagged': {'matches': 0, 'win_accuracy': 0.0, 'score_accuracy': 0.0, 'ou_accuracy': 0.0, 'win_delta': -100.0, 'score_delta': -100.0, 'ou_delta': 0.0},
            },
        }
        html = render_html(sample)
        self.assertIn('id="marketFilters"', html)
        self.assertIn("grade:S", html)
        self.assertIn("grade:A", html)
        self.assertIn("market:ah", html)
        self.assertIn("market:1x2", html)
        self.assertIn("market:top3", html)
        self.assertIn("style:strong-home", html)
        self.assertIn("style:deep-direction", html)
        self.assertIn("state:caution", html)
        self.assertIn("state:avoid", html)
        self.assertIn("market-chip primary", html)
        self.assertIn("market-note", html)
        self.assertIn('"market_style": "strong-home-deep-direction"', html)
        self.assertIn('id="marketEffects"', html)
        self.assertIn('S级样本', html)
        self.assertIn('A级/A-', html)
        self.assertIn('主推亚盘', html)
        self.assertIn('主推胜平负', html)
        self.assertIn('次选Top3', html)
        self.assertIn('强主深盘风格', html)
        self.assertIn('深盘方向风格', html)
        self.assertIn('谨慎标签', html)
        self.assertIn('回避标签', html)
        self.assertIn('较全样本', html)
        self.assertIn('${winDelta}pt', html)
        # 世界杯已从仪表盘移除：不应出现任何世界杯分组/过滤/图标残留。
        self.assertNotIn('世界杯', html)
        self.assertNotIn("world_cup", html)
        self.assertNotIn('🌍', html)
        # 逐场明细/赛程按联赛层级分区展示。
        self.assertIn('groupByLeague', html)
        self.assertIn('league-band', html)
        # 三个候选比分应完整注入前端数据。
        self.assertIn('"3-0"', html)

    def test_collect_dashboard_data_computes_expanded_market_effect_slices_and_deltas(self):
        class DummyRM:
            def calculate_accuracy(self, days=30, league=None):
                if league:
                    return {
                        'total_predictions': 1,
                        'correct_predictions': 1,
                        'win_accuracy': 100.0,
                        'score_accuracy': 100.0,
                        'ou_accuracy': 0.0,
                        'total_ou_predictions': 0,
                    }
                return {
                    'total_predictions': 3,
                    'correct_predictions': 2,
                    'win_accuracy': 66.67,
                    'score_accuracy': 66.67,
                    'correct_score_predictions': 2,
                    'total_score_predictions': 3,
                    'ou_accuracy': 50.0,
                    'total_ou_predictions': 2,
                    'correct_ou_predictions': 1,
                }

            def _build_unified_prediction_samples(self, days=30):
                return {
                    'm1': {
                        'match_id': 'm1', 'league': 'serie_a', 'match_date': '2026-05-11', 'match_time': '03:00',
                        'home_team': '国际米兰', 'away_team': '维罗纳', 'predicted_winner': 'home', 'actual_winner': 'home',
                        'predicted_scores': ['2-0'], 'actual_score': '2-0', 'predicted_ou': {'side': '大', 'line': 2.5},
                        'market_grade': 'S', 'market_style': 'strong-home-deep-direction', 'recommended_market': 'ah', 'recommended_secondary_markets': ['1x2', 'top3'],
                        'market_caution': False, 'market_avoid': False, 'market_note': '强队客场深盘，优先 AH。',
                    },
                    'm2': {
                        'match_id': 'm2', 'league': 'serie_a', 'match_date': '2026-05-12', 'match_time': '03:00',
                        'home_team': '罗马', 'away_team': '佛罗伦萨', 'predicted_winner': 'home', 'actual_winner': 'home',
                        'predicted_scores': ['1-0'], 'actual_score': '1-0', 'predicted_ou': {'side': '小', 'line': 2.5},
                        'market_grade': 'A', 'market_style': 'selective-high-total-tilt', 'recommended_market': '1x2', 'recommended_secondary_markets': ['top3'],
                        'market_caution': True, 'market_avoid': False, 'market_note': '强主-1 更适合方向+比分覆盖。',
                    },
                    'm3': {
                        'match_id': 'm3', 'league': 'serie_a', 'match_date': '2026-05-13', 'match_time': '03:00',
                        'home_team': '莱切', 'away_team': '热那亚', 'predicted_winner': 'home', 'actual_winner': 'away',
                        'predicted_scores': ['1-0'], 'actual_score': '0-1', 'predicted_ou': {'side': '小', 'line': 2.5},
                        'market_grade': 'D', 'market_style': 'deep-direction-selective-ou', 'recommended_market': 'ah', 'recommended_secondary_markets': ['1x2'],
                        'market_caution': True, 'market_avoid': True, 'market_note': '建议回避。',
                    },
                }

            def _iter_teams_rows(self):
                return []

            def calculate_asian_handicap_report(self, days=30):
                return {'overall': {}, 'by_league': {}, 'by_line_bucket': {}}

        data = collect_dashboard_data(DummyRM(), days=30)
        self.assertEqual(data['market_effects']['all']['matches'], 3)
        self.assertEqual(data['market_effects']['grade_s']['matches'], 1)
        self.assertEqual(data['market_effects']['grade_a']['matches'], 1)
        self.assertEqual(data['market_effects']['ah_primary']['matches'], 2)
        self.assertEqual(data['market_effects']['one_x_two_primary']['matches'], 1)
        self.assertEqual(data['market_effects']['top3_secondary']['matches'], 2)
        self.assertEqual(data['market_effects']['style_strong_home']['matches'], 1)
        self.assertEqual(data['market_effects']['style_deep_direction']['matches'], 1)
        self.assertEqual(data['market_effects']['caution_tagged']['matches'], 2)
        self.assertEqual(data['market_effects']['avoid_tagged']['matches'], 1)
        self.assertGreater(data['market_effects']['grade_s']['win_delta'], 0)
        self.assertGreater(data['market_effects']['grade_a']['win_delta'], 0)
        self.assertLess(data['market_effects']['avoid_tagged']['win_delta'], 0)

    def test_display_scores_fills_up_to_three_from_top_scores(self):
        from scripts.build_accuracy_dashboard import _display_scores

        # predicted_scores 只有 2 个，用 top_scores 补足到 3 个且去重。
        out = _display_scores(['1-0', '2-1'], [['1-0', 0.15], ['2-1', 0.05], ['2-0', 0.06]], limit=3)
        self.assertEqual(out, ['1-0', '2-1', '2-0'])
        # predicted_scores 已达上限则原样返回，不再取 top_scores。
        self.assertEqual(_display_scores(['1-0', '2-1', '3-0'], [['0-0', 0.1]], limit=3), ['1-0', '2-1', '3-0'])
        # 两个来源都为空时返回空列表。
        self.assertEqual(_display_scores([], [], limit=3), [])

    def test_collect_dashboard_data_excludes_world_cup(self):
        class DummyRM:
            def calculate_accuracy(self, days=30, league=None):
                if league == 'world_cup':
                    return {'total_predictions': 5, 'correct_predictions': 3, 'win_accuracy': 60.0}
                if league:
                    return {'total_predictions': 1, 'correct_predictions': 1, 'win_accuracy': 100.0,
                            'score_accuracy': 100.0, 'ou_accuracy': 0.0, 'total_ou_predictions': 0}
                return {'total_predictions': 1, 'correct_predictions': 1, 'win_accuracy': 100.0,
                        'score_accuracy': 100.0, 'correct_score_predictions': 1, 'total_score_predictions': 1,
                        'ou_accuracy': 0.0, 'total_ou_predictions': 0, 'correct_ou_predictions': 0}

            def _build_unified_prediction_samples(self, days=30):
                return {
                    'wc1': {
                        'match_id': 'wc1', 'league': 'world_cup', 'match_date': '2026-06-15', 'match_time': '03:00',
                        'home_team': '德国', 'away_team': '巴西', 'predicted_winner': 'home', 'actual_winner': 'home',
                        'predicted_scores': ['2-1'], 'actual_score': '2-1',
                    },
                    'sa1': {
                        'match_id': 'sa1', 'league': 'serie_a', 'match_date': '2026-05-11', 'match_time': '03:00',
                        'home_team': '国际米兰', 'away_team': '维罗纳', 'predicted_winner': 'home', 'actual_winner': 'home',
                        'predicted_scores': ['2-0'], 'actual_score': '2-0',
                        'top_scores': [['2-0', 0.2], ['1-0', 0.15], ['3-0', 0.05]],
                    },
                }

            def _iter_teams_rows(self):
                return [
                    {'league': 'world_cup', 'score_text': '-', 'note': '预测:主胜 比分:2-1', 'match_date': '2026-06-20',
                     'match_time': '03:00', 'home_team': '法国', 'away_team': '英格兰'},
                    {'league': 'la_liga', 'score_text': '-', 'note': '预测:主胜 比分:1-0/2-1/2-0', 'match_date': '2026-08-16',
                     'match_time': '23:00', 'home_team': '皇马', 'away_team': '巴萨'},
                ]

            def calculate_asian_handicap_report(self, days=30):
                return {'overall': {}, 'by_league': {}, 'by_line_bucket': {}}

        data = collect_dashboard_data(DummyRM(), days=3650)
        # groups 只保留 five / others 两组，无 world_cup。
        self.assertEqual(set(data['groups'].keys()), {'five', 'others'})
        # 逐场明细与赛程都不含世界杯赛事。
        self.assertTrue(all(m['league'] != 'world_cup' for m in data['matches']))
        self.assertTrue(all(s['league'] != 'world_cup' for s in data['schedule']))
        # 历史场次比分补足到 3 个（predicted_scores 只有 1 个，用 top_scores 补足）。
        sa = next(m for m in data['matches'] if m['match_id'] == 'sa1')
        self.assertEqual(sa['predicted_scores'], ['2-0', '1-0', '3-0'])
        # 赛程比分保留 3 个。
        ll = next(s for s in data['schedule'] if s['home'] == '皇马')
        self.assertEqual(ll['predicted_scores'], ['1-0', '2-1', '2-0'])


if __name__ == '__main__':
    unittest.main()
