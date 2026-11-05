"""冷门案例：录入判定、导出同步与从复盘条目回灌冷门案例。"""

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


class _RMUpsetMixin:

    def _should_record_upset_case(
        self,
        predicted_winner: str,
        actual_winner: str,
        prediction_probability: float,
        home_meta: Dict[str, int],
        away_meta: Dict[str, int],
        snapshot: Optional[Dict[str, Any]],
    ) -> bool:
        if predicted_winner not in PREDICTED_WINNER_TEXT or actual_winner not in PREDICTED_WINNER_TEXT:
            return False
        if predicted_winner == actual_winner:
            return False

        points_gap = abs((home_meta or {}).get('points', 0) - (away_meta or {}).get('points', 0))
        rank_gap = abs((home_meta or {}).get('rank', 0) - (away_meta or {}).get('rank', 0))
        actual_odds = self._get_actual_outcome_odds(actual_winner, snapshot)

        if actual_winner == 'draw' and predicted_winner in ('home', 'away'):
            return True
        if prediction_probability >= 55.0:
            return True
        if rank_gap >= 5 or points_gap >= 10:
            return True
        if actual_odds >= 3.4:
            return True
        return False

    def _sync_upset_export_file(self, case_list: List[Dict[str, Any]]) -> None:
        payload = {
            'cases': case_list,
            'imported_at': datetime.now().isoformat(),
        }
        with open(self.upset_export_file, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    def _auto_sync_upset_case(self, result_data: Dict[str, Any]) -> Dict[str, Any]:
        result_data = self._hydrate_prediction_fields(result_data)
        predicted_winner = result_data.get('predicted_winner')
        actual_winner = result_data.get('actual_winner')
        note = result_data.get('note') or ''
        if predicted_winner not in PREDICTED_WINNER_TEXT or actual_winner not in PREDICTED_WINNER_TEXT:
            return {'status': 'skipped', 'reason': 'missing_prediction_or_result'}

        standings = self._load_league_standings(result_data['league'])
        home_meta = standings.get(result_data['home_team'], {})
        away_meta = standings.get(result_data['away_team'], {})
        snapshot = self._resolve_snapshot_for_result(result_data)
        prediction_probability = self._estimate_prediction_probability(note, predicted_winner, snapshot)

        if not self._should_record_upset_case(
            predicted_winner=predicted_winner,
            actual_winner=actual_winner,
            prediction_probability=prediction_probability,
            home_meta=home_meta,
            away_meta=away_meta,
            snapshot=snapshot,
        ):
            return {'status': 'skipped', 'reason': 'did_not_meet_upset_threshold'}

        from upset_case_library import 创建爆冷案例, 爆冷案例库

        case_library = 爆冷案例库(self.upset_library_file)
        case = 创建爆冷案例(
            比赛日期=result_data['match_date'],
            联赛=LEAGUE_SHORT_NAMES.get(result_data['league'], result_data['league_name']),
            轮次='自动同步',
            主队=result_data['home_team'],
            客队=result_data['away_team'],
            预测结果=PREDICTED_WINNER_TEXT[predicted_winner],
            实际结果=PREDICTED_WINNER_TEXT[actual_winner],
            预测比分='/'.join(result_data.get('predicted_scores') or []) or '-',
            实际比分=result_data['actual_score'],
            预测概率=prediction_probability,
            主队排名=int(home_meta.get('rank') or 0),
            客队排名=int(away_meta.get('rank') or 0),
            主队积分=int(home_meta.get('points') or 0),
            客队积分=int(away_meta.get('points') or 0),
            伤病影响='自动同步，待人工补充',
            战术变化='赛果回填后自动识别为预测偏离案例',
            心理因素=self._build_psychology_summary(home_meta, away_meta, predicted_winner, actual_winner),
            赔率变化=self._format_odds_change(snapshot),
            凯利指数=self._format_kelly_summary(snapshot),
            盘口异常=self._format_handicap_anomaly(
                predicted_winner,
                abs(int(home_meta.get('rank') or 0) - int(away_meta.get('rank') or 0)),
                snapshot,
            ),
            爆冷原因分析=(
                f"自动同步识别：赛前预测为{PREDICTED_WINNER_TEXT[predicted_winner]}，"
                f"实际结果为{PREDICTED_WINNER_TEXT[actual_winner]}，"
                f"比分 {result_data['actual_score']}。"
            ),
            改进建议='复盘该场赛前伤停、盘口与临场变盘，必要时补充更细的人工标签。',
        )
        if actual_winner == 'draw' and predicted_winner in ('home', 'away'):
            case.爆冷类型 = '平局大师'

        added = case_library.添加案例(case)
        case_dict = {
            '案例ID': case.案例ID,
            '比赛日期': case.比赛日期,
            '联赛': case.联赛,
            '轮次': case.轮次,
            '主队': case.主队,
            '客队': case.客队,
            '预测结果': case.预测结果,
            '实际结果': case.实际结果,
            '预测比分': case.预测比分,
            '实际比分': case.实际比分,
            '预测概率': case.预测概率,
            '实际爆冷赔率': case.实际爆冷赔率,
            '爆冷等级': case.爆冷等级,
            '爆冷类型': case.爆冷类型,
            '主队排名': case.主队排名,
            '客队排名': case.客队排名,
            '排名差': case.排名差,
            '主队积分': case.主队积分,
            '客队积分': case.客队积分,
            '积分差': case.积分差,
            '伤病影响': case.伤病影响,
            '战术变化': case.战术变化,
            '心理因素': case.心理因素,
            '赔率变化': case.赔率变化,
            '凯利指数': case.凯利指数,
            '盘口异常': case.盘口异常,
            '爆冷原因分析': case.爆冷原因分析,
            '改进建议': case.改进建议,
            '记录时间': case.记录时间,
        }
        self._sync_upset_export_file([vars(item) for item in case_library.案例列表])

        status = 'added' if added else 'duplicate'
        return {
            'status': status,
            'case_id': case.案例ID,
            'upset_level': case.爆冷等级,
            'upset_type': case.爆冷类型,
        }

    def sync_upset_cases_from_review_entries(self, review_entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        """从复盘条目中同步爆冷案例到爆冷案例库。
        
        Args:
            review_entries: 复盘条目列表，每个条目包含比赛信息和预测结果
            
        Returns:
            同步结果统计
        """
        total = len(review_entries)
        processed = 0
        added = 0
        skipped = 0
        errors = []
        
        for entry in review_entries:
            try:
                # 检查是否是爆冷（预测错误）
                predicted = entry.get('predicted_winner')
                actual = entry.get('actual_winner')
                
                if not predicted or not actual:
                    skipped += 1
                    continue
                
                # 如果预测正确，不是爆冷
                if predicted == actual:
                    skipped += 1
                    continue
                
                # 构建爆冷案例数据
                result_data = {
                    'match_id': entry.get('match_id'),
                    'league': entry.get('league'),
                    'match_date': entry.get('match_date'),
                    'home_team': entry.get('home_team'),
                    'away_team': entry.get('away_team'),
                    'predicted_winner': predicted,
                    'actual_winner': actual,
                    'actual_score': entry.get('actual_score'),
                    'confidence_pct': entry.get('confidence_pct', 0),
                    'note': f"信心:{entry.get('confidence_pct', 0)/100:.2f}"
                }
                
                # 调用自动同步方法
                sync_result = self._auto_sync_upset_case(result_data)
                
                if sync_result.get('status') in ['added', 'updated']:
                    added += 1
                processed += 1
                
            except Exception as e:
                errors.append({
                    'entry': entry.get('match_id', 'unknown'),
                    'error': str(e)
                })
                skipped += 1
        
        return {
            'total_entries': total,
            'processed_count': processed,
            'added_count': added,
            'skipped_count': skipped,
            'error_count': len(errors),
            'errors': errors
        }
