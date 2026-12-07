#!/usr/bin/env python3
"""
测试飞书卡片消息
演示精美的预测结果卡片效果
"""

import json
from feishu_enhanced_cards import FeishuEnhancedCardBuilder, FeishuEnhancedSender

# 测试数据 - 2026-05-13 西甲三场比赛
test_matches = [
    {
        'match_id': '1302903',
        'home_team': '塞尔塔',
        'away_team': '莱万特',
        'prediction': '主胜',
        'market_grade': 'S',
        'recommended_market': 'ah',
        'recommended_secondary_markets': ['1x2', 'top3'],
        'market_caution': False,
        'market_avoid': False,
        'market_note': '强队客场深盘，优先 AH，可兼做 1x2 / Top3。',
        'confidence': 0.3825,
        'all_probabilities': {'主胜': 0.3825, '平局': 0.3371, '客胜': 0.2804},
        'expected_goals': {'home': 1.50, 'away': 0.86, 'total': 2.36},
        'top_scores': [['1-0', 0.148], ['2-0', 0.111], ['2-1', 0.091]],
        'over_under': {'line': 2.75, 'under': 0.6063, 'over': 0.3937},
        'upset_potential': {'level': '低', 'index': 26.0, 'factors': ['历史同向反打(6次)', '相似赔率反向结果偏多(80%)']},
        'market_snapshot': {
            '欧赔': {'final': {'home': 1.80, 'draw': 3.71, 'away': 4.11}},
            '亚值': {'final': {'handicap_text': '半球', 'home_water': 2.01, 'away_water': 2.09}}
        }
    },
    {
        'match_id': '1302902',
        'home_team': '皇家贝蒂斯',
        'away_team': '埃尔切',
        'prediction': '主胜',
        'market_grade': 'A',
        'recommended_market': '1x2',
        'recommended_secondary_markets': ['top2', 'top3'],
        'market_caution': True,
        'market_avoid': False,
        'market_note': '强队主场 -1 偏方向+比分覆盖，不主打 AH。',
        'confidence': 0.3899,
        'all_probabilities': {'主胜': 0.3899, '平局': 0.3504, '客胜': 0.2597},
        'expected_goals': {'home': 1.72, 'away': 0.85, 'total': 2.56},
        'top_scores': [['1-0', 0.139], ['2-0', 0.119], ['2-1', 0.096]],
        'over_under': {'line': 3.0, 'under': 0.6866, 'over': 0.3134},
        'upset_potential': {'level': '低', 'index': 26.0, 'factors': ['历史同向反打(6次)', '相似赔率反向结果偏多(80%)']},
        'market_snapshot': {
            '欧赔': {'final': {'home': 1.59, 'draw': 4.18, 'away': 5.12}},
            '亚值': {'final': {'handicap_text': '一球', 'home_water': 2.02, 'away_water': 1.90}}
        }
    },
    {
        'match_id': '1302907',
        'home_team': '奥萨苏纳',
        'away_team': '马德里竞技',
        'prediction': '主胜',
        'market_grade': 'D',
        'recommended_market': 'ah',
        'recommended_secondary_markets': ['1x2'],
        'market_caution': True,
        'market_avoid': True,
        'market_note': '中下游平手/平半默认回避主方向。',
        'confidence': 0.3571,
        'all_probabilities': {'主胜': 0.3571, '平局': 0.3504, '客胜': 0.2924},
        'expected_goals': {'home': 1.19, 'away': 1.06, 'total': 2.25},
        'top_scores': [['1-1', 0.126], ['1-0', 0.132], ['0-1', 0.116]],
        'over_under': {'line': 2.5, 'under': 0.6027, 'over': 0.3973},
        'upset_potential': {'level': '低', 'index': 26.0, 'factors': ['历史同向反打(6次)', '相似赔率反向结果偏多(80%)']},
        'market_snapshot': {
            '欧赔': {'final': {'home': 2.52, 'draw': 3.43, 'away': 2.63}},
            '亚值': {'final': {'handicap_text': '平手', 'home_water': 1.92, 'away_water': 2.01}}
        }
    }
]

