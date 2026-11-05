"""进球强度校准规则；状态与可覆写回调由 LambdaCalibContext 显式声明。"""

from __future__ import annotations
import math
import os
from domain.constants import resolve_home_advantage, resolve_rho
from domain.odds import build_market_context
from domain.league_strategies import LeagueStrategyRegistry
from domain.league_strategies.types import InferencePolicyContext, InferencePolicyResult
from models import DixonColesModel
from typing import Any, Dict, List, Optional, Tuple, Protocol, Callable


class LambdaCalibContext(Protocol):
    DRAW_PROMOTE_HA_GAP_MAX: float
    DRAW_PROMOTE_PROB_MIN: float
    EXPERIENCE_GATE_BLEND: float
    EXPERIENCE_GATE_DOMINANT_RATE: float
    EXPERIENCE_GATE_MIN_SAMPLES: int
    EXPERIENCE_GATE_TOP_K: int
    LAMBDA_BASE_ANCHOR_COST: float
    LAMBDA_BASE_ANCHOR_COST_BY_LEAGUE: Dict[str, float]
    LAMBDA_OU_ANCHOR_COST: float
    LAMBDA_OU_ANCHOR_COST_BY_LEAGUE: Dict[str, float]
    LAMBDA_RECENT_FORM_WEIGHT: float
    LAMBDA_RECENT_FORM_WEIGHT_BY_LEAGUE: Dict[str, float]
    LAMBDA_TOTAL_AVG_COST: float
    LAMBDA_TOTAL_BASE_COST: float
    LAMBDA_TOTAL_BASE_COST_BY_LEAGUE: Dict[str, float]
    MARKET_LAMBDA_CALIBRATION_LEAGUES: set
    XG_OVERHEAT_CONFIDENCE_SCALE: float
    XG_OVERHEAT_MARGIN_THRESHOLD: float
    _historical_ratings_diagnostic: Dict[str, Any]
    _parse_handicap_value: Callable[..., Any]
    _resolve_effective_rho: Callable[..., Any]
    _resolve_handicap_depth_confidence_policy: Callable[..., Any]
    _to_float: Callable[..., Any]
    detect_market_odds_anomaly: Callable[..., Any]
    league_config: Dict[str, Dict[str, Any]]
    league_ou_learning: Any
    profile_resolver: Any
    rating_service: Any


def _resolve_goal_baseline(
    *, configured_baseline: float, home_strength: Dict[str, Any],
    away_strength: Dict[str, Any], match_date: str,
) -> Tuple[float, Dict[str, Any]]:
    """攻防倍率与生成 λ 共用赛前联赛分母，避免归一化后换量纲。"""
    diag = {'applied': False, 'configured_per_team_baseline': configured_baseline,
            'history_cutoff_exclusive': str(match_date)[:10]}
    values = []
    for strength in (home_strength, away_strength):
        evidence = strength.get('attack_defense_evidence') or {}
        if evidence.get('source') != 'current_season_goals_shrunk':
            diag['reason'] = 'missing_dated_goal_factors'
            return configured_baseline, diag
        if (evidence.get('history_cutoff_exclusive') != str(match_date)[:10]
                or not evidence.get('latest_history_date')
                or evidence['latest_history_date'] >= str(match_date)[:10]):
            diag['reason'] = 'goal_factor_cutoff_mismatch'
            return configured_baseline, diag
        try:
            value = float(evidence.get('per_team_baseline'))
        except (ValueError, TypeError):
            value = 0.0
        if not math.isfinite(value) or value <= 0:
            diag['reason'] = 'invalid_goal_factor_baseline'
            return configured_baseline, diag
        values.append(value)
    if abs(values[0] - values[1]) > 1e-8:
        diag['reason'] = 'goal_factor_baseline_mismatch'
        return configured_baseline, diag
    diag.update(applied=True, source='current_season_goals_shrunk',
                per_team_baseline=values[0],
                history_cutoff_exclusive=str(match_date)[:10])
    return values[0], diag


