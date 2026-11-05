import unittest
from unittest.mock import patch

from scripts.build_league_daily_html import (
    _reference_block,
    _sot_scores,
    enrich_with_sot,
    render_card,
    render_html,
)


def _fake_prediction() -> dict:
    return {
        "home_team": "塞维利亚",
        "away_team": "巴列卡诺",
        "match_date": "2026-08-16",
        "match_time": "03:30",
        "prediction": "客胜",
        "confidence": 0.36,
        "all_probabilities": {"主胜": 0.30, "平局": 0.34, "客胜": 0.36},
        "expected_goals": {"home": 0.9, "away": 1.2, "total": 2.1},
        "over_under": {"available": False, "reason": "missing_real_market_line"},
        "total_goals": {
            "buckets": {"1": 0.33, "2": 0.26, "0": 0.17},
            "top_totals": [{"total": "1", "prob": 0.33}],
        },
        "top_scores": [["0-1", 0.12], ["1-1", 0.11], ["0-0", 0.10]],
        "tri_axis_consistency": {"available": False, "market_drift": {}},
        "upset_potential": {"index": 68, "level": "中", "factors": ["盘口过浅"]},
        "market_snapshot": {},
    }


class BuildLeagueDailyHtmlTest(unittest.TestCase):
    def setUp(self):
        # 本类验证排版；真实交付阻断另有不打桩的边界用例。
        delivery = patch("domain.publication.delivery_prediction",
                         side_effect=lambda value, **_kw: {**value, "prediction_blocked": False})
        self.delivery = delivery.start()
        self.addCleanup(delivery.stop)

    def test_render_html_uses_league_name_and_excludes_world_cup_bits(self):
        card = render_card("la_liga", _fake_prediction(), "03:30", None)
        html = render_html("la_liga", "2026-08-16", [card])
        self.assertIn("<title>西甲联赛 2026-08-16 预测</title>", html)
        self.assertIn("西甲联赛 · 预测比分", html)
        # 世界杯专属内容不应出现
        self.assertNotIn("淘汰赛", html)
        self.assertNotIn("小组赛", html)
        self.assertNotIn("FIFA", html)

    def test_card_has_three_score_chips_and_reference_block(self):
        card = render_card("la_liga", _fake_prediction(), "03:30", None)
        self.assertEqual(card.count('class="chip"'), 3)
        self.assertIn("参考预测分析", card)
        self.assertIn("塞维利亚", card)
        self.assertIn("巴列卡诺", card)

    def test_reference_block_uses_league_form_not_group_stage(self):
        block = _reference_block("la_liga", _fake_prediction())
        self.assertIn("近期战绩", block)
        self.assertNotIn("小组赛", block)
        self.assertIn("预期进球", block)

    def test_completed_match_renders_result_banner(self):
        card = render_card("la_liga", _fake_prediction(), "03:30", "0-1")
        self.assertIn("result-banner", card)
        self.assertIn("终场 0-1", card)

    def test_scores_come_from_model_top_scores_order(self):
        # 统一口径：主 chip 直接用模型 top_scores（概率序），与「最可能比分」文本一致；
        # 盘口方向投影 predicted_scores 降级为单独的「盘口倾向比分」行。
        d = _fake_prediction()
        d["predicted_scores"] = ["1-1", "0-1", "0-0"]
        d["top_scores"] = [["0-1", 0.44], ["1-1", 0.30], ["0-0", 0.26]]
        scores = _sot_scores(d)
        # chip 顺序 = 模型概率序（0-1 44% 居首），而非盘口投影序
        self.assertEqual([sc for sc, _ in scores], ["0-1", "1-1", "0-0"])
        self.assertAlmostEqual(dict(scores)["0-1"], 0.44)
        card = render_card("la_liga", d, "03:30", None)
        self.assertIn("<b>0-1</b><i>44.0%</i>", card)
        self.assertIn("<b>1-1</b><i>30.0%</i>", card)
        # 盘口投影与模型主比分不一致 → 出现「盘口倾向比分」行，保留盘口信号
        self.assertIn("盘口倾向比分", card)
        self.assertIn("1-1 / 0-1 / 0-0", card)

    def test_market_lean_row_hidden_when_aligned(self):
        # 盘口投影与模型主比分完全一致时，不重复展示「盘口倾向比分」行。
        d = _fake_prediction()
        d["predicted_scores"] = ["0-1", "1-1", "0-0"]
        d["top_scores"] = [["0-1", 0.44], ["1-1", 0.30], ["0-0", 0.26]]
        card = render_card("la_liga", d, "03:30", None)
        self.assertNotIn("盘口倾向比分", card)

    def test_sot_scores_use_top_scores_order(self):
        d = _fake_prediction()
        d.pop("predicted_scores", None)
        scores = _sot_scores(d)
        self.assertEqual([sc for sc, _ in scores], ["0-1", "1-1", "0-0"])

    def test_enrich_with_sot_noop_when_archive_missing(self):
        # 无归档命中时不应改写 data（安全回退）。
        d = _fake_prediction()
        before = dict(d)
        out = enrich_with_sot(d, "la_liga", "1999-01-01")
        self.assertEqual(out.get("top_scores"), before.get("top_scores"))

    def test_result_banner_score_hit_uses_league_sot_order(self):
        # 回归：banner 的「比分命中」须用联赛页自己的 _sot_scores（与主 chip 同口径），
        # 而非共享 import 的世界杯 _model_scores，避免跨模块函数绑定导致的顺序错位。
        # 构造盘口投影序与模型概率序不同的场景，真实比分取模型 Top3 内的非首位比分。
        d = _fake_prediction()
        d["predicted_scores"] = ["1-2", "2-2", "1-1"]  # 盘口投影序（世界杯 _model_scores 会受其影响）
        d["top_scores"] = [["2-2", 0.36], ["1-1", 0.33], ["1-2", 0.30]]  # 模型概率序 = 主 chip
        d["prediction"] = "客胜"
        # 真实 2-2（平局）：方向✗，但比分在模型 Top3 内 → 比分✓
        card = render_card("premier_league", d, "23:30", "2-2")
        self.assertIn("result-banner", card)
        self.assertRegex(card, r'方向✗')  # 方向未命中（预测客胜，实际平局）
        # 关键断言：比分判定为命中（r-hit），不因顺序错位而误判为 r-miss
        self.assertRegex(card, r'比分✓')
        self.assertNotRegex(card, r'比分✗')


if __name__ == "__main__":
    unittest.main()
