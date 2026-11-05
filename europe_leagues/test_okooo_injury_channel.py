"""okooo 阵容「预计伤停」逐球员通道：名字归一/匹配、位置感知折减、身价兜底、零回归。"""

import copy
import unittest

from domain.team_strength import TeamStrengthService


class OkoooInjuryChannelTests(unittest.TestCase):
    def setUp(self):
        self.svc = TeamStrengthService()

    # ── 名字归一 & 匹配 ─────────────────────────────────────────────
    def test_name_variants_latin_surname_comma(self):
        vs = TeamStrengthService._name_variants('Arrizabalaga Revuelta, Kepa')
        # 「姓, 名」应同时产出两序紧凑形态，供跨库匹配。
        self.assertIn('kepaarrizabalagarevuelta', vs)
        self.assertIn('arrizabalagarevueltakepa', vs)

    def test_match_cjk_substring(self):
        roster = [{'name': '克里斯蒂安·普利西奇', 'position': '前锋'}]
        rv = [(p, set(TeamStrengthService._name_variants(p['name']))) for p in roster]
        self.assertIsNotNone(self.svc._match_roster_player('普利西奇', rv))
        self.assertIsNone(self.svc._match_roster_player('无关的人', rv))

    def test_match_traditional_vs_simplified(self):
        # roster 繁体「萊奧」应能被 okooo 简体「莱奥」命中（opencc 缺失时降级不报错）。
        roster = [{'name': '萊奧', 'position': '前锋'}]
        rv = [(p, set(TeamStrengthService._name_variants(p['name']))) for p in roster]
        m = self.svc._match_roster_player('莱奥', rv)
        if TeamStrengthService._to_simplified('萊奧') == '莱奥':
            self.assertIsNotNone(m)  # 有 opencc：应命中

    # ── 折减主路径 ─────────────────────────────────────────────────
    def _team(self):
        return {'players': [
            {'name': '甲前锋', 'position': '前锋', 'stats': {'minutes': 1800}},
            {'name': '乙前锋', 'position': '前锋', 'stats': {'minutes': 200}},
            {'name': '丙后卫', 'position': '后卫', 'stats': {'minutes': 1800}},
            {'name': '丁门将', 'position': '门将', 'stats': {'minutes': 1800}},
        ]}

    def _base(self):
        return {'team': 'X', 'strength': 70, 'attack': 1.2, 'defense': 1.1,
                'injured_count': 0, 'suspended_count': 0}

    def test_okooo_matched_attacker_reduces_attack(self):
        inj = [{'name': '甲前锋', 'value_wan': 8000, 'status': 'injured'}]
        res = self.svc._apply_injury_adjustment(
            self._base(), 'serie_a', self._team(),
            reference_date='2026-09-08', okooo_injuries=inj,
        )
        imp = res['injury_impact']
        self.assertTrue(imp['applied'])
        self.assertEqual(imp['source'], 'okooo_lineup')
        self.assertLess(res['attack'], 1.2)          # 进攻位缺阵压 attack
        self.assertAlmostEqual(res['defense'], 1.1)  # 防守位无缺阵，defense 不动

    def test_okooo_matched_defender_raises_defense(self):
        inj = [{'name': '丙后卫', 'value_wan': 5000, 'status': 'suspended'}]
        res = self.svc._apply_injury_adjustment(
            self._base(), 'serie_a', self._team(),
            reference_date='2026-09-08', okooo_injuries=inj,
        )
        self.assertGreater(res['defense'], 1.1)      # 防守位缺阵抬 defense
        self.assertAlmostEqual(res['attack'], 1.2)

    def test_okooo_doubtful_not_counted(self):
        inj = [{'name': '甲前锋', 'value_wan': 8000, 'status': 'doubtful'}]
        res = self.svc._apply_injury_adjustment(
            self._base(), 'serie_a', self._team(),
            reference_date='2026-09-08', okooo_injuries=inj,
        )
        # 疑似出场不计整场缺阵 → 无匹配无未匹配 → 走 roster 兜底(无伤停) → 零回归。
        self.assertNotEqual(res.get('injury_impact', {}).get('source'), 'okooo_lineup')
        self.assertAlmostEqual(res['attack'], 1.2)

    def test_okooo_unmatched_value_fallback(self):
        inj = [{'name': '不在名单的大牌', 'value_wan': 9000, 'status': 'injured'}]
        res = self.svc._apply_injury_adjustment(
            self._base(), 'serie_a', self._team(),
            reference_date='2026-09-08', okooo_injuries=inj,
            okooo_squad_value_wan=45000,
        )
        imp = res['injury_impact']
        self.assertTrue(imp['applied'])
        self.assertEqual(imp['unmatched_count'], 1)
        self.assertAlmostEqual(imp['unmatched_value_share'], 0.2, places=3)
        self.assertLess(res['attack'], 1.2)          # 身价兜底对攻/防对称折减
        self.assertGreater(res['defense'], 1.1)

    def test_no_okooo_no_fresh_roster_is_zero_regression(self):
        res = self.svc._apply_injury_adjustment(
            self._base(), 'serie_a', self._team(),
            reference_date='2026-09-08', okooo_injuries=None,
        )
        self.assertIsNone(res.get('injury_impact'))  # roster 无伤停标记 → 完全零回归
        self.assertAlmostEqual(res['attack'], 1.2)
        self.assertAlmostEqual(res['defense'], 1.1)


if __name__ == '__main__':
    unittest.main()