def _resolve_home_advantage(self: LambdaCalibContext, league_code: str, home_team: str = "") -> float:
    """主场优势系数：联赛主客场制用 1.12；中立/弱主场赛事（友谊赛、世界杯、洲际杯赛）降低。

    友谊赛/国家队比赛常在中立或弱主场环境进行，固定 1.12 会让主队 λ 恒定虚高、
    比分恒为 X-1，因此这类赛事用接近中立的系数。世界杯为合办赛事，仅东道主
    （美/加/墨）作主队时享有弱主场优势，其余对阵按中立场地处理。
    """
    return resolve_home_advantage(league_code, home_team)


def _neutralize_home_advantage_on_level_handicap(
    self: LambdaCalibContext,
    home_advantage: float,
    asian_handicap: Optional[Dict[str, Any]],
) -> Tuple[float, Dict[str, Any]]:
    """平手盘（让球线≈0）时把主场优势系数向中性 1.0 收敛。

    先验依据：让球盘落在平手（handicap≈0）说明市场已判定两队无净主场优势，此时模型仍
    把联赛级主场优势（如英超 1.15、默认 1.12）乘进主队 λ 会系统性高估主胜——实证平手盘
    模型过度押主、主队几乎不 cover。这里按市场信号回撤该偏差（非拟合历史赛果）。

    - 阈值 LEVEL_HANDICAP_HA_THRESHOLD（默认 0.125）：|终盘让球线|≤阈值视为平手盘；
    - 强度 LEVEL_HANDICAP_HA_BLEND（默认 1.0）：向 1.0 收敛的比例，1.0=完全中性、0.0=不动；
    - 仅对高于中性（>1.0）的主场优势生效；平手盘信号缺失时原样返回（零回归）。
    """
    diag: Dict[str, Any] = {'applied': False}
    try:
        threshold = float(os.getenv('LEVEL_HANDICAP_HA_THRESHOLD', '0.125'))
    except (TypeError, ValueError):
        threshold = 0.125
    try:
        blend = float(os.getenv('LEVEL_HANDICAP_HA_BLEND', '1.0'))
    except (TypeError, ValueError):
        blend = 1.0
    blend = max(0.0, min(1.0, blend))
    if blend <= 0.0 or float(home_advantage) <= 1.0 + 1e-9:
        return home_advantage, diag
    if not isinstance(asian_handicap, dict):
        return home_advantage, diag

    final = asian_handicap.get('final') if isinstance(asian_handicap.get('final'), dict) else {}
    consensus = asian_handicap.get('consensus') if isinstance(asian_handicap.get('consensus'), dict) else {}
    hcp = None
    for key in ('handicap', 'handicap_value', '盘口值', 'handicap_text', '盘口'):
        if key in final and final[key] not in (None, ''):
            hcp = self._parse_handicap_value(final[key])
            if hcp is not None:
                break
    if hcp is None and consensus.get('final_handicap') not in (None, ''):
        hcp = self._parse_handicap_value(consensus.get('final_handicap'))
    if hcp is None or abs(hcp) > threshold + 1e-9:
        return home_advantage, diag

    neutralized = float(home_advantage) * (1.0 - blend) + 1.0 * blend
    diag = {
        'applied': True,
        'reason': 'level_handicap_market_no_home_edge',
        'final_handicap': round(float(hcp), 4),
        'threshold': threshold,
        'blend': blend,
        'home_advantage_before': round(float(home_advantage), 4),
        'home_advantage_after': round(float(neutralized), 4),
    }
    return float(neutralized), diag