def main():
    """主函数"""
    print("=" * 60)
    print("🏆 飞书精美预测卡片生成器")
    print("=" * 60)
    
    # 生成卡片
    print("\n📋 正在生成预测卡片...")
    card = FeishuEnhancedCardBuilder.build_enhanced_prediction_card(
        match_date='2026-05-13',
        league_name='西甲',
        matches=test_matches
    )
    
    # 保存到文件
    output_file = '/tmp/feishu_prediction_card.json'
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(card, f, ensure_ascii=False, indent=2)
    
    print(f"✅ 卡片已保存到: {output_file}")
    
    # 打印卡片结构概览
    print("\n📊 卡片结构概览:")
    print(f"  - 标题: {card['header']['title']['content']}")
    print(f"  - 副标题: {card['header']['subtitle']['content']}")
    print(f"  - 元素数量: {len(card['elements'])}")
    print(f"  - 宽屏模式: {card['config']['wide_screen_mode']}")
    
    # 统计信息
    print("\n📈 预测统计:")
    print(f"  - 比赛数量: {len(test_matches)}")
    print(f"  - 主胜预测: {sum(1 for m in test_matches if m['prediction'] == '主胜')} 场")
    print(f"  - 平局预测: {sum(1 for m in test_matches if m['prediction'] == '平局')} 场")
    print(f"  - 客胜预测: {sum(1 for m in test_matches if m['prediction'] == '客胜')} 场")
    
    avg_confidence = sum(m['confidence'] for m in test_matches) / len(test_matches) * 100
    print(f"  - 平均信心度: {avg_confidence:.1f}%")
    
    # 打印JSON预览
    print("\n📝 卡片JSON预览 (前2000字符):")
    card_json = json.dumps(card, ensure_ascii=False, indent=2)
    print(card_json[:2000])
    print("\n... (truncated)")
    
    # 尝试发送（如果有webhook）
    import os
    webhook = os.environ.get('FEISHU_WEBHOOK_URL')
    if webhook:
        print(f"\n📤 检测到Webhook，正在发送...")
        sender = FeishuEnhancedSender(webhook)
        success = sender.send_card(card)
        if success:
            print("✅ 卡片发送成功！")
        else:
            print("❌ 卡片发送失败")
    else:
        print("\n⚠️ 未设置FEISHU_WEBHOOK_URL环境变量")
        print("💡 如需发送卡片，请设置环境变量:")
        print("   export FEISHU_WEBHOOK_URL='https://open.feishu.cn/open-apis/bot/v2/hook/...'")
    
    print("\n" + "=" * 60)
    print("✨ 卡片特性:")
    print("  ✅ 使用note卡片高亮预测结果")
    print("  ✅ emoji图标增强可读性")
    print("  ✅ 进度条样式显示概率分布")
    print("  ✅ 双列布局展示关键数据")
    print("  ✅ 颜色编码区分不同结果")
    print("  ✅ 支持宽屏模式")
    print("  ✅ 头部统计概览")
    print("  ✅ 风险提示高亮")
    print("=" * 60)

def test_enhanced_prediction_card_renders_market_guidance():
    from feishu_prediction_layout import detailed_match_elements

    card = FeishuEnhancedCardBuilder.build_enhanced_prediction_card(
        match_date='2026-05-13',
        league_name='西甲',
        matches=test_matches,
    )
    card_json = json.dumps(card, ensure_ascii=False)
    assert '中下游平手/平半默认回避主方向。' in card_json
    assert '盘口初 → 即' not in card_json
    card_json = json.dumps([
        detailed_match_elements(match, idx, len(test_matches), FeishuEnhancedCardBuilder)
        for idx, match in enumerate(test_matches, 1)
    ], ensure_ascii=False)
    assert '🧭 市场建议' in card_json
    assert 'S级 · 主推 亚盘 · 次选 胜平负/Top3比分' in card_json
    assert 'A级 · 主推 胜平负 · 次选 Top2比分/Top3比分 · 谨慎' in card_json
    assert 'D级 · 主推 亚盘 · 次选 胜平负 · 建议回避' in card_json
    assert '中下游平手/平半默认回避主方向。' in card_json

