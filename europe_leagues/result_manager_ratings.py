"""Elo 评分与结果派生更新：种子评分、Elo 更新、结果派生刷新与收尾。"""

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import json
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


class _RMRatingsMixin:

    def revoke_result(self, result_data: Dict[str, Any], *, reason: str) -> Dict[str, Any]:
        from storage.sot_persistence import SotPersistenceFacade
        facade = SotPersistenceFacade(self.base_dir)
        receipt = facade.revoke_result(result_data, reason=reason)
        if facade.load_state().sqlite_primary:
            receipt["archive_export"] = facade.export_archive(self.prediction_archive_store.path)
        else:
            archive = self.prediction_archive_store.load()
            identities = {str(result_data.get(key) or "") for key in
                          ("match_id", "teams_match_id", "external_match_id")} - {""}
            for key, entry in archive.items():
                if not isinstance(entry, dict):
                    continue
                if key in identities or any(str(entry.get(field) or "") in identities
                                             for field in ("match_id", "teams_match_id")):
                    for target in (entry, entry.get("full_prediction", {})):
                        if not isinstance(target, dict):
                            continue
                        for field in tuple(target):
                            if field.startswith("actual_") or field in (
                                    "result_synced_at", "result_available_at"):
                                target.pop(field, None)
                    entry["result_status"] = "pending"
                    entry["result_invalidation_reason"] = reason
            self.prediction_archive_store.save(archive)
        return receipt

    def _team_seed_rating(self, league_code: str, team: str) -> float:
        """用球队当前实力派生 ELO/Glicko 初始播种值（strength*10+1500），与读取侧回退口径一致。"""
        if self._team_strength_service is None:
            self._team_strength_service = TeamStrengthService(self.base_dir)
        try:
            strength = float(self._team_strength_service.analyze_team_strength(league_code, team).get('strength', 50.0))
        except Exception:
            strength = 50.0
        return strength_to_seed_rating(strength)

    def _update_elo_ratings(self, result_data: Dict[str, Any]) -> Dict[str, Any]:
        """赛果结束后用真实比分更新主客队历史 ELO/Glicko 评分。

        缺主客队名/比分时跳过（返回 skipped）；首次出现的球队用实力派生值播种。
        """
        home_team = (result_data.get('home_team') or '').strip()
        away_team = (result_data.get('away_team') or '').strip()
        league = (result_data.get('league') or '').strip()
        score = (result_data.get('actual_score') or '').strip()
        if not (home_team and away_team and league and score):
            return {'updated': False, 'reason': 'missing_fields'}
        match = re.match(r'^\s*(\d+)\s*[-:]\s*(\d+)\s*$', score)
        if not match:
            return {'updated': False, 'reason': f'unparsable_score:{score}'}
        home_goals, away_goals = int(match.group(1)), int(match.group(2))
        home_seed = self._team_seed_rating(league, home_team)
        away_seed = self._team_seed_rating(league, away_team)
        # 幂等去重键：优先用 match_id，否则退回 联赛+日期+主客队
        match_id = str(result_data.get('match_id') or '').strip()
        dedup_key = match_id or f"{league}:{result_data.get('match_date', '')}:{home_team}:{away_team}"
        outcome = self.rating_service.update_from_result(
            league_code=league,
            home_team=home_team,
            away_team=away_team,
            home_goals=home_goals,
            away_goals=away_goals,
            home_seed=home_seed,
            away_seed=away_seed,
            match_date=result_data.get('match_date'),
            match_id=dedup_key,
        )
        outcome['updated'] = not outcome.get('skipped', False)
        return outcome

    def _refresh_result_derivatives(self, result_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from storage.archive import archive_report_scope
        from runtime.result_sync import pending_result_derivatives
        from storage.sot_persistence import SotPersistenceFacade
        events = pending_result_derivatives(self.base_dir)
        with archive_report_scope():
            try:
                # Ratings are idempotent by match key; retry committed current facts only.
                if events:
                    current = {e["aggregate_id"]: e for e in events}
                    for event in current.values():
                        if event["result_status"] == "completed":
                            self._update_elo_ratings(json.loads(event["result_payload_json"]))
                refresh = self._refresh_result_derivatives_snapshot(result_data)
            except Exception as exc:
                refresh = {"derivative_error": str(exc)}
        complete = (all(refresh.get(k) for k in (
            "accuracy_refreshed", "memory_samples_synced",
            "rag_index_synced", "review_learning_refreshed"))
            and not any(k.endswith("_error") for k in refresh))
        if events:
            store = SotPersistenceFacade(self.base_dir).store()
            # Only acknowledge the exact events observed before rebuilding.
            for event in events:
                if complete:
                    store.mark_outbox_done(event["event_id"])
                else:
                    store.mark_outbox_retry(event["event_id"], json.dumps(refresh, ensure_ascii=False))
        pending_count = len(pending_result_derivatives(self.base_dir))
        return {**refresh, "status": ("pending" if pending_count else "complete") if complete else "retry",
                "pending_event_count": pending_count}

    def _refresh_result_derivatives_snapshot(self, result_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        refresh = {
            'accuracy_refreshed': False,
            'memory_samples_synced': False,
            'rag_index_synced': False,
            'review_learning_refreshed': False,
        }
        try:
            self.update_accuracy_stats()
            refresh['accuracy_refreshed'] = True
        except Exception as exc:
            logger.warning("更新准确率失败: %s", exc)
            refresh['accuracy_error'] = str(exc)
        if result_data is not None:
            try:
                refresh['elo_ratings'] = self._update_elo_ratings(result_data)
            except Exception as exc:
                logger.warning("更新 ELO/Glicko 历史评分失败: %s", exc)
                refresh['elo_ratings_error'] = str(exc)
        try:
            sync_prediction_memory_samples(self.base_dir, limit=100)
            refresh['memory_samples_synced'] = True
        except Exception as exc:
            logger.warning("同步 MEMORY 样本失败: %s", exc)
            refresh['memory_samples_error'] = str(exc)
        try:
            sync_rag_index(self.base_dir, limit=200)
            refresh['rag_index_synced'] = True
        except Exception as exc:
            logger.warning("同步 RAG 索引失败: %s", exc)
            refresh['rag_index_error'] = str(exc)
        try:
            from domain.review_learning import PredictionReviewLearningService
            PredictionReviewLearningService(self.base_dir).refresh_summary()
            refresh['review_learning_refreshed'] = True
        except Exception as exc:
            logger.warning("刷新 review-learning 摘要失败: %s", exc)
            refresh['review_learning_error'] = str(exc)
        try:
            from scripts.refresh_paired_odds import refresh as refresh_paired
            refresh['paired_odds_history'] = refresh_paired(self.base_dir)
        except Exception as exc:
            logger.warning("刷新对子赔率历史失败: %s", exc)
            refresh['paired_odds_history_error'] = str(exc)
        return refresh

    def _finalize_saved_result(
        self,
        result_data: Dict[str, Any],
        *,
        mark_registry_match_id: Optional[str] = None,
        sync_archive: bool = True,
        refresh_derivatives: bool = True,
    ) -> Dict[str, Any]:
        final_result = dict(result_data)
        from storage.sot_persistence import SotPersistenceFacade
        final_result['sot_persistence'] = (
            SotPersistenceFacade(self.base_dir).record_result(final_result)
        )
        final_result['upset_sync'] = self._auto_sync_upset_case(final_result)
        from runtime.result_sync import mark_result_sync_completed
        registry_match_id = str(mark_registry_match_id or final_result.get('match_id') or '').strip()
        mark_result_sync_completed(
            self.base_dir,
            registry_match_id,
            final_result.get('actual_score', ''),
            final_result.get('actual_winner', ''),
        )
        final_result['registry_sync'] = {
            'completed': bool(registry_match_id),
            'match_id': registry_match_id,
        }
        self._update_memory_result_entry(final_result)
        if sync_archive:
            final_result['archive_sync'] = self._sync_prediction_archive_result(final_result)
        else:
            facade = SotPersistenceFacade(self.base_dir)
            if facade.load_state().sqlite_primary:
                final_result['archive_export'] = facade.export_archive(self.prediction_archive_store.path)
        if refresh_derivatives:
            final_result['refresh'] = self._refresh_result_derivatives(final_result)
        else:
            final_result['refresh'] = {'deferred': True}
            try:
                final_result['refresh']['elo_ratings'] = self._update_elo_ratings(final_result)
            except Exception as exc:
                logger.warning("更新 ELO/Glicko 历史评分失败: %s", exc)
                final_result['refresh']['elo_ratings_error'] = str(exc)
        return final_result
