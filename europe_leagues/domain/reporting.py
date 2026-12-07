"""模块说明：负责样本比赛挑选与预测报告格式化输出。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List


class PredictionReportService:
    def __init__(self, league_config: Dict[str, Dict[str, Any]]):
        self.league_config = league_config

    def get_sample_matches(self, league_code: str) -> List[Dict[str, Any]]:
        teams = self.league_config[league_code]['teams']
        matches: List[Dict[str, Any]] = []
        for i in range(0, min(len(teams), 10), 2):
            if i + 1 < len(teams):
                matches.append({'home_team': teams[i], 'away_team': teams[i + 1]})
        return matches

    def format_report(self, league_code: str, match_date: str, predictions: List[Dict[str, Any]]) -> str:
        from domain.publication import delivery_prediction
        predictions = [delivery_prediction(pred, channel="report") for pred in predictions]
        league_name = self.league_config[league_code]['name']
        report = f"# {league_name} 联赛预测分析报告\n"
        report += f"\n**预测日期**: {match_date}\n"
        report += f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        report += f"**预测场次**: {len(predictions)} 场\n"
        report += "\n" + "=" * 80 + "\n"
        report += "## 比赛预测详情\n"

        for pred in predictions:
            home = pred['home_team']
            away = pred['away_team']
            report += f"\n### {home} vs {away}\n"
            from feishu_prediction_layout import new_information_lines
            information = new_information_lines(pred)
            if information:
                report += "\n" + "\n".join(information) + "\n"
            envelope = pred
            if envelope["prediction_blocked"]:
                report += f"\n**状态**: {envelope['status']}；原因: {envelope['blocked_reason']}\n"
                report += f"待补证: {'、'.join(envelope.get('missing_markets') or []) or '时序、身份或终审证据'}\n"
                continue
            report += f"\n**预测结果**: {pred['prediction']} (信心: {pred['confidence']:.1%})\n"
            report += "\n**概率分布**:\n"
            for outcome in ('主胜', '平局', '客胜'):
                prob = pred['all_probabilities'].get(outcome, 0.0)
                bar = '#' * int(prob * 50)
                report += f"  {outcome}: {prob:6.1%} {bar}\n"

            from feishu_prediction_layout import paired_odds_lines
            paired_lines = paired_odds_lines(pred)
            if paired_lines:
                report += "\n**对子赔率与上下盘联动**:\n"
                report += "\n".join(f"  {line}" for line in paired_lines) + "\n"

            report += "\n**比分排序（相对权重）**:\n"
            for score, prob in pred.get('top_scores', []):
                report += f"  {score}: {prob:.1%}\n"
            from domain.actuarial_calibration import actuarial_display
            report += "\n" + actuarial_display(pred) + "\n"

            ou = pred['over_under']
            if isinstance(ou, dict) and ou.get('available'):
                ou_line = ou.get('line')
                line_label = f"{ou_line:g}" if isinstance(ou_line, (int, float)) else '?'
                report += f"\n**大小球分析** ({line_label}球):\n"
                report += f"  大球: {ou['over']:.1%} | 小球: {ou['under']:.1%}\n"
                report += f"  预期总进球: {ou['total_lambda']:.2f}\n"
                report += f"  盘口来源: {ou.get('line_source', 'unknown')}\n"
            else:
                report += "\n**大小球分析**:\n"
                report += "  待补真实盘口，当前不输出正式大小球结论。\n"

            hs = pred.get('home_strength') or {'strength': 0, 'attack': 0, 'defense': 0, 'injured_count': 0}
            aws = pred.get('away_strength') or {'strength': 0, 'attack': 0, 'defense': 0, 'injured_count': 0}
            report += "\n**实力对比**:\n"
            report += f"  {home}: 实力={hs['strength']:.1f} 进攻={hs['attack']:.2f} 防守={hs['defense']:.2f} "
            if hs['injured_count'] > 0:
                report += f"伤病={hs['injured_count']}人"
            report += "\n"
            hi = hs.get('injury_impact') if isinstance(hs, dict) else None
            if isinstance(hi, dict) and hi.get('applied'):
                _src = '实时阵容' if hi.get('source') == 'okooo_lineup' else '名单库'
                report += (
                    f"    伤停折减[{_src}]: 进攻 {hi['attack_before']:.2f}→{hi['attack_after']:.2f} "
                    f"防守 {hi['defense_before']:.2f}→{hi['defense_after']:.2f}"
                )
                if hi.get('unmatched_count'):
                    report += f" (未匹配{hi['unmatched_count']}人按身价兜底)"
                report += "\n"
            report += f"  {away}: 实力={aws['strength']:.1f} 进攻={aws['attack']:.2f} 防守={aws['defense']:.2f} "
            if aws['injured_count'] > 0:
                report += f"伤病={aws['injured_count']}人"
            report += "\n"
            ai = aws.get('injury_impact') if isinstance(aws, dict) else None
            if isinstance(ai, dict) and ai.get('applied'):
                _src = '实时阵容' if ai.get('source') == 'okooo_lineup' else '名单库'
                report += (
                    f"    伤停折减[{_src}]: 进攻 {ai['attack_before']:.2f}→{ai['attack_after']:.2f} "
                    f"防守 {ai['defense_before']:.2f}→{ai['defense_after']:.2f}"
                )
                if ai.get('unmatched_count'):
                    report += f" (未匹配{ai['unmatched_count']}人按身价兜底)"
                report += "\n"

            upset = pred.get('upset_potential') or {'warning_level': '待验证', 'level': '未知', 'index': 0, 'factors': []}
            report += f"\n**爆冷分析**: {upset['warning_level']} {upset['level']} (指数: {upset['index']:.0f})\n"
            if upset['factors']:
                report += f"  风险因素: {', '.join(upset['factors'])}\n"
            important_alert = pred.get('important_upset_alert') if isinstance(pred.get('important_upset_alert'), dict) else {}
            if important_alert.get('available'):
                display = important_alert.get('display') if isinstance(important_alert.get('display'), dict) else {}
                block_lines = [str(item).strip() for item in (display.get('block_lines') or []) if str(item).strip()]
                report += "\n**重要爆冷提示**:\n"
                for line in block_lines[1:] if block_lines else []:
                    report += f"  {line}\n"
            euro_upset_similarity = (
                pred.get('euro_upset_similarity')
                if isinstance(pred.get('euro_upset_similarity'), dict)
                else upset.get('euro_upset_similarity') if isinstance(upset.get('euro_upset_similarity'), dict) else {}
            )
            if euro_upset_similarity.get('available'):
                counts = euro_upset_similarity.get('result_counts') if isinstance(euro_upset_similarity.get('result_counts'), dict) else {}
                distribution = ' / '.join(f"{key}:{value}" for key, value in counts.items()) or '-'
                action_map = {'hedge': '防反向', 'follow': '顺方向', 'observe': '观察'}
                action = action_map.get(str(euro_upset_similarity.get('recommended_action') or ''), str(euro_upset_similarity.get('recommended_action') or '-'))
                report += "\n**爆冷欧赔相似盘**:\n"
                report += (
                    f"  样本: {int(euro_upset_similarity.get('sample_size') or 0)} 场 | "
                    f"平均相似度: {float(euro_upset_similarity.get('avg_similarity') or 0.0):.2f} | "
                    f"历史赛果: {distribution} | 动作: {action}\n"
                )
                hint = str(euro_upset_similarity.get('hint') or '').strip()
                if hint:
                    report += f"  提示: {hint}\n"
                for similar in euro_upset_similarity.get('top_cases', [])[:3]:
                    diff = similar.get('diff') if isinstance(similar.get('diff'), dict) else {}
                    report += (
                        f"  - {similar.get('match_date', '-') } {similar.get('home_team', '-')} vs {similar.get('away_team', '-')} "
                        f"=> {similar.get('actual_result', '-') } ({similar.get('actual_score', '-')}) "
                        f"[欧赔相似 {float(similar.get('similarity_score') or 0.0):.2f}, "
                        f"终赔均差 {float(diff.get('avg_final_diff') or 0.0):.2f}, "
                        f"变盘均差 {float(diff.get('avg_delta_diff') or 0.0):.2f}]\n"
                    )
            euro_similarity_adjustment = pred.get('euro_upset_similarity_adjustment') if isinstance(pred.get('euro_upset_similarity_adjustment'), dict) else {}
            if euro_similarity_adjustment.get('applied'):
                report += (
                    f"  概率校准: {euro_similarity_adjustment.get('recommended_action')} "
                    f"shift={float(euro_similarity_adjustment.get('shift') or 0.0):.3f} "
                    f"before={euro_similarity_adjustment.get('before')} after={euro_similarity_adjustment.get('after')}\n"
                )
            laliga_trap_adjustment = pred.get('laliga_home_pump_trap_adjustment') if isinstance(pred.get('laliga_home_pump_trap_adjustment'), dict) else {}
            if laliga_trap_adjustment.get('applied'):
                report += (
                    f"  西甲反打校准: shift={float(laliga_trap_adjustment.get('shift') or 0.0):.3f} "
                    f"before={laliga_trap_adjustment.get('before')} after={laliga_trap_adjustment.get('after')}\n"
                )

            odds_ref = pred.get('historical_odds_reference', {})
            if odds_ref.get('available'):
                summary = odds_ref.get('summary', {})
                report += "\n**历史赔率参考**:\n"
                report += (
                    f"  相似样本: {summary.get('sample_size', 0)} 场 | "
                    f"主胜: {summary.get('result_rates', {}).get('主胜', 0.0):.1%} | "
                    f"平局: {summary.get('result_rates', {}).get('平局', 0.0):.1%} | "
                    f"客胜: {summary.get('result_rates', {}).get('客胜', 0.0):.1%}\n"
                )
                report += f"  高赔赛果占比: {summary.get('cold_result_rate', 0.0):.1%}\n"
                if odds_ref.get('insights'):
                    report += f"  参考结论: {'；'.join(odds_ref['insights'])}\n"
                for similar in odds_ref.get('similar_matches', [])[:3]:
                    report += (
                        f"  - {similar['match_date']} {similar['home_team']} vs {similar['away_team']} "
                        f"=> {similar['actual_result']} ({similar['actual_score']}) [相似度 {similar['similarity']:.2f}]\n"
                    )

            rag_explanation = str(pred.get('retrieved_memory_explanation') or '').strip()
            live_betting_advice = str(pred.get('live_betting_advice') or '').strip()
            rag_memory = pred.get('retrieved_memory', {}) if isinstance(pred.get('retrieved_memory'), dict) else {}
            if rag_explanation:
                report += f"\n**RAG记忆解释**:\n  {rag_explanation}\n"
            if live_betting_advice:
                report += f"  临场建议: {live_betting_advice}\n"
            if rag_memory.get('similar_cases'):
                report += "  相似记忆样本:\n"
                for similar in rag_memory.get('similar_cases', [])[:3]:
                    report += (
                        f"  - {similar.get('match_date', '-') } {similar.get('home_team', '-')} vs {similar.get('away_team', '-')} "
                        f"=> {similar.get('actual_result', '-') } ({similar.get('actual_score', '-')}) [分数 {float(similar.get('similarity_score') or 0.0):.2f}]\n"
                    )
            if rag_memory.get('market_cases'):
                report += "  盘口记忆样本:\n"
                for similar in rag_memory.get('market_cases', [])[:2]:
                    report += (
                        f"  - {similar.get('match_date', '-') } {similar.get('home_team', '-')} vs {similar.get('away_team', '-')} "
                        f"=> {similar.get('actual_result', '-') } ({similar.get('actual_score', '-')}) [盘口分 {float(similar.get('similarity_score') or 0.0):.2f}]\n"
                    )

            report += "\n" + "-" * 60 + "\n"

        report += "\n" + "=" * 80 + "\n"
        report += "## 预测统计摘要\n"
        blocked_count = sum(bool(p.get("prediction_blocked")) for p in predictions)
        report += f"\n- **阻断**: {blocked_count} 场\n"
        predictions = [p for p in predictions if not p.get("prediction_blocked")]
        high_conf = [p for p in predictions if p['confidence'] >= 0.7]
        med_conf = [p for p in predictions if 0.5 <= p['confidence'] < 0.7]
        low_conf = [p for p in predictions if p['confidence'] < 0.5]
        report += f"\n- **高信心预测** (≥70%): {len(high_conf)} 场\n"
        report += f"- **中等信心预测** (50%-70%): {len(med_conf)} 场\n"
        report += f"- **低信心预测** (<50%): {len(low_conf)} 场\n"

        upset_warnings = [p for p in predictions if (p.get('upset_potential') or {}).get('level') == '高']
        if upset_warnings:
            report += "\n## 爆冷警告\n"
            for pred in upset_warnings:
                report += f"\n- {pred['home_team']} vs {pred['away_team']}\n"
                report += f"  风险因素: {', '.join(pred['upset_potential']['factors'])}\n"

        report += "\n" + "=" * 80 + "\n"
        report += "## 使用说明\n\n"
        report += "1. 本报告基于多模型融合预测，仅供参考\n"
        report += "2. 赛果概率不代表可靠性等级；可靠性需要联赛、提前量和真实冻结样本支持。\n"
        report += "3. 爆冷警告需特别关注\n"
        report += "4. 预测结果会根据实际比赛结果持续优化\n"
        return report
