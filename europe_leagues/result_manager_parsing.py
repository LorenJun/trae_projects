"""备注/预测文本解析与市场上下文归一化（欧赔收盘、亚盘线、OU 值等）。"""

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
    parse_double_chance_winners,
    parse_ou_ev_signal,
)
from domain.market_review import build_market_review_snapshot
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


class _RMParsingMixin:

    def _parse_score_to_winner(self, score_text: str) -> Optional[str]:
        return parse_score_to_winner(score_text)

    def _parse_predicted_winner(self, note: str) -> Optional[str]:
        return parse_predicted_winner(note)

    def _parse_double_chance_winners(self, note: str) -> List[str]:
        return parse_double_chance_winners(note)

    def _parse_prediction_confidence(self, note: str) -> Optional[float]:
        return parse_prediction_confidence(note)

    def _parse_predicted_scores(self, note: str) -> List[str]:
        return parse_predicted_scores(note)

    def _parse_predicted_ou(self, note: str) -> Optional[Dict[str, object]]:
        return parse_predicted_ou(note)

    def _parse_ou_ev_signal(self, note: str) -> Optional[Dict[str, object]]:
        return parse_ou_ev_signal(note)

    def _note_from_archive_entry(self, entry: Dict[str, Any]) -> str:
        if not isinstance(entry, dict):
            return ''
        full_prediction = entry.get('full_prediction') if isinstance(entry.get('full_prediction'), dict) else {}
        top_scores = entry.get('top_scores') if isinstance(entry.get('top_scores'), list) else []
        over_under = entry.get('over_under') if isinstance(entry.get('over_under'), dict) else {}
        prediction_payload = {
            'prediction': entry.get('prediction') or full_prediction.get('prediction') or '',
            'confidence': entry.get('confidence') if entry.get('confidence') is not None else full_prediction.get('confidence'),
            'top_scores': top_scores or full_prediction.get('top_scores') or [],
            'over_under': over_under or full_prediction.get('over_under') or {},
            'upset_potential': entry.get('upset_potential') if isinstance(entry.get('upset_potential'), dict) else full_prediction.get('upset_potential') or {},
            'important_upset_alert': (
                entry.get('important_upset_alert') if isinstance(entry.get('important_upset_alert'), dict)
                else full_prediction.get('important_upset_alert') if isinstance(full_prediction.get('important_upset_alert'), dict)
                else {}
            ),
            # DOUBLE_CHANCE(爆冷≥90) 改判并集：回填 note 时带上，使 build_prediction_note 复原
            # 「双选:平/客」token，计分按双选并集口径命中；未触发场为 {'applied': False}，零变化。
            'double_chance': (
                entry.get('double_chance') if isinstance(entry.get('double_chance'), dict)
                else full_prediction.get('double_chance') if isinstance(full_prediction.get('double_chance'), dict)
                else {'applied': False}
            ),
            # 德甲大球 EV 影子标记（只读）：归档回填 note 时复原 `大球EV:+0.06@3.0` token，
            # 使日报能持续追踪该信号的后验命中/ROI；未点亮场为空 dict，零变化。
            'ou_ev_signal': (
                entry.get('ou_ev_signal') if isinstance(entry.get('ou_ev_signal'), dict)
                else full_prediction.get('ou_ev_signal') if isinstance(full_prediction.get('ou_ev_signal'), dict)
                else {}
            ),
            'applied_model_weights': full_prediction.get('applied_model_weights') if isinstance(full_prediction.get('applied_model_weights'), dict) else {},
            'match_id': entry.get('match_id') or entry.get('internal_match_id') or full_prediction.get('internal_match_id') or '',
            'external_match_id': first_valid_external_match_id(
                entry.get('external_match_id'),
                full_prediction.get('external_match_id'),
                entry.get('match_id'),
                full_prediction.get('match_id'),
            ),
            'internal_match_id': entry.get('match_id') or entry.get('internal_match_id') or full_prediction.get('internal_match_id') or '',
            'teams_match_id': entry.get('teams_match_id') or full_prediction.get('teams_match_id') or '',
        }
        return normalize_existing_prediction_note(build_prediction_note(prediction_payload))

    def _restore_prediction_note_from_archive(self, note: str, archive_entry: Optional[Dict[str, Any]]) -> str:
        base_note = str(note or '').strip()
        if self._parse_predicted_winner(base_note) in PREDICTED_WINNER_TEXT:
            return base_note
        if not isinstance(archive_entry, dict):
            return base_note
        rebuilt = self._note_from_archive_entry(archive_entry)
        if not rebuilt:
            return base_note
        status_prefix = ''
        if base_note.startswith('已完赛'):
            status_prefix = '已完赛；'
        elif base_note.startswith('已结束'):
            status_prefix = '已结束；'
        replay_match = re.search(r'(复盘[:：].*)$', base_note)
        replay_suffix = f'；{replay_match.group(1).strip()}' if replay_match else ''
        return f'{status_prefix}{rebuilt}{replay_suffix}'.strip('；')

    @staticmethod
    def _normalize_predicted_ou_value(predicted_ou: Any) -> Optional[Dict[str, object]]:
        if not isinstance(predicted_ou, dict):
            return None
        raw_side = str(predicted_ou.get('side') or '').strip()
        if raw_side in ('大球', '大', 'over', 'OVER'):
            side = '大'
        elif raw_side in ('小球', '小', 'under', 'UNDER'):
            side = '小'
        else:
            return None
        try:
            line = float(predicted_ou.get('line'))
        except Exception:
            return None
        return {'side': side, 'line': line}

    @staticmethod
    def _normalize_euro_closing_odds(odds: Any) -> Optional[Dict[str, float]]:
        if not isinstance(odds, dict):
            return None
        normalized: Dict[str, float] = {}
        for key in ('home', 'draw', 'away'):
            try:
                normalized[key] = float(odds.get(key))
            except Exception:
                continue
        return normalized if len(normalized) == 3 else None

    @staticmethod
    def _normalize_asian_line_value(value: Any) -> Optional[float]:
        try:
            return float(value)
        except Exception:
            return None

    @classmethod
    def _normalize_persisted_market_context(cls, payload: Any) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            return {}
        normalized: Dict[str, Any] = {}
        strength_diff = payload.get('strength_diff')
        try:
            normalized['strength_diff'] = float(strength_diff)
        except Exception:
            pass

        asian_line = payload.get('asian_line')
        if asian_line is None and isinstance(payload.get('market_snapshot'), dict):
            asian = payload['market_snapshot'].get('亚值') if isinstance(payload['market_snapshot'].get('亚值'), dict) else {}
            asian_final = asian.get('final') if isinstance(asian.get('final'), dict) else {}
            asian_line = asian_final.get('handicap_value')
        parsed_asian_line = cls._normalize_asian_line_value(asian_line)
        if parsed_asian_line is not None:
            normalized['asian_line'] = parsed_asian_line

        handicap_depth_bucket = str(payload.get('handicap_depth_bucket') or '').strip()
        if not handicap_depth_bucket and isinstance(payload.get('market_snapshot'), dict):
            tri_axis = payload.get('tri_axis_consistency') if isinstance(payload.get('tri_axis_consistency'), dict) else {}
            context = tri_axis.get('three_layer_context') if isinstance(tri_axis.get('three_layer_context'), dict) else {}
            handicap_depth_bucket = str(context.get('handicap_depth_bucket') or '').strip()
            if not handicap_depth_bucket and isinstance(payload.get('realtime'), dict):
                context_applied = payload['realtime'].get('context_applied') if isinstance(payload['realtime'].get('context_applied'), dict) else {}
                review_outcome = context_applied.get('review_outcome_adjustment') if isinstance(context_applied.get('review_outcome_adjustment'), dict) else {}
                three_layer = review_outcome.get('three_layer_context') if isinstance(review_outcome.get('three_layer_context'), dict) else {}
                handicap_depth_bucket = str(three_layer.get('handicap_depth_bucket') or '').strip()
        if handicap_depth_bucket:
            normalized['handicap_depth_bucket'] = handicap_depth_bucket

        euro_closing_odds = payload.get('euro_closing_odds')
        if not isinstance(euro_closing_odds, dict) and isinstance(payload.get('market_snapshot'), dict):
            europe = payload['market_snapshot'].get('欧赔') if isinstance(payload['market_snapshot'].get('欧赔'), dict) else {}
            euro_closing_odds = europe.get('final') if isinstance(europe.get('final'), dict) else {}
        normalized_euro = cls._normalize_euro_closing_odds(euro_closing_odds)
        if normalized_euro:
            normalized['euro_closing_odds'] = normalized_euro

        market_review_snapshot = build_market_review_snapshot(payload)
        if market_review_snapshot.get('available'):
            normalized['market_review_snapshot'] = market_review_snapshot
            asian_final = market_review_snapshot.get('asian', {}).get('final', {})
            if 'asian_line' not in normalized and isinstance(asian_final, dict):
                parsed = cls._normalize_asian_line_value(asian_final.get('handicap_value'))
                if parsed is not None:
                    normalized['asian_line'] = parsed
            euro_final = market_review_snapshot.get('euro', {}).get('final', {})
            if 'euro_closing_odds' not in normalized and isinstance(euro_final, dict):
                normalized_euro = cls._normalize_euro_closing_odds(euro_final)
                if normalized_euro:
                    normalized['euro_closing_odds'] = normalized_euro

        market_specialization = payload.get('market_specialization') if isinstance(payload.get('market_specialization'), dict) else {}
        market_meta = market_specialization.get('market_specialization') if isinstance(market_specialization.get('market_specialization'), dict) else {}
        market_style = str(payload.get('market_style') or market_meta.get('market_style') or '').strip()
        if market_style:
            normalized['market_style'] = market_style
        return normalized

    @staticmethod
    def _parse_completed_score(score_text: str) -> Optional[tuple[int, int]]:
        if not re.match(r'^\d+\s*-\s*\d+$', str(score_text or '').strip()):
            return None
        try:
            home_score, away_score = [int(x.strip()) for x in str(score_text).split('-')]
        except Exception:
            return None
        return home_score, away_score
