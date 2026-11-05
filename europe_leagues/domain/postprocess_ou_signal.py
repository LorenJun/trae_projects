"""大小球市场信号：快照时序、临场水位序列、OU 上下文附着与市场信号提取。"""

from __future__ import annotations
import re
import math
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from domain.market_water import normalize_water_pair, normalize_water_block, water_movement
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


class _OverUnderSignalMixin:

    @staticmethod
    def _parse_snapshot_ts(raw: Any) -> Optional[datetime]:
        if raw is None:
            return None
        s = str(raw).strip()
        if not s:
            return None
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None

    @staticmethod
    def _snapshot_window_delta(
        parsed: List[Tuple[datetime, Dict[str, Any]]],
        window_hours: float,
    ) -> Optional[Dict[str, Any]]:
        """在 parsed（升序）中取「最新点」与「不晚于 ref-window」的最近旧点做差值。

        若窗口外无点则回退最早点；仍无有效基线返回 None。
        """
        if len(parsed) < 2:
            return None
        ref_t, ref_pt = parsed[-1]
        cutoff = ref_t - timedelta(hours=window_hours)
        baseline: Optional[Tuple[datetime, Dict[str, Any]]] = None
        for entry in parsed[:-1]:
            if entry[0] <= cutoff:
                baseline = entry
        if baseline is None:
            baseline = parsed[0]
            if baseline[0] >= ref_t:
                return None
        base_t, base_pt = baseline

        def _f(v: Any) -> Optional[float]:
            try:
                return float(v) if v is not None else None
            except (TypeError, ValueError):
                return None

        rl, bl = _f(ref_pt.get("line")), _f(base_pt.get("line"))
        movement = water_movement({"initial": base_pt, "final": ref_pt}, ("over", "under"))
        delta = movement.get("delta") or {}
        return {
            "window_hours": window_hours,
            "elapsed_hours": round((ref_t - base_t).total_seconds() / 3600.0, 3),
            "line_delta": round(rl - bl, 3) if (rl is not None and bl is not None) else None,
            "over_water_delta": delta.get("over"),
            "under_water_delta": delta.get("under"),
            "water_comparison": movement,
            "baseline_captured_at": base_pt.get("captured_at"),
            "ref_captured_at": ref_pt.get("captured_at"),
        }

    @staticmethod
    def _derive_live_series(snapshots: Any) -> Optional[Dict[str, Any]]:
        """从 `大小球.snapshots[]` 时序点派生 1h/3h/6h 窗口的 line/水位变化。

        - 仅做诊断字段输出（不改任何概率）。
        - 上游 `okooo_save_snapshot._merge_totals_snapshots` 累积存储时序。
        - 派生窗口便于下游 archive 复盘「暗钱临场变化 vs 结果」的相关性。
        """
        if not isinstance(snapshots, list) or len(snapshots) < 2:
            return None
        parsed: List[Tuple[datetime, Dict[str, Any]]] = []
        for pt in snapshots:
            if not isinstance(pt, dict):
                continue
            t = _OverUnderSignalMixin._parse_snapshot_ts(pt.get("captured_at"))
            if t is None:
                continue
            parsed.append((t, pt))
        if len(parsed) < 2:
            return None
        parsed.sort(key=lambda x: x[0])
        first_t, _ = parsed[0]
        last_t, _ = parsed[-1]
        return {
            "snapshots_count": len(parsed),
            "span_hours": round((last_t - first_t).total_seconds() / 3600.0, 3),
            "first_captured_at": parsed[0][1].get("captured_at"),
            "last_captured_at": parsed[-1][1].get("captured_at"),
            "last_1h": _OverUnderSignalMixin._snapshot_window_delta(parsed, 1.0),
            "last_3h": _OverUnderSignalMixin._snapshot_window_delta(parsed, 3.0),
            "last_6h": _OverUnderSignalMixin._snapshot_window_delta(parsed, 6.0),
        }

    @staticmethod
    def attach_over_under_context(
        over_under: Dict[str, Any],
        current_odds: Optional[Dict[str, Any]],
        learning_diag: Optional[Dict[str, Any]],
        ou_line_source: str,
        realtime_context_applied: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not isinstance(over_under, dict):
            return over_under
        over_under['line_source'] = ou_line_source
        if isinstance(learning_diag, dict) and learning_diag.get('applied'):
            over_under['league_learning'] = {
                'sample_size': learning_diag.get('sample_size'),
                'signals': learning_diag.get('signals', []),
                'recent_avg_goals': learning_diag.get('recent_avg_goals'),
                'over25_rate': learning_diag.get('over25_rate'),
                'over35_rate': learning_diag.get('over35_rate'),
                'btts_rate': learning_diag.get('btts_rate'),
                'clean_sheet_rate': learning_diag.get('clean_sheet_rate'),
            }
        try:
            market_ou = None
            if isinstance(current_odds, dict):
                block = current_odds.get('大小球')
                if isinstance(block, dict):
                    block = normalize_water_block(block, ("over", "under"))
                    final = block.get('final') if isinstance(block.get('final'), dict) else {}
                    initial = block.get('initial') if isinstance(block.get('initial'), dict) else {}
                    market_ou = {'final': final or {}, 'initial': initial or {}}
                    if isinstance(block.get('consensus'), dict):
                        market_ou['consensus'] = block.get('consensus') or {}
                    if isinstance(block.get('companies'), list):
                        market_ou['companies'] = block.get('companies') or []
                    if block.get('company_mode'):
                        market_ou['company_mode'] = block.get('company_mode')
                    if isinstance(block.get('snapshots'), list):
                        market_ou['snapshots'] = block.get('snapshots') or []
            if market_ou:
                over_under['market'] = market_ou
                live_series = _OverUnderSignalMixin._derive_live_series(
                    market_ou.get('snapshots')
                )
                if live_series:
                    over_under['live_series'] = live_series
                if isinstance(realtime_context_applied, dict):
                    realtime_context_applied['ou_market'] = market_ou
                    if live_series:
                        realtime_context_applied['ou_live_series'] = live_series
        except Exception:
            pass
        return over_under

    def apply_review_over_under_adjustment(
        self,
        *,
        over_under: Dict[str, Any],
        league_code: Optional[str],
        review_learning: Optional[Dict[str, Any]],
        match_intelligence: Optional[Dict[str, Any]] = None,
        suppress_over_shift: bool = False,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        return self.review_bias.apply_review_over_under_adjustment(
            over_under=over_under,
            league_code=league_code,
            review_learning=review_learning,
            match_intelligence=match_intelligence,
            suppress_over_shift=suppress_over_shift,
        )

    def normalize_ou_market_prices(self, prices: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        return normalize_water_pair(prices)

    def classify_water_tier(self, decimal_odds: Optional[float]) -> Dict[str, Any]:
        """按香港水位口径分档：港水 = 小数赔率 − 1。
        0.85 以下=低水(底水)、0.86–0.95=中水、0.96 以上=高水。
        """
        if not isinstance(decimal_odds, (int, float)) or not math.isfinite(decimal_odds) or decimal_odds <= 1.0:
            return {'available': False, 'tier': None, 'hk_water': None}
        hk = round(float(decimal_odds) - 1.0, 4)
        if hk <= 0.85:
            tier = 'low'
        elif hk <= 0.95:
            tier = 'mid'
        else:
            tier = 'high'
        return {'available': True, 'tier': tier, 'hk_water': hk}

    @staticmethod
    def _ou_matrix_over_under(
        home_lambda: float,
        away_lambda: float,
        rho: float,
        line: float,
    ) -> Tuple[Optional[float], Optional[float]]:
        """用 λ(主/客)+ρ 重建 Dixon-Coles 比分矩阵，返回盘口线上的原始 (P大, P小)。

        与 bundesliga_ev_backtest.score_matrix / prob_over / ou_settle 同口径：
          - 总进球 > line → 大；< line → 小；== line（整线）→ 走盘，不计入任一侧；
          - .25/.75 半线拆成相邻两条整/半子线各半仓，取均值；
          - 概率取原始积分（不重归一化），edge 再与去水市场概率相减——刻意保持一致。
        """
        try:
            from models import DixonColesModel
        except Exception:
            return None, None
        MAX_GOALS = 10  # 德甲高进球需比默认更宽以免截断大球尾部
        try:
            dc = DixonColesModel(rho=rho)
            probs = dc.predict_with_dixon_coles(
                max(0.05, float(home_lambda)),
                max(0.05, float(away_lambda)),
                max_goals=MAX_GOALS,
            )
        except Exception:
            return None, None
        sp = probs.get('score_probs') if isinstance(probs, dict) else None
        if not isinstance(sp, dict) or not sp:
            return None, None

        def _over_under_at(ln: float) -> Tuple[float, float]:
            over = under = 0.0
            for score, p in sp.items():
                try:
                    home_goals, away_goals = str(score).split('-')
                    tot = int(home_goals) + int(away_goals)
                except Exception:
                    continue
                if tot > ln:
                    over += float(p)
                elif tot < ln:
                    under += float(p)
                # tot == ln → 走盘，不计入
            return over, under

        frac = round(line - int(line), 2)
        if frac in (0.25, 0.75):
            lo_over, lo_under = _over_under_at(line - 0.25)
            hi_over, hi_under = _over_under_at(line + 0.25)
            return (lo_over + hi_over) / 2, (lo_under + hi_under) / 2
        return _over_under_at(line)

    def build_ou_ev_shadow_signal(
        self,
        *,
        league_code: Optional[str],
        home_lambda: Optional[float],
        away_lambda: Optional[float],
        current_odds: Optional[Dict[str, Any]],
        edge_threshold: float = 0.02,
    ) -> Dict[str, Any]:
        """德甲大球 EV 影子标记（只读，不改任何概率/方向/仓位）。

        背景：德甲比分命中存在结构性天花板（高进球、高方差），继续调 λ/分布对精确比分
        无净收益。离线 EV 分层验证（bundesliga_ev_backtest.py，302 场跨赛季 hold-out）发现：
        **大小球 over 侧、模型 edge≥+0.02** 子集在 26-27 纯样本外仍为正 ROI，是德甲少数
        稳定的价值区。本方法把该信号以只读标记形式接进预测输出，供日报追踪其后验命中/ROI，
        不参与 argmax、不改写 over_under 方向、不产生下注建议。

        口径与离线回测完全一致：
          - 模型 P(大) = λ(主/客)+联赛 ρ 重建的 Dixon-Coles 比分矩阵在市场盘口线上的原始积分；
          - 市场 P(大) = 澳客**收盘**大小球 over/under 赔率比例法去水反解；
          - edge = 模型 P(大) − 市场 P(大)；仅当 over 侧为模型较大 edge 侧且 edge≥阈值时点亮。
        """
        signal: Dict[str, Any] = {'available': False, 'applied': False, 'reason': None}
        # 仅德甲启用：验证结论只在德甲成立，其余联赛的 OU edge 随分层呈噪声（ROI≈0）。
        if str(league_code or '').strip() != 'bundesliga':
            signal['reason'] = 'league_not_enabled'
            return signal
        hl = self._safe_float(home_lambda)
        al = self._safe_float(away_lambda)
        if hl is None or al is None or hl <= 0 or al <= 0:
            signal['reason'] = 'invalid_lambda'
            return signal
        totals = (
            current_odds.get('大小球')
            if isinstance(current_odds, dict) and isinstance(current_odds.get('大小球'), dict)
            else {}
        )
        final = totals.get('final') if isinstance(totals.get('final'), dict) else {}
        line = self._safe_float(final.get('line'))
        prices = self.normalize_ou_market_prices(final)
        if line is None or not prices.get('available'):
            signal['reason'] = 'missing_ou_market'
            return signal
        mkt_over = self._safe_float(prices.get('over_prob'))
        mkt_under = self._safe_float(prices.get('under_prob'))
        if mkt_over is None or mkt_under is None:
            signal['reason'] = 'missing_market_prob'
            return signal
        try:
            from domain.constants import resolve_rho
        except Exception:
            signal['reason'] = 'model_unavailable'
            return signal
        model_over, model_under = self._ou_matrix_over_under(hl, al, resolve_rho(league_code), float(line))
        if model_over is None or model_under is None:
            signal['reason'] = 'matrix_failed'
            return signal
        edge_over = model_over - mkt_over
        edge_under = model_under - mkt_under
        model_side = 'over' if edge_over >= edge_under else 'under'
        signal.update({
            'available': True,
            'league_code': 'bundesliga',
            'line': round(float(line), 3),
            'model_over': round(float(model_over), 4),
            'market_over': round(float(mkt_over), 4),
            'edge_over': round(float(edge_over), 4),
            'model_side': model_side,
            'total_lambda': round(hl + al, 3),
            'edge_threshold': round(float(edge_threshold), 4),
        })
        # 只在「over 侧为模型较大 edge 侧」且「over edge≥阈值」时点亮影子标记——
        # 与离线 over-only 子集 edge≥+0.02 的价值区完全对齐。
        if model_side == 'over' and edge_over >= edge_threshold:
            signal['applied'] = True
        else:
            signal['reason'] = 'below_threshold_or_under_side'
        return signal

    def extract_over_under_market_signal(self, current_odds: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        totals = current_odds.get('大小球') if isinstance(current_odds, dict) and isinstance(current_odds.get('大小球'), dict) else {}
        totals = normalize_water_block(totals, ("over", "under"))
        initial = totals.get('initial') if isinstance(totals.get('initial'), dict) else {}
        final = totals.get('final') if isinstance(totals.get('final'), dict) else {}
        initial_line = self._safe_float(initial.get('line'))
        final_line = self._safe_float(final.get('line'))
        initial_prices = self.normalize_ou_market_prices(initial)
        final_prices = self.normalize_ou_market_prices(final)
        if initial_line is None or final_line is None or not initial_prices.get('available') or not final_prices.get('available'):
            return {'available': False, 'reason': 'missing_ou_market'}
        bias_initial = float(initial_prices.get('over_prob') or 0.0) - float(initial_prices.get('under_prob') or 0.0)
        bias_final = float(final_prices.get('over_prob') or 0.0) - float(final_prices.get('under_prob') or 0.0)
        line_delta = final_line - initial_line
        bias_delta = bias_final - bias_initial
        signals: List[str] = []
        if line_delta >= 0.24:
            signals.append('ou_line_up')
        elif line_delta <= -0.24:
            signals.append('ou_line_down')
        movement = water_movement(totals, ("over", "under"))
        if not movement.get("available"):
            return {'available': False, 'reason': movement.get('reason')}
        if movement["delta"]["over"] < -1e-9:
            signals.append('over_water_drop')
        if movement["delta"]["under"] < -1e-9:
            signals.append('under_water_drop')
        goal_pressure = 'balanced'
        if bias_final >= 0.03:
            goal_pressure = 'over'
        elif bias_final <= -0.03:
            goal_pressure = 'under'
        direction = 1.0 if goal_pressure == 'over' else -1.0 if goal_pressure == 'under' else 0.0
        pace_shift = direction * (abs(line_delta) * 0.12 + abs(bias_delta) * 0.36 + abs(bias_final) * 0.10)
        # 欧赔终盘强弱差：用于大小球结构修正（强队大胜倾向走大、势均才偏小）。
        # fav_prob = 去水归一后强侧（主/客取高者）获胜隐含概率；mismatch = 主客胜率差。
        fav_prob = None
        mismatch = 0.0
        euro = current_odds.get('欧赔') if isinstance(current_odds, dict) else None
        euro_final = euro.get('final') if isinstance(euro, dict) and isinstance(euro.get('final'), dict) else {}
        euro_home = self._safe_float(euro_final.get('home'))
        euro_draw = self._safe_float(euro_final.get('draw'))
        euro_away = self._safe_float(euro_final.get('away'))
        if (
            euro_home and euro_draw and euro_away
            and euro_home > 1.01 and euro_draw > 1.01 and euro_away > 1.01
        ):
            inv_sum = 1.0 / euro_home + 1.0 / euro_draw + 1.0 / euro_away
            if inv_sum > 0:
                prob_home = (1.0 / euro_home) / inv_sum
                prob_away = (1.0 / euro_away) / inv_sum
                fav_prob = max(prob_home, prob_away)
                mismatch = abs(prob_home - prob_away)
        # 盘水背离：降盘却把大球水位压低（暗钱买大），或升盘却把小球水位压低。
        # 明面盘口与暗钱方向相反 → 视为诱导信号，给被加注一侧额外加成。
        # 加成强度按香港水位档位缩放：底水(低水)最强、中水折半、高水基本忽略。
        tier_weight = {'low': 1.0, 'mid': 0.65, 'high': 0.25}
        over_water_tier = self.classify_water_tier(final_prices.get('over_decimal'))
        under_water_tier = self.classify_water_tier(final_prices.get('under_decimal'))
        ou_line_water_divergence = None
        if 'ou_line_down' in signals and 'over_water_drop' in signals and goal_pressure == 'over':
            weight = tier_weight.get(over_water_tier.get('tier'), 0.5)
            boost = min(0.14, abs(line_delta) * 0.14 + abs(bias_delta) * 0.28) * weight
            pace_shift += boost
            signals.append('ou_line_down_over_backed_divergence')
            ou_line_water_divergence = {
                'side': 'over', 'boost': round(boost, 6),
                'water_tier': over_water_tier.get('tier'), 'hk_water': over_water_tier.get('hk_water'),
            }
        elif 'ou_line_up' in signals and 'under_water_drop' in signals and goal_pressure == 'under':
            weight = tier_weight.get(under_water_tier.get('tier'), 0.5)
            boost = min(0.14, abs(line_delta) * 0.14 + abs(bias_delta) * 0.28) * weight
            pace_shift -= boost
            signals.append('ou_line_up_under_backed_divergence')
            ou_line_water_divergence = {
                'side': 'under', 'boost': round(boost, 6),
                'water_tier': under_water_tier.get('tier'), 'hk_water': under_water_tier.get('hk_water'),
            }
        # 临场压盘诱多识别：赛前格局被压（降盘）但大球静态处在中低水位，
        # 庄家压低大小球盘面、却不肯为大球开出高赔付（中低水=不鼓励买大），
        # 是典型「压盘诱小、暗里防大」的操盘手法 → 给 over 侧加成，把比分推向大格局。
        # 与上面的「背离加成」互斥（背离要求水位还在下降；此处只看静态中低水）。
        ou_line_down_low_water_trap = None
        if (
            'ou_line_down' in signals
            and ou_line_water_divergence is None
            and over_water_tier.get('available')
            and over_water_tier.get('tier') in ('low', 'mid')
            and goal_pressure != 'under'
        ):
            weight = tier_weight.get(over_water_tier.get('tier'), 0.5)
            boost = min(0.10, abs(line_delta) * 0.12 + max(0.0, bias_delta) * 0.18 + 0.03) * weight
            if boost > 1e-6:
                pace_shift += boost
                signals.append('ou_line_down_low_water_over_trap')
                ou_line_down_low_water_trap = {
                    'side': 'over', 'boost': round(boost, 6),
                    'water_tier': over_water_tier.get('tier'), 'hk_water': over_water_tier.get('hk_water'),
                }
        # 弱加成：盘口未移动（无升降盘），但单侧水位下降=暗钱进场。
        # 强度低于背离加成（封顶 0.05），且按水位档位缩放——只有底水才算真买。
        ou_flat_water_nudge = None
        line_static = ('ou_line_down' not in signals) and ('ou_line_up' not in signals)
        if line_static and ou_line_water_divergence is None:
            if 'over_water_drop' in signals and 'under_water_drop' not in signals:
                over_drop = abs(movement["delta"]["over"])
                weight = tier_weight.get(over_water_tier.get('tier'), 0.5)
                boost = min(0.05, over_drop * 0.45) * weight
                if boost > 1e-6:
                    pace_shift += boost
                    signals.append('ou_flat_line_over_backed_weak')
                    ou_flat_water_nudge = {
                        'side': 'over', 'boost': round(boost, 6),
                        'water_tier': over_water_tier.get('tier'), 'hk_water': over_water_tier.get('hk_water'),
                    }
            elif 'under_water_drop' in signals and 'over_water_drop' not in signals:
                under_drop = abs(movement["delta"]["under"])
                weight = tier_weight.get(under_water_tier.get('tier'), 0.5)
                boost = min(0.05, under_drop * 0.45) * weight
                if boost > 1e-6:
                    pace_shift -= boost
                    signals.append('ou_flat_line_under_backed_weak')
                    ou_flat_water_nudge = {
                        'side': 'under', 'boost': round(boost, 6),
                        'water_tier': under_water_tier.get('tier'), 'hk_water': under_water_tier.get('hk_water'),
                    }
        # 修正1（实力悬殊→推大）：复盘 6-19 三场强弱分明的对决（瑞士4-1、加拿大6-0）模型却判小球。
        # 当强侧获胜隐含概率显著高（fav_prob ≥ 0.60）、盘线不高（≤2.75）、且大小球盘口本身中性，
        # 给 over 侧正向 pace_shift：强队进攻碾压倾向打出超盘线的总进球。
        # 关键约束：仅在 goal_pressure == 'balanced'（市场无大小球倾向）时触发。
        # 若市场已显式压小球（goal_pressure == 'under'，如 2.75 线的葡萄牙vs刚果 bias≈-0.05），
        # 不能用「强弱差」盲目推大去对抗市场的小球定价——那会抹掉正确的小球边际、并挡住修正3。
        mismatch_over_push = None
        if (
            fav_prob is not None
            and fav_prob >= 0.60
            and final_line <= 2.75
            and goal_pressure == 'balanced'
            and ou_line_water_divergence is None
        ):
            boost = min(0.045, (fav_prob - 0.60) * 0.30 + 0.012)
            if boost > 1e-6:
                pace_shift += boost
                signals.append('ou_strength_mismatch_over_push')
                mismatch_over_push = {
                    'side': 'over', 'boost': round(boost, 6),
                    'fav_prob': round(fav_prob, 4),
                }
        balanced_high_line_over_nudge = False
        if (
            goal_pressure == 'balanced'
            and final_line >= 3.25
            and bias_final >= 0.012
            and bias_delta >= -0.015
            and ('over_water_drop' in signals or line_delta >= 0.0)
        ):
            pace_shift = max(
                0.008,
                min(
                    0.016,
                    max(0.0, line_delta) * 0.06 + max(0.0, bias_delta) * 0.22 + max(0.0, bias_final) * 0.14,
                ),
            )
            balanced_high_line_over_nudge = True
            signals.append('ou_high_line_balanced_over_nudge')
        # 修正3（静态水位分层→推小）：6-19 墨西哥vs韩国复盘——盘口未动、小球侧终盘 1.85(港水0.85=底水)、
        # 大球侧 1.95(中水)，钱明显压小球，但 bias_final=-0.026 落在 balanced 带、又超出低线偏小规则的
        # |bias|≤0.02 闸门 → 全部规则失灵，base λ 误判「大58%」。补一条「静态水位档位不对称」识别：
        # 低线(≤2.75) + 小球侧底水 + 大球侧非底水 + 非统治级强队(fav_prob<0.60) + 无任何买大信号 → 推小。
        under_low_water_nudge = None
        under_tier = under_water_tier.get('tier')
        over_tier = over_water_tier.get('tier')
        if (
            goal_pressure != 'over'
            and not balanced_high_line_over_nudge
            and mismatch_over_push is None
            and (fav_prob is None or fav_prob < 0.60)
            and final_line <= 2.75
            and under_water_tier.get('available')
            and under_tier == 'low'
            and over_tier in ('mid', 'high')
            and 'over_water_drop' not in signals
            and ou_line_water_divergence is None
            and ou_line_down_low_water_trap is None
            and line_delta <= 0.0
        ):
            under_hk = under_water_tier.get('hk_water') or 0.85
            over_hk = over_water_tier.get('hk_water') or 0.95
            water_gap = max(0.0, float(over_hk) - float(under_hk))
            boost = min(0.024, water_gap * 0.15 + 0.012)
            if boost > 1e-6:
                pace_shift -= boost
                signals.append('ou_low_line_under_low_water')
                under_low_water_nudge = {
                    'side': 'under', 'boost': round(boost, 6),
                    'under_hk': round(float(under_hk), 4), 'over_hk': round(float(over_hk), 4),
                }
        # 复盘特征（24场）：低盘线（小组赛常见 2.0–2.5）+ 中性水位（大小赔率几乎对开，
        # 庄家无倾向）+ 盘口未升、无暗钱买大信号 → 实际几乎一边倒走小（3/3）。
        # 与上面的「高线均势诱大」对称：低线均势更应偏小。仅在无任何 over 加成时生效，
        # 给一个小幅负 pace_shift 把比分往小格局收。
        # 修正2（势均护栏）：6-19 复盘发现强弱悬殊的大胜场（如瑞士/加拿大）会被误判小球，
        # 故仅在双方实力接近（mismatch ≤ 0.15）且修正1未推大时才允许偏小。
        balanced_low_line_under_nudge = False
        if (
            goal_pressure == 'balanced'
            and not balanced_high_line_over_nudge
            and under_low_water_nudge is None
            and mismatch_over_push is None
            and mismatch <= 0.15
            and final_line <= 2.5
            and abs(bias_final) <= 0.02
            and line_delta <= 0.0
            and 'over_water_drop' not in signals
            and ou_line_water_divergence is None
            and ou_line_down_low_water_trap is None
            and ou_flat_water_nudge is None
        ):
            pace_shift = min(
                -0.008,
                -(0.008 + abs(min(0.0, line_delta)) * 0.06),
            )
            pace_shift = max(pace_shift, -0.016)
            balanced_low_line_under_nudge = True
            signals.append('ou_low_line_balanced_under_nudge')
        return {
            'available': True,
            'goal_pressure': goal_pressure,
            'signals': signals,
            'initial_line': initial_line,
            'final_line': final_line,
            'line_delta': round(line_delta, 4),
            'bias_initial': round(bias_initial, 6),
            'bias_final': round(bias_final, 6),
            'bias_delta': round(bias_delta, 6),
            'pace_shift': round(pace_shift, 6),
            'balanced_high_line_over_nudge': balanced_high_line_over_nudge,
            'balanced_low_line_under_nudge': balanced_low_line_under_nudge,
            'under_low_water_nudge': under_low_water_nudge,
            'mismatch_over_push': mismatch_over_push,
            'fav_prob': round(fav_prob, 6) if fav_prob is not None else None,
            'strength_mismatch': round(mismatch, 6),
            'ou_line_water_divergence': ou_line_water_divergence,
            'ou_line_down_low_water_trap': ou_line_down_low_water_trap,
            'ou_flat_water_nudge': ou_flat_water_nudge,
            'over_water_tier': over_water_tier.get('tier'),
            'under_water_tier': under_water_tier.get('tier'),
            'initial_price_format': initial.get('source_water_format') or initial_prices.get('format'),
            'final_price_format': final.get('source_water_format') or final_prices.get('format'),
            'water_comparison': movement,
            'initial_prices': initial_prices,
            'final_prices': final_prices,
        }

    def apply_three_layer_total_goals_adjustment(
        self,
        total_goals: Dict[str, Any],
        *,
        league_code: Optional[str] = None,
        predicted_outcome_label: str,
        strength_diff: Any,
        current_odds: Optional[Dict[str, Any]],
        review_learning: Optional[Dict[str, Any]],
        total_lambda: float,
        over_under: Optional[Dict[str, Any]] = None,
        match_intelligence: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        if not isinstance(total_goals, dict) or not total_goals.get('available'):
            return total_goals, {'applied': False, 'reason': 'unavailable_total_goals'}
        buckets = {
            str(key): float(value or 0.0)
            for key, value in (total_goals.get('buckets') or {}).items()
        }
        context = self.build_three_layer_runtime_context(
            predicted_outcome_label=predicted_outcome_label,
            strength_diff=strength_diff,
            current_odds=current_odds,
            review_learning=review_learning,
        )
        signals: List[str] = []
        if predicted_outcome_label == '平局' and context.get('scenario_name') == 'balanced_draw_guard' and float(total_lambda or 0.0) <= 2.4:
            take = min(0.02, buckets.get('4', 0.0) * 0.18)
            buckets['4'] = max(0.0, buckets.get('4', 0.0) - take)
            buckets['1'] = buckets.get('1', 0.0) + take * 0.7
            buckets['2'] = buckets.get('2', 0.0) + take * 0.3
            signals.append('total-goals-three-layer-draw_market_balance')
        adjusted_payload = dict(total_goals)
        adjusted_payload['buckets'] = {key: float(value) for key, value in buckets.items()}
        adjusted_payload['top_totals'] = total_goals.get('top_totals') or []
        adjusted_payload, review_bias_diag = self.review_bias.apply_review_total_goals_adjustment(
            total_goals=adjusted_payload,
            league_code=league_code,
            review_learning=review_learning,
            over_under=over_under,
            match_intelligence=match_intelligence,
        )
        if isinstance(review_bias_diag, dict) and review_bias_diag.get('applied'):
            buckets = {
                str(key): float(value or 0.0)
                for key, value in (adjusted_payload.get('buckets') or {}).items()
            }
            signals.extend(review_bias_diag.get('signals') or [])
        total = sum(buckets.values())
        if total > 0:
            for key in list(buckets.keys()):
                buckets[key] = buckets[key] / total
        top_totals = sorted(((key, value) for key, value in buckets.items()), key=lambda item: item[1], reverse=True)[:3]
        adjusted = dict(total_goals)
        adjusted['buckets'] = {key: round(float(value), 6) for key, value in buckets.items()}
        adjusted['top_totals'] = [{'total': key, 'prob': round(float(value), 4)} for key, value in top_totals]
        diag = {
            'applied': bool(signals),
            'signals': signals,
            'scenario_name': context.get('scenario_name'),
            'review_bias': review_bias_diag,
        }
        return adjusted, diag
