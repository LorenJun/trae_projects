"""验证 P1 修复：德甲/法甲 score_rho_override=-0.02 生效且 1X2 零回归。

零回归论证链：
1) calibration_rho 决定 λ 市场校准 -> 决定 final_prob/ranked_probabilities/main_prediction；
2) 本次仅新增 score_rho_override，未设 calibration_rho_override，故 calibration_rho 不变；
3) score_rho 仅在 1X2 定稿后用于构建“显示比分矩阵”，不回流到 1X2。
本脚本直接调用生产 _resolve_effective_rho 做端到端断言。
"""

from __future__ import annotations

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from domain.constants import resolve_rho
from domain.league_model_profile import LeagueModelProfileResolver
from domain.inference_lambda_calib import _LambdaCalibMixin


def build_policy(league_code: str) -> dict:
    """复刻 inference 里从 profile 取出三档 rho 覆盖的口径。"""
    resolved = LeagueModelProfileResolver().resolve(league_code)
    return {
        'rho_override': resolved.get('rho_override'),
        'calibration_rho_override': resolved.get('calibration_rho_override'),
        'score_rho_override': resolved.get('score_rho_override'),
    }


def check(league_code: str, expect_cal: float, expect_score: float) -> bool:
    policy = build_policy(league_code)
    cal = _LambdaCalibMixin._resolve_effective_rho(league_code, policy, stage='calibration')
    score = _LambdaCalibMixin._resolve_effective_rho(league_code, policy, stage='score')
    base = resolve_rho(league_code)
    ok_cal = abs(cal - expect_cal) < 1e-9
    ok_score = abs(score - expect_score) < 1e-9
    ok_zero_reg = abs(cal - base) < 1e-9  # 校准 rho 必须仍等于历史默认 => 1X2 零回归
    print(f'[{league_code}] base_rho={base:+.3f} | '
          f'calibration_rho={cal:+.3f} (期望{expect_cal:+.3f}, {"OK" if ok_cal else "FAIL"}) | '
          f'score_rho={score:+.3f} (期望{expect_score:+.3f}, {"OK" if ok_score else "FAIL"}) | '
          f'1X2零回归={"OK" if ok_zero_reg else "FAIL"}')
    return ok_cal and ok_score and ok_zero_reg


def main() -> int:
    print('=' * 70)
    print('P1 修复验证：score_rho_override 生效 + calibration_rho（1X2）零回归')
    print('=' * 70)
    results = [
        # league,          期望 calibration_rho,           期望 score_rho
        check('premier_league', -0.08, -0.02),
        check('la_liga', resolve_rho('la_liga'), -0.02),
        check('serie_a', resolve_rho('serie_a'), -0.02),
        check('bundesliga', resolve_rho('bundesliga'), -0.02),
        check('ligue_1', resolve_rho('ligue_1'), -0.02),
        # 对照：world_cup 无覆盖，两档均等于默认，零改动
        check('world_cup', resolve_rho('world_cup'), resolve_rho('world_cup')),
    ]
    ok = all(results)
    print('-' * 70)
    print('RESULT:', 'ALL PASS ✅' if ok else 'FAIL ❌')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
