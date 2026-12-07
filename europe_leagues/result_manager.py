#!/usr/bin/env python3
"""模块说明：负责赛果写回、预测归档、准确率统计、爆冷案例同步与结果管理。

比赛结果管理和准确率更新系统"""

import json
import logging
import os
import re
import sys
from copy import deepcopy
from datetime import datetime
from typing import Any, Dict, List, Optional

# 添加项目路径
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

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

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

# 模块级共享常量集中在 result_manager_common（供核心与各 sibling mixin 共享），此处 re-export 兼容旧导入。
from result_manager_common import (  # noqa: F401
    LEAGUE_NAMES,
    LEAGUE_SHORT_NAMES,
    COMPETITION_ALIASES,
    SNAPSHOT_DIR_ALIASES,
    PREDICTED_WINNER_TEXT,
    logger,
)


from result_manager_identity import _RMIdentityMixin
from result_manager_snapshot import _RMSnapshotMixin
from result_manager_memory import _RMMemoryMixin
from result_manager_ratings import _RMRatingsMixin
from result_manager_parsing import _RMParsingMixin
from result_manager_accuracy import _RMAccuracyMixin
from result_manager_teams_io import _RMTeamsIOMixin
from result_manager_archive import _RMArchiveMixin
from result_manager_upset import _RMUpsetMixin
from result_manager_report import _RMReportMixin
from result_manager_reanalysis import _RMReanalysisMixin


