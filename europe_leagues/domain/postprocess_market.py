"""市场快照、模型融合分析、总进球分布与盘口变化叙事。"""

from __future__ import annotations
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from domain.draw_risk import assess_draw_risk
from domain.odds import (
    classify_handicap_depth_bucket,
    normalize_handicap_quarter_bucket,
    format_handicap_bucket_label,
)
from domain.review_bias import ReviewBiasService
from domain.review_learning import PredictionReviewLearningService
from domain.league_strategies import LeagueStrategyRegistry
from domain.league_strategies.types import (
    OutcomeAdjustmentContext,
    OutcomeAdjustmentPlanResult,
    ScoreRerankContext,
    ScoreRerankResult,
)


class _MarketAnalysisMixin:

    @staticmethod
    def build_market_snapshot(current_odds: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        if not isinstance(current_odds, dict):
            return {
                '凯利': {
                    'available': False,
                    'initial_status': 'unavailable',
                    'reason': 'kelly_market_unavailable',
                }
            }
        snapshot: Dict[str, Any] = {
            key: current_odds[key]
            for key in ("match_id", "captured_at", "identity_verified", "identity_source", "schedule")
            if key in current_odds
        }
        for key in ('欧赔', '亚值', '大小球', '凯利', '阵容'):
            value = current_odds.get(key)
            if isinstance(value, dict):
                snapshot[key] = dict(value)
        if snapshot.get('凯利'):
            from domain.market_indices import normalize_kelly_market
            snapshot['凯利'] = normalize_kelly_market(snapshot['凯利'])
        kelly = snapshot.get('凯利') if isinstance(snapshot.get('凯利'), dict) else {}
        if not kelly:
            snapshot['凯利'] = {
                'available': False,
                'initial_status': 'unavailable',
                'reason': 'kelly_market_unavailable',
            }
        else:
            initial = kelly.get('initial') if isinstance(kelly.get('initial'), dict) else {}
            initial_available = all(
                initial.get(key) not in (None, '')
                for key in ('home', 'draw', 'away')
            )
        if kelly and not initial_available:
            kelly['initial_status'] = 'unavailable'
            kelly['initial_unavailable_reason'] = 'source_does_not_expose_initial_kelly'
            kelly['available'] = bool(kelly.get('final'))
            snapshot['凯利'] = kelly
        return snapshot

    @staticmethod
    def build_model_fusion_analysis(
        fusion_result: Dict[str, Any],
        realtime: Dict[str, Any],
    ) -> Dict[str, Any]:
        """暴露两阶段融合的可解释性：模型概率、市场概率、α 与各模型对比。"""
        market_fusion = fusion_result.get('market_fusion') if isinstance(fusion_result, dict) else None
        market_fusion = market_fusion if isinstance(market_fusion, dict) else {}
        model_only = fusion_result.get('model_only') if isinstance(fusion_result, dict) else None
        model_only = model_only if isinstance(model_only, dict) else {}
        final = fusion_result.get('final') if isinstance(fusion_result, dict) else None
        final = final if isinstance(final, dict) else {}
        all_models = fusion_result.get('all_models') if isinstance(fusion_result, dict) else {}
        all_models = all_models if isinstance(all_models, dict) else {}

        context = realtime.get('context_applied', {}) if isinstance(realtime, dict) else {}
        alpha_diag = context.get('market_alpha') if isinstance(context.get('market_alpha'), dict) else {}
        expert_signals = context.get('expert_signals') if isinstance(context.get('expert_signals'), dict) else {}

        def _round(p: Dict[str, Any]) -> Dict[str, float]:
            return {
                'home_win': round(float(p.get('home_win') or 0.0), 4),
                'draw': round(float(p.get('draw') or 0.0), 4),
                'away_win': round(float(p.get('away_win') or 0.0), 4),
            }

        market_probs = market_fusion.get('market_probs') if isinstance(market_fusion.get('market_probs'), dict) else None

        per_model = {}
        for name, pred in all_models.items():
            if isinstance(pred, dict):
                per_model[name] = _round(pred)

        expert_pred = all_models.get('expert') if isinstance(all_models.get('expert'), dict) else {}
        ensemble_pred = all_models.get('ensemble') if isinstance(all_models.get('ensemble'), dict) else {}

        return {
            'two_stage': True,
            'component_audit': fusion_result.get('component_audit') or {},
            'conditional_fusion_learning': (context.get('applied_weights') or {}).get('conditional_fusion_learning')
                if isinstance(context.get('applied_weights'), dict) else None,
            'stage1_model_only': _round(model_only),
            'stage2_market_fusion': {
                'applied': bool(market_fusion.get('applied')),
                'alpha': market_fusion.get('alpha'),
                'reason': alpha_diag.get('reason') or market_fusion.get('reason'),
                'regime': alpha_diag.get('regime'),
                'market_probs': _round(market_probs) if market_probs else None,
                'market_favorite_prob': alpha_diag.get('market_favorite_prob'),
            },
            'data_quality': {
                'strength_quality': context.get('strength_quality'),
                'home_advantage_factor': context.get('home_advantage_factor'),
            },
            'final': _round(final),
            'expert': {
                'probs': _round(expert_pred) if expert_pred else None,
                'expert_score': expert_pred.get('expert_score'),
                'factors': expert_pred.get('expert_factors'),
                'signals': expert_signals or None,
            },
            'ensemble': {
                'probs': _round(ensemble_pred) if ensemble_pred else None,
                'stacking_weighted': ensemble_pred.get('stacking_weighted'),
            },
            'per_model_probabilities': per_model,
        }

    @staticmethod
    def compute_total_goals_distribution(score_probs: Dict[str, float], max_bucket: int = 7) -> Dict[str, Any]:
        if not isinstance(score_probs, dict) or not score_probs:
            return {'available': False, 'reason': 'no_score_probs'}
        buckets = {str(i): 0.0 for i in range(max_bucket + 1)}
        buckets[f'{max_bucket}+'] = 0.0
        for score, prob in score_probs.items():
            if not isinstance(prob, (int, float)):
                continue
            match = re.match(r'^(\d+)\s*-\s*(\d+)$', str(score).strip())
            if not match:
                continue
            total_goals = int(match.group(1)) + int(match.group(2))
            if total_goals >= max_bucket:
                buckets[f'{max_bucket}+'] += float(prob)
            else:
                buckets[str(total_goals)] += float(prob)

        total_prob = sum(buckets.values())
        if total_prob > 0:
            for key in list(buckets.keys()):
                buckets[key] = buckets[key] / total_prob

        top = sorted(((key, buckets[key]) for key in buckets.keys()), key=lambda item: item[1], reverse=True)[:3]
        return {
            'available': True,
            'buckets': {key: round(float(value), 6) for key, value in buckets.items()},
            'top_totals': [{'total': key, 'prob': round(float(value), 4)} for key, value in top],
            'tail_bucket': f'{max_bucket}+',
        }

    @staticmethod
    def build_market_change_narrative(
        current_odds: Optional[Dict[str, Any]],
        realtime: Optional[Dict[str, Any]],
        top_scores: Optional[List[Tuple[str, float]]] = None,
    ) -> str:
        """把盘口数据变化（初盘→终盘、市场可信度、市场权重）解读成一句简短中文。

        素材取自实时盘口快照与 run() 已生成的诊断（market_alpha / odds_anomaly），
        以及最可能比分概率（top_scores），不做任何新建模，只做面向用户的口语化归纳。
        """
        odds = current_odds if isinstance(current_odds, dict) else {}
        ctx = realtime.get('context_applied', {}) if isinstance(realtime, dict) else {}

        def _f(v):
            try:
                return float(v)
            except (TypeError, ValueError):
                return None

        parts: List[str] = []

        # 欧赔初盘→终盘方向：主胜赔率走低=主队被看高，走高=主队被看低
        euro = odds.get('欧赔') if isinstance(odds.get('欧赔'), dict) else {}
        ei = euro.get('initial') if isinstance(euro.get('initial'), dict) else {}
        ef = euro.get('final') if isinstance(euro.get('final'), dict) else {}
        hi, hf = _f(ei.get('home')), _f(ef.get('home'))
        ai, af = _f(ei.get('away')), _f(ef.get('away'))
        if hi and hf and ai and af:
            dh, da = hf - hi, af - ai
            thr = 0.03
            if dh <= -thr and da >= thr:
                parts.append('欧赔向主队收紧（主降客升），市场临场更看好主队')
            elif dh >= thr and da <= -thr:
                parts.append('欧赔向客队收紧（客降主升），市场临场更看好客队')
            elif abs(dh) < thr and abs(da) < thr:
                parts.append('欧赔初终盘基本不动，市场维持原判')
            elif dh <= -thr:
                parts.append('主胜赔率走低，资金略偏主队')
            elif da <= -thr:
                parts.append('客胜赔率走低，资金略偏客队')

        # 亚盘让球深浅变化
        asian = odds.get('亚盘') if isinstance(odds.get('亚盘'), dict) else (odds.get('亚值') if isinstance(odds.get('亚值'), dict) else {})
        ti = asian.get('initial') if isinstance(asian.get('initial'), dict) else {}
        tf = asian.get('final') if isinstance(asian.get('final'), dict) else {}
        hcp_i = ti.get('handicap_text') or ti.get('盘口')
        hcp_f = tf.get('handicap_text') or tf.get('盘口')
        if hcp_i and hcp_f and str(hcp_i).strip() != str(hcp_f).strip():
            parts.append(f'亚盘由 {str(hcp_i).strip()} 变为 {str(hcp_f).strip()}')

        # 大小球盘口升降
        totals = odds.get('大小球') if isinstance(odds.get('大小球'), dict) else {}
        li = _f((totals.get('initial') or {}).get('line'))
        lf = _f((totals.get('final') or {}).get('line'))
        if li is not None and lf is not None and abs(lf - li) >= 0.05:
            parts.append(f'总进球盘口由 {li:g} {"升" if lf > li else "降"}到 {lf:g}')

        # 市场可信度（诱盘 vs 真实调整）
        anomaly = ((ctx.get('lambda_calibration') or {}).get('odds_anomaly') or {}) if isinstance(ctx.get('lambda_calibration'), dict) else {}
        level = anomaly.get('level')
        if level in ('medium', 'high'):
            reason = (anomaly.get('reasons') or [None])[0]
            tail = f'（{reason}）' if reason else ''
            parts.append(f'盘口异常信号偏强{tail}，对市场降权防诱盘')
        elif level == 'low':
            parts.append('盘口存在轻微背离，整体仍可信')
        elif level == 'none' and anomaly.get('available'):
            parts.append('多公司报价一致，盘口可信度高')

        # 庄家操盘交叉手法判别（盘×球×欧赔×凯利）的警示标签
        operation = ctx.get('market_operation_pattern') if isinstance(ctx.get('market_operation_pattern'), dict) else {}
        if operation.get('available'):
            labels = operation.get('warning_labels') if isinstance(operation.get('warning_labels'), list) else []
            verdict = operation.get('verdict')
            pattern_cn = operation.get('pattern_cn') or ''
            verdict_cn = {'deceptive': '诱导', 'genuine': '真实', 'neutral': '中性'}.get(verdict, '')
            if labels:
                head = f'[{pattern_cn}·{verdict_cn}] ' if (pattern_cn or verdict_cn) else ''
                parts.append(head + '/'.join(str(x) for x in labels))

        # 市场权重（α）档位说明
        alpha = ctx.get('market_alpha') if isinstance(ctx.get('market_alpha'), dict) else {}
        regime = alpha.get('regime')
        regime_text = {
            'hot_favorite': '市场强烈看好一方但盘口可疑，已降低市场权重',
            'hot_favorite_trusted': '市场强烈看好一方且盘口可信，维持对市场的信任',
            'news_shock': '有伤停/换帅等突发消息，提高了市场权重',
            'no_strength_data': '缺真实球员数据，更依赖市场盘口',
            'data_poor': '联赛样本偏少，更依赖市场盘口',
        }.get(regime)
        if regime_text:
            parts.append(regime_text)

        # 最可能比分概率（取前三个）
        if top_scores:
            score_bits = []
            for score, prob in top_scores[:3]:
                p = _f(prob)
                if str(score).strip() and p is not None:
                    score_bits.append(f'{str(score).strip()}({p:.0%})')
            if score_bits:
                parts.append('最可能比分 ' + '、'.join(score_bits))

        if not parts:
            return '盘口数据稳定，无明显临场变化。'
        return '；'.join(parts) + '。'
