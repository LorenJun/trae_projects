#!/usr/bin/env python3
"""模块说明：提供正式 CLI 子命令入口，负责命令路由、JSON 输出与自动化调用适配。

足球预测系统 - 统一入口
提供交互模式和面向自动化编排的 CLI 子命令。"""

import argparse
import asyncio
import contextlib
import io
import importlib.util
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

# 添加项目路径
EUROPE_LEAGUES_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(EUROPE_LEAGUES_ROOT)
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, EUROPE_LEAGUES_ROOT)

from agent_runtime_registry import get_runtime_profile
from collectors.okooo import DEFAULT_CHROME_PATH
from collectors.okooo import get_okooo_driver_status
from domain.constants import (
    COMPETITION_ALIASES,
    SOT_BACKED_LEAGUE_CODES,
    competition_display_name,
    competition_okooo_name,
    normalize_competition_code,
)
from domain.features import load_analysis_context_file
from runtime.paths import current_season


def print_header():
    """打印系统标题"""
    print("=" * 80)
    print("⚽ 足球比赛预测系统 ⚽")
    print("=" * 80)
    print(f"当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()


def add_json_flag(parser):
    parser.add_argument("--json", action="store_true", help="输出 JSON，便于 openclaw/脚本调用")


def emit_response(payload, as_json=False):
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if isinstance(payload, str):
        print(payload)
        return

    print(json.dumps(payload, ensure_ascii=False, indent=2))


def run_quietly(func):
    """捕获 stdout/stderr，避免 JSON 输出被模块日志污染。"""
    stdout_buffer = io.StringIO()
    stderr_buffer = io.StringIO()
    with contextlib.redirect_stdout(stdout_buffer), contextlib.redirect_stderr(stderr_buffer):
        result = func()
    return result, stdout_buffer.getvalue(), stderr_buffer.getvalue()


FORMAL_LEAGUE_ALIASES = {
    alias: code
    for code, aliases in COMPETITION_ALIASES.items()
    if code != "friendly"
    for alias in aliases
}


REFERENCE_ONLY_LEAGUE_ALIASES = {
    "friendly": "friendly",
    "friendlies": "friendly",
    "international_friendly": "friendly",
    "友谊赛": "friendly",
}


REFERENCE_ONLY_LEAGUE_DISPLAY_NAMES = {
    "friendly": "友谊赛",
}


# 仅这些 SoT 正式联赛（五大联赛 + 世界杯）允许写回 teams md / MEMORY / RAG。
# 其余赛事（杯赛、欧战、友谊赛等）走 archive_only：保留归档与赛果同步，
# 但不写 teams md / MEMORY / RAG。
# 白名单单一事实来源在 domain/constants.py，此处仅从那里导入（见文件顶部 import）。


def normalize_formal_league_code(league_code: Optional[str]) -> str:
    text = str(league_code or "").strip()
    if not text:
        return ""
    return FORMAL_LEAGUE_ALIASES.get(
        text.lower(),
        FORMAL_LEAGUE_ALIASES.get(text, normalize_competition_code(text)),
    )


def is_sot_backed_league(league_code: Optional[str]) -> bool:
    return normalize_formal_league_code(league_code) in SOT_BACKED_LEAGUE_CODES


def normalize_reference_only_league_code(league_code: Optional[str]) -> str:
    text = str(league_code or "").strip()
    if not text:
        return ""
    return REFERENCE_ONLY_LEAGUE_ALIASES.get(text.lower(), REFERENCE_ONLY_LEAGUE_ALIASES.get(text, ""))


def reference_only_league_display_name(league_code: Optional[str]) -> str:
    canonical = normalize_reference_only_league_code(league_code)
    return REFERENCE_ONLY_LEAGUE_DISPLAY_NAMES.get(canonical, str(league_code or "").strip())


def is_reference_only_league_request(league_code: Optional[str]) -> bool:
    text = str(league_code or "").strip()
    if not text:
        return False
    return bool(normalize_reference_only_league_code(text))


def _prepare_predict_match_runtime(
    requested_league: Optional[str],
    analysis_context: Optional[dict],
    *,
    no_write: bool = False,
    league_hint: Optional[str] = None,
) -> dict:
    ctx = analysis_context if isinstance(analysis_context, dict) else {}
    requested = str(requested_league or "").strip()
    reference_only = is_reference_only_league_request(requested)
    resolved_league = normalize_formal_league_code(requested)
    reference_only_code = normalize_reference_only_league_code(requested)
    reference_only_name = reference_only_league_display_name(requested)
    if reference_only:
        ctx.setdefault("competition_type", "friendly")
        ctx.setdefault("okooo_league_name_override", reference_only_name)
        runtime_league_code = reference_only_code
    else:
        runtime_league_code = resolved_league
        if runtime_league_code:
            ctx.setdefault("competition_type", runtime_league_code)
            display_name = str(league_hint or "").strip() or competition_okooo_name(runtime_league_code)
            if display_name and display_name != runtime_league_code:
                ctx.setdefault("okooo_league_name_override", display_name)
    write_enabled = not bool(no_write)
    persist = write_enabled
    archive_only = write_enabled and not is_sot_backed_league(runtime_league_code)
    return {
        "analysis_context": ctx,
        "requested_league": requested,
        "reference_only": reference_only,
        "reference_only_code": reference_only_code,
        "reference_only_name": reference_only_name,
        "runtime_league_code": runtime_league_code,
        "write_enabled": write_enabled,
        "persist": persist,
        "archive_only": archive_only,
    }


def _finalize_predict_match_result(
    result: dict,
    prepared: dict,
    *,
    runtime_profile_command: Optional[str] = None,
) -> dict:
    if not isinstance(result, dict):
        return result
    persist = bool(prepared.get("persist")) and not bool(result.get("prediction_blocked"))
    archive_only = bool(prepared.get("archive_only"))
    reference_only = bool(prepared.get("reference_only"))
    runtime_league_code = str(prepared.get("runtime_league_code") or "").strip()
    requested_league = str(prepared.get("requested_league") or "").strip()
    if not persist:
        result["persisted"] = {"enabled": False, "archived": False, "memory_updated": False}
    else:
        result.setdefault("persisted", {"enabled": True, "archived": False, "memory_updated": False})
        if archive_only:
            result["persisted"].setdefault("archive_only", True)
    if reference_only:
        result["reference_only"] = True
        result["league_code"] = prepared.get("reference_only_code") or runtime_league_code
        result["league_name"] = prepared.get("reference_only_name") or result.get("league_name")
        result["league_request"] = requested_league
        result["runtime_league_code"] = runtime_league_code
        okooo_state = result.get("realtime", {}).get("okooo") if isinstance(result.get("realtime"), dict) else {}
        if not str(result.get("match_id") or okooo_state.get("match_id") or "").strip():
            result["reference_only_live_market_notice"] = {
                "reason": "friendly_match_requires_explicit_match_id_for_live_market",
                "message": "当前友谊赛缺少稳定的自动 match_id 来源；如需实时盘口，请显式提供 match_id。",
            }
    elif runtime_league_code:
        result["league_code"] = runtime_league_code
        result["league_name"] = competition_display_name(runtime_league_code) or result.get("league_name")
        result["runtime_league_code"] = runtime_league_code
    if runtime_profile_command:
        result.setdefault("runtime_profile", get_command_runtime_profile(runtime_profile_command))
    return result


FORMAL_COMMANDS = (
    "list-leagues",
    "predict-match",
    "predict-fourteen-issue",
    "collect-data",
    "pending-results",
    "save-result",
    "auto-sync-results",
    "result-sync-daemon",
    "accuracy",
    "replay-latest-accuracy",
    "research-native-walkforward",
    "train-direction-models",
    "connect-direction-models",
    "direction-model-status",
    "enable-league-market-model",
    "league-market-model-status",
    "enable-league-score-model",
    "league-score-model-status",
    "enable-league-totals-model",
    "league-totals-model-status",
    "enable-league-clean-shot-model",
    "league-clean-shot-model-status",
    "enable-automatic-candidate-delivery",
    "automatic-candidate-delivery-status",
    "refresh-paired-odds-history",
    "paired-odds-status",
    "repair-direction-markets",
    "apply-reanalysis",
    "rag-replay-eval",
    "sync-pending-results-review",
    "build-season-master-review",
    "refresh-repo-docs",
    "purge-nonreal-data",
    "rag-rebuild",
    "rag-diagnose",
    "sync-memory-rag",
    "health-check",
    "migrate-archive",
    "setup-openclaw",
    "harness-list",
    "harness-run",
    "candidate-evaluate",
)

COMMAND_AGENT_ROLES = {
    "list-leagues": [],
    "predict-match": ["data_collector", "match_analyzer", "odds_analyzer"],
    "predict-fourteen-issue": ["data_collector", "match_analyzer", "odds_analyzer"],
    "collect-data": ["data_collector"],
    "pending-results": ["result_tracker"],
    "save-result": ["result_tracker"],
    "auto-sync-results": ["result_tracker"],
    "result-sync-daemon": ["result_tracker"],
    "accuracy": ["result_tracker"],
    "replay-latest-accuracy": ["result_tracker"],
    "research-native-walkforward": ["result_tracker"],
    "train-direction-models": ["match_analyzer"],
    "connect-direction-models": ["match_analyzer"],
    "direction-model-status": ["match_analyzer"],
    "enable-league-market-model": ["match_analyzer"],
    "league-market-model-status": ["match_analyzer"],
    "enable-league-score-model": ["match_analyzer"],
    "league-score-model-status": ["match_analyzer"],
    "enable-league-totals-model": ["match_analyzer"],
    "league-totals-model-status": ["match_analyzer"],
    "enable-league-clean-shot-model": ["match_analyzer"],
    "league-clean-shot-model-status": ["match_analyzer"],
    "enable-automatic-candidate-delivery": ["match_analyzer"],
    "automatic-candidate-delivery-status": ["match_analyzer"],
    "refresh-paired-odds-history": ["result_tracker"],
    "paired-odds-status": ["match_analyzer"],
    "repair-direction-markets": ["result_tracker"],
    "apply-reanalysis": ["result_tracker"],
    "rag-replay-eval": ["result_tracker"],
    "sync-pending-results-review": ["result_tracker"],
    "build-season-master-review": ["result_tracker"],
    "refresh-repo-docs": ["result_tracker"],
    "purge-nonreal-data": ["result_tracker"],
    "rag-rebuild": ["result_tracker"],
    "rag-diagnose": ["result_tracker"],
    "sync-memory-rag": ["result_tracker"],
    "health-check": [],
    "migrate-archive": ["result_tracker"],
    "setup-openclaw": [],
    "harness-list": [],
    "harness-run": [],
    "candidate-evaluate": [],
}


def get_command_runtime_profile(command):
    return get_runtime_profile(COMMAND_AGENT_ROLES.get(command, []))


def build_json_result(
    command,
    data=None,
    captured_stdout="",
    captured_stderr="",
    success=True,
    runtime_profile=None,
):
    if command == "candidate-evaluate":
        from domain.candidate_commands import candidate_command_response
        data = candidate_command_response(data)
        captured_stdout = captured_stderr = ""
    elif command in ("predict-match", "predict-fourteen-issue"):
        from domain.publication import public_response
        data = public_response(data)
        # 捕获的日志属于内部审计，可能含发布前模型概率。
        captured_stdout = captured_stderr = ""
    payload = {
        "success": success,
        "command": command,
        "generated_at": datetime.now().isoformat(),
        "runtime_profile": runtime_profile or get_command_runtime_profile(command),
    }
    if data is not None:
        payload["data"] = data
    if captured_stdout.strip():
        payload["captured_stdout"] = captured_stdout.strip()
    if captured_stderr.strip():
        payload["captured_stderr"] = captured_stderr.strip()
    return payload


def serialize_match_data(match):
    return {
        "match_id": getattr(match, "match_id", "") or "",
        "home_team": match.home_team,
        "away_team": match.away_team,
        "league": match.league,
        "match_date": match.match_date,
        "match_time": match.match_time,
        "status": match.status,
        "score": list(match.score) if match.score else None,
        "odds_data": match.odds_data if getattr(match, "odds_data", None) else None,
        "sources": match.sources or [],
        "update_time": match.update_time,
    }


def _parse_winner_from_score(score_text):
    match = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", str(score_text or ""))
    if not match:
        return None
    home_score = int(match.group(1))
    away_score = int(match.group(2))
    if home_score > away_score:
        return "主胜"
    if home_score < away_score:
        return "客胜"
    return "平局"


def _split_predicted_scores(raw_text):
    raw = str(raw_text or "").strip()
    if not raw:
        return []
    parts = re.split(r"\s*>\s*|\s*/\s*", raw)
    return [re.sub(r"\s+", "", item) for item in parts if item.strip()]


def _parse_over_under_pick(raw_text):
    raw = str(raw_text or "").strip()
    if not raw:
        return None
    match = re.search(r"([大小])球?\s*([0-9.]+)", raw)
    if not match:
        return None
    return {"side": match.group(1), "line": float(match.group(2))}


def _extract_prediction_memory_completed_entries(memory_text):
    start_marker = "<!-- prediction-memory:start -->"
    end_marker = "<!-- prediction-memory:end -->"
    start_index = memory_text.find(start_marker)
    end_index = memory_text.find(end_marker)
    if start_index == -1 or end_index == -1 or end_index <= start_index:
        return []

    block = memory_text[start_index:end_index]
    lines = block.splitlines()
    in_completed = False
    entries = []
    current = []

    for line in lines:
        stripped = line.strip()
        if stripped == "#### 已完赛":
            in_completed = True
            current = []
            continue
        if not in_completed:
            continue
        if stripped.startswith("#### ") and stripped != "#### 已完赛":
            break
        if line.startswith("- ["):
            if current:
                entries.append("\n".join(current).rstrip())
            current = [line]
            continue
        if current:
            current.append(line)

    if current:
        entries.append("\n".join(current).rstrip())
    return [item for item in entries if item.strip()]


def _parse_memory_completed_entry(entry_text):
    lines = [line.rstrip() for line in entry_text.splitlines() if line.strip()]
    if not lines:
        return None

    headline = lines[0].strip()
    pred_line = next((line.strip() for line in lines if "预测:" in line), "")
    result_line = next((line.strip() for line in lines if "赛果:" in line), headline)
    meta_line = next((line.strip() for line in lines if "记忆ID:" in line), "")

    memory_key = ""
    memory_key_match = re.match(r"- \[(?P<key>[^\]]+)\]", headline)
    if memory_key_match:
        memory_key = memory_key_match.group("key").strip()
    memory_id_match = re.search(r"记忆ID:\s*(.+?)(?:\s*\|\s*更新时间:|$)", meta_line)
    memory_id = memory_id_match.group(1).strip() if memory_id_match else ""

    after_bracket = headline.split("] ", 1)[1] if "] " in headline else headline.lstrip("- ").strip()
    headline_tokens = after_bracket.split()
    match_date = headline_tokens[0] if headline_tokens and re.match(r"\d{4}-\d{2}-\d{2}", headline_tokens[0]) else ""
    if " vs " in after_bracket:
        left, right = after_bracket.split(" vs ", 1)
        away_team = re.split(r"\s+\|", right, maxsplit=1)[0].strip()
        left_tokens = left.split()
        home_team = " ".join(left_tokens[2:]).strip() if len(left_tokens) >= 3 else left.strip()
    else:
        home_team = ""
        away_team = ""

    predicted_winner_match = re.search(r"预测:\s*(主胜|客胜|平局)", pred_line)
    predicted_winner = predicted_winner_match.group(1) if predicted_winner_match else None
    confidence_match = re.search(r"预测:\s*(?:主胜|客胜|平局)\s*\(([\d.]+)%\)", pred_line)
    confidence_pct = float(confidence_match.group(1)) if confidence_match else None

    score_match = re.search(r"比分:\s*([^|；]+)", pred_line)
    predicted_scores = _split_predicted_scores(score_match.group(1) if score_match else "")

    ou_match = re.search(r"大小球:\s*([^|；]+)", pred_line)
    predicted_ou = _parse_over_under_pick(ou_match.group(1) if ou_match else "")

    actual_result_match = re.search(r"赛果:\s*(主胜|客胜|平局)\s+(\d+\s*-\s*\d+)", result_line)
    actual_winner = None
    actual_score = ""
    if actual_result_match:
        actual_winner = actual_result_match.group(1)
        actual_score = re.sub(r"\s+", "", actual_result_match.group(2))

    if not actual_winner and actual_score:
        actual_winner = _parse_winner_from_score(actual_score)

    win_hit = bool(predicted_winner and actual_winner and predicted_winner == actual_winner)
    score_hit = bool(actual_score and predicted_scores and actual_score in predicted_scores)

    ou_status = "缺失"
    if predicted_ou and actual_score:
        home_score, away_score = [int(item) for item in actual_score.split("-")]
        total_goals = home_score + away_score
        line = float(predicted_ou["line"])
        if abs(total_goals - line) < 1e-9:
            ou_status = "走水"
        else:
            actual_side = "大" if total_goals > line else "小"
            ou_status = "命中" if actual_side == predicted_ou["side"] else "未中"

    return {
        "headline": headline,
        "memory_key": memory_key,
        "memory_id": memory_id,
        "match_id": memory_id or memory_key,
        "league": memory_key.split("|", 1)[0].strip() if "|" in memory_key else "",
        "match_date": match_date,
        "home_team": home_team,
        "away_team": away_team,
        "predicted_winner": predicted_winner,
        "confidence_pct": confidence_pct,
        "predicted_scores": predicted_scores,
        "predicted_scores_display": " / ".join(predicted_scores) if predicted_scores else "缺失",
        "predicted_ou": predicted_ou,
        "predicted_ou_display": ou_match.group(1).strip() if ou_match else "缺失",
        "actual_winner": actual_winner,
        "actual_score": actual_score,
        "win_hit": win_hit,
        "score_hit": score_hit,
        "ou_status": ou_status,
    }


def _build_memory_review_summary(entries, sample_limit=8):
    parsed = []
    for item in entries[: max(0, int(sample_limit or 0)) or 8]:
        parsed_entry = _parse_memory_completed_entry(item)
        if parsed_entry and parsed_entry.get("actual_score"):
            parsed.append(parsed_entry)

    sample_count = len(parsed)
    if sample_count == 0:
        return {
            "sample_count": 0,
            "markdown": "### 滚动记忆复盘总结（最近 0 场已完赛）\n\n> 当前滚动记忆区块中暂无可用于复盘的已完赛样本。\n",
        }

    win_hits = sum(1 for item in parsed if item["win_hit"])
    score_candidates = sum(1 for item in parsed if item["predicted_scores"])
    score_hits = sum(1 for item in parsed if item["score_hit"])
    ou_candidates = sum(1 for item in parsed if item["ou_status"] in ("命中", "未中"))
    ou_hits = sum(1 for item in parsed if item["ou_status"] == "命中")

    win_rate = round(win_hits / sample_count * 100, 1) if sample_count else 0.0
    score_rate = round(score_hits / score_candidates * 100, 1) if score_candidates else 0.0
    ou_rate = round(ou_hits / ou_candidates * 100, 1) if ou_candidates else 0.0

    actual_distribution = {"主胜": 0, "平局": 0, "客胜": 0}
    for item in parsed:
        if item["actual_winner"] in actual_distribution:
            actual_distribution[item["actual_winner"]] += 1

    non_zero_distribution = [f"{key}{value}场" for key, value in actual_distribution.items() if value > 0]
    if len(non_zero_distribution) == 1:
        sample_distribution_summary = f"样本结果单侧集中，当前仅出现{non_zero_distribution[0]}，平衡性仍不足。"
    else:
        sample_distribution_summary = f"结果分布为{' / '.join(non_zero_distribution)}，样本结构较前更均衡。"

    if win_rate >= 80 and score_rate < 30 and ou_rate < 50:
        overall_summary = "胜平负方向稳定，但比分与大小球仍偏弱，尤其对进球放大场景的刻画不足。"
    elif win_rate >= 80 and score_rate < 30:
        overall_summary = "胜平负方向稳定，但比分排序仍偏保守。"
    elif win_rate >= 60:
        overall_summary = "胜平负方向整体可用，但近期样本出现回撤，比分与大小球仍需继续优化。"
    else:
        overall_summary = "近期样本回撤明显，需要同时复查方向判断、比分排序和总进球弹性。"

    win_summary = "主方向判断较稳，可继续保持当前主链结构。" if win_rate >= 80 else "主方向判断有回撤，需要回看盘口与临场信号的权重。"
    score_summary = "Top 比分排序仍偏保守，常低估强队兑现和比赛后段放大。" if score_rate < 30 else "比分排序已有一定可用性，但仍需优化高比分落点。"
    ou_summary = "总进球弹性判断仍偏弱，需减少系统性偏小。" if ou_rate < 50 else "大小球方向基本可用，但还要继续提升稳定性。"

    win_action = "保持当前主链方向判断权重，优先避免因少量异常样本过度调参。" if win_rate >= 80 else "回看近期未命中样本中的盘口退让、平赔下修和临场结构，修正主方向判断。"
    score_action = "增强 `2-0`、`3-0`、`3-1` 一类强队兑现型比分的排序权重，降低过度保守的 `1-0/1-1` 默认占位。"
    ou_action = "提高开放局、强队主场和高节奏联赛场景的总进球弹性，减少系统性偏小。"
    risk_action = "当胜平负方向成立但总进球预期偏保守时，明确提示大小球存在上修风险。"

    review_lines = []
    for item in parsed:
        actual_label = f"{item['home_team']} {item['actual_score']} {item['away_team']}".strip()
        status_bits = [
            "胜平负命中" if item["win_hit"] else "胜平负未中",
            "比分命中" if item["score_hit"] else "比分未中",
            f"大小球{item['ou_status']}",
        ]
        if item["win_hit"] and item["score_hit"]:
            conclusion = "方向和比分都落在有效区间，说明当前主链对这类比赛的刻画较为充分。"
        elif item["win_hit"] and item["ou_status"] == "命中":
            conclusion = "方向与节奏判断基本正确，但比分排序仍有前移空间。"
        elif item["win_hit"]:
            conclusion = "主方向判断正确，但比分与总进球弹性仍偏保守。"
        else:
            conclusion = "主方向判断失真，需要回看盘口变化、临场信号和样本相似性。"
        review_lines.append(f"- `{actual_label}`")
        review_lines.append(
            f"  赛前预测为 `{item['predicted_winner'] or '缺失'}`，Top 比分为 `{item['predicted_scores_display']}`，大小球倾向为 `{item['predicted_ou_display']}`；最终赛果为 `{item['actual_winner']} {item['actual_score']}`。复盘结论：{' '.join(status_bits)}；{conclusion}"
        )

    markdown_lines = [
        f"### 滚动记忆复盘总结（最近 {sample_count} 场已完赛）",
        "",
        f"> 基于滚动记忆区块中的 {sample_count} 场已完赛样本生成。当前结论：{overall_summary}",
        "",
        "#### 总体复盘",
        "",
        f"- 已完赛 `{sample_count}` 场，胜平负命中 `{win_hits}/{sample_count}`，命中率 `{win_rate}%`；核心结论：{win_summary}",
        f"- 比分命中 `{score_hits}/{score_candidates}`，命中率 `{score_rate}%`；核心结论：{score_summary}",
        f"- 大小球命中 `{ou_hits}/{ou_candidates}`，命中率 `{ou_rate}%`；核心结论：{ou_summary}",
        f"- 样本分布：{sample_distribution_summary}",
        "",
        "#### 单场复盘",
        "",
        *review_lines,
        "",
        "#### 优化方向",
        "",
        f"- 胜平负：{win_action}",
        f"- 比分：{score_action}",
        f"- 大小球：{ou_action}",
        f"- 风险提示：{risk_action}",
    ]
    return {
        "sample_count": sample_count,
        "win_hits": win_hits,
        "score_hits": score_hits,
        "score_candidates": score_candidates,
        "ou_hits": ou_hits,
        "ou_candidates": ou_candidates,
        "parsed_entries": parsed,
        "markdown": "\n".join(markdown_lines).rstrip() + "\n",
    }


def _update_memory_review_section(memory_file, review_markdown):
    with open(memory_file, "r", encoding="utf-8") as handle:
        original = handle.read()

    review_header = "### 滚动记忆复盘总结（最近 "
    template_header = "### 标准化复盘模板"
    existing_start = original.find(review_header)
    template_start = original.find(template_header, existing_start if existing_start != -1 else 0)

    if existing_start != -1 and template_start != -1 and template_start > existing_start:
        updated = original[:existing_start].rstrip() + "\n\n" + review_markdown.rstrip() + "\n\n" + original[template_start:]
    else:
        memory_end_marker = "<!-- prediction-memory:end -->"
        marker_index = original.find(memory_end_marker)
        if marker_index == -1:
            raise ValueError(f"找不到滚动记忆结束标记: {memory_file}")
        insert_at = marker_index + len(memory_end_marker)
        updated = original[:insert_at] + "\n\n" + review_markdown.rstrip() + "\n\n" + original[insert_at:].lstrip("\n")

    with open(memory_file, "w", encoding="utf-8") as handle:
        handle.write(updated)


def run_openclaw_sync_pending_results_review(args):
    def _execute():
        from domain.review_learning import PredictionReviewLearningService
        from result_manager import ResultManager
        from runtime.result_sync import sync_due_prediction_results

        manager = ResultManager()
        pending_before = manager.get_pending_matches(days_back=args.days_back)
        sync_report = sync_due_prediction_results(
            limit=args.limit,
            max_batches=getattr(args, "max_batches", 1),
        )
        pending_after = manager.get_pending_matches(days_back=args.days_back)
        if sync_report.get("derivative_refresh", {}).get("accuracy_refreshed"):
            accuracy_stats = manager.accuracy_store.load()
        else:
            accuracy_stats = manager.update_accuracy_stats()
        memory_reconcile = manager.reconcile_memory_pending_entries(days_back=args.days_back)

        memory_file = args.memory_file or os.path.join(PROJECT_ROOT, "MEMORY.md")
        with open(memory_file, "r", encoding="utf-8") as handle:
            memory_text = handle.read()
        completed_entries = _extract_prediction_memory_completed_entries(memory_text)
        review_summary = _build_memory_review_summary(completed_entries, sample_limit=args.review_sample_limit)
        upset_sync = manager.sync_upset_cases_from_review_entries(review_summary.get("parsed_entries", []))
        if not args.no_write_review:
            _update_memory_review_section(memory_file, review_summary["markdown"])
        review_learning_service = PredictionReviewLearningService(EUROPE_LEAGUES_ROOT)
        review_learning_payload = review_learning_service.refresh_summary(
            days=args.days_back,
            sample_limit=max(args.review_sample_limit, 12),
        )

        from domain.world_cup_standings import update_world_cup_standings
        from runtime.paths import get_default_paths

        world_cup_teams_file = get_default_paths(EUROPE_LEAGUES_ROOT).teams_file("world_cup")
        world_cup_standings = update_world_cup_standings(world_cup_teams_file)

        # 赛果回填后重算热门数据置信度系数（逐日扩展窗口，取用时排除比赛当日）。
        from domain.favorite_confidence_learner import refresh_favorite_confidence_rows
        try:
            favorite_confidence = refresh_favorite_confidence_rows(get_default_paths(EUROPE_LEAGUES_ROOT))
        except Exception as exc:
            favorite_confidence = {"refreshed": False, "error": f"{type(exc).__name__}: {exc}"}

        return {
            "pending_before_count": len(pending_before),
            "pending_after_count": len(pending_after),
            "updated_count": max(0, len(pending_before) - len(pending_after)),
            "remaining_pending": pending_after,
            "auto_sync": sync_report,
            "accuracy": accuracy_stats.get("overall", {}),
            "review": {
                "memory_file": memory_file,
                "written": not args.no_write_review,
                "sample_count": review_summary["sample_count"],
                "win_hits": review_summary.get("win_hits", 0),
                "score_hits": review_summary.get("score_hits", 0),
                "score_candidates": review_summary.get("score_candidates", 0),
                "ou_hits": review_summary.get("ou_hits", 0),
                "ou_candidates": review_summary.get("ou_candidates", 0),
            },
            "world_cup_standings": world_cup_standings,
            "upset_sync": upset_sync,
            "review_learning": {
                "summary_path": str(review_learning_service.summary_path()),
                "reviewed_sample_count": int(review_learning_payload.get("reviewed_sample_count") or 0),
                "completed_sample_count": int(review_learning_payload.get("completed_sample_count") or 0),
                "days": int(review_learning_payload.get("days") or args.days_back),
            },
            "memory_reconcile": memory_reconcile,
            "favorite_confidence": favorite_confidence,
            "runtime_profile": get_command_runtime_profile("sync-pending-results-review"),
        }

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("sync-pending-results-review", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    result = _execute()
    print(f"待回填: {result['pending_before_count']} -> {result['pending_after_count']}")
    print(f"自动/统一处理后减少: {result['updated_count']} 场")
    sync_report = result["auto_sync"]
    print(
        f"到期队列: {sync_report.get('total_due_count', sync_report['due_count'])} 条，"
        f"本轮检查 {sync_report['due_count']} 条，"
        f"仍到期 {sync_report.get('remaining_due_count', 0)} 条"
        f"（未检查 {sync_report.get('unprocessed_due_count', 0)} 条）"
    )
    print(f"复盘样本: {result['review']['sample_count']} 场")
    standings = result.get("world_cup_standings") or {}
    if standings.get("available"):
        print(
            f"世界杯小组积分: 已重算 {standings.get('completed_matches', 0)} 场"
            f"（{'已更新' if standings.get('written') else '无变化'}）"
        )
    overall = result.get("accuracy") or {}
    if overall:
        print(
            f"准确率: 胜平负 {overall.get('win_accuracy', 0)}% "
            f"({overall.get('correct_predictions', 0)}/{overall.get('total_predictions', 0)})"
        )
    if result["remaining_pending"]:
        print("仍待回填比赛:")
        for item in result["remaining_pending"][:10]:
            print(f"- {item['match_date']} {item['home_team']} vs {item['away_team']}")


def get_openclaw_dependency_report():
    repo_root = PROJECT_ROOT
    setup_script = os.path.join(repo_root, "scripts", "setup_openclaw_env.sh")
    requirements_file = os.path.join(repo_root, "requirements.txt")
    openclaw_requirements_file = os.path.join(repo_root, "requirements-openclaw.txt")

    python_version = sys.version_info
    python_ok = python_version >= (3, 9)
    driver_status = get_okooo_driver_status()
    dependency_specs = [
        {"name": "requests", "module": "requests", "required_for": "HTTP 数据抓取"},
        {"name": "playwright", "module": "playwright", "required_for": "浏览器自动化抓取"},
        {"name": "websocket-client", "module": "websocket", "required_for": "实时快照脚本"},
        {
            "name": "browser-use",
            "module": "browser_use",
            "required_for": "真实 user-like 浏览器采集",
            "available_override": bool(driver_status["browser-use"]["available"]),
            "details": {
                "python_module_available": bool(driver_status["browser-use"]["module_available"]),
                "cli_available": bool(driver_status["browser-use"]["cli_available"]),
            },
        },
    ]

    dependencies = []
    missing_dependencies = []
    for item in dependency_specs:
        available = item.get("available_override")
        if available is None:
            available = importlib.util.find_spec(item["module"]) is not None
        dependencies.append(
            {
                "name": item["name"],
                "module": item["module"],
                "available": available,
                "required_for": item["required_for"],
                **({"details": item["details"]} if item.get("details") else {}),
            }
        )
        if not available:
            missing_dependencies.append(item["name"])

    npm_available = shutil.which("npm") is not None
    install_commands = [
        f"bash {setup_script}",
        f"python3 -m pip install -r {openclaw_requirements_file}",
        "python3 -m playwright install chromium",
    ]

    return {
        "python_version": sys.version.split()[0],
        "python_supported": python_ok,
        "dependencies": dependencies,
        "missing_dependencies": missing_dependencies,
        "requirements_file": requirements_file,
        "openclaw_requirements_file": openclaw_requirements_file,
        "setup_script": setup_script,
        "package_json_exists": os.path.exists(os.path.join(repo_root, "package.json")),
        "npm_setup_optional": npm_available,
        "openclaw_full_ready": python_ok and not missing_dependencies,
        "bootstrap_commands": install_commands,
        "okooo_driver_status": driver_status,
        "preferred_okooo_driver": "local-chrome",
        "chrome_path": DEFAULT_CHROME_PATH,
    }


def validate_leagues(league_code=None):
    from domain.predictor import LEAGUE_CONFIG

    if league_code:
        league_code = normalize_formal_league_code(league_code)
        if league_code not in LEAGUE_CONFIG:
            raise ValueError(f"无效的联赛代码: {league_code}")
        return [league_code], LEAGUE_CONFIG

    return list(LEAGUE_CONFIG.keys()), LEAGUE_CONFIG


def list_leagues_data():
    from domain.predictor import LEAGUE_CONFIG

    return [
        {
            "code": code,
            "name": config["name"],
            "team_count": len(config.get("teams", [])),
            "avg_goals": config.get("avg_goals"),
        }
        for code, config in LEAGUE_CONFIG.items()
    ]


def list_leagues(json_output=False):
    leagues = list_leagues_data()
    if json_output:
        emit_response(build_json_result("list-leagues", leagues), as_json=True)
        return

    print("📋 可用联赛:")
    for league in leagues:
        print(f"  - {league['name']} ({league['code']})")
    print()


def run_openclaw_list_leagues(json_output):
    if json_output:
        result, captured_stdout, captured_stderr = run_quietly(list_leagues_data)
        emit_response(
            build_json_result("list-leagues", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return
    list_leagues()


def run_openclaw_predict_match(args):
    def _execute():
        from domain.predictor import DomainPredictor

        predictor = DomainPredictor()
        ctx = load_analysis_context_file(getattr(args, "context_file", ""))
        prepared = _prepare_predict_match_runtime(
            getattr(args, "league", ""),
            ctx,
            no_write=bool(getattr(args, "no_write", False)),
            league_hint=getattr(args, "league_hint", None),
        )
        result = predictor.predict_match(
            home_team=args.home_team,
            away_team=args.away_team,
            league_code=prepared["runtime_league_code"],
            match_date=args.date,
            match_id=getattr(args, "match_id", "") or "",
            force_refresh_odds=True,
            okooo_driver=getattr(args, "okooo_driver", "local-chrome"),
            okooo_headed=bool(getattr(args, "okooo_headed", False)),
            match_time=getattr(args, "match_time", "") or "",
            league_hint=getattr(args, "league_hint", None),
            analysis_context=prepared["analysis_context"],
            persist=prepared["persist"],
            archive_only=prepared["archive_only"],
        )
        return _finalize_predict_match_result(result, prepared, runtime_profile_command="predict-match")

    def _execute_with_browser_batch():
        from okooo_save_snapshot import local_chrome_batch
        with local_chrome_batch():
            return _execute()

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute_with_browser_batch)
        emit_response(
            build_json_result("predict-match", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    result = _execute_with_browser_batch()
    print(f"比赛: {result['home_team']} vs {result['away_team']}")
    print(f"联赛: {result['league_name']}  日期: {result['match_date']}")
    if result.get("prediction_blocked"):
        reason = str(result.get("blocked_reason") or "missing_real_market_line").strip()
        if result.get("trained_model_name"):
            print(f"训练模型: {result['trained_model_name']} "
                  f"状态: {result.get('trained_model_status')} "
                  f"训练场数: {result.get('trained_model_training_rows', '待核验')}")
        print(f"预测: 已阻断  原因: {reason}")
        for gap in result.get("qualification_gaps") or []:
            print(f"准入缺口: {gap}")
        return
    print(f"预测: {result['prediction']}  信心: {result['confidence']:.2%}")
    print(f"主胜/平局/客胜: {result['final_probabilities']}")
    _print_total_goals(result.get("total_goals"), result.get("over_under"))
    _print_top_scores(result.get("top_scores"))
    over_under = result.get("over_under") if isinstance(result.get("over_under"), dict) else {}
    if over_under.get("ou_neutral") or over_under.get("stakes_neutral"):
        line = over_under.get("line")
        line_label = f"{float(line):g}" if isinstance(line, (int, float)) else "?"
        if over_under.get("stakes_neutral"):
            tag = "出线情景失真"
        elif over_under.get("neutral_reason") == "ou_neutral_policy":
            tag = "无统计优势"
        else:
            tag = "盘口信号不足"
        print(f"大小球: 中性·不下注 @ {line_label}（{tag}）")
    elif over_under.get("available"):
        line = over_under.get("line")
        line_label = f"{float(line):g}" if isinstance(line, (int, float)) else "?"
        print(
            f"大小球: 大球 {float(over_under.get('over') or 0.0):.2%} / "
            f"小球 {float(over_under.get('under') or 0.0):.2%} @ {line_label} "
            f"[{over_under.get('line_source', 'unknown')}]"
            + ("（盘口权重，非赢盘概率）"
               if over_under.get("probability_semantics") == "price_implied_weight" else "")
        )
    else:
        reason = str(over_under.get("reason") or "missing_real_market_line").strip()
        print(f"大小球: 待补真实盘口 ({reason})")
    _print_betting_advice(result)
    _print_tri_axis(result.get("tri_axis_consistency"))
    dealer_labels = result.get("dealer_warning_labels")
    if isinstance(dealer_labels, list) and dealer_labels:
        pattern = result.get("dealer_operation_pattern") if isinstance(result.get("dealer_operation_pattern"), dict) else {}
        verdict_cn = {'deceptive': '诱导', 'genuine': '真实', 'neutral': '中性'}.get(pattern.get('verdict'), '')
        pattern_cn = str(pattern.get('pattern_cn') or '')
        head = f"[{pattern_cn}·{verdict_cn}] " if (pattern_cn or verdict_cn) else ""
        print(f"庄家操盘警示: {head}" + " ".join(str(x) for x in dealer_labels))
    narrative = str(result.get("market_change_narrative") or "").strip()
    if narrative:
        print(f"数据变化解读: {narrative}")
    explanation = str(result.get("retrieved_memory_explanation") or "").strip()
    if explanation:
        print(f"RAG记忆: {explanation}")


_KELLY_METHOD_LABEL = {"half_cap5": "半凯利", "quarter_cap3": "1/4凯利"}
_MARKET_LABEL = {
    "1x2": "胜平负",
    "ah": "亚盘",
    "over_under": "大小球",
    "top2": "Top2比分",
    "top3": "Top3比分",
}


def _print_betting_advice(result) -> None:
    """基于凯利仓位、市场专用标签与临场跟单建议，打印可执行的投注建议。"""
    important_alert = result.get("important_upset_alert") if isinstance(result.get("important_upset_alert"), dict) else {}
    if important_alert.get("available"):
        display = important_alert.get("display") if isinstance(important_alert.get("display"), dict) else {}
        for line in display.get("block_lines") or []:
            text = str(line).strip()
            if text:
                print(text)

    market_grade = str(result.get("market_grade") or "").strip()
    recommended_market = str(result.get("recommended_market") or "").strip()
    secondary_markets = [
        str(item).strip()
        for item in (result.get("recommended_secondary_markets") or [])
        if str(item).strip()
    ]
    market_caution = bool(result.get("market_caution"))
    market_avoid = bool(result.get("market_avoid"))
    market_note = str(result.get("market_note") or "").strip()

    if market_grade or recommended_market or secondary_markets or market_caution or market_avoid or market_note:
        parts = []
        if market_grade:
            parts.append(f"{market_grade}级")
        if recommended_market:
            parts.append(f"主推【{_MARKET_LABEL.get(recommended_market, recommended_market)}】")
        if secondary_markets:
            parts.append(
                "次选【" + "/".join(_MARKET_LABEL.get(item, item) for item in secondary_markets) + "】"
            )
        if market_avoid:
            parts.append("建议回避")
        elif market_caution:
            parts.append("谨慎")
        if parts:
            print("市场建议: " + " · ".join(parts))
        if market_note:
            print(f"市场备注: {market_note}")
        if market_avoid:
            print("投注建议: 回避（命中市场过滤规则，建议不下注）")
            advice = str(result.get("live_betting_advice") or "").strip()
            if advice:
                print(f"临场跟单: {advice}")
            return
        if recommended_market and recommended_market != "1x2":
            print(
                f"投注提示: 当前主推市场为【{_MARKET_LABEL.get(recommended_market, recommended_market)}】；"
                "下方凯利仓位仅基于胜平负赔率测算，供参考。"
            )

    staking = result.get("staking") if isinstance(result.get("staking"), dict) else {}
    kelly = staking.get("kelly") if isinstance(staking.get("kelly"), dict) else {}
    if not kelly.get("available"):
        reason = str(kelly.get("reason") or kelly.get("error") or "缺有效盘口赔率").strip()
        print(f"投注建议: 暂无（{reason}）")
        advice = str(result.get("live_betting_advice") or "").strip()
        if advice:
            print(f"临场跟单: {advice}")
        return

    recommended = kelly.get("recommended") if isinstance(kelly.get("recommended"), dict) else {}
    outcome = str(recommended.get("outcome") or "").strip()
    fraction = recommended.get("fraction")
    if outcome and isinstance(fraction, (int, float)) and fraction > 0:
        odds = kelly.get("odds") if isinstance(kelly.get("odds"), dict) else {}
        odds_key = {"主胜": "home", "平局": "draw", "客胜": "away"}.get(outcome)
        odds_val = odds.get(odds_key) if odds_key else None
        odds_text = f" @{float(odds_val):.2f}" if isinstance(odds_val, (int, float)) else ""
        method = _KELLY_METHOD_LABEL.get(str(recommended.get("method") or ""), "凯利")
        prefix = "投注建议: 谨慎推荐" if market_caution and not market_avoid else "投注建议: 推荐"
        print(f"{prefix}【{outcome}】{odds_text} · {method}仓位 {float(fraction):.1%}（按本金占比）")
    else:
        print("投注建议: 观望（无正期望投注机会，建议不下注）")

    advice = str(result.get("live_betting_advice") or "").strip()
    if advice:
        print(f"临场跟单: {advice}")


def _print_tri_axis(tri) -> None:
    """影子层：三轴(方向/大小球/操盘)一致性诊断。仅展示，不参与概率。"""
    if not isinstance(tri, dict) or not tri.get("available"):
        return
    lean_cn = {'home_win': '主胜', 'draw': '平局', 'away_win': '客胜', 'over': '大球', 'under': '小球', 'neutral': '中性·不下注'}
    verdict_cn = {'deceptive': '诱导', 'genuine': '真实', 'neutral': '中性'}
    parts = []
    da = tri.get("direction_axis")
    if isinstance(da, dict):
        parts.append(f"方向→{lean_cn.get(da.get('lean'), da.get('lean'))}({da.get('prob', 0):.0%})")
    oa = tri.get("ou_axis")
    if isinstance(oa, dict):
        parts.append(f"大小球→{lean_cn.get(oa.get('lean'), oa.get('lean'))}")
    pa = tri.get("operation_axis")
    if isinstance(pa, dict):
        parts.append(f"操盘→{verdict_cn.get(pa.get('verdict'), pa.get('verdict'))}")
    md = tri.get("market_drift")
    if isinstance(md, dict):
        fav = lean_cn.get(md.get('favorite_side'), md.get('favorite_side'))
        conf = md.get('drift_confidence')
        conf_cn = {'high': '共振', 'low': '孤证', 'n/a': ''}.get(conf, conf or '')
        suffix = f"·{conf_cn}" if conf_cn else ""
        if md.get('favorite_drifting_out'):
            parts.append(f"临场→{fav}走冷({md.get('drift', 0):+.3f}{suffix})")
        elif md.get('favorite_steaming_in'):
            parts.append(f"临场→{fav}进场({md.get('drift', 0):+.3f}{suffix})")
    agree_cn = {'aligned_attacking': '三轴共振(看好进攻方)', 'divergent': '三轴背离', 'mixed': '部分一致'}
    tag = agree_cn.get(tri.get("agreement"), tri.get("agreement") or "")
    print(f"三轴一致性[{tag}]: {' | '.join(parts)}")
    note = str(tri.get("note") or "").strip()
    if note:
        print(f"  └ {note}")
    verdict = str(tri.get("verdict_summary") or "").strip()
    if verdict:
        print(f"  综合研判: {verdict}")


def _print_total_goals(total_goals, over_under) -> None:
    """主展示：最可能总进球数（含累积大球概率）。优于单点比分，避免泊松 top-score 偏小误导。"""
    if not isinstance(total_goals, dict) or not total_goals.get("available"):
        return
    top_totals = total_goals.get("top_totals")
    if not isinstance(top_totals, list) or not top_totals:
        return
    parts = []
    for item in top_totals:
        if isinstance(item, dict) and item.get("total") is not None:
            try:
                parts.append(f"{item['total']}球 ({float(item.get('prob') or 0.0):.1%})")
            except (TypeError, ValueError):
                parts.append(f"{item['total']}球")
    if not parts:
        return
    print(f"最可能总进球: {' / '.join(parts)}")
    buckets = total_goals.get("buckets")
    if isinstance(buckets, dict):
        def _cum_at_least(threshold: int) -> float:
            acc = 0.0
            for key, val in buckets.items():
                base = key[:-1] if key.endswith("+") else key
                try:
                    if int(base) >= threshold:
                        acc += float(val)
                except (TypeError, ValueError):
                    continue
            return acc
        print(f"  累积大球: P(≥3球) {_cum_at_least(3):.1%} | P(≥4球) {_cum_at_least(4):.1%}")


def _print_top_scores(top_scores) -> None:
    if not isinstance(top_scores, list) or not top_scores:
        return
    parts = []
    for item in top_scores:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            score, conf = item[0], item[1]
            try:
                parts.append(f"{score} ({float(conf):.1%})")
            except (TypeError, ValueError):
                parts.append(str(score))
        elif item:
            parts.append(str(item))
    if parts:
        print(f"比分参考 (次要, Top {len(parts)}): {' / '.join(parts)}")


def run_openclaw_predict_fourteen_issue(args):
    def _execute():
        from domain.fourteen_issue_prediction import analyze_issue

        issue = str(getattr(args, "issue", "") or "").strip()
        if not issue:
            raise ValueError("14场赛事预测必须传 --issue，例如 26082")
        if getattr(args, "issue_trial_resume", False) and not getattr(args, "issue_market_trial", False):
            raise ValueError("--issue-trial-resume 必须与 --issue-market-trial 配合使用")
        if bool(getattr(args, "issue_market_trial", False)):
            if getattr(args, "issue_source", "sfc") != "sfc" or getattr(args, "no_refresh_odds", False):
                raise ValueError("14场授权盘口试运行必须使用sfc专页并刷新最新三盘")
            from domain.fourteen_market_trial import analyze_authorized_issue
            return analyze_authorized_issue(
                base_dir=EUROPE_LEAGUES_ROOT, issue=issue,
                output_path=getattr(args, "issue_output", "") or "",
                write_output=not bool(getattr(args, "no_write", False)),
                resume=bool(getattr(args, "issue_trial_resume", False)),
            )
        if bool(getattr(args, "no_refresh_odds", False)):
            print("⚠️ --no-refresh-odds 仅限调试/离线回归：复用本地缓存，不能作为最新预测依据。")
        return analyze_issue(
            base_dir=EUROPE_LEAGUES_ROOT,
            issue=issue,
            source=getattr(args, "issue_source", "sfc") or "sfc",
            notice_url=getattr(args, "issue_notice_url", "") or "",
            output_path=getattr(args, "issue_output", "") or "",
            force_refresh_odds=not bool(getattr(args, "no_refresh_odds", False)),
            okooo_driver=getattr(args, "okooo_driver", "local-chrome"),
            okooo_headed=bool(getattr(args, "okooo_headed", False)),
            write_output=not bool(getattr(args, "no_write", False)),
        )

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("predict-fourteen-issue", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    result = _execute()
    print(f"第{result['issue']}期 14场预测状态: {result.get('state', 'complete')}")
    print(f"总场次: {result['match_count']}")
    print(f"成功: {result['success_count']}  阻断: {result['blocked_count']}  失败: {result['error_count']}")
    if result.get("output_path"):
        print(f"输出文件: {result['output_path']}")


def run_openclaw_collect_data(args):
    def _execute():
        from collectors.sporttery import DataCollector

        if is_reference_only_league_request(args.league):
            raise ValueError("友谊赛入口不支持 collect-data；请使用 predict-match 并显式提供上下文或 match_id。")
        collector = DataCollector()
        league_code = normalize_formal_league_code(args.league)
        matches = asyncio.run(collector.collect_league_data(league_code, args.date, use_cache=not args.no_cache))
        return {
            "league": league_code,
            "date": args.date,
            "count": len(matches),
            "matches": [serialize_match_data(match) for match in matches],
            "use_cache": not args.no_cache,
            "runtime_profile": get_command_runtime_profile("collect-data"),
        }

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("collect-data", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    result = _execute()
    print(f"已收集 {result['league']} {result['date']} 比赛 {result['count']} 场")
    for match in result["matches"]:
        print(f"- {match['match_time']} {match['home_team']} vs {match['away_team']} [{match['status']}]")


def run_openclaw_pending_results(args):
    def _execute():
        from result_manager import ResultManager

        manager = ResultManager()
        return {
            "matches": manager.get_pending_matches(days_back=args.days_back),
            "runtime_profile": get_command_runtime_profile("pending-results"),
        }

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("pending-results", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    pending = _execute()
    print(f"待更新结果比赛: {len(pending['matches'])} 场")
    for item in pending["matches"]:
        print(f"- {item['match_date']} {item['home_team']} vs {item['away_team']}")


def run_openclaw_save_result(args):
    def _execute():
        from result_manager import ResultManager

        manager = ResultManager()
        result = manager.save_result(
            args.match_id,
            args.home_score,
            args.away_score,
            force=bool(getattr(args, "force", False)),
        )
        if isinstance(result, dict):
            result.setdefault("runtime_profile", get_command_runtime_profile("save-result"))
        return result

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("save-result", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    result = _execute()
    print(f"已保存比分: {result['home_team']} {result['actual_score']} {result['away_team']}")


def run_openclaw_auto_sync_results(args):
    def _execute():
        from runtime.result_sync import sync_due_prediction_results, _run_upset_density_monitor

        result = sync_due_prediction_results(limit=args.limit)
        result["runtime_profile"] = get_command_runtime_profile("auto-sync-results")
        _run_upset_density_monitor(result)
        return result

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("auto-sync-results", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    report = _execute()
    print(f"到期任务: {report['due_count']} 场")
    print(f"成功更新: {report['updated_count']} 场")
    for item in report["updates"]:
        if item.get("updated"):
            print(f"- 已同步: {item.get('home_team')} vs {item.get('away_team')} -> {item.get('actual_score')}")
        else:
            print(f"- 未更新: {item.get('match_id')} ({item.get('reason')})")
    density = report.get("upset_density")
    if density:
        flag = "⚠ 告警" if density.get("alert") else "✓ 正常"
        print(
            f"冷门密度监控: z={density['z']} "
            f"(实际命中 {density['hits']}/{density['n']}, 期望 {density['expected_hits']}) [{flag}]"
        )


def run_openclaw_result_sync_daemon(args):
    def _execute():
        from runtime.result_sync import run_result_sync_daemon

        result = run_result_sync_daemon(
            interval_minutes=args.interval_minutes,
            max_cycles=args.max_cycles,
        )
        result["runtime_profile"] = get_command_runtime_profile("result-sync-daemon")
        return result

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("result-sync-daemon", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    report = _execute()
    print(json.dumps(report, ensure_ascii=False, indent=2))


def _load_or_refresh_accuracy_stats(*, refresh: bool = False):
    from result_manager import ResultManager

    manager = ResultManager()
    if refresh:
        return manager.update_accuracy_stats()
    result = manager.accuracy_store.load()
    if not result:
        result = manager.update_accuracy_stats()
    return result


def run_openclaw_replay_accuracy(args):
    """A new output directory is required; immutable prediction archives are never rewritten."""
    import subprocess
    from pathlib import Path

    def execute():
        output = Path(args.output).resolve()
        subprocess.run([
            sys.executable, "-B", str(Path(EUROPE_LEAGUES_ROOT)/"scripts/replay_latest_accuracy.py"),
            "--inputs", str(Path(args.inputs).resolve()), "--output", str(output),
            "--disable-model", getattr(args, "disable_model", ""),
            "--disable-source", getattr(args, "disable_source", ""),
            *(["--candidate-arbitration"] if getattr(args, "candidate_arbitration", False) else []),
        ], check=True, stdout=subprocess.PIPE if args.json else None,
            stderr=subprocess.PIPE if args.json else None, text=True)
        return json.loads((output/"metrics.json").read_text())

    if args.json:
        result, stdout, stderr = run_quietly(execute)
        emit_response(build_json_result("replay-latest-accuracy", result, stdout, stderr), as_json=True)
    else:
        execute()


def run_openclaw_accuracy(args):
    def _execute():
        if getattr(args, "diagnostics", False):
            from result_manager import ResultManager
            from domain.prediction_evidence import build_diagnostics
            manager = ResultManager()
            return build_diagnostics(
                manager._build_unified_prediction_samples(
                    days=0 if getattr(args, "as_of_date", None) else 30
                ),
                as_of_date=getattr(args, "as_of_date", None),
            )
        if getattr(args, "historical", False):
            result = _load_or_refresh_accuracy_stats(refresh=bool(args.refresh))
            result["evaluation_mode"] = "historical_mixed_versions"
        else:
            from runtime.latest_accuracy import LatestAccuracyView
            result = LatestAccuracyView().report()
        if isinstance(result, dict):
            result.setdefault("runtime_profile", get_command_runtime_profile("accuracy"))
        return result

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("accuracy", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    stats = _execute()
    if getattr(args, "diagnostics", False):
        emit_response(stats)
        return
    overall = stats["overall"]
    print(f"统计口径: {stats.get('evaluation_mode', 'historical_mixed_versions')}")
    if stats.get("date_range"):
        print(f"比赛范围: {' 至 '.join(stats['date_range'])}；三盘阻断 {stats['blocked_count']} 场")
    print(f"总体准确率: {overall['win_accuracy']}% ({overall['correct_predictions']}/{overall['total_predictions']})")
    if overall.get('total_ou_predictions', 0):
        print(f"统一大小球准确率: {overall.get('ou_accuracy', 0)}% ({overall.get('correct_ou_predictions', 0)}/{overall['total_ou_predictions']})")
    else:
        print("统一大小球准确率: 暂无可行动结算样本")
    reanalysis_report = stats.get("reanalysis_report") or {}
    replay_overall = reanalysis_report.get("overall") if isinstance(reanalysis_report, dict) else {}
    replay_by_league = reanalysis_report.get("by_league") if isinstance(reanalysis_report, dict) else {}
    replay_delta = reanalysis_report.get("delta_summary") if isinstance(reanalysis_report, dict) else {}
    if reanalysis_report.get("available") and isinstance(replay_overall, dict) and replay_overall:
        print(
            f"当前模型重放胜平负准确率: {replay_overall.get('win_accuracy', 0)}% "
            f"({replay_overall.get('correct_predictions', 0)}/{replay_overall.get('total_predictions', 0)})"
        )
        if isinstance(replay_delta, dict) and replay_delta:
            print(
                f"  基线对比: {replay_delta.get('baseline_win_accuracy', 0)}% -> {replay_delta.get('replay_win_accuracy', 0)}% "
                f"({replay_delta.get('win_accuracy_delta', 0):+}pt)"
            )
        if isinstance(replay_by_league, dict) and replay_by_league:
            top_improvements = replay_delta.get("top_win_accuracy_improvements") if isinstance(replay_delta, dict) else []
            if isinstance(top_improvements, list) and top_improvements:
                for item in top_improvements[:5]:
                    print(
                        f"  - {item.get('league')}: {item.get('baseline_win_accuracy', 0)}% -> {item.get('replay_win_accuracy', 0)}% "
                        f"({item.get('win_accuracy_delta', 0):+}pt)"
                    )
            else:
                for league_code, payload in list(replay_by_league.items())[:5]:
                    print(
                        f"  - {league_code}: {payload.get('win_accuracy', 0)}% "
                        f"({payload.get('correct_predictions', 0)}/{payload.get('total_predictions', 0)})"
                    )
    ou_report = stats.get("over_under_report") or {}
    by_line_source = ou_report.get("by_line_source") or {}
    if by_line_source:
        print("大小球分层:")
        for source_name, payload in list(by_line_source.items())[:5]:
            print(
                f"  - {source_name}: {payload.get('hit_rate', 0)}% "
                f"({payload.get('hit_count', 0)}/{payload.get('sample_count', 0)})"
            )


def run_openclaw_apply_reanalysis(args):
    def _execute():
        from result_manager import ResultManager

        manager = ResultManager()
        result = manager.apply_reanalysis_predictions(
            league=str(getattr(args, "league", "") or "").strip(),
            input_path=str(getattr(args, "input", "") or "").strip(),
            match_ids=list(getattr(args, "match_id", []) or []),
            only_improved=bool(getattr(args, "only_improved", False)),
            dry_run=bool(getattr(args, "dry_run", False)),
            refresh_accuracy=bool(getattr(args, "refresh_accuracy", False)),
        )
        if isinstance(result, dict):
            result.setdefault("runtime_profile", get_command_runtime_profile("apply-reanalysis"))
        return result

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("apply-reanalysis", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    result = _execute()
    print(f"replay apply: applied={result.get('applied_count', 0)} skipped={result.get('skipped_count', 0)}")


def run_openclaw_rag_replay_eval(args):
    def _execute():
        from result_manager import ResultManager

        manager = ResultManager()
        result = manager.evaluate_rag_replay(
            league=str(getattr(args, "league", "") or "").strip(),
            since=str(getattr(args, "since", "") or "").strip(),
            until=str(getattr(args, "until", "") or "").strip(),
            limit=int(getattr(args, "limit", 0) or 0),
            match_ids=list(getattr(args, "match_id", []) or []),
            include_matches=bool(getattr(args, "include_matches", False)),
            sample_source=str(getattr(args, "sample_source", "auto") or "auto").strip(),
            strict=bool(getattr(args, "strict", False)),
        )
        if isinstance(result, dict):
            result.setdefault("runtime_profile", get_command_runtime_profile("rag-replay-eval"))
        return result

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("rag-replay-eval", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    report = _execute()
    overall = report.get("overall") if isinstance(report, dict) else {}
    print(
        "rag replay eval: "
        f"samples={overall.get('sample_count', 0)} "
        f"replayed={overall.get('replayed_count', 0)} "
        f"skipped={overall.get('skipped_count', 0)} "
        f"changed={overall.get('decision_changed_count', 0)}"
    )


def run_openclaw_rag_rebuild(args):
    def _execute():
        from domain.rag import HybridRAGService

        service = HybridRAGService(EUROPE_LEAGUES_ROOT)
        result = service.refresh(limit=getattr(args, "limit", 200))
        return {
            "rag_mode": result.get("rag_mode"),
            "case_count": result.get("case_count"),
            "registry": result.get("registry", {}),
            "runtime_profile": get_command_runtime_profile("rag-rebuild"),
        }

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("rag-rebuild", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    report = _execute()
    print(json.dumps(report, ensure_ascii=False, indent=2))


def run_openclaw_build_season_master_review(args):
    def _execute():
        result = {
            "sync": None,
            "rag": None,
        }

        if not getattr(args, "skip_sync", False):
            from result_manager import ResultManager
            from runtime.result_sync import sync_due_prediction_results

            manager = ResultManager()
            pending_before = manager.get_pending_matches(days_back=args.days_back)
            sync_report = sync_due_prediction_results(limit=args.limit)
            pending_after = manager.get_pending_matches(days_back=args.days_back)
            accuracy_stats = manager.update_accuracy_stats()
            memory_reconcile = manager.reconcile_memory_pending_entries(days_back=args.days_back)

            memory_file = args.memory_file or os.path.join(PROJECT_ROOT, "MEMORY.md")
            with open(memory_file, "r", encoding="utf-8") as handle:
                memory_text = handle.read()
            completed_entries = _extract_prediction_memory_completed_entries(memory_text)
            review_summary = _build_memory_review_summary(completed_entries, sample_limit=args.review_sample_limit)
            upset_sync = manager.sync_upset_cases_from_review_entries(review_summary.get("parsed_entries", []))
            if not args.no_write_review:
                _update_memory_review_section(memory_file, review_summary["markdown"])

            result["sync"] = {
                "pending_before_count": len(pending_before),
                "pending_after_count": len(pending_after),
                "updated_count": max(0, len(pending_before) - len(pending_after)),
                "remaining_pending": pending_after,
                "auto_sync": sync_report,
                "accuracy": accuracy_stats.get("overall", {}),
                "review": {
                    "memory_file": memory_file,
                    "written": not args.no_write_review,
                    "sample_count": review_summary["sample_count"],
                    "win_hits": review_summary.get("win_hits", 0),
                    "score_hits": review_summary.get("score_hits", 0),
                    "score_candidates": review_summary.get("score_candidates", 0),
                    "ou_hits": review_summary.get("ou_hits", 0),
                    "ou_candidates": review_summary.get("ou_candidates", 0),
                },
                "upset_sync": upset_sync,
                "memory_reconcile": memory_reconcile,
            }

        if not getattr(args, "skip_rag", False):
            from domain.rag import HybridRAGService

            service = HybridRAGService(EUROPE_LEAGUES_ROOT)
            rag_result = service.refresh(limit=getattr(args, "rag_limit", 300))
            result["rag"] = {
                "rag_mode": rag_result.get("rag_mode"),
                "case_count": rag_result.get("case_count"),
                "registry": rag_result.get("registry", {}),
            }

        from scripts.build_recent_five_leagues_review import build_recent_five_leagues_review
        from scripts.build_season_master_review import build_season_master_review

        recent_review = build_recent_five_leagues_review(
            base_dir=EUROPE_LEAGUES_ROOT,
            recent_days=args.recent_days,
            output_path=getattr(args, "recent_review_output", "") or None,
        )
        season_review = build_season_master_review(
            base_dir=EUROPE_LEAGUES_ROOT,
            season=args.season,
            recent_days=args.recent_days,
            batch_label=getattr(args, "batch_label", "") or None,
            master_output_path=getattr(args, "master_output_path", "") or None,
            recent_review_path=recent_review["output_path"],
        )
        return {
            **result,
            "recent_review": {
                "output_path": recent_review["output_path"],
                "window_start": recent_review["window_start"],
                "window_end": recent_review["window_end"],
                "completed_match_count": recent_review["completed_match_count"],
                "prediction_count": recent_review["prediction_count"],
                "league_sections": recent_review["league_sections"],
            },
            "season_review": season_review,
            "runtime_profile": get_command_runtime_profile("build-season-master-review"),
        }

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("build-season-master-review", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    report = _execute()
    season_review = report["season_review"]
    print(f"赛季主文档: {season_review['output_path']}")
    print(f"窗口: {season_review['window_start']} -> {season_review['window_end']}")
    print(f"批次: {season_review['batch_heading']} ({season_review['action']})")
    print(f"已完赛样本: {season_review['completed_match_count']} 场")
    print(f"可复盘预测样本: {season_review['prediction_count']} 场")


def run_openclaw_rag_diagnose(args):
    def _execute():
        from domain.rag import HybridRAGService

        service = HybridRAGService(EUROPE_LEAGUES_ROOT)
        result = service.diagnose(limit=getattr(args, "limit", 200))
        result["runtime_profile"] = get_command_runtime_profile("rag-diagnose")
        return result

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("rag-diagnose", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    report = _execute()
    print(json.dumps(report, ensure_ascii=False, indent=2))


def run_openclaw_sync_memory_rag(args):
    def _execute():
        from pathlib import Path

        from scripts.sync_memory_rag_explanations import sync_memory_rag_explanations

        result = sync_memory_rag_explanations(
            base_dir=EUROPE_LEAGUES_ROOT,
            memory_path=Path(getattr(args, "memory_file", "") or os.path.join(PROJECT_ROOT, "MEMORY.md")).resolve(),
            dry_run=bool(getattr(args, "dry_run", False)),
        )
        result["runtime_profile"] = get_command_runtime_profile("sync-memory-rag")
        return result

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("sync-memory-rag", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    report = _execute()
    print(f"目标条目: {report['targets_with_explanation']}")
    print(f"命中记录: {report['matched_entries']}")
    print(f"更新记录: {report['updated_entries']}")
    print(f"已变更: {'是' if report['changed'] else '否'}")
    print(f"MEMORY 文件: {report['memory_file']}")
    print(f"模式: {'dry-run' if report['dry_run'] else 'write'}")


def run_openclaw_purge_nonreal_data(args):
    def _execute():
        from pathlib import Path

        from scripts.purge_nonreal_data import purge_nonreal_data

        result = purge_nonreal_data(
            base_dir=Path(EUROPE_LEAGUES_ROOT).resolve(),
            memory_path=Path(getattr(args, "memory_file", "") or os.path.join(PROJECT_ROOT, "MEMORY.md")).resolve(),
            confirm=bool(getattr(args, "yes", False)),
            sample_limit=int(getattr(args, "sample_limit", 100)),
            rag_limit=int(getattr(args, "rag_limit", 200)),
            refresh_accuracy=not bool(getattr(args, "no_refresh_accuracy", False)),
        )
        result["runtime_profile"] = get_command_runtime_profile("purge-nonreal-data")
        return result

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("purge-nonreal-data", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    report = _execute()
    summary = report.get("scan", {}).get("summary", {})
    print(f"扫描结果: MEMORY {summary.get('memory_blocks', 0)} 条 | archive {summary.get('archive_records', 0)} 条 | "
          f"registry {summary.get('registry_records', 0)} 条 | snapshots {summary.get('snapshot_files', 0)} 个 | "
          f"schedules {summary.get('schedule_files', 0)} 个")
    if not report.get("confirmed"):
        print(report.get("message") or "当前为预览模式。")
        return
    removed = report.get("removed", {})
    print(f"已清理: MEMORY {removed.get('memory_blocks', 0)} 条 | archive {removed.get('archive_records', 0)} 条 | "
          f"registry {removed.get('registry_records', 0)} 条 | snapshots {removed.get('snapshot_files', 0)} 个 | "
          f"schedules {removed.get('schedule_files', 0)} 个")
    rebuild = report.get("rebuild") or {}
    rag_rebuild = rebuild.get("rag_rebuild") or {}
    print(
        f"已重建: memory_samples={((rebuild.get('memory_samples') or {}).get('completed_samples', 0))} | "
        f"rag_cases={rag_rebuild.get('case_count', 0)} | "
        f"accuracy_refreshed={'是' if rebuild.get('accuracy_refresh') is not None else '否'}"
    )


def run_openclaw_health_check(args):
    def _execute():
        report = {
            "cwd": os.getcwd(),
            "python": sys.version.split()[0],
            "timestamp": datetime.now().isoformat(),
        }

        from result_manager import ResultManager
        from collectors.sporttery import DataCollector
        from domain.predictor import LEAGUE_CONFIG

        manager = ResultManager()
        collector = DataCollector()
        driver_status = get_okooo_driver_status()
        report["accuracy_file_exists"] = os.path.exists(manager.accuracy_file)
        report["browser_use_available"] = collector.browser_use_available
        report["browser_use_python_module_available"] = bool(driver_status["browser-use"]["module_available"])
        report["browser_use_cli_available"] = bool(driver_status["browser-use"]["cli_available"])
        report["local_chrome_available"] = bool(driver_status["local-chrome"]["available"])
        report["preferred_okooo_driver"] = "local-chrome"
        report["league_codes"] = list(LEAGUE_CONFIG.keys())
        report["scrapers"] = [scraper.name for scraper in collector.scrapers]
        report["openclaw_dependency_report"] = get_openclaw_dependency_report()
        if not driver_status["local-chrome"]["available"]:
            report["recommended_action"] = {
                "owner": "local-chrome",
                "reason": f"local-chrome 不可用：{driver_status['local-chrome']['reason']}；当前正式预测链默认依赖 local-chrome",
                "install_command": "请先安装/修复本机 Google Chrome，并确认远程调试可用",
            }
        if driver_status["local-chrome"]["available"]:
            report["driver_hint"] = "已检测到 local-chrome 可用，主预测链默认优先走 local-chrome 以减少等待时间"
        report["runtime_profile"] = get_command_runtime_profile("health-check")
        return report

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("health-check", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    report = _execute()
    print(json.dumps(report, ensure_ascii=False, indent=2))


def run_openclaw_refresh_repo_docs(args):
    def _execute():
        from scripts.refresh_repo_docs import refresh_repo_docs

        payload = refresh_repo_docs(
            repo_root=Path(EUROPE_LEAGUES_ROOT).resolve(),
            season=getattr(args, "season", current_season()),
            recent_days=int(getattr(args, "recent_days", 7)),
            full=bool(getattr(args, "full", False)),
            update_skill_docs=not bool(getattr(args, "skip_skill_docs", False)),
            run_tests=not bool(getattr(args, "skip_tests", False)),
        )
        payload["runtime_profile"] = get_command_runtime_profile("refresh-repo-docs")
        return payload

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("refresh-repo-docs", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    report = _execute()
    print(json.dumps(report, ensure_ascii=False, indent=2))


def run_openclaw_migrate_archive(args):
    def _execute():
        from result_manager import ResultManager

        manager = ResultManager()
        return manager.migrate_prediction_archive_runtime_profiles()

    if args.json:
        result, captured_stdout, captured_stderr = run_quietly(_execute)
        emit_response(
            build_json_result("migrate-archive", result, captured_stdout, captured_stderr),
            as_json=True,
        )
        return

    report = _execute()
    print(json.dumps(report, ensure_ascii=False, indent=2))


def run_openclaw_setup_guide(args):
    payload = {
        "project_root": PROJECT_ROOT,
        "venv_path": os.path.join(PROJECT_ROOT, ".venv"),
        "dependency_report": get_openclaw_dependency_report(),
        "next_command": "cd /Users/bytedance/trae_projects/europe_leagues && python3 prediction_system.py health-check --json",
    }
    emit_response(build_json_result("setup-openclaw", payload), as_json=args.json)


def run_harness_list(args):
    from harness import list_pipelines

    payload = list_pipelines()
    if args.json:
        emit_response(
            build_json_result(
                "harness-list",
                payload,
                runtime_profile=get_command_runtime_profile("harness-list"),
            ),
            as_json=True,
        )
        return

    print("可用 Harness Pipelines:")
    for item in payload:
        print(f"- {item['name']}: {item['description']}")


def run_harness_pipeline(args):
    from harness import build_pipeline

    analysis_context = load_analysis_context_file(getattr(args, "context_file", ""))

    inputs = {
        "league": getattr(args, "league", ""),
        "date": getattr(args, "date", ""),
        "home_team": getattr(args, "home_team", ""),
        "away_team": getattr(args, "away_team", ""),
        "match_id": getattr(args, "match_id", ""),
        "match_time": getattr(args, "match_time", ""),
        "league_hint": getattr(args, "league_hint", ""),
        "okooo_driver": getattr(args, "okooo_driver", "local-chrome"),
        "okooo_headed": bool(getattr(args, "okooo_headed", False)),
        "no_refresh_odds": bool(getattr(args, "no_refresh_odds", False)),
        "no_cache": bool(getattr(args, "no_cache", False)),
        "no_write": bool(getattr(args, "no_write", False)),
        "analysis_context": analysis_context,
        "home_score": getattr(args, "home_score", None),
        "away_score": getattr(args, "away_score", None),
        "force": bool(getattr(args, "force", False)),
        "refresh": bool(getattr(args, "refresh", False)),
    }
    pipeline = build_pipeline(args.pipeline)
    result = pipeline.execute(inputs)

    if args.json:
        emit_response(
            build_json_result(
                "harness-run",
                result,
                success=bool(result.get("success", False)),
                runtime_profile=result.get("runtime_profile") or get_command_runtime_profile("harness-run"),
            ),
            as_json=True,
        )
        return

    print(f"Pipeline: {result['pipeline']}")
    print(f"状态: {result['status']}")
    if result["error"]:
        print(f"错误: {result['error']}")
    for stage in result["stages"]:
        print(f"- {stage['stage']}: {stage['status']}")


def run_candidate_evaluate(args):
    from domain.candidate_commands import execute_candidate_action, load_candidate_request
    try:
        request = load_candidate_request(EUROPE_LEAGUES_ROOT, args.request) if args.request else None
        result, _, _ = run_quietly(
            lambda: execute_candidate_action(EUROPE_LEAGUES_ROOT, args.action, request))
        success = result.get("status") != "BLOCKED"
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
        success = False
        result = {"status": "BLOCKED", "mode": "CANDIDATE_FROZEN", "scope": "internal",
                  "reasons": [str(exc)], "stake_fraction": 0, "production_delivery": False,
                  "model_activation_created": False}
    emit_response(build_json_result("candidate-evaluate", result, success=success), as_json=args.json)


def build_parser():
    parser = argparse.ArgumentParser(
        description="足球比赛预测系统",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
常用示例:
  %(prog)s predict-match --league la_liga --home-team 巴塞罗那 --away-team 皇家马德里 --date 2026-05-11 --json
  %(prog)s predict-fourteen-issue --issue 26082 --json
  %(prog)s collect-data --league la_liga --date 2026-05-11 --json
  %(prog)s pending-results --days-back 14 --json
  %(prog)s save-result --match-id la_liga_20260511_巴塞罗那_皇家马德里 --home-score 2 --away-score 1 --json
  %(prog)s accuracy --refresh --json
  %(prog)s sync-pending-results-review --days-back 30 --limit 20 --json
  %(prog)s purge-nonreal-data --yes --json
  %(prog)s setup-openclaw --json
        """,
    )

    subparsers = parser.add_subparsers(title="子命令", dest="command")

    parser_list = subparsers.add_parser("list-leagues", help="列出联赛，适合自动化调用")
    add_json_flag(parser_list)

    parser_candidate = subparsers.add_parser("candidate-evaluate", help="内部候选预注册、冻结、验收及只读覆盖查询")
    parser_candidate.add_argument("--action", choices=("register", "freeze", "run", "certify", "status"), required=True)
    parser_candidate.add_argument("--request", default="", help="项目内JSON请求文件；status不接受请求")
    add_json_flag(parser_candidate)

    parser_predict_match = subparsers.add_parser("predict-match", help="预测单场比赛")
    parser_predict_match.add_argument("--league", required=True, help="联赛代码")
    parser_predict_match.add_argument("--home-team", required=True, help="主队名称")
    parser_predict_match.add_argument("--away-team", required=True, help="客队名称")
    parser_predict_match.add_argument("--date", required=True, help="比赛日期 YYYY-MM-DD")
    parser_predict_match.add_argument("--match-id", default="", help="澳客 MatchID（可选；不传则自动搜索）")
    parser_predict_match.add_argument("--league-hint", default="", help="澳客联赛提示（可选，例如 西甲/英超）")
    parser_predict_match.add_argument("--okooo-driver", default="local-chrome", help="刷新澳客快照的 driver（默认 local-chrome；browser-use 仅显式调试时使用）")
    parser_predict_match.add_argument("--okooo-headed", action="store_true", help="browser-use 以有头模式运行（仅显式指定 browser-use 时生效）")
    parser_predict_match.add_argument("--time", dest="match_time", default="", help="比赛时间 HH:MM（用于赛程精准定位）")
    parser_predict_match.add_argument("--context-file", default="", help="补充信息 JSON 文件（战术/战意/首发/临场等）")
    parser_predict_match.add_argument("--no-write", action="store_true", help="只输出预测结果，不写入 MEMORY.md/归档")
    add_json_flag(parser_predict_match)

    parser_predict_fourteen = subparsers.add_parser("predict-fourteen-issue", help="按传统足彩期号预测 14 场赛事")
    parser_predict_fourteen.add_argument("--issue", required=True, help="传统足彩 14 场期号，例如 26082")
    parser_predict_fourteen.add_argument(
        "--issue-source",
        choices=["sfc", "notice"],
        default="sfc",
        help="14 场固定场次来源：sfc=澳客14场专页(默认,带MatchID直取)；notice=体彩公告回退(按联赛名导航)",
    )
    parser_predict_fourteen.add_argument("--issue-notice-url", default="", help="可选：传统足彩公告 URL；不传则自动抓最新期次公告")
    parser_predict_fourteen.add_argument("--issue-output", default="", help="可选：14 场预测 markdown 输出路径")
    parser_predict_fourteen.add_argument("--issue-market-trial", action="store_true", help="用户授权的本期三盘盘口模型试运行；不授予生产模型资格，强制刷新，保留数据与开球核验")
    parser_predict_fourteen.add_argument("--issue-trial-resume", action="store_true", help="仅用于盘口试运行断点恢复；复核冻结证据后复用已完成场次，不代表最新刷新")
    parser_predict_fourteen.add_argument("--okooo-driver", default="local-chrome", help="抓取澳客快照的 driver（默认 local-chrome）")
    parser_predict_fourteen.add_argument("--okooo-headed", action="store_true", help="是否有头运行（仅 browser-use 生效）")
    parser_predict_fourteen.add_argument("--no-refresh-odds", action="store_true", help="仅调试/离线回归：不主动刷新澳客实时赔率，不能作为最新预测依据")
    parser_predict_fourteen.add_argument("--no-write", action="store_true", help="只输出预测结果，不写出 markdown")
    add_json_flag(parser_predict_fourteen)

    parser_collect = subparsers.add_parser("collect-data", help="抓取或降级采集比赛数据")
    parser_collect.add_argument("--league", required=True, help="联赛代码")
    parser_collect.add_argument("--date", required=True, help="比赛日期 YYYY-MM-DD")
    parser_collect.add_argument("--no-cache", action="store_true", help="跳过缓存")
    add_json_flag(parser_collect)

    parser_pending = subparsers.add_parser("pending-results", help="列出待更新结果的比赛")
    parser_pending.add_argument("--days-back", type=int, default=7, help="向前查询的天数")
    add_json_flag(parser_pending)

    parser_save = subparsers.add_parser("save-result", help="写入单场比赛结果")
    parser_save.add_argument("--match-id", required=True, help="比赛 ID")
    parser_save.add_argument("--home-score", required=True, type=int, help="主队进球")
    parser_save.add_argument("--away-score", required=True, type=int, help="客队进球")
    parser_save.add_argument("--force", action="store_true", help="覆盖已存在的比分并重建复盘备注")
    add_json_flag(parser_save)

    parser_auto_sync = subparsers.add_parser("auto-sync-results", help="自动同步到期的比赛结果")
    parser_auto_sync.add_argument("--limit", type=int, default=20, help="单次最多处理的到期比赛数")
    add_json_flag(parser_auto_sync)

    parser_sync_daemon = subparsers.add_parser("result-sync-daemon", help="常驻轮询并自动同步赛果")
    parser_sync_daemon.add_argument("--interval-minutes", type=int, default=10, help="轮询间隔分钟数")
    parser_sync_daemon.add_argument("--max-cycles", type=int, default=0, help="最大轮询次数，0 表示持续运行")
    add_json_flag(parser_sync_daemon)

    parser_accuracy = subparsers.add_parser("accuracy", help="获取准确率统计")
    parser_accuracy.add_argument("--historical", action="store_true", help="显式查看混合版本历史归档统计")
    parser_accuracy.add_argument("--refresh", action="store_true", help="重新读取并校验最新复算；配合 --historical 刷新历史统计")
    parser_accuracy.add_argument("--diagnostics", action="store_true", help="只读检查赛前证据、模型配对与联赛误差")
    parser_accuracy.add_argument("--as-of-date", help="诊断严格排除该日及之后的比赛（YYYY-MM-DD）")
    add_json_flag(parser_accuracy)

    parser_replay = subparsers.add_parser("replay-latest-accuracy", help="当前代码逐日隔离复算；不写回冻结预测")
    parser_replay.add_argument("--inputs", required=True, help="保留的 audited_inputs.json.gz")
    parser_replay.add_argument("--output", required=True, help="新的复算输出目录（不得已存在）")
    parser_replay.add_argument("--disable-model", default="", help="仅研究：完整链停用一个模型组件")
    parser_replay.add_argument("--disable-source", default="", help="仅研究：完整链停用一个后验来源")
    parser_replay.add_argument("--candidate-arbitration", action="store_true",
                               help="仅研究：收集候选后统一提交一次方向")
    add_json_flag(parser_replay)

    parser_direction_connect = subparsers.add_parser(
        "connect-direction-models", help="选择五联赛真实训练制品并接入预测入口；不授予发布资格")
    parser_direction_connect.add_argument(
        "--training-dir", required=True,
        type=lambda value: str(Path(value).expanduser().resolve()),
        help="训练目录；相对路径按命令启动目录解析，支持~")
    add_json_flag(parser_direction_connect)

    parser_direction_status = subparsers.add_parser(
        "direction-model-status", help="重读五联赛训练路由、实际组件及生产验收缺口")
    add_json_flag(parser_direction_status)

    parser_market_enable = subparsers.add_parser(
        "enable-league-market-model", help="冻结并启用当前143/257联赛组合的候选执行路由")
    parser_market_enable.add_argument("--cutoff", required=True, help="训练标签截止北京日期（排除当天）")
    add_json_flag(parser_market_enable)

    parser_market_status = subparsers.add_parser(
        "league-market-model-status", help="复读固定联赛组合执行路由及冻结依赖")
    add_json_flag(parser_market_status)

    parser_score_enable = subparsers.add_parser(
        "enable-league-score-model", help="冻结并切换五联赛独立比分候选路由")
    parser_score_enable.add_argument("--cutoff", required=True, help="训练标签截止北京日期（排除当天）")
    add_json_flag(parser_score_enable)
    parser_score_status = subparsers.add_parser(
        "league-score-model-status", help="复读比分配方、训练截止与资格状态")
    add_json_flag(parser_score_status)
    parser_totals_enable = subparsers.add_parser(
        "enable-league-totals-model", help="启用西甲水位、德甲校准及五联赛候选自动交付")
    parser_totals_enable.add_argument("--cutoff", required=True, help="启用北京日期")
    add_json_flag(parser_totals_enable)
    parser_totals_status = subparsers.add_parser(
        "league-totals-model-status", help="复读大小球路由及冻结依赖")
    add_json_flag(parser_totals_status)
    parser_clean_enable = subparsers.add_parser(
        "enable-league-clean-shot-model", help="冻结并切换英超清洗射门三轴联合候选自动路由")
    parser_clean_enable.add_argument("--cutoff", required=True, help="训练标签截止北京日期（排除当天）")
    add_json_flag(parser_clean_enable)
    parser_clean_status = subparsers.add_parser(
        "league-clean-shot-model-status", help="复读英超清洗射门联合路由与冻结依赖")
    add_json_flag(parser_clean_status)
    parser_trial_enable = subparsers.add_parser(
        "enable-automatic-candidate-delivery", help="独立登记当前五联赛自动候选交付授权，不重训模型")
    add_json_flag(parser_trial_enable)
    parser_trial_status = subparsers.add_parser(
        "automatic-candidate-delivery-status", help="复读自动候选交付授权、全部路由及依赖失效原因")
    add_json_flag(parser_trial_status)
    paired_refresh_parser = subparsers.add_parser(
        "refresh-paired-odds-history", help="刷新对子赔率赛前历史")
    add_json_flag(paired_refresh_parser)
    paired_status_parser = subparsers.add_parser(
        "paired-odds-status", help="读取对子赔率调权状态")
    add_json_flag(paired_status_parser)

    parser_direction_train = subparsers.add_parser(
        "train-direction-models", help="真实历史12特征五联赛训练、不可变登记与固定执行器导出")
    parser_direction_train.add_argument("--source", required=True)
    parser_direction_train.add_argument("--output", required=True)
    parser_direction_train.add_argument("--as-of-date", required=True)
    parser_direction_train.add_argument("--market-cohort", help="独立验证通过的修复三盘队列")
    add_json_flag(parser_direction_train)

    parser_direction_repair = subparsers.add_parser(
        "repair-direction-markets", help="修复方向模型独立三盘统计与原始快照解析")
    parser_direction_repair.add_argument("--source", required=True)
    parser_direction_repair.add_argument("--output", required=True)
    parser_direction_repair.add_argument("--fresh-dir")
    add_json_flag(parser_direction_repair)

    parser_native_replay = subparsers.add_parser(
        "research-native-walkforward", help="27赛季原生模型逐日重训回溯；不写预测账本")
    parser_native_replay.add_argument("--source-dir", required=True)
    parser_native_replay.add_argument("--market-inputs", required=True)
    parser_native_replay.add_argument("--output", required=True)
    parser_native_replay.add_argument("--as-of-date", required=True)
    parser_native_replay.add_argument("--snapshot-dir", help="可选：补读已保留真实盘口，原字节一并冻结")
    parser_native_replay.add_argument("--profile", choices=("baseline", "draw-enhanced", "dynamic-strength"), default="baseline")
    parser_native_replay.add_argument("--baseline-dir", help="平局消融必须使用已冻结原生回溯目录")
    parser_native_replay.add_argument("--reference-dir", help="动态攻防研究使用已冻结动态门控目录")

    parser_apply_reanalysis = subparsers.add_parser("apply-reanalysis", help="将 replay 预测显式写回正式统计数据源")
    parser_apply_reanalysis.add_argument("--league", default="", help="联赛代码")
    parser_apply_reanalysis.add_argument("--input", default="", help="reanalysis 结果文件路径")
    parser_apply_reanalysis.add_argument("--match-id", action="append", default=[], help="只 apply 指定比赛 ID，可重复传参")
    parser_apply_reanalysis.add_argument("--only-improved", action="store_true", help="仅应用 baseline 错而 replay 对的场次")
    parser_apply_reanalysis.add_argument("--dry-run", action="store_true", help="仅预览候选，不写入")
    parser_apply_reanalysis.add_argument("--refresh-accuracy", action="store_true", help="apply 后刷新官方准确率")
    add_json_flag(parser_apply_reanalysis)

    parser_rag_replay_eval = subparsers.add_parser("rag-replay-eval", help="对历史归档执行只读 RAG 回放评估")
    parser_rag_replay_eval.add_argument("--league", default="", help="联赛代码")
    parser_rag_replay_eval.add_argument("--since", default="", help="起始日期 YYYY-MM-DD")
    parser_rag_replay_eval.add_argument("--until", default="", help="结束日期 YYYY-MM-DD")
    parser_rag_replay_eval.add_argument("--limit", type=int, default=0, help="最多评估的可回放样本数")
    parser_rag_replay_eval.add_argument("--match-id", action="append", default=[], help="只评估指定比赛 ID，可重复传参")
    parser_rag_replay_eval.add_argument("--include-matches", action="store_true", help="输出逐场对比结果")
    parser_rag_replay_eval.add_argument("--sample-source", choices=("auto", "archive"), default="auto", help="样本来源，默认 auto")
    parser_rag_replay_eval.add_argument("--strict", action="store_true", help="遇到回放异常时直接失败，不跳过")
    add_json_flag(parser_rag_replay_eval)

    parser_sync_review = subparsers.add_parser("sync-pending-results-review", help="一键执行待回填检查、结果刷新与复盘总结更新")
    parser_sync_review.add_argument("--days-back", type=int, default=30, help="向前查询的天数")
    parser_sync_review.add_argument("--limit", type=int, default=20, help="单次最多处理的到期比赛数")
    parser_sync_review.add_argument("--max-batches", type=int, default=1, help="最多处理的批次数，每条记录本轮只检查一次")
    parser_sync_review.add_argument("--memory-file", default=os.path.join(PROJECT_ROOT, "MEMORY.md"), help="目标 MEMORY.md 路径")
    parser_sync_review.add_argument("--review-sample-limit", type=int, default=8, help="复盘总结纳入的最近已完赛样本数")
    parser_sync_review.add_argument("--no-write-review", action="store_true", help="只生成复盘数据，不写回 MEMORY.md")
    add_json_flag(parser_sync_review)

    parser_season_review = subparsers.add_parser("build-season-master-review", help="同步赛果、重建 RAG 并更新五大联赛赛季主复盘文档")
    parser_season_review.add_argument("--season", default=current_season(), help="赛季标识")
    parser_season_review.add_argument("--recent-days", type=int, default=7, help="赛季主文档批次使用的统计窗口天数")
    parser_season_review.add_argument("--days-back", type=int, default=30, help="同步赛果时向前查询的天数")
    parser_season_review.add_argument("--limit", type=int, default=50, help="单次最多处理的到期比赛数")
    parser_season_review.add_argument("--review-sample-limit", type=int, default=8, help="MEMORY 复盘总结纳入的最近样本数")
    parser_season_review.add_argument("--batch-label", default="", help="可选批次标题，如“第 2 轮”")
    parser_season_review.add_argument("--recent-review-output", default="", help="最近窗口复盘 markdown 输出路径")
    parser_season_review.add_argument("--master-output-path", default="", help="赛季总文档输出路径")
    parser_season_review.add_argument("--rag-limit", type=int, default=300, help="重建 RAG 时最多读取的样本数")
    parser_season_review.add_argument("--memory-file", default=os.path.join(PROJECT_ROOT, "MEMORY.md"), help="目标 MEMORY.md 路径")
    parser_season_review.add_argument("--no-write-review", action="store_true", help="只生成复盘数据，不写回 MEMORY.md")
    parser_season_review.add_argument("--skip-sync", action="store_true", help="跳过赛果同步与 MEMORY 复盘写回")
    parser_season_review.add_argument("--skip-rag", action="store_true", help="跳过 RAG 重建")
    add_json_flag(parser_season_review)

    parser_refresh_docs = subparsers.add_parser("refresh-repo-docs", help="一键刷新仓库关键生成文档与相关 skill 文档（默认 quick 模式）")
    parser_refresh_docs.add_argument("--season", default=current_season(), help="赛季标识")
    parser_refresh_docs.add_argument("--recent-days", type=int, default=7, help="统计窗口天数")
    parser_refresh_docs.add_argument("--full", action="store_true", help="全量刷新：包含赛果同步与 RAG 重建（较慢）")
    parser_refresh_docs.add_argument("--skip-skill-docs", action="store_true", help="跳过 skill 文档同步")
    parser_refresh_docs.add_argument("--skip-tests", action="store_true", help="跳过最小回归测试")
    add_json_flag(parser_refresh_docs)

    parser_rag_rebuild = subparsers.add_parser("rag-rebuild", help="重建完整 RAG 混合检索索引")
    parser_rag_rebuild.add_argument("--limit", type=int, default=200, help="构建时最多读取的滚动记忆样本数")
    add_json_flag(parser_rag_rebuild)

    parser_rag_diagnose = subparsers.add_parser("rag-diagnose", help="查看 RAG 索引状态与规模")
    parser_rag_diagnose.add_argument("--limit", type=int, default=200, help="诊断时缺索引则自动构建的样本数")
    add_json_flag(parser_rag_diagnose)

    parser_sync_memory_rag = subparsers.add_parser("sync-memory-rag", help="将归档中的 RAG 记忆解释回填到 MEMORY.md")
    parser_sync_memory_rag.add_argument("--memory-file", default=os.path.join(PROJECT_ROOT, "MEMORY.md"), help="目标 MEMORY.md 路径")
    parser_sync_memory_rag.add_argument("--dry-run", action="store_true", help="仅检查可更新条目，不写文件")
    add_json_flag(parser_sync_memory_rag)

    parser_purge_nonreal = subparsers.add_parser("purge-nonreal-data", help="全盘扫描并清理非真实赛程/缓存/归档数据")
    parser_purge_nonreal.add_argument("--memory-file", default=os.path.join(PROJECT_ROOT, "MEMORY.md"), help="目标 MEMORY.md 路径")
    parser_purge_nonreal.add_argument("--sample-limit", type=int, default=100, help="重建滚动样本时最多读取的样本数")
    parser_purge_nonreal.add_argument("--rag-limit", type=int, default=200, help="重建 RAG 时最多读取的样本数")
    parser_purge_nonreal.add_argument("--no-refresh-accuracy", action="store_true", help="清理后不刷新准确率")
    parser_purge_nonreal.add_argument("--yes", action="store_true", help="确认执行删除与重建；不传时仅预览扫描结果")
    add_json_flag(parser_purge_nonreal)

    parser_health = subparsers.add_parser("health-check", help="检查核心依赖与运行状态")
    add_json_flag(parser_health)

    parser_migrate_archive = subparsers.add_parser("migrate-archive", help="迁移并补全 prediction_archive.json 元数据")
    add_json_flag(parser_migrate_archive)

    parser_setup = subparsers.add_parser("setup-openclaw", help="输出 openclaw 初始化安装指引")
    add_json_flag(parser_setup)

    parser_harness_list = subparsers.add_parser("harness-list", help="列出 Harness 风格的可编排 pipeline")
    add_json_flag(parser_harness_list)

    parser_harness_run = subparsers.add_parser("harness-run", help="通过 Harness pipeline 执行任务")
    parser_harness_run.add_argument("--pipeline", required=True, help="pipeline 名称")
    parser_harness_run.add_argument("--league", default="", help="联赛代码")
    parser_harness_run.add_argument("--date", default="", help="比赛日期 YYYY-MM-DD")
    parser_harness_run.add_argument("--home-team", default="", help="主队名称")
    parser_harness_run.add_argument("--away-team", default="", help="客队名称")
    parser_harness_run.add_argument("--match-id", default="", help="比赛 ID")
    parser_harness_run.add_argument("--league-hint", default="", help="联赛提示")
    parser_harness_run.add_argument("--time", dest="match_time", default="", help="比赛时间 HH:MM")
    parser_harness_run.add_argument("--okooo-driver", default="local-chrome", help="赔率刷新 driver（默认 local-chrome）")
    parser_harness_run.add_argument("--okooo-headed", action="store_true", help="是否有头运行（仅 browser-use 生效）")
    parser_harness_run.add_argument("--no-refresh-odds", action="store_true", help="不刷新赔率")
    parser_harness_run.add_argument("--no-cache", action="store_true", help="跳过采集缓存")
    parser_harness_run.add_argument("--no-write", action="store_true", help="不写入持久化结果")
    parser_harness_run.add_argument("--context-file", default="", help="补充信息 JSON 文件")
    parser_harness_run.add_argument("--home-score", type=int, help="主队进球")
    parser_harness_run.add_argument("--away-score", type=int, help="客队进球")
    parser_harness_run.add_argument("--force", action="store_true", help="result_recording 时覆盖已存在比分")
    parser_harness_run.add_argument("--refresh", action="store_true", help="result_recording 后刷新准确率")
    add_json_flag(parser_harness_run)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    os.chdir(EUROPE_LEAGUES_ROOT)

    if args.command is None:
        parser.print_help()
        return

    if args.command == "list-leagues":
        run_openclaw_list_leagues(args.json)
    elif args.command == "candidate-evaluate":
        run_candidate_evaluate(args)
    elif args.command == "predict-match":
        run_openclaw_predict_match(args)
    elif args.command == "predict-fourteen-issue":
        run_openclaw_predict_fourteen_issue(args)
    elif args.command == "collect-data":
        run_openclaw_collect_data(args)
    elif args.command == "pending-results":
        run_openclaw_pending_results(args)
    elif args.command == "save-result":
        run_openclaw_save_result(args)
    elif args.command == "auto-sync-results":
        run_openclaw_auto_sync_results(args)
    elif args.command == "result-sync-daemon":
        run_openclaw_result_sync_daemon(args)
    elif args.command == "accuracy":
        run_openclaw_accuracy(args)
    elif args.command == "replay-latest-accuracy":
        run_openclaw_replay_accuracy(args)
    elif args.command == "repair-direction-markets":
        from scripts.repair_direction_markets import run
        emit_response(run(args.source, args.output, fresh_dir=args.fresh_dir), args.json)
    elif args.command == "connect-direction-models":
        from domain.direction_runtime import install_routes
        emit_response(install_routes(EUROPE_LEAGUES_ROOT, args.training_dir), args.json)
    elif args.command == "enable-league-market-model":
        from domain.league_market_runtime import enable
        emit_response(enable(EUROPE_LEAGUES_ROOT, cutoff=args.cutoff), args.json)
    elif args.command == "enable-league-score-model":
        from domain.league_score_runtime import enable
        emit_response(enable(EUROPE_LEAGUES_ROOT, cutoff=args.cutoff), args.json)
    elif args.command == "league-score-model-status":
        from domain.league_score_runtime import status
        emit_response(status(EUROPE_LEAGUES_ROOT), args.json)
    elif args.command == "enable-league-totals-model":
        from domain.league_totals_runtime import enable
        emit_response(enable(EUROPE_LEAGUES_ROOT, cutoff=args.cutoff), args.json)
    elif args.command == "league-totals-model-status":
        from domain.league_totals_runtime import status
        emit_response(status(EUROPE_LEAGUES_ROOT), args.json)
    elif args.command == "enable-league-clean-shot-model":
        from domain.league_clean_shot_runtime import enable
        emit_response(enable(EUROPE_LEAGUES_ROOT, cutoff=args.cutoff), args.json)
    elif args.command == "league-clean-shot-model-status":
        from domain.league_clean_shot_runtime import status
        emit_response(status(EUROPE_LEAGUES_ROOT), args.json)
    elif args.command == "enable-automatic-candidate-delivery":
        from domain.league_trial_activation import enable
        emit_response(enable(EUROPE_LEAGUES_ROOT), args.json)
    elif args.command == "automatic-candidate-delivery-status":
        from domain.league_trial_activation import status
        emit_response(status(EUROPE_LEAGUES_ROOT), args.json)
    elif args.command == "refresh-paired-odds-history":
        from scripts.refresh_paired_odds import refresh
        emit_response(refresh(EUROPE_LEAGUES_ROOT), args.json)
    elif args.command == "paired-odds-status":
        from domain.paired_odds import load
        value = load(EUROPE_LEAGUES_ROOT)
        emit_response({key: item for key, item in value.items() if key != "rows"}
                      | {"matches": len(value["rows"])}, args.json)
    elif args.command == "league-market-model-status":
        from datetime import datetime
        from domain.league_market_runtime import selected_route, resolve_route, stack
        from domain.prediction_evidence import BEIJING
        clock = datetime.now(BEIJING).isoformat()
        leagues = {}
        for league in stack.WEAK:
            linked = selected_route(EUROPE_LEAGUES_ROOT, league)
            try:
                package = resolve_route(EUROPE_LEAGUES_ROOT, linked or {}, league, clock)
                leagues[league] = {"execution_selected": True, "route": linked,
                    "cutoff": package["cutoff"], "research_reference": package["research_reference"],
                    "training_counts": {k: len(v) for k, v in package["models"]["training_ids"].items()},
                    "production_qualified": False}
            except (ValueError, TypeError, KeyError, OSError) as exc:
                leagues[league] = {"execution_selected": False, "error": str(exc)}
        emit_response({"checked_at": clock, "leagues": leagues, "production_qualified": False}, args.json)
    elif args.command == "direction-model-status":
        from datetime import datetime
        from domain.direction_runtime import LEAGUES, admission_status
        from domain.prediction_evidence import BEIJING
        clock = datetime.now(BEIJING).isoformat()
        leagues = {league: admission_status(EUROPE_LEAGUES_ROOT, league, as_of=clock)
                   for league in LEAGUES}
        from domain.league_market_runtime import selected_route as selected_market
        for league in leagues:
            market = selected_market(EUROPE_LEAGUES_ROOT, league)
            if market:
                leagues[league]["selected_execution_route"] = {"model": "fixed_league_market_143", "route": market}
        emit_response({"status": "NO_GO", "checked_at": clock, "leagues": leagues,
                       "production_activation": False}, args.json)
    elif args.command == "train-direction-models":
        from scripts.train_direction_models import run
        if args.json:
            result, _, _ = run_quietly(lambda: run(args.source, args.output, args.as_of_date,
                                                 market_cohort=args.market_cohort))
        else:
            result = run(args.source, args.output, args.as_of_date, market_cohort=args.market_cohort)
        emit_response(result, args.json)
    elif args.command == "research-native-walkforward":
        if args.profile == "dynamic-strength":
            if not args.baseline_dir or not args.reference_dir:
                parser.error("dynamic-strength requires --baseline-dir and --reference-dir")
            from scripts.research_dynamic_strength import run
            result = run(args.source_dir, args.baseline_dir, args.output, args.as_of_date,
                         args.reference_dir)
        elif args.profile == "draw-enhanced":
            if not args.baseline_dir:
                parser.error("draw-enhanced requires --baseline-dir")
            from scripts.research_draw_walkforward import run
            result = run(args.source_dir, args.baseline_dir, args.output, args.as_of_date)
        else:
            from scripts.research_native_walkforward import run
            result = run(args.source_dir, args.market_inputs, args.output, args.as_of_date,
                         args.snapshot_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "apply-reanalysis":
        run_openclaw_apply_reanalysis(args)
    elif args.command == "rag-replay-eval":
        run_openclaw_rag_replay_eval(args)
    elif args.command == "sync-pending-results-review":
        run_openclaw_sync_pending_results_review(args)
    elif args.command == "build-season-master-review":
        run_openclaw_build_season_master_review(args)
    elif args.command == "refresh-repo-docs":
        run_openclaw_refresh_repo_docs(args)
    elif args.command == "rag-rebuild":
        run_openclaw_rag_rebuild(args)
    elif args.command == "rag-diagnose":
        run_openclaw_rag_diagnose(args)
    elif args.command == "sync-memory-rag":
        run_openclaw_sync_memory_rag(args)
    elif args.command == "purge-nonreal-data":
        run_openclaw_purge_nonreal_data(args)
    elif args.command == "health-check":
        run_openclaw_health_check(args)
    elif args.command == "migrate-archive":
        run_openclaw_migrate_archive(args)
    elif args.command == "setup-openclaw":
        run_openclaw_setup_guide(args)
    elif args.command == "harness-list":
        run_harness_list(args)
    elif args.command == "harness-run":
        run_harness_pipeline(args)


if __name__ == "__main__":
    main()