class ResultManager(_RMIdentityMixin, _RMSnapshotMixin, _RMMemoryMixin, _RMRatingsMixin, _RMParsingMixin, _RMAccuracyMixin, _RMTeamsIOMixin, _RMArchiveMixin, _RMUpsetMixin, _RMReportMixin, _RMReanalysisMixin):
    """结果管理器，维护联赛 SoT、runtime-only 归档与统一准确率统计。"""

    def __init__(self, base_dir: Optional[str] = None):
        self.base_dir = base_dir or os.path.dirname(os.path.abspath(__file__))
        self.paths = get_default_paths(self.base_dir)
        self.accuracy_store = AccuracyStatsStore(self.base_dir)
        self.prediction_archive_store = PredictionArchiveStore(self.base_dir)
        self.teams_store = TeamsMarkdownStore(self.base_dir)
        self.rating_service = RatingService(self.base_dir)
        self._team_strength_service: Optional[TeamStrengthService] = None
        self.accuracy_file = str(self.accuracy_store.path)
        self.prediction_archive_file = str(self.prediction_archive_store.path)
        self.upset_library_file = os.path.join(self.base_dir, '爆冷案例库.json')
        self.upset_export_file = os.path.join(self.base_dir, 'upset_cases.json')
        self.team_alias_map = self._load_team_alias_map()
        self.prediction_runtime_profile = get_runtime_profile(
            ["data_collector", "match_analyzer", "odds_analyzer"]
        )

    def update_accuracy_stats(self):
        """更新准确率统计。"""
        from storage.archive import archive_report_scope
        previous = getattr(self, "_report_sample_cache", None)
        self._report_sample_cache = {}
        try:
            with archive_report_scope():
                return self._update_accuracy_stats_snapshot()
        finally:
            self._report_sample_cache = previous

    def _update_accuracy_stats_snapshot(self):
        """Reuse a fixed read version for every league in this report."""
        from domain.model_validation import build_model_evaluation
        from domain.prediction_evidence import BEIJING

        overall_ou_report = self.calculate_over_under_report(days=30)
        overall_accuracy = self.calculate_accuracy(ou_report=overall_ou_report)
        asian_handicap_report = self.calculate_asian_handicap_report(days=30)
        stats = {
            'overall': overall_accuracy,
            'by_league': {},
            'over_under_report': overall_ou_report,
            'asian_handicap_report': asian_handicap_report,
            'reanalysis_report': self.build_reanalysis_report(),
            'certified_model_evaluation': build_model_evaluation(
                self._load_prediction_archive(),
                before_date=datetime.now(BEIJING).date().isoformat(),
            ),
            'last_updated': datetime.now().isoformat()
        }

        for league_code in LEAGUE_NAMES.keys():
            league_ou_report = self.calculate_over_under_report(days=30, league=league_code)
            stats['by_league'][league_code] = self.calculate_accuracy(
                league=league_code,
                ou_report=league_ou_report,
                baseline=overall_accuracy,
            )
            stats['by_league'][league_code]['measured_model_metrics'] = (
                stats['certified_model_evaluation']['by_league'].get(league_code, {})
            )

        self.accuracy_store.save(stats)

        try:
            from scripts.build_accuracy_dashboard import build_dashboard
            build_dashboard(base_dir=self.base_dir)
            stats['dashboard_refreshed'] = True
        except Exception as exc:
            logger.warning("刷新准确率仪表盘失败: %s", exc)
            stats['dashboard_error'] = str(exc)

        logger.info("准确率统计已更新")
        return stats

    def save_prediction_from_enhanced(self, enhanced_pred: Dict, league_code: str):
        """兼容旧调用方，返回基于 teams 文件可推导的预测信息。"""
        if (
            enhanced_pred.get("prediction_blocked")
            or str(enhanced_pred.get("status") or "").strip() == "blocked_shadow_prediction"
            or str(enhanced_pred.get("prediction_storage_status") or "").strip() == "blocked_shadow_prediction"
        ):
            raise ValueError("blocked_prediction_must_not_be_archived")
        match_date = enhanced_pred.get('match_date', datetime.now().strftime('%Y-%m-%d'))
        home_team = enhanced_pred.get('home_team', '')
        away_team = enhanced_pred.get('away_team', '')
        teams_match_id = str(enhanced_pred.get('teams_match_id') or '').strip() or self._find_existing_teams_match_id(league_code, match_date, home_team, away_team)
        external_match_id = first_valid_external_match_id(enhanced_pred.get('external_match_id'))
        realtime = enhanced_pred.get('realtime')
        if not external_match_id and isinstance(realtime, dict):
            okooo = realtime.get('okooo')
            if isinstance(okooo, dict):
                external_match_id = first_valid_external_match_id(okooo.get('match_id'))
        explicit_match_id = str(enhanced_pred.get('match_id') or '').strip()
        match_id = str(enhanced_pred.get('internal_match_id') or '').strip() or teams_match_id or explicit_match_id or self._runtime_only_match_id(external_match_id, league_code, match_date, home_team, away_team)
        storage_mode = str(enhanced_pred.get('storage_mode') or '').strip() or ('league_sot' if teams_match_id else 'runtime_only')
        enhanced_pred['teams_match_id'] = teams_match_id
        enhanced_pred['internal_match_id'] = match_id
        enhanced_pred['storage_mode'] = storage_mode
        audit_metadata = self._prediction_audit_metadata(enhanced_pred)
        for key, value in audit_metadata.items():
            enhanced_pred.setdefault(key, value)

        prediction_result = enhanced_pred.get('prediction', '')
        predicted_winner = {'主胜': 'home', '客胜': 'away', '平局': 'draw'}.get(prediction_result)
        top_scores = enhanced_pred.get('top_scores', [])
        predicted_scores = [score for score, _prob in top_scores[:3]] if top_scores else []
        predicted_score = '/'.join(predicted_scores) if predicted_scores else ''
        predicted_ou = None
        over_under = enhanced_pred.get('over_under', {})
        ou_neutral = isinstance(over_under, dict) and bool(
            over_under.get('stakes_neutral') or over_under.get('ou_neutral')
        )
        over_under_available = (
            isinstance(over_under, dict)
            and bool(over_under.get('available', True))
            and isinstance(over_under.get('line'), (int, float))
            and not ou_neutral
        )
        if over_under_available:
            predicted_ou = {
                'side': '大' if over_under.get('over', 0) > over_under.get('under', 0) else '小',
                'line': float(over_under.get('line')),
            }

        compact_full_prediction = self._compact_archive_full_prediction(enhanced_pred)
        compact_realtime = compact_full_prediction.get('realtime', {}) if isinstance(compact_full_prediction.get('realtime'), dict) else {}
        normalized_market_context = self._normalize_persisted_market_context(enhanced_pred)
        prediction_data = {
            'match_id': match_id,
            'external_match_id': external_match_id,
            'teams_match_id': teams_match_id,
            'league': league_code,
            'league_name': LEAGUE_NAMES.get(league_code, league_code),
            'home_team': home_team,
            'away_team': away_team,
            'match_date': match_date,
            'match_time': str(enhanced_pred.get('match_time') or ''),
            'storage_mode': storage_mode,
            'predicted_winner': predicted_winner,
            'predicted_score': predicted_score,
            'predicted_scores': predicted_scores,
            'predicted_probability': str(enhanced_pred.get('confidence', '')),
            'over_under': (
                '大球'
                if over_under_available and enhanced_pred.get('over_under', {}).get('over', 0) > enhanced_pred.get('over_under', {}).get('under', 0)
                else '小球'
                if over_under_available
                else '中性'
                if ou_neutral
                else '待补真实盘口'
            ),
            'predicted_ou': predicted_ou,
            'correct': False,
            'runtime_profile': enhanced_pred.get('runtime_profile', {}),
            'full_prediction': compact_full_prediction,
            'saved_at': datetime.now().isoformat()
        }
        prediction_data.update({
            key: self._json_clone(value)
            for key, value in normalized_market_context.items()
            if value not in (None, '', [], {})
        })
        archive_entry = {
            'match_id': match_id,
            'external_match_id': external_match_id,
            'internal_match_id': match_id,
            'teams_match_id': teams_match_id,
            'league': league_code,
            'league_name': LEAGUE_NAMES.get(league_code, league_code),
            'match_date': match_date,
            'match_time': str(enhanced_pred.get('match_time') or ''),
            'home_team': home_team,
            'away_team': away_team,
            'prediction': prediction_result,
            'predicted_winner': predicted_winner,
            'predicted_scores': predicted_scores,
            'top_scores': enhanced_pred.get('top_scores', []),
            'over_under': enhanced_pred.get('over_under', {}),
            'total_goals': enhanced_pred.get('total_goals') if isinstance(enhanced_pred.get('total_goals'), dict) else {},
            'draw_risk_assessment': enhanced_pred.get('draw_risk_assessment') if isinstance(enhanced_pred.get('draw_risk_assessment'), dict) else {},
            'league_over_under_learning': enhanced_pred.get('league_over_under_learning') if isinstance(enhanced_pred.get('league_over_under_learning'), dict) else {},
            'score_rerank_guard': enhanced_pred.get('score_rerank_guard') if isinstance(enhanced_pred.get('score_rerank_guard'), dict) else {},
            'squad_context': enhanced_pred.get('squad_context') if isinstance(enhanced_pred.get('squad_context'), dict) else {},
            'value_divergence': enhanced_pred.get('value_divergence') if isinstance(enhanced_pred.get('value_divergence'), dict) else {},
            'market_snapshot': enhanced_pred.get('market_snapshot', {}),
            'tri_axis_consistency': enhanced_pred.get('tri_axis_consistency'),
            'predicted_ou': predicted_ou,
            'confidence': enhanced_pred.get('confidence'),
            'final_probabilities': enhanced_pred.get('final_probabilities') if isinstance(enhanced_pred.get('final_probabilities'), dict) else {},
            'all_probabilities': enhanced_pred.get('all_probabilities') if isinstance(enhanced_pred.get('all_probabilities'), dict) else {},
            'upset_potential': enhanced_pred.get('upset_potential', {}),
            'selection_policy': enhanced_pred.get('selection_policy') if isinstance(enhanced_pred.get('selection_policy'), dict) else {},
            'betting_decision': enhanced_pred.get('betting_decision') if isinstance(enhanced_pred.get('betting_decision'), dict) else {},
            'important_upset_alert': enhanced_pred.get('important_upset_alert') if isinstance(enhanced_pred.get('important_upset_alert'), dict) else {},
            'euro_upset_similarity': enhanced_pred.get('euro_upset_similarity') if isinstance(enhanced_pred.get('euro_upset_similarity'), dict) else {},
            'euro_upset_similarity_adjustment': enhanced_pred.get('euro_upset_similarity_adjustment') if isinstance(enhanced_pred.get('euro_upset_similarity_adjustment'), dict) else {},
            'laliga_home_pump_trap_adjustment': enhanced_pred.get('laliga_home_pump_trap_adjustment') if isinstance(enhanced_pred.get('laliga_home_pump_trap_adjustment'), dict) else {},
            'double_chance': enhanced_pred.get('double_chance') if isinstance(enhanced_pred.get('double_chance'), dict) else {'applied': False},
            'match_intelligence': enhanced_pred.get('match_intelligence', {}),
            'historical_odds_reference': enhanced_pred.get('historical_odds_reference') if isinstance(enhanced_pred.get('historical_odds_reference'), dict) else {},
            'analysis_context': enhanced_pred.get('analysis_context') if isinstance(enhanced_pred.get('analysis_context'), dict) else {},
            'dealer_operation_pattern': enhanced_pred.get('dealer_operation_pattern') if isinstance(enhanced_pred.get('dealer_operation_pattern'), dict) else {},
            'dealer_warning_labels': enhanced_pred.get('dealer_warning_labels') if isinstance(enhanced_pred.get('dealer_warning_labels'), list) else [],
            'market_change_narrative': enhanced_pred.get('market_change_narrative', ''),
            'realtime': compact_realtime,
            'storage_mode': storage_mode,
            'runtime_profile': enhanced_pred.get('runtime_profile', {}),
            'note': f"预测:{prediction_result} 信心:{float(enhanced_pred.get('confidence') or 0):.2f}".strip(),
            'full_prediction': compact_full_prediction,
            'archived_at': datetime.now().isoformat(),
        }
        archive_entry.update({
            key: self._json_clone(value)
            for key, value in normalized_market_context.items()
            if value not in (None, '', [], {})
        })
        previous_entry = self._load_prediction_archive().get(match_id)
        current_version = self._prediction_version_snapshot(archive_entry)
        current_version.update({
            **audit_metadata,
            'evidence_schema': 1,
            'generated_at': str(enhanced_pred.get('timestamp') or ''),
            'recorded_at': datetime.now().isoformat(),
            'kickoff_at': (
                f"{match_date}T{enhanced_pred['match_time']}"
                if enhanced_pred.get('match_time') else ''
            ),
        })
        if isinstance(previous_entry, dict):
            original_version = previous_entry.get('original_prediction')
            if not isinstance(original_version, dict) or not original_version:
                original_version = (
                    previous_entry.get('applied_prediction')
                    if isinstance(previous_entry.get('applied_prediction'), dict)
                    else self._prediction_version_snapshot(previous_entry)
                )
        else:
            original_version = current_version
        archive_entry.update({
            **audit_metadata,
            'original_prediction': self._json_clone(original_version),
            'applied_prediction': self._json_clone(current_version),
        })
        archive_entry['full_prediction'].update(audit_metadata)
        self._archive_prediction(archive_entry)
        enhanced_pred['prediction_write_protected'] = bool(archive_entry.get('prediction_write_protected'))
        if teams_match_id:
            logger.info("预测已关联联赛 SoT 行: %s", teams_match_id)
        else:
            logger.info("预测按 runtime-only 归档，不写入联赛 SoT: %s", match_id)
        return prediction_data


