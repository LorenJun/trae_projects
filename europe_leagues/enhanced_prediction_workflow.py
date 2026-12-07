#!/usr/bin/env python3
"""模块说明：作为增强预测主编排器，协调实时刷新、核心推理、后处理、写回与归档流程。

增强版预测比赛流程
整合多模型融合、智能缓存、动态权重调整的完整预测系统"""

import os
import re
import sys
import json
from datetime import datetime
from typing import Dict, List, Optional, Any, Tuple
import logging
from logging.handlers import RotatingFileHandler

from runtime.code_version import require_current_code, verified_prediction

from collectors.odds_snapshots import OddsSnapshotRepository
from domain.betting_decision import apply_betting_decision
from domain.intelligence import MatchIntelligenceEngine
from domain.inference import InferencePipelineService
from domain.league_model_profile import LeagueModelProfileResolver
from domain.market_policy import MarketPolicyResolver
from domain.league_strategies import LeagueStrategyRegistry
from domain.live import LiveRefreshService
from domain.market_quality import enforce_full_real_market_gate
from domain.publication import complete_risk_review, validate_for_publication
from storage.frozen_inputs import isolated_run, bind_snapshot, release_snapshot, open, read_text
from domain.outcome_calibration import build_top1_calibration_from_archive
from domain.persistence import PredictionPersistenceService
from domain.postprocess import PredictionPostprocessService
from domain.rag import LightweightRAGService
from domain.reporting import PredictionReportService
from domain.review_learning import PredictionReviewLearningService
from domain.team_strength import TeamStrengthService
from domain.upset import UpsetAnalyzer
from domain.writeback import TeamsWritebackGateway
from runtime.paths import get_default_paths
from collectors.aliasing import load_team_alias_map, normalize_team_name
from domain.group_stakes import assess_stakes_scenario

# 添加项目路径
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

# 导入机器学习模型
from domain.features import (
    LeagueOverUnderLearning,
    TeamEWMALearning,
)
from domain.odds import (
    HistoricalOddsReference,
)
from models import MultiModelFusion, PoissonModel
from result_manager import ResultManager
from storage.ratings import RatingService
from agent_runtime_registry import ensure_runtime_profile, get_runtime_profile
from runtime.cache import PredictionCache

# 配置日志
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
RUNTIME_DIR = str(get_default_paths(SCRIPT_DIR).ensure_runtime_dir())

logger = logging.getLogger(__name__)


ROUND_HEADER_RE = re.compile(r"^### 第(\d+)轮(?:（收官轮）)?\s*$")
TABLE_ROW_RE = re.compile(
    r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*(.*?)\s*\|\s*$"
)
DATE_TOKEN_RE = re.compile(r"\b\d{1,2}-\d{1,2}\b")


def validate_schedule_cache_payload(
    payload: Any,
    *,
    league_code: str,
    match_date: str,
    alias_map: Optional[Dict[str, Dict[str, str]]] = None,
) -> Dict[str, Any]:
    status = {
        'status': 'invalid',
        'reason': 'invalid_payload',
        'matches': [],
    }
    if not isinstance(payload, dict):
        return status

    payload_date = str(payload.get('date') or '').strip()
    if payload_date and payload_date != match_date:
        status['reason'] = 'payload_date_mismatch'
        return status

    date_click = payload.get('date_click')
    if isinstance(date_click, dict) and date_click.get('clicked') is False:
        status['reason'] = 'date_click_failed'
        return status

    raw_matches = payload.get('matches')
    if not isinstance(raw_matches, list) or not raw_matches:
        status['reason'] = 'missing_matches'
        return status

    requested_tokens = set()
    match = re.match(r'^(\d{4})-(\d{2})-(\d{2})$', str(match_date or '').strip())
    if match:
        requested_tokens = {f"{match.group(2)}-{match.group(3)}", f"{int(match.group(2))}-{int(match.group(3))}"}

    normalized_matches = []
    seen_keys = set()
    aliases = alias_map or {}
    for row in raw_matches:
        if not isinstance(row, dict):
            continue
        home_team = str(row.get('home_team') or '').strip()
        away_team = str(row.get('away_team') or '').strip()
        if not home_team or not away_team:
            continue
        raw_text = str(row.get('raw_text') or '').strip()
        embedded_tokens = set(DATE_TOKEN_RE.findall(raw_text))
        if embedded_tokens and requested_tokens and embedded_tokens.isdisjoint(requested_tokens):
            continue
        normalized_home = normalize_team_name(league_code, home_team, aliases) or home_team
        normalized_away = normalize_team_name(league_code, away_team, aliases) or away_team
        key = (normalized_home, normalized_away)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        normalized_matches.append(
            {
                'home_team': home_team,
                'away_team': away_team,
                'match_time': str(row.get('kickoff_time') or row.get('time') or '').strip(),
                'match_id': str(row.get('match_id') or '').strip(),
                'current_odds': None,
                '_source': 'okooo_schedule',
            }
        )

    if not normalized_matches:
        status['reason'] = 'no_valid_rows'
        return status

    status['status'] = 'valid'
    status['reason'] = 'ok'
    status['matches'] = normalized_matches
    return status


def _configure_logger() -> None:
    if logger.handlers:
        return
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    file_handler = RotatingFileHandler(
        os.path.join(RUNTIME_DIR, 'enhanced_prediction.log'),
        maxBytes=10 * 1024 * 1024,
        backupCount=2,
        encoding='utf-8',
        delay=True,
    )
    file_handler.setFormatter(formatter)
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    logger.propagate = False


_configure_logger()

# 定义联赛配置
LEAGUE_CONFIG = {
    'premier_league': {
        'name': '英超',
        'code': 'premier_league',
        'teams': ['切尔西', '曼联', '利物浦', '阿森纳', '曼城', '阿斯顿维拉', '诺丁汉森林', '布莱顿', '布伦特福德', '富勒姆', '伯恩茅斯', '水晶宫', '埃弗顿', '狼队', '西汉姆联', '热刺', '利兹联', '伯恩利', '桑德兰'],
        # avg_goals：全场总进球均值，作为泊松 λ 基线。2026-27 实测 2.79（n=33）+ 多季长期
        # 约 2.8，取 2.75 略上调（原 2.7 略偏低，使比分矩阵中心更贴合真实进球分布）。
        'avg_goals': 2.75
    },
    'serie_a': {
        'name': '意甲',
        'code': 'serie_a',
        'teams': ['国际米兰', 'AC米兰', '尤文图斯', '那不勒斯', '罗马', '亚特兰大', '拉齐奥', '佛罗伦萨', '博洛尼亚', '乌迪内斯'],
        # 意甲为体系标杆（胜平负 75%），avg_goals 与其 score_distribution_profile 深度耦合。
        # 曾试 2.5→2.55（贴近 2026-27 实测 2.59），但 136 场离线 A/B 显示比分 top3 39.3→32.1、
        # 大小球 64.3→57.1 全面回退——微调进球基线破坏了比分模板对齐。故保持标杆值 2.5。
        'avg_goals': 2.5
    },
    'bundesliga': {
        'name': '德甲',
        'code': 'bundesliga',
        'teams': ['拜仁慕尼黑', '多特蒙德', '勒沃库森', '斯图加特', '柏林联合', '霍芬海姆', '法兰克福', '门兴格拉德巴赫', '沃尔夫斯堡', '美因茨'],
        # 德甲为五大最高进球联赛：2026-27 实测高达 3.62（n=16 偏小不全取），长期约 3.1~3.2。
        # 原 2.9 明显偏低导致比分矩阵中心塌向低比分（score-top1 命中 0%）。保守上调至 3.15。
        'avg_goals': 3.15
    },
    'ligue_1': {
        'name': '法甲',
        'code': 'ligue_1',
        'teams': ['巴黎圣日耳曼', '马赛', '摩纳哥', '里尔', '里昂', '朗斯', '雷恩', '尼斯', '洛里昂', '斯特拉斯堡'],
        # 2026-27 全量实测 2.89（n=19），但含盘口的可评估子集偏低比分，上调至 2.65 会拖累
        # 大小球命中（A/B 实测 47→35%）。取 2.45，仅在原 2.4 基础上轻微上调以避免过拟合。
        'avg_goals': 2.45
    },
    'la_liga': {
        'name': '西甲',
        'code': 'la_liga',
        'teams': ['巴塞罗那', '皇家马德里', '马德里竞技', '塞维利亚', '皇家社会', '比利亚雷亚尔', '贝蒂斯', '瓦伦西亚', '毕尔巴鄂竞技', '奥萨苏纳'],
        # 2026-27 实测 2.76（n=49）高于长期约 2.5，取折中 2.65（原 2.6 轻微上调）。
        'avg_goals': 2.65
    },
    'europa_league': {
        'name': '欧联',
        'code': 'europa_league',
        'teams': [],
        'avg_goals': 2.75
    },
    'champions_league': {
        'name': '欧冠',
        'code': 'champions_league',
        'teams': [],
        'avg_goals': 2.9
    },
    'uefa_nations_league': {
        'name': '欧国联',
        'code': 'uefa_nations_league',
        'teams': [],
        # 国家队赛事样本尚不足以独立拟合，先采用保守共享基线并保持 archive_only。
        'avg_goals': 2.55
    },
    'international': {
        'name': '国家队赛事',
        'code': 'international',
        'teams': [],
        # 非世界杯、非欧国联的国家队正式赛事统一入口；不套用五大联赛策略。
        'avg_goals': 2.55
    },
    'conference_league': {
        'name': '欧协联',
        'code': 'conference_league',
        'teams': [],
        'avg_goals': 2.7
    },
    'friendly': {
        'name': '友谊赛',
        'code': 'friendly',
        'teams': [],
        'avg_goals': 2.7
    },
    'world_cup': {
        'name': '世界杯',
        'code': 'world_cup',
        'teams': [
            '墨西哥', '南非', '韩国', '捷克',
            '加拿大', '波黑', '卡塔尔', '瑞士',
            '巴西', '摩洛哥', '海地', '苏格兰',
            '美国', '巴拉圭', '澳大利亚', '土耳其',
            '德国', '库拉索', '科特迪瓦', '厄瓜多尔',
            '荷兰', '日本', '瑞典', '突尼斯',
            '比利时', '埃及', '伊朗', '新西兰',
            '西班牙', '佛得角', '沙特', '乌拉圭',
            '法国', '塞内加尔', '伊拉克', '挪威',
            '阿根廷', '阿尔及利亚', '奥地利', '约旦',
            '葡萄牙', '刚果民主共和国', '乌兹别克斯坦', '哥伦比亚',
            '英格兰', '克罗地亚', '加纳', '巴拿马'
        ],
        'avg_goals': 2.85
    },
    'eliteserien': {
        'name': '挪超',
        'code': 'eliteserien',
        'teams': [],
        'avg_goals': 2.9
    }
}