def _resolve_historical_ratings(
    self: LambdaCalibContext,
    league_code: str,
    home_team: str,
    away_team: str,
    match_date: Optional[str] = None,
) -> Optional[Dict[str, Dict[str, float]]]:
    """组装持久化的历史 ELO/Glicko 评分供模型融合使用。

    - 无 rating_service 或某队无历史记录时返回 None，让模型融合回退到 strength 派生值（SoT 零回归）；
    - 仅当两队都有历史评分时才下发，避免一队历史/一队派生的混合口径。
    """
    self._historical_ratings_diagnostic = {
        'source': 'strength_seed', 'cutoff_exclusive': match_date,
        'reason': 'ratings_unavailable',
    }
    if self.rating_service is None:
        return None
    try:
        if match_date:
            # The live ratings bank has no historical snapshots. Reject future,
            # same-day and undated contributions rather than backdating it.
            bank = self.rating_service.store.load()
            processed = bank.get('_processed_matches') or {}
            if not isinstance(processed, dict) or not processed or any(
                not isinstance(day, str) or day[:10] >= match_date[:10]
                for day in processed.values()
            ):
                self._historical_ratings_diagnostic['reason'] = 'undated_or_future_rating_contributions'
                return None
            from datetime import date
            date.fromisoformat(match_date[:10])
            for day in processed.values():
                date.fromisoformat(day[:10])
            for team in (home_team, away_team):
                entry = (bank.get(league_code) or {}).get(team) or {}
                latest = entry.get('updated')
                if not isinstance(latest, str) or not latest or latest[:10] >= match_date[:10]:
                    self._historical_ratings_diagnostic['reason'] = 'missing_or_future_team_rating_date'
                    return None
                date.fromisoformat(latest[:10])
        home_hist = self.rating_service.get_ratings(league_code, home_team)
        away_hist = self.rating_service.get_ratings(league_code, away_team)
    except Exception as exc:
        self._historical_ratings_diagnostic['reason'] = 'invalid_rating_provenance'
        self._historical_ratings_diagnostic['error'] = str(exc)
        return None
    if not home_hist or not away_hist:
        return None
    self._historical_ratings_diagnostic.update(source='persistent_ratings', reason='prior_dates_only')
    return {'home': home_hist, 'away': away_hist}


