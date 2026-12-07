"""预测归档与运行期画像迁移：归档读写、字段水合、迁移与 runtime 上下文压缩。"""

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import json
import hashlib
import logging
import os
import re
import sys
from copy import deepcopy
from datetime import datetime
from typing import Any, Dict, List, Optional
from agent_runtime_registry import get_runtime_profile
from collectors.aliasing import load_team_alias_map
from runtime.memory_samples import sync_prediction_memory_samples
from runtime.match_ids import first_valid_external_match_id, normalize_external_match_id
from runtime.paths import get_default_paths
from runtime.rag_store import sync_rag_index
from storage import AccuracyStatsStore, PredictionArchiveStore, TeamsMarkdownStore
from storage.ratings import RatingService
from domain.constants import strength_to_seed_rating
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


class _RMArchiveMixin:

    @classmethod
    def _prediction_version_snapshot(cls, prediction: Any) -> Dict[str, Any]:
        source = prediction if isinstance(prediction, dict) else {}
        source = {**(source.get('full_prediction') or {}), **source}
        realtime = source.get('realtime') if isinstance(source.get('realtime'), dict) else {}
        context = realtime.get('context_applied') if isinstance(realtime.get('context_applied'), dict) else {}
        return {
            key: cls._json_clone(value)
            for key, value in {
                'prediction': source.get('prediction'),
                'predicted_winner': source.get('predicted_winner'),
                'confidence': source.get('confidence'),
                'final_probabilities': source.get('final_probabilities'),
                'top_scores': source.get('top_scores') or source.get('predicted_scores'),
                'score_bucket': source.get('score_bucket'),
                'over_under': source.get('over_under'),
                'market_quality_gate': source.get('market_quality_gate'),
                'adjustment_ledger': context.get('adjustment_ledger'),
                'score_candidate_audit': context.get('score_candidate_audit'),
                'score_probability_audit': source.get('score_probability_audit') or context.get('score_probability_audit'),
                'actuarial_calibration': source.get('actuarial_calibration') or context.get('actuarial_calibration'),
                'actuarial_inputs': source.get('actuarial_inputs') or context.get('actuarial_inputs'),
                'execution_provenance': source.get('execution_provenance') or context.get('execution_provenance'),
                'model_predictions': source.get('model_predictions') or (source.get('full_prediction') or {}).get('model_predictions'),
                'model_fusion_analysis': source.get('model_fusion_analysis') or (source.get('full_prediction') or {}).get('model_fusion_analysis'),
                'market_snapshot': source.get('market_snapshot'),
                'selection_policy': source.get('selection_policy'),
                'betting_decision': source.get('betting_decision'),
                'important_upset_alert': source.get('important_upset_alert'),
                'draw_condition_observation': source.get('draw_condition_observation'),
                'draw_market_model': source.get('draw_market_model') or context.get('draw_market_model'),
                'conditional_outcome': source.get('conditional_outcome') or context.get('conditional_outcome'),
                'value_divergence': source.get('value_divergence'),
                'lightweight_adjustment_audit': source.get('lightweight_adjustment_audit'),
                'outcome_probability_calibration': context.get('outcome_probability_calibration'),
                'top1_confidence_calibration': context.get('top1_confidence_calibration'),
                'league_final_direction_guard': context.get('league_final_direction_guard'),
                'handicap_depth_bucket': source.get('handicap_depth_bucket'),
                'market_grade': source.get('market_grade'),
                'market_caution': source.get('market_caution'),
                'market_avoid': source.get('market_avoid'),
                'recommended_market': source.get('recommended_market'),
                'model_version': source.get('model_version'),
                'policy_hash': source.get('policy_hash'),
                'run_id': source.get('run_id'),
                'run_as_of': source.get('run_as_of'),
                'snapshot_id': source.get('snapshot_id'),
                'publication_gate': source.get('publication_gate'),
                'risk_decision': source.get('risk_decision'),
                'manifest_id': source.get('manifest_id'),
                'mode': source.get('mode'),
                'checkpoint': source.get('checkpoint'),
                'fixture_id': source.get('fixture_id'),
                'fixture_revision': source.get('fixture_revision'),
                'model_manifest': source.get('model_manifest'),
                'feature_snapshot': source.get('feature_snapshot'),
                'q_final': source.get('q_final'),
                'joint_audit': source.get('joint_audit'),
                'market_values': source.get('market_values'),
                'risk_candidates': source.get('risk_candidates'),
                'probability_top_scores': source.get('probability_top_scores'),
                'evidence_ids': source.get('evidence_ids'),
                'evidence_bindings': source.get('evidence_bindings'),
                'publication_record_id': source.get('publication_record_id'),
                'delivery_event_id': source.get('delivery_event_id'),
            }.items()
            if value not in (None, '', [], {})
        }

    def _prediction_audit_metadata(self, prediction: Any) -> Dict[str, str]:
        source = prediction if isinstance(prediction, dict) else {}
        profile = source.get('league_model_profile') if isinstance(source.get('league_model_profile'), dict) else {}
        profile_id = str(profile.get('profile_id') or 'enhanced-predictor').strip()
        profile_version = str(profile.get('profile_version') or '').strip()
        model_version = f'{profile_id}@{profile_version}' if profile_version else profile_id
        digest = hashlib.sha256()
        for relative_path in (
            'config/league_model_profiles.json',
            'config/market_policy.json',
            'config/prediction_policy.json',
            'config/review_bias_config.json',
            'domain/actuarial_calibration.py',
        ):
            path = os.path.join(self.base_dir, relative_path)
            digest.update(relative_path.encode('utf-8'))
            try:
                with open(path, 'rb') as handle:
                    digest.update(handle.read())
            except OSError:
                digest.update(b'<missing>')
        as_of_time = str(source.get('as_of_time') or '').strip()
        if not as_of_time:
            as_of_time = str(source.get('timestamp') or datetime.now().isoformat())
        return {
            'model_version': model_version,
            'policy_hash': digest.hexdigest(),
            'as_of_time': as_of_time,
        }

    def _load_prediction_archive(self) -> Dict[str, Dict[str, Any]]:
        return self.prediction_archive_store.load()

    def _normalized_prediction_runtime_profile(self) -> Dict[str, Any]:
        return json.loads(json.dumps(self.prediction_runtime_profile, ensure_ascii=False))

    def _prediction_archive_entry_needs_migration(self, entry: Dict[str, Any]) -> bool:
        """判断某条历史归档的 runtime_profile 是否需要补写。

        只在【缺失或结构非法】时补写，绝不因与当前 profile 内容不同就整体覆盖：
        历史预测在其发生时点采用的 persona 快照是真实证据，若因 persona 版本演进就
        重写为当前版本，会污染历史（例如把旧维度口径改写成新口径），使复盘与审计失真。
        """
        return not self._is_runtime_profile_structurally_valid(entry.get("runtime_profile"))

    @staticmethod
    def _is_runtime_profile_structurally_valid(runtime_profile: Any) -> bool:
        """校验 runtime_profile 是否具备下游消费所需的最小结构。

        下游读取 dimension_schema_version 与 agent_roles（见本文件与 result_sync），
        persona 快照用于复盘取证。缺任一关键字段或类型不符即视为需要补写。
        """
        if not isinstance(runtime_profile, dict) or not runtime_profile:
            return False
        if not isinstance(runtime_profile.get("persona"), dict):
            return False
        if not isinstance(runtime_profile.get("agent_roles"), list):
            return False
        schema_version = runtime_profile.get("dimension_schema_version")
        if not isinstance(schema_version, str) or not schema_version.strip():
            return False
        return True

    @staticmethod
    def _json_clone(value: Any) -> Any:
        try:
            return json.loads(json.dumps(value, ensure_ascii=False))
        except Exception:
            return value

    @staticmethod
    def _compact_text_list(values: Any, limit: int = 5) -> List[str]:
        if not isinstance(values, list):
            return []
        items: List[str] = []
        for value in values:
            text = str(value or '').strip()
            if text and text not in items:
                items.append(text)
            if len(items) >= limit:
                break
        return items

    @classmethod
    def _compact_realtime_context(cls, realtime: Any) -> Dict[str, Any]:
        if not isinstance(realtime, dict):
            return {}

        compact: Dict[str, Any] = {}
        okooo = realtime.get('okooo') if isinstance(realtime.get('okooo'), dict) else {}
        if okooo:
            compact_okooo = {
                key: cls._json_clone(okooo.get(key))
                for key in ('match_id', 'source_snapshot', 'snapshot_path', 'snapshot_dir', 'snapshot_dir_alias', 'snapshot_dir_aliases')
                if okooo.get(key) not in (None, '', [], {})
            }
            if compact_okooo:
                compact['okooo'] = compact_okooo

        context_applied = realtime.get('context_applied') if isinstance(realtime.get('context_applied'), dict) else {}
        compact_context: Dict[str, Any] = {}

        def add_group(name: str, payload: Dict[str, Any]) -> None:
            if payload:
                compact_context[name] = payload

        match_intelligence = context_applied.get('match_intelligence') if isinstance(context_applied.get('match_intelligence'), dict) else {}
        add_group('match_intelligence', {
            'signals': cls._compact_text_list(match_intelligence.get('signals')),
        })

        live_outcome_adjustment = context_applied.get('live_outcome_adjustment') if isinstance(context_applied.get('live_outcome_adjustment'), dict) else {}
        live_payload: Dict[str, Any] = {}
        if 'applied' in live_outcome_adjustment:
            live_payload['applied'] = bool(live_outcome_adjustment.get('applied'))
        signals = cls._compact_text_list(live_outcome_adjustment.get('signals'))
        if signals:
            live_payload['signals'] = signals
        historical_market_alignment = live_outcome_adjustment.get('historical_market_alignment') if isinstance(live_outcome_adjustment.get('historical_market_alignment'), dict) else {}
        if historical_market_alignment:
            compact_alignment = {
                key: cls._json_clone(historical_market_alignment.get(key))
                for key in ('matched', 'direction', 'sample_size', 'follow_signal')
                if historical_market_alignment.get(key) not in (None, '', [], {})
            }
            if compact_alignment:
                live_payload['historical_market_alignment'] = compact_alignment
        add_group('live_outcome_adjustment', live_payload)

        review_learning = context_applied.get('review_learning') if isinstance(context_applied.get('review_learning'), dict) else {}
        add_group('review_learning', {
            key: cls._json_clone(review_learning.get(key))
            for key in ('available', 'score_bias_scope', 'over_under_bias_scope')
            if review_learning.get(key) not in (None, '', [], {})
        } | ({'league_tags': cls._compact_text_list(review_learning.get('league_tags'), limit=4)} if cls._compact_text_list(review_learning.get('league_tags'), limit=4) else {}))

        posterior_outcome_pipeline = context_applied.get('posterior_outcome_pipeline') if isinstance(context_applied.get('posterior_outcome_pipeline'), dict) else {}
        add_group('posterior_outcome_pipeline', {
            'stages_applied': cls._compact_text_list(posterior_outcome_pipeline.get('stages_applied')),
        })
        adjustment_ledger = context_applied.get('adjustment_ledger')
        if isinstance(adjustment_ledger, dict) and adjustment_ledger:
            add_group('adjustment_ledger', cls._json_clone(adjustment_ledger))
        if isinstance(context_applied.get('score_candidate_audit'), dict):
            add_group('score_candidate_audit', cls._json_clone(context_applied['score_candidate_audit']))
        for field in ('score_probability_audit', 'actuarial_calibration', 'actuarial_inputs', 'execution_provenance', 'draw_market_model'):
            if isinstance(context_applied.get(field), dict):
                add_group(field, cls._json_clone(context_applied[field]))

        calibration_diagnostic_keys = {
            'outcome_probability_calibration': (
                'applied', 'reason', 'pipeline_stage', 'source', 'temperature',
                'sample_count', 'global_sample_count', 'trained_until', 'before', 'after',
            ),
            'top1_confidence_calibration': (
                'applied', 'reason', 'pipeline_stage', 'source', 'guard_reason',
                'handicap_depth_bucket', 'before', 'after',
            ),
            'league_final_direction_guard': (
                'applied', 'reason', 'handicap_depth_bucket',
            ),
        }
        for diagnostic_name, keys in calibration_diagnostic_keys.items():
            diagnostic = (
                context_applied.get(diagnostic_name)
                if isinstance(context_applied.get(diagnostic_name), dict)
                else {}
            )
            add_group(diagnostic_name, {
                key: cls._json_clone(diagnostic.get(key))
                for key in keys
                if diagnostic.get(key) not in (None, '', [], {})
            })

        market_operation_pattern = context_applied.get('market_operation_pattern') if isinstance(context_applied.get('market_operation_pattern'), dict) else {}
        market_operation_payload: Dict[str, Any] = {}
        for key in ('verdict', 'reason'):
            value = str(market_operation_pattern.get(key) or '').strip()
            if value:
                market_operation_payload[key] = value
        for key in ('corroboration_score', 'deception_score'):
            value = market_operation_pattern.get(key)
            if isinstance(value, (int, float)):
                market_operation_payload[key] = round(float(value), 4)
        labels = cls._compact_text_list(market_operation_pattern.get('warning_labels'), limit=4)
        if labels:
            market_operation_payload['warning_labels'] = labels
        deception_signals = cls._compact_text_list(market_operation_pattern.get('deception_signals'), limit=5)
        if deception_signals:
            market_operation_payload['deception_signals'] = deception_signals
        direction_matrix = market_operation_pattern.get('direction_handicap_matrix') if isinstance(market_operation_pattern.get('direction_handicap_matrix'), dict) else {}
        verdict_dir = str(direction_matrix.get('verdict_dir') or '').strip()
        if verdict_dir:
            market_operation_payload['direction_handicap_matrix'] = {'verdict_dir': verdict_dir}
        add_group('market_operation_pattern', market_operation_payload)

        for adjustment_name in ('euro_upset_similarity_adjustment', 'laliga_home_pump_trap_adjustment'):
            adjustment = context_applied.get(adjustment_name) if isinstance(context_applied.get(adjustment_name), dict) else {}
            adjustment_payload: Dict[str, Any] = {}
            if 'applied' in adjustment:
                adjustment_payload['applied'] = bool(adjustment.get('applied'))
            for key in ('reason', 'recommended_action', 'dominant_outcome'):
                value = str(adjustment.get(key) or '').strip()
                if value:
                    adjustment_payload[key] = value
            shift = adjustment.get('shift')
            if isinstance(shift, (int, float)):
                adjustment_payload['shift'] = round(float(shift), 4)
            add_group(adjustment_name, adjustment_payload)

        review_outcome_adjustment = context_applied.get('review_outcome_adjustment') if isinstance(context_applied.get('review_outcome_adjustment'), dict) else {}
        review_outcome_payload: Dict[str, Any] = {}
        if 'applied' in review_outcome_adjustment:
            review_outcome_payload['applied'] = bool(review_outcome_adjustment.get('applied'))
        signals = cls._compact_text_list(review_outcome_adjustment.get('signals'))
        if signals:
            review_outcome_payload['signals'] = signals
        for key in ('stratified_review', 'three_layer_review'):
            nested = review_outcome_adjustment.get(key) if isinstance(review_outcome_adjustment.get(key), dict) else {}
            bucket_key = str(nested.get('bucket_key') or '').strip()
            if bucket_key:
                review_outcome_payload[key] = {'bucket_key': bucket_key}
        add_group('review_outcome_adjustment', review_outcome_payload)

        review_score_rerank = context_applied.get('review_score_rerank') if isinstance(context_applied.get('review_score_rerank'), dict) else {}
        review_score_payload: Dict[str, Any] = {}
        if 'applied' in review_score_rerank:
            review_score_payload['applied'] = bool(review_score_rerank.get('applied'))
        signals = cls._compact_text_list(review_score_rerank.get('signals'))
        if signals:
            review_score_payload['signals'] = signals
        scenario_name = str(review_score_rerank.get('scenario_name') or '').strip()
        if scenario_name:
            review_score_payload['scenario_name'] = scenario_name
        add_group('review_score_rerank', review_score_payload)

        review_total_goals_adjustment = context_applied.get('review_total_goals_adjustment') if isinstance(context_applied.get('review_total_goals_adjustment'), dict) else {}
        review_total_payload: Dict[str, Any] = {}
        if 'applied' in review_total_goals_adjustment:
            review_total_payload['applied'] = bool(review_total_goals_adjustment.get('applied'))
        signals = cls._compact_text_list(review_total_goals_adjustment.get('signals'))
        if signals:
            review_total_payload['signals'] = signals
        scenario_name = str(review_total_goals_adjustment.get('scenario_name') or '').strip()
        if scenario_name:
            review_total_payload['scenario_name'] = scenario_name
        add_group('review_total_goals_adjustment', review_total_payload)

        rag_lightweight_decision = context_applied.get('rag_lightweight_decision') if isinstance(context_applied.get('rag_lightweight_decision'), dict) else {}
        rag_payload: Dict[str, Any] = {
            key: cls._json_clone(rag_lightweight_decision.get(key))
            for key in ('available', 'risk_bonus', 'confidence_penalty')
            if rag_lightweight_decision.get(key) not in (None, '', [], {})
        }
        scenario_tags = cls._compact_text_list(rag_lightweight_decision.get('scenario_tags'), limit=5)
        if scenario_tags:
            rag_payload['scenario_tags'] = scenario_tags
        add_group('rag_lightweight_decision', rag_payload)

        staking_kelly = context_applied.get('staking_kelly') if isinstance(context_applied.get('staking_kelly'), dict) else {}
        staking_payload: Dict[str, Any] = {}
        if 'available' in staking_kelly:
            staking_payload['available'] = bool(staking_kelly.get('available'))
        recommended = staking_kelly.get('recommended') if isinstance(staking_kelly.get('recommended'), dict) else {}
        if recommended:
            staking_payload['recommended'] = cls._json_clone(recommended)
        add_group('staking_kelly', staking_payload)

        if compact_context:
            compact['context_applied'] = compact_context
        return compact

    @classmethod
    def _compact_archive_full_prediction(cls, enhanced_pred: Dict[str, Any]) -> Dict[str, Any]:
        full_prediction = {
            key: cls._json_clone(enhanced_pred.get(key))
            for key in (
                'match_id',
                'external_match_id',
                'internal_match_id',
                'teams_match_id',
                'league_code',
                'league_name',
                'match_date',
                'match_time',
                'home_team',
                'away_team',
                'prediction',
                'predicted_winner',
                'confidence',
                'final_probabilities',
                'all_probabilities',
                'applied_model_weights',
                'model_predictions',
                'model_fusion_analysis',
                # DOUBLE_CHANCE(爆冷≥90) 改判诊断：只改判方向不改概率，归档需保留它，
                # 否则从 archive 回填 SoT note 时会丢掉「双选:平/客」并集口径，计分退化为单选。
                'double_chance',
                'selection_policy',
                'betting_decision',
                'important_upset_alert',
                'lightweight_adjustment_audit',
                'euro_upset_similarity',
                'euro_upset_similarity_adjustment',
                'laliga_home_pump_trap_adjustment',
                # 德甲大球 EV 影子标记（只读）：归档保留，供从 archive 回填 SoT note 时复原
                # `大球EV:+0.06@3.0` token；未点亮场为空 dict，被下方 falsy 过滤自然跳过。
                'ou_ev_signal',
                'score_probability_audit',
                'actuarial_calibration',
                'actuarial_inputs',
                'top_scores',
                'score_bucket',
                'over_under',
                'total_goals',
                'draw_risk_assessment',
                'draw_condition_observation',
                'draw_market_model',
                'conditional_outcome',
                'league_over_under_learning',
                'market_snapshot',
                'historical_odds_reference',
                'match_intelligence',
                'analysis_context',
                'score_rerank_guard',
                'squad_context',
                'value_divergence',
                'tri_axis_consistency',
                'dealer_operation_pattern',
                'dealer_warning_labels',
                'market_change_narrative',
                'storage_mode',
                'line_source',
                'timestamp',
                'actual_score',
                'actual_winner',
                'competition_stage',
                'competition_stage_name',
                'strength_diff',
                'retrieved_memory_explanation',
                'live_betting_advice',
                'market_grade',
                'recommended_market',
                'recommended_secondary_markets',
                'market_caution',
                'market_avoid',
                'market_note',
                'market_specialization',
                'snapshot_path',
                'snapshot_dir',
                'league_model_profile',
                'market_quality_gate',
                'model_version',
                'policy_hash',
                'as_of_time',
            )
            if enhanced_pred.get(key) not in (None, '', [], {})
        }
        normalized_market_context = cls._normalize_persisted_market_context(enhanced_pred)
        for key, value in normalized_market_context.items():
            if value not in (None, '', [], {}):
                full_prediction[key] = cls._json_clone(value)
        realtime = cls._compact_realtime_context(enhanced_pred.get('realtime'))
        if realtime:
            full_prediction['realtime'] = realtime
        context_applied = (
            (enhanced_pred.get('realtime') or {}).get('context_applied')
            if isinstance(enhanced_pred.get('realtime'), dict)
            else {}
        )
        context_applied = context_applied if isinstance(context_applied, dict) else {}
        strength_quality = str(context_applied.get('strength_quality') or '').strip()
        if strength_quality:
            full_prediction['strength_quality'] = strength_quality
        market_specialization = (
            enhanced_pred.get('market_specialization')
            if isinstance(enhanced_pred.get('market_specialization'), dict)
            else {}
        )
        tier_profile = (
            (market_specialization.get('market_specialization') or {}).get('dynamic_tier_profile')
            if isinstance(market_specialization.get('market_specialization'), dict)
            else {}
        )
        if isinstance(tier_profile, dict) and tier_profile:
            full_prediction['dynamic_tier_profile'] = cls._json_clone(tier_profile)
        match_intelligence = enhanced_pred.get('match_intelligence') if isinstance(enhanced_pred.get('match_intelligence'), dict) else {}
        dynamic_profile = (
            match_intelligence.get('new_season_dynamic_profile')
            if isinstance(match_intelligence.get('new_season_dynamic_profile'), dict)
            else {}
        )
        roster_freshness = dynamic_profile.get('roster_freshness') if isinstance(dynamic_profile.get('roster_freshness'), dict) else {}
        if roster_freshness:
            full_prediction['injury_evidence'] = {
                'captured_at': str(enhanced_pred.get('timestamp') or enhanced_pred.get('as_of_time') or ''),
                'home': cls._json_clone(roster_freshness.get('home_injury_impact')),
                'away': cls._json_clone(roster_freshness.get('away_injury_impact')),
            }
        competition_load = dynamic_profile.get('competition_load') if isinstance(dynamic_profile.get('competition_load'), dict) else {}
        if competition_load:
            full_prediction['competition_load_evidence'] = cls._json_clone(competition_load)
        rag_decision = enhanced_pred.get('rag_decision') if isinstance(enhanced_pred.get('rag_decision'), dict) else {}
        if rag_decision:
            compact_rag = {
                key: cls._json_clone(rag_decision.get(key))
                for key in ('available', 'risk_bonus', 'confidence_penalty')
                if rag_decision.get(key) not in (None, '', [], {})
            }
            scenario_tags = cls._compact_text_list(rag_decision.get('scenario_tags'), limit=5)
            if scenario_tags:
                compact_rag['scenario_tags'] = scenario_tags
            if compact_rag:
                full_prediction['rag_decision'] = compact_rag
        return full_prediction

    def migrate_prediction_archive_runtime_profiles(self) -> Dict[str, Any]:
        archive = self._load_prediction_archive()
        total_records = len(archive)
        migrated_count = 0
        competition_backfilled = 0
        snapshot_backfilled = 0
        line_source_backfilled = 0

        for match_id, entry in list(archive.items()):
            if not isinstance(entry, dict):
                archive[match_id] = {
                    "match_id": str(match_id),
                    "runtime_profile": self._normalized_prediction_runtime_profile(),
                }
                migrated_count += 1
                continue
            if self._prediction_archive_entry_needs_migration(entry):
                entry["runtime_profile"] = self._normalized_prediction_runtime_profile()
                migrated_count += 1

            full_prediction = entry.get('full_prediction') if isinstance(entry.get('full_prediction'), dict) else {}
            canonical_code = self._canonical_competition_code(
                entry.get('league'),
                entry.get('league_code'),
                entry.get('league_name'),
                full_prediction.get('league_code'),
                full_prediction.get('league_name'),
            )
            entry_changed = False
            if canonical_code:
                display_name = self._competition_display_name(canonical_code)
                if entry.get('league') != canonical_code:
                    entry['league'] = canonical_code
                    entry_changed = True
                if entry.get('league_code') != canonical_code:
                    entry['league_code'] = canonical_code
                    entry_changed = True
                if entry.get('league_name') != display_name:
                    entry['league_name'] = display_name
                    entry_changed = True

                if full_prediction:
                    if full_prediction.get('league_code') != canonical_code:
                        full_prediction['league_code'] = canonical_code
                        entry_changed = True
                    if full_prediction.get('league_name') != display_name:
                        full_prediction['league_name'] = display_name
                        entry_changed = True

                over_under = entry.get('over_under') if isinstance(entry.get('over_under'), dict) else {}
                fp_over_under = full_prediction.get('over_under') if isinstance(full_prediction.get('over_under'), dict) else {}
                realtime = full_prediction.get('realtime') if isinstance(full_prediction.get('realtime'), dict) else {}
                okooo = realtime.get('okooo') if isinstance(realtime.get('okooo'), dict) else {}
                external_match_id = first_valid_external_match_id(
                    entry.get('external_match_id'),
                    full_prediction.get('external_match_id'),
                    entry.get('match_id'),
                    full_prediction.get('match_id'),
                )
                snapshot_path = str(
                    entry.get('snapshot_path')
                    or entry.get('source_snapshot')
                    or full_prediction.get('snapshot_path')
                    or realtime.get('source_snapshot')
                    or okooo.get('source_snapshot')
                    or okooo.get('snapshot_path')
                    or ''
                ).strip()
                snapshot_dir_alias, snapshot_code_from_path = self._snapshot_context_from_path(snapshot_path)
                snapshot_payload: Optional[Dict[str, Any]] = None
                if snapshot_path and os.path.exists(snapshot_path):
                    try:
                        with open(snapshot_path, 'r', encoding='utf-8') as f:
                            snapshot_payload = json.load(f)
                    except Exception:
                        snapshot_payload = None
                if not snapshot_path and external_match_id:
                    snapshot_path, snapshot_payload = self._find_snapshot_file_by_match_id(canonical_code, external_match_id)
                    if snapshot_path:
                        snapshot_backfilled += 1
                        entry_changed = True
                        snapshot_dir_alias, snapshot_code_from_path = self._snapshot_context_from_path(snapshot_path)

                snapshot_dir = snapshot_code_from_path or canonical_code
                alias_list = list(SNAPSHOT_DIR_ALIASES.get(canonical_code, (canonical_code,)))
                if entry.get('snapshot_dir') != snapshot_dir:
                    entry['snapshot_dir'] = snapshot_dir
                    entry_changed = True
                if entry.get('snapshot_dir_aliases') != alias_list:
                    entry['snapshot_dir_aliases'] = alias_list
                    entry_changed = True
                if snapshot_dir_alias and entry.get('snapshot_dir_alias') != snapshot_dir_alias:
                    entry['snapshot_dir_alias'] = snapshot_dir_alias
                    entry_changed = True
                if full_prediction and full_prediction.get('snapshot_dir') != snapshot_dir:
                    full_prediction['snapshot_dir'] = snapshot_dir
                    entry_changed = True
                if okooo.get('snapshot_dir') != snapshot_dir:
                    okooo['snapshot_dir'] = snapshot_dir
                    entry_changed = True
                if okooo.get('snapshot_dir_aliases') != alias_list:
                    okooo['snapshot_dir_aliases'] = alias_list
                    entry_changed = True
                if snapshot_dir_alias and okooo.get('snapshot_dir_alias') != snapshot_dir_alias:
                    okooo['snapshot_dir_alias'] = snapshot_dir_alias
                    entry_changed = True
                if snapshot_path:
                    if entry.get('snapshot_path') != snapshot_path:
                        entry['snapshot_path'] = snapshot_path
                        entry_changed = True
                    if entry.get('source_snapshot') != snapshot_path:
                        entry['source_snapshot'] = snapshot_path
                        entry_changed = True
                    if full_prediction:
                        if full_prediction.get('snapshot_path') != snapshot_path:
                            full_prediction['snapshot_path'] = snapshot_path
                            entry_changed = True
                    if realtime.get('source_snapshot') != snapshot_path:
                        realtime['source_snapshot'] = snapshot_path
                        entry_changed = True
                    if okooo.get('source_snapshot') != snapshot_path:
                        okooo['source_snapshot'] = snapshot_path
                        entry_changed = True
                    if okooo.get('snapshot_path') != snapshot_path:
                        okooo['snapshot_path'] = snapshot_path
                        entry_changed = True

                line_source = str(
                    entry.get('line_source')
                    or over_under.get('line_source')
                    or fp_over_under.get('line_source')
                    or ''
                ).strip()
                if not line_source:
                    line_source = self._snapshot_totals_line_source(snapshot_payload)
                if line_source:
                    if entry.get('line_source') != line_source:
                        entry['line_source'] = line_source
                        line_source_backfilled += 1
                        entry_changed = True
                    if over_under and over_under.get('line_source') != line_source:
                        over_under['line_source'] = line_source
                        entry_changed = True
                    if fp_over_under and fp_over_under.get('line_source') != line_source:
                        fp_over_under['line_source'] = line_source
                        entry_changed = True

                if okooo:
                    realtime['okooo'] = okooo
                if realtime:
                    full_prediction['realtime'] = realtime
                if full_prediction:
                    entry['full_prediction'] = full_prediction
                if entry_changed:
                    competition_backfilled += 1

            archive[match_id] = entry

        if migrated_count or competition_backfilled:
            self.prediction_archive_store.save_metadata(archive)

        return {
            "archive_file": self.prediction_archive_file,
            "total_records": total_records,
            "migrated_records": migrated_count,
            "competition_backfilled_records": competition_backfilled,
            "snapshot_backfilled_records": snapshot_backfilled,
            "line_source_backfilled_records": line_source_backfilled,
            "dimension_schema_version": self.prediction_runtime_profile.get("dimension_schema_version"),
            "agent_roles": self.prediction_runtime_profile.get("agent_roles", []),
            "updated_at": datetime.now().isoformat(),
        }

    def _save_prediction_archive(self, archive: Dict[str, Dict[str, Any]]) -> None:
        from storage.sot_persistence import SotPersistenceFacade
        facade = SotPersistenceFacade(self.base_dir)
        if facade.load_state().sqlite_primary:
            facade.export_archive(self.prediction_archive_store.path)
        else:
            self.prediction_archive_store.save(archive)

    def _archive_prediction(self, prediction_data: Dict[str, Any]) -> None:
        from storage._jsonio import json_transaction
        with json_transaction(self.prediction_archive_store.path):
            self._archive_prediction_transaction(prediction_data)

    def _archive_prediction_transaction(self, prediction_data: Dict[str, Any]) -> None:
        archive_key = str(
            prediction_data.get('teams_match_id')
            or prediction_data.get('external_match_id')
            or prediction_data.get('internal_match_id')
            or prediction_data.get('match_id')
            or ''
        ).strip()
        if not archive_key:
            return
        archive = self._load_prediction_archive()
        previous = archive.get(archive_key) or {}
        from storage.revisions import RevisionRepository, digest
        journal = RevisionRepository(self.base_dir)
        if previous:
            journal.append("legacy_prediction", archive_key, previous,
                           idempotency_key=digest(previous))
        revision = journal.append("prediction", archive_key, prediction_data,
                                  idempotency_key=prediction_data.get("run_id") or digest(prediction_data))
        prediction_data["revision_record"] = revision
        external_match_id = first_valid_external_match_id(prediction_data.get('external_match_id'))
        if external_match_id and not prediction_data.get('teams_match_id'):
            for key, archived in list(archive.items()):
                if not isinstance(archived, dict):
                    continue
                candidates = {
                    normalize_external_match_id(key),
                    normalize_external_match_id(archived.get('match_id')),
                    normalize_external_match_id(archived.get('external_match_id')),
                }
                full_prediction = archived.get('full_prediction')
                if isinstance(full_prediction, dict):
                    candidates.add(normalize_external_match_id(full_prediction.get('match_id')))
                    candidates.add(normalize_external_match_id(full_prediction.get('external_match_id')))
                candidates.discard('')
                if external_match_id in candidates and key != archive_key:
                    journal.append("legacy_prediction", key, archived, idempotency_key=digest(archived))
                    journal.append("archive_alias", key, {"target": archive_key, "external_match_id": external_match_id})
                    if not previous:
                        previous = archived
                    archive.pop(key, None)
        # 重预测不得抹掉赛果及已冻结的赛前版本；赛后版本保留为审计旁路。
        for field in ('actual_score', 'actual_winner', 'actual_result', 'result_updated_at',
                      'original_prediction', 'prematch_prediction'):
            if previous.get(field) not in (None, '', {}, []):
                prediction_data[field] = self._json_clone(previous[field])
        from domain.prediction_evidence import prematch_status
        version = prediction_data.get('applied_prediction') or {}
        status = prematch_status(version)
        settled = previous.get('actual_winner') in ('home', 'draw', 'away')
        if settled:
            status = 'settled_prediction_write_protected'
        prediction_data['prediction_evidence_status'] = status
        if status == 'verified_prematch' and not previous.get('prematch_prediction'):
            prediction_data['prematch_prediction'] = self._json_clone(version)
        elif status == 'verified_prematch':
            prediction_data['latest_prematch_prediction'] = self._json_clone(version)
        elif previous and (previous.get('prematch_prediction') or settled):
            prediction_data['prediction_write_protected'] = True
            prediction_data['postmatch_prediction'] = {
                key: self._json_clone(value) for key, value in prediction_data.items()
                if key not in ('postmatch_prediction', 'prematch_prediction', 'original_prediction')
            }
            for field in ('prediction', 'predicted_winner', 'predicted_scores', 'top_scores',
                          'confidence', 'final_probabilities', 'all_probabilities',
                          'over_under', 'predicted_ou', 'selection_policy', 'betting_decision',
                          'note', 'full_prediction', 'realtime', 'applied_prediction',
                          'as_of_time', 'model_version', 'policy_hash',
                          'match_date', 'match_time', 'home_team', 'away_team', 'league'):
                if field in previous:
                    prediction_data[field] = self._json_clone(previous[field])
        from storage.sot_persistence import SotPersistenceFacade
        prediction_data['sot_persistence'] = (
            SotPersistenceFacade(self.base_dir).record_prediction_entry(prediction_data)
        )
        archive[archive_key] = prediction_data
        self._save_prediction_archive(archive)

    def _hydrate_prediction_fields(self, result_data: Dict[str, Any]) -> Dict[str, Any]:
        hydrated = dict(result_data)
        archive = self._load_prediction_archive()
        archived = archive.get(str(hydrated.get('match_id') or '')) or {}
        if not hydrated.get('external_match_id'):
            external = first_valid_external_match_id(
                archived.get('external_match_id'),
                archived.get('match_id'),
                (archived.get('full_prediction') or {}).get('external_match_id'),
            )
            if external:
                hydrated['external_match_id'] = external
        if hydrated.get('predicted_winner') in PREDICTED_WINNER_TEXT:
            return hydrated

        archived_predicted_winner = archived.get('predicted_winner')
        if archived_predicted_winner in PREDICTED_WINNER_TEXT:
            hydrated['predicted_winner'] = archived_predicted_winner
            hydrated['predicted_scores'] = archived.get('predicted_scores') or hydrated.get('predicted_scores') or []
            hydrated['predicted_ou'] = archived.get('predicted_ou') or hydrated.get('predicted_ou')
            if not hydrated.get('note'):
                hydrated['note'] = archived.get('note') or ''
            if archived.get('confidence') and '信心:' not in str(hydrated.get('note') or ''):
                hydrated['note'] = (
                    f"{hydrated.get('note', '').strip()} 信心:{float(archived['confidence']):.2f}"
                ).strip()
        return hydrated

    def _sync_prediction_archive_result(self, result_data: Dict[str, Any]) -> Dict[str, Any]:
        """同步比赛结果到 prediction_archive.json 中的 actual_result 和 actual_score 字段。"""
        from storage._jsonio import json_transaction
        with json_transaction(self.prediction_archive_store.path):
            return self._sync_prediction_archive_result_transaction(result_data)

    def _sync_prediction_archive_result_transaction(self, result_data: Dict[str, Any]) -> Dict[str, Any]:
        archive = self._load_prediction_archive()
        if not archive:
            return {'status': 'skipped', 'reason': 'archive_empty'}
        
        match_id = result_data.get('match_id', '')
        home_team = result_data.get('home_team', '')
        away_team = result_data.get('away_team', '')
        match_date = result_data.get('match_date', '')
        actual_score = result_data.get('actual_score', '')
        actual_winner = result_data.get('actual_winner', '')
        
        if not actual_score or not actual_winner:
            return {'status': 'skipped', 'reason': 'missing_result_data'}
        
        updated_count = 0
        
        for key, entry in list(archive.items()):
            if not isinstance(entry, dict):
                continue
            
            # 匹配条件：match_id、teams_match_id 或球队名称+日期
            entry_match_id = entry.get('match_id', '')
            entry_teams_id = entry.get('teams_match_id', '')
            entry_home = entry.get('home_team', '')
            entry_away = entry.get('away_team', '')
            entry_date = entry.get('match_date', '')
            
            is_match = False
            
            # 通过 match_id 匹配
            if match_id and (match_id == entry_match_id or match_id == entry_teams_id):
                is_match = True
            
            # 通过球队名称+日期匹配
            if (home_team and away_team and match_date and 
                home_team == entry_home and away_team == entry_away and match_date == entry_date):
                is_match = True
            
            if not is_match:
                continue

            from storage.revisions import RevisionRepository
            journal = RevisionRepository(self.base_dir)
            if entry.get("actual_score") and not journal.history("result", key):
                journal.append("result", key, {
                    "actual_score": entry.get("actual_score"), "actual_winner": entry.get("actual_winner"),
                    "available_at": entry.get("result_updated_at"),
                    "source": "legacy_archive", "availability_status": "unknown",
                })
            revision = journal.append("result", key, {
                "actual_score": actual_score, "actual_winner": actual_winner,
                "source": result_data.get("source"), "available_at": result_data.get("available_at"),
                "correction_reason": result_data.get("correction_reason") or "result_sync",
            })
            entry["result_revision_record"] = revision
            
            # 仅更新当前比赛对应的 archive entry。
            # 不要把当前赛果扩散写入 upset_potential.similar_matches，
            # 否则会污染历史相似样本的真实赛果。
            # 三字段与 save_runtime_only_result 对齐：actual_winner 存归一化键（home/draw/away），
            # actual_result 存中文文案（主胜/平局/客胜）。此前只写 actual_result 且误存了键，
            # 导致准确率/复盘样本读 actual_winner 时读空，样本被静默过滤流失。
            entry['actual_winner'] = actual_winner
            entry['actual_result'] = self._result_text(actual_winner, actual_score).split(' ', 1)[0]
            entry['actual_score'] = actual_score
            if isinstance(entry.get('full_prediction'), dict):
                entry['full_prediction']['actual_winner'] = actual_winner
                entry['full_prediction']['actual_score'] = actual_score
            
            updated_count += 1
        
        if updated_count > 0:
            self._save_prediction_archive(archive)
            return {
                'status': 'success',
                'updated_count': updated_count,
                'match_id': match_id,
                'actual_result': actual_winner,
                'actual_score': actual_score,
            }
        
        return {'status': 'skipped', 'reason': 'no_matching_entry_found', 'match_id': match_id}

    def save_runtime_only_result(self, prediction_ref: Dict[str, Any], home_score: int, away_score: int, *, refresh_derivatives: bool = True) -> Dict[str, Any]:
        from storage._jsonio import json_transaction
        with json_transaction(self.prediction_archive_store.path):
            result_data = self._save_runtime_only_result_transaction(
                prediction_ref,
                home_score,
                away_score,
            )
        return self._finalize_saved_result(
            result_data,
            mark_registry_match_id=str(prediction_ref.get('match_id') or result_data['match_id']),
            sync_archive=False,
            refresh_derivatives=refresh_derivatives,
        )

    def _save_runtime_only_result_transaction(self, prediction_ref: Dict[str, Any], home_score: int, away_score: int) -> Dict[str, Any]:
        external_match_id = first_valid_external_match_id(
            prediction_ref.get('external_match_id'),
            prediction_ref.get('match_id'),
        )
        archive = self._load_prediction_archive()
        matched_key = ''
        matched_entry: Dict[str, Any] = {}
        for archive_key, archived in archive.items():
            if not isinstance(archived, dict):
                continue
            candidates = {
                normalize_external_match_id(archive_key),
                normalize_external_match_id(archived.get('match_id')),
                normalize_external_match_id(archived.get('external_match_id')),
            }
            full_prediction = archived.get('full_prediction')
            if isinstance(full_prediction, dict):
                candidates.add(normalize_external_match_id(full_prediction.get('match_id')))
                candidates.add(normalize_external_match_id(full_prediction.get('external_match_id')))
            candidates.discard('')
            if external_match_id and external_match_id in candidates:
                matched_key = str(archive_key).strip()
                matched_entry = dict(archived)
                break
        if not matched_entry:
            raise ValueError(f'找不到 runtime-only 预测归档: {external_match_id or prediction_ref.get("home_team")}')

        actual_score = f'{int(home_score)}-{int(away_score)}'
        actual_winner = self._parse_score_to_winner(actual_score)
        existing_score = str(matched_entry.get('actual_score') or '').strip()
        if existing_score and existing_score != actual_score:
            raise ValueError(
                f'runtime_only_result_conflict:{matched_key}:{existing_score}!={actual_score}'
            )
        matched_entry['actual_score'] = actual_score
        matched_entry['actual_winner'] = actual_winner
        matched_entry['actual_result'] = self._result_text(actual_winner, actual_score).split(' ', 1)[0]
        matched_entry['saved_at'] = datetime.now().isoformat()
        if isinstance(matched_entry.get('full_prediction'), dict):
            matched_entry['full_prediction']['actual_score'] = actual_score
            matched_entry['full_prediction']['actual_winner'] = actual_winner
        archive[matched_key] = matched_entry
        from storage.sot_persistence import SotPersistenceFacade
        facade = SotPersistenceFacade(self.base_dir)
        if not facade.load_state().sqlite_primary:
            self._save_prediction_archive(archive)
        return {
            'match_id': matched_key,
            'league': matched_entry.get('league'),
            'league_name': matched_entry.get('league_name'),
            'match_date': matched_entry.get('match_date'),
            'match_time': matched_entry.get('match_time'),
            'home_team': matched_entry.get('home_team'),
            'away_team': matched_entry.get('away_team'),
            'actual_winner': actual_winner,
            'actual_score': actual_score,
            'saved_at': matched_entry.get('saved_at'),
            'storage_mode': 'runtime_only',
            'actual_result': matched_entry.get('actual_result'),
        }
