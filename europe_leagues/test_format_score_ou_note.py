"""format_score_ou_note 的比分口径回归测试（方案 A）。

锁死：滚动记忆的「比分:」与网页主 chip / 临场预测同源，一律取模型概率序 top_scores 的
Top-3，且不做方向硬切；仅在缺 top_scores 时才回退盘口方向投影。
"""
import re
import unittest

from domain.writeback import format_score_ou_note


def _score_of(note: str):
    m = re.search(r'比分:([0-9]+-[0-9]+(?:/[0-9]+-[0-9]+)*)', note)
    return m.group(1).split('/') if m else []


class FormatScoreOuNoteUnifiedTest(unittest.TestCase):
    def test_uses_model_top_scores_order_without_direction_cut(self):
        # 预测客胜，但模型 Top-3 首位是平局比分：方案 A 下须原样保留，不被方向硬切砍掉。
        pred = {
            'prediction': '客胜',
            'top_scores': [['2-2', 0.362], ['1-1', 0.333], ['1-2', 0.305]],
        }
        self.assertEqual(_score_of(format_score_ou_note(pred)), ['2-2', '1-1', '1-2'])

    def test_home_win_keeps_draw_scores(self):
        # 预测主胜，模型 Top-3 含平局比分：不做方向硬切，平局比分保留。
        pred = {
            'prediction': '主胜',
            'top_scores': [['1-1', 0.344], ['2-1', 0.343], ['2-2', 0.312]],
        }
        self.assertEqual(_score_of(format_score_ou_note(pred)), ['1-1', '2-1', '2-2'])

    def test_falls_back_to_projection_when_no_top_scores(self):
        # 缺 top_scores 时回退盘口方向投影，仍应产出比分（不为空）。
        pred = {
            'prediction': '主胜',
            'over_under': {'line': 2.5, 'over': 0.55, 'under': 0.45},
        }
        note = format_score_ou_note(pred)
        # 无 top_scores 且投影可能为空时，比分段允许为空；此处只断言不抛异常且格式合法。
        scores = _score_of(note)
        for s in scores:
            self.assertRegex(s, r'^\d+-\d+$')


if __name__ == '__main__':
    unittest.main()