def _apply_recent_form_lambda(
    self: LambdaCalibContext,
    *,
    league_code: str,
    base_home_lambda: float,
    base_away_lambda: float,
    per_team_baseline: float,
    home_advantage: float,
    analysis_context: Dict[str, Any],
    match_date: Optional[str] = None,
) -> Tuple[float, float, Dict[str, Any]]:
    """用近期 gf5/ga5 派生的 λ 与静态队力 λ 融合，注入近期攻防趋势。

    近期 λ 直觉：主队近期进攻(home_gf5) × 客队近期防守(away_ga5)，
    除以联赛单队进球基准做量纲归一，得到「近期强度比」，再乘回 per_team_baseline。
      recent_home_λ = (home_gf5 / baseline) * (away_ga5 / baseline) * baseline * home_adv
                    = home_gf5 * away_ga5 / baseline * home_adv
    与静态 λ 按 w 线性融合：base = (1-w)*static + w*recent。
    w=0 或数据缺失时原样返回（零行为变化）。计算的是 base λ（校准/scale 之前）。
    """
    diag: Dict[str, Any] = {'applied': False}
    ctx = analysis_context if isinstance(analysis_context, dict) else {}
    cutoff = str(match_date or ctx.get('as_of_date') or '')[:10]
    # 正式链采用 chronological_ewma_v2；不把 EWMA 冒称五场算术均值。
    # 有截止日时仅接受上游已验证且逐场日期严格早于截止日的特征。
    ewma = ctx.get('ewma_form') or {}
    if cutoff and ewma:
        try:
            from datetime import date
            date.fromisoformat(cutoff)
            mapped = {}
            for side in ('home', 'away'):
                form = ewma[side]
                history = form['recent_matches']
                if (not form.get('available') or not history
                        or form.get('history_cutoff_exclusive') != cutoff
                        or any(date.fromisoformat(row['date']) >= date.fromisoformat(cutoff)
                               for row in history)):
                    raise ValueError('unverified_recent_cutoff')
                values = [float(form['ewma'][key]) for key in ('gf_5', 'ga_5')]
                if any(not math.isfinite(v) or v < 0 for v in values):
                    raise ValueError('invalid_recent_signal')
                mapped.update({
                    f'{side}_gf5': values[0], f'{side}_ga5': values[1],
                    f'{side}_recent_sample': min(int(form['windows']['n5']), len(history)),
                })
            ctx = {**ctx, **mapped}
            diag.update(source='chronological_ewma_v2', history_cutoff_exclusive=cutoff)
        except (KeyError, TypeError, ValueError):
            diag['reason'] = 'unverified_recent_cutoff'
            return base_home_lambda, base_away_lambda, diag
    elif cutoff:
        diag['reason'] = 'missing_dated_recent_signals'
        return base_home_lambda, base_away_lambda, diag
    policy = ctx.get('league_strategy_policy') if isinstance(ctx.get('league_strategy_policy'), dict) else {}
    weight = float(
        policy.get('recent_form_weight')
        if policy.get('recent_form_weight') is not None
        else self.LAMBDA_RECENT_FORM_WEIGHT_BY_LEAGUE.get(league_code, self.LAMBDA_RECENT_FORM_WEIGHT)
    )
    diag['weight'] = round(weight, 4)
    if weight <= 0.0:
        diag['reason'] = 'weight_zero'
        return base_home_lambda, base_away_lambda, diag
    home_gf5 = self._to_float(ctx.get('home_gf5'))
    home_ga5 = self._to_float(ctx.get('home_ga5'))
    away_gf5 = self._to_float(ctx.get('away_gf5'))
    away_ga5 = self._to_float(ctx.get('away_ga5'))
    if (None in (home_gf5, home_ga5, away_gf5, away_ga5)
            or any(not math.isfinite(v) or v < 0 for v in
                   (home_gf5, home_ga5, away_gf5, away_ga5) if v is not None)):
        diag['reason'] = 'missing_recent_signals'
        return base_home_lambda, base_away_lambda, diag
    baseline = max(0.4, float(per_team_baseline))
    # 样本不足时按比例缩权，避免 1~2 场噪声主导 λ。
    sample = min(
        int(ctx.get('home_recent_sample') or 0),
        int(ctx.get('away_recent_sample') or 0),
    )
    if sample < 3:
        diag['reason'] = 'insufficient_sample'
        diag['sample'] = sample
        return base_home_lambda, base_away_lambda, diag
    sample_scale = min(1.0, sample / 5.0)
    eff_w = weight * sample_scale

    recent_home = float(home_gf5) * float(away_ga5) / baseline * float(home_advantage)
    recent_away = float(away_gf5) * float(home_ga5) / baseline
    # 下限保护 + 与静态 λ 同量级夹逼（近期 λ 不超过静态 λ 的 2 倍，防狂潮/惨案样本拉飞）。
    recent_home = max(0.15, min(recent_home, base_home_lambda * 2.0))
    recent_away = max(0.15, min(recent_away, base_away_lambda * 2.0))

    fused_home = (1.0 - eff_w) * base_home_lambda + eff_w * recent_home
    fused_away = (1.0 - eff_w) * base_away_lambda + eff_w * recent_away
    diag.update({
        'applied': True,
        'effective_weight': round(eff_w, 4),
        'sample': sample,
        'recent_lambda': {'home': round(recent_home, 3), 'away': round(recent_away, 3)},
        'static_lambda': {'home': round(float(base_home_lambda), 3), 'away': round(float(base_away_lambda), 3)},
        'fused_lambda': {'home': round(fused_home, 3), 'away': round(fused_away, 3)},
        'recent_inputs': {
            'home_gf5': home_gf5, 'home_ga5': home_ga5,
            'away_gf5': away_gf5, 'away_ga5': away_ga5,
        },
    })
    return float(fused_home), float(fused_away), diag


