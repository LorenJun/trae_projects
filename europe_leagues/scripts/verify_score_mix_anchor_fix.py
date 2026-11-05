"""验证 P2 修复：跨方向比分混合不再让 1-1 反超方向锚点（1-1 坍缩后处理放大器）。

背景更正（相对早期假设）：
- 早期设想在 `postprocess_utils._rescale_score_list` 对 1-1 施加抑制因子。经核验该函数
  «保序»（对候选集整体除以常数，不改变名次），且其输出在最终展示前会被
  `_mix_cross_direction_scores` 用「原始全局概率」重新作锚，故修改它对显示 top 无效。
- 真正的放大器是 `_mix_cross_direction_scores` 末次「按概率全量重排」：先保留方向锚点
  （与 1X2 同向的首选比分，如主胜的 1-0），再从全局分布补足高质量的跨方向比分
  （典型平局 1-1），随后整体按概率排序——导致 1-1 反超锚点跃居显示 top1，与 1X2 矛盾。

修复：非锁定分支改为「方向锚点恒居前 + 其余跨方向比分按概率接续」。纯展示重排，
运行在 1X2 定稿之后，不回流胜平负，零 1X2 回归。

本脚本直接调用生产 DixonColesModel + _mix_cross_direction_scores 做端到端断言。
"""

from __future__ import annotations

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from models import DixonColesModel
from domain.constants import resolve_rho
from domain.inference_scores import _InferenceScoresMixin


def _outcome(score: str) -> str:
    home, away = (int(x) for x in score.split('-'))
    if home > away:
        return '主胜'
    if home < away:
        return '客胜'
    return '平局'


def _directional_anchor(score_probs, direction, k=3):
    """复刻 rerank 输出：方向内 top-k，目录内归一（保序，等价 _rescale_score_list）。"""
    ranked = sorted(score_probs.items(), key=lambda kv: kv[1], reverse=True)
    kept = [(s, p) for s, p in ranked if _outcome(s) == direction][:k]
    total = sum(p for _, p in kept) or 1.0
    return [(s, p / total) for s, p in kept]


# 覆盖各方向：弱主强/强主深盘（主胜）、弱客强（客胜）、平局向（平局）。
# 「弱主强」「弱客强」是历史坍缩重灾区：方向锚点非平局，但全局 1-1 质量偏高。
CASES = [
    ('弱主强',      1.35, 1.05, '主胜'),
    ('强主深盘',    1.75, 0.85, '主胜'),
    ('中性开放盘',  1.55, 1.35, '主胜'),
    ('弱客强',      1.05, 1.35, '客胜'),
    ('深盘平局向',  1.05, 0.95, '平局'),
    ('中低进球平局', 1.35, 1.05, '平局'),
]


def check(name: str, lh: float, la: float, direction: str, rho: float) -> bool:
    sp = DixonColesModel(rho=rho).predict_with_dixon_coles(lh, la, max_goals=6)['score_probs']
    anchored = _directional_anchor(sp, direction)
    mixed = _InferenceScoresMixin._mix_cross_direction_scores(anchored, sp, limit=3)
    display_top = mixed[0][0] if mixed else '-'
    top_dir = _outcome(display_top) if mixed else ''
    # 断言：非平局预测时，显示 top1 必须与 1X2 方向一致（锚点恒居前）。
    # 平局预测时允许 1-1/0-0 居前（本就是方向内比分）。
    if direction == '平局':
        ok = top_dir == '平局'
    else:
        ok = top_dir == direction
    anchor_top = anchored[0][0] if anchored else '-'
    print(f'  {name:<12} dir={direction} λ=({lh},{la}) | '
          f'方向锚点top={anchor_top:<4} 显示top={display_top:<4}({top_dir}) '
          f'{"OK" if ok else "FAIL"}  '
          f'top3={[(s, round(p, 3)) for s, p in mixed]}')
    return ok


def main() -> int:
    print('=' * 78)
    print('P2 修复验证：跨方向比分混合锚点恒居前，1-1 不再反超方向锚点')
    print('=' * 78)
    results = []
    for league in ('premier_league', 'la_liga', 'serie_a', 'bundesliga', 'ligue_1'):
        rho = resolve_rho(league)  # 用各联赛真实 rho，覆盖 P1 修复后的 score_rho 场景
        print(f'\n[{league}] rho={rho}')
        for name, lh, la, direction in CASES:
            results.append(check(name, lh, la, direction, rho))
    ok = all(results)
    print('-' * 78)
    print('RESULT:', 'ALL PASS ✅' if ok else 'FAIL ❌')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