def print_accuracy_report(stats: Dict):
    """打印准确率报告"""
    print("\n" + "=" * 80)
    print("📊 预测准确率统计报告")
    print("=" * 80)
    
    overall = stats['overall']
    print(f"\n【总体统计】")
    print(f"  总预测数: {overall['total_predictions']}")
    print(f"  正确预测: {overall['correct_predictions']}")
    print(f"  胜负准确率: {overall['win_accuracy']}%")
    if overall.get('total_score_predictions', 0) > 0:
        print(f"  比分准确率: {overall['score_accuracy']}% ({overall['correct_score_predictions']}/{overall['total_score_predictions']})")
    if overall.get('total_score_bucket_predictions', 0) > 0:
        print(
            f"  比分桶准确率: {overall['score_bucket_accuracy']}% "
            f"({overall['correct_score_bucket_predictions']}/{overall['total_score_bucket_predictions']})"
        )
    if overall.get('total_ou_predictions', 0) > 0:
        print(f"  大小球准确率: {overall['ou_accuracy']}% ({overall['correct_ou_predictions']}/{overall['total_ou_predictions']})")
    
    print(f"\n【各联赛统计】")
    for league_code, league_stats in stats['by_league'].items():
        league_name = LEAGUE_NAMES.get(league_code, league_code)
        if league_stats['total_predictions'] > 0:
            print(f"  {league_name}: {league_stats['win_accuracy']}% ({league_stats['correct_predictions']}/{league_stats['total_predictions']})")
            if league_stats.get('total_score_bucket_predictions', 0) > 0:
                print(
                    f"    比分桶: {league_stats['score_bucket_accuracy']}% "
                    f"({league_stats['correct_score_bucket_predictions']}/"
                    f"{league_stats['total_score_bucket_predictions']})"
                )
        else:
            print(f"  {league_name}: 暂无数据")
    
    print(f"\n【最后更新】: {stats.get('last_updated', '未知')}")
    print("=" * 80 + "\n")