class DynamicWeightAdjuster:
    """动态权重调整器 - 根据历史准确率调整模型权重"""
    
    def __init__(self, history_file: str = ''):
        if not history_file:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            history_file = os.path.join(base_dir, '.okooo-scraper', 'runtime', 'accuracy_stats.json')
        self.history_file = history_file
        self.accuracy_history = self._load_history()
        # 调权保护机制：样本不足时避免“乱调”
        self.min_league_samples = 90          # 60 场训练 + 至少 30 场逐日验证
        self.min_model_samples = 60
        self.max_adjustment_ratio = 0.5       # 拟合结果固定一半收缩到基线
        self.shrink_base = 0.5
    
    def _load_history(self) -> Dict:
        """加载历史准确率数据"""
        if os.path.exists(self.history_file):
            try:
                with open(self.history_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"加载历史数据失败: {e}")
        return {}
    
    @staticmethod
    def _normalize_weights(weights: Dict[str, float]) -> Dict[str, float]:
        total_weight = sum(weights.values())
        if total_weight <= 0:
            return MultiModelFusion.MODEL_WEIGHTS.copy()
        return {k: v / total_weight for k, v in weights.items()}

    def _validated_weights(self, league_code: str, match_date: Optional[str]):
        """冻结赛前证据按日期验证；无 cutoff 时保持默认权重。"""
        base_weights = MultiModelFusion.base_weights_for_league(league_code)
        from storage.frozen_inputs import snapshot_state
        state = snapshot_state()
        if state is not None:
            manifest = state.get("manifest") or {}
            weights = (manifest.get("parameters") or {}).get("fusion_weights")
            if isinstance(weights, dict) and set(weights) == set(base_weights):
                import math
                if all(isinstance(v, (int, float)) and math.isfinite(v) and v >= 0
                       for v in weights.values()) and sum(weights.values()) > 0:
                    return self._normalize_weights(weights), {
                        "_fusion_learning": {"enabled": False, "reason": "frozen_manifest_weights"}}
            state["gaps"].append("fusion_parameters_not_registered")
            return base_weights, {
                "_fusion_learning": {"enabled": False, "reason": "unqualified_legacy_shadow_baseline"}}
        if not match_date:
            return base_weights, {}
        from domain.model_validation import build_model_evaluation
        from domain.fusion_learning import validated_fusion_weights
        from storage.archive import PredictionArchiveStore

        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(self.history_file)))
        archive = PredictionArchiveStore(base_dir).load()
        evidence = build_model_evaluation(archive, before_date=match_date)
        validation = (evidence["by_league"].get(league_code) or {}).get("model_validation") or {}
        fitted, learning_diag = validated_fusion_weights(
            archive, league=league_code, cutoff=match_date, base_weights=base_weights)
        validation["_fusion_learning"] = learning_diag
        selected = fitted if fitted is not None else base_weights
        # 历史归档或训练验收不能恢复显式停用的分支。
        selected = {name: value if base_weights.get(name, 0) > 0 else 0.0
                    for name, value in selected.items()}
        return self._normalize_weights(selected), validation

    def get_adjusted_weights(self, league_code: str, match_date: Optional[str] = None) -> Dict[str, float]:
        return self._validated_weights(league_code, match_date)[0]

    def get_adjustment_diagnostics(self, league_code: str, match_date: Optional[str] = None) -> Dict[str, Any]:
        """返回调权诊断信息，便于在预测输出中解释权重来源。"""
        base_weights = MultiModelFusion.base_weights_for_league(league_code)
        by_league = self.accuracy_history.get('by_league', {})
        league_acc = by_league.get(league_code, {}) if isinstance(by_league, dict) else {}
        legacy_total_predictions = int(league_acc.get('total_predictions', 0) or 0)

        final, validation = self._validated_weights(league_code, match_date)
        total_predictions = int((validation.get('final') or {}).get('sample_count') or 0)
        fusion_learning = validation.get('_fusion_learning') or {}
        has_enough_samples = bool(fusion_learning.get('enabled'))

        return {
            'league_code': league_code,
            'league_total_predictions': total_predictions,
            'min_league_samples': self.min_league_samples,
            'min_model_samples': self.min_model_samples,
            'max_adjustment_ratio': self.max_adjustment_ratio,
            'shrink_base': self.shrink_base,
            'has_enough_samples': has_enough_samples,
            'league_weight_factor': 1.0,
            'confidence_adjustment': 0.0,
            'legacy_total_predictions_diagnostic_only': legacy_total_predictions,
            'weight_reason': fusion_learning.get('reason') or "insufficient_certified_validation",
            'conditional_fusion_learning': fusion_learning,
            'model_accuracy_source': "frozen_verified_prematch_measured" if match_date else "unavailable_without_cutoff",
            'league_win_accuracy': float(((validation.get('final') or {}).get('after') or {}).get('top1_accuracy') or 0),
            'league_score_accuracy': 0.0,
            'league_ou_accuracy': 0.0,
            'model_accuracy_keys': sorted(k for k in validation if k in base_weights),
            'model_accuracy': {k: summary["after"].get("top1_accuracy", 0) / 100 for k, summary in validation.items() if k in base_weights},
            'top_weight_drivers': [k for k in base_weights if final.get(k, 0) > base_weights[k]] if has_enough_samples else [],
            'base_weights': base_weights,
            'retired_components': ['ensemble', *MultiModelFusion.LEAGUE_RETIRED_COMPONENTS.get(league_code, ())],
            'retirement_reason': "explicit_policy_after_component_ablation",
            'retirement_is_certified_gain': False,
            'final_weights': final,
            'evidence_cutoff_exclusive': match_date or "",
            'weight_validation': "certified_expanding_conditional_fusion" if match_date else "no_cutoff_default_weights",
            'measured_model_validation': validation,
        }

class TeamDataManager(TeamStrengthService):
    """兼容别名，后续逐步移除。"""

    pass


