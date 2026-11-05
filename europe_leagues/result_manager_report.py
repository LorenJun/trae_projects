"""复盘/展示格式化：概率估计、赔率变化、凯利与让球异常摘要、心理面叙事。"""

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


class _RMReportMixin:

    def _estimate_prediction_probability(
        self,
        note: str,
        predicted_winner: str,
        snapshot: Optional[Dict[str, Any]],
    ) -> float:
        conf = self._parse_prediction_confidence(note)
        if conf is not None:
            return round(conf * 100, 1)

        odds = self._get_snapshot_europe_odds(snapshot) or {}
        key = f"final_{predicted_winner}"
        odd = odds.get(key)
        if odd and odd > 1:
            return round(max(min(100.0 / odd, 95.0), 5.0), 1)
        return 50.0

    def _format_odds_change(self, snapshot: Optional[Dict[str, Any]]) -> str:
        odds = self._get_snapshot_europe_odds(snapshot) or {}
        has_initial = all(f'initial_{k}' in odds for k in ('home', 'draw', 'away'))
        has_final = all(f'final_{k}' in odds for k in ('home', 'draw', 'away'))
        if not (has_initial and has_final):
            return "缺欧赔快照"
        return (
            "欧赔初赔 "
            f"{odds['initial_home']:.2f}/{odds['initial_draw']:.2f}/{odds['initial_away']:.2f} -> "
            f"{odds['final_home']:.2f}/{odds['final_draw']:.2f}/{odds['final_away']:.2f}"
        )

    def _format_kelly_summary(self, snapshot: Optional[Dict[str, Any]]) -> str:
        if not isinstance(snapshot, dict):
            return "缺样本"
        kelly = snapshot.get('凯利') or {}
        final = kelly.get('final') or {}
        if not isinstance(final, dict):
            return "缺样本"
        values = []
        for key, label in (('home', '主胜'), ('draw', '平局'), ('away', '客胜')):
            try:
                values.append(f"{label}{float(final.get(key)):.2f}")
            except Exception:
                continue
        return ' / '.join(values) if values else "缺样本"

    def _format_handicap_anomaly(
        self,
        predicted_winner: str,
        standings_gap: int,
        snapshot: Optional[Dict[str, Any]],
    ) -> str:
        if not isinstance(snapshot, dict):
            return "缺盘口快照"
        asian = snapshot.get('亚值') or {}
        final = asian.get('final') or {}
        if not isinstance(final, dict):
            return "缺盘口快照"

        handicap = str(final.get('handicap_value') or '').strip()
        try:
            home_water = float(final.get('home_water'))
            away_water = float(final.get('away_water'))
        except Exception:
            home_water = None
            away_water = None

        if standings_gap >= 8 and predicted_winner in ('home', 'away'):
            if handicap in ('0', '0.0', '平手', ''):
                return "强侧排名优势明显但终盘仅平手，存在让步不足"
            if predicted_winner == 'home' and handicap in ('0.25', '平/半', '0/0.5'):
                return "主队优势明显但仅让平/半，存在让步不足"
            if predicted_winner == 'away' and handicap in ('-0.25', '受平/半', '-0/0.5'):
                return "客队优势明显但仅客让平/半，存在让步不足"
        if predicted_winner == 'draw':
            return "预测指向平局，重点关注强侧未兑现"
        if home_water and away_water and max(home_water, away_water) >= 1.0:
            return "终盘高水，机构对强侧赔付较为谨慎"
        return "无明显异常"

    def _build_psychology_summary(
        self,
        home_meta: Dict[str, int],
        away_meta: Dict[str, int],
        predicted_winner: str,
        actual_winner: str,
    ) -> str:
        gap = abs((home_meta or {}).get('points', 0) - (away_meta or {}).get('points', 0))
        if actual_winner == 'draw' and predicted_winner in ('home', 'away'):
            return "强侧未能兑现，比赛落入平局冷门"
        if gap >= 10:
            return "强弱分层明显，但弱侧抢分意图更强"
        return "临场执行与战意出现偏差"
