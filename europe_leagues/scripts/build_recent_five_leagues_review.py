from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from runtime.rag_store import DOMESTIC_LEAGUE_CODES, LEAGUE_CN_NAMES, rag_cases_path
from domain.prediction_evidence import certified_prediction
from domain.totals_settlement import totals_pick, settle_totals

from domain.recent_review import (
    LEAGUE_ORDER,
    TOP_PROBLEM_GROUP_LABELS,
    CALIBRATION_RULE_LABELS,
    CALIBRATION_MISS_REASON_LABELS,
    _safe_json_load,
    _build_auto_remediation_advice,
    _load_cases,
    _resolve_as_of_date,
    _load_prediction_archive,
    _match_key,
    _normalize_score,
    _normalize_match_date,
    _match_lookup_keys,
    _build_archive_lookup,
    _winner_key_from_text,
    _safe_float,
    _classify_handicap_depth_bucket,
    _classify_strength_gap_bucket,
    _classify_euro_support_bucket,
    _match_archive_strength,
    _match_archive_payload,
    _identify_calibration_rules,
    _rule_effectiveness,
    _build_rule_example,
    _analyze_calibration_miss_reasons,
    _summarize_calibration_rules,
    _identify_score_ou_three_layer_rules,
    _score_rule_effectiveness,
    _parse_score_tuple,
    _ou_rule_effectiveness,
    _finalize_effectiveness_rows,
    _summarize_score_ou_three_layer_effects,
    _resolve_predicted_ou_direction,
    _compute_ou_hit,
    _build_match_snapshot,
    _format_match_summary,
    _strip_league_prefix,
    _classify_top_problem_group,
    _dedupe_problem_items,
    _build_top_problem_groups,
    _format_top_problem_groups,
    _build_global_top_problem_lines,
    _build_league_conclusion,
    _build_league_representative_examples,
    _build_league_action_line,
    summarize_recent_five_leagues_cases,
)


