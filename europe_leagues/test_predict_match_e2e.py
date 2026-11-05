"""端到端特征测试：固化 EnhancedPredictor.predict_match 主链行为。

目的：predict_match → InferencePipelineService.run() 是约 500 行的预测主链，
本测试在离线模式（force_refresh_odds=False、persist=False）下固化其关键不变量，
为后续巨石拆分/重构提供回归护栏。不断言精确数值（依赖实力派生），
只断言结构与量纲不变量，避免脆弱。
"""

import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from enhanced_prediction_workflow import EnhancedPredictor
from domain.draw_joint_model import version_for_league


class PredictMatchE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.predictor = EnhancedPredictor(base_dir=cls.folder.name)

    def _predict(self, home='AAA', away='BBB', league='premier_league'):
        current_odds = {
            '欧赔': {
                'initial': {'home': 2.2, 'draw': 3.25, 'away': 3.4},
                'final': {'home': 2.1, 'draw': 3.2, 'away': 3.5},
            },
            '亚值': {
                'initial': {'handicap_value': -0.25, 'home_water': 1.94, 'away_water': 1.92},
                'final': {'handicap_value': -0.25, 'home_water': 1.91, 'away_water': 1.95},
            },
            '大小球': {
                'initial': {'line': 2.5, 'over': 1.95, 'under': 1.91},
                'final': {'line': 2.5, 'over': 1.92, 'under': 1.94},
            },
        }
        result = self.predictor.predict_match(
            home_team=home, away_team=away, league_code=league,
            match_date='2026-06-15', current_odds=current_odds, match_id='e2e',
            force_refresh_odds=False, persist=False,
        )
        self.assertTrue(result["prediction_blocked"])
        self.assertFalse(result["publication_gate"]["passed"])
        self.assertEqual(result["final_probabilities"], {})
        # 离线算法结构从内部影子审计验证；此对象绝不用于公开交付。
        return {**result, **result["blocked_shadow_prediction"]}

    def test_returns_normalized_final_probabilities(self):
        r = self._predict()
        fp = r['final_probabilities']
        self.assertAlmostEqual(fp['home_win'] + fp['draw'] + fp['away_win'], 1.0, places=6)
        self.assertTrue(all(0.0 <= v <= 1.0 for v in fp.values()))

    def test_prediction_matches_argmax_probability(self):
        r = self._predict()
        fp = r['final_probabilities']
        label_map = {'home_win': '主胜', 'draw': '平局', 'away_win': '客胜'}
        argmax = label_map[max(fp, key=fp.get)]
        self.assertEqual(r['prediction'], argmax)

    def test_expected_goals_in_sane_range_after_lambda_fix(self):
        # λ 量纲修复后单场总进球应落在合理区间（约 1.5~4.5），而非翻倍虚高。
        r = self._predict()
        eg = r['expected_goals']
        self.assertGreater(eg['total'], 1.5)
        self.assertLess(eg['total'], 4.5)
        self.assertAlmostEqual(eg['home'] + eg['away'], eg['total'], places=4)

    def test_confidence_is_probability(self):
        r = self._predict()
        self.assertGreaterEqual(r['confidence'], 0.0)
        self.assertLessEqual(r['confidence'], 1.0)
        self.assertEqual(r['confidence'], r['decision_confidence'])
        probability_key = {'主胜': 'home_win', '平局': 'draw', '客胜': 'away_win'}[r['prediction']]
        self.assertAlmostEqual(
            r['probability_confidence'],
            r['final_probabilities'][probability_key],
            places=9,
        )

    def test_top_scores_present(self):
        r = self._predict()
        self.assertIn('top_scores', r)
        self.assertTrue(r['top_scores'])

    def test_world_cup_prediction_exposes_stage_context(self):
        r = self._predict(home='法国', away='伊拉克', league='world_cup')
        self.assertIn('world_cup_reference_context', r)
        wc = r['world_cup_reference_context']
        self.assertIn('competition_stage_name', wc)
        self.assertIn('world_cup_stage_bucket', wc)
        self.assertIn(wc.get('world_cup_stage_bucket'), {'group_md1_2', 'group_md3', 'knockout'})
        self.assertEqual(r.get('competition_stage_name'), wc.get('competition_stage_name'))
        self.assertEqual(r.get('world_cup_stage_bucket'), wc.get('world_cup_stage_bucket'))

    def test_ligue1_prediction_surfaces_market_specialization(self):
        config = Path(self.folder.name) / "config"
        config.mkdir(exist_ok=True)
        (config / "market_policy.json").write_bytes(
            (Path(__file__).resolve().parent / "config/market_policy.json").read_bytes())
        predictor = EnhancedPredictor(base_dir=self.folder.name)
        # 此测试验证强主队深盘策略，用固定完整报价，避免依赖旧赛季采集文件。
        current_odds = {
            '欧赔': {
                'initial': {'home': 1.30, 'draw': 5.2, 'away': 9.0},
                'final': {'home': 1.28, 'draw': 5.4, 'away': 9.5},
            },
            '亚值': {
                'initial': {
                    'handicap_value': -1.75, 'home_water': 1.94,
                    'away_water': 1.92, 'format': 'decimal',
                },
                'final': {
                    'handicap_value': -1.75, 'home_water': 1.91,
                    'away_water': 1.95, 'format': 'decimal',
                },
            },
            '大小球': {
                'initial': {'line': 3.0, 'over': 1.95, 'under': 1.91, 'format': 'decimal'},
                'final': {'line': 3.0, 'over': 1.92, 'under': 1.94, 'format': 'decimal'},
            },
        }
        r = predictor.predict_match(
            home_team='巴黎圣日耳曼', away_team='布雷斯特', league_code='ligue_1',
            match_date='2026-05-11', current_odds=current_odds, match_id='ligue1-e2e',
            force_refresh_odds=False, persist=False,
        )
        self.assertEqual(r['market_specialization']['policy_id'], 'ligue-1-market-v1_fullseason')
        meta = r['market_specialization']['market_specialization']
        self.assertEqual(meta['tier'], 'strong_home')
        self.assertEqual(meta['matched_rule_id'], 'strong_home_deep_direction')
        self.assertIn(meta['handicap_bucket'], {'1.25', '1.5+'})
        self.assertTrue(r['prediction_blocked'])
        self.assertEqual(r['market_grade'], 'blocked')
        self.assertEqual(r['recommended_market'], '')
        self.assertEqual(r['recommended_secondary_markets'], [])
        self.assertTrue(r['market_caution'])
        self.assertTrue(r['market_avoid'])

    def test_prediction_exposes_league_strategy_metadata(self):
        predictor = EnhancedPredictor(base_dir=self.folder.name)
        r = predictor.predict_match(
            home_team='国际米兰', away_team='都灵', league_code='serie_a',
            match_date='2026-05-11', current_odds=None, match_id='seriea-strategy-e2e',
            force_refresh_odds=False, persist=False,
        )
        self.assertIn('league_strategy', r)
        self.assertEqual(r['league_strategy']['league_code'], 'serie_a')
        self.assertEqual(r['league_strategy']['status'], 'stable')
        self.assertTrue(r['league_strategy']['score_schema']['enabled'])
        self.assertEqual(r['league_strategy']['score_schema']['state'], 'kept')

    def test_new_pace_version_reports_actual_application(self):
        with tempfile.TemporaryDirectory() as folder:
            predictor = EnhancedPredictor(base_dir=folder)

            def approved_candidate(**kwargs):
                p = dict(zip(('home_win', 'draw', 'away_win'), kwargs['baseline']))
                p['home_win'] -= .001
                p['draw'] += .001
                return p, {
                    'version': version_for_league(kwargs['league']),
                    'selected_model': version_for_league(kwargs['league']),
                    'available': True, 'applied': False, 'joint_applied': False,
                    'allow_flip': False, 'draw_probability': p['draw'],
                }

            with patch('domain.draw_market_model.DrawMarketModel.candidate',
                       side_effect=approved_candidate) as model:
                original = self.predictor
                try:
                    self.predictor = predictor
                    for league in ('bundesliga', 'ligue_1'):
                        with self.subTest(league=league):
                            result = self._predict(league=league)
                            diag = result['realtime']['context_applied']['draw_market_model']
                            self.assertTrue(diag['applied'])
                            self.assertTrue(diag['joint_applied'])
                            self.assertEqual(diag['selected_model'], version_for_league(league))
                    self.assertEqual(model.call_count, 2)
                finally:
                    self.predictor = original


if __name__ == '__main__':
    unittest.main()
