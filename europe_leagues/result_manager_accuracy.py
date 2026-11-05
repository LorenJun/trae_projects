"""准确率样本合并与统计：档位分桶、样本归并、统一样本构建与大小球报告。"""

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import json
import logging
import math
import os
import re
import sys
from copy import deepcopy
from datetime import datetime
from typing import Any, Dict, List, Optional
from agent_runtime_registry import get_runtime_profile
from collectors.aliasing import load_team_alias_map
from collectors.aliasing import normalize_team_name
from runtime.memory_samples import sync_prediction_memory_samples
from runtime.match_ids import first_valid_external_match_id, normalize_external_match_id
from runtime.paths import get_default_paths
from runtime.rag_store import sync_rag_index
from storage import AccuracyStatsStore, PredictionArchiveStore, TeamsMarkdownStore
from storage.ratings import RatingService
from domain.betting_decision import build_betting_decision
from domain.constants import strength_to_seed_rating
from domain.market_quality import assess_full_real_market
from domain.score_bucket import classify_total_goals_bucket
from domain.totals_settlement import totals_pick, settle_totals
from domain.prediction_evidence import certified_prediction
from domain.note_parsing import (
    parse_predicted_ou,
    parse_predicted_scores,
    parse_predicted_winner,
    parse_prediction_confidence,
    parse_score_to_winner,
)
from domain.team_strength import TeamStrengthService
from domain.writeback import build_prediction_note, normalize_existing_prediction_note, update_teams_md_prediction_notes
from result_manager_common import (
    LEAGUE_NAMES,
    LEAGUE_SHORT_NAMES,
    COMPETITION_ALIASES,
    SNAPSHOT_DIR_ALIASES,
    PREDICTED_WINNER_TEXT,
    logger,
)


