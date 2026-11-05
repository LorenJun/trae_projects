"""大小球规则；状态与可覆写回调由 OverUnderContext 显式声明。"""

from __future__ import annotations
import math
from domain.odds import resolve_over_under_line
from typing import Any, Dict, Optional, Tuple, Protocol, Callable


class OverUnderContext(Protocol):
    REAL_OU_LINE_SOURCES: set[str]
    _apply_experience_gate: Callable[..., Any]
    _assess_over_under_conviction: Callable[..., Any]
    _calibrate_ou_goal_total: Callable[..., Any]
    _implied_total_from_ou_line: Callable[..., Any]
    _parse_handicap_value: Callable[..., Any]
    _resolve_ou_policy: Callable[..., Any]
    _synchronize_ou_distribution: Callable[..., Any]
    _to_float: Callable[..., Any]
    match_intelligence_engine: Any
    ou_always_neutral: bool
    ou_min_conviction_margin: float
    poisson_model: Any
    postprocess_service: Any


def apply_live_outcome_adjustment(
    self: OverUnderContext,
    league_code: str,
    final_prob: Dict[str, float],
    current_odds: Optional[Dict[str, Any]],
    historical_odds_reference: Optional[Dict[str, Any]] = None,
    policy: Optional[Dict[str, Any]] = None,
    match_date: Optional[str] = None,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    diag: Dict[str, Any] = {'applied': False, 'signals': [], 'delta': {}}
    if not isinstance(final_prob, dict) or not isinstance(current_odds, dict):
        return final_prob, diag

    # ── 相似盘口经验概率·高置信闸门（优先于其余临场调整）──────────────────
    # 仅当：联赛已建大样本经验库、相似样本数≥MIN_SAMPLES、主方向占比≥DOMINANT_RATE，
    # 才把最终 1X2 概率向"相似盘口的历史实际结果发生率"做凸组合并直接返回；
    # 任何一项不满足则完全不介入，继续走下方原有 draw_boost / 市场轨迹逻辑。
    gate_prob, gate_diag = self._apply_experience_gate(
        league_code, final_prob, current_odds, policy=policy, match_date=match_date)
    if gate_diag.get('applied'):
        diag['applied'] = True
        diag['experience_gate'] = gate_diag
        diag['signals'].append('相似盘口经验高置信闸门')
        diag['delta'] = gate_diag.get('delta', {})
        return gate_prob, diag
    # 未触发也记录一条诊断，便于回测统计闸门覆盖率
    diag['experience_gate'] = gate_diag

    def _boost_side(
        home_prob: float,
        draw_prob: float,
        away_prob: float,
        *,
        side: str,
        amount: float,
    ) -> Tuple[float, float, float, float]:
        if amount <= 0:
            return home_prob, draw_prob, away_prob, 0.0
        pools = {
            'home': max(0.0, home_prob - 0.05),
            'draw': max(0.0, draw_prob - 0.05),
            'away': max(0.0, away_prob - 0.05),
        }
        donors = [name for name in ('home', 'draw', 'away') if name != side and pools[name] > 0]
        available = sum(pools[name] for name in donors)
        take = min(amount, available)
        if take <= 0:
            return home_prob, draw_prob, away_prob, 0.0
        probs = {'home': home_prob, 'draw': draw_prob, 'away': away_prob}
        for donor in donors:
            share = take * (pools[donor] / available) if available > 0 else 0.0
            probs[donor] -= share
        probs[side] += take
        return probs['home'], probs['draw'], probs['away'], take

    def _pick(d: Dict[str, Any], *keys: str) -> Any:
        current: Any = d
        for key in keys:
            if not isinstance(current, dict):
                return None
            current = current.get(key)
        return current

    def _parse_euro_final(eu: Any) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        if not isinstance(eu, dict):
            return None, None, None
        final = eu.get('final')
        if isinstance(final, dict):
            return self._to_float(final.get('home')), self._to_float(final.get('draw')), self._to_float(final.get('away'))
        final = eu.get('最新指数')
        if isinstance(final, dict):
            return self._to_float(final.get('主')), self._to_float(final.get('平')), self._to_float(final.get('客'))
        return None, None, None

    def _parse_asian(asian: Any) -> Tuple[Optional[float], Optional[float], Optional[float], Optional[float], Optional[float], Optional[float]]:
        if not isinstance(asian, dict):
            return None, None, None, None, None, None
        from domain.market_water import comparable_water_block
        asian = comparable_water_block(asian)
        initial = asian.get('initial')
        final = asian.get('final')
        if isinstance(initial, dict) and isinstance(final, dict):
            hcp_i = self._to_float(initial.get('handicap') if 'handicap' in initial else initial.get('盘口值'))
            hcp_f = self._to_float(final.get('handicap') if 'handicap' in final else final.get('盘口值'))
            hw_i = self._to_float(initial.get('home_water') if 'home_water' in initial else initial.get('主水'))
            aw_i = self._to_float(initial.get('away_water') if 'away_water' in initial else initial.get('客水'))
            hw_f = self._to_float(final.get('home_water') if 'home_water' in final else final.get('主水'))
            aw_f = self._to_float(final.get('away_water') if 'away_water' in final else final.get('客水'))
            return hcp_i, hcp_f, hw_i, aw_i, hw_f, aw_f
        return None, None, None, None, None, None

    p_h = float(final_prob.get('home_win') or 0.0)
    p_d = float(final_prob.get('draw') or 0.0)
    p_a = float(final_prob.get('away_win') or 0.0)
    total = p_h + p_d + p_a
    if total <= 0:
        return final_prob, diag
    p_h, p_d, p_a = p_h / total, p_d / total, p_a / total
    original_probs = {'home_win': p_h, 'draw': p_d, 'away_win': p_a}

    euro = current_odds.get('欧赔')
    asian = current_odds.get('亚值')
    kelly = current_odds.get('凯利')
    oh, od, oa = _parse_euro_final(euro)
    hcp_i, hcp_f, hw_i, aw_i, hw_f, aw_f = _parse_asian(asian)
    kd = self._to_float(_pick(kelly, 'final', 'draw')) if isinstance(kelly, dict) else None

    fav_side = None
    fav_odds = None
    if isinstance(oh, float) and isinstance(oa, float):
        if oh <= oa:
            fav_side, fav_odds = 'home', oh
        else:
            fav_side, fav_odds = 'away', oa
    _ = od
    _ = league_code
    deep_handicap = isinstance(hcp_f, float) and abs(hcp_f) >= 0.75
    very_deep_handicap = isinstance(hcp_f, float) and abs(hcp_f) >= 1.0

    giver = None
    if isinstance(hcp_f, float):
        if hcp_f < -0.06:
            giver = 'home'
        elif hcp_f > 0.06:
            giver = 'away'
    retreat = isinstance(hcp_i, float) and isinstance(hcp_f, float) and abs(hcp_f) + 0.12 < abs(hcp_i)
    water_drift = False
    if fav_side == 'home' and isinstance(hw_i, float) and isinstance(hw_f, float) and (hw_f - hw_i) >= 0.04:
        water_drift = True
    if fav_side == 'away' and isinstance(aw_i, float) and isinstance(aw_f, float) and (aw_f - aw_i) >= 0.04:
        water_drift = True

    draw_boost = 0.0
    if isinstance(fav_odds, float) and fav_odds <= 1.60:
        draw_boost += 0.04
        diag['signals'].append('低赔强侧(<=1.60)')
    if deep_handicap and giver == fav_side:
        draw_boost += 0.03
        diag['signals'].append('深让>=0.75')
    if very_deep_handicap and giver == fav_side:
        draw_boost += 0.03
        diag['signals'].append('强让>=1.0')
    if retreat and giver == fav_side and very_deep_handicap:
        draw_boost += 0.03
        diag['signals'].append('强让退盘')
    if water_drift and giver == fav_side and very_deep_handicap:
        draw_boost += 0.02
        diag['signals'].append('强侧水位走高')
    if isinstance(kd, float) and kd <= 0.95:
        draw_boost += 0.01
        diag['signals'].append('平局凯利偏低')
    try:
        if (isinstance(historical_odds_reference, dict)
                and (historical_odds_reference.get('support') or {}).get(
                    'probability_adjustment_authorized') is True):
            summary = historical_odds_reference.get('summary') or {}
            rates = summary.get('result_rates') or {}
            draw_rate = rates.get('平局')
            if isinstance(draw_rate, (int, float)) and draw_rate >= 0.33:
                draw_boost += 0.02
                diag['signals'].append('相似盘路平局率偏高')
    except Exception:
        pass

    market_alignment_diag: Dict[str, Any] = {}
    try:
        if (isinstance(historical_odds_reference, dict)
                and (historical_odds_reference.get('support') or {}).get(
                    'probability_adjustment_authorized') is True):
            market_alignment = historical_odds_reference.get('market_alignment') or {}
            aligned_count = int(market_alignment.get('aligned_count') or 0)
            avg_alignment_score = float(market_alignment.get('avg_alignment_score') or 0.0)
            dominant_direction = str(market_alignment.get('dominant_direction') or 'balanced')
            same_psychology_count = int(market_alignment.get('same_psychology_count') or 0)
            same_capital_flow_count = int(market_alignment.get('same_capital_flow_count') or 0)
            same_totals_direction_count = int(market_alignment.get('same_totals_direction_count') or 0)
            side_boost = 0.0
            if dominant_direction in ('home', 'draw', 'away') and aligned_count >= 2 and avg_alignment_score >= 0.45:
                side_boost += min(0.024, 0.008 + avg_alignment_score * 0.02)
                if same_psychology_count >= 2:
                    side_boost += 0.006
                    diag['signals'].append('历史盘口操盘手法一致')
                if same_capital_flow_count >= 2:
                    side_boost += 0.008
                    diag['signals'].append('历史报价共振代理一致；真实交易热度未知')
                if same_totals_direction_count >= 2:
                    side_boost += 0.004
                    diag['signals'].append('历史盘口节奏方向一致')
                if aligned_count >= 3:
                    side_boost += 0.004
                side_boost = min(0.05, side_boost)
                p_h, p_d, p_a, applied_take = _boost_side(
                    p_h,
                    p_d,
                    p_a,
                    side=dominant_direction,
                    amount=side_boost,
                )
                if applied_take > 0:
                    diag['signals'].append('历史盘口轨迹同向加权')
                    market_alignment_diag = {
                        'applied': True,
                        'dominant_direction': dominant_direction,
                        'aligned_count': aligned_count,
                        'avg_alignment_score': round(avg_alignment_score, 4),
                        'same_psychology_count': same_psychology_count,
                        'same_capital_flow_count': same_capital_flow_count,
                        'same_totals_direction_count': same_totals_direction_count,
                        'applied_boost': round(applied_take, 6),
                        'aligned_match_ids': market_alignment.get('aligned_match_ids') or [],
                    }
    except Exception:
        market_alignment_diag = {}

    draw_boost = min(0.10, max(0.0, draw_boost))
    if draw_boost <= 0:
        if market_alignment_diag.get('applied'):
            total2 = p_h + p_d + p_a
            if total2 > 0:
                p_h, p_d, p_a = p_h / total2, p_d / total2, p_a / total2
            diag['applied'] = True
            diag['delta'] = {
                'home_win': round(p_h - original_probs['home_win'], 6),
                'draw': round(p_d - original_probs['draw'], 6),
                'away_win': round(p_a - original_probs['away_win'], 6),
            }
            diag['fav'] = {'side': fav_side, 'odds': fav_odds}
            diag['asian'] = {'handicap_initial': hcp_i, 'handicap_final': hcp_f, 'giver': giver, 'retreat': retreat, 'water_drift': water_drift}
            diag['historical_market_alignment'] = market_alignment_diag
            return {'home_win': p_h, 'draw': p_d, 'away_win': p_a}, diag
        return final_prob, diag
    if fav_side == 'home':
        take = min(draw_boost, max(0.0, p_h - 0.05))
        p_h -= take
        p_d += take
    elif fav_side == 'away':
        take = min(draw_boost, max(0.0, p_a - 0.05))
        p_a -= take
        p_d += take
    elif p_h >= p_a:
        take = min(draw_boost, max(0.0, p_h - 0.05))
        p_h -= take
        p_d += take
    else:
        take = min(draw_boost, max(0.0, p_a - 0.05))
        p_a -= take
        p_d += take

    total2 = p_h + p_d + p_a
    if total2 > 0:
        p_h, p_d, p_a = p_h / total2, p_d / total2, p_a / total2

    diag['applied'] = True
    diag['delta'] = {
        'home_win': round(p_h - original_probs['home_win'], 6),
        'draw': round(p_d - original_probs['draw'], 6),
        'away_win': round(p_a - original_probs['away_win'], 6),
    }
    diag['fav'] = {'side': fav_side, 'odds': fav_odds}
    diag['asian'] = {'handicap_initial': hcp_i, 'handicap_final': hcp_f, 'giver': giver, 'retreat': retreat, 'water_drift': water_drift}
    if market_alignment_diag.get('applied'):
        diag['historical_market_alignment'] = market_alignment_diag
    return {'home_win': p_h, 'draw': p_d, 'away_win': p_a}, diag


def _implied_total_from_ou_line(line: float, over_prob: float, under_prob: float) -> Optional[float]:
    # 反解出与"真实大小球盘口线 + 去水大小球概率"一致的总进球 λ：
    # 在泊松总进球分布下二分搜索 λ，使 P(总进球 > line) 的去水占比逼近 over 概率。
    # 用于球队无攻防数据（占位强度）时，用市场盘口锚定总进球量级，避免坍缩成 0-0。
    if line is None or line <= 0:
        return None
    op = float(over_prob or 0.0)
    up = float(under_prob or 0.0)
    if op <= 0 or up <= 0:
        return None
    over_share = op / (op + up)
    threshold = math.floor(line) if abs(line - round(line)) > 1e-9 else int(round(line))

    def over_share_for(total_lambda: float) -> float:
        p_over = 0.0
        p_under = 0.0
        pmf = math.exp(-total_lambda)
        for k in range(0, 16):
            if k > 0:
                pmf *= total_lambda / k
            if abs(line - round(line)) <= 1e-9 and k == threshold:
                continue
            if k > line:
                p_over += pmf
            else:
                p_under += pmf
        denom = p_over + p_under
        return p_over / denom if denom > 0 else 0.0

    lo, hi = 0.3, 6.0
    for _ in range(40):
        mid = (lo + hi) / 2.0
        if over_share_for(mid) < over_share:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def apply_market_ou_calibration(
    self: OverUnderContext,
    *,
    home_lambda: float,
    away_lambda: float,
    current_odds: Optional[Dict[str, Any]],
    strength_quality: str = 'real',
    asian_handicap: Optional[Dict[str, Any]] = None,
) -> Tuple[float, float, Dict[str, Any]]:
    diag: Dict[str, Any] = {'applied': False, 'market_pressure_source': 'market_signal', 'strength_quality': strength_quality}
    if not self.postprocess_service:
        diag['reason'] = 'missing_postprocess_service'
        return home_lambda, away_lambda, diag
    market_signal = self.postprocess_service.extract_over_under_market_signal(current_odds)
    diag['market_signal'] = market_signal
    if not isinstance(market_signal, dict) or not market_signal.get('available'):
        diag['reason'] = 'market_signal_unavailable'
        return home_lambda, away_lambda, diag
    current_total = max(0.6, float(home_lambda) + float(away_lambda))
    share = float(home_lambda) / current_total if current_total > 0 else 0.5

    # 退化（占位/兜底强度）场景下，模型 λ 的主客拆分同样不可信，
    # 用真实亚盘让球数反推主客净胜球，得到有真实盘口背书的 share。
    ah_share = None
    ah_diag: Dict[str, Any] = {'applied': False}
    if strength_quality in ('flat', 'fallback') and isinstance(asian_handicap, dict):
        ah_fin = asian_handicap.get('final') if isinstance(asian_handicap.get('final'), dict) else {}
        hcp = None
        for key in ('handicap', 'handicap_value', '盘口值', 'handicap_text', '盘口'):
            hcp = self._parse_handicap_value(ah_fin.get(key))
            if hcp is not None:
                break
        if hcp is not None:
            # _parse_handicap_value：让球为负、受让为正（主队视角）。
            # 主队预期净胜球 supremacy = -hcp（让球越深，主队越强）。
            ah_diag = {'applied': True, 'handicap_home_view': round(float(hcp), 4), 'supremacy': round(float(-hcp), 4)}
    diag['asian_share_signal'] = ah_diag

    # 球队攻防数据缺失（占位/兜底强度，如世界杯无 teams 数据）时，模型 λ 不可信，
    # 用真实大小球盘口线的绝对量级锚定总进球，避免低 λ 把概率全堆到 0-0。
    degraded = strength_quality in ('flat', 'fallback')
    final_prices = market_signal.get('final_prices') if isinstance(market_signal.get('final_prices'), dict) else {}
    final_line = self._to_float(market_signal.get('final_line'))
    implied_total = None
    if degraded and final_line and final_prices.get('available'):
        implied_total = self._implied_total_from_ou_line(
            final_line,
            self._to_float(final_prices.get('over_prob')) or 0.0,
            self._to_float(final_prices.get('under_prob')) or 0.0,
        )
    if implied_total is not None:
        anchor_weight = 0.85 if strength_quality == 'flat' else 0.6
        target_total = current_total * (1.0 - anchor_weight) + implied_total * anchor_weight
        # pace_shift 也需在锚定分支生效：去水会把「小球/大球侧水位档位差」洗成近中性，
        # implied_total 因此丢失「钱压某一侧」的静态水位信号（如 6-19 墨西哥小球底水被去水抹平）。
        # postprocess 的 pace_shift 显式保留了该信号，这里叠加进锚定后的总进球。
        pace_shift_anchor = float(market_signal.get('pace_shift') or 0.0)
        if abs(pace_shift_anchor) >= 1e-9:
            target_total += pace_shift_anchor * 3.6
            diag['anchor_pace_shift'] = round(pace_shift_anchor, 6)
        target_total = max(0.8, min(4.5, target_total))
        effective_share = share
        if ah_diag.get('applied'):
            # 在锚定后的总进球下，用让球数推主客 share：home_λ-away_λ≈supremacy。
            # share=(total+supremacy)/(2*total)，并与模型 share 取 0.7 权重融合后夹紧。
            supremacy = float(ah_diag['supremacy'])
            ah_share = (target_total + supremacy) / (2.0 * target_total)
            ah_share = max(0.18, min(0.82, ah_share))
            effective_share = max(0.18, min(0.82, share * 0.3 + ah_share * 0.7))
            ah_diag['share_from_handicap'] = round(float(ah_share), 4)
            ah_diag['model_share'] = round(float(share), 4)
            ah_diag['effective_share'] = round(float(effective_share), 4)
        new_home = max(0.15, target_total * effective_share)
        new_away = max(0.15, target_total * (1.0 - effective_share))
        diag.update(
            {
                'applied': True,
                'market_pressure_source': 'absolute_ou_line',
                'implied_total_from_line': round(float(implied_total), 6),
                'anchor_weight': anchor_weight,
                'final_line': round(float(final_line), 4),
                'target_total': round(float(target_total), 6),
                'base_total': round(float(current_total), 6),
                'share_used': round(float(effective_share), 6),
                'adjusted_lambda': {
                    'home': round(float(new_home), 6),
                    'away': round(float(new_away), 6),
                    'total': round(float(new_home + new_away), 6),
                },
            }
        )
        return new_home, new_away, diag

    pace_shift = float(market_signal.get('pace_shift') or 0.0)
    if abs(pace_shift) < 1e-9:
        diag['reason'] = 'market_signal_flat'
        diag['market_pace_shift'] = 0.0
        return home_lambda, away_lambda, diag
    target_total = max(0.8, min(4.2, current_total + pace_shift * 3.6))
    new_home = max(0.15, target_total * share)
    new_away = max(0.15, target_total * (1.0 - share))
    diag.update(
        {
            'applied': True,
            'market_pace_shift': round(pace_shift, 6),
            'target_total': round(float(target_total), 6),
            'base_total': round(float(current_total), 6),
            'adjusted_lambda': {
                'home': round(float(new_home), 6),
                'away': round(float(new_away), 6),
                'total': round(float(new_home + new_away), 6),
            },
        }
    )
    return new_home, new_away, diag


def build_real_market_over_under(
    self: OverUnderContext,
    *,
    home_lambda: float,
    away_lambda: float,
    current_odds: Optional[Dict[str, Any]],
    analysis_context: Dict[str, Any],
    match_intelligence: Optional[Dict[str, Any]],
    realtime_context_applied: Optional[Dict[str, Any]],
    predicted_outcome: Optional[str] = None,
    strength_diff: Optional[float] = None,
    league_code: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    _ = (predicted_outcome, strength_diff)
    diag: Dict[str, Any] = {
        'available': False,
        'requires_real_market_line': True,
        'refined': {
            'market_lambda_applied': bool(isinstance(realtime_context_applied, dict) and isinstance(realtime_context_applied.get('market_ou_lambda_calibration'), dict) and realtime_context_applied.get('market_ou_lambda_calibration', {}).get('applied')),
            'reused_market_signal': False,
            'market_signal_shift': None,
        },
    }
    ou_line, ou_line_source = resolve_over_under_line(
        current_odds=current_odds,
        analysis_context=analysis_context,
        to_float=self._to_float,
    )
    diag['line_source'] = ou_line_source
    if ou_line_source not in self.REAL_OU_LINE_SOURCES or not isinstance(ou_line, float):
        diag['reason'] = 'missing_real_market_line'
        return {
            'available': False,
            'requires_real_market_line': True,
            'line_source': ou_line_source,
            'reason': 'missing_real_market_line',
        }, diag

    ou_home, ou_away, total_diag = self._calibrate_ou_goal_total(
        home_lambda=home_lambda, away_lambda=away_lambda,
        current_odds=current_odds, league_code=league_code,
        analysis_context=analysis_context,
        realtime_context_applied=realtime_context_applied,
    )
    diag['goal_total_calibration'] = total_diag
    if isinstance(realtime_context_applied, dict):
        realtime_context_applied['ou_goal_total_calibration'] = total_diag
    from domain.actuarial_calibration import authorized, market_totals_mean, totals_value
    calibration = analysis_context.get('actuarial_calibration') or {}
    cutoff = str(analysis_context.get('as_of_date') or analysis_context.get('match_date') or '')[:10]
    totals_gate = authorized(calibration, 'totals', league=league_code, cutoff=cutoff)
    actuarial_base_total = ou_home + ou_away
    pricing_diag = None
    if league_code == 'premier_league':
        # 比旧模型好仍可能不如市场；未经同线逐日验收的模型残差不进入报价概率。
        totals_gate = totals_gate and calibration['totals'].get('market_benchmark_passed') is True
        benchmark = market_totals_mean((current_odds or {}).get('大小球'), ou_line)
        if not benchmark['available']:
            return {
                'available': False, 'requires_real_market_line': True,
                'line_source': ou_line_source, 'reason': benchmark['reason'],
            }, {**diag, 'reason': benchmark['reason']}
        pricing_diag = {
            'model_total_lambda': actuarial_base_total,
            'market_total_lambda': benchmark['total_lambda'],
            'market_benchmark_passed': bool(totals_gate),
            'basis': 'validated_model' if totals_gate else 'same_line_market_baseline',
            'history_cutoff_exclusive': cutoff,
        }
        if not totals_gate:
            ratio = benchmark['total_lambda'] / actuarial_base_total
            ou_home, ou_away = ou_home * ratio, ou_away * ratio
        diag['pricing_validation'] = pricing_diag
    if totals_gate:
        scale = calibration['totals']['parameter']
        ou_home, ou_away = ou_home * scale, ou_away * scale
    over_under = self.poisson_model.predict_over_under(ou_home, ou_away, line=ou_line)
    if not isinstance(over_under, dict):
        diag['reason'] = 'poisson_predict_over_under_failed'
        return {
            'available': False,
            'requires_real_market_line': True,
            'line_source': ou_line_source,
            'reason': 'poisson_predict_over_under_failed',
        }, diag

    if total_diag.get('applied'):
        stake_mass = over_under['over_raw'] + over_under['under_raw']
        over_under['over'] = over_under['over_raw'] / stake_mass
        over_under['under'] = over_under['under_raw'] / stake_mass
        over_under['probability_basis'] = 'nonpush_stake_share'

    if (diag['refined']['market_lambda_applied'] and self.postprocess_service
            and not total_diag.get('applied')):
        market_signal = self.postprocess_service.extract_over_under_market_signal(current_odds)
        diag['refined']['reused_market_signal'] = bool(market_signal.get('available'))
        diag['refined']['market_signal_shift'] = 0.0 if market_signal.get('available') else None
        if market_signal.get('available'):
            final_bias = float(market_signal.get('bias_final') or 0.0)
            if final_bias >= 0.03:
                over_under['over'] = max(0.0, float(over_under.get('over') or 0.0) - min(0.05, final_bias * 0.18))
                over_under['under'] = min(1.0, float(over_under.get('under') or 0.0) + min(0.05, final_bias * 0.18))
            elif final_bias <= -0.03:
                shift = min(0.05, abs(final_bias) * 0.18)
                over_under['over'] = min(1.0, float(over_under.get('over') or 0.0) + shift)
                over_under['under'] = max(0.0, float(over_under.get('under') or 0.0) - shift)

    over_under, ou_resonance_diag = self.match_intelligence_engine._apply_market_resonance_to_over_under(
        over_under=over_under,
        match_intelligence=match_intelligence,
    )
    if isinstance(realtime_context_applied, dict):
        realtime_context_applied['market_resonance_over_under_adjustment'] = ou_resonance_diag
        learning_diag = realtime_context_applied.get('league_over_under_learning', {})
    else:
        learning_diag = {}

    over_under = self.postprocess_service.attach_over_under_context(
        over_under=over_under,
        current_odds=current_odds,
        learning_diag=learning_diag,
        ou_line_source=ou_line_source,
        realtime_context_applied=realtime_context_applied,
    )
    over_under['available'] = True
    over_under['requires_real_market_line'] = True
    over_under['used_real_market_line'] = True
    over_under['actuarial_calibration'] = {
        'schema': 'actuarial_v1', 'base_total_lambda': actuarial_base_total,
        'applied': totals_gate, 'gate': calibration.get('totals') or {},
        'history_cutoff_exclusive': cutoff,
    }
    if pricing_diag is not None:
        over_under['pricing_validation'] = pricing_diag
        over_under['unvalidated_model_value'] = {
            'status': 'diagnostic_only', 'total_lambda': actuarial_base_total,
            **totals_value({'total_lambda': actuarial_base_total, 'line': ou_line},
                          (current_odds or {}).get('大小球')),
        }
    over_under = self._synchronize_ou_distribution(over_under, stage='pre_conviction')
    conviction_diag = self._assess_over_under_conviction(over_under, current_odds, league_code=league_code)
    if not conviction_diag.get('commit'):
        over_under['ou_neutral'] = True
        over_under['neutral_reason'] = conviction_diag.get('reason') or 'low_ou_conviction'
    over_under['conviction'] = conviction_diag
    if conviction_diag.get('line_up_over_reversal'):
        over_under['line_up_over_reversal'] = True
    if conviction_diag.get('xg_conviction_gate'):
        over_under['xg_conviction_gate'] = True
    diag['conviction'] = conviction_diag
    diag.update(
        {
            'available': True,
            'line': round(float(ou_line), 3),
            'line_source': ou_line_source,
        }
    )
    return over_under, diag


def _calibrate_ou_goal_total(
    self: OverUnderContext, *, home_lambda: float, away_lambda: float,
    current_odds: Optional[Dict[str, Any]], league_code: Optional[str],
    analysis_context: Dict[str, Any],
    realtime_context_applied: Optional[Dict[str, Any]],
) -> Tuple[float, float, Dict[str, Any]]:
    """独立赛前球队均值只融合一次市场；不用下游盘口/复盘总量再次定价。"""
    diag: Dict[str, Any] = {'applied': False, 'league_code': league_code}
    total = float(home_lambda) + float(away_lambda)
    if not math.isfinite(total) or total <= 0 or min(home_lambda, away_lambda) <= 0:
        diag['reason'] = 'invalid_model_total'
        return home_lambda, away_lambda, diag
    if not self.postprocess_service:
        diag['reason'] = 'missing_postprocess_service'
        return home_lambda, away_lambda, diag
    if league_code not in {'premier_league', 'la_liga', 'serie_a', 'bundesliga', 'ligue_1'}:
        diag['reason'] = 'outside_five_leagues'
        return home_lambda, away_lambda, diag
    from domain.market_quality import assess_full_real_market
    if not assess_full_real_market(current_odds)['passed']:
        diag['reason'] = 'incomplete_real_markets'
        return home_lambda, away_lambda, diag
    signal = self.postprocess_service.extract_over_under_market_signal(current_odds)
    prices = signal.get('final_prices') or {}
    line = self._to_float(signal.get('final_line'))
    if not signal.get('available') or not prices.get('available') or line is None:
        diag['reason'] = 'missing_final_ou_prices'
        return home_lambda, away_lambda, diag
    # 与前向预测采用同一赢输份额定义，整盘剔除走盘、四分盘先按半注合并。
    op = self._to_float(prices.get('over_prob'))
    up = self._to_float(prices.get('under_prob'))
    if (not op or not up or not math.isfinite(op) or not math.isfinite(up)
            or op <= 0 or up <= 0):
        diag['reason'] = 'invalid_final_ou_prices'
        return home_lambda, away_lambda, diag
    target_share = op / (op + up)
    lo, hi = 0.3, 8.0
    def stake_share(total_lambda: float) -> float:
        predicted = self.poisson_model.predict_over_under(
            total_lambda / 2, total_lambda / 2, line=line)
        return predicted['over_raw'] / (predicted['over_raw'] + predicted['under_raw'])
    if not stake_share(lo) < target_share < stake_share(hi):
        diag['reason'] = 'market_total_outside_supported_range'
        return home_lambda, away_lambda, diag
    for _ in range(45):
        mid = (lo + hi) / 2
        share = stake_share(mid)
        if share < target_share:
            lo = mid
        else:
            hi = mid
    market_total = (lo + hi) / 2
    samples = []
    evidence = (realtime_context_applied or {}).get('attack_defense_evidence') or {}
    cutoff = str(analysis_context.get('as_of_date') or
                 (realtime_context_applied or {}).get('goal_baseline', {}).get('history_cutoff_exclusive') or '')[:10]
    for side in ('home', 'away'):
        team = evidence.get(side) or {}
        valid = (team.get('source') == 'current_season_goals_shrunk'
                 and cutoff and team.get('history_cutoff_exclusive') == cutoff
                 and str(team.get('latest_history_date') or '') < cutoff
                 and bool(team.get('latest_history_date')))
        samples.append(max(0, int(team.get('sample_size') or 0)) if valid else 0)
    sample = min(samples)
    # 攻防归一化分母在 base λ 生成时恢复；不能再次缩放已混入盘口/学习的总量。
    baseline_scale = 1.0
    corrected_total = total
    # 英超/西甲未开启联合市场λ拟合；其下游节奏加成不能重复进入OU定价。
    # 其余联赛保留各自已启用的校准链，不用跨联赛统一替换。
    source = ((realtime_context_applied or {}).get('goal_generation')
              if league_code in {'premier_league', 'la_liga'} else None)
    source_valid = False
    if isinstance(source, dict):
        sh = self._to_float(source.get('home_lambda'))
        sa = self._to_float(source.get('away_lambda'))
        source_valid = bool(
            sample > 0 and cutoff and source.get('history_cutoff_exclusive') == cutoff
            and source.get('source') == 'pre_market_team_lambda'
            and source.get('market_adjustments_included') is False
            and source.get('league_learning_included') is False
            and sh is not None and sa is not None
            and math.isfinite(sh) and math.isfinite(sa) and min(sh, sa) > 0)
        if source_valid:
            corrected_total = sh + sa
    # 每联赛独立的赛前攻防证据；五场先验与队力层现有收缩口径一致。
    market_weight = min(0.85, 5.0 / (sample + 5.0))
    if isinstance(source, dict) and not source_valid:
        # 缺少独立的赛前球队证据时，不把球员分位或混合盘口残差伪装成模型优势。
        market_weight = 1.0
    calibrated = corrected_total * (1 - market_weight) + market_total * market_weight
    scale = calibrated / total
    diag.update(applied=True, model_total=total, market_total=market_total,
                baseline_scale=baseline_scale, baseline_corrected_total=corrected_total,
                calibrated_total=calibrated, market_weight=market_weight,
                team_sample_size=sample, history_cutoff_exclusive=cutoff,
                line=line, market_over_share=target_share,
                probability_basis='nonpush_stake_share',
                repeated_price_nudge=False,
                model_source='pre_market_team_lambda' if source_valid else
                'market_only_missing_dated_team_source' if isinstance(source, dict) else
                'caller_lambda_unverified',
                independent_team_total=corrected_total if source_valid else None,
                excluded_downstream_total=total if isinstance(source, dict) else None)
    return home_lambda * scale, away_lambda * scale, diag


def _synchronize_ou_distribution(over_under, *, stage):
    """Share-only review signals are diagnostics until they calibrate a full distribution."""
    from domain.actuarial_calibration import totals_distribution
    adjusted = dict(over_under)
    try:
        distribution = totals_distribution(adjusted['total_lambda'], adjusted['line'])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return adjusted
    audit = dict(adjusted.get('probability_consistency') or {})
    audit[stage] = {
        'candidate_over': adjusted.get('over'), 'candidate_under': adjusted.get('under'),
        'distribution_over': distribution['over']['nonpush_stake_share'],
        'distribution_under': distribution['under']['nonpush_stake_share'],
        'reason': 'shares_from_full_settlement_distribution',
    }
    for side in ('over', 'under'):
        adjusted[side] = distribution[side]['nonpush_stake_share']
        adjusted[side + '_raw'] = distribution[side]['win_stake']
    adjusted['probability_basis'] = 'nonpush_stake_share'
    adjusted['settlement_distribution'] = distribution
    adjusted['probability_consistency'] = audit
    return adjusted


def finalize_over_under_decision(
    self: OverUnderContext,
    *,
    over_under: Dict[str, Any],
    current_odds: Optional[Dict[str, Any]],
    league_code: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """复盘调权后复核出手资格；后处理只能撤销，不能复活已否决的出手。"""
    if not isinstance(over_under, dict) or not over_under.get('available'):
        return over_under, {'commit': False, 'reason': 'over_under_unavailable'}
    adjusted = self._synchronize_ou_distribution(over_under, stage='post_review')
    previous = over_under.get('conviction')
    previous = previous if isinstance(previous, dict) else {}
    final = self._assess_over_under_conviction(
        adjusted, current_odds, league_code=league_code,
    )
    final['post_review_check'] = True
    final['previous_commit'] = previous.get('commit')
    final['previous_reason'] = previous.get('reason')
    if adjusted.get('stakes_neutral'):
        final.update(commit=False, reason='stakes_neutral')
    elif not previous:
        final.update(commit=False, reason='missing_pre_review_conviction')
    elif previous.get('commit') is not True or adjusted.get('ou_neutral'):
        final.update(
            commit=False,
            reason=adjusted.get('neutral_reason') or previous.get('reason') or 'prior_ou_abstention',
        )
    elif final.get('model_side') is not None and previous.get('model_side') != final.get('model_side'):
        final.update(commit=False, reason='post_review_direction_changed')
    from domain.actuarial_calibration import totals_value
    value = totals_value(adjusted, (current_odds or {}).get('大小球') or {})
    adjusted['actuarial_value'] = value
    adjusted.pop('actuarial_candidate_pick', None)
    # 保存真实赛前冻结的模型候选供逐日验收；不会授权出手或冒充报价概率。
    raw_value = adjusted.get('unvalidated_model_value') or {}
    if league_code == 'premier_league' and raw_value.get('available'):
        raw_side = max(('over', 'under'), key=lambda s: raw_value[s]['expected_net_return'])
        if raw_value[raw_side]['expected_net_return'] > 0:
            adjusted['actuarial_candidate_pick'] = {
                'side': '大' if raw_side == 'over' else '小',
                'line': adjusted['line'], 'schema': 'actuarial_v1',
                'status': 'prematch_shadow_only', 'source': 'unvalidated_model_value',
            }
    if final.get('commit') and value.get('available'):
        candidate_side = final.get('model_side')
        if value.get(candidate_side, {}).get('expected_net_return', -1) > 0:
            adjusted['actuarial_candidate_pick'] = {
                'side': '大' if candidate_side == 'over' else '小',
                'line': adjusted['line'], 'schema': 'actuarial_v1',
                'status': 'prematch_shadow_only',
            }
    if league_code in {'premier_league', 'la_liga', 'serie_a', 'bundesliga', 'ligue_1'} and final.get('commit'):
        calibration = adjusted.get('actuarial_calibration') or {}
        if not value.get('available'):
            final.update(commit=False, reason=value.get('reason'))
        elif value.get(final.get('model_side'), {}).get('expected_net_return', -1) <= 0:
            final.update(commit=False, reason='nonpositive_same_line_expected_return')
        elif not calibration.get('applied'):
            final.update(commit=False, reason='unvalidated_ou_calibration')
        elif not calibration.get('gate', {}).get('trade_passed'):
            final.update(commit=False, reason='unvalidated_ou_trade_return')
    if not final.get('commit'):
        adjusted['ou_neutral'] = True
        adjusted['neutral_reason'] = final.get('reason') or 'low_ou_conviction'
        adjusted.pop('side', None)
    else:
        adjusted['side'] = '大' if final.get('model_side') == 'over' else '小'
    adjusted['conviction'] = final
    adjusted['line_up_over_reversal'] = bool(final.get('line_up_over_reversal'))
    adjusted['xg_conviction_gate'] = bool(final.get('xg_conviction_gate'))
    return adjusted, final


def _assess_over_under_conviction(
    self: OverUnderContext,
    over_under: Dict[str, Any],
    current_odds: Optional[Dict[str, Any]],
    league_code: Optional[str] = None,
) -> Dict[str, Any]:
    """大小球方向可信度闸门。

    复盘结论：单场大小球命中率仅 ~34%，且与模型置信度无相关——盘口微动噪声被当成了信号。
    因此默认不提交方向（转中性），仅当「模型边际足够」且「市场资金真实同向」时才落方向。
    关键：反向资金诱导（暗钱背离 ou_line_water_divergence）不计入同向证据，
    即便它把 over/under 推到某一侧，也不允许据此提交方向——只保留为展示标签。

    2026-07-07 世界杯 90 场复盘增强：**中性盘退让阈值**。盘口线在 2.25/2.5/2.75
    这一"进球均值附近的等价档"上，样本命中率仅 40%~65%，远低于极端档（≥3.5 或 ≤2.0）。
    对中性盘施加更高的 margin 门槛（0.15），把"预大边际 0.05"这种噪声一律转 push。

    2026-07-07 世界杯 90 场复盘增强：**高盘反打爆冷预警**。当盘口线 ≥ 3.25 且模型
    反打小球（`model_side='under'`），实测命中率仅 20%（5 场里错 4 场），
    属于「机构做高盘诱下」的经典陷阱。此时强制转 push，并在 reason 中标注
    `high_line_under_guard` 供网页渲染 ⚠️「高盘预小需谨慎」爆冷提示。

    2026-07-07 世界杯 91 场复盘增强：**升盘反打大球预警**。当盘口线上升 ≥ 0.25
    且模型预 under，实测 14 场里大球出现 9 场（64.3%），模型 under 命中率仅 35.7%。
    属于「机构升盘明面示强大球、暗面吸小球诱导」的经典诱盘手法。此时不改模型
    方向（仍走 always_neutral / high_line_under_guard 通道），仅在 conviction 中
    暴露 `line_up_over_reversal=True` 供网页渲染 ⚠️「升盘反打大球」爆冷提示。

    2026-07-09 世界杯 93 场闭式复算增强：**xG 破 push 闸门**（`xg_conviction_gate`）。
    基线 91 场无 push 命中率 54.84%，触发条件 `total_lambda ≥ 2.7 且 line ≥ 2.5 且模型预大`
    时 28 场命中率 64.29%（+9.45pp），限缩到 `line ≥ 2.75` 时 20 场命中率 65.00%
    （+10.16pp）。特别地，中盘 `line=2.75, tλ∈[2.7,3.0]` 区间 9 场命中 77.78%——
    属于世界杯 OU 模型漏报大球的**金矿区**。此闸门可以突破 `OU_ALWAYS_NEUTRAL` 全局
    push 兜底，把强 xG 信号场次重新落方向。UNDER 侧因样本仅 3 场，暂不启用。
    高端阈值 tλ ≥ 3.1 命中率反跌到 50%（陷阱区，让给 `high_line_under_guard` 处理）。
    """
    policy = self._resolve_ou_policy(league_code)
    over = self._to_float(over_under.get('over'))
    under = self._to_float(over_under.get('under'))
    if (
        over is None or under is None
        or not all(math.isfinite(p) and 0.0 <= p <= 1.0 for p in (over, under))
        or abs(over + under - 1.0) > 0.01
    ):
        return {'commit': False, 'reason': 'invalid_ou_probs', 'margin': None}
    margin = abs(over - under)
    model_side = 'over' if over >= under else 'under'
    market_signal = {}
    if self.postprocess_service:
        market_signal = self.postprocess_service.extract_over_under_market_signal(current_odds) or {}
    goal_pressure = str(market_signal.get('goal_pressure') or 'balanced')
    market_side = 'over' if goal_pressure == 'over' else 'under' if goal_pressure == 'under' else None
    reverse_money = bool(market_signal.get('ou_line_water_divergence'))
    market_agrees = (market_side == model_side)
    genuine_agree = market_agrees and not reverse_money
    # 中性盘退让：line ∈ {2.25, 2.5, 2.75} 需要更高的模型边际才能提交方向。
    line_val = self._to_float(over_under.get('line'))
    neutral_line = line_val is not None and abs(line_val - 2.5) <= 0.25
    min_conviction_margin = float(policy.get('min_conviction_margin', self.ou_min_conviction_margin))
    effective_min_margin = (
        max(min_conviction_margin, 0.15)
        if neutral_line
        else min_conviction_margin
    )
    # 高盘反打爆冷闸门：line ≥ 3.25 且模型预小，视为机构做高盘诱下陷阱。
    high_line_under_guard = bool(
        line_val is not None and line_val >= 3.25 and model_side == 'under'
    )
    # 升盘反打大球预警：盘口线上升 ≥ 0.25 且模型预 under → 91 场样本实际大球率 64.3%。
    # 此处仅识别不改方向（可能已被 always_neutral / high_line_under_guard 提前 push），
    # 但在网页渲染醒目预警 tag。
    initial_line = None
    market_block = over_under.get('market') if isinstance(over_under.get('market'), dict) else {}
    initial_block = market_block.get('initial') if isinstance(market_block.get('initial'), dict) else {}
    initial_line = self._to_float(initial_block.get('line'))
    line_delta = None
    if line_val is not None and initial_line is not None:
        line_delta = round(float(line_val) - float(initial_line), 3)
    line_up_over_reversal = bool(
        line_delta is not None and line_delta >= 0.25 and model_side == 'under'
    )
    # xG 破 push 闸门：世界杯 93 场闭式复算 → tλ≥2.7 且 line≥2.5 且模型预大 → 命中率 64.29%（+9.45pp）
    # 覆盖 OU_ALWAYS_NEUTRAL 全局 push，把 xG 信号强场重新落方向。仅世界杯启用。
    total_lambda_val = self._to_float(over_under.get('total_lambda'))
    xg_conviction_gate = bool(
        league_code == 'world_cup'
        and total_lambda_val is not None
        and line_val is not None
        and total_lambda_val >= 2.7
        and total_lambda_val < 3.1  # 避开 tλ≥3.1 陷阱区（命中率反跌到 50%）
        and line_val >= 2.5
        and line_val <= 3.0  # 让高盘 line≥3.25 走 high_line_under_guard 通道
        and model_side == 'over'
        and margin >= 0.02  # 极弱边际（几乎五五）不参与
    )
    if bool(policy.get('always_neutral', self.ou_always_neutral)):
        if xg_conviction_gate and not high_line_under_guard and not line_up_over_reversal:
            commit = True
            reason = 'xg_conviction_gate'
        else:
            commit = False
            reason = 'ou_neutral_policy'
    elif high_line_under_guard:
        commit = False
        reason = 'high_line_under_guard'
    else:
        commit = bool(margin >= effective_min_margin and genuine_agree)
        if commit:
            reason = 'committed'
        elif reverse_money and market_agrees:
            reason = 'reverse_money_only'
        elif margin < effective_min_margin:
            reason = 'neutral_line_low_margin' if neutral_line else 'low_margin'
        else:
            reason = 'no_market_corroboration'

    bundesliga_25_line_neutral_guard = bool(
        league_code == 'bundesliga'
        and commit
        and line_val is not None
        and abs(line_val - 2.5) < 1e-9
        and total_lambda_val is not None
        and abs(float(total_lambda_val) - 2.5) <= 0.7
        and margin <= 0.27
    )
    if bundesliga_25_line_neutral_guard:
        commit = False
        reason = 'bundesliga_25_line_neutral_guard'
    return {
        'commit': commit,
        'reason': reason,
        'margin': round(float(margin), 4),
        'model_side': model_side,
        'market_side': market_side,
        'reverse_money': reverse_money,
        'min_margin': effective_min_margin,
        'neutral_line': neutral_line,
        'high_line_under_guard': high_line_under_guard,
        'line_up_over_reversal': line_up_over_reversal,
        'line_delta': line_delta,
        'initial_line': initial_line,
        'xg_conviction_gate': xg_conviction_gate,
        'total_lambda': total_lambda_val,
    }


def apply_real_totals_outcome_adjustment(
    self: OverUnderContext,
    *,
    final_prob: Dict[str, float],
    current_odds: Optional[Dict[str, Any]],
    over_under: Optional[Dict[str, Any]],
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    diag: Dict[str, Any] = {'applied': False, 'source': 'real_market_over_under'}
    if not isinstance(final_prob, dict) or not isinstance(over_under, dict):
        diag['reason'] = 'missing_inputs'
        return final_prob, diag
    if not over_under.get('available'):
        diag['reason'] = str(over_under.get('reason') or 'over_under_unavailable')
        return final_prob, diag
    line_source = str(over_under.get('line_source') or '').strip()
    if line_source not in self.REAL_OU_LINE_SOURCES:
        diag['reason'] = f'unsupported_line_source:{line_source or "unknown"}'
        return final_prob, diag

    line = self._to_float(over_under.get('line'))
    over_prob = self._to_float(over_under.get('over'))
    under_prob = self._to_float(over_under.get('under'))
    if line is None or over_prob is None or under_prob is None:
        diag['reason'] = 'invalid_over_under_payload'
        return final_prob, diag

    final_totals = {}
    if isinstance(current_odds, dict):
        totals = current_odds.get('大小球')
        if isinstance(totals, dict) and isinstance(totals.get('final'), dict):
            final_totals = totals.get('final') or {}
    market_over_odds = self._to_float(final_totals.get('over'))
    market_under_odds = self._to_float(final_totals.get('under'))
    market_bias = 0.0
    if (
        isinstance(market_over_odds, float)
        and isinstance(market_under_odds, float)
        and market_over_odds > 1.01
        and market_under_odds > 1.01
    ):
        implied_over = 1.0 / market_over_odds
        implied_under = 1.0 / market_under_odds
        total_implied = implied_over + implied_under
        if total_implied > 0:
            market_bias = implied_under / total_implied - implied_over / total_implied

    model_bias = float(under_prob) - float(over_prob)
    combined_bias = model_bias * 0.65 + market_bias * 0.35
    if line <= 2.25:
        combined_bias += 0.025
    elif line <= 2.5 and combined_bias > 0:
        combined_bias += 0.01
    elif line >= 3.25 and combined_bias < 0:
        combined_bias -= 0.025
    elif line >= 3.0 and combined_bias < 0:
        combined_bias -= 0.01
    combined_bias = max(-0.18, min(0.18, combined_bias))

    draw_delta = max(-0.02, min(0.03, combined_bias * 0.18))
    # 相对 OU 盘线的大/小概率不等于绝对平局概率；此固定映射尚无
    # 同联赛逐日留出增益，保留诊断，禁止再次消费已进 λ 的同源盘口。
    diag.update({
        'reason': 'unvalidated_totals_draw_mapping',
        'line': round(float(line), 3),
        'combined_bias': round(float(combined_bias), 4),
        'candidate_draw_delta': round(float(draw_delta), 4),
        'market_decision': 'insufficient_evidence',
    })
    return final_prob, diag

