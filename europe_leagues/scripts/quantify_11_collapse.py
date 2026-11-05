"""量化 1-1 坍缩的两个后处理成因（rho + 后处理重归一化）。

复用生产代码路径：
- models.DixonColesModel.predict_with_dixon_coles 生成 score_probs（含 rho τ 修正）；
- domain.postprocess_utils._rescale_score_list 复刻 score-direction-filter 后重归一化；
- domain.inference_scores._mix_cross_direction_scores 复刻最终显示 top 混合。

用途：对五大联赛量化 rho 抬升 + 方向过滤重归一化对 1-1 相对概率的放大。零副作用、只读。

诊断结论（供后续维护参考）：
- P1（rho 底噪，已修）：各联赛 rho<0 使 1-1 原始概率抬升 ~0.7-1.6pp；已在
  league_model_profiles.json 统一 score_rho_override=-0.02 拉低，1X2 零回归。
- P2（后处理放大，已修）：`_rescale_score_list` 本身「保序」（整体除以常数），其
  重归一化后的高 1-1 值在展示前会被 `_mix_cross_direction_scores` 用原始全局概率
  重新作锚而丢弃——真正的放大器是该 mix 函数末次「按概率全量重排」，令跨方向 1-1
  反超方向锚点跃居显示 top1。修复见 inference_scores.py（锚点恒居前）。
"""

from __future__ import annotations

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from models import DixonColesModel
from domain.constants import resolve_rho
from domain.postprocess_utils import _PostprocessUtilsMixin
from domain.inference_scores import _InferenceScoresMixin


def outcome_of(score: str) -> str:
    h, a = (int(x) for x in score.split('-'))
    if h > a:
        return '主胜'
    if h < a:
        return '客胜'
    return '平局'


def direction_filter_renorm(score_probs, direction, topk_before=12):
    """复刻 rerank：取 topk，按方向过滤，再 _rescale_score_list 重归一化。"""
    ranked = sorted(score_probs.items(), key=lambda kv: kv[1], reverse=True)[:topk_before]
    kept = [(s, p) for s, p in ranked if outcome_of(s) == direction]
    renorm = _PostprocessUtilsMixin._rescale_score_list(kept)
    return ranked, kept, renorm


def simulate(lh, la, rho, direction):
    model = DixonColesModel(rho=rho)
    out = model.predict_with_dixon_coles(lh, la, max_goals=6)
    sp = out['score_probs']
    raw_11 = sp.get('1-1', 0.0)

    ranked, kept, renorm = direction_filter_renorm(sp, direction)
    d_renorm = dict(renorm)
    renorm_11 = d_renorm.get('1-1', 0.0)

    # 最终显示混合（方向锚点 + 全局分布补足）
    mixed = _InferenceScoresMixin._mix_cross_direction_scores(renorm, sp, limit=3)
    d_mixed = dict(mixed)
    mixed_11 = d_mixed.get('1-1', 0.0)

    return {
        'raw_11': raw_11,
        'renorm_11': renorm_11,
        'renorm_amp': (renorm_11 / raw_11) if raw_11 > 0 else float('nan'),
        'kept_n': len(kept),
        'dropped': len(ranked) - len(kept),
        'renorm_top': renorm[0] if renorm else None,
        'mixed_top': mixed[0] if mixed else None,
        'mixed_11': mixed_11,
        'top3': [(s, round(p, 4)) for s, p in mixed],
    }


def rho_delta_11(lh, la, rho_a, rho_b):
    """给定 λ，比较两个 rho 下的 raw 1-1 概率差（pp）。"""
    a = DixonColesModel(rho=rho_a).predict_with_dixon_coles(lh, la, max_goals=6)['score_probs'].get('1-1', 0.0)
    b = DixonColesModel(rho=rho_b).predict_with_dixon_coles(lh, la, max_goals=6)['score_probs'].get('1-1', 0.0)
    return a, b, (a - b) * 100.0


LAMBDA_CASES = [
    ('低进球/势均 (深盘平局向)', 1.05, 0.95),
    ('中低进球/微弱主强', 1.35, 1.05),
    ('强主深盘', 1.75, 0.85),
    ('中性开放盘', 1.55, 1.35),
]

LEAGUES = [
    ('premier_league', resolve_rho('premier_league')),  # -0.08 (已修 score_rho=-0.02)
    ('la_liga', resolve_rho('la_liga')),                 # -0.10
    ('serie_a', resolve_rho('serie_a')),                 # -0.12
    ('bundesliga', resolve_rho('bundesliga')),           # -0.06 (已修 score_rho=-0.02)
    ('ligue_1', resolve_rho('ligue_1')),                 # -0.10 (已修 score_rho=-0.02)
]


def main():
    print('=' * 78)
    print('A) Dixon-Coles rho 对原始 1-1 概率的抬升（对比 rho=0 的独立泊松基线）')
    print('=' * 78)
    for league, rho in LEAGUES:
        print(f'\n[{league}] rho={rho}')
        for name, lh, la in LAMBDA_CASES:
            a, b, dpp = rho_delta_11(lh, la, rho, 0.0)
            print(f'  {name:<22} λ=({lh},{la})  '
                  f'1-1@rho={a*100:5.2f}%  1-1@rho0={b*100:5.2f}%  Δ=+{dpp:4.2f}pp')

    print('\n' + '=' * 78)
    print('B) 后处理 score-direction-filter + 重归一化对 1-1 的放大')
    print('=' * 78)
    for league, rho in LEAGUES:
        print(f'\n[{league}] rho={rho}')
        for name, lh, la in LAMBDA_CASES:
            for direction in ('平局', '主胜'):
                r = simulate(lh, la, rho, direction)
                amp = r['renorm_amp']
                amp_s = f'{amp:4.2f}x' if amp == amp else '  n/a'
                print(f'  {name:<22} λ=({lh},{la}) dir={direction} | '
                      f'raw 1-1={r["raw_11"]*100:5.2f}% -> renorm={r["renorm_11"]*100:5.2f}% '
                      f'({amp_s}, kept={r["kept_n"]}, dropped={r["dropped"]}) | '
                      f'renorm_top={r["renorm_top"][0] if r["renorm_top"] else "-"} '
                      f'mixed_top={r["mixed_top"][0] if r["mixed_top"] else "-"} '
                      f'mixed 1-1={r["mixed_11"]*100:5.2f}%')

    print('\n' + '=' * 78)
    print('C) 反事实：把德甲/法甲 score_rho_override 拉向 -0.02（沿用英超既有修复口径）')
    print('   注意 1X2 由 calibration_rho 决定、在 score_rho 之前已定稿，此项零 1X2 回归')
    print('=' * 78)
    FIX_RHO = -0.02
    for league, rho in LEAGUES:
        print(f'\n[{league}] 当前 score_rho={rho} -> 修复后 score_rho={FIX_RHO}')
        for name, lh, la in LAMBDA_CASES:
            cur = simulate(lh, la, rho, '平局')
            fix = simulate(lh, la, FIX_RHO, '平局')
            cur_top = cur['mixed_top'][0] if cur['mixed_top'] else '-'
            fix_top = fix['mixed_top'][0] if fix['mixed_top'] else '-'
            flip = '  <== 翻转' if cur_top != fix_top else ''
            print(f'  {name:<22} λ=({lh},{la}) | '
                  f'cur mixed_top={cur_top} (1-1={cur["mixed_11"]*100:5.2f}%) -> '
                  f'fix mixed_top={fix_top} (1-1={fix["mixed_11"]*100:5.2f}%){flip}')


if __name__ == '__main__':
    main()