def build_recent_five_leagues_review(
    base_dir: str,
    recent_days: int = 7,
    output_path: Optional[str] = None,
    as_of_date: Optional[object] = None,
) -> Dict[str, Any]:
    summary = summarize_recent_five_leagues_cases(base_dir, recent_days=recent_days, as_of_date=as_of_date)
    report_lines = [
        f"# 五大联赛近{recent_days}天已完赛复盘",
        "",
        f"> 统计窗口：{summary['window_start']} 至 {summary['window_end']}；正式已完赛样本 {summary['completed_match_count']} 场。",
        "",
        "## 总体快照",
        "",
        f"- 已完赛样本：`{summary['completed_match_count']}`；完成态 RAG 覆盖：`{summary['completed_match_count']}`。",
        f"- 可恢复预测样本：`{summary['prediction_count']}`；已完赛但无预测样本：`{summary['unpredicted_completed_count']}`。",
        f"- 胜平负：`{summary['win_hits']}/{summary['prediction_count']}`，命中率 `{(summary['win_hits'] / summary['prediction_count'] * 100) if summary['prediction_count'] else 0:.1f}%`。",
        f"- 比分：`{summary['score_hits']}/{summary['prediction_count']}`，命中率 `{(summary['score_hits'] / summary['prediction_count'] * 100) if summary['prediction_count'] else 0:.1f}%`。",
        f"- 大小球：`{summary['ou_hits']}/{summary['ou_samples']}`，命中率 `{(summary['ou_hits'] / summary['ou_samples'] * 100) if summary['ou_samples'] else 0:.1f}%`。",
        "",
        "## 全局 Top 问题",
        "",
    ]

    global_top_problem_lines = _build_global_top_problem_lines(summary)
    if global_top_problem_lines:
        report_lines.extend(f"- {item}" for item in global_top_problem_lines)
    else:
        report_lines.append("- 当前窗口暂无显著全局问题，继续累积样本观察。")

    report_lines.extend(["", "## 联赛 Top 问题一览", ""])
    for league_code in LEAGUE_ORDER:
        league_name = LEAGUE_CN_NAMES.get(league_code, league_code)
        section = summary["league_sections"].get(league_code) or {}
        report_lines.extend(
            [
                "",
                f"### {league_name}",
                "",
                f"- 核心表现：已完赛 `{section.get('completed_count', 0)}`，可复盘 `{section.get('prediction_count', 0)}`，无预测 `{section.get('unpredicted_completed_count', 0)}`；"
                f"胜平负 `{section.get('win_hits', 0)}/{section.get('prediction_count', 0)}`，比分 `{section.get('score_hits', 0)}/{section.get('prediction_count', 0)}`，"
                f"大小球 `{section.get('ou_hits', 0)}/{section.get('ou_samples', 0)}`。",
                f"- Top 问题：`{section.get('top_problem_group_text') or '覆盖：无明显缺口；方向：无显著偏差；比分：无显著偏差；盘口：无显著风险'}`。",
                f"- 结论：{_build_league_conclusion(league_code, section)}",
                f"- 代表样本：`{_build_league_representative_examples(section)}`。",
                f"- 行动项：{_build_league_action_line(section)}",
            ]
        )

    report_lines.extend(["", "## 三层校准观察", ""])
    overall_rule_review = summary.get("calibration_rule_review", {}).get("overall") or []
    overall_rule_miss_reasons = summary.get("calibration_rule_review", {}).get("miss_reason_overall") or []
    if not overall_rule_review:
        report_lines.append("- 当前窗口暂无命中三层校准规则的可复盘样本。")
    else:
        fragments = [
            f"{item.get('rule_label')} {item.get('effective_count', 0)}/{item.get('hit_count', 0)} ({item.get('verdict')})"
            for item in overall_rule_review[:3]
        ]
        report_lines.append(f"- 已命中规则：`{' / '.join(fragments)}`。")
    if overall_rule_miss_reasons:
        miss_parts = [f"{item.get('reason_label')} x{item.get('count', 0)}" for item in overall_rule_miss_reasons[:5]]
        report_lines.append(f"- 未命中主因：`{' / '.join(miss_parts)}`。")

    overall_score_review = summary.get("score_ou_three_layer_review", {}).get("score_overall") or []
    overall_ou_review = summary.get("score_ou_three_layer_review", {}).get("ou_overall") or []
    if not overall_score_review:
        report_lines.append("- 比分三层校准：当前窗口暂无可统计样本。")
    else:
        fragments = [
            f"{item.get('rule_label')} {item.get('effective_count', 0)}/{item.get('sample_count', 0)} ({item.get('verdict')})"
            for item in overall_score_review[:3]
        ]
        report_lines.append(f"- 比分三层校准：`{' / '.join(fragments)}`。")
    if not overall_ou_review:
        report_lines.append("- 大小球三层校准：当前窗口暂无可统计样本。")
    else:
        fragments = [
            f"{item.get('rule_label')} {item.get('effective_count', 0)}/{item.get('sample_count', 0)} ({item.get('verdict')})"
            for item in overall_ou_review[:3]
        ]
        report_lines.append(f"- 大小球三层校准：`{' / '.join(fragments)}`。")

    report_lines.extend(["", "## 统一整改优先级", ""])
    overall_advice = summary.get("auto_remediation_advice") or []
    if overall_advice:
        for index, item in enumerate(overall_advice[:5], start=1):
            report_lines.append(f"{index}. {item}")
    else:
        report_lines.append("1. 当前窗口暂无需要新增的整改建议，保持现有校准规则并继续观察后续样本。")

    resolved_output = output_path or str(Path(base_dir) / "runtime" / f"recent_five_leagues_review_{summary['window_end']}.md")
    target_path = Path(resolved_output)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text("\n".join(report_lines).rstrip() + "\n", encoding="utf-8")
    return {
        **summary,
        "output_path": str(target_path),
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成五大联赛最近窗口已完赛复盘报告")
    parser.add_argument("--base-dir", default=str(PROJECT_ROOT), help="europe_leagues 根目录")
    parser.add_argument("--recent-days", type=int, default=7, help="统计窗口天数")
    parser.add_argument("--output-path", default="", help="输出 markdown 路径")
    parser.add_argument("--as-of-date", default="", help="统计截止日期 YYYY-MM-DD，默认今天")
    return parser


if __name__ == "__main__":
    cli_args = _build_arg_parser().parse_args()
    payload = build_recent_five_leagues_review(
        cli_args.base_dir,
        recent_days=cli_args.recent_days,
        output_path=cli_args.output_path or None,
        as_of_date=cli_args.as_of_date or None,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