if __name__ == '__main__':
    main()


import unittest


class MarketTierDisplayTest(unittest.TestCase):
    def test_tier_line_shows_single_pick_gate(self):
        from unittest import mock
        import feishu_prediction_layout as layout
        with mock.patch("domain.market_review.classify_market_tier", return_value={
                "available": True, "tier": "A", "label": "稳胆", "strategy": "跟热门单选",
                "favorite_prob": .7, "abs_handicap": 1.0, "single_pick": True}):
            text = layout.market_tier_text({})
            self.assertIn("盘口层 A稳胆", text)
            self.assertIn("出手：单选热门", text)
        with mock.patch("domain.market_review.classify_market_tier", return_value={
                "available": True, "tier": "B", "favorite_prob": .5, "single_pick": False}):
            self.assertIn("出手：观望", layout.market_tier_text({}))
        with mock.patch("domain.market_review.classify_market_tier", return_value={"available": False}):
            self.assertEqual(layout.market_tier_text({}), "")

    def test_single_pick_gate_threshold(self):
        from domain.market_review import classify_market_tier
        def review(home, line):
            rest = (1 - home) / 2
            return {"available": True, "euro": {"implied_final": {"home": home, "draw": rest, "away": rest}},
                    "asian": {"final": {"handicap_value": line}}}
        self.assertTrue(classify_market_tier(review(.55, -.5))["single_pick"])
        self.assertFalse(classify_market_tier(review(.53, -.5))["single_pick"])
        self.assertTrue(classify_market_tier(review(.50, -1.0))["single_pick"])

    def test_data_confidence_follows_market_movement(self):
        from domain.market_review import classify_market_tier
        def review(home, delta, line_initial):
            rest = (1 - home) / 2
            return {"available": True, "euro": {"implied_final": {"home": home, "draw": rest, "away": rest},
                                                "implied_delta": {"home": delta, "draw": 0, "away": -delta}},
                    "asian": {"initial": {"handicap_value": line_initial}, "final": {"handicap_value": -.75}}}
        steady = classify_market_tier(review(.56, -.01, -.75))
        chased = classify_market_tier(review(.60, .01, -.5))
        self.assertAlmostEqual(steady["data_confidence"], .56 + .0347 + .0242 + .0187, places=4)
        self.assertTrue(steady["strong_single"])
        self.assertLess(chased["data_confidence"], .62)
        self.assertFalse(chased["strong_single"])

    def test_walk_forward_coefficients_exclude_same_day(self):
        from domain.favorite_confidence_learner import fit_coefficients, PRIOR_STATS
        rows = [{"match_date": "2026-10-01", "residual": .4, "euro": "up", "line": "flat"},
                {"match_date": "2026-10-02", "residual": -.6, "euro": "up", "line": "flat"}]
        prior = fit_coefficients([], before_date="2026-10-01")
        self.assertEqual(prior["source"], "prior")
        self.assertEqual(fit_coefficients(rows, before_date="2026-10-01"), prior)
        day2 = fit_coefficients(rows, before_date="2026-10-02")
        self.assertEqual(day2["walk_forward_samples"], 1)
        n, s = PRIOR_STATS["all"]
        self.assertAlmostEqual(day2["base"], (s + .4) / (n + 1), places=4)
        self.assertGreater(day2["euro"]["up"], prior["euro"]["up"])
        self.assertEqual(fit_coefficients(rows, before_date="2026-10-03")["walk_forward_samples"], 2)

    def test_tier_uses_injected_coefficients(self):
        from domain.market_review import classify_market_tier
        review = {"available": True, "euro": {"implied_final": {"home": .56, "draw": .22, "away": .22},
                                              "implied_delta": {"home": -.01, "draw": 0, "away": .01}},
                  "asian": {"initial": {"handicap_value": -.75}, "final": {"handicap_value": -.75}}}
        coef = {"base": 0.0, "euro": {"down": .01, "flat": 0, "up": 0}, "line": {"deepen": 0, "flat": .02, "shallow": 0},
                "source": "walk_forward", "prior_samples": 1175, "walk_forward_samples": 9}
        tier = classify_market_tier(review, coef)
        self.assertAlmostEqual(tier["data_confidence"], .59, places=4)
        self.assertFalse(tier["strong_single"])
        self.assertEqual((tier["confidence_source"], tier["confidence_samples"]), ("walk_forward", 1184))

    def test_refresh_rows_from_archive_respects_cutoff(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from domain import favorite_confidence_learner as fcl

        class Paths:
            def __init__(self, root):
                self.root = Path(root)

            def runtime_file(self, name):
                return self.root / name

        version = {"market_snapshot": {"欧赔": {"initial": {"home": 1.8, "draw": 3.6, "away": 4.5},
                                                "final": {"home": 1.7, "draw": 3.7, "away": 5.0}},
                                       "亚值": {"initial": {"handicap_value": -.75}, "final": {"handicap_value": -.75}}}}
        entries = [({"league": "la_liga", "match_date": "2026-10-31", "external_match_id": "1", "actual_winner": "home"}, version),
                   ({"league": "championship", "match_date": "2026-10-31", "external_match_id": "2", "actual_winner": "home"}, version)]
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("domain.prediction_evidence.certified_evaluation_entries", return_value=(entries, {})) as cert, \
                mock.patch.object(fcl, "_seed_rows", return_value=[
                    {"match_date": "2026-10-30", "league": "la_liga", "match_id": "1", "residual": -1, "euro": "up", "line": "flat"},
                    {"match_date": "2026-11-01", "league": "serie_a", "match_id": "3", "residual": .5, "euro": "up", "line": "flat"}]):
            paths = Paths(tmp)
            (paths.root / "prediction_archive.json").write_text("{}")
            result = fcl.refresh_favorite_confidence_rows(paths, today="2026-10-31")
            self.assertEqual(cert.call_args.kwargs["before_date"], "2026-11-01")
            self.assertTrue(result["refreshed"])
            self.assertEqual(result["rows"], 1)  # 归档覆盖同 MatchID 种子；次日种子与非五联赛排除
            self.assertEqual(result["exclusions"]["other_league"], 1)
            self.assertFalse(fcl.refresh_favorite_confidence_rows(paths, today="2026-10-31")["refreshed"])
            self.assertEqual(fcl.coefficients_for("2026-10-31", paths)["walk_forward_samples"], 0)
            self.assertEqual(fcl.coefficients_for("2026-11-01", paths)["walk_forward_samples"], 1)

    def test_operation_refresh_shared_lock_supports_cold_write_and_warm_read(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch
        from domain.operation_weight_learner import OperationWeightLearner, refresh_operation_weights
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "prediction_archive.json").write_text('{"fixture": {}}')
            paths = SimpleNamespace(runtime_file=lambda name: root / name)
            with patch.object(OperationWeightLearner, "learn_from_archive", return_value={
                "production_authorized": False, "weights": {"signal": {"reliability": 0.0}}
            }) as learn, patch.object(OperationWeightLearner, "learn_ou_from_archive", return_value={}):
                first = refresh_operation_weights(paths, league_code="la_liga", before_date="2026-11-01")
                second = refresh_operation_weights(paths, league_code="la_liga", before_date="2026-11-01")
                self.assertEqual(first, second)
                self.assertEqual(learn.call_count, 1)
                self.assertEqual(json.loads((root / "operation_weights.json").read_text()), first)