def _resolve_league_strategy_policy(
    self: LambdaCalibContext,
    *,
    league_code: str,
    analysis_context: Dict[str, Any],
    current_odds: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    market_context = build_market_context(
        current_odds=current_odds,
        analysis_context=analysis_context,
        to_float=self._to_float,
    )
    resolved_profile = self.profile_resolver.resolve(league_code)
    profile_override = analysis_context.get('league_model_profile_override') if isinstance(analysis_context.get('league_model_profile_override'), dict) else {}
    if profile_override:
        merged_profile = dict(resolved_profile)
        merged_profile.update(profile_override)
        merged_profile['league_code'] = league_code
        if not str(merged_profile.get('profile_id') or '').strip():
            merged_profile['profile_id'] = str(resolved_profile.get('profile_id') or f'{league_code}_override')
        if not str(merged_profile.get('strategy_family') or '').strip():
            merged_profile['strategy_family'] = str(resolved_profile.get('strategy_family') or 'standard')
        resolved_profile = merged_profile
    base_recent = float(
        resolved_profile.get('lambda_recent_form_weight')
        if resolved_profile.get('lambda_recent_form_weight') is not None
        else self.LAMBDA_RECENT_FORM_WEIGHT_BY_LEAGUE.get(league_code, self.LAMBDA_RECENT_FORM_WEIGHT)
    )
    score_distribution_profile = resolved_profile.get('score_distribution_profile') if isinstance(resolved_profile.get('score_distribution_profile'), dict) else {}
    policy: Dict[str, Any] = {
        'enabled': league_code in set(LeagueStrategyRegistry.all_codes()),
        'league_code': league_code,
        'profile_id': str(resolved_profile.get('profile_id') or ''),
        'profile_version': int(resolved_profile.get('profile_version') or 1),
        'strategy_family': str(resolved_profile.get('strategy_family') or 'standard'),
        'score_distribution_profile': dict(score_distribution_profile),
        'asian_line': market_context.get('asian_line'),
        'asian_line_bucket': market_context.get('asian_line_bucket'),
        'handicap_depth_bucket': str(market_context.get('handicap_depth_bucket') or 'unknown'),
        'handicap_bucket_label': str(market_context.get('handicap_bucket_label') or '缺失'),
        'recent_form_weight': min(base_recent, 0.28),
        'xg_blend_weight': resolved_profile.get('xg_strength_weight'),
        'rho_override': resolved_profile.get('rho_override'),
        'calibration_rho_override': resolved_profile.get('calibration_rho_override'),
        'score_rho_override': resolved_profile.get('score_rho_override'),
        'score_rescale_mode': str(resolved_profile.get('score_rescale_mode') or 'current'),
        'experience_gate_top_k': int(self.EXPERIENCE_GATE_TOP_K),
        'experience_gate_min_samples': int(self.EXPERIENCE_GATE_MIN_SAMPLES),
        'experience_gate_dominant_rate': float(self.EXPERIENCE_GATE_DOMINANT_RATE),
        'experience_gate_blend': float(self.EXPERIENCE_GATE_BLEND),
        'draw_promote_prob_min': float(self.DRAW_PROMOTE_PROB_MIN),
        'draw_promote_ha_gap_max': float(self.DRAW_PROMOTE_HA_GAP_MAX),
        'xg_overheat_margin_threshold': float(self.XG_OVERHEAT_MARGIN_THRESHOLD),
        'xg_overheat_confidence_scale': float(self.XG_OVERHEAT_CONFIDENCE_SCALE),
        'draw_retention_cap': None,
        'draw_retention_trim_max': None,
        'draw_bias_dampen': 0.0,
    }
    depth_bucket = policy['handicap_depth_bucket']
    policy.update(self._resolve_handicap_depth_confidence_policy(league_code, depth_bucket))
    strategy = LeagueStrategyRegistry.get(league_code)
    context = InferencePolicyContext(
        league_code=league_code,
        analysis_context=analysis_context,
        current_odds=current_odds,
        profile=resolved_profile,
        market_context=market_context,
        base_recent_form_weight=base_recent,
    )

    def fallback(ctx: InferencePolicyContext) -> InferencePolicyResult:
        return InferencePolicyResult(
            policy=dict(policy),
            diag={
                'owner': 'shared',
                'phase': 'fallback',
            },
        )

    result = strategy.build_inference_policy(context, fallback=fallback)
    return dict(result.policy or policy)


def _resolve_effective_rho(
    league_code: str,
    league_strategy_policy: Optional[Dict[str, Any]] = None,
    *,
    stage: str = 'score',
) -> float:
    policy = league_strategy_policy if isinstance(league_strategy_policy, dict) else {}
    stage_override_key = 'calibration_rho_override' if stage == 'calibration' else 'score_rho_override'
    override = policy.get(stage_override_key)
    try:
        if override not in (None, ''):
            return float(override)
    except (TypeError, ValueError):
        pass
    override = policy.get('rho_override')
    try:
        if override not in (None, ''):
            return float(override)
    except (TypeError, ValueError):
        pass
    return resolve_rho(league_code)


def calibrate_lambdas_from_market(
    self: LambdaCalibContext,
    league_code: str,
    base_home_lambda: float,
    base_away_lambda: float,
    european_odds: Optional[Dict[str, Any]],
    asian_handicap: Optional[Dict[str, Any]] = None,
    market_total_anchor: Optional[float] = None,
    league_strategy_policy: Optional[Dict[str, Any]] = None,
) -> Tuple[float, float, Dict[str, Any]]:
    diag: Dict[str, Any] = {'applied': False}
    # 联赛级门控：欧赔 1X2 + OU 总进球锚 → λ 的市场校准只对经 185 场回测证实净收益的
    # 联赛开启（意甲/德甲）。白名单外联赛（英超/法甲既有调参在「校准失效」前提下拟合、
    # world_cup 等未回测项）一律回退 base λ，保证零回归。见 inference.py 白名单注释。
    allowed = getattr(self, 'MARKET_LAMBDA_CALIBRATION_LEAGUES', None)
    if allowed is not None and league_code not in allowed:
        diag['reason'] = 'league_not_in_calibration_whitelist'
        return base_home_lambda, base_away_lambda, diag
    if not isinstance(european_odds, dict):
        return base_home_lambda, base_away_lambda, diag
    final = european_odds.get('final')
    if not isinstance(final, dict):
        return base_home_lambda, base_away_lambda, diag
    oh = self._to_float(final.get('home'))
    od = self._to_float(final.get('draw'))
    oa = self._to_float(final.get('away'))
    if not oh or not od or not oa or min(oh, od, oa) <= 1.01:
        return base_home_lambda, base_away_lambda, diag

    anomaly_diag = self.detect_market_odds_anomaly(
        league_code=league_code,
        european_odds=european_odds,
        asian_handicap=asian_handicap,
        base_home_lambda=base_home_lambda,
        base_away_lambda=base_away_lambda,
    )
    diag['odds_anomaly'] = anomaly_diag
    weight = float(anomaly_diag.get('calibration_weight') or 1.0)
    if anomaly_diag.get('level') == 'high':
        diag.update({'applied': False, 'reason': 'market_odds_anomaly_high', 'kept_base_lambda': {'home': round(float(base_home_lambda), 3), 'away': round(float(base_away_lambda), 3), 'total': round(float(base_home_lambda + base_away_lambda), 3)}})
        return base_home_lambda, base_away_lambda, diag

    ph = 1.0 / oh
    pd = 1.0 / od
    pa = 1.0 / oa
    total = ph + pd + pa
    ph, pd, pa = ph / total, pd / total, pa / total

    dc = DixonColesModel(rho=self._resolve_effective_rho(league_code, league_strategy_policy, stage='calibration'))
    league_avg = float(self.league_config.get(league_code, {}).get('avg_goals') or 2.6)
    base_total = max(0.8, float(base_home_lambda) + float(base_away_lambda))
    # 队力基准锚权重：默认 0.08，world_cup 等 FIFA 兜底联赛可在 BY_LEAGUE 调低，
    # 让市场 OU 总进球锚更有话语权（不过度被偏低的兜底队力拽回）。
    base_anchor_w = float(self.LAMBDA_BASE_ANCHOR_COST_BY_LEAGUE.get(league_code, self.LAMBDA_BASE_ANCHOR_COST))
    # cost_total 的两项拉力权重：往联赛均值拉(avg) + 往队力基准总量拉(base)。
    # world_cup 等兜底队力联赛可在 BY_LEAGUE 削弱 base 项，避免偏低 base_total 按住 λ。
    total_avg_w = float(self.LAMBDA_TOTAL_AVG_COST)
    total_base_w = float(self.LAMBDA_TOTAL_BASE_COST_BY_LEAGUE.get(league_code, self.LAMBDA_TOTAL_BASE_COST))
    # OU 锚权重：默认 0.10，world_cup 在 BY_LEAGUE 提到 0.30（市场大小球是最可信的进球量级信号）。
    anchor_w = float(self.LAMBDA_OU_ANCHOR_COST_BY_LEAGUE.get(league_code, self.LAMBDA_OU_ANCHOR_COST))
    # 大小球盘口反解的市场总进球锚：仅在落入合理量级时启用，避免脏盘把 λ 拉飞。
    anchor_total: Optional[float] = None
    if market_total_anchor is not None:
        try:
            cand = float(market_total_anchor)
            if 0.8 <= cand <= 6.0:
                anchor_total = cand
        except (TypeError, ValueError):
            anchor_total = None
    best = None
    best_cost = 1e9
    total_min = max(1.2, league_avg - 0.8)
    total_max = min(5.2, league_avg + 1.6)
    # 锚定的市场总进球可能落在默认网格之外（如盘口 3.5 而联赛均值 2.6），
    # 适度放宽上下界以容纳锚点，否则会被网格边界截断、锚定失效。
    if anchor_total is not None:
        total_min = min(total_min, max(0.8, anchor_total - 0.4))
        total_max = max(total_max, min(6.0, anchor_total + 0.4))
    for total_tick in range(int(total_min * 20), int(total_max * 20) + 1):
        total_goals = total_tick / 20.0
        for share_tick in range(20, 81, 2):
            share = share_tick / 100.0
            hl = max(0.15, total_goals * share)
            al = max(0.15, total_goals * (1 - share))
            probs = dc.predict_with_dixon_coles(hl, al)
            cost_prob = (probs['home_win'] - ph) ** 2 + (probs['draw'] - pd) ** 2 + (probs['away_win'] - pa) ** 2
            cost_base = base_anchor_w * ((hl - base_home_lambda) ** 2 + (al - base_away_lambda) ** 2)
            cost_total = total_avg_w * (total_goals - league_avg) ** 2 + total_base_w * (total_goals - base_total) ** 2
            cost_anchor = 0.0
            if anchor_total is not None:
                cost_anchor = anchor_w * (total_goals - anchor_total) ** 2
            cost = cost_prob + cost_base + cost_total + cost_anchor
            if cost < best_cost:
                best_cost = cost
                best = (hl, al, probs)
    if not best:
        return base_home_lambda, base_away_lambda, diag

    hl, al, probs = best
    if weight < 0.999:
        hl = float(base_home_lambda) * (1.0 - weight) + float(hl) * weight
        al = float(base_away_lambda) * (1.0 - weight) + float(al) * weight
        probs = dc.predict_with_dixon_coles(hl, al)
    diag = {
        'applied': True,
        'source': 'euro_final_1x2',
        'odds_final': {'home': oh, 'draw': od, 'away': oa},
        'implied_probs': {'home': round(ph, 4), 'draw': round(pd, 4), 'away': round(pa, 4)},
        'model_probs': {'home': round(float(probs['home_win']), 4), 'draw': round(float(probs['draw']), 4), 'away': round(float(probs['away_win']), 4)},
        'lambda_base': {'home': round(float(base_home_lambda), 3), 'away': round(float(base_away_lambda), 3), 'total': round(float(base_total), 3)},
        'lambda_calibrated': {'home': round(float(hl), 3), 'away': round(float(al), 3), 'total': round(float(hl + al), 3)},
        'cost': round(float(best_cost), 6),
        'odds_anomaly': anomaly_diag,
        'blend_weight': round(weight, 4),
        'market_total_anchor': round(float(anchor_total), 4) if anchor_total is not None else None,
    }
    return float(hl), float(al), diag


def apply_league_ou_learning(
    self: LambdaCalibContext,
    league_code: str,
    match_date: str,
    home_team: str,
    away_team: str,
    home_lambda: float,
    away_lambda: float,
    strength_diff: float,
    suppress_over_uplift: bool = False,
    stage_context: Optional[Dict[str, Any]] = None,
) -> Tuple[float, float, Dict[str, Any]]:
    learning = self.league_ou_learning.get_recent_learning(league_code=league_code, match_date=match_date)
    stage = stage_context if isinstance(stage_context, dict) else {}
    stage_bucket = str(stage.get('world_cup_stage_bucket') or '').strip()
    stakes_distortion = bool(stage.get('stakes_distortion'))
    diag: Dict[str, Any] = {
        'applied': False,
        'league_code': league_code,
        'home_team': home_team,
        'away_team': away_team,
        'learning': learning,
        'stage_bucket': stage_bucket,
        'stakes_distortion': stakes_distortion,
    }
    if not learning.get('available'):
        diag['reason'] = learning.get('reason', 'unavailable')
        return home_lambda, away_lambda, diag
    sample_size = int(learning.get('sample_size', 0) or 0)
    if sample_size < self.league_ou_learning.MIN_SAMPLE_SIZE:
        diag['reason'] = f'sample_size<{self.league_ou_learning.MIN_SAMPLE_SIZE}'
        return home_lambda, away_lambda, diag
    base_total = max(0.6, float(home_lambda) + float(away_lambda))
    league_avg = float(self.league_config.get(league_code, {}).get('avg_goals') or 2.6)
    recent_avg = float(learning.get('avg_goals') or league_avg)
    over25_rate = float(learning.get('over25_rate') or 0.0)
    over35_rate = float(learning.get('over35_rate') or 0.0)
    btts_rate = float(learning.get('btts_rate') or 0.0)
    clean_sheet_rate = float(learning.get('clean_sheet_rate') or 0.0)
    sample_weight = min(0.22, 0.08 + sample_size * 0.008)
    target_total = base_total * (1.0 - sample_weight) + recent_avg * sample_weight
    # 小球侧底水否决：市场已明确「钱压小球」时，不允许联赛学习层把 λ 往上 blend，
    # 也禁用 over 系的 total_scale 加成，只保留向下修正。
    if suppress_over_uplift and recent_avg > base_total:
        target_total = base_total
    world_cup_over_uplift_guard = bool(
        league_code == 'world_cup' and (stage_bucket in {'group_md3', 'knockout'} or stakes_distortion)
    )
    total_scale = 1.0
    signals: List[str] = []
    if over25_rate >= 0.60:
        if world_cup_over_uplift_guard:
            signals.append('world_cup_stage_blocks_high_over25')
        else:
            total_scale += 0.04
            signals.append('high_over25')
    elif over25_rate <= 0.35:
        total_scale -= 0.04
        signals.append('low_over25')
    if over35_rate >= 0.30:
        if world_cup_over_uplift_guard:
            signals.append('world_cup_stage_blocks_high_over35')
        else:
            total_scale += 0.02
            signals.append('high_over35')
    elif over35_rate <= 0.12:
        total_scale -= 0.02
        signals.append('low_over35')
    if world_cup_over_uplift_guard and target_total > base_total:
        target_total = base_total
        signals.append('world_cup_stage_blocks_target_total_uplift')
    if suppress_over_uplift:
        total_scale = min(total_scale, 1.0)
        signals.append('under_low_water_veto')
    target_total *= total_scale
    target_total = max(0.8, min(4.2, target_total))
    current_share = float(home_lambda) / base_total if base_total > 0 else 0.5
    adjusted_share = current_share
    if btts_rate >= 0.65 and abs(strength_diff) <= 18:
        adjusted_share = 0.5 + (current_share - 0.5) * 0.88
        signals.append('high_btts_balance')
    elif clean_sheet_rate >= 0.55 and abs(strength_diff) >= 12:
        adjusted_share = 0.5 + (current_share - 0.5) * 1.08
        signals.append('high_clean_sheet_skew')
    adjusted_share = max(0.18, min(0.82, adjusted_share))
    new_home_lambda = max(0.15, target_total * adjusted_share)
    new_away_lambda = max(0.15, target_total * (1.0 - adjusted_share))
    diag.update({
        'applied': True,
        'signals': signals,
        'sample_size': sample_size,
        'base_lambda': {'home': round(float(home_lambda), 3), 'away': round(float(away_lambda), 3), 'total': round(base_total, 3)},
        'adjusted_lambda': {'home': round(float(new_home_lambda), 3), 'away': round(float(new_away_lambda), 3), 'total': round(float(new_home_lambda + new_away_lambda), 3)},
        'league_avg_goals': round(league_avg, 3),
        'recent_avg_goals': round(recent_avg, 3),
        'over25_rate': round(over25_rate, 4),
        'over35_rate': round(over35_rate, 4),
        'btts_rate': round(btts_rate, 4),
        'clean_sheet_rate': round(clean_sheet_rate, 4),
        'sample_weight': round(sample_weight, 4),
        'target_total_scale': round(total_scale, 4),
    })
    return new_home_lambda, new_away_lambda, diag