class EnhancedPredictor:
    """增强版预测器 - 整合所有功能"""

    def __init__(self, base_dir: str = None):
        self.base_dir = base_dir or os.path.dirname(os.path.abspath(__file__))
        self.paths = get_default_paths(self.base_dir)
        self.writeback = TeamsWritebackGateway(self.base_dir)
        self.league_model_profile = LeagueModelProfileResolver(self.base_dir)
        self.market_policy_resolver = MarketPolicyResolver(self.base_dir)
        self.team_manager = TeamStrengthService(self.base_dir, profile_resolver=self.league_model_profile)
        self.league_ou_learning = LeagueOverUnderLearning(self.base_dir)
        self.team_ewma_learning = TeamEWMALearning(self.base_dir)
        self.odds_reference = HistoricalOddsReference(list(LEAGUE_CONFIG.keys()), self.base_dir)
        self.snapshot_repository = OddsSnapshotRepository(self.base_dir, self.odds_reference)
        self.reporting_service = PredictionReportService(LEAGUE_CONFIG)
        self.upset_analyzer = UpsetAnalyzer(self.base_dir, LEAGUE_CONFIG)
        self.match_intelligence_engine = MatchIntelligenceEngine(self.base_dir, self.writeback, self.team_ewma_learning)
        self.weight_adjuster = DynamicWeightAdjuster()
        self.cache = PredictionCache()
        self.result_manager = ResultManager(base_dir=self.base_dir)
        self.rating_service = RatingService(self.base_dir)
        self.postprocess_service = PredictionPostprocessService(LEAGUE_CONFIG, self.base_dir)
        self.rag_service = LightweightRAGService(self.base_dir)
        self.review_learning_service = PredictionReviewLearningService(self.base_dir)
        self.persistence_service = PredictionPersistenceService(self.base_dir, self.cache, self.result_manager)
        # 初始化多模型融合
        self.model_fusion = MultiModelFusion()
        self.poisson_model = PoissonModel()
        self.live_refresh_service = LiveRefreshService(self.base_dir, LEAGUE_CONFIG, self.team_ewma_learning)
        self.inference_service = InferencePipelineService(
            league_config=LEAGUE_CONFIG,
            team_manager=self.team_manager,
            match_intelligence_engine=self.match_intelligence_engine,
            odds_reference=self.odds_reference,
            upset_analyzer=self.upset_analyzer,
            model_fusion=self.model_fusion,
            poisson_model=self.poisson_model,
            weight_adjuster=self.weight_adjuster,
            league_ou_learning=self.league_ou_learning,
            postprocess_service=self.postprocess_service,
            rating_service=self.rating_service,
            profile_resolver=self.league_model_profile,
            market_policy_resolver=self.market_policy_resolver,
            base_dir=self.base_dir,
        )
        self.runtime_profile = get_runtime_profile(
            ["data_collector", "match_analyzer", "odds_analyzer"]
        )

    def _memory_file_path(self) -> str:
        return self.persistence_service.memory_file_path()

    def _format_memory_prediction_entry(self, result: Dict[str, Any]) -> str:
        return self.persistence_service.format_memory_prediction_entry(result)

    @staticmethod
    def _normalize_probs(p: Dict[str, float]) -> Dict[str, float]:
        return PredictionPostprocessService.normalize_probs(p)

    @staticmethod
    def _refresh_cached_confidence(result: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(result, dict):
            return result
        final_probabilities = result.get('final_probabilities') if isinstance(result.get('final_probabilities'), dict) else {}
        raw_confidence = max(
            [float(value or 0.0) for value in final_probabilities.values()],
            default=float(result.get('confidence') or 0.0),
        )
        applied_weights = (
            result.get('applied_model_weights')
            if isinstance(result.get('applied_model_weights'), dict)
            else result.get('applied_weights')
        )
        # 旧缓存的加减置信度并无比赛日前认证证据，不能重新带入当前决策。
        applied_weights = dict(applied_weights) if isinstance(applied_weights, dict) else {}
        applied_weights['confidence_adjustment'] = 0.0
        applied_weights['league_weight_factor'] = 1.0
        applied_weights['weight_reason'] = '缓存置信度按缓存概率恢复，不使用旧统计加成'
        for key in ('applied_weights', 'applied_model_weights'):
            if isinstance(result.get(key), dict):
                result[key] = {**result[key], 'confidence_adjustment': 0.0, 'league_weight_factor': 1.0}
        adjusted_confidence, confidence_diag = InferencePipelineService._calibrate_confidence_with_league_learning(
            confidence=raw_confidence,
            applied_weights=applied_weights if isinstance(applied_weights, dict) else {},
        )
        prediction_key = {
            '主胜': 'home_win',
            '平局': 'draw',
            '客胜': 'away_win',
        }.get(str(result.get('prediction') or '').strip())
        probability_confidence = (
            float(final_probabilities.get(prediction_key) or 0.0)
            if prediction_key
            else raw_confidence
        )
        result['confidence'] = adjusted_confidence
        result['probability_confidence'] = probability_confidence
        result['decision_confidence'] = adjusted_confidence
        realtime = result.get('realtime') if isinstance(result.get('realtime'), dict) else {}
        context_applied = realtime.get('context_applied') if isinstance(realtime.get('context_applied'), dict) else {}
        context_applied['league_confidence_adjustment'] = confidence_diag
        realtime['context_applied'] = context_applied
        result['realtime'] = realtime
        return result

    def _compute_total_goals_distribution(
        self,
        score_probs: Dict[str, float],
        max_bucket: int = 7,
    ) -> Dict[str, Any]:
        return self.postprocess_service.compute_total_goals_distribution(score_probs, max_bucket=max_bucket)

    def _extract_decimal_odds_1x2(self, current_odds: Optional[Dict[str, Any]]) -> Dict[str, Optional[float]]:
        return self.postprocess_service.extract_decimal_odds_1x2(current_odds)

    @staticmethod
    def _parse_handicap_value(value: Any) -> Optional[float]:
        """Parse asian handicap text/value into a numeric line from home-team perspective.

        Convention:
        - Negative: home gives handicap
        - Positive: away gives handicap
        """
        if value is None:
            return None
        if isinstance(value, (int, float)):
            v = float(value)
            return v if abs(v) > 1e-9 else 0.0

        s = str(value).strip()
        if not s:
            return None

        # Numeric forms like -0.5 / 0.25 / 0.5/1
        try:
            if "/" in s and not any(ch in s for ch in "球平受让"):
                parts = [float(x) for x in s.split("/") if x]
                if parts:
                    return sum(parts) / len(parts)
            return float(s)
        except Exception:
            pass

        mapping = {
            "平手": 0.0,
            "平手/半球": -0.25,
            "平/半": -0.25,
            "半球": -0.5,
            "半球/一球": -0.75,
            "半/一": -0.75,
            "一球": -1.0,
            "一球/球半": -1.25,
            "一/球半": -1.25,
            "球半": -1.5,
            "球半/两球": -1.75,
            "两球": -2.0,
            "两球/两球半": -2.25,
            "两球半": -2.5,
            "受让平手": 0.0,
            "受让平手/半球": 0.25,
            "受让平/半": 0.25,
            "受让半球": 0.5,
            "受让半球/一球": 0.75,
            "受让半/一": 0.75,
            "受让一球": 1.0,
            "受让一球/球半": 1.25,
            "受让一/球半": 1.25,
            "受让球半": 1.5,
            "受让球半/两球": 1.75,
            "受让两球": 2.0,
            "受让两球/两球半": 2.25,
            "受让两球半": 2.5,
        }
        s = s.replace(" ", "")
        if s in mapping:
            return mapping[s]
        return None

    def _detect_market_odds_anomaly(
        self,
        league_code: str,
        european_odds: Optional[Dict[str, Any]],
        asian_handicap: Optional[Dict[str, Any]] = None,
        base_home_lambda: Optional[float] = None,
        base_away_lambda: Optional[float] = None,
    ) -> Dict[str, Any]:
        return self.inference_service.detect_market_odds_anomaly(
            league_code=league_code,
            european_odds=european_odds,
            asian_handicap=asian_handicap,
            base_home_lambda=base_home_lambda,
            base_away_lambda=base_away_lambda,
        )

    @staticmethod
    def _kelly_fraction(p: float, odds: float) -> Optional[float]:
        return PredictionPostprocessService.kelly_fraction(p, odds)

    def _build_kelly_staking(
        self,
        final_probabilities: Dict[str, float],
        current_odds: Optional[Dict[str, Any]],
        predicted_outcome: Optional[str] = None,
        cap_half: float = 0.05,
        cap_quarter: float = 0.03,
    ) -> Dict[str, Any]:
        return self.postprocess_service.build_kelly_staking(
            final_probabilities=final_probabilities,
            current_odds=current_odds,
            predicted_outcome=predicted_outcome,
            cap_half=cap_half,
            cap_quarter=cap_quarter,
        )

    def _apply_dynamic_weights(self, league_code: str) -> Dict[str, Any]:
        return self.inference_service.apply_dynamic_weights(league_code)

    def compare_with_historical_odds(self, league_code: str, current_odds: Dict, top_k: int = 5) -> Dict:
        """对比当前赔率与历史相似盘路。"""
        return self.odds_reference.find_similar_matches(
            league_code=league_code,
            current_odds=current_odds,
            top_k=top_k
        )

    def _calibrate_lambdas_from_market(
        self,
        league_code: str,
        base_home_lambda: float,
        base_away_lambda: float,
        european_odds: Optional[Dict[str, Any]],
        asian_handicap: Optional[Dict[str, Any]] = None,
    ) -> tuple[float, float, Dict[str, Any]]:
        return self.inference_service.calibrate_lambdas_from_market(
            league_code=league_code,
            base_home_lambda=base_home_lambda,
            base_away_lambda=base_away_lambda,
            european_odds=european_odds,
            asian_handicap=asian_handicap,
        )

    def _apply_league_ou_learning(
        self,
        league_code: str,
        match_date: str,
        home_team: str,
        away_team: str,
        home_lambda: float,
        away_lambda: float,
        strength_diff: float,
    ) -> tuple[float, float, Dict[str, Any]]:
        return self.inference_service.apply_league_ou_learning(
            league_code=league_code,
            match_date=match_date,
            home_team=home_team,
            away_team=away_team,
            home_lambda=home_lambda,
            away_lambda=away_lambda,
            strength_diff=strength_diff,
        )

    def _apply_live_outcome_adjustment(
        self,
        league_code: str,
        final_prob: Dict[str, float],
        current_odds: Optional[Dict[str, Any]],
        historical_odds_reference: Optional[Dict[str, Any]] = None,
    ) -> tuple[Dict[str, float], Dict[str, Any]]:
        return self.inference_service.apply_live_outcome_adjustment(
            league_code=league_code,
            final_prob=final_prob,
            current_odds=current_odds,
            historical_odds_reference=historical_odds_reference,
        )


    @staticmethod
    def _extract_current_odds_snapshot(match_record: Dict) -> Dict:
        return OddsSnapshotRepository.extract_current_odds_snapshot(match_record)

    @staticmethod
    def _extract_current_odds_live_snapshot(snapshot: Dict) -> Dict:
        return OddsSnapshotRepository.extract_current_odds_live_snapshot(snapshot)


    def _get_matches_from_odds_history(self, league_code: str, match_date: str) -> List[Dict]:
        return self.snapshot_repository.get_matches_from_odds_history(league_code, match_date)

    def _get_matches_from_odds_snapshots(self, league_code: str, match_date: str) -> List[Dict]:
        return self.snapshot_repository.get_matches_from_odds_snapshots(league_code, match_date)

    def _load_teams_markdown_matches(self, league_code: str, match_date: str) -> List[Dict[str, Any]]:
        matches: List[Dict[str, Any]] = []
        seen_keys = set()
        alias_map = getattr(self, 'team_alias_map', None) or load_team_alias_map(self.base_dir)
        teams_path = self.paths.teams_file(league_code)
        if not teams_path.exists():
            return []

        try:
            lines = read_text(teams_path, encoding='utf-8').splitlines(True)
        except Exception:
            return []

        in_target_round = False
        for line in lines:
            stripped = line.strip()
            header_match = ROUND_HEADER_RE.match(stripped)
            if header_match:
                in_target_round = False
                continue
            row_match = TABLE_ROW_RE.match(stripped)
            if not row_match:
                continue
            date_text, time_text, home_team, score_text, away_team, _remark = [item.strip() for item in row_match.groups()]
            if date_text == '日期' or set(date_text) == {'-'}:
                continue
            if score_text and score_text != '-':
                continue
            if date_text != match_date:
                in_target_round = False
                continue
            in_target_round = True
            normalized_home = normalize_team_name(league_code, home_team, alias_map) or home_team
            normalized_away = normalize_team_name(league_code, away_team, alias_map) or away_team
            key = (normalized_home, normalized_away)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            matches.append(
                {
                    'home_team': home_team,
                    'away_team': away_team,
                    'match_time': time_text,
                    'current_odds': None,
                    '_source': 'teams_markdown',
                }
            )
        return matches if in_target_round or matches else []

    def _load_schedule_matches(self, league_code: str, match_date: str) -> Dict[str, Any]:
        schedule_path = self.paths.schedules_dir / league_code / f"{match_date}.json"
        alias_map = getattr(self, 'team_alias_map', None) or load_team_alias_map(self.base_dir)
        if schedule_path.exists():
            try:
                payload = json.loads(read_text(schedule_path, encoding='utf-8'))
            except Exception:
                payload = None
            validation = validate_schedule_cache_payload(
                payload,
                league_code=league_code,
                match_date=match_date,
                alias_map=alias_map,
            )
            if validation['status'] == 'valid':
                return validation
            teams_matches = self._load_teams_markdown_matches(league_code, match_date)
            return {
                'status': 'invalid',
                'reason': validation['reason'],
                'matches': teams_matches,
            }

        return {
            'status': 'missing',
            'reason': 'schedule_cache_missing',
            'matches': self._load_teams_markdown_matches(league_code, match_date),
        }

    @staticmethod
    def _to_float(value: Any) -> Optional[float]:
        return LiveRefreshService.to_float(value)

    @staticmethod
    def _world_cup_form_score(points: int, matches: int) -> int:
        m = max(1, int(matches or 0))
        ppg = float(points or 0) / m
        if ppg >= 2.2:
            return 5
        if ppg >= 1.6:
            return 4
        if ppg >= 1.0:
            return 3
        if ppg >= 0.5:
            return 2
        return 1

    @staticmethod
    def _norm_world_cup_player_name(name: Any) -> str:
        return re.sub(r'[\s·•・.．,，-]+', '', str(name or '').lower())

    def _world_cup_roster(self, team: str) -> List[Dict[str, Any]]:
        team = str(team or '').strip()
        if not team:
            return []
        path = self.paths.base_dir / 'world_cup' / 'players' / f'{team}.json'
        try:
            payload = json.loads(read_text(path, encoding='utf-8'))
        except Exception:
            return []
        players = payload.get('players') if isinstance(payload, dict) else []
        return players if isinstance(players, list) else []

    def _world_cup_roster_name_keys(self, team: str) -> set:
        keys = set()
        for p in self._world_cup_roster(team):
            if not isinstance(p, dict):
                continue
            for field in ('name_cn', 'name', 'short_name', 'known_as'):
                key = self._norm_world_cup_player_name(p.get(field) or '')
                if key:
                    keys.add(key)
        return keys

    def _world_cup_lineup_matches_roster(self, items: Any, team: str) -> bool:
        names = [
            self._norm_world_cup_player_name(p.get('name') or '')
            for p in (items or [])
            if isinstance(p, dict)
        ]
        names = [n for n in names if n]
        if len(names) < 4:
            return True
        roster_keys = self._world_cup_roster_name_keys(team)
        if not roster_keys:
            return True
        hits = sum(1 for n in names if n in roster_keys or any(n and (n in r or r in n) for r in roster_keys))
        return hits >= max(2, int(len(names) * 0.35))

    def _world_cup_regular_xi_fallback(self, team: str) -> List[Dict[str, Any]]:
        roster = [p for p in self._world_cup_roster(team) if isinstance(p, dict)]
        if not roster:
            return []
        picked: List[Dict[str, Any]] = []
        seen = set()
        for pos, limit in (('门将', 1), ('后卫', 4), ('中场', 3), ('前锋', 3)):
            for idx, p in enumerate(roster):
                if idx in seen or pos not in str(p.get('position') or ''):
                    continue
                picked.append({
                    'number': p.get('number') or p.get('shirt_number'),
                    'name': p.get('name_cn') or p.get('name') or '',
                    'position': p.get('position') or '',
                    '_source': 'local_world_cup_roster_fallback',
                })
                seen.add(idx)
                if sum(1 for x in picked if pos in str(x.get('position') or '')) >= limit:
                    break
        if len(picked) < 11:
            for idx, p in enumerate(roster):
                if idx in seen:
                    continue
                picked.append({
                    'number': p.get('number') or p.get('shirt_number'),
                    'name': p.get('name_cn') or p.get('name') or '',
                    'position': p.get('position') or '',
                    '_source': 'local_world_cup_roster_fallback',
                })
                if len(picked) >= 11:
                    break
        return picked[:11]

    def _world_cup_player_identity_key(self, player: Dict[str, Any]) -> str:
        name = self._norm_world_cup_player_name((player or {}).get('name') or '')
        if name:
            return name
        number = str((player or {}).get('number') or (player or {}).get('shirt_number') or '').strip()
        return f'#{number}' if number else ''

    def _complete_world_cup_regular_xi(self, team: str, items: Any) -> Tuple[List[Dict[str, Any]], bool]:
        """保留阵容 tab 已解析首发，再补齐部分缺口；完全缺失时不冒充首发。"""
        existing = [
            dict(p)
            for p in (items or [])
            if isinstance(p, dict) and (p.get('name') or p.get('number'))
        ]
        if len(existing) >= 11:
            return existing[:11], False
        if not existing:
            return [], False

        fallback = self._world_cup_regular_xi_fallback(team)
        if not fallback:
            return existing[:11], False

        seen = {self._world_cup_player_identity_key(p) for p in existing if self._world_cup_player_identity_key(p)}
        completed = list(existing)
        for p in fallback:
            key = self._world_cup_player_identity_key(p)
            if key and key in seen:
                continue
            completed.append(dict(p))
            if key:
                seen.add(key)
            if len(completed) >= 11:
                break
        return completed[:11], len(completed) >= 11 and len(existing) < 11

    @staticmethod
    def _extract_world_cup_group_form(md_text: str, team: str, match_date: Optional[str] = None) -> Dict[str, Any]:
        """从 teams_2026.md 小组赛段提取球队世界杯近期状态，供预测前置特征使用。"""
        stat: Dict[str, Any] = {
            'available': False,
            'played': 0,
            'wins': 0,
            'draws': 0,
            'losses': 0,
            'gf': 0,
            'ga': 0,
            'points': 0,
            'form_score': 3,
            'results': [],
        }
        if not team or not md_text:
            return stat
        from datetime import date as calendar_date
        from domain.prediction_evidence import BEIJING
        try:
            cutoff = calendar_date.fromisoformat(match_date) if match_date else datetime.now(BEIJING).date()
        except (TypeError, ValueError):
            return stat
        in_group_stage = False
        score_re = re.compile(r'^(\d+)\s*-\s*(\d+)$')
        for line in md_text.splitlines():
            stripped = line.strip()
            if stripped.startswith('### '):
                in_group_stage = stripped.startswith('### 小组赛')
                continue
            if not in_group_stage or not stripped.startswith('|'):
                continue
            cols = [c.strip() for c in stripped.strip('|').split('|')]
            if len(cols) < 6:
                continue
            date, _time, home, score, away, _note = cols[:6]
            try:
                if calendar_date.fromisoformat(date) >= cutoff:
                    continue
            except (TypeError, ValueError):
                continue
            m = score_re.match(score or '')
            if not m or team not in {home, away}:
                continue
            hs, as_ = int(m.group(1)), int(m.group(2))
            is_home = team == home
            gf, ga = (hs, as_) if is_home else (as_, hs)
            stat['available'] = True
            stat['played'] += 1
            stat['gf'] += gf
            stat['ga'] += ga
            opp = away if is_home else home
            if gf > ga:
                stat['wins'] += 1
                stat['points'] += 3
                outcome = '胜'
            elif gf < ga:
                stat['losses'] += 1
                outcome = '负'
            else:
                stat['draws'] += 1
                stat['points'] += 1
                outcome = '平'
            stat['results'].append({'date': date, 'opponent': opp, 'score_for': gf, 'score_against': ga, 'outcome': outcome})
        stat['gd'] = int(stat['gf']) - int(stat['ga'])
        stat['form_score'] = EnhancedPredictor._world_cup_form_score(int(stat['points']), int(stat['played']))
        return stat

    def _summarize_lineup_reference(self, current_odds: Optional[Dict[str, Any]], home_team: str = '', away_team: str = '') -> Dict[str, Any]:
        lineup = current_odds.get('阵容') if isinstance(current_odds, dict) and isinstance(current_odds.get('阵容'), dict) else {}
        if not lineup or not (lineup.get('available') or lineup.get('found')):
            return {'available': False}
        lineup = dict(lineup)
        warnings = []

        for side, team in (('home', home_team), ('away', away_team)):
            key = f'{side}_starting_xi'
            if not self._world_cup_lineup_matches_roster(lineup.get(key), team):
                fallback = self._world_cup_regular_xi_fallback(team)
                if fallback:
                    lineup[key] = fallback
                    lineup[f'{side}_starting_value_wan'] = None
                    lineage = f'{side}_lineup_identity_mismatch_roster_fallback'
                    lineup[f'{side}_lineup_warning'] = lineage
                    warnings.append(lineage)
            else:
                completed, did_complete = self._complete_world_cup_regular_xi(team, lineup.get(key))
                if completed:
                    lineup[key] = completed
                    if did_complete:
                        lineage = f'{side}_lineup_partial_roster_completed'
                        lineup[f'{side}_lineup_warning'] = lineage
                        warnings.append(lineage)

        def _count_positions(items: Any) -> Dict[str, int]:
            counts = {'门将': 0, '后卫': 0, '中场': 0, '前锋': 0}
            if not isinstance(items, list):
                return counts
            for p in items[:11]:
                if not isinstance(p, dict):
                    continue
                pos = str(p.get('position') or '')
                for key in counts:
                    if key in pos:
                        counts[key] += 1
                        break
            return counts

        return {
            'available': True,
            'source': 'okooo_lineup_or_group_regular_xi',
            'home_starting_value_wan': lineup.get('home_starting_value_wan'),
            'away_starting_value_wan': lineup.get('away_starting_value_wan'),
            'home_injury_count': lineup.get('home_injury_count'),
            'away_injury_count': lineup.get('away_injury_count'),
            'home_shape_counts': _count_positions(lineup.get('home_starting_xi')),
            'away_shape_counts': _count_positions(lineup.get('away_starting_xi')),
            'home_starting_xi': lineup.get('home_starting_xi') or [],
            'away_starting_xi': lineup.get('away_starting_xi') or [],
            'identity_warnings': warnings,
        }

    @staticmethod
    def _world_cup_stage_context(match_date: str) -> Dict[str, Any]:
        date_text = str(match_date or '').strip()
        is_knockout = bool(date_text and date_text >= '2026-06-29')
        if is_knockout:
            return {
                'competition_stage_name': '淘汰赛',
                'world_cup_stage_bucket': 'knockout',
                'group_matchday': 0,
                'is_group_stage': False,
                'is_group_final_matchday': False,
                'is_knockout': True,
            }
        group_matchday = 0
        if date_text:
            if date_text <= '2026-06-18':
                group_matchday = 1
            elif date_text <= '2026-06-25':
                group_matchday = 2
            else:
                group_matchday = 3
        stage_bucket = 'group_md3' if group_matchday == 3 else 'group_md1_2'
        stage_name = f'小组赛第{group_matchday}轮' if group_matchday else '小组赛'
        return {
            'competition_stage_name': stage_name,
            'world_cup_stage_bucket': stage_bucket,
            'group_matchday': group_matchday,
            'is_group_stage': True,
            'is_group_final_matchday': group_matchday == 3,
            'is_knockout': False,
        }

    def _inject_world_cup_reference_context(
        self,
        *,
        home_team: str,
        away_team: str,
        match_date: str,
        current_odds: Optional[Dict[str, Any]],
        analysis_context: Dict[str, Any],
        realtime: Dict[str, Any],
    ) -> Dict[str, Any]:
        """把淘汰赛规则、首发/常规阵容、小组赛状态送入正式预测 analysis_context。

        这些字段会在 `InferencePipelineService.run` 之前注入，因此 home_form / away_form / motivation
        会参与模型推理；完整诊断保存在 analysis_context 与 realtime.context_applied 中，供 RAG、写回和网页复用。
        """
        if not isinstance(analysis_context, dict):
            analysis_context = {}
        try:
            teams_path = self.paths.teams_file('world_cup')
            md_text = read_text(teams_path, encoding='utf-8') if os.path.exists(teams_path) else ''
        except Exception:
            md_text = ''
        home_form_ctx = self._extract_world_cup_group_form(md_text, home_team, match_date)
        away_form_ctx = self._extract_world_cup_group_form(md_text, away_team, match_date)
        lineup_ref = self._summarize_lineup_reference(current_odds, home_team, away_team)
        stage_context = self._world_cup_stage_context(match_date)
        is_knockout = bool(stage_context.get('is_knockout'))
        knockout_route = {
            'enabled': is_knockout,
            'regular_time_rule': '90分钟常规时间分出胜负，胜者晋级下一轮。',
            'extra_time_rule': '90分钟打平后进入30分钟加时赛（上下半场各15分钟）。',
            'penalty_rule': '加时仍平局则点球大战决胜。',
            'away_goals_rule': '无客场进球规则，单场定生死，输球直接出局。',
            'prediction_scope': '胜平负与比分预测均为90分钟常规时间口径；平局代表更高概率进入加时/点球窗口。',
        }

        reference = {
            'available': True,
            'source': 'world_cup_knockout_route_group_stage_form_lineup_reference',
            'competition_stage_name': stage_context.get('competition_stage_name'),
            'world_cup_stage_bucket': stage_context.get('world_cup_stage_bucket'),
            'group_matchday': stage_context.get('group_matchday'),
            'is_group_stage': stage_context.get('is_group_stage'),
            'is_group_final_matchday': stage_context.get('is_group_final_matchday'),
            'is_knockout': stage_context.get('is_knockout'),
            'knockout_route': knockout_route,
            'home_group_stage_form': home_form_ctx,
            'away_group_stage_form': away_form_ctx,
            'lineup_reference': lineup_ref,
            'tactical_note': '结合小组赛常规阵容、首发身价/伤停、近期小组赛攻防表现、盘口临场变化与淘汰赛战意进行预测。',
        }
        analysis_context['world_cup_reference'] = reference
        analysis_context['competition_stage_name'] = str(stage_context.get('competition_stage_name') or '')
        analysis_context['world_cup_stage_bucket'] = str(stage_context.get('world_cup_stage_bucket') or '')
        analysis_context['world_cup_group_matchday'] = int(stage_context.get('group_matchday') or 0)
        # 将小组赛状态真正送入模型输入，而不仅用于展示；若外部 context 已显式给定则不覆盖。
        if home_form_ctx.get('available') and 'home_form' not in analysis_context:
            analysis_context['home_form'] = int(home_form_ctx.get('form_score') or 3)
        if away_form_ctx.get('available') and 'away_form' not in analysis_context:
            analysis_context['away_form'] = int(away_form_ctx.get('form_score') or 3)
        if is_knockout:
            analysis_context.setdefault('home_motivation', 90.0)
            analysis_context.setdefault('away_motivation', 90.0)
            analysis_context['single_elimination'] = True
            analysis_context['draw_after_90_goes_extra_time'] = True
        realtime.setdefault('context_applied', {})['world_cup_reference'] = {
            'available': True,
            'competition_stage_name': stage_context.get('competition_stage_name'),
            'world_cup_stage_bucket': stage_context.get('world_cup_stage_bucket'),
            'group_matchday': stage_context.get('group_matchday'),
            'home_form': analysis_context.get('home_form'),
            'away_form': analysis_context.get('away_form'),
            'home_motivation': analysis_context.get('home_motivation'),
            'away_motivation': analysis_context.get('away_motivation'),
            'knockout': is_knockout,
            'lineup_available': bool(lineup_ref.get('available')),
        }
        return reference

    def _extract_current_odds_from_csv_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        return self.snapshot_repository.extract_current_odds_from_csv_row(row)

    def _predict_selected_route(self, capture_root, capture_identity, *, league_code,
                                match_date, current_odds, home_team, away_team,
                                match_time, realtime, analysis_context):
        """Execute the explicitly selected league route, preserving attachment order."""
        from domain.league_market_runtime import selected_route as league_market_route, prediction_result
        selected_market = league_market_route(capture_root, league_code)
        if selected_market:
            result = prediction_result(
                capture_root, selected_market, capture_identity, league=league_code,
                match_date=match_date, current_odds=current_odds, home_team=home_team,
                away_team=away_team, match_time=match_time, realtime=realtime,
                analysis_context=analysis_context)
            refresh = realtime.get("okooo", {})
            if result.get("prediction_blocked") and not refresh.get("refreshed"):
                errors = refresh.get("errors") or []
                result["market_fetch_failure"] = {
                    "status": refresh.get("refresh_status", "fetch_failed"),
                    "retryable": bool(refresh.get("retryable")),
                    "message": "; ".join(str(row.get("error", "")) for row in errors
                                         if isinstance(row, dict))
                               or "league_market_latest_snapshot_refresh_required"}
            from domain.league_score_runtime import attach
            from domain.league_totals_runtime import attach as attach_totals
            from domain.league_clean_shot_runtime import attach as attach_clean_shot
            from domain.paired_odds_trial import attach as attach_paired
            result["_artifact_base_dir"] = str(capture_root)
            return attach_paired(capture_root, attach_clean_shot(
                capture_root, attach_totals(capture_root, attach(capture_root, result))))
        from domain.direction_runtime import selected_route, direction_prediction_result
        direction_route = selected_route(capture_root, league_code)
        if direction_route:
            return direction_prediction_result(
                capture_root, direction_route, capture_identity, league=league_code,
                match_date=match_date, current_odds=current_odds, home_team=home_team,
                away_team=away_team, match_time=match_time, realtime=realtime,
                analysis_context=analysis_context)
        return None

    def _persist_validated_prediction(self, result, *, frozen_inputs, cache_params,
                                      league_code, force_refresh_odds, archive_only):
        """Publish once, apply the time gate, then use the selected writeback scope."""
        result["code_version"] = require_current_code("prediction:before_publication")
        from domain.publisher import Publisher
        publication = Publisher(getattr(self, "base_dir", SCRIPT_DIR)).freeze(
            result, key=frozen_inputs["run_id"])
        if not publication.get("published"):
            from domain.market_quality import block_prediction
            block_prediction(result, "publisher_rejected")
            result["persisted"] = {"enabled": False, "archived": False, "memory_updated": False}
            return False
        result["publication_record_id"] = publication["record_id"]
        result["publication_semantic_hash"] = publication["semantic_hash"]
        result["publication_record"] = publication
        from domain.prediction_evidence import enforce_persistence_time_gate
        enforce_persistence_time_gate(result, require_identity=bool(force_refresh_odds))
        if archive_only:
            self.persistence_service.persist_archive_only_prediction('predict_match', cache_params, result, league_code)
        else:
            self.persistence_service.persist_prediction('predict_match', cache_params, result, league_code)
            teams_path = self.writeback.teams_file_path(league_code)
            if not result.get('prediction_blocked') and result.get('storage_mode') == 'league_sot' and os.path.exists(teams_path):
                self.writeback.write_prediction(league_code, result)
        try:
            from scripts.build_accuracy_dashboard import build_dashboard
            build_dashboard(base_dir=getattr(self, 'base_dir', None))
            result.setdefault('persisted', {})['dashboard_refreshed'] = True
        except Exception as exc:
            logger.warning("刷新准确率仪表盘失败: %s", exc)
            result.setdefault('persisted', {})['dashboard_error'] = str(exc)
        return True

    @verified_prediction
    @isolated_run
    def predict_match(
        self,
        home_team: str,
        away_team: str,
        league_code: str,
        match_date: str = None,
        current_odds: Optional[Dict] = None,
        match_id: str = "",
        force_refresh_odds: bool = True,
        okooo_driver: str = "local-chrome",
        okooo_headed: bool = False,
        match_time: str = "",
        league_hint: Optional[str] = None,
        analysis_context: Optional[Dict] = None,
        persist: bool = True,
        archive_only: bool = False,
    ) -> Dict:
        """预测单场比赛（增强版）。

        默认尝试实时刷新澳客赔率快照并注入 current_odds，以便赔率相似盘路与爆冷评估使用最新数据。
        其他多维度信息（战术/战意/首发/临场变化等）可由调用方通过 analysis_context 传入。
        """
        _ = league_hint
        if (analysis_context or {}).get("sfc_issue"):
            aliases = load_team_alias_map(getattr(self, "base_dir", SCRIPT_DIR))
            home_team = normalize_team_name(league_code, home_team, aliases) or home_team
            away_team = normalize_team_name(league_code, away_team, aliases) or away_team
        prep = self.live_refresh_service.prepare_prediction_inputs(
            home_team=home_team,
            away_team=away_team,
            league_code=league_code,
            match_date=match_date,
            current_odds=current_odds,
            match_id=match_id,
            force_refresh_odds=force_refresh_odds,
            okooo_driver=okooo_driver,
            okooo_headed=okooo_headed,
            match_time=match_time,
            analysis_context=analysis_context,
        )
        match_date = prep["match_date"]
        analysis_context = prep["analysis_context"]
        current_odds = prep["current_odds"]
        realtime = prep["realtime"]
        cache_params = prep["cache_params"]
        if (analysis_context.get("sfc_issue") and realtime.get("okooo", {}).get("refreshed")
                and (current_odds or {}).get("identity_verified") is True
                and str((current_odds or {}).get("match_id") or "") == str(match_id or "")
                and (current_odds or {}).get("match_date") == match_date):
            source_teams = self.live_refresh_service.verified_sfc_teams(
                current_odds, home_team=home_team, away_team=away_team,
                match_date=match_date, match_time=match_time, match_id=match_id,
                league_code=league_code,
                league_name=analysis_context.get("okooo_league_name_override", ""))
            if source_teams:
                source_home, source_away = source_teams
                if source_home and source_away:
                    aliases = load_team_alias_map(getattr(self, "base_dir", SCRIPT_DIR))
                    home_team = normalize_team_name(league_code, source_home, aliases) or source_home
                    away_team = normalize_team_name(league_code, source_away, aliases) or source_away
                    cache_params.update(home_team=home_team, away_team=away_team)
        from domain.prediction_evidence import BEIJING
        from storage.fixtures import FixtureRepository
        from domain.model_manifest import ManifestRegistry
        capture_clock = datetime.now(BEIJING).isoformat()
        capture_root = getattr(self, "base_dir", SCRIPT_DIR)
        capture_identity = FixtureRepository(capture_root).bind_current_target(
            current_odds or {}, league=league_code,
            home=home_team, away=away_team, kickoff=f"{match_date}T{match_time}", as_of=capture_clock)
        capture_clock = capture_identity.get("checked_at", capture_clock)
        selected_result = self._predict_selected_route(
            capture_root, capture_identity, league_code=league_code,
            match_date=match_date, current_odds=current_odds, home_team=home_team,
            away_team=away_team, match_time=match_time, realtime=realtime,
            analysis_context=analysis_context)
        if selected_result is not None:
            from domain.prematch_information import prepare
            if realtime.get("prematch_pilot"):
                selected_result["prematch_pilot_market"] = realtime["prematch_pilot"]
            if analysis_context.get("prematch_pilot") is True:
                return prepare(capture_root, selected_result, pilot=True)
            return prepare(capture_root, selected_result)
        capture_manifest = ManifestRegistry(capture_root).resolve(league_code, as_of=capture_clock)
        analysis_context["model_manifest"] = capture_manifest
        from domain.native_inference import (
            supports_native_manifest, native_prediction_result, resolve_native_model_features,
        )
        if supports_native_manifest(capture_manifest):
            # A certified native residual package has its own complete executor.
            # Its registered coefficients must never be substituted by legacy fusion.
            from domain.evidence_records import freeze_run_inputs
            try:
                analysis_context["feature_evidence"] = resolve_native_model_features(
                    capture_root, capture_manifest, capture_identity, as_of=capture_clock,
                    supplied=analysis_context.get("feature_evidence"))
            except (ValueError, TypeError, KeyError, OSError) as exc:
                analysis_context["native_model_feature_error"] = str(exc)
            frozen_native = freeze_run_inputs(capture_root, league=league_code, match_date=match_date,
                                             current_odds=current_odds, analysis_context=analysis_context)
            return native_prediction_result(capture_root, frozen_native, capture_identity,
                manifest=capture_manifest, current_odds=current_odds,
                home_team=home_team, away_team=away_team, match_time=match_time, realtime=realtime)
        from domain.feature_registry import record_strength_features, resolve_native_strengths
        analysis_context["native_strength_target"] = capture_identity
        native_capture = resolve_native_strengths(
            ManifestRegistry(capture_root).repository,
            fixture_id=capture_identity.get("fixture_id"),
            fixture_record_id=capture_identity.get("fixture_record_id"), league=league_code,
            as_of=capture_clock, cutoff_date=match_date,
            provider_version=(capture_manifest or {}).get("input_schema", "unknown"),
            evidence=analysis_context.get("feature_evidence"))
        analysis_context["native_strength_capture_gate"] = {
            "passed": native_capture["passed"], "errors": native_capture["errors"]}
        if native_capture["passed"]:
            analysis_context["feature_evidence"] = native_capture["references"]
        elif (not analysis_context.get("feature_evidence")
              and getattr(self, "team_manager", None) is not None):
            captured_strengths = {
                side: self.team_manager.analyze_team_strength(league_code, team, match_date=match_date)
                for side, team in (("home", home_team), ("away", away_team))}
            analysis_context["feature_evidence"] = record_strength_features(
                capture_root, captured_strengths, fixture_id=capture_identity.get("fixture_id"),
                cutoff_date=match_date, provider_version=(capture_manifest or {}).get("input_schema", "unknown"),
                input_references=analysis_context.get("feature_input_references"))
        from domain.evidence_records import freeze_run_inputs, verify_run_inputs
        frozen_inputs = freeze_run_inputs(
            getattr(self, "base_dir", SCRIPT_DIR), league=league_code, match_date=match_date,
            current_odds=current_odds, analysis_context=analysis_context)
        bind_snapshot(frozen_inputs)
        from storage.frozen_inputs import manage_run_context
        from domain.inference_consumption import observe_workflow_consumption
        workflow_observation, finish_workflow_observation = manage_run_context(
            observe_workflow_consumption())
        workflow_trace = workflow_observation["trace"]
        from copy import deepcopy
        observed_workflow_arguments = deepcopy({
            "home_team": home_team, "away_team": away_team, "league_code": league_code,
            "match_date": match_date, "match_time": match_time, "match_id": match_id,
            "current_odds": current_odds, "analysis_context": analysis_context})
        analysis_context["run_as_of"] = frozen_inputs["run_as_of"]
        analysis_context["snapshot_id"] = frozen_inputs["record_id"]
        from storage.fixtures import FixtureRepository
        fixture_identity = FixtureRepository(getattr(self, "base_dir", SCRIPT_DIR)).prediction_identity(
            provider="okooo", provider_id=(current_odds or {}).get("match_id"), league=league_code,
            home=home_team, away=away_team, kickoff=f"{match_date}T{match_time}",
            as_of=frozen_inputs["run_as_of"])
        from domain.model_manifest import ManifestRegistry
        run_manifest = ManifestRegistry(getattr(self, "base_dir", SCRIPT_DIR)).resolve(
            league_code, as_of=frozen_inputs["run_as_of"])
        from storage.frozen_inputs import snapshot_state
        snapshot_state()["manifest"] = run_manifest
        analysis_context["model_manifest"] = run_manifest
        # 运行期拟合只留在研究入口；正式 run 只消费整包登记参数。
        parameters = (run_manifest or {}).get("parameters") or {}
        for name in ("actuarial_calibration", "top1_confidence_calibration",
                     "outcome_probability_calibration"):
            analysis_context[name] = parameters.get(name)
        analysis_context["auto_top1_confidence_calibration"] = False
        if getattr(self, "result_manager", None) is not None:
            from domain.actuarial_calibration import build_calibration
            from domain.prospective_validation import execution_manifest
            service = self.inference_service
            if not hasattr(service, "_execution_manifest"):
                service._execution_manifest, service._execution_stamps = execution_manifest(
                    self.base_dir, type(service).run,
                )
            analysis_context.setdefault("actuarial_calibration", None)
        if (
            analysis_context.get("auto_top1_confidence_calibration", True)
            and "top1_confidence_calibration" not in analysis_context
            and getattr(self, "result_manager", None) is not None
        ):
            top1_model = build_top1_calibration_from_archive(
                self.result_manager._load_prediction_archive(),
                league=league_code,
                match_date=match_date,
            )
            if isinstance(top1_model, dict):
                analysis_context["top1_confidence_calibration"] = top1_model
        world_cup_reference = {}
        if league_code == 'world_cup':
            try:
                world_cup_reference = self._inject_world_cup_reference_context(
                    home_team=home_team,
                    away_team=away_team,
                    match_date=match_date,
                    current_odds=current_odds,
                    analysis_context=analysis_context,
                    realtime=realtime,
                )
                if isinstance(cache_params, dict):
                    cache_params['world_cup_reference_context'] = {
                        'competition_stage_name': analysis_context.get('competition_stage_name'),
                        'world_cup_stage_bucket': analysis_context.get('world_cup_stage_bucket'),
                        'group_matchday': analysis_context.get('world_cup_group_matchday'),
                        'home_form': analysis_context.get('home_form'),
                        'away_form': analysis_context.get('away_form'),
                        'home_motivation': analysis_context.get('home_motivation'),
                        'away_motivation': analysis_context.get('away_motivation'),
                        'single_elimination': analysis_context.get('single_elimination'),
                        'lineup_available': bool((world_cup_reference.get('lineup_reference') or {}).get('available')) if isinstance(world_cup_reference, dict) else False,
                    }
            except Exception as e:
                realtime.setdefault('context_applied', {})['world_cup_reference'] = {'available': False, 'error': str(e)}
        cached = self.cache.get('predict_match', cache_params)
        if cached:
            logger.info(f"使用缓存预测: {home_team} vs {away_team}")
            cached = self._refresh_cached_confidence(cached)
            # 缓存只可复用原运行证据，不能把新盘口挂到旧推理上重新认证。
            from domain.market_quality import block_prediction
            block_prediction(cached, "cached_inference_requires_new_run")
            cached = enforce_full_real_market_gate(
                cached,
                market_snapshot=current_odds,
                require_live_refresh=bool(force_refresh_odds),
                live_refresh_ok=bool(realtime.get('okooo', {}).get('refreshed')),
            )
            complete_risk_review(cached, base_dir=getattr(self, 'base_dir', None))
            cached["input_snapshot_gate"] = verify_run_inputs(frozen_inputs)
            if not cached["input_snapshot_gate"]["passed"]:
                from domain.market_quality import block_prediction
                block_prediction(cached, "run_inputs_changed")
            if cached.get('prediction_blocked'):
                persist = False
            if persist:
                return self.persistence_service.prepare_cached_prediction(
                    cached,
                    self.runtime_profile,
                    league_code,
                    archive_only=archive_only,
                    cache_params=cache_params,
                )
            if 'runtime_profile' not in cached:
                cached['runtime_profile'] = self.runtime_profile
            return cached

        logger.info(f"开始预测: {home_team} vs {away_team} ({league_code})")
        review_learning = self.review_learning_service.build_prediction_context(
            league_code=league_code,
            days=30,
            sample_limit=12,
            as_of_date=match_date,
        )
        realtime['context_applied']['review_learning'] = {
            'available': bool(isinstance(review_learning, dict) and review_learning.get('available')),
            'score_bias_scope': review_learning.get('score_bias_scope') if isinstance(review_learning, dict) else '',
            'over_under_bias_scope': review_learning.get('over_under_bias_scope') if isinstance(review_learning, dict) else '',
            'league_tags': (review_learning.get('league_review') or {}).get('league_tags', []) if isinstance(review_learning, dict) else [],
        }
        if league_code == 'world_cup' and isinstance(analysis_context, dict):
            manual_stakes = analysis_context.get('stakes_scenario') if isinstance(analysis_context.get('stakes_scenario'), dict) else None
            if not manual_stakes:
                try:
                    pre_stakes_scenario = assess_stakes_scenario(
                        home=home_team,
                        away=away_team,
                        teams_md_path=str(self.paths.teams_file(league_code)),
                    )
                except Exception as e:
                    pre_stakes_scenario = {'distortion': False, 'type': 'normal', 'summary': f'情景判定异常: {e}'}
                analysis_context['stakes_scenario'] = pre_stakes_scenario
                realtime.setdefault('context_applied', {})['stakes_scenario_pre_inference'] = pre_stakes_scenario
        if not isinstance(analysis_context.get('market_specialization'), dict):
            fallback_resolver = (
                self.market_policy_resolver
                if hasattr(self, 'market_policy_resolver') and self.market_policy_resolver is not None
                else MarketPolicyResolver(getattr(self, 'base_dir', None))
            )
            fallback_market_policy = fallback_resolver.apply_match_context(
                league_code=league_code,
                home_team=home_team,
                away_team=away_team,
                handicap_bucket='缺失',
            )
            analysis_context['market_specialization'] = fallback_market_policy
            realtime.setdefault('context_applied', {})['market_specialization'] = fallback_market_policy
        core = self.inference_service.run(
            home_team=home_team,
            away_team=away_team,
            league_code=league_code,
            match_date=match_date,
            current_odds=current_odds,
            analysis_context=analysis_context,
            realtime=realtime,
            review_learning=review_learning,
        )
        applied_weights = core["applied_weights"]
        home_strength = core["home_strength"]
        away_strength = core["away_strength"]
        match_intelligence = core["match_intelligence"]
        strength_diff = core["strength_diff"]
        final_prob = core["final_probabilities"]
        probs = core["ranked_probabilities"]
        main_prediction = core["main_prediction"]
        confidence = core["confidence"]
        historical_odds_reference = core["historical_odds_reference"]
        upset_potential = core["upset_potential"]
        top_scores = core["top_scores"]
        score_probs = core.get("score_probs")
        total_goals = core["total_goals"]
        home_lambda = core["home_lambda"]
        away_lambda = core["away_lambda"]
        over_under = core["over_under"]
        fusion_result = core["fusion_result"]
        lightweight_rag_decision = core.get("lightweight_rag_decision") or {}

        # 5.4 世界杯小组赛"出线情景 / 动机扭曲"对冲：末轮已出线躺平、控分、默契球等场次
        # 常规盘口/模型会系统性失真。此处只识别情景并对冲不确定性（降信心 / 降仓 / 大小球转中性），
        # 绝不预测剧本方向。可被 analysis_context['stakes_scenario'] 手动覆盖（--context-file）。
        stakes_scenario = {}
        if league_code == 'world_cup':
            try:
                manual = analysis_context.get('stakes_scenario') if isinstance(analysis_context, dict) else None
                if isinstance(manual, dict) and manual:
                    stakes_scenario = manual
                else:
                    stakes_scenario = assess_stakes_scenario(
                        home=home_team,
                        away=away_team,
                        teams_md_path=str(self.paths.teams_file(league_code)),
                    )
            except Exception as e:
                stakes_scenario = {'distortion': False, 'type': 'normal', 'summary': f'情景判定异常: {e}'}
            if isinstance(analysis_context, dict):
                analysis_context['stakes_scenario'] = stakes_scenario
                world_cup_reference_ctx = analysis_context.get('world_cup_reference') if isinstance(analysis_context.get('world_cup_reference'), dict) else {}
                if isinstance(world_cup_reference_ctx, dict) and world_cup_reference_ctx:
                    world_cup_reference_ctx = dict(world_cup_reference_ctx)
                    world_cup_reference_ctx['stakes_distortion'] = bool(stakes_scenario.get('distortion'))
                    world_cup_reference_ctx['stakes_type'] = str(stakes_scenario.get('type') or '')
                    world_cup_reference_ctx['stakes_matchday'] = int(stakes_scenario.get('matchday') or 0)
                    analysis_context['world_cup_reference'] = world_cup_reference_ctx
            if stakes_scenario.get('distortion'):
                penalty = float(stakes_scenario.get('confidence_penalty') or 0.0)
                if penalty:
                    confidence = max(0.0, min(1.0, confidence + penalty))
                if stakes_scenario.get('ou_neutral') and isinstance(over_under, dict):
                    over_under = dict(over_under)
                    over_under['stakes_neutral'] = True
            realtime["context_applied"]["stakes_scenario"] = stakes_scenario

        knockout_route = {}
        if league_code == 'world_cup':
            try:
                is_knockout = bool(match_date and str(match_date) >= '2026-06-29')
            except Exception:
                is_knockout = False
            if is_knockout:
                knockout_route = {
                    'stage': '淘汰赛',
                    'regular_time_rule': '90分钟常规时间分出胜负，胜者晋级下一轮。',
                    'extra_time_rule': '90分钟打平后进入30分钟加时赛（上下半场各15分钟）。',
                    'penalty_rule': '加时仍平局则点球大战决胜。',
                    'away_goals_rule': '无客场进球规则，单场定生死，输球直接出局。',
                    'lineup_reference': '首发/预计首发参考两队小组赛常规阵容与赛前阵容页。',
                }
                realtime['context_applied']['knockout_route'] = knockout_route

        # 5.5 凯利仓位建议（基于模型概率 + 欧赔/竞彩赔率；输出半凯利封顶5% + 1/4凯利封顶3%）
        staking = {}
        try:
            kelly = self._build_kelly_staking(
                final_probabilities=final_prob,
                current_odds=current_odds,
                predicted_outcome=main_prediction,
                cap_half=0.05,
                cap_quarter=0.03,
            )
            recommended = kelly.get("recommended", {}) if isinstance(kelly, dict) else {}
            # 动机扭曲场次按 stake_scale 下调仓位（默契球/双方躺平直接归零）。
            if stakes_scenario.get('distortion') and isinstance(recommended, dict) and recommended.get('fraction'):
                scale = float(stakes_scenario.get('stake_scale', 1.0) or 0.0)
                recommended = dict(recommended)
                recommended['fraction'] = round(float(recommended['fraction']) * scale, 6)
                recommended['stakes_scaled'] = scale
            staking = {"kelly": kelly, "recommended": recommended}
            market_specialization_meta = (
                analysis_context.get('market_specialization', {}).get('market_specialization')
                if isinstance(analysis_context.get('market_specialization'), dict)
                else {}
            )
            staking = self.postprocess_service.apply_market_staking_overlay(
                staking,
                recommended_market=str(market_specialization_meta.get('primary_market') or ''),
                market_caution=bool(market_specialization_meta.get('caution')),
                market_avoid=bool(market_specialization_meta.get('avoid')),
            )
            realtime["context_applied"]["staking_kelly"] = {
                "available": bool((staking.get("kelly") or {}).get("available")),
                "recommended": staking.get("recommended", {}),
                "overlay": staking.get("market_staking_overlay", {}),
            }
        except Exception as e:
            staking = {"kelly": {"available": False, "error": str(e)}, "recommended": {}}
            realtime["context_applied"]["staking_kelly"] = {"available": False, "error": str(e)}
        
        # 构建完整结果
        retrieved_memory = self.rag_service.retrieve_match_memory(
            league_code=league_code,
            home_team=home_team,
            away_team=away_team,
            market_snapshot=self.postprocess_service.build_market_snapshot(current_odds),
            match_id=match_id,
            match_date=match_date,
            analysis_context=analysis_context,
            historical_odds_reference=historical_odds_reference,
            predicted_outcome=main_prediction,
            current_over_under=over_under,
            top_scores=top_scores,
            top_k=5,
        )
        memory_summary = retrieved_memory.get('summary') if isinstance(retrieved_memory, dict) else {}
        lightweight_rag_decision = self.rag_service.build_lightweight_decision(
            summary=memory_summary if isinstance(memory_summary, dict) else {},
            similar_cases=retrieved_memory.get('similar_cases') if isinstance(retrieved_memory, dict) else [],
            market_cases=retrieved_memory.get('market_cases') if isinstance(retrieved_memory, dict) else [],
            upset_cases=retrieved_memory.get('upset_cases') if isinstance(retrieved_memory, dict) else [],
            predicted_outcome=main_prediction,
        )
        if lightweight_rag_decision:
            analysis_context['rag_lightweight_decision'] = lightweight_rag_decision
            realtime['context_applied']['rag_lightweight_decision'] = lightweight_rag_decision
        # RAG 经验比分融合（先在世界杯灰度）：仅用相似度门控召回的同方向"总进球档/净胜球档"
        # 经验分布乘性 tilt 泊松全网格，修正模型对进球量级的系统性低估，再重排 top-3。
        # 注：曾尝试用「广义同方向已完赛池」作回退源，但 47 场完赛回测显示——按预测方向
        # （线上唯一可得口径）聚合的池子是负增益（top-3 34%→21.3%），之前看到的 59.6% 增益
        # 实为按真实赛果方向聚合的数据泄漏。故仅保留相似度召回，样本不足时安全降级、不 tilt。
        if league_code == 'world_cup':
            try:
                fused_scores, rag_score_fusion_diag = self.postprocess_service.fuse_scores_with_rag_empirical(
                    top_scores,
                    score_probs,
                    retrieved_memory,
                    limit=3,
                    competition_stage_name=str(analysis_context.get('competition_stage_name') or ''),
                    world_cup_stage_bucket=str(analysis_context.get('world_cup_stage_bucket') or ''),
                )
                if rag_score_fusion_diag.get('applied'):
                    top_scores = fused_scores
                realtime['context_applied']['rag_score_fusion'] = rag_score_fusion_diag
            except Exception as e:
                realtime['context_applied']['rag_score_fusion'] = {'applied': False, 'error': str(e)}
        postprocess_arguments = dict(
            match_id=match_id,
            home_team=home_team,
            away_team=away_team,
            league_code=league_code,
            match_date=match_date,
            match_time=match_time,
            ranked_probabilities=probs,
            confidence=confidence,
            top_scores=top_scores,
            total_goals=total_goals,
            home_lambda=home_lambda,
            away_lambda=away_lambda,
            over_under=over_under,
            staking=staking,
            strength_diff=strength_diff,
            home_strength=home_strength,
            away_strength=away_strength,
            upset_potential=upset_potential,
            match_intelligence=match_intelligence,
            historical_odds_reference=historical_odds_reference,
            fusion_result=fusion_result,
            final_probabilities=final_prob,
            applied_model_weights=applied_weights,
            realtime=realtime,
            analysis_context=analysis_context,
            runtime_profile=self.runtime_profile,
            league_model_profile=(
                self.league_model_profile.resolve(league_code)
                if hasattr(self, 'league_model_profile') and self.league_model_profile is not None
                else {}
            ),
            league_strategy=(
                realtime.get('context_applied', {}).get('league_strategy')
                if isinstance(realtime.get('context_applied', {}).get('league_strategy'), dict)
                else LeagueStrategyRegistry.get(league_code).metadata()
            ),
            retrieved_memory=retrieved_memory,
            current_odds=current_odds,
            market_specialization=(
                analysis_context.get('market_specialization')
                if isinstance(analysis_context.get('market_specialization'), dict)
                else realtime.get('context_applied', {}).get('market_specialization')
                if isinstance(realtime.get('context_applied', {}).get('market_specialization'), dict)
                else {}
            ),
        )
        from copy import deepcopy
        observed_postprocess_arguments = deepcopy(postprocess_arguments)
        result = self.postprocess_service.build_prediction_result(**postprocess_arguments)
        result['tri_axis_consistency'] = core.get('tri_axis_consistency')
        if stakes_scenario:
            result['stakes_scenario'] = stakes_scenario
        if knockout_route:
            result['knockout_route'] = knockout_route
        wc_ref = analysis_context.get('world_cup_reference') if isinstance(analysis_context, dict) else None
        if isinstance(wc_ref, dict) and wc_ref:
            result['world_cup_reference_context'] = wc_ref

        # 正式预测统一硬闸门：真实终盘欧赔、亚值、大小球缺一不可。
        result.update(run_id=frozen_inputs["run_id"], run_as_of=frozen_inputs["run_as_of"],
                      snapshot_id=frozen_inputs["record_id"],
                      _artifact_base_dir=getattr(self, "base_dir", SCRIPT_DIR),
                      model_manifest=run_manifest,
                      market_chain_policy=(run_manifest or {}).get("market_chain_policy"),
                      input_snapshot_gate=verify_run_inputs(frozen_inputs))
        result.update(fixture_identity_gate=fixture_identity,
                      fixture_id=fixture_identity.get("fixture_id"),
                      fixture_revision=fixture_identity.get("fixture_revision"))
        # 终审先保持未认证状态，不能在观察证据入账前放行。
        result["inference_consumption_gate"] = {
            "passed": False, "reason": "inference_consumption_pending"}
        from domain.feature_registry import FeatureRegistry, FeatureSpec
        feature_specs = [FeatureSpec(side + "_" + name, unit, "v2-observed", "team_strength")
                         for side in ("home", "away")
                         for name, unit in (("attack", "relative_rate"), ("defense", "relative_rate"))]
        values = {side + "_" + name: (result.get(side + "_strength") or {}).get(name)
                  for side in ("home", "away") for name in ("attack", "defense")}
        if analysis_context.get("native_strength_consumption_gate", {}).get("passed"):
            native_final = resolve_native_strengths(
                ManifestRegistry(getattr(self, "base_dir", SCRIPT_DIR)).repository,
                fixture_id=result.get("fixture_id"),
                fixture_record_id=fixture_identity.get("fixture_record_id"), league=league_code,
                as_of=frozen_inputs["run_as_of"], cutoff_date=match_date,
                provider_version=(run_manifest or {}).get("input_schema", "unknown"),
                evidence=analysis_context.get("feature_evidence"))
            result["feature_snapshot"] = native_final["snapshot"]
            if native_final["passed"] and native_final["values"] != values:
                result["feature_snapshot"]["passed"] = False
                result["feature_snapshot"]["errors"].append("native_strength_consumed_value_mismatch")
                from storage.revisions import digest
                result["feature_snapshot"]["snapshot_hash"] = digest({
                    key: value for key, value in result["feature_snapshot"].items()
                    if key != "snapshot_hash"})
        else:
            result["feature_snapshot"] = FeatureRegistry(feature_specs).snapshot(
                values, analysis_context.get("feature_evidence") or {},
                as_of=frozen_inputs["run_as_of"], cutoff_date=match_date,
                provider_version=(run_manifest or {}).get("input_schema", "unknown"),
                repository=ManifestRegistry(getattr(self, "base_dir", SCRIPT_DIR)).repository,
                fixture_id=result.get("fixture_id"), manifest=run_manifest,
                base_dir=getattr(self, "base_dir", SCRIPT_DIR))
        result["native_strength_consumption_gate"] = analysis_context.get(
            "native_strength_consumption_gate")
        result["model_admission"] = ManifestRegistry(
            getattr(self, "base_dir", SCRIPT_DIR)).admission_status(
                league_code, as_of=frozen_inputs["run_as_of"])
        from domain.risk_support import governance_audit
        from domain.joint_candidate import attach_joint_candidate
        observed_joint_arguments = deepcopy({
            "home_lambda": home_lambda, "away_lambda": away_lambda,
            "manifest": run_manifest, "as_of": frozen_inputs["run_as_of"],
            "final_probabilities": result.get("final_probabilities"),
            "market_snapshot": result.get("market_snapshot")})
        attach_joint_candidate(result, home_lambda=home_lambda, away_lambda=away_lambda,
                               manifest=run_manifest, as_of=frozen_inputs["run_as_of"],
                               base_dir=getattr(self, "base_dir", SCRIPT_DIR))
        result["v2_governance"] = governance_audit(result)
        result["reliability"] = result["v2_governance"]["reliability"]
        result["simulation"] = result["v2_governance"]["simulation"]
        result["mode"] = "POSTHOC_EXPLORATION" if match_date < frozen_inputs["run_as_of"][:10] else "LIVE_CANDIDATE"
        if not result["input_snapshot_gate"]["passed"]:
            from domain.market_quality import block_prediction
            block_prediction(result, "run_inputs_changed")
        result = enforce_full_real_market_gate(
            result,
            market_snapshot=current_odds,
            require_live_refresh=bool(force_refresh_odds),
            live_refresh_ok=bool(realtime.get('okooo', {}).get('refreshed')),
        )
        observed_risk_arguments = deepcopy(result)
        complete_risk_review(result, base_dir=getattr(self, 'base_dir', None),
                             defer_publication=True)
        finish_workflow_observation()
        from domain.inference_consumption import record_inference_consumption
        observation = core.get("inference_consumption_observation")
        if observation is not None:
            observation["file_inputs"] = workflow_trace["files"]
            observation["code"] = workflow_observation["code"]
            observation["code_drift"] = workflow_observation["code_drift"]
            observation["loaded_transforms"] = workflow_observation["loaded_transforms"]
            observation["loaded_transform_gaps"] = workflow_observation["loaded_transform_gaps"]
            frozen_gaps = (snapshot_state() or {}).get("gaps", [])
            observation["upstream_qualification_gaps"] = [
                gap for gap in frozen_gaps if gap == "fusion_parameters_not_registered"]
            observation["read_gaps"] = sorted(set(
                workflow_trace["gaps"] + [gap for gap in frozen_gaps
                                         if gap != "fusion_parameters_not_registered"]))
            observation["workflow_arguments"] = observed_workflow_arguments
            observation["postprocess_arguments"] = observed_postprocess_arguments
            observation["joint_arguments"] = observed_joint_arguments
            observation["risk_arguments"] = observed_risk_arguments
            observation["scopes"].extend([
                "workflow_frozen_context", "workflow_review_learning", "workflow_postprocess",
                "workflow_feature_snapshot", "joint_distribution", "workflow_governance",
                "risk_review", "loaded_project_transforms"])
            observation["uncovered_scopes"] = [
                scope for scope in observation["uncovered_scopes"]
                if scope not in ("workflow_postprocess", "loaded_dependency_bytecode")]
            try:
                repository = ManifestRegistry(getattr(self, "base_dir", SCRIPT_DIR)).repository
                result["inference_consumption"] = record_inference_consumption(
                    repository, frozen_inputs, observation, fixture_id=result.get("fixture_id"))
                from domain.inference_consumption import resolve_inference_consumption
                resolved_consumption = resolve_inference_consumption(
                    repository, result["inference_consumption"], run_id=frozen_inputs["run_id"],
                    snapshot_id=frozen_inputs["record_id"])
                result["inference_consumption_gate"] = {
                    "passed": resolved_consumption["production_qualified"],
                    "observation_complete": resolved_consumption["payload"]["observation_complete"],
                    "errors": resolved_consumption["qualification_errors"],
                    "reason": "native_dependencies_and_transform_qualification_required"}
            except (ValueError, TypeError, OSError) as exc:
                result["inference_consumption_gate"] = {
                    "passed": False, "reason": "inference_consumption_record_failed",
                    "error_type": type(exc).__name__,
                    "error_code": (str(exc) if str(exc).startswith("consumption_")
                                   else "serialization_or_binding_failure")}
        # 入账后的独立资格复核；不会重算概率或重复执行推理调权。
        validate_for_publication(result)
        release_snapshot()
        if result.get('prediction_blocked'):
            persist = False
            logger.warning(
                "预测未通过发布终审: %s vs %s [%s]",
                home_team, away_team, result['blocked_reason'],
            )

        if persist:
            if not self._persist_validated_prediction(
                    result, frozen_inputs=frozen_inputs, cache_params=cache_params,
                    league_code=league_code, force_refresh_odds=force_refresh_odds,
                    archive_only=archive_only):
                return result
        else:
            result['persisted'] = {'enabled': False, 'archived': False, 'memory_updated': False}
        if not result.get('prediction_blocked'):
            logger.info(
                "预测完成: %s vs %s -> %s (%.1f%%)",
                home_team, away_team, result.get('prediction'), 100 * float(result.get('confidence') or 0),
            )

        # 收口兜底：保证单场预测结果必带精算师 persona（即使 postprocess 未挂或被绕过）。
        # 已带完整 persona 的结果零回归保留，仅补缺失；沿用本预测器构建时的 agent_roles。
        ensure_runtime_profile(result, (self.runtime_profile or {}).get("agent_roles"))
        return result
    
    def generate_prediction_report(
        self,
        league_code: str,
        match_date: str,
        matches: List[Dict] = None,
        *,
        persist: bool = True,
        write_teams: bool = True,
        league_name_override: str = '',
    ) -> Dict[str, Any]:
        """生成预测并按批次决定是否写回 teams 与刷新统计。"""
        schedule_load_status = 'provided'
        schedule_load_reason = 'provided_matches'
        if not matches:
            schedule_load = self._load_schedule_matches(league_code, match_date)
            schedule_load_status = str(schedule_load.get('status') or 'missing')
            schedule_load_reason = str(schedule_load.get('reason') or '')
            matches = list(schedule_load.get('matches') or [])
            if matches:
                matches = self.snapshot_repository.fill_missing_current_odds(league_code, match_date, matches)
            elif schedule_load_status == 'missing':
                matches = self.snapshot_repository.get_matches_from_odds_snapshots(league_code, match_date)
                if not matches:
                    matches = self.snapshot_repository.get_matches_from_odds_history(league_code, match_date)
                if not matches:
                    matches = self.reporting_service.get_sample_matches(league_code)
        else:
            matches = self.snapshot_repository.fill_missing_current_odds(league_code, match_date, matches)
        
        if not matches:
            logger.warning(f"没有比赛数据: {league_code} {match_date}")
            return {
                'league_code': league_code,
                'match_date': match_date,
                'teams_file': None,
                'teams_updated': False,
                'prediction_count': 0,
                'accuracy_refreshed': False,
                'schedule_source_status': schedule_load_status,
                'schedule_source_reason': schedule_load_reason,
                'persisted': {
                    'enabled': bool(persist),
                    'archived': False,
                    'memory_updated': False,
                    'result_sync_registered': False,
                },
            }
        
        # 预测所有比赛
        predictions = []
        for match in matches:
            home = match.get('home_team', match.get('主队'))
            away = match.get('away_team', match.get('客队'))
            match_time = match.get('match_time', match.get('时间', ''))
            match_id = match.get('match_id', '')
            current_odds = match.get('current_odds')
            current_odds = self.live_refresh_service.refresh_report_match_odds(
                league_code=league_code,
                match_date=match_date,
                home_team=home,
                away_team=away,
                current_odds=current_odds,
                match_time=match_time,
                match_id=match_id,
            )

            analysis_context = {'report_refresh_failed': current_odds is None}
            receipt = getattr(self.live_refresh_service, "report_refresh_receipt", None)
            if isinstance(receipt, dict):
                analysis_context["report_refresh_receipt"] = dict(receipt)
            if league_name_override:
                analysis_context["competition_type"] = "friendly"
                analysis_context["okooo_league_name_override"] = league_name_override
            pred = self.predict_match(
                home,
                away,
                league_code,
                match_date,
                current_odds=current_odds,
                match_id=match_id,
                match_time=match_time,
                analysis_context=analysis_context,
                persist=False,
                # We already attempted a live refresh above in this loop; avoid double refreshing.
                force_refresh_odds=False,
            )
            if current_odds is None:
                pred.setdefault('realtime', {}).setdefault('okooo', {}).update(
                    attempted=True, refreshed=False, refresh_status='fetch_failed')
                enforce_full_real_market_gate(
                    pred, market_snapshot={}, require_live_refresh=True, live_refresh_ok=False)
            predictions.append(pred)
        
        teams_path = self.writeback.teams_file_path(league_code)
        teams_updated = False
        for prediction in predictions:
            validate_for_publication(prediction)
        if persist and write_teams and os.path.exists(teams_path):
            changed_count = self.writeback.write_predictions(league_code, match_date, predictions)
            teams_updated = changed_count > 0
            if teams_updated:
                logger.info(f"已更新 teams 文件: {teams_path}")
        elif persist and write_teams:
            logger.warning(f"未找到 teams 文件: {teams_path}")

        batch_summary = {
            'prediction_count': len(predictions),
            'accuracy_refreshed': False,
            'persisted': {
                'enabled': bool(persist),
                'archived': False,
                'memory_updated': False,
                'result_sync_registered': False,
            },
        }
        if persist:
            batch_summary = self.persistence_service.persist_prediction_batch(predictions, league_code)
            logger.info("批量预测已更新滚动记忆并刷新准确率统计")

        return {
            'league_code': league_code,
            'match_date': match_date,
            'teams_file': teams_path if teams_updated else None,
            'teams_updated': teams_updated,
            'prediction_count': len(predictions),
            'accuracy_refreshed': bool(batch_summary.get('accuracy_refreshed')),
            'schedule_source_status': schedule_load_status,
            'schedule_source_reason': schedule_load_reason,
            'persisted': batch_summary.get('persisted') or {
                'enabled': bool(persist),
                'archived': False,
                'memory_updated': False,
                'result_sync_registered': False,
            },
        }
    
    def _get_sample_matches(self, league_code: str) -> List[Dict]:
        return self.reporting_service.get_sample_matches(league_code)
    
    def _format_report(self, league_code: str, match_date: str, predictions: List[Dict]) -> str:
        return self.reporting_service.format_report(league_code, match_date, predictions)