def interactive_update():
    """交互式更新比赛结果"""
    manager = ResultManager()
    
    print("=" * 80)
    print("🏆 比赛结果更新系统")
    print("=" * 80)
    
    while True:
        print("\n请选择操作:")
        print("1. 查看待更新的比赛")
        print("2. 输入比赛结果")
        print("3. 查看准确率统计")
        print("4. 重新计算准确率")
        print("0. 退出")
        
        choice = input("\n请输入选项: ").strip()
        
        if choice == '0':
            print("👋 再见!")
            break
        
        elif choice == '1':
            pending = manager.get_pending_matches()
            print(f"\n📋 待更新结果的比赛 (共{len(pending)}场):")
            if not pending:
                print("  暂无待更新的比赛")
            else:
                for idx, pred in enumerate(pending[:20], 1):
                    print(f"\n  {idx}. {pred['league_name']} - {pred['match_date']}")
                    print(f"     {pred['home_team']} vs {pred['away_team']}")
                    pred_result = pred.get('predicted_winner', '')
                    result_text = {'home': '主胜', 'away': '客胜', 'draw': '平局'}.get(pred_result, pred_result)
                    print(f"     预测: {result_text} (ID: {pred['match_id']})")
                if len(pending) > 20:
                    print(f"\n  ... 还有 {len(pending) - 20} 场")
        
        elif choice == '2':
            pending = manager.get_pending_matches()
            
            if not pending:
                print("⚠️  暂无待更新的比赛")
                continue
            
            print("\n📋 请选择要更新的比赛:")
            for idx, pred in enumerate(pending[:20], 1):
                print(f"  {idx}. {pred['home_team']} vs {pred['away_team']} ({pred['league_name']})")
            
            match_idx = input("\n请输入序号 (或直接输入比赛ID): ").strip()
            
            match_id = None
            if match_idx.isdigit():
                idx = int(match_idx) - 1
                if 0 <= idx < len(pending):
                    match_id = pending[idx]['match_id']
            else:
                match_id = match_idx
            
            if not match_id:
                print("❌ 无效输入")
                continue
            
            # 查找比赛信息
            pred_info = None
            for pred in pending:
                if pred['match_id'] == match_id:
                    pred_info = pred
                    break
            
            if not pred_info:
                # 从所有预测中查找
                all_preds = manager.load_predictions()
                for pred in all_preds:
                    if pred['match_id'] == match_id:
                        pred_info = pred
                        break
            
            if pred_info:
                print(f"\n更新比赛: {pred_info['home_team']} vs {pred_info['away_team']}")
                
                home_score = input("主队进球: ").strip()
                away_score = input("客队进球: ").strip()
                
                if home_score.isdigit() and away_score.isdigit():
                    manager.save_result(match_id, int(home_score), int(away_score))
                    manager.update_accuracy_stats()
                    print("✅ 结果已保存!")
                else:
                    print("❌ 无效的比分输入")
            else:
                print(f"❌ 找不到比赛: {match_id}")
        
        elif choice == '3':
            try:
                with open(manager.accuracy_file, 'r', encoding='utf-8') as f:
                    stats = json.load(f)
                print_accuracy_report(stats)
            except Exception as e:
                print(f"❌ 读取统计失败: {e}")
        
        elif choice == '4':
            stats = manager.update_accuracy_stats()
            print_accuracy_report(stats)
        
        else:
            print("❌ 无效选项")


def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description='比赛结果管理和准确率更新')
    parser.add_argument('--interactive', '-i', action='store_true', help='进入交互模式')
    parser.add_argument('--update-accuracy', '-u', action='store_true', help='更新准确率统计')
    parser.add_argument('--show-accuracy', '-s', action='store_true', help='显示准确率统计')
    
    args = parser.parse_args()
    
    manager = ResultManager()
    
    if args.interactive:
        interactive_update()
    elif args.update_accuracy:
        stats = manager.update_accuracy_stats()
        print_accuracy_report(stats)
    elif args.show_accuracy:
        try:
            with open(manager.accuracy_file, 'r', encoding='utf-8') as f:
                stats = json.load(f)
            print_accuracy_report(stats)
        except Exception as e:
            print(f"❌ 读取统计失败: {e}")
    else:
        interactive_update()


if __name__ == '__main__':
    main()
