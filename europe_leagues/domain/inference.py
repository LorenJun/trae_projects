"""模块说明：负责核心推理链、盘口校准、联赛学习与概率融合。"""

from __future__ import annotations

import json
from storage.frozen_inputs import exists, read_text
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from domain.adjustment_ledger import AdjustmentLedger
from domain.league_model_profile import LeagueModelProfileResolver
from domain.market_policy import MarketPolicyResolver
from domain.league_strategies import LeagueStrategyRegistry


from domain.inference_consumption import observed_inference
from domain.inference_preparation import MatchStageInputs, prepare_teams, generate_goal_baseline
from domain.inference_fusion import FusionFeatureInputs, fuse_models


from domain.inference_posterior import PosteriorInputs, arbitrate_posterior
from domain.inference_direction import DirectionInputs, guard_direction
from domain.inference_calibration import CalibrationInputs, calibrate_outcomes
from domain.inference_score_stage import ScoreInputs, rank_scores
from domain.inference_rules import policy, utils, scores, draw_guard, upset, market, triaxis, lambda_calib, xg, over_under


class InferencePipelineService:
    # 显式组合规则函数；保留原实例/静态/类方法绑定和子类覆写语义。
    _parse_ou_policy_block = staticmethod(policy._parse_ou_policy_block)
    _default_handicap_depth_confidence_policy = staticmethod(policy._default_handicap_depth_confidence_policy)
    _parse_handicap_depth_policy_leaf = staticmethod(policy._parse_handicap_depth_policy_leaf)
    _merge_handicap_depth_confidence_policy = classmethod(policy._merge_handicap_depth_confidence_policy)
    _load_handicap_depth_confidence_policy = policy._load_handicap_depth_confidence_policy
    _resolve_handicap_depth_confidence_policy = policy._resolve_handicap_depth_confidence_policy
    _load_ou_policy = policy._load_ou_policy
    _resolve_ou_policy = policy._resolve_ou_policy
    _to_float = staticmethod(utils._to_float)
    _clamp_probability = staticmethod(utils._clamp_probability)
    _normalize_prob_dict = staticmethod(utils._normalize_prob_dict)
    _normalize_outcome_triplet = classmethod(utils._normalize_outcome_triplet)
    _apply_outcome_temperature_calibration = classmethod(utils._apply_outcome_temperature_calibration)
    _cap_all_outcomes_to_anchor = classmethod(scores._cap_all_outcomes_to_anchor)
    _apply_near_tie_stage_cap = classmethod(scores._apply_near_tie_stage_cap)
    _apply_cumulative_near_tie_cap = classmethod(scores._apply_cumulative_near_tie_cap)
    _build_laliga_model_draw_attribution_summary = classmethod(scores._build_laliga_model_draw_attribution_summary)
    _build_draw_mass_attribution_summary = classmethod(scores._build_draw_mass_attribution_summary)
    _calibrate_confidence_with_league_learning = classmethod(scores._calibrate_confidence_with_league_learning)
    _mix_cross_direction_scores = staticmethod(scores._mix_cross_direction_scores)
    _restore_league_directional_score_tail = staticmethod(scores._restore_league_directional_score_tail)
    _parse_score_name = staticmethod(scores._parse_score_name)
    _score_winner_label = staticmethod(scores._score_winner_label)
    _score_total_goals = staticmethod(scores._score_total_goals)
    _lookup_score_probability = staticmethod(scores._lookup_score_probability)
    _select_high_total_tail_score = staticmethod(scores._select_high_total_tail_score)
    _select_laliga_away_over_tail_score = staticmethod(scores._select_laliga_away_over_tail_score)
    _resolve_serie_a_tail_preserve_scores = staticmethod(scores._resolve_serie_a_tail_preserve_scores)
    _rerank_scores_for_under_three = staticmethod(scores._rerank_scores_for_under_three)
    _apply_draw_confirmation_guard = staticmethod(draw_guard._apply_draw_confirmation_guard)
    _evaluate_draw_confirmation_guard = staticmethod(draw_guard._evaluate_draw_confirmation_guard)
    _apply_euro_upset_similarity_adjustment = staticmethod(upset._apply_euro_upset_similarity_adjustment)
    _apply_laliga_home_pump_trap_adjustment = staticmethod(upset._apply_laliga_home_pump_trap_adjustment)
    _qualify_laliga_home_pump_trap_flip = staticmethod(upset._qualify_laliga_home_pump_trap_flip)
    _parse_handicap_value = staticmethod(upset._parse_handicap_value)
    _build_preliminary_upset_potential = upset._build_preliminary_upset_potential
    _build_serie_a_upset_knowledge_retry_gate = staticmethod(upset._build_serie_a_upset_knowledge_retry_gate)
    apply_dynamic_weights = market.apply_dynamic_weights
    _market_implied_1x2 = market._market_implied_1x2
    _favor_label_from_side = staticmethod(market._favor_label_from_side)
    _promote_runner_up_to_top = staticmethod(market._promote_runner_up_to_top)
    _finalize_home_venue_draw_decision = market._finalize_home_venue_draw_decision
    _apply_outcome_stability_guard = market._apply_outcome_stability_guard
    _apply_draw_proximity_promotion = market._apply_draw_proximity_promotion
    _allow_league_review_cross_side_flip = staticmethod(market._allow_league_review_cross_side_flip)
    _apply_league_final_direction_guard = staticmethod(market._apply_league_final_direction_guard)
    _resolve_market_alpha = market._resolve_market_alpha
    _build_expert_signals = market._build_expert_signals
    detect_market_odds_anomaly = market.detect_market_odds_anomaly
    _euro_movement_evidence = market._euro_movement_evidence
    detect_market_movement_sentiment = market.detect_market_movement_sentiment
    apply_market_sentiment_adjustment = market.apply_market_sentiment_adjustment
    classify_market_operation_pattern = market.classify_market_operation_pattern
    _load_operation_weights = market._load_operation_weights
    _direction_matrix_bias = classmethod(market._direction_matrix_bias)
    apply_market_operation_adjustment = market.apply_market_operation_adjustment
    compute_tri_axis_consistency = staticmethod(triaxis.compute_tri_axis_consistency)
    _compute_market_drift = staticmethod(triaxis._compute_market_drift)
    _compose_tri_axis_verdict = staticmethod(triaxis._compose_tri_axis_verdict)
    _resolve_goal_baseline = staticmethod(lambda_calib._resolve_goal_baseline)
    _resolve_home_advantage = lambda_calib._resolve_home_advantage
    _neutralize_home_advantage_on_level_handicap = lambda_calib._neutralize_home_advantage_on_level_handicap
    _resolve_historical_ratings = lambda_calib._resolve_historical_ratings
    _apply_recent_form_lambda = lambda_calib._apply_recent_form_lambda
    _resolve_league_strategy_policy = lambda_calib._resolve_league_strategy_policy
    _resolve_effective_rho = staticmethod(lambda_calib._resolve_effective_rho)
    calibrate_lambdas_from_market = lambda_calib.calibrate_lambdas_from_market
    apply_league_ou_learning = lambda_calib.apply_league_ou_learning
    _norm_xg_team = xg._norm_xg_team
    _load_team_xg = xg._load_team_xg
    _recent_xg_means = xg._recent_xg_means
    _detect_xg_overheat = xg._detect_xg_overheat
    _apply_experience_gate = xg._apply_experience_gate
    apply_live_outcome_adjustment = over_under.apply_live_outcome_adjustment
    _implied_total_from_ou_line = staticmethod(over_under._implied_total_from_ou_line)
    apply_market_ou_calibration = over_under.apply_market_ou_calibration
    build_real_market_over_under = over_under.build_real_market_over_under
    _calibrate_ou_goal_total = over_under._calibrate_ou_goal_total
    _synchronize_ou_distribution = staticmethod(over_under._synchronize_ou_distribution)
    finalize_over_under_decision = over_under.finalize_over_under_decision
    _assess_over_under_conviction = over_under._assess_over_under_conviction
    apply_real_totals_outcome_adjustment = over_under.apply_real_totals_outcome_adjustment
    OPERATION_WEIGHTS_MAX_AGE_DAYS = market.OPERATION_WEIGHTS_MAX_AGE_DAYS

    REAL_OU_LINE_SOURCES = {'snapshot_final', 'snapshot_initial'}
    # 以下为「大小球判定策略」默认值，可被 config/prediction_policy.json 覆盖（见 _load_ou_policy）。
    # 大小球只有在「模型边际足够」时才允许提交方向；否则转中性不建议。
    # 复盘 35 场：单场大小球命中率仅 ~34%，且各置信度档位无差异，故以边际+市场同向为闸门。
    OU_MIN_CONVICTION_MARGIN = 0.10
    # 方案 A：大小球恒定中性。36 场反解诊断显示模型 total_λ 已紧贴盘口线（均差 −0.04），
    # 而模型相对盘口的偏移命中率仅 37%（负 alpha）——单边选边本质无 edge。
    # 故默认不再提交任何大小球方向，只保留盘口展示与诊断，不计入准确率。
    OU_ALWAYS_NEUTRAL = True
    # λ 市场校准的网格 cost 由三项构成（拟合 1X2 的 cost_prob 权重恒为 1.0）：
    #   cost_base 让 λ 不偏离队力基准、cost_total 让总进球贴近联赛/基准均值。
    # LAMBDA_OU_ANCHOR_COST：联合拟合「大小球盘口线反解的市场总进球」的权重。
    # 诊断显示纯拟合 1X2 会为均势高平局形态压低总进球（2022 世界杯 λ 总进球偏差 −0.075、
    # 低估 30/64）。加入此锚定项让 λ 总量同时贴合市场对总进球的定价，缓解比分系统性偏小。
    # 仅当大小球盘口可反解出 implied_total 时生效，不影响融合层 1X2（1X2 由独立 market_alpha 凸组合对齐）。
    # 默认 0.10（与历史一致，SoT 联赛零回归）；world_cup 在 BY_LEAGUE 提到 0.30：
    # 54 场世界杯已完赛回测显示，配合 cost_base/cost_total 削弱后，≥3 球场次校准 λ 被抬到 ≥2.5
    # 的命中从 7/30 升到 20/30，且 1X2 拟合误差未恶化（0.0208→0.0135）。
    # anchor 只竞争总进球量级维度、不动主客 share（由权重恒 1.0 的 cost_prob 主导），故 1X2 方向不受影响。
    LAMBDA_OU_ANCHOR_COST = 0.10
    # bundesliga 提到 0.20：德甲「大开大合」（上季场均 3.235、42.8% 场次≥4 球），画像证实
    # 其比分服从泊松（var/mean≈1.0），非过度离散，故不需尾部修正；病根是校准后 λ 总量系统性
    # 偏低。25 场离线诊断：市场 OU 反解总进球锚均值 3.48（≈实际 3.76），而默认 ou_w=0.10 下
    # 校准 λ 仅 3.17，OU 信号被 cost_base+cost_total_base 压过。OU 锚权重扫描 A/B 显示
    # ou_w=0.20 使大小球方向命中 66.7%→79.2%（+12.5pp）、λ 均量升至 3.29、1X2 零回归；
    # 更高的 0.30/0.40 令大小球回落至 75% 且 λ 过冲，故取 0.20。（比分 top1/2/3 对此不响应——
    # 德甲比分属结构性爆冷、argmax 众数天花板本就极低，见记忆；本优化的收益点在大小球盘。）
    LAMBDA_OU_ANCHOR_COST_BY_LEAGUE: Dict[str, float] = {'world_cup': 0.30, 'bundesliga': 0.20}
    # cost_base 队力基准锚的权重：让校准后 λ 不过度偏离 attack×defense 派生的队力基准。
    # 世界杯队力多为 FIFA 排名兜底（不可靠且系统性偏保守），过强的基准锚会把 λ 死死按在
    # 偏低的起点上、抵消 OU 锚的上抬。故对 world_cup 调低此权重，让市场 OU 总进球更有话语权。
    # 默认 0.08（与历史一致，SoT 联赛零回归）；仅 world_cup 走 LAMBDA_BASE_ANCHOR_COST_BY_LEAGUE。
    LAMBDA_BASE_ANCHOR_COST = 0.08
    LAMBDA_BASE_ANCHOR_COST_BY_LEAGUE: Dict[str, float] = {'world_cup': 0.03, 'bundesliga': 0.05}
    # cost_total 由两个独立的"总进球拉力"项构成（历史上合并为单个 0.04 权重）：
    #   ① 往联赛均值 league_avg 拉：LAMBDA_TOTAL_AVG_COST（默认 0.04）。
    #   ② 往队力基准总量 base_total 拉：LAMBDA_TOTAL_BASE_COST（默认 0.04）。
    # 拆开是为了对 world_cup 单独削弱②——FIFA 兜底队力使 base_total 系统性偏低（1.9~2.05），
    # 该项与 cost_base 冗余同向、把 λ 死死按在偏低起点上，抵消 OU 锚的上抬。
    # 默认两项各 0.04，与历史 `0.04*((tg-avg)²+(tg-base)²)` 逐字节等价，SoT 联赛零回归。
    # world_cup 把 base 项削到 0：FIFA 兜底队力 base_total 偏低且与 cost_base 冗余，去掉后
    # 让 OU 锚主导总进球量级（仍保留 avg 项防止 λ 被脏盘拉飞）。
    LAMBDA_TOTAL_AVG_COST = 0.04
    LAMBDA_TOTAL_BASE_COST = 0.04
    # bundesliga 削到 0.02：与 OU 锚 0.20 配套，减轻偏低的队力 base_total（诊断均值 2.42）
    # 对总进球量级的下拉，让市场 OU 锚（3.48）主导；扫描 A/B 证实大小球命中最优、λ 均量 3.29。
    LAMBDA_TOTAL_BASE_COST_BY_LEAGUE: Dict[str, float] = {'world_cup': 0.0, 'bundesliga': 0.02}

    # 市场 λ 校准（欧赔 1X2 + 大小球总进球锚 → λ）的联赛级门控白名单。
    # 背景：calibrate_lambdas_from_market 曾因 NameError 被宽 except 静默吞掉，对全部联赛
    # 长期失效（λ 回退纯队力基准）。修复 NameError 后做了 185 场五大联赛修复前/后隔离 A/B：
    #   意甲 top3 34.2→44.7%（+10.5pp）、top2 +7.8pp；德甲 top2 4→8%；均净收益 => 白名单开启。
    #   英超 top3 43.9→31.7%（−12.2pp）、法甲 top1 −7.7pp => 既有调参在「校准失效」前提下拟合，
    #   贸然打开会打乱其 tuning，故维持现状（回退 base λ，零回归），待各自重标定后再评估。
    # 白名单外的联赛（含 world_cup 等未回测项）一律走 base λ 回退，保证零回归。
    MARKET_LAMBDA_CALIBRATION_LEAGUES: set = {'serie_a', 'bundesliga'}

    # 近期表现动态重估权重：base λ 由「静态队力 λ」与「近期 gf5/ga5 派生 λ」按 w 融合。
    #   base_home_lambda = (1-w)·静态λ + w·近期λ，近期λ = f(home_gf5, away_ga5)。
    # 目的：让近期真实攻防趋势(EWMA 近期进球/失球)进入决定比分分布的泊松 λ，
    # 治「λ 被赛季静态队力拍平、每场雷同→比分塌缩 1-1」的结构性盲区。
    # 默认 0.0（零行为变化，SoT 联赛零回归）；各联赛经数据 sweep 选定后在 BY_LEAGUE 覆盖。
    # world_cup 保持 0.0：国家队无 teams md 近期逐场历史，gf5/ga5 不可得。
    # 25-26 全量样本内 sweep 选型（final 口径，1X2 零回退为硬约束）：
    #   serie_a  w=0.25 → 比分 Top-3 35.2%→39.0% (+3.8pp)，λ区分度 std 0→0.80
    #   la_liga  w=0.20 → 比分 Top-3 35.4%→41.7% (+6.3pp)，λ区分度 std 0→0.65
    #   premier  w=0.35 → 比分 Top-3 32.1%→35.7% (+3.6pp)，λ区分度 std 0→0.77
    # bundesliga/ligue_1（26-27 P0 调整）：25-26 sweep 曾判定 Top-3 无提升而置 0，
    #   但 26-27 赛季实测这两个联赛 Top1 命中垫底（德甲 0/6、法甲 5.9%），且 Top1≈83%
    #   坍缩到 1-1，正是「静态队力拍平 λ→比分塌缩」的典型症状。故按需开启，取保守
    #   w=0.15（低于意甲 0.25/西甲 0.20，非 sweep 最优）：既引入近期攻防区分度、
    #   缓解 1-1 坍缩，又借函数内 sample_scale 缩权与「近期 λ ≤ 静态 λ×2」夹逼把
    #   小样本过拟合风险压到最低；gf5/ga5 缺失时函数自动回退静态 λ，1X2 零副作用。
    LAMBDA_RECENT_FORM_WEIGHT = 0.0
    LAMBDA_RECENT_FORM_WEIGHT_BY_LEAGUE: Dict[str, float] = {
        'world_cup': 0.0,
        'serie_a': 0.25,
        'la_liga': 0.20,
        'premier_league': 0.35,
        'bundesliga': 0.15,
        'ligue_1': 0.15,
    }

    # ── 相似盘口经验概率·高置信闸门 ─────────────────────────────────────────
    # 动机：大样本留一法验证显示，用"当前盘口在历史库里的相似场次的实际结果发生率"
    # 作为方向信号，当相似样本高度同向（dominant_rate 高）时命中率显著高于引擎基线：
    #   英超 375 场 LOO(top_k=25)：dominant_rate≥0.60 子集 82 场命中 62.2%（引擎基线 44.5%）。
    # 故新增一个独立闸门：仅当相似盘口样本足够多且高度同向时，才把最终 1X2 概率
    # 向经验分布做凸组合（强采信）；否则完全不介入、走原有临场调整逻辑（可回退、零副作用）。
    # 闸门用独立 top_k（比主链默认 5 更大）以稳住经验分布，回测/预测均 exclude 自身 match_id。
    EXPERIENCE_GATE_ENABLED = True
    EXPERIENCE_GATE_TOP_K = 25            # 查经验分布的相似样本数（与 LOO 验证口径一致）
    EXPERIENCE_GATE_MIN_SAMPLES = 12      # 相似样本数下限，低于此视为证据不足、不触发
    EXPERIENCE_GATE_DOMINANT_RATE = 0.60  # 主方向占比阈值：达到才认定"高置信同向"
    EXPERIENCE_GATE_BLEND = 0.50          # 凸组合权重：final = (1-w)·原概率 + w·经验分布
    # 仅对已建成大样本经验库的联赛开启（避免小库噪声误触发）。
    EXPERIENCE_GATE_LEAGUES = {'premier_league'}

    # ── xG「过热」降级信号 ────────────────────────────────────────────────
    # 数据实证（英超 375 场留一 + hold-out 时间切分）：当近期 xG 强烈支持市场
    # favorite 时，市场往往已"反应过度"（favorite 被高估），该子集命中率反而更低。
    # 剔除这些"xG 过热场"后，剩余出手场命中率训练段 54.9%→59.2%、验证段
    # 44.6%→48.3%（+3.7pp，覆盖 62%），训练/验证提升幅度一致，未过拟合。
    # 因此把过热场标记为"低置信/降级"而非硬判，与经验闸门并存（分层出手）。
    XG_OVERHEAT_ENABLED = True
    XG_OVERHEAT_RECENT_N = 6              # 取赛前最近 N 场 xG（无未来泄漏）
    XG_OVERHEAT_MARGIN_THRESHOLD = 0.30  # 净 xG 支持 favorite 超过此阈值即判过热（hold-out 选出的最优点）
    XG_OVERHEAT_CONFIDENCE_SCALE = 0.85  # 过热场置信度缩放系数（降级出手，不改方向/概率）
    XG_OVERHEAT_LEAGUES = {'premier_league'}

    # ── 平局扶正规则 ─────────────────────────────────────────────────────
    # 根因（英超 375 场真实主链诊断）：平局概率排第 2 的场次多达 190 场，被 argmax
    # 系统性压制；且模型在 p_draw∈[0.20,0.25) 区间系统性低估平局（实际 33% vs 模型 23%）。
    # 修复：当「模型平局概率≥阈值」且「主客概率高度接近（势均力敌）」时，把最终方向
    # 扶正为平局。hold-out 验证段稳定 +4 场(+2pp)、全季 +1，救回≈误杀但验证段为正。
    # 仅英超开启；经验闸门锁定的高置信场不参与（闸门方向优先）。
    # 备注：意甲当前不直接复用该 draw_promote 规则，而是在 _apply_draw_confirmation_guard()
    # 里加了一个更窄的 shallow/ball draw bridge——只有当防平市场证据足够、且 bridge 真能把
    # draw 顶到 top1 时才提交，再进入既有 draw-confirmation 链。该机制把意甲 25-26 样本内
    # 1X2 从 51.3% 提到 52.2%，平局召回从 11.8% 提到 14.1%。
    DRAW_PROMOTE_ENABLED = True
    DRAW_PROMOTE_PROB_MIN = 0.32     # 模型平局概率下限
    DRAW_PROMOTE_HA_GAP_MAX = 0.12   # 主胜/客胜概率差上限（势均力敌）
    DRAW_PROMOTE_LEAGUES = {'premier_league'}

    # 双选爆冷改判已禁用：正式输出必须保持单选方向，不再把 {平局, 弱队胜}
    # 作为命中并集参与生产预测。历史备注中的 `双选:` 解析仍由结果统计层兼容。
    DOUBLE_CHANCE_ENABLED = False
    DOUBLE_CHANCE_UPSET_MIN = 90
    DOUBLE_CHANCE_LEAGUES: set = set()

    # 盘口 + 27 赛季球队属性单选路线：客队赛季属性强只是候选前提，最终必须经过
    # 近期状态、欧赔变化、亚盘水位、凯莉低位的动态评分；若客队当前状态不正、
    # 主队近期反弹、或凯莉/水位反向，则不再硬改判客胜。
    MARKET_TEAM_ATTRIBUTE_ROUTE_ENABLED = True
    MARKET_TEAM_ATTRIBUTE_ROUTE_LEAGUES = {'premier_league', 'la_liga', 'serie_a', 'bundesliga', 'ligue_1'}
    MARKET_TEAM_ATTRIBUTE_MIN_SEASON_MATCHES = 1
    MARKET_TEAM_ATTRIBUTE_AWAY_GD_EDGE_MIN = 0.70
    MARKET_TEAM_ATTRIBUTE_AWAY_RECENT_EDGE_MIN = 0.35
    MARKET_TEAM_ATTRIBUTE_AWAY_CURRENT_FORM_MIN = 0.10
    MARKET_TEAM_ATTRIBUTE_EURO_MARGIN_MIN = 0.18
    MARKET_TEAM_ATTRIBUTE_AWAY_ODDS_DROP_MIN = 0.05
    MARKET_TEAM_ATTRIBUTE_ASIAN_AWAY_LINE_MAX = 0.25
    MARKET_TEAM_ATTRIBUTE_DYNAMIC_SCORE_MIN = 5.0

    def __init__(
        self,
        *,
        league_config: Dict[str, Dict[str, Any]],
        team_manager: Any,
        match_intelligence_engine: Any,
        odds_reference: Any,
        upset_analyzer: Any,
        model_fusion: Any,
        poisson_model: Any,
        weight_adjuster: Any,
        league_ou_learning: Any,
        postprocess_service: Any,
        rating_service: Any = None,
        profile_resolver: Optional[LeagueModelProfileResolver] = None,
        market_policy_resolver: Optional[MarketPolicyResolver] = None,
        base_dir: Optional[str] = None,
    ):
        self.league_config = league_config
        self.team_manager = team_manager
        self.match_intelligence_engine = match_intelligence_engine
        self.odds_reference = odds_reference
        self.upset_analyzer = upset_analyzer
        self.model_fusion = model_fusion
        self.poisson_model = poisson_model
        self.weight_adjuster = weight_adjuster
        self.league_ou_learning = league_ou_learning
        self.postprocess_service = postprocess_service
        self.rating_service = rating_service
        self.base_dir = Path(base_dir).resolve() if base_dir else Path(__file__).resolve().parent.parent
        self.profile_resolver = profile_resolver or LeagueModelProfileResolver(self.base_dir)
        self.market_policy_resolver = market_policy_resolver or MarketPolicyResolver(self.base_dir)
        self.strategy_registry = LeagueStrategyRegistry
        # 实例级大小球策略：默认取类常量，再用 config/prediction_policy.json 覆盖（若存在且合法）。
        self.ou_always_neutral = self.OU_ALWAYS_NEUTRAL
        self.ou_min_conviction_margin = self.OU_MIN_CONVICTION_MARGIN
        self.ou_policy_overrides: Dict[str, Dict[str, Any]] = {}
        self.handicap_depth_confidence_policy = self._default_handicap_depth_confidence_policy()
        self._load_ou_policy()
        self._load_handicap_depth_confidence_policy()
        # xG 过热信号：按联赛惰性加载 team_xg_understat.json 的逐场时间序列并缓存。
        self._team_xg_cache: Dict[str, Optional[Dict[str, List[Dict[str, Any]]]]] = {}

    # ── xG 过热信号 ──────────────────────────────────────────────────────
    _XG_TEAM_ALIASES = {"克雷莫内塞": "克雷莫纳", "尤文": "尤文图斯"}

    @staticmethod
    def _season_start_for_match(match_date: str) -> str:
        try:
            year, month = (int(part) for part in str(match_date or '').split('-')[:2])
        except Exception:
            return '2026-08-01'
        season_year = year if month >= 8 else year - 1
        return f'{season_year:04d}-08-01'

    def _current_season_goal_diff_profile(
        self,
        ewma_feature: Any,
        *,
        season_start: str,
    ) -> Optional[Dict[str, float]]:
        if not isinstance(ewma_feature, dict) or not ewma_feature.get('available'):
            return None
        dated_values: List[Tuple[str, float]] = []
        for item in ewma_feature.get('recent_matches') or []:
            if not isinstance(item, dict):
                continue
            item_date = str(item.get('date') or '')
            if item_date < season_start:
                continue
            team_goals = self._to_float(item.get('team_goals'))
            opp_goals = self._to_float(item.get('opp_goals'))
            if team_goals is None or opp_goals is None:
                continue
            dated_values.append((item_date, float(team_goals) - float(opp_goals)))
        dated_values.sort(key=lambda item: item[0])
        values = [item[1] for item in dated_values]
        if not values:
            return None
        recent_values = values[-3:]
        previous_values = values[:-3]
        recent_avg = sum(recent_values) / len(recent_values)
        previous_avg = sum(previous_values) / len(previous_values) if previous_values else None
        trend = recent_avg - previous_avg if previous_avg is not None else 0.0
        return {
            'sample': len(values),
            'goal_diff_per_match': sum(values) / len(values),
            'recent_goal_diff_per_match': recent_avg,
            'previous_goal_diff_per_match': previous_avg,
            'goal_diff_trend': trend,
            'latest_goal_diff': values[-1],
        }

    def _market_team_attribute_dynamic_score(
        self,
        *,
        home_profile: Dict[str, float],
        away_profile: Dict[str, float],
        away_gd_edge: float,
        euro_margin: float,
        away_drop: Optional[float],
        home_drop: Optional[float],
        asian_line: Optional[float],
        current_odds: Optional[Dict[str, Any]],
    ) -> Tuple[float, List[str], List[str], Dict[str, Any]]:
        evidence: List[str] = []
        blockers: List[str] = []
        detail: Dict[str, Any] = {}

        home_recent = float(home_profile.get('recent_goal_diff_per_match') or 0.0)
        away_recent = float(away_profile.get('recent_goal_diff_per_match') or 0.0)
        home_trend = float(home_profile.get('goal_diff_trend') or 0.0)
        away_trend = float(away_profile.get('goal_diff_trend') or 0.0)
        recent_edge = away_recent - home_recent
        detail.update({
            'home_recent_gd': round(home_recent, 4),
            'away_recent_gd': round(away_recent, 4),
            'home_trend': round(home_trend, 4),
            'away_trend': round(away_trend, 4),
            'recent_edge': round(recent_edge, 4),
        })

        score = 0.0
        attr_score = min(2.0, max(0.0, away_gd_edge / max(0.01, float(self.MARKET_TEAM_ATTRIBUTE_AWAY_GD_EDGE_MIN))))
        recent_score = min(2.0, max(0.0, recent_edge / max(0.01, float(self.MARKET_TEAM_ATTRIBUTE_AWAY_RECENT_EDGE_MIN))))
        score += attr_score + recent_score
        if attr_score >= 1.0:
            evidence.append('season_attribute_edge')
        if recent_score >= 1.0:
            evidence.append('recent_form_edge')
        if away_recent >= float(self.MARKET_TEAM_ATTRIBUTE_AWAY_CURRENT_FORM_MIN):
            score += 0.8
            evidence.append('away_current_form_positive')
        else:
            blockers.append('away_current_form_not_positive')
        if away_trend > 0.25:
            score += 0.5
            evidence.append('away_trend_improving')
        if home_trend < -0.25:
            score += 0.4
            evidence.append('home_trend_declining')
        if home_recent >= 0.75 and home_trend >= 0.25:
            blockers.append('home_recent_rebound')

        market_score = 0.0
        if away_drop is not None and away_drop >= float(self.MARKET_TEAM_ATTRIBUTE_AWAY_ODDS_DROP_MIN):
            market_score += min(1.2, away_drop / max(0.01, float(self.MARKET_TEAM_ATTRIBUTE_AWAY_ODDS_DROP_MIN)) * 0.6)
            evidence.append('away_euro_drop')
        if home_drop is not None and away_drop is not None and home_drop > away_drop + 0.04:
            blockers.append('home_euro_drop_stronger')
        if euro_margin >= float(self.MARKET_TEAM_ATTRIBUTE_EURO_MARGIN_MIN):
            market_score += 0.8
            evidence.append('euro_final_margin_clear')

        asian = current_odds.get('亚值') if isinstance(current_odds, dict) else {}
        asian_initial = asian.get('initial') if isinstance(asian, dict) and isinstance(asian.get('initial'), dict) else {}
        asian_final = asian.get('final') if isinstance(asian, dict) and isinstance(asian.get('final'), dict) else {}
        away_water_initial = self._to_float(asian_initial.get('away_water'))
        away_water_final = self._to_float(asian_final.get('away_water'))
        home_water_initial = self._to_float(asian_initial.get('home_water'))
        home_water_final = self._to_float(asian_final.get('home_water'))
        away_water_drop = (
            away_water_initial - away_water_final
            if away_water_initial is not None and away_water_final is not None
            else None
        )
        home_water_drop = (
            home_water_initial - home_water_final
            if home_water_initial is not None and home_water_final is not None
            else None
        )
        detail['away_water_drop'] = round(float(away_water_drop), 4) if away_water_drop is not None else None
        detail['home_water_drop'] = round(float(home_water_drop), 4) if home_water_drop is not None else None
        if away_water_drop is not None and away_water_drop >= 0.03:
            market_score += 0.5
            evidence.append('away_asian_water_drop')
        if home_water_drop is not None and home_water_drop >= 0.06 and (away_water_drop is None or home_water_drop > away_water_drop + 0.03):
            blockers.append('home_asian_water_stronger')

        kelly = current_odds.get('凯利') if isinstance(current_odds, dict) else {}
        kelly_final = kelly.get('final') if isinstance(kelly, dict) and isinstance(kelly.get('final'), dict) else {}
        k_home = self._to_float(kelly_final.get('home'))
        k_draw = self._to_float(kelly_final.get('draw'))
        k_away = self._to_float(kelly_final.get('away'))
        kelly_edge = None
        if k_home is not None and k_draw is not None and k_away is not None:
            kelly_edge = min(k_home, k_draw) - k_away
            detail['kelly_edge'] = round(float(kelly_edge), 4)
            if kelly_edge >= 0.015:
                market_score += 0.7
                evidence.append('away_kelly_low')
            elif kelly_edge < -0.035:
                blockers.append('kelly_not_supporting_away')
        else:
            detail['kelly_edge'] = None

        if asian_line is not None and asian_line > float(self.MARKET_TEAM_ATTRIBUTE_ASIAN_AWAY_LINE_MAX):
            blockers.append('asian_already_away_deep')

        score += market_score
        detail.update({
            'attribute_score': round(attr_score, 4),
            'recent_score': round(recent_score, 4),
            'market_score': round(market_score, 4),
            'total_score': round(score, 4),
        })
        return score, evidence, blockers, detail

    def _apply_market_team_attribute_route(
        self,
        *,
        league_code: str,
        match_date: str,
        current_odds: Optional[Dict[str, Any]],
        realtime: Dict[str, Any],
        ranked_probabilities: List[Tuple[str, float]],
        main_prediction: str,
        confidence: float,
        experience_gate_locked: bool,
    ) -> Tuple[List[Tuple[str, float]], str, float, Dict[str, Any]]:
        diag: Dict[str, Any] = {'applied': False}
        if not self.MARKET_TEAM_ATTRIBUTE_ROUTE_ENABLED:
            diag['reason'] = 'disabled'
            return ranked_probabilities, main_prediction, confidence, diag
        if league_code not in self.MARKET_TEAM_ATTRIBUTE_ROUTE_LEAGUES:
            diag['reason'] = 'league_not_enabled'
            return ranked_probabilities, main_prediction, confidence, diag
        if experience_gate_locked:
            diag['reason'] = 'experience_gate_locked'
            return ranked_probabilities, main_prediction, confidence, diag
        if main_prediction == '客胜':
            diag['reason'] = 'already_away'
            return ranked_probabilities, main_prediction, confidence, diag

        euro = current_odds.get('欧赔') if isinstance(current_odds, dict) else {}
        euro_initial = euro.get('initial') if isinstance(euro, dict) and isinstance(euro.get('initial'), dict) else {}
        euro_final = euro.get('final') if isinstance(euro, dict) and isinstance(euro.get('final'), dict) else {}
        oh = self._to_float(euro_final.get('home'))
        od = self._to_float(euro_final.get('draw'))
        oa = self._to_float(euro_final.get('away'))
        if oh is None or od is None or oa is None or min(oh, od, oa) <= 1.01:
            diag['reason'] = 'missing_euro'
            return ranked_probabilities, main_prediction, confidence, diag
        implied = [1.0 / oh, 1.0 / od, 1.0 / oa]
        implied_sum = sum(implied)
        if implied_sum <= 0:
            diag['reason'] = 'invalid_euro'
            return ranked_probabilities, main_prediction, confidence, diag
        normalized = [value / implied_sum for value in implied]
        euro_margin = normalized[2] - max(normalized[0], normalized[1])
        away_initial = self._to_float(euro_initial.get('away'))
        away_drop = (away_initial - oa) if away_initial is not None else None
        home_initial = self._to_float(euro_initial.get('home'))
        home_drop = (home_initial - oh) if home_initial is not None else None

        asian = current_odds.get('亚值') if isinstance(current_odds, dict) else {}
        asian_final = asian.get('final') if isinstance(asian, dict) and isinstance(asian.get('final'), dict) else {}
        asian_consensus = asian.get('consensus') if isinstance(asian, dict) and isinstance(asian.get('consensus'), dict) else {}
        asian_line = (
            self._to_float(asian_final.get('handicap_value'))
            if self._to_float(asian_final.get('handicap_value')) is not None
            else self._to_float(asian_final.get('handicap'))
        )
        if asian_line is None:
            asian_line = self._to_float(asian_consensus.get('final_handicap'))

        season_start = self._season_start_for_match(match_date)
        ewma_form = realtime.get('context_applied', {}).get('ewma_form') if isinstance(realtime.get('context_applied'), dict) else {}
        home_profile = self._current_season_goal_diff_profile(
            ewma_form.get('home') if isinstance(ewma_form, dict) else None,
            season_start=season_start,
        )
        away_profile = self._current_season_goal_diff_profile(
            ewma_form.get('away') if isinstance(ewma_form, dict) else None,
            season_start=season_start,
        )
        diag.update({
            'season_start': season_start,
            'home_profile': home_profile,
            'away_profile': away_profile,
            'euro_margin': round(float(euro_margin), 4),
            'euro_margin_direction': 'away',
            'market_probabilities': dict(zip(('home_win', 'draw', 'away_win'), normalized)),
            'away_odds_drop': round(float(away_drop), 4) if away_drop is not None else None,
            'asian_line': round(float(asian_line), 3) if asian_line is not None else None,
            'policy': {
                'min_season_matches': int(self.MARKET_TEAM_ATTRIBUTE_MIN_SEASON_MATCHES),
                'away_gd_edge_min': float(self.MARKET_TEAM_ATTRIBUTE_AWAY_GD_EDGE_MIN),
                'away_recent_edge_min': float(self.MARKET_TEAM_ATTRIBUTE_AWAY_RECENT_EDGE_MIN),
                'away_current_form_min': float(self.MARKET_TEAM_ATTRIBUTE_AWAY_CURRENT_FORM_MIN),
                'euro_margin_min': float(self.MARKET_TEAM_ATTRIBUTE_EURO_MARGIN_MIN),
                'away_odds_drop_min': float(self.MARKET_TEAM_ATTRIBUTE_AWAY_ODDS_DROP_MIN),
                'asian_away_line_max': float(self.MARKET_TEAM_ATTRIBUTE_ASIAN_AWAY_LINE_MAX),
                'dynamic_score_min': float(self.MARKET_TEAM_ATTRIBUTE_DYNAMIC_SCORE_MIN),
            },
        })
        min_matches = int(self.MARKET_TEAM_ATTRIBUTE_MIN_SEASON_MATCHES)
        if not home_profile or not away_profile:
            diag['reason'] = 'missing_current_season_team_profile'
            return ranked_probabilities, main_prediction, confidence, diag
        if int(home_profile.get('sample') or 0) < min_matches or int(away_profile.get('sample') or 0) < min_matches:
            diag['reason'] = 'insufficient_current_season_sample'
            return ranked_probabilities, main_prediction, confidence, diag
        away_gd_edge = float(away_profile.get('goal_diff_per_match') or 0.0) - float(home_profile.get('goal_diff_per_match') or 0.0)
        diag['away_gd_edge'] = round(away_gd_edge, 4)
        if away_gd_edge < float(self.MARKET_TEAM_ATTRIBUTE_AWAY_GD_EDGE_MIN):
            diag['reason'] = 'away_gd_edge_too_small'
            return ranked_probabilities, main_prediction, confidence, diag
        if away_drop is None or away_drop < float(self.MARKET_TEAM_ATTRIBUTE_AWAY_ODDS_DROP_MIN):
            diag['reason'] = 'away_odds_not_dropping'
            return ranked_probabilities, main_prediction, confidence, diag
        if euro_margin < float(self.MARKET_TEAM_ATTRIBUTE_EURO_MARGIN_MIN):
            diag['reason'] = 'euro_margin_too_small'
            return ranked_probabilities, main_prediction, confidence, diag
        dynamic_score, evidence, blockers, dynamic_detail = self._market_team_attribute_dynamic_score(
            home_profile=home_profile,
            away_profile=away_profile,
            away_gd_edge=away_gd_edge,
            euro_margin=euro_margin,
            away_drop=away_drop,
            home_drop=home_drop,
            asian_line=asian_line,
            current_odds=current_odds,
        )
        diag['dynamic_score'] = round(float(dynamic_score), 4)
        diag['evidence'] = evidence
        diag['blockers'] = blockers
        diag['dynamic_detail'] = dynamic_detail
        if blockers:
            diag['reason'] = blockers[0]
            return ranked_probabilities, main_prediction, confidence, diag
        if dynamic_score < float(self.MARKET_TEAM_ATTRIBUTE_DYNAMIC_SCORE_MIN):
            diag['reason'] = 'dynamic_evidence_score_too_low'
            return ranked_probabilities, main_prediction, confidence, diag

        reordered = [item for item in ranked_probabilities if item[0] == '客胜']
        reordered += [item for item in ranked_probabilities if item[0] != '客胜']
        if not reordered:
            diag['reason'] = 'missing_ranked_away'
            return ranked_probabilities, main_prediction, confidence, diag
        diag.update({
            'applied': True,
            'reason': 'away_market_team_attribute_route',
            'overridden_side': main_prediction,
        })
        return reordered, '客胜', float(reordered[0][1]), diag

    @observed_inference
    def run(
        self,
        *,
        home_team: str,
        away_team: str,
        league_code: str,
        match_date: str,
        current_odds: Optional[Dict[str, Any]],
        analysis_context: Dict[str, Any],
        realtime: Dict[str, Any],
        review_learning: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        analysis_context = analysis_context if isinstance(analysis_context, dict) else {}
        from storage.frozen_inputs import snapshot_state
        if snapshot_state() is not None:
            # 本轮所有派生配置均重新消费快照；跨 run 不能复用预加载对象。
            self._team_xg_cache.clear()
            for name, value in (("_national_strength", None), ("_club_strength", None), ("_team_xg", {})):
                if hasattr(self.team_manager, name):
                    setattr(self.team_manager, name, value)
            for resolver in (self.profile_resolver, self.market_policy_resolver,
                             getattr(self.team_manager, "profile_resolver", None)):
                if resolver is not None and hasattr(resolver, "_load_config"):
                    resolver.config = resolver._load_config()
            self._load_ou_policy()
            self._load_handicap_depth_confidence_policy()
            bias = getattr(self.postprocess_service, "review_bias", None)
            if bias is not None:
                bias.config = bias._load_review_bias_config()
            conditional = getattr(self, "_conditional_outcome_service", None)
            if conditional is not None:
                conditional.datasets.clear()
                conditional.fits.clear()
        analysis_context['as_of_date'] = str(match_date)[:10]
        if 'ewma_form' not in analysis_context:
            analysis_context['ewma_form'] = (realtime.get('context_applied') or {}).get('ewma_form') or {}
        from domain.market_water import normalize_market_water
        current_odds = normalize_market_water(current_odds)
        from domain.prospective_validation import execution_manifest, freeze_execution
        if not hasattr(self, '_execution_manifest'):
            self._execution_manifest, self._execution_stamps = execution_manifest(
                self.base_dir or str(Path(__file__).resolve().parents[1]), type(self).run,
            )
        execution_stages = {}
        stage_inputs = MatchStageInputs(
            home_team, away_team, league_code, match_date,
            current_odds, analysis_context, realtime,
        )
        teams = prepare_teams(self, stage_inputs)
        applied_weights = teams.applied_weights
        league_strategy_policy = teams.league_strategy_policy
        home_strength, away_strength = teams.home_strength, teams.away_strength
        match_intelligence = teams.match_intelligence
        strength_diff, strength_quality = teams.strength_diff, teams.strength_quality
        asian_handicap, european_odds = teams.asian_handicap, teams.european_odds
        league_avg_goals = teams.league_avg_goals
        baseline = generate_goal_baseline(self, stage_inputs, teams)
        home_advantage = baseline.home_advantage
        base_home_lambda, base_away_lambda = baseline.base_home_lambda, baseline.base_away_lambda
        home_lambda = base_home_lambda
        away_lambda = base_away_lambda
        # 大小球盘口反解的市场总进球锚：用真实大小球终盘线 + 去水概率反推 implied_total，
        # 传入 λ 校准联合拟合，让 λ 总量同时贴合 1X2 与市场对总进球的定价（治本：缓解为
        # 拟合均势 1X2 而压低总进球）。仅在大小球盘口可用时生效，否则锚为 None（行为不变）。
        market_total_anchor = None
        try:
            ou_signal = self.postprocess_service.extract_over_under_market_signal(current_odds)
            if isinstance(ou_signal, dict) and ou_signal.get('available'):
                final_prices = ou_signal.get('final_prices') if isinstance(ou_signal.get('final_prices'), dict) else {}
                final_line = self._to_float(ou_signal.get('final_line'))
                if final_line and final_prices.get('available'):
                    market_total_anchor = self._implied_total_from_ou_line(
                        final_line,
                        self._to_float(final_prices.get('over_prob')) or 0.0,
                        self._to_float(final_prices.get('under_prob')) or 0.0,
                    )
        except Exception:
            market_total_anchor = None
        try:
            home_lambda, away_lambda, cal_diag = self.calibrate_lambdas_from_market(
                league_code=league_code,
                base_home_lambda=base_home_lambda,
                base_away_lambda=base_away_lambda,
                european_odds=european_odds,
                asian_handicap=asian_handicap,
                market_total_anchor=market_total_anchor,
                league_strategy_policy=league_strategy_policy,
            )
            realtime['context_applied']['lambda_calibration'] = cal_diag
        except Exception as exc:
            realtime['context_applied']['lambda_calibration'] = {'applied': False, 'error': str(exc)}
        try:
            home_lambda, away_lambda, market_ou_lambda_diag = self.apply_market_ou_calibration(
                home_lambda=home_lambda,
                away_lambda=away_lambda,
                current_odds=current_odds,
                strength_quality=strength_quality,
                asian_handicap=asian_handicap,
            )
            realtime['context_applied']['market_ou_lambda_calibration'] = market_ou_lambda_diag
        except Exception as exc:
            realtime['context_applied']['market_ou_lambda_calibration'] = {'applied': False, 'error': str(exc)}
        # 小球侧否决标志（两级解耦）：
        # ① under_low_water_veto（窄）：仅小球侧底水加成（under_low_water_nudge，最强「钱买小」信号）。
        #    抑制后续 λ 上抬环节（联赛学习上调 + 世界杯尾部上抬），让市场底水定调。
        #    保持窄口径：普通偏小盘口不应连 world_cup 尾部补偿一起关掉（fallback λ 本就低估进球）。
        # ② suppress_review_over_push（宽）：底水信号 或 大小球盘口显式偏小（goal_pressure == 'under'）。
        #    仅否决「复盘补大球」这条后置 over-push，避免把已定价小球的盘口（如 2.75 葡萄牙vs刚果、
        #    2.25 墨西哥vs南非）重新顶回大球；λ 上抬环节不受此标志影响。
        under_low_water_veto = False
        suppress_review_over_push = False
        try:
            _msig = market_ou_lambda_diag.get('market_signal') if isinstance(market_ou_lambda_diag, dict) else None
            if isinstance(_msig, dict):
                if _msig.get('under_low_water_nudge'):
                    under_low_water_veto = True
                if _msig.get('under_low_water_nudge') or _msig.get('goal_pressure') == 'under':
                    suppress_review_over_push = True
        except Exception:
            under_low_water_veto = False
            suppress_review_over_push = False
        try:
            wc_ref = analysis_context.get('world_cup_reference') if isinstance(analysis_context.get('world_cup_reference'), dict) else {}
            home_lambda, away_lambda, ou_learning_diag = self.apply_league_ou_learning(
                league_code=league_code,
                match_date=match_date,
                home_team=home_team,
                away_team=away_team,
                home_lambda=home_lambda,
                away_lambda=away_lambda,
                strength_diff=strength_diff,
                suppress_over_uplift=under_low_water_veto,
                stage_context={
                    'world_cup_stage_bucket': wc_ref.get('world_cup_stage_bucket'),
                    'stakes_distortion': bool((analysis_context.get('stakes_scenario') or {}).get('distortion')),
                },
            )
            realtime['context_applied']['league_over_under_learning'] = ou_learning_diag
        except Exception as exc:
            realtime['context_applied']['league_over_under_learning'] = {'applied': False, 'error': str(exc)}
        try:
            quant_adjustment = match_intelligence.get('quant_adjustment') if isinstance(match_intelligence, dict) else {}
            if isinstance(quant_adjustment, dict):
                home_scale = float(quant_adjustment.get('home_lambda_scale') or 1.0)
                away_scale = float(quant_adjustment.get('away_lambda_scale') or 1.0)
                home_lambda = max(0.15, home_lambda * home_scale)
                away_lambda = max(0.15, away_lambda * away_scale)
                realtime['context_applied']['match_intelligence_lambda_scale'] = {'home_lambda_scale': home_scale, 'away_lambda_scale': away_scale}
        except Exception as exc:
            realtime['context_applied']['match_intelligence_lambda_scale'] = {'error': str(exc)}

        # 世界杯 FIFA 兜底队力下，λ 被市场校准压低，高进球尾部（≥4 球）被系统性低估，
        # 复盘 18 场实测总进球均值 3.06 而模型最可能仅 2 球。对 world_cup 做尾部上抬：
        # 仅当合计 λ 低于联赛进球基准时按缺口补足，保持主客 λ 占比不变，
        # 真实球员数据缺失（fallback）时补偿更强。中位场次不翻盘，只拉起爆大球尾部质量。
        if league_code == 'world_cup':
            wc_ref = analysis_context.get('world_cup_reference') if isinstance(analysis_context.get('world_cup_reference'), dict) else {}
            stage_bucket = str(wc_ref.get('world_cup_stage_bucket') or '').strip()
            stakes_scenario_ctx = analysis_context.get('stakes_scenario') if isinstance(analysis_context.get('stakes_scenario'), dict) else {}
            stakes_distortion = bool(stakes_scenario_ctx.get('distortion'))
            total_lambda_pre = home_lambda + away_lambda
            target_total_lambda = float(league_avg_goals)
            uplift_diag = {
                'applied': False,
                'stage_bucket': stage_bucket,
                'stakes_distortion': stakes_distortion,
                'total_lambda_before': round(total_lambda_pre, 4),
            }
            if under_low_water_veto:
                uplift_diag['reason'] = 'under_low_water_veto'
                uplift_diag['uplift_policy'] = 'blocked_by_market_under'
                realtime['context_applied']['world_cup_tail_uplift'] = uplift_diag
            elif stage_bucket == 'knockout' and not (
                total_lambda_pre >= 2.9 and home_lambda >= 1.75 and (home_lambda - away_lambda) >= 0.55
            ):
                uplift_diag['reason'] = 'stage_knockout_default_block'
                uplift_diag['uplift_policy'] = 'knockout_guard'
                realtime['context_applied']['world_cup_tail_uplift'] = uplift_diag
            elif stage_bucket == 'group_md3' and stakes_distortion:
                uplift_diag['reason'] = 'group_md3_distortion_block'
                uplift_diag['uplift_policy'] = 'final_group_matchday_guard'
                realtime['context_applied']['world_cup_tail_uplift'] = uplift_diag
            elif total_lambda_pre > 0 and total_lambda_pre < target_total_lambda:
                gap_ratio = (target_total_lambda - total_lambda_pre) / target_total_lambda
                if stage_bucket == 'knockout':
                    close_rate = 0.18 if strength_quality == 'real' else 0.28
                    scale_cap = 1.06
                elif stage_bucket == 'group_md3':
                    close_rate = 0.16 if strength_quality == 'real' else 0.30
                    scale_cap = 1.08
                else:
                    close_rate = 0.36 if strength_quality != 'real' else 0.19
                    scale_cap = 1.12
                scale = 1.0 + gap_ratio * close_rate
                score_ceiling_boost = bool(
                    stage_bucket == 'group_md1_2'
                    and total_lambda_pre >= 2.85
                    and total_lambda_pre <= 3.35
                    and home_lambda >= 1.7
                    and (home_lambda - away_lambda) >= 0.45
                )
                if score_ceiling_boost:
                    scale += 0.02
                    scale_cap = max(scale_cap, 1.14)
                scale = min(scale, scale_cap)
                home_lambda *= scale
                away_lambda *= scale
                uplift_diag.update({
                    'applied': True,
                    'strength_quality': strength_quality,
                    'total_lambda_after': round(home_lambda + away_lambda, 4),
                    'scale': round(scale, 4),
                    'score_ceiling_boost': score_ceiling_boost,
                    'uplift_policy': 'stage_scaled_tail_uplift',
                })
                realtime['context_applied']['world_cup_tail_uplift'] = uplift_diag
            else:
                uplift_diag['reason'] = 'lambda_already_at_or_above_baseline'
                uplift_diag['uplift_policy'] = 'no_gap'
                realtime['context_applied']['world_cup_tail_uplift'] = uplift_diag

        home_xg = home_lambda * 0.8
        away_xg = away_lambda * 0.8
        xg_origin = 'lambda_proxy'
        from domain.xg_data import matchup_xg
        xg_path = Path(self.base_dir or Path(__file__).resolve().parents[1])/league_code/'team_xg_understat.json'
        independent_xg_diag = {'available': False, 'reason': 'missing_or_invalid_checked_xg'}
        try:
            # 不存在的可选输入不登记读取失败；真实存在但未冻结仍由读取门拒绝。
            if exists(xg_path) or xg_path.exists():
                xg_payload = json.loads(read_text(xg_path))
                independent_xg, independent_xg_diag = matchup_xg(
                    xg_payload, home_team, away_team, str(match_date)[:10])
                if independent_xg and xg_payload.get('schema') == 'identity_checked_xg_v1':
                    home_xg, away_xg = independent_xg
                    xg_origin = 'prior_date_understat_xg_xga'
        except (OSError, ValueError, TypeError, KeyError):
            independent_xg_diag = {'available': False, 'reason': 'missing_or_invalid_checked_xg'}
        realtime['context_applied']['independent_xg'] = independent_xg_diag
        h2h_home_wins = int(analysis_context.get('h2h_home_wins', 0))
        h2h_away_wins = int(analysis_context.get('h2h_away_wins', 0))
        h2h_draws = int(analysis_context.get('h2h_draws', 0))
        realtime['context_applied'].update({'h2h_home_wins': h2h_home_wins, 'h2h_away_wins': h2h_away_wins, 'h2h_draws': h2h_draws})

        fusion_result = fuse_models(
            self, stage_inputs, teams, baseline,
            FusionFeatureInputs(
                home_xg, away_xg, h2h_home_wins, h2h_away_wins, h2h_draws, xg_origin,
            ),
        )
        final_prob = fusion_result['final']
        execution_stages['market_fused'] = dict(final_prob)
        execution_stages['model_only'] = dict(fusion_result.get('model_only') or {})
        execution_stages['market'] = dict((fusion_result.get('market_fusion') or {}).get('market_probs') or {})
        arbitrate_posterior_result = arbitrate_posterior(self, PosteriorInputs(
            analysis_context=analysis_context,
            asian_handicap=asian_handicap,
            away_lambda=away_lambda,
            away_strength=away_strength,
            away_team=away_team,
            current_odds=current_odds,
            european_odds=european_odds,
            execution_stages=execution_stages,
            final_prob=final_prob,
            fusion_result=fusion_result,
            home_lambda=home_lambda,
            home_strength=home_strength,
            home_team=home_team,
            league_code=league_code,
            league_strategy_policy=league_strategy_policy,
            match_date=match_date,
            match_intelligence=match_intelligence,
            realtime=realtime,
            review_learning=review_learning,
            strength_diff=strength_diff,
            suppress_review_over_push=suppress_review_over_push,
        ), ledger_factory=AdjustmentLedger)
        adjustment_ledger = arbitrate_posterior_result.adjustment_ledger
        anchor_ranked_probabilities = arbitrate_posterior_result.anchor_ranked_probabilities
        arbitrator = arbitrate_posterior_result.arbitrator
        confidence = arbitrate_posterior_result.confidence
        draw_guard_diag = arbitrate_posterior_result.draw_guard_diag
        experience_gate_locked = arbitrate_posterior_result.experience_gate_locked
        experience_gate_prob = arbitrate_posterior_result.experience_gate_prob
        experience_gate_side = arbitrate_posterior_result.experience_gate_side
        final_prob = arbitrate_posterior_result.final_prob
        historical_odds_reference = arbitrate_posterior_result.historical_odds_reference
        lightweight_rag_decision = arbitrate_posterior_result.lightweight_rag_decision
        live_adj_diag = arbitrate_posterior_result.live_adj_diag
        main_prediction = arbitrate_posterior_result.main_prediction
        market_sentiment = arbitrate_posterior_result.market_sentiment
        match_intel_diag = arbitrate_posterior_result.match_intel_diag
        match_intelligence = arbitrate_posterior_result.match_intelligence
        model_fusion_analysis = arbitrate_posterior_result.model_fusion_analysis
        operation_adj_diag = arbitrate_posterior_result.operation_adj_diag
        over_under = arbitrate_posterior_result.over_under
        ranked_probabilities = arbitrate_posterior_result.ranked_probabilities
        real_ou_outcome_diag = arbitrate_posterior_result.real_ou_outcome_diag
        review_outcome_diag = arbitrate_posterior_result.review_outcome_diag
        sentiment_adj_diag = arbitrate_posterior_result.sentiment_adj_diag
        upset_potential = arbitrate_posterior_result.upset_potential
        xg_overheat_diag = arbitrate_posterior_result.xg_overheat_diag
        xg_overheat_flag = arbitrate_posterior_result.xg_overheat_flag
        guard_direction_result = guard_direction(self, DirectionInputs(
            adjustment_ledger=adjustment_ledger,
            anchor_ranked_probabilities=anchor_ranked_probabilities,
            arbitrator=arbitrator,
            confidence=confidence,
            current_odds=current_odds,
            draw_guard_diag=draw_guard_diag,
            european_odds=european_odds,
            execution_stages=execution_stages,
            experience_gate_locked=experience_gate_locked,
            experience_gate_prob=experience_gate_prob,
            experience_gate_side=experience_gate_side,
            final_prob=final_prob,
            home_advantage=home_advantage,
            league_code=league_code,
            league_strategy_policy=league_strategy_policy,
            main_prediction=main_prediction,
            market_sentiment=market_sentiment,
            match_date=match_date,
            match_intel_diag=match_intel_diag,
            operation_adj_diag=operation_adj_diag,
            ranked_probabilities=ranked_probabilities,
            realtime=realtime,
            review_outcome_diag=review_outcome_diag,
            sentiment_adj_diag=sentiment_adj_diag,
            upset_potential=upset_potential,
        ))
        home_venue_draw_enabled = guard_direction_result.home_venue_draw_enabled
        home_venue_market_draw_floor = guard_direction_result.home_venue_market_draw_floor
        home_venue_gap_threshold = guard_direction_result.home_venue_gap_threshold
        confidence = guard_direction_result.confidence
        final_prob = guard_direction_result.final_prob
        league_final_direction_diag = guard_direction_result.league_final_direction_diag
        main_prediction = guard_direction_result.main_prediction
        ranked_probabilities = guard_direction_result.ranked_probabilities
        calibrate_outcomes_result = calibrate_outcomes(self, CalibrationInputs(
            home_venue_draw_enabled=home_venue_draw_enabled,
            home_venue_market_draw_floor=home_venue_market_draw_floor,
            home_venue_gap_threshold=home_venue_gap_threshold,
            adjustment_ledger=adjustment_ledger,
            analysis_context=analysis_context,
            applied_weights=applied_weights,
            arbitrator=arbitrator,
            away_team=away_team,
            confidence=confidence,
            current_odds=current_odds,
            european_odds=european_odds,
            execution_stages=execution_stages,
            experience_gate_locked=experience_gate_locked,
            final_prob=final_prob,
            historical_odds_reference=historical_odds_reference,
            home_advantage=home_advantage,
            home_team=home_team,
            league_code=league_code,
            league_final_direction_diag=league_final_direction_diag,
            league_strategy_policy=league_strategy_policy,
            match_date=match_date,
            main_prediction=main_prediction,
            match_intelligence=match_intelligence,
            model_fusion_analysis=model_fusion_analysis,
            ranked_probabilities=ranked_probabilities,
            realtime=realtime,
            review_outcome_diag=review_outcome_diag,
            upset_potential=upset_potential,
            xg_overheat_diag=xg_overheat_diag,
            xg_overheat_flag=xg_overheat_flag,
        ))
        actuarial = calibrate_outcomes_result.actuarial
        actuarial_cutoff = calibrate_outcomes_result.actuarial_cutoff
        actuarial_draw_input = calibrate_outcomes_result.actuarial_draw_input
        confidence = calibrate_outcomes_result.confidence
        dc_model = calibrate_outcomes_result.dc_model
        effective_rho = calibrate_outcomes_result.effective_rho
        final_prob = calibrate_outcomes_result.final_prob
        main_prediction = calibrate_outcomes_result.main_prediction
        match_intelligence = calibrate_outcomes_result.match_intelligence
        ranked_probabilities = calibrate_outcomes_result.ranked_probabilities
        rank_scores_result = rank_scores(self, ScoreInputs(
            actuarial=actuarial,
            actuarial_cutoff=actuarial_cutoff,
            actuarial_draw_input=actuarial_draw_input,
            away_lambda=away_lambda,
            confidence=confidence,
            current_odds=current_odds,
            dc_model=dc_model,
            effective_rho=effective_rho,
            final_prob=final_prob,
            home_lambda=home_lambda,
            league_code=league_code,
            league_strategy_policy=league_strategy_policy,
            main_prediction=main_prediction,
            match_intelligence=match_intelligence,
            over_under=over_under,
            ranked_probabilities=ranked_probabilities,
            realtime=realtime,
            review_learning=review_learning,
            sentiment_adj_diag=sentiment_adj_diag,
            strength_diff=strength_diff,
            upset_potential=upset_potential,
        ))
        score_probs = rank_scores_result.score_probs
        score_result = rank_scores_result.score_result
        top_scores = rank_scores_result.top_scores
        realtime['context_applied']['adjustment_ledger'] = adjustment_ledger.snapshot()
        realtime['context_applied']['posterior_outcome_pipeline'] = adjustment_ledger.snapshot()
        realtime['context_applied']['draw_mass_attribution'] = self._build_draw_mass_attribution_summary(
            league_code=league_code,
            model_only_prob=(model_fusion_analysis.get('stage1_model_only') if isinstance(model_fusion_analysis, dict) else None),
            fusion_prob=execution_stages.get('market_fused'),
            live_diag=live_adj_diag if isinstance(live_adj_diag, dict) else {},
            review_diag=review_outcome_diag if isinstance(review_outcome_diag, dict) else {},
            match_intel_diag=match_intel_diag if isinstance(match_intel_diag, dict) else {},
            real_ou_diag=real_ou_outcome_diag if isinstance(real_ou_outcome_diag, dict) else {},
            draw_guard_diag=draw_guard_diag if isinstance(draw_guard_diag, dict) else {},
            final_prob=final_prob, execution_stages=execution_stages,
            adjustment_ledger=adjustment_ledger.snapshot())
        execution_stages['final'] = dict(final_prob)
        realtime['context_applied']['execution_provenance'] = freeze_execution(
            self._execution_manifest, self._execution_stamps,
            league=league_code, match_date=match_date, stages=execution_stages,
            inputs={'current_odds': current_odds, 'analysis_context': analysis_context,
                    'review_learning': review_learning},
        )
        total_goals = self.postprocess_service.compute_total_goals_distribution(score_result.get('score_probs', {}), max_bucket=7)
        total_goals, review_total_goals_diag = self.postprocess_service.apply_three_layer_total_goals_adjustment(
            total_goals,
            league_code=league_code,
            predicted_outcome_label=main_prediction,
            strength_diff=strength_diff,
            current_odds=current_odds,
            review_learning=review_learning,
            total_lambda=home_lambda + away_lambda,
            over_under=over_under,
            match_intelligence=match_intelligence,
        )
        realtime['context_applied']['review_total_goals_adjustment'] = review_total_goals_diag

        realtime['context_applied']['tri_axis_consistency'] = self.compute_tri_axis_consistency(
            final_prob=final_prob,
            over_under=over_under,
            operation_pattern=realtime['context_applied'].get('market_operation_pattern'),
            european_odds=european_odds,
            asian_handicap=current_odds.get('亚值') if isinstance(current_odds, dict) else None,
            kelly=current_odds.get('凯利') if isinstance(current_odds, dict) else None,
            over_under_odds=current_odds.get('大小球') if isinstance(current_odds, dict) else None,
        )

        probability_key = {'主胜': 'home_win', '平局': 'draw', '客胜': 'away_win'}.get(main_prediction)
        probability_confidence = float(final_prob.get(probability_key) or 0.0) if probability_key else 0.0
        decision_confidence = float(confidence)
        realtime['context_applied']['confidence_contract'] = {
            'probability_confidence': round(probability_confidence, 6),
            'decision_confidence': round(decision_confidence, 6),
            'legacy_confidence_semantics': 'decision_confidence',
        }

        return {
            'applied_weights': applied_weights,
            'home_strength': home_strength,
            'away_strength': away_strength,
            'match_intelligence': match_intelligence,
            'strength_diff': strength_diff,
            'asian_handicap': asian_handicap,
            'european_odds': european_odds,
            'fusion_result': fusion_result,
            'final_probabilities': final_prob,
            'ranked_probabilities': ranked_probabilities,
            'main_prediction': main_prediction,
            'confidence': decision_confidence,
            'probability_confidence': probability_confidence,
            'decision_confidence': decision_confidence,
            'historical_odds_reference': historical_odds_reference,
            'upset_potential': upset_potential,
            'top_scores': top_scores,
            'score_probs': score_probs,
            'total_goals': total_goals,
            'home_lambda': home_lambda,
            'lightweight_rag_decision': lightweight_rag_decision,
            'away_lambda': away_lambda,
            'over_under': over_under,
            'tri_axis_consistency': realtime['context_applied'].get('tri_axis_consistency'),
        }
