"""推理准备阶段：显式比赛输入、球队情报与进球基线，不持久化结论。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class MatchStageInputs:
    home_team: str
    away_team: str
    league_code: str
    match_date: str
    current_odds: Optional[Dict[str, Any]]
    analysis_context: Dict[str, Any]
    realtime: Dict[str, Any]


@dataclass(frozen=True)
class TeamPreparation:
    applied_weights: Dict[str, Any]
    league_strategy_policy: Dict[str, Any]
    home_strength: Dict[str, Any]
    away_strength: Dict[str, Any]
    match_intelligence: Dict[str, Any]
    strength_diff: float
    strength_quality: str
    asian_handicap: Optional[Dict[str, Any]]
    european_odds: Optional[Dict[str, Any]]
    league_avg_goals: float
    home_form: int
    away_form: int
    home_motivation: float
    away_motivation: float


@dataclass(frozen=True)
class GoalBaseline:
    per_team_baseline: float
    venue_baseline: float
    home_advantage: float
    base_home_lambda: float
    base_away_lambda: float


def prepare_teams(service, inputs: MatchStageInputs) -> TeamPreparation:
    """依赖由编排器注入；只更新本场 context，保持旧调用与降级顺序。"""
    home_team, away_team = inputs.home_team, inputs.away_team
    league_code, match_date = inputs.league_code, inputs.match_date
    current_odds = inputs.current_odds
    analysis_context, realtime = inputs.analysis_context, inputs.realtime
    applied_weights = service.apply_dynamic_weights(league_code, match_date=match_date)
    league_strategy_policy = service._resolve_league_strategy_policy(
        league_code=league_code,
        analysis_context=analysis_context,
        current_odds=current_odds,
    )
    realtime['context_applied']['league_strategy_policy'] = league_strategy_policy
    analysis_context['league_strategy_policy'] = league_strategy_policy
    team_strength_kwargs = {
        'match_date': match_date,
        'xg_blend_weight_override': league_strategy_policy.get('xg_blend_weight'),
    }
    # MatchID 对应的预计缺阵名单沿原队力接口消费，不重标来源资格。
    _lineup = current_odds.get('阵容') if isinstance(current_odds, dict) else None
    _home_injuries = _lineup.get('home_injuries') if isinstance(_lineup, dict) else None
    _away_injuries = _lineup.get('away_injuries') if isinstance(_lineup, dict) else None
    _home_squad_val = _lineup.get('home_squad_value_wan') if isinstance(_lineup, dict) else None
    _away_squad_val = _lineup.get('away_squad_value_wan') if isinstance(_lineup, dict) else None
    try:
        home_strength = service.team_manager.analyze_team_strength(
            league_code,
            home_team,
            okooo_injuries=_home_injuries,
            okooo_squad_value_wan=_home_squad_val,
            **team_strength_kwargs,
        )
        away_strength = service.team_manager.analyze_team_strength(
            league_code,
            away_team,
            okooo_injuries=_away_injuries,
            okooo_squad_value_wan=_away_squad_val,
            **team_strength_kwargs,
        )
    except TypeError as exc:
        if not any(tok in str(exc) for tok in (
            'xg_blend_weight_override', 'okooo_injuries', 'okooo_squad_value_wan'
        )):
            raise
        home_strength = service.team_manager.analyze_team_strength(
            league_code, home_team, match_date=match_date,
        )
        away_strength = service.team_manager.analyze_team_strength(
            league_code, away_team, match_date=match_date,
        )
    target = analysis_context.get("native_strength_target") or {}
    if target:
        from domain.feature_registry import resolve_native_strengths
        from storage.revisions import RevisionRepository
        manifest = analysis_context.get("model_manifest") or {}
        native = resolve_native_strengths(
            RevisionRepository(service.base_dir), fixture_id=target.get("fixture_id"),
            fixture_record_id=target.get("fixture_record_id"), league=league_code,
            as_of=analysis_context["run_as_of"], cutoff_date=match_date,
            provider_version=manifest.get("input_schema", "unknown"),
            evidence=analysis_context.get("feature_evidence"))
        analysis_context["native_strength_consumption_gate"] = {
            "passed": native["passed"], "errors": native["errors"],
            "snapshot_hash": native["snapshot"]["snapshot_hash"]}
        if native["passed"]:
            for side, strength in (("home", home_strength), ("away", away_strength)):
                for name in ("attack", "defense"):
                    strength[name] = native["values"][side + "_" + name]
                strength["attack_defense_source"] = "native_league_xg_rate_v1"
            analysis_context["feature_evidence"] = native["references"]
    market_policy = service.market_policy_resolver.apply_match_context(
        league_code=league_code,
        home_team=home_team,
        away_team=away_team,
        handicap_bucket=str(league_strategy_policy.get('handicap_bucket_label') or '缺失'),
        match_date=match_date,
        home_strength=home_strength,
        away_strength=away_strength,
        dynamic_context=(
            analysis_context.get('dynamic_team_tiers')
            if isinstance(analysis_context.get('dynamic_team_tiers'), dict)
            else None
        ),
    )
    realtime['context_applied']['market_specialization'] = market_policy
    analysis_context['market_specialization'] = market_policy
    match_intelligence = service.match_intelligence_engine._build_match_intelligence(
        league_code=league_code,
        home_team=home_team,
        away_team=away_team,
        match_date=match_date,
        analysis_context=analysis_context,
        current_odds=current_odds,
        home_strength=home_strength,
        away_strength=away_strength,
    )
    realtime['context_applied']['match_intelligence'] = {
        'available': bool(match_intelligence.get('available')),
        'signals': match_intelligence.get('signals', []),
        'market_signals': (match_intelligence.get('market', {}) or {}).get('signals', []),
        'new_season_dynamic_profile': match_intelligence.get('new_season_dynamic_profile'),
    }
    try:
        motivation = match_intelligence.get('motivation') if isinstance(match_intelligence, dict) else {}
        if 'home_motivation' not in analysis_context and isinstance(motivation, dict):
            suggested_scores = motivation.get('suggested_scores') or {}
            if suggested_scores.get('home') is not None:
                analysis_context['home_motivation'] = float(suggested_scores['home'])
            if suggested_scores.get('away') is not None:
                analysis_context['away_motivation'] = float(suggested_scores['away'])
        h2h_context = match_intelligence.get('head_to_head') if isinstance(match_intelligence, dict) else {}
        if isinstance(h2h_context, dict) and h2h_context.get('available'):
            analysis_context.setdefault('h2h_home_wins', int(h2h_context.get('home_wins', 0)))
            analysis_context.setdefault('h2h_away_wins', int(h2h_context.get('away_wins', 0)))
            analysis_context.setdefault('h2h_draws', int(h2h_context.get('draws', 0)))
    except Exception as exc:
        realtime['context_applied']['match_intelligence_bind_error'] = str(exc)
    strength_diff = home_strength['strength'] - away_strength['strength']
    sources = {home_strength.get('strength_source', 'real'), away_strength.get('strength_source', 'real')}
    if 'flat_default' in sources:
        strength_quality = 'flat'
    elif 'national_fallback' in sources:
        strength_quality = 'fallback'
    else:
        strength_quality = 'real'
    realtime['context_applied']['strength_quality'] = strength_quality
    asian_handicap = current_odds.get('亚值') if isinstance(current_odds, dict) else None
    european_odds = current_odds.get('欧赔') if isinstance(current_odds, dict) else None
    league_avg_goals = service.league_config[league_code]['avg_goals']
    home_form = int(analysis_context.get('home_form', 3))
    away_form = int(analysis_context.get('away_form', 3))
    home_motivation = float(analysis_context.get('home_motivation', 75))
    away_motivation = float(analysis_context.get('away_motivation', 75))
    realtime['context_applied'].update({'home_form': home_form, 'away_form': away_form, 'home_motivation': home_motivation, 'away_motivation': away_motivation})
    return TeamPreparation(
        applied_weights, league_strategy_policy, home_strength, away_strength,
        match_intelligence, strength_diff, strength_quality, asian_handicap,
        european_odds, league_avg_goals, home_form, away_form,
        home_motivation, away_motivation,
    )


def generate_goal_baseline(
    service, inputs: MatchStageInputs, teams: TeamPreparation,
) -> GoalBaseline:
    """基线与近期趋势进入市场校准之前计算，保留 pre_market_team_lambda 收据。"""
    home_strength, away_strength = teams.home_strength, teams.away_strength
    league_code, match_date = inputs.league_code, inputs.match_date
    analysis_context, realtime = inputs.analysis_context, inputs.realtime
    per_team_baseline = teams.league_avg_goals / 2.0
    per_team_baseline, baseline_diag = service._resolve_goal_baseline(
        configured_baseline=per_team_baseline,
        home_strength=home_strength,
        away_strength=away_strength,
        match_date=match_date,
    )
    baseline_diag['scope'] = 'base_lambda'
    realtime['context_applied']['goal_baseline'] = baseline_diag
    realtime['context_applied']['attack_defense_evidence'] = {
        'home': home_strength.get('attack_defense_evidence') or {},
        'away': away_strength.get('attack_defense_evidence') or {},
    }
    home_advantage = service._resolve_home_advantage(league_code, inputs.home_team)
    team_home_advantage = home_advantage
    home_advantage, level_handicap_ha_diag = service._neutralize_home_advantage_on_level_handicap(
        home_advantage, teams.asian_handicap,
    )
    realtime['context_applied']['level_handicap_ha_neutralize'] = level_handicap_ha_diag
    venue_baseline = per_team_baseline
    if league_code in {'premier_league', 'la_liga', 'serie_a', 'bundesliga', 'ligue_1'}:
        venue_baseline *= 2.0 / (1.0 + home_advantage)
    base_home_lambda = home_strength['attack'] * away_strength['defense'] * venue_baseline * home_advantage
    base_away_lambda = away_strength['attack'] * home_strength['defense'] * venue_baseline
    realtime['context_applied']['home_advantage_factor'] = round(float(home_advantage), 4)
    base_home_lambda, base_away_lambda, recent_form_diag = service._apply_recent_form_lambda(
        league_code=league_code,
        base_home_lambda=base_home_lambda,
        base_away_lambda=base_away_lambda,
        per_team_baseline=venue_baseline,
        home_advantage=home_advantage,
        analysis_context=analysis_context,
        match_date=match_date,
    )
    realtime['context_applied']['lambda_recent_form'] = recent_form_diag
    if league_code in {'premier_league', 'la_liga', 'serie_a', 'bundesliga', 'ligue_1'}:
        team_venue_baseline = per_team_baseline * 2.0 / (1.0 + team_home_advantage)
        realtime['context_applied']['goal_generation'] = {
            'source': 'pre_market_team_lambda',
            'home_lambda': home_strength['attack'] * away_strength['defense'] * team_venue_baseline * team_home_advantage,
            'away_lambda': away_strength['attack'] * home_strength['defense'] * team_venue_baseline,
            'per_team_baseline': per_team_baseline, 'venue_baseline': team_venue_baseline,
            'home_advantage_ratio': team_home_advantage,
            'neutral_team_total': team_venue_baseline * (1.0 + team_home_advantage),
            'history_cutoff_exclusive': str(match_date)[:10],
            'market_adjustments_included': False, 'league_learning_included': False,
            'recent_form_included': False,
        }
    return GoalBaseline(
        per_team_baseline, venue_baseline, home_advantage,
        base_home_lambda, base_away_lambda,
    )