class _RMAccuracyMixin:

    @classmethod
    def _build_league_accuracy_profile(
        cls,
        *,
        total_predictions: int,
        win_accuracy: float,
        score_accuracy: float,
        ou_accuracy: float,
        total_ou_predictions: int,
        baseline: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """整体命中率不能推算组件表现；组件实测由 model_validation 独立提供。"""
        return {
            'league_weight_factor': 1.0,
            'confidence_adjustment': 0.0,
            'accuracy_sample_ratio': 0.0,
            'model_accuracy': {},
            'model_accuracy_source': 'unavailable_from_aggregate',
            'top_weight_drivers': [],
            'weight_reason': '整体统计仅作描述；调权须使用同版本冻结赛前证据的逐日验证',
        }

    @staticmethod
    def _line_bucket(line: float) -> str:
        if abs(line - 2.5) < 1e-9:
            return '2.5'
        if abs(line - 2.75) < 1e-9:
            return '2.75'
        if abs(line - 3.0) < 1e-9:
            return '3.0'
        if line >= 3.25:
            return '3.25+'
        return f'{line:g}'

    @staticmethod
    def _within_days(match_date: str, days: int) -> bool:
        if days <= 0:
            return True
        try:
            match_ts = datetime.fromisoformat(str(match_date or '')).timestamp()
        except Exception:
            return True
        cutoff = datetime.now().timestamp() - (days * 86400)
        return match_ts >= cutoff

    @staticmethod
    def _normalize_accuracy_line_source(*candidates: Any) -> str:
        saw_unknown = False
        for candidate in candidates:
            if isinstance(candidate, dict):
                line_source = str(candidate.get('line_source') or '').strip()
                reason = str(candidate.get('reason') or '').strip()
                if line_source and line_source != 'unknown':
                    return line_source
                if reason == 'missing_real_line':
                    return 'missing_real_line'
                if line_source == 'unknown':
                    saw_unknown = True
                continue
            value = str(candidate or '').strip()
            if value and value != 'unknown':
                return value
            if value == 'unknown':
                saw_unknown = True
        return 'unknown' if saw_unknown else ''

    @staticmethod
    def _normalize_outcome_probabilities(value: Any) -> Optional[Dict[str, float]]:
        if not isinstance(value, dict):
            return None
        aliases = {
            'home': ('home_win', 'home', '主胜'),
            'draw': ('draw', '平局', '平'),
            'away': ('away_win', 'away', '客胜'),
        }
        parsed: Dict[str, float] = {}
        for outcome, keys in aliases.items():
            raw = next((value.get(key) for key in keys if value.get(key) is not None), None)
            try:
                number = float(raw)
            except (TypeError, ValueError):
                return None
            if not math.isfinite(number) or number < 0.0:
                return None
            parsed[outcome] = number
        total = sum(parsed.values())
        if total <= 0.0:
            return None
        return {key: number / total for key, number in parsed.items()}

    @staticmethod
    def _closing_market_block(snapshot: Any, *names: str) -> Dict[str, Any]:
        if not isinstance(snapshot, dict):
            return {}
        for name in names:
            block = snapshot.get(name)
            if not isinstance(block, dict):
                continue
            final = block.get('final')
            if isinstance(final, dict) and final:
                return final
        return {}

    @classmethod
    def _extract_closing_prices(cls, snapshot: Any) -> Dict[str, Any]:
        euro = cls._closing_market_block(snapshot, '欧赔', '胜平负赔率')
        asian = cls._closing_market_block(snapshot, '亚值', '亚盘')
        totals = cls._closing_market_block(snapshot, '大小球', '大小', 'over_under')

        def number(payload: Dict[str, Any], *keys: str) -> Optional[float]:
            for key in keys:
                try:
                    value = float(payload.get(key))
                except (TypeError, ValueError):
                    continue
                if math.isfinite(value):
                    return value
            return None

        return {
            'euro': {
                'home': number(euro, 'home', '主'),
                'draw': number(euro, 'draw', '平'),
                'away': number(euro, 'away', '客'),
            },
            'asian': {
                'line': number(asian, 'handicap_value', 'handicap', '盘口值'),
                'home': number(asian, 'home_water', 'home', '主'),
                'away': number(asian, 'away_water', 'away', '客'),
            },
            'totals': {
                'line': number(totals, 'line', '盘口'),
                'over': number(totals, 'over', 'over_water', '大'),
                'under': number(totals, 'under', 'under_water', '小'),
            },
        }

    @staticmethod
    def _asian_component_profit(adjusted_score: float, price: float) -> float:
        if adjusted_score > 1e-9:
            return price - 1.0 if price > 1.2 else price
        if adjusted_score < -1e-9:
            return -1.0
        return 0.0

    @classmethod
    def _asian_flat_profit(cls, margin: float, line: float, side: str, price: float) -> float:
        if not math.isfinite(price) or price <= 0.0:
            raise ValueError('invalid asian price')
        signed_margin = margin if side == 'home' else -margin
        signed_line = line if side == 'home' else -line
        quarter = round(signed_line * 4.0)
        if abs(signed_line * 4.0 - quarter) > 1e-6:
            raise ValueError('unsupported asian line')
        if abs(quarter) % 2 == 1:
            lower = (quarter - 1) / 4.0
            upper = (quarter + 1) / 4.0
            return (
                cls._asian_component_profit(signed_margin + lower, price)
                + cls._asian_component_profit(signed_margin + upper, price)
            ) / 2.0
        return cls._asian_component_profit(signed_margin + signed_line, price)

    @classmethod
    def _totals_flat_profit(cls, goals: int, line: float, side: str, price: float) -> float:
        margin = float(goals) - float(line)
        signed_margin = margin if side == 'over' else -margin
        quarter = round(float(line) * 4.0)
        if abs(float(line) * 4.0 - quarter) > 1e-6:
            raise ValueError('unsupported totals line')
        if abs(quarter) % 2 == 1:
            lower = (quarter - 1) / 4.0
            upper = (quarter + 1) / 4.0
            components = (
                float(goals) - lower if side == 'over' else lower - float(goals),
                float(goals) - upper if side == 'over' else upper - float(goals),
            )
            return sum(cls._asian_component_profit(component, price) for component in components) / 2.0
        return cls._asian_component_profit(signed_margin, price)

    @staticmethod
    def _summarize_flat_roi(profits: List[float]) -> Dict[str, Any]:
        stake = len(profits)
        net = sum(profits)
        return {
            'bet_count': stake,
            'flat_stake': stake,
            'net_profit': round(net, 4),
            'roi': round(net / stake * 100.0, 2) if stake else None,
        }

    @staticmethod
    def _max_drawdown(profits: List[float]) -> float:
        running = 0.0
        peak = 0.0
        max_drawdown = 0.0
        for profit in profits:
            running += float(profit)
            peak = max(peak, running)
            max_drawdown = max(max_drawdown, peak - running)
        return round(max_drawdown, 4)

    @classmethod
    def _summarize_betting_decisions(cls, records: List[Dict[str, Any]]) -> Dict[str, Any]:
        def summarize(items: List[Dict[str, Any]]) -> Dict[str, Any]:
            ordered = sorted(items, key=lambda item: (str(item.get('match_date') or ''), str(item.get('match_id') or '')))
            profits = [
                float(item['profit'])
                for item in ordered
                if isinstance(item.get('profit'), (int, float))
            ]
            return {
                'decision_count': len(items),
                'settled_count': len(profits),
                **cls._summarize_flat_roi(profits),
                'max_drawdown': cls._max_drawdown(profits),
            }

        def grouped(field: str) -> Dict[str, Dict[str, Any]]:
            groups: Dict[str, List[Dict[str, Any]]] = {}
            for record in records:
                groups.setdefault(str(record.get(field) or 'unknown'), []).append(record)
            return {
                key: summarize(items)
                for key, items in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0]))
            }

        return {
            'scope': 'archived_prematch_fields_only',
            'overall': summarize(records),
            'by_action': grouped('action'),
            'by_selection_action': grouped('selection_action'),
            'by_market_route': grouped('market'),
            'by_league': grouped('league'),
            'by_odds_bucket': grouped('odds_bucket'),
            'shadow_replay_count': sum(
                str(item.get('evaluation_mode') or '') == 'shadow_replay' for item in records
            ),
        }

    @staticmethod
    def _decision_odds_bucket(market: str, price: Optional[float]) -> str:
        if not isinstance(price, (int, float)) or not math.isfinite(float(price)):
            return 'missing'
        value = float(price)
        if market == '1x2':
            if value < 1.8:
                return '<1.80'
            if value < 2.2:
                return '1.80-2.19'
            if value < 3.0:
                return '2.20-2.99'
            return '3.00+'
        if value <= 0.90:
            return 'water<=0.90'
        if value <= 1.00:
            return 'water0.91-1.00'
        return 'water>1.00'

    @classmethod
    def _probability_metrics(cls, records: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not records:
            return {
                'sample_count': 0,
                'brier_score': None,
                'log_loss': None,
                'ece': None,
                'reliability_bins': [],
            }
        brier_sum = 0.0
        log_loss_sum = 0.0
        bins: Dict[int, Dict[str, Any]] = {}
        for record in records:
            probs = record['probabilities']
            actual = record['actual']
            brier_sum += sum(
                (float(probability) - (1.0 if outcome == actual else 0.0)) ** 2
                for outcome, probability in probs.items()
            )
            log_loss_sum += -math.log(max(1e-15, min(1.0, float(probs[actual]))))
            predicted = max(probs, key=probs.get)
            confidence = float(probs[predicted])
            bucket_index = min(9, int(confidence * 10.0))
            bucket = bins.setdefault(bucket_index, {'count': 0, 'confidence_sum': 0.0, 'correct': 0})
            bucket['count'] += 1
            bucket['confidence_sum'] += confidence
            bucket['correct'] += int(predicted == actual)
        reliability = []
        ece = 0.0
        for index in range(10):
            bucket = bins.get(index)
            if not bucket:
                continue
            count = int(bucket['count'])
            avg_confidence = float(bucket['confidence_sum']) / count
            accuracy = float(bucket['correct']) / count
            ece += count / len(records) * abs(avg_confidence - accuracy)
            reliability.append({
                'lower': round(index / 10.0, 1),
                'upper': round((index + 1) / 10.0, 1),
                'count': count,
                'avg_confidence': round(avg_confidence, 4),
                'accuracy': round(accuracy, 4),
                'gap': round(accuracy - avg_confidence, 4),
            })
        return {
            'sample_count': len(records),
            'brier_score': round(brier_sum / len(records), 6),
            'log_loss': round(log_loss_sum / len(records), 6),
            'ece': round(ece, 6),
            'reliability_bins': reliability,
        }

    def _merge_accuracy_sample(self, sample: Dict[str, Any], incoming: Dict[str, Any]) -> None:
        incoming_sources = set(incoming.get('source_presence') or [])
        incoming_is_sot = 'teams_sot' in incoming_sources
        current_is_sot = 'teams_sot' in set(sample.get('source_presence') or [])
        for key in (
            'match_id',
            'external_match_id',
            'league',
            'league_name',
            'match_date',
            'match_time',
            'home_team',
            'away_team',
            'storage_mode',
        ):
            if incoming.get(key) and not sample.get(key):
                sample[key] = incoming[key]

        # SoT-backed 赛事的 teams_*.md 是用户看到的正式预测/赛果口径。
        # archive 可能保留更早版本或 replay 过程中的预测，统一准确率与仪表盘应优先采用 SoT 行备注，
        # 仅当 SoT 备注缺预测时才由 _restore_prediction_note_from_archive 回填 archive 内容。
        for key in ('actual_score', 'actual_winner', 'predicted_winner'):
            if key in ('actual_score', 'actual_winner') and incoming_is_sot:
                # 无比分也是真实状态，不能继承旁路归档中已结算的方向。
                sample[key] = incoming.get(key)
                continue
            if key in ('actual_score', 'actual_winner') and current_is_sot:
                continue
            if incoming.get(key) and (incoming_is_sot or not sample.get(key)):
                sample[key] = incoming[key]

        # 双选(弱队不败)并集方向：与 predicted_winner 同源同权（SoT 优先），供计分按
        # DOUBLE_CHANCE 双选口径命中。仅触发场备注含 `双选:` token，其余为空列表。
        if incoming.get('double_chance_winners') and (incoming_is_sot or not sample.get('double_chance_winners')):
            sample['double_chance_winners'] = list(incoming.get('double_chance_winners') or [])

        # 德甲大球 EV 影子标记（只读）：与 predicted_winner 同源同权（SoT 优先）。仅点亮场
        # 备注含 `大球EV:` token → 解析为 dict；其余场为 None，供日报追踪后验命中/ROI，不计分。
        if incoming.get('ou_ev_signal') and (incoming_is_sot or not sample.get('ou_ev_signal')):
            sample['ou_ev_signal'] = incoming.get('ou_ev_signal')

        if incoming.get('predicted_scores'):
            if incoming_is_sot:
                sample['predicted_scores'] = [
                    score for score in (incoming.get('predicted_scores') or []) if score
                ]
            elif current_is_sot and sample.get('predicted_scores'):
                pass
            else:
                existing_scores = list(sample.get('predicted_scores') or [])
                for score in incoming.get('predicted_scores') or []:
                    if score and score not in existing_scores:
                        existing_scores.append(score)
                sample['predicted_scores'] = existing_scores

        # top_scores（含概率的模型原始候选比分，最多 3 个）：仅当当前样本尚无该字段时回填。
        # SoT 行备注不含概率，故此字段主要来自 archive，用于仪表盘展示"三个比分"。
        if incoming.get('top_scores') and not sample.get('top_scores'):
            sample['top_scores'] = list(incoming.get('top_scores') or [])

        if incoming.get('score_bucket') and not sample.get('score_bucket'):
            sample['score_bucket'] = deepcopy(incoming.get('score_bucket'))

        # 让球盘线（主队视角有符号）：仅来自 archive 快照，SoT 行不含。当前样本缺失时回填。
        if incoming.get('asian_line') is not None and sample.get('asian_line') is None:
            sample['asian_line'] = incoming.get('asian_line')

        # 概率、盘口和审计字段只存在于 archive，SoT 行备注不得覆盖这些结构化证据。
        for key in (
            'final_probabilities',
            'market_snapshot',
            'closing_prices',
            'market_quality_gate',
            'model_version',
            'policy_hash',
            'as_of_time',
            'prematch_prediction',
            'prediction_evidence_status',
            'over_under',
            'ou_neutral',
        ):
            if incoming.get(key) not in (None, '', [], {}) and sample.get(key) in (None, '', [], {}):
                sample[key] = deepcopy(incoming.get(key))

        incoming_ou = self._normalize_predicted_ou_value(incoming.get('predicted_ou'))
        current_ou = self._normalize_predicted_ou_value(sample.get('predicted_ou'))
        if incoming_ou and (
            incoming_is_sot
            or not current_ou
            or (not current_is_sot and str(sample.get('line_source') or 'unknown') == 'unknown')
        ):
            sample['predicted_ou'] = incoming_ou

        for key in ('market_grade', 'recommended_market', 'market_note'):
            if incoming.get(key) and (incoming_is_sot or not sample.get(key)):
                sample[key] = str(incoming.get(key) or '').strip()
        if incoming.get('recommended_secondary_markets') and (incoming_is_sot or not sample.get('recommended_secondary_markets')):
            sample['recommended_secondary_markets'] = [
                str(item).strip() for item in (incoming.get('recommended_secondary_markets') or []) if str(item).strip()
            ]
        for key in ('market_caution', 'market_avoid'):
            if key in incoming and (incoming_is_sot or key not in sample):
                sample[key] = bool(incoming.get(key))
        for key in ('selection_policy', 'betting_decision'):
            if isinstance(incoming.get(key), dict) and incoming.get(key) and (
                not isinstance(sample.get(key), dict) or not sample.get(key)
            ):
                sample[key] = deepcopy(incoming[key])

        incoming_line_source = self._normalize_accuracy_line_source(incoming.get('line_source'))
        if incoming_line_source and incoming_line_source != 'unknown':
            sample['line_source'] = incoming_line_source
        elif not sample.get('line_source'):
            sample['line_source'] = 'unknown'

        sources = set(sample.get('source_presence') or [])
        sources.update(incoming.get('source_presence') or [])
        sample['source_presence'] = sorted(source for source in sources if source)

    def _archive_lookup(self, archive: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        lookup: Dict[str, Dict[str, Any]] = {}
        for archive_key, entry in archive.items():
            if not isinstance(entry, dict):
                continue
            candidates = {
                str(archive_key or '').strip(),
                str(entry.get('match_id') or '').strip(),
                str(entry.get('external_match_id') or '').strip(),
                str(entry.get('internal_match_id') or '').strip(),
                str(entry.get('teams_match_id') or '').strip(),
            }
            full_prediction = entry.get('full_prediction')
            if isinstance(full_prediction, dict):
                candidates.add(str(full_prediction.get('match_id') or '').strip())
                candidates.add(str(full_prediction.get('internal_match_id') or '').strip())
                candidates.add(str(full_prediction.get('teams_match_id') or '').strip())
            for candidate in candidates:
                if candidate:
                    lookup[candidate] = entry
        return lookup

    def _sample_from_archive_entry(self, archive_key: str, entry: Dict[str, Any]) -> Dict[str, Any]:
        full_prediction = entry.get('full_prediction') if isinstance(entry.get('full_prediction'), dict) else {}
        market_snapshot = (
            entry.get('market_snapshot') if isinstance(entry.get('market_snapshot'), dict) and entry.get('market_snapshot')
            else full_prediction.get('market_snapshot') if isinstance(full_prediction.get('market_snapshot'), dict) else {}
        )
        final_probabilities = (
            entry.get('final_probabilities') if isinstance(entry.get('final_probabilities'), dict) and entry.get('final_probabilities')
            else full_prediction.get('final_probabilities') if isinstance(full_prediction.get('final_probabilities'), dict) else {}
        )
        over_under = entry.get('over_under') if isinstance(entry.get('over_under'), dict) else {}
        fp_over_under = full_prediction.get('over_under') if isinstance(full_prediction.get('over_under'), dict) else {}
        predicted_ou = (
            self._normalize_predicted_ou_value(entry.get('predicted_ou'))
            or self._normalize_predicted_ou_value(full_prediction.get('predicted_ou'))
        )
        ou_neutral = bool(
            over_under.get('stakes_neutral') or over_under.get('ou_neutral')
            or fp_over_under.get('stakes_neutral') or fp_over_under.get('ou_neutral')
        )
        if ou_neutral:
            predicted_ou = None
        elif not predicted_ou:
            derived_line = over_under.get('line')
            if derived_line in (None, ''):
                derived_line = fp_over_under.get('line')
            try:
                if derived_line is not None and derived_line != '':
                    predicted_ou = {
                        'side': '大' if float(over_under.get('over', fp_over_under.get('over', 0)) or 0) > float(over_under.get('under', fp_over_under.get('under', 0)) or 0) else '小',
                        'line': float(derived_line),
                    }
            except Exception:
                predicted_ou = None

        predicted_winner = (
            self._winner_key_from_text(str(entry.get('predicted_winner') or ''))
            or self._winner_key_from_text(str(full_prediction.get('predicted_winner') or ''))
            or self._winner_key_from_text(str(entry.get('prediction') or full_prediction.get('prediction') or ''))
        )
        selection_policy = (
            entry.get('selection_policy') if isinstance(entry.get('selection_policy'), dict) and entry.get('selection_policy')
            else full_prediction.get('selection_policy') if isinstance(full_prediction.get('selection_policy'), dict) else {}
        )
        betting_decision = (
            entry.get('betting_decision') if isinstance(entry.get('betting_decision'), dict) and entry.get('betting_decision')
            else full_prediction.get('betting_decision') if isinstance(full_prediction.get('betting_decision'), dict) else {}
        )
        if not betting_decision:
            replay_payload = dict(full_prediction)
            replay_payload.update({
                'league_code': str(entry.get('league') or full_prediction.get('league_code') or '').strip(),
                'prediction': entry.get('prediction') or full_prediction.get('prediction'),
                'final_probabilities': final_probabilities,
                'market_snapshot': market_snapshot,
                'selection_policy': selection_policy,
                'market_grade': entry.get('market_grade') or full_prediction.get('market_grade'),
                'recommended_market': entry.get('recommended_market') or full_prediction.get('recommended_market'),
                'recommended_secondary_markets': entry.get('recommended_secondary_markets') or full_prediction.get('recommended_secondary_markets'),
                'market_caution': bool(entry.get('market_caution') or full_prediction.get('market_caution')),
                'market_avoid': bool(entry.get('market_avoid') or full_prediction.get('market_avoid')),
            })
            betting_decision = build_betting_decision(
                replay_payload,
                base_dir=str(getattr(self, 'base_dir', '') or '') or None,
                evaluation_mode='shadow_replay',
            )

        return {
            'match_id': str(
                entry.get('match_id')
                or entry.get('external_match_id')
                or entry.get('teams_match_id')
                or entry.get('internal_match_id')
                or archive_key
            ).strip(),
            'external_match_id': str(
                entry.get('external_match_id')
                or full_prediction.get('external_match_id')
                or ''
            ).strip(),
            'league': str(entry.get('league') or full_prediction.get('league_code') or '').strip(),
            'league_name': str(entry.get('league_name') or full_prediction.get('league_name') or '').strip(),
            'match_date': str(entry.get('match_date') or full_prediction.get('match_date') or '').strip(),
            'match_time': str(entry.get('match_time') or full_prediction.get('match_time') or '').strip(),
            'home_team': str(entry.get('home_team') or full_prediction.get('home_team') or '').strip(),
            'away_team': str(entry.get('away_team') or full_prediction.get('away_team') or '').strip(),
            'actual_score': str(entry.get('actual_score') or full_prediction.get('actual_score') or '').strip(),
            'actual_winner': str(entry.get('actual_winner') or full_prediction.get('actual_winner') or '').strip(),
            'predicted_winner': predicted_winner,
            'predicted_scores': list(entry.get('predicted_scores') or []),
            'top_scores': list(entry.get('top_scores') or full_prediction.get('top_scores') or []),
            'score_bucket': (
                entry.get('score_bucket')
                if isinstance(entry.get('score_bucket'), dict)
                else full_prediction.get('score_bucket')
                if isinstance(full_prediction.get('score_bucket'), dict)
                else {}
            ),
            'final_probabilities': final_probabilities,
            'selection_policy': selection_policy,
            'betting_decision': betting_decision,
            'market_snapshot': market_snapshot,
            'closing_prices': self._extract_closing_prices(market_snapshot),
            'market_quality_gate': (
                entry.get('market_quality_gate') if isinstance(entry.get('market_quality_gate'), dict)
                else full_prediction.get('market_quality_gate') if isinstance(full_prediction.get('market_quality_gate'), dict)
                else assess_full_real_market(market_snapshot)
            ),
            'model_version': str(entry.get('model_version') or full_prediction.get('model_version') or '').strip(),
            'policy_hash': str(entry.get('policy_hash') or full_prediction.get('policy_hash') or '').strip(),
            'as_of_time': str(entry.get('as_of_time') or full_prediction.get('as_of_time') or '').strip(),
            'predicted_ou': predicted_ou,
            'over_under': deepcopy(over_under or fp_over_under),
            'ou_neutral': ou_neutral,
            'ou_ev_signal': (
                entry.get('ou_ev_signal') if isinstance(entry.get('ou_ev_signal'), dict) and entry.get('ou_ev_signal')
                else full_prediction.get('ou_ev_signal') if isinstance(full_prediction.get('ou_ev_signal'), dict) and full_prediction.get('ou_ev_signal')
                else None
            ),
            'asian_line': self._extract_asian_line(entry, full_prediction),
            'market_review_snapshot': (
                entry.get('market_review_snapshot') if isinstance(entry.get('market_review_snapshot'), dict) and entry.get('market_review_snapshot')
                else full_prediction.get('market_review_snapshot') if isinstance(full_prediction.get('market_review_snapshot'), dict) and full_prediction.get('market_review_snapshot')
                else None
            ),
            'market_grade': str(entry.get('market_grade') or full_prediction.get('market_grade') or '').strip(),
            'recommended_market': str(entry.get('recommended_market') or full_prediction.get('recommended_market') or '').strip(),
            'recommended_secondary_markets': list(entry.get('recommended_secondary_markets') or full_prediction.get('recommended_secondary_markets') or []),
            'market_caution': bool(entry.get('market_caution') or full_prediction.get('market_caution')),
            'market_avoid': bool(entry.get('market_avoid') or full_prediction.get('market_avoid')),
            'market_note': str(entry.get('market_note') or full_prediction.get('market_note') or '').strip(),
            'storage_mode': str(
                entry.get('storage_mode')
                or full_prediction.get('storage_mode')
                or ('league_sot' if entry.get('teams_match_id') else 'runtime_only')
            ).strip(),
            'line_source': self._normalize_accuracy_line_source(
                entry.get('line_source'),
                full_prediction.get('line_source'),
                over_under,
                fp_over_under,
                over_under.get('line_source'),
                fp_over_under.get('line_source'),
            ) or 'unknown',
            'source_presence': ['archive'],
            'prematch_prediction': deepcopy(entry.get('prematch_prediction') or {}),
            'prediction_evidence_status': entry.get('prediction_evidence_status') or 'unverified_legacy',
        }

    def _build_unified_prediction_samples(self, days: int = 30) -> Dict[str, Dict[str, Any]]:
        cache = getattr(self, "_report_sample_cache", None)
        if cache is not None and days in cache:
            return cache[days]
        samples: Dict[str, Dict[str, Any]] = {}
        archive = self._load_prediction_archive()
        archive_lookup = self._archive_lookup(archive)

        for archive_key, entry in archive.items():
            if not isinstance(entry, dict):
                continue
            sample = self._sample_from_archive_entry(archive_key, entry)
            if not sample.get('match_date') or not self._within_days(str(sample.get('match_date') or ''), days):
                continue
            match_id = str(sample.get('match_id') or '').strip()
            if not match_id:
                continue
            current = samples.setdefault(match_id, {'source_presence': []})
            self._merge_accuracy_sample(current, sample)

        for row in self._iter_teams_rows():
            if not self._within_days(str(row.get('match_date') or ''), days):
                continue
            archived = (
                archive_lookup.get(str(row.get('external_match_id') or '').strip())
                or archive_lookup.get(str(row.get('match_id') or '').strip())
            )
            restored_note = self._restore_prediction_note_from_archive(str(row.get('note') or ''), archived)
            row_sample = {
                'match_id': str(row.get('match_id') or '').strip(),
                'external_match_id': str(row.get('external_match_id') or '').strip(),
                'league': row.get('league'),
                'league_name': row.get('league_name'),
                'match_date': row.get('match_date'),
                'match_time': row.get('match_time'),
                'home_team': row.get('home_team'),
                'away_team': row.get('away_team'),
                'actual_score': re.sub(r'\s+', '', str(row.get('score_text') or '').strip()),
                'actual_winner': self._parse_score_to_winner(str(row.get('score_text') or '')),
                'predicted_winner': self._parse_predicted_winner(restored_note),
                'double_chance_winners': self._parse_double_chance_winners(restored_note),
                'predicted_scores': self._parse_predicted_scores(restored_note),
                'predicted_ou': self._parse_predicted_ou(restored_note),
                'ou_ev_signal': self._parse_ou_ev_signal(restored_note),
                'storage_mode': 'league_sot',
                'line_source': 'unknown',
                'source_presence': ['teams_sot'],
            }
            if archived:
                self._merge_accuracy_sample(
                    row_sample,
                    self._sample_from_archive_entry(str(row.get('match_id') or '').strip(), archived),
                )
            match_id = str(row_sample.get('match_id') or '').strip()
            if not match_id:
                continue
            current = samples.setdefault(match_id, {'source_presence': []})
            self._merge_accuracy_sample(current, row_sample)

        for memory_sample in self._iter_memory_prediction_entries() or []:
            if not self._within_days(str(memory_sample.get('match_date') or ''), days):
                continue
            match_id = str(memory_sample.get('match_id') or '').strip()
            if not match_id:
                continue
            current = samples.setdefault(match_id, {'source_presence': []})
            self._merge_accuracy_sample(current, memory_sample)

        result = self._deduplicate_accuracy_samples(samples)
        if cache is not None:
            cache[days] = result
        return result

    def _deduplicate_accuracy_samples(self, samples):
        """按联赛、日期和明确别名合并；冲突显式留证，不拼接不同版本比分候选。"""
        canonical = {}
        external_keys = {}
        output = {}
        self.accuracy_identity_audit = []
        for match_id, sample in samples.items():
            league = str(sample.get('league') or '')
            home = normalize_team_name(league, sample.get('home_team'), self.team_alias_map)
            away = normalize_team_name(league, sample.get('away_team'), self.team_alias_map)
            key = (league, sample.get('match_date'), home, away)
            external = normalize_external_match_id(sample.get('external_match_id'))
            external_key = (league, sample.get('match_date'), external)
            if external:
                key = external_keys.setdefault(external_key, key)
            if not all(key):
                output[match_id] = sample
                continue
            if key not in canonical:
                canonical[key] = match_id
                output[match_id] = sample
                continue
            current = output[canonical[key]]
            conflicts = {
                field: [current[field], sample[field]]
                for field in ('actual_score', 'actual_winner', 'external_match_id',
                              'predicted_winner', 'predicted_scores')
                if current.get(field) and sample.get(field) and current[field] != sample[field]
                and not (
                    field in ('actual_score', 'actual_winner')
                    and (
                        not self._parse_completed_score(str(current.get('actual_score') or ''))
                        or not self._parse_completed_score(str(sample.get('actual_score') or ''))
                    )
                )
            }
            if conflicts:
                audit = {'canonical_match': list(key), 'match_ids': [canonical[key], match_id],
                         'conflicts': conflicts}
                self.accuracy_identity_audit.append(audit)
                current.setdefault('identity_conflicts', []).append(audit)
            if any(field in conflicts for field in ('actual_score', 'actual_winner', 'external_match_id')):
                # 不能确定是同场时不自动合并，也不将有冲突的样本送入学习。
                sample.setdefault('identity_conflicts', []).append(audit)
                output[match_id] = sample
                continue
            incoming = deepcopy(sample)
            if current.get('predicted_scores'):
                incoming.pop('predicted_scores', None)
            self._merge_accuracy_sample(current, incoming)
            current.setdefault('merged_match_ids', [canonical[key]]).append(match_id)
        return output

    @staticmethod
    def _summarize_ou_records(records: List[Dict[str, Any]], push_count: int = 0) -> Dict[str, Any]:
        settled = [record for record in records if record.get('settlement') != 'push']
        hit_count = sum(1 for record in settled if record.get('hit'))
        sample_count = len(settled)
        return {
            'sample_count': sample_count,
            'hit_count': hit_count,
            'hit_rate': round(hit_count / sample_count * 100, 2) if sample_count > 0 else 0.0,
            'push_count': sum(record.get('settlement') == 'push' for record in records),
            'half_win_count': sum(record.get('settlement') == 'half_win' for record in records),
            'half_loss_count': sum(record.get('settlement') == 'half_loss' for record in records),
            'settlement_rule': 'asian_split_positive_return_excluding_push',
        }

    @staticmethod
    def _extract_asian_line(entry: Dict[str, Any], full_prediction: Dict[str, Any]) -> Optional[float]:
        """从归档条目提取让球盘线（主队视角有符号：负=主让，正=主受让）。

        取值优先级对齐一次性诊断口径：亚值.final.handicap_value → handicap →
        亚值.consensus.final_handicap → 顶层 asian_line。缺失返回 None。
        """
        def _to_float(value: Any) -> Optional[float]:
            try:
                return float(value)
            except (TypeError, ValueError):
                return None

        for source in (entry, full_prediction):
            if not isinstance(source, dict):
                continue
            market = source.get('market_snapshot') if isinstance(source.get('market_snapshot'), dict) else {}
            asia = market.get('亚值') if isinstance(market.get('亚值'), dict) else {}
            final = asia.get('final') if isinstance(asia.get('final'), dict) else {}
            for key in ('handicap_value', 'handicap'):
                parsed = _to_float(final.get(key))
                if parsed is not None:
                    return parsed
            consensus = asia.get('consensus') if isinstance(asia.get('consensus'), dict) else {}
            parsed = _to_float(consensus.get('final_handicap'))
            if parsed is not None:
                return parsed
        for source in (entry, full_prediction):
            if isinstance(source, dict):
                parsed = _to_float(source.get('asian_line'))
                if parsed is not None:
                    return parsed
        return None

    @staticmethod
    def _cover_side_from_margin(margin: int, handicap: float) -> Optional[str]:
        """主队视角让球盘结算：adj = 净胜球 + 让球线；>0 主 cover，<0 客 cover，==0 走盘。"""
        adj = margin + handicap
        if abs(adj) < 1e-9:
            return None
        return 'home' if adj > 0 else 'away'

    @classmethod
    def _predicted_cover_from_winner(cls, predicted_winner: str, handicap: float) -> Optional[str]:
        """方向口径：1X2 方向 + 让球线 → 预测 cover 方向。

        主胜→押主 cover；客胜→押客 cover；平局在主让盘(<0)实为客 cover、受让盘(>0)为主
        cover、平手盘(==0)预测走盘(None)。
        """
        key = cls._winner_key_from_text(predicted_winner) if hasattr(cls, '_winner_key_from_text') else predicted_winner
        if key == 'home':
            return 'home'
        if key == 'away':
            return 'away'
        if key == 'draw':
            if handicap < 0:
                return 'away'
            if handicap > 0:
                return 'home'
            return None
        return None

    def calculate_asian_handicap_report(self, days: int = 30, league: Optional[str] = None) -> Dict[str, Any]:
        """让球盘（亚盘）cover 命中率常驻统计。

        系统只产出 1X2 方向，无独立让球盘 pick，故用模型已有输出映射成 cover 方向再与
        真实 cover 结算，给两种客观口径：
          - direction：predicted_winner + 让球线 → cover 方向（代表模型让球盘能力）
          - score：模型 top1 预测比分净胜球 + 让球线 → cover 方向（更严格）
        走盘（push）不计入命中率分母；home_cover_rate 为「无脑押主」基准。
        """
        samples = self._build_unified_prediction_samples(days=days)
        records: List[Dict[str, Any]] = []

        for sample in samples.values():
            if league and str(sample.get('league') or '') != league:
                continue
            handicap = sample.get('asian_line')
            try:
                handicap = float(handicap)
            except (TypeError, ValueError):
                continue
            score_pair = self._parse_completed_score(str(sample.get('actual_score') or ''))
            predicted_winner = sample.get('predicted_winner')
            if not score_pair or predicted_winner not in PREDICTED_WINNER_TEXT:
                continue
            home_score, away_score = score_pair
            actual_cover = self._cover_side_from_margin(home_score - away_score, handicap)
            if actual_cover is None:
                records.append({'push': True, 'league': str(sample.get('league') or '').strip()})
                continue

            pred_dir = self._predicted_cover_from_winner(predicted_winner, handicap)
            top_score_pair = self._top1_predicted_score_pair(sample.get('top_scores'), sample.get('predicted_scores'))
            pred_score_cover = (
                self._cover_side_from_margin(top_score_pair[0] - top_score_pair[1], handicap)
                if top_score_pair else None
            )
            records.append({
                'push': False,
                'match_id': str(sample.get('match_id') or '').strip(),
                'league': str(sample.get('league') or '').strip(),
                'home_team': str(sample.get('home_team') or '').strip(),
                'away_team': str(sample.get('away_team') or '').strip(),
                'actual_score': str(sample.get('actual_score') or '').strip(),
                'handicap': handicap,
                'line_bucket': self._line_bucket(abs(handicap)),
                'actual_cover': actual_cover,
                'predicted_cover_direction': pred_dir,
                'predicted_cover_score': pred_score_cover,
                'hit_direction': pred_dir is not None and pred_dir == actual_cover,
                'hit_score': pred_score_cover is not None and pred_score_cover == actual_cover,
                'has_score_pick': pred_score_cover is not None,
                'home_cover': actual_cover == 'home',
            })

        def _summarize(items: List[Dict[str, Any]]) -> Dict[str, Any]:
            settled = [r for r in items if not r.get('push')]
            push = sum(1 for r in items if r.get('push'))
            n = len(settled)
            n_score = sum(1 for r in settled if r.get('has_score_pick'))
            hit_dir = sum(1 for r in settled if r.get('hit_direction'))
            hit_score = sum(1 for r in settled if r.get('hit_score'))
            home_cover = sum(1 for r in settled if r.get('home_cover'))
            return {
                'settleable_count': n,
                'push_count': push,
                'direction_hit': hit_dir,
                'direction_hit_rate': round(hit_dir / n * 100, 2) if n else 0.0,
                'score_pick_count': n_score,
                'score_hit': hit_score,
                'score_hit_rate': round(hit_score / n_score * 100, 2) if n_score else 0.0,
                'home_cover_baseline_rate': round(home_cover / n * 100, 2) if n else 0.0,
            }

        by_league: Dict[str, Dict[str, Any]] = {}
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for record in records:
            grouped.setdefault(str(record.get('league') or 'unknown'), []).append(record)
        for key, items in sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            summary = _summarize(items)
            summary['matches'] = [
                {
                    'match_id': item['match_id'],
                    'teams': f"{item['home_team']} vs {item['away_team']}",
                    'score': item['actual_score'],
                    'handicap': item['handicap'],
                    'actual_cover': item['actual_cover'],
                    'predicted_cover_direction': item['predicted_cover_direction'],
                    'hit_direction': item['hit_direction'],
                }
                for item in items if not item.get('push')
            ][:10]
            by_league[key] = summary

        return {
            'scope': 'unified_prediction_sources',
            'league': league,
            'days': days,
            'overall': _summarize(records),
            'by_league': by_league,
            'by_line_bucket': {
                key: _summarize(items)
                for key, items in sorted(
                    ({k: [r for r in records if not r.get('push') and r.get('line_bucket') == k]
                      for k in {r.get('line_bucket') for r in records if not r.get('push')}}).items(),
                    key=lambda kv: (-len(kv[1]), str(kv[0])),
                )
            },
        }

    @staticmethod
    def _top1_predicted_score_pair(top_scores: Any, predicted_scores: Any):
        """从 top_scores / predicted_scores 取 top1 预测比分，返回 (home, away) 或 None。"""
        for arr in (top_scores, predicted_scores):
            if not isinstance(arr, list) or not arr:
                continue
            item = arr[0]
            raw = None
            if isinstance(item, (list, tuple)) and item:
                raw = item[0]
            elif isinstance(item, dict):
                raw = item.get('score')
            elif isinstance(item, str):
                raw = item
            match = re.match(r'^\s*(\d+)\s*[-:：]\s*(\d+)\s*$', str(raw or ''))
            if match:
                return int(match.group(1)), int(match.group(2))
        return None

    def _derive_predicted_ou_for_accuracy(self, sample: Dict[str, Any]) -> tuple[Optional[Dict[str, object]], str]:
        if sample.get('prematch_prediction'):
            version, status = certified_prediction(sample)
            if version is None:
                return None, status
            ou = version.get('over_under') or {}
            pick = totals_pick(ou)
            return pick, 'frozen_prematch' if pick else 'neutral_or_missing_frozen_ou'
        if sample.get('ou_neutral'):
            return None, 'neutral'
        ou = sample.get('over_under') or {}
        if ou and totals_pick(ou) is None:
            return None, 'neutral_or_invalid_ou'
        pick = totals_pick(sample.get('predicted_ou'))
        return pick, 'unverified_stored_prediction' if pick else 'missing_predicted_ou'

    def calculate_over_under_report(self, days: int = 30, league: Optional[str] = None) -> Dict[str, Any]:
        samples = self._build_unified_prediction_samples(days=days)
        records: List[Dict[str, Any]] = []
        skipped_reasons: Dict[str, int] = {}
        push_count = 0
        for sample in samples.values():
            if league and str(sample.get('league') or '') != league:
                continue
            predicted_ou, ou_source = self._derive_predicted_ou_for_accuracy(sample)
            score_pair = self._parse_completed_score(str(sample.get('actual_score') or ''))
            if not score_pair:
                continue
            if not predicted_ou:
                skipped_reasons[ou_source] = skipped_reasons.get(ou_source, 0) + 1
                continue
            home_score, away_score = score_pair
            total_goals = home_score + away_score
            line = float(predicted_ou['line'])
            settlement = settle_totals(total_goals, line, str(predicted_ou['side']))
            if settlement['label'] == 'push':
                push_count += 1
            actual_side = '走盘' if settlement['label'] == 'push' else '大' if total_goals > line else '小'
            source_presence = '+'.join(sorted(sample.get('source_presence') or [])) or 'unknown'
            records.append({
                'match_id': str(sample.get('match_id') or '').strip(),
                'league': str(sample.get('league') or '').strip(),
                'home_team': str(sample.get('home_team') or '').strip(),
                'away_team': str(sample.get('away_team') or '').strip(),
                'actual_score': str(sample.get('actual_score') or '').strip(),
                'predicted_side': str(predicted_ou['side']),
                'actual_side': actual_side,
                'line': line,
                'line_bucket': self._line_bucket(line),
                'line_source': ou_source,
                'storage_mode': str(sample.get('storage_mode') or 'unknown').strip() or 'unknown',
                'source_presence': source_presence,
                'settlement': settlement['label'],
                'settlement_units': settlement['units'],
                'hit': settlement['units'] > 0,
            })

        def group_by(field: str) -> Dict[str, Dict[str, Any]]:
            grouped: Dict[str, List[Dict[str, Any]]] = {}
            for record in records:
                key = str(record.get(field) or 'unknown')
                grouped.setdefault(key, []).append(record)
            return {
                key: {
                    **self._summarize_ou_records(items),
                    'matches': [
                        {
                            'match_id': item['match_id'],
                            'teams': f"{item['home_team']} vs {item['away_team']}",
                            'score': item['actual_score'],
                            'predicted_side': item['predicted_side'],
                            'actual_side': item['actual_side'],
                            'line': item['line'],
                            'settlement': item['settlement'],
                        }
                        for item in items[:10]
                    ],
                }
                for key, items in sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0]))
            }

        return {
            'scope': 'unified_prediction_sources',
            'league': league,
            'days': days,
            'overall': self._summarize_ou_records(records, push_count=push_count),
            'by_storage_mode': group_by('storage_mode'),
            'by_line_source': group_by('line_source'),
            'by_line_bucket': group_by('line_bucket'),
            'by_league': group_by('league'),
            'by_source_presence': group_by('source_presence'),
            'skipped_reasons': skipped_reasons,
            'samples_preview': records[:20],
        }

    def calculate_accuracy(
        self,
        league: Optional[str] = None,
        days: int = 30,
        ou_report: Optional[Dict[str, Any]] = None,
        baseline: Optional[Dict[str, Any]] = None,
    ) -> Dict:
        """计算预测胜负准确率。"""
        total = 0
        correct = 0
        total_score = 0
        correct_score = 0
        total_score_bucket = 0
        correct_score_bucket = 0
        total_ou = 0
        correct_ou = 0
        eligible_completed = 0
        covered_predictions = 0
        probability_records: List[Dict[str, Any]] = []
        roi_1x2: List[float] = []
        roi_asian: List[float] = []
        roi_totals: List[float] = []
        betting_decision_records: List[Dict[str, Any]] = []
        samples = self._build_unified_prediction_samples(days=days)

        for sample in samples.values():
            if league and str(sample.get('league') or '') != league:
                continue

            predicted_winner = sample.get('predicted_winner')
            actual_winner = sample.get('actual_winner')
            score_pair = self._parse_completed_score(str(sample.get('actual_score') or ''))
            if actual_winner not in PREDICTED_WINNER_TEXT or not score_pair:
                continue
            market_gate = sample.get('market_quality_gate')
            if not isinstance(market_gate, dict):
                market_gate = assess_full_real_market(sample.get('market_snapshot'))
            if bool(market_gate.get('passed')):
                eligible_completed += 1
                if predicted_winner in PREDICTED_WINNER_TEXT:
                    covered_predictions += 1
            if predicted_winner not in PREDICTED_WINNER_TEXT:
                continue

            total += 1
            # DOUBLE_CHANCE(爆冷≥90) 双选场：命中口径为「实际结果 ∈ 双选并集{平局, 弱队胜}」，
            # 而非单一 predicted_winner——离线 A/B 表明这批高爆冷场单押净收益为 0，收益全部
            # 来自双选并集。非双选场（double_chance_winners 为空）仍按单选方向计分，零回归。
            dc_winners = sample.get('double_chance_winners') or []
            if dc_winners:
                if actual_winner in set(dc_winners):
                    correct += 1
            elif predicted_winner == actual_winner:
                correct += 1

            probabilities = self._normalize_outcome_probabilities(sample.get('final_probabilities'))
            if probabilities:
                probability_records.append({'probabilities': probabilities, 'actual': actual_winner})

            closing = sample.get('closing_prices') if isinstance(sample.get('closing_prices'), dict) else {}
            euro = closing.get('euro') if isinstance(closing.get('euro'), dict) else {}
            try:
                euro_price = float(euro.get(predicted_winner))
            except (TypeError, ValueError):
                euro_price = 0.0
            if euro_price > 1.01:
                roi_1x2.append(euro_price - 1.0 if predicted_winner == actual_winner else -1.0)

            home_score, away_score = score_pair
            asian = closing.get('asian') if isinstance(closing.get('asian'), dict) else {}
            try:
                asian_line = float(asian.get('line'))
            except (TypeError, ValueError):
                asian_line = None
            if asian_line is not None:
                cover_side = self._predicted_cover_from_winner(predicted_winner, asian_line)
                try:
                    asian_price = float(asian.get(cover_side)) if cover_side else 0.0
                    if asian_price > 0.0:
                        roi_asian.append(
                            self._asian_flat_profit(home_score - away_score, asian_line, cover_side, asian_price)
                        )
                except (TypeError, ValueError):
                    pass

            predicted_ou, _ = self._derive_predicted_ou_for_accuracy(sample)
            totals = closing.get('totals') if isinstance(closing.get('totals'), dict) else {}
            if sample.get('prematch_prediction'):
                frozen, _ = certified_prediction(sample)
                totals = self._extract_closing_prices((frozen or {}).get('market_snapshot'))['totals']
            if predicted_ou:
                side = 'over' if predicted_ou.get('side') == '大' else 'under'
                try:
                    totals_line = float(totals.get('line'))
                    totals_price = float(totals.get(side))
                    if totals_price > 0.0 and abs(totals_line - float(predicted_ou.get('line'))) < 1e-9:
                        roi_totals.append(
                            self._totals_flat_profit(home_score + away_score, totals_line, side, totals_price)
                        )
                except (TypeError, ValueError):
                    pass

            decision = sample.get('betting_decision') if isinstance(sample.get('betting_decision'), dict) else {}
            if decision:
                market = str(decision.get('recommended_market') or '1x2')
                action = str(decision.get('action') or 'unknown')
                decision_price: Optional[float] = None
                decision_profit: Optional[float] = None
                if action in {'bet', 'shadow'} and market == '1x2' and euro_price > 1.01:
                    decision_price = euro_price
                    decision_profit = euro_price - 1.0 if predicted_winner == actual_winner else -1.0
                elif action in {'bet', 'shadow'} and market == 'ah' and asian_line is not None:
                    decision_cover = self._predicted_cover_from_winner(predicted_winner, asian_line)
                    try:
                        decision_price = float(asian.get(decision_cover)) if decision_cover else None
                        if decision_price is not None and decision_price > 0.0:
                            decision_profit = self._asian_flat_profit(
                                home_score - away_score,
                                asian_line,
                                decision_cover,
                                decision_price,
                            )
                    except (TypeError, ValueError):
                        decision_price = None
                        decision_profit = None
                elif action in {'bet', 'shadow'} and market == 'over_under' and predicted_ou:
                    decision_side = 'over' if predicted_ou.get('side') == '大' else 'under'
                    try:
                        decision_line = float(totals.get('line'))
                        decision_price = float(totals.get(decision_side))
                        if (
                            decision_price > 0.0
                            and abs(decision_line - float(predicted_ou.get('line'))) < 1e-9
                        ):
                            decision_profit = self._totals_flat_profit(
                                home_score + away_score,
                                decision_line,
                                decision_side,
                                decision_price,
                            )
                    except (TypeError, ValueError):
                        decision_price = None
                        decision_profit = None
                betting_decision_records.append({
                    'match_id': str(sample.get('match_id') or ''),
                    'match_date': str(sample.get('match_date') or ''),
                    'league': str(sample.get('league') or 'unknown'),
                    'action': action,
                    'selection_action': str(
                        decision.get('selection_action')
                        or (sample.get('selection_policy') or {}).get('action')
                        or 'unknown'
                    ),
                    'market': market,
                    'odds_bucket': self._decision_odds_bucket(market, decision_price),
                    'profit': decision_profit,
                    'evaluation_mode': str(decision.get('evaluation_mode') or ''),
                })

            predicted_scores = [
                re.sub(r'\s+', '', str(score).strip())
                for score in (sample.get('predicted_scores') or [])
                if str(score).strip()
            ]
            if predicted_scores:
                total_score += 1
                actual_score = re.sub(r'\s+', '', str(sample.get('actual_score') or '').strip())
                if actual_score in predicted_scores:
                    correct_score += 1

            score_bucket = sample.get('score_bucket') if isinstance(sample.get('score_bucket'), dict) else {}
            predicted_bucket = str(score_bucket.get('prediction') or '').strip()
            if score_bucket.get('available') and predicted_bucket:
                total_score_bucket += 1
                actual_bucket = classify_total_goals_bucket(home_score + away_score)
                if predicted_bucket == actual_bucket:
                    correct_score_bucket += 1

        accuracy = (correct / total * 100) if total > 0 else 0
        score_acc = (correct_score / total_score * 100) if total_score > 0 else 0
        score_bucket_acc = (
            correct_score_bucket / total_score_bucket * 100
            if total_score_bucket > 0
            else 0
        )
        ou_acc = (correct_ou / total_ou * 100) if total_ou > 0 else 0
        ou_stats = ou_report if isinstance(ou_report, dict) else self.calculate_over_under_report(days=days, league=league)
        ou_overall = ou_stats.get('overall') if isinstance(ou_stats.get('overall'), dict) else {}
        total_ou = int(ou_overall.get('sample_count', total_ou) or 0)
        correct_ou = int(ou_overall.get('hit_count', correct_ou) or 0)
        ou_acc = float(ou_overall.get('hit_rate', ou_acc) or 0.0)
        accuracy_profile = self._build_league_accuracy_profile(
            total_predictions=total,
            win_accuracy=accuracy,
            score_accuracy=score_acc,
            ou_accuracy=ou_acc,
            total_ou_predictions=total_ou,
            baseline=baseline,
        )
        coverage_rate = covered_predictions / eligible_completed * 100.0 if eligible_completed else 0.0
        return {
            'league': league,
            'mode': 'POSTHOC_EXPLORATION',
            'live_qualified_samples': 0,
            'qualification_reason': 'legacy_sources_not_verified_by_v2_delivery_ledger',
            'total_predictions': total,
            'correct_predictions': correct,
            'win_accuracy': round(accuracy, 2),
            'total_score_predictions': total_score,
            'correct_score_predictions': correct_score,
            'score_accuracy': round(score_acc, 2),
            'total_score_bucket_predictions': total_score_bucket,
            'correct_score_bucket_predictions': correct_score_bucket,
            'score_bucket_accuracy': round(score_bucket_acc, 2),
            'total_ou_predictions': total_ou,
            'correct_ou_predictions': correct_ou,
            'ou_accuracy': round(ou_acc, 2),
            'ou_push_excluded': int(ou_overall.get('push_count', 0) or 0),
            'ou_scope': 'unified_prediction_sources',
            'win_scope': 'unified_prediction_sources',
            'score_scope': 'unified_prediction_sources',
            'score_bucket_scope': 'champions_league_total_goals_range_v1',
            'probability_metrics': self._probability_metrics(probability_records),
            'coverage': {
                'eligible_completed_count': eligible_completed,
                'covered_count': covered_predictions,
                'abstained_count': max(0, eligible_completed - covered_predictions),
                'coverage_rate': round(coverage_rate, 2),
                'abstention_rate': round(100.0 - coverage_rate, 2) if eligible_completed else 0.0,
                'eligibility_rule': 'completed_and_full_real_market_gate_passed',
            },
            'roi': {
                'one_x_two': self._summarize_flat_roi(roi_1x2),
                'asian_handicap': self._summarize_flat_roi(roi_asian),
                'over_under': self._summarize_flat_roi(roi_totals),
                'price_rule': 'closing_real_odds_only',
            },
            'betting_decision_stats': self._summarize_betting_decisions(betting_decision_records),
            'model_accuracy': accuracy_profile.get('model_accuracy', {}),
            'model_accuracy_source': accuracy_profile.get('model_accuracy_source'),
            'league_weight_factor': accuracy_profile.get('league_weight_factor', 1.0),
            'confidence_adjustment': accuracy_profile.get('confidence_adjustment', 0.0),
            'accuracy_sample_ratio': accuracy_profile.get('accuracy_sample_ratio', 0.0),
            'baseline_win_accuracy': accuracy_profile.get('baseline_win_accuracy', 0.0),
            'baseline_score_accuracy': accuracy_profile.get('baseline_score_accuracy', 0.0),
            'baseline_ou_accuracy': accuracy_profile.get('baseline_ou_accuracy', 0.0),
            'top_weight_drivers': accuracy_profile.get('top_weight_drivers', []),
            'weight_reason': accuracy_profile.get('weight_reason', ''),
            'calculated_at': datetime.now().isoformat(),
            'days': days
        }
