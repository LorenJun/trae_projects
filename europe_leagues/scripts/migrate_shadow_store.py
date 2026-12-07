#!/usr/bin/env python3
"""把现有 JSON SoT 投影到轻量 SQLite 影子库，并生成逐项核对报告。"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collectors.aliasing import load_team_alias_map, normalize_team_name
from runtime.match_ids import normalize_external_match_id
from storage.shadow_store import ShadowStore, canonical_json


SOURCE_FILES = {
    "prediction_archive": "prediction_archive.json",
    "result_sync_registry": "result_sync_registry.json",
    "prediction_memory_odds_samples": "prediction_memory_odds_samples.json",
}
PROJECTION_VERSION = 3
PREDICTION_COLUMNS = (
    "source_name", "source_key", "match_key", "prediction", "predicted_winner",
    "confidence", "probability_home", "probability_draw", "probability_away",
    "as_of_time", "archived_at", "saved_at", "reanalysis_generated_at",
    "storage_mode", "model_version", "policy_hash", "version", "frozen",
    "prediction_hash",
)
MARKET_COLUMNS = (
    "source_name", "source_key", "match_key", "snapshot_hash", "market_available",
    "euro_complete", "asian_complete", "totals_complete",
    "euro_initial_home", "euro_initial_draw", "euro_initial_away",
    "euro_final_home", "euro_final_draw", "euro_final_away",
    "asian_initial_line", "asian_final_line", "asian_initial_home_water",
    "asian_initial_away_water", "asian_final_home_water", "asian_final_away_water",
    "totals_initial_line", "totals_final_line", "totals_initial_over",
    "totals_initial_under", "totals_final_over", "totals_final_under",
)
RESULT_COLUMNS = (
    "source_name", "source_key", "match_key", "status", "actual_score",
    "actual_winner", "result_synced_at",
)
TEAMS_ID_PATTERN = re.compile(r"^[a-z0-9_]+_\d{8}_.+_.+$")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def nonempty(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    return text or None


def finite_float(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def positive_int(value: Any, default: int = 1) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def nested(mapping: Any, *path: str) -> Any:
    current = mapping
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def normalize_teams_match_id(record: Dict[str, Any], source_key: str) -> str:
    for value in (
        record.get("teams_match_id"),
        record.get("match_id"),
        source_key,
    ):
        text = str(value or "").strip()
        if text and not text.isdigit() and TEAMS_ID_PATTERN.match(text):
            return text
    return ""


def identity_for(record: Dict[str, Any], source_key: str) -> Tuple[str, Dict[str, str]]:
    teams_match_id = normalize_teams_match_id(record, source_key)
    external_match_id = normalize_external_match_id(
        record.get("external_match_id") or record.get("external_id")
    )
    league_code = str(record.get("league_code") or record.get("league") or "").strip()
    match_date = str(record.get("match_date") or record.get("date") or "").strip()
    home_team = str(record.get("home_team") or "").strip()
    away_team = str(record.get("away_team") or "").strip()
    if teams_match_id:
        match_key = f"teams:{teams_match_id}"
    elif external_match_id:
        match_key = f"external:{external_match_id}"
    else:
        match_key = "fixture:" + "|".join((league_code, match_date, home_team, away_team))
    return match_key, {
        "teams_match_id": teams_match_id,
        "external_match_id": external_match_id,
        "league_code": league_code,
        "match_date": match_date,
        "match_time": str(record.get("match_time") or "").strip(),
        "home_team": home_team,
        "away_team": away_team,
    }


def identities_compatible(
    existing: Any,
    incoming: Dict[str, str],
    alias_map: Dict[str, Dict[str, str]],
) -> bool:
    """仅用稳定赛程字段确认跨身份键记录为同一场；未知字段不制造冲突。"""
    comparable = ("league_code", "match_date")
    compared = 0
    for field in comparable:
        old = str(existing[field] or "").strip()
        new = str(incoming.get(field) or "").strip()
        if not old or not new:
            continue
        compared += 1
        if old != new:
            return False
    league_code = str(existing["league_code"] or incoming.get("league_code") or "").strip()
    for field in ("home_team", "away_team"):
        old = normalize_team_name(league_code, existing[field], alias_map=alias_map)
        new = normalize_team_name(league_code, incoming.get(field), alias_map=alias_map)
        if not old or not new:
            continue
        compared += 1
        if old != new:
            return False
    return compared >= 3


def canonicalize_identity(
    identity: Dict[str, str],
    alias_map: Dict[str, Dict[str, str]],
) -> Dict[str, str]:
    normalized = dict(identity)
    league_code = normalized["league_code"]
    for field in ("home_team", "away_team"):
        normalized[field] = normalize_team_name(
            league_code, normalized[field], alias_map=alias_map
        )
    return normalized


def resolve_match_key(
    connection,
    proposed_key: str,
    identity: Dict[str, str],
    alias_map: Dict[str, Dict[str, str]],
) -> str:
    """把 external-only 与 teams-id 记录谨慎合并，禁止仅凭复用 MatchID 强合并。"""
    teams_match_id = identity["teams_match_id"]
    if teams_match_id:
        row = connection.execute(
            "SELECT * FROM matches WHERE teams_match_id=?", (teams_match_id,)
        ).fetchone()
        if row:
            return row["match_key"]

    external_match_id = identity["external_match_id"]
    if external_match_id:
        candidates = connection.execute(
            "SELECT * FROM matches WHERE external_match_id=?", (external_match_id,)
        ).fetchall()
        compatible = [
            row for row in candidates if identities_compatible(row, identity, alias_map)
        ]
        if len(compatible) == 1:
            return compatible[0]["match_key"]

    fixture_values = tuple(identity[field] for field in (
        "league_code", "match_date", "home_team", "away_team"
    ))
    if all(fixture_values):
        candidates = connection.execute(
            "SELECT * FROM matches WHERE league_code=? AND match_date=? "
            "AND home_team=? AND away_team=?",
            fixture_values,
        ).fetchall()
        if len(candidates) == 1:
            return candidates[0]["match_key"]
    return proposed_key


def records_from_source(source_name: str, payload: Any) -> List[Tuple[str, Dict[str, Any]]]:
    if source_name != "prediction_memory_odds_samples":
        if not isinstance(payload, dict):
            raise ValueError(f"{source_name}_must_be_object")
        return [(str(key), value) for key, value in payload.items() if isinstance(value, dict)]

    output: List[Tuple[str, Dict[str, Any]]] = []
    used_keys: set[str] = set()
    leagues = payload.get("records_by_league", {}) if isinstance(payload, dict) else {}
    for league_code, records in leagues.items():
        if not isinstance(records, list):
            continue
        for index, record in enumerate(records):
            if not isinstance(record, dict):
                continue
            enriched = dict(record)
            enriched.setdefault("league_code", league_code)
            base_key = str(record.get("match_id") or f"{league_code}:{index}")
            source_key = base_key
            if source_key in used_keys:
                source_key = f"{base_key}#{index}"
            used_keys.add(source_key)
            output.append((source_key, enriched))
    return output


def probabilities(record: Dict[str, Any]) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    values = record.get("final_probabilities")
    if not isinstance(values, dict):
        values = nested(record, "full_prediction", "final_probabilities")
    if isinstance(values, dict):
        return (
            finite_float(values.get("home_win")),
            finite_float(values.get("draw")),
            finite_float(values.get("away_win")),
        )
    values = record.get("all_probabilities")
    if not isinstance(values, dict):
        values = nested(record, "full_prediction", "all_probabilities")
    return (
        finite_float((values or {}).get("主胜")),
        finite_float((values or {}).get("平局")),
        finite_float((values or {}).get("客胜")),
    )


def prediction_row(
    source_name: str, source_key: str, match_key: str, record: Dict[str, Any]
) -> Dict[str, Any]:
    home, draw, away = probabilities(record)
    values = {
        "source_name": source_name,
        "source_key": source_key,
        "match_key": match_key,
        "prediction": nonempty(record.get("prediction")),
        "predicted_winner": nonempty(record.get("predicted_winner")),
        "confidence": finite_float(record.get("confidence")),
        "probability_home": home,
        "probability_draw": draw,
        "probability_away": away,
        # 时间语义不能互相替代；未知预测时点必须保持 NULL。
        "as_of_time": nonempty(record.get("as_of_time")),
        "archived_at": nonempty(record.get("archived_at")),
        "saved_at": nonempty(record.get("saved_at")),
        "reanalysis_generated_at": nonempty(record.get("reanalysis_generated_at")),
        "storage_mode": nonempty(record.get("storage_mode")),
        "model_version": nonempty(record.get("model_version")),
        "policy_hash": nonempty(record.get("policy_hash")),
        "version": positive_int(record.get("prediction_version")),
        "frozen": int(record.get("prediction_frozen") is not False),
    }
    hash_payload = {
        key: value for key, value in values.items()
        if key not in {"source_name", "source_key", "match_key", "prediction_hash"}
    }
    values["prediction_hash"] = sha256_bytes(
        canonical_json(hash_payload).encode()
    )
    return values


def score_rows(record: Dict[str, Any]) -> List[Tuple[int, str, Optional[float]]]:
    scores = record.get("top_scores")
    if not isinstance(scores, list):
        scores = record.get("predicted_scores")
    output = []
    for rank, item in enumerate(scores if isinstance(scores, list) else [], 1):
        if isinstance(item, (list, tuple)) and item:
            score = nonempty(item[0])
            probability = finite_float(item[1]) if len(item) > 1 else None
        elif isinstance(item, dict):
            score = nonempty(item.get("score"))
            probability = finite_float(item.get("probability") or item.get("prob"))
        else:
            score, probability = nonempty(item), None
        if score:
            output.append((rank, score, probability))
    return output


def market_payload(record: Dict[str, Any]) -> Dict[str, Any]:
    review = record.get("market_review_snapshot")
    if isinstance(review, dict):
        return {
            "available": bool(review.get("available")),
            "euro": review.get("euro") or {},
            "asian": review.get("asian") or {},
            "totals": review.get("totals") or {},
            "_raw": review,
        }
    snapshot = record.get("market_snapshot")
    if isinstance(snapshot, dict):
        return {
            "available": True,
            "euro": snapshot.get("欧赔") or {},
            "asian": snapshot.get("亚值") or {},
            "totals": snapshot.get("大小球") or {},
            "_raw": snapshot,
        }
    if any(isinstance(record.get(key), dict) for key in ("欧赔", "亚值", "大小球")):
        raw = {key: record.get(key) or {} for key in ("欧赔", "亚值", "大小球", "凯利")}
        return {
            "available": True,
            "euro": raw["欧赔"],
            "asian": raw["亚值"],
            "totals": raw["大小球"],
            "_raw": raw,
        }
    return {}


def market_row(
    source_name: str, source_key: str, match_key: str, record: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    payload = market_payload(record)
    if not payload:
        return None
    euro, asian, totals = payload["euro"], payload["asian"], payload["totals"]
    values = {
        "source_name": source_name,
        "source_key": source_key,
        "match_key": match_key,
        "snapshot_hash": sha256_bytes(canonical_json(payload["_raw"]).encode()),
        "market_available": int(bool(payload["available"])),
        "euro_initial_home": finite_float(nested(euro, "initial", "home")),
        "euro_initial_draw": finite_float(nested(euro, "initial", "draw")),
        "euro_initial_away": finite_float(nested(euro, "initial", "away")),
        "euro_final_home": finite_float(nested(euro, "final", "home")),
        "euro_final_draw": finite_float(nested(euro, "final", "draw")),
        "euro_final_away": finite_float(nested(euro, "final", "away")),
        "asian_initial_line": finite_float(
            nested(asian, "initial", "handicap_value")
            if nested(asian, "initial", "handicap_value") is not None
            else nested(asian, "initial", "handicap")
        ),
        "asian_final_line": finite_float(
            nested(asian, "final", "handicap_value")
            if nested(asian, "final", "handicap_value") is not None
            else nested(asian, "final", "handicap")
        ),
        "asian_initial_home_water": finite_float(nested(asian, "initial", "home_water")),
        "asian_initial_away_water": finite_float(nested(asian, "initial", "away_water")),
        "asian_final_home_water": finite_float(nested(asian, "final", "home_water")),
        "asian_final_away_water": finite_float(nested(asian, "final", "away_water")),
        "totals_initial_line": finite_float(nested(totals, "initial", "line")),
        "totals_final_line": finite_float(nested(totals, "final", "line")),
        "totals_initial_over": finite_float(nested(totals, "initial", "over")),
        "totals_initial_under": finite_float(nested(totals, "initial", "under")),
        "totals_final_over": finite_float(nested(totals, "final", "over")),
        "totals_final_under": finite_float(nested(totals, "final", "under")),
    }
    values["euro_complete"] = int(
        all(values[key] is not None for key in (
            "euro_initial_home", "euro_initial_draw", "euro_initial_away",
            "euro_final_home", "euro_final_draw", "euro_final_away",
        ))
    )
    values["asian_complete"] = int(
        all(values[key] is not None for key in (
            "asian_initial_line", "asian_final_line", "asian_initial_home_water",
            "asian_initial_away_water", "asian_final_home_water", "asian_final_away_water",
        ))
    )
    values["totals_complete"] = int(
        all(values[key] is not None for key in (
            "totals_initial_line", "totals_final_line", "totals_initial_over",
            "totals_initial_under", "totals_final_over", "totals_final_under",
        ))
    )
    return values


def issue_fingerprint(issue_type: str, match_key: str, source_name: str, source_key: str,
                      details: Dict[str, Any]) -> str:
    return sha256_bytes(canonical_json(
        [issue_type, match_key, source_name, source_key, details]
    ).encode())


def add_issue(connection, run_id: str, *, severity: str, issue_type: str,
              match_key: str = "", source_name: str = "", source_key: str = "",
              details: Optional[Dict[str, Any]] = None) -> None:
    details = details or {}
    connection.execute(
        "INSERT OR IGNORE INTO reconciliation_issues"
        "(run_id,severity,issue_type,match_key,source_name,source_key,fingerprint,details_json)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (
            run_id, severity, issue_type, match_key or None, source_name or None,
            source_key or None,
            issue_fingerprint(issue_type, match_key, source_name, source_key, details),
            canonical_json(details),
        ),
    )


def add_cross_source_issues(connection, run_id: str) -> None:
    for row in connection.execute(
        "SELECT match_key,GROUP_CONCAT(DISTINCT actual_score) AS values_text "
        "FROM results WHERE actual_score IS NOT NULL AND actual_score<>'' "
        "GROUP BY match_key HAVING COUNT(DISTINCT actual_score)>1"
    ):
        add_issue(
            connection, run_id, severity="error", issue_type="actual_score_conflict",
            match_key=row["match_key"],
            details={"values": row["values_text"].split(",")},
        )

    for row in connection.execute(
        "SELECT external_match_id,COUNT(*) AS match_count,"
        "GROUP_CONCAT(match_key) AS match_keys FROM matches "
        "WHERE external_match_id IS NOT NULL AND external_match_id<>'' "
        "GROUP BY external_match_id HAVING COUNT(*)>1"
    ):
        add_issue(
            connection, run_id, severity="error", issue_type="external_id_collision",
            details={
                "external_match_id": row["external_match_id"],
                "match_count": row["match_count"],
                "match_keys": row["match_keys"].split(","),
            },
        )

    for row in connection.execute(
        "SELECT match_key FROM matches "
        "WHERE external_match_id IS NULL OR external_match_id=''"
    ):
        add_issue(
            connection, run_id, severity="info",
            issue_type="missing_external_match_id", match_key=row["match_key"],
            details={"quarantined": True, "reason": "no_unique_schedule_evidence"},
        )

    for row in connection.execute(
        "SELECT match_key FROM matches "
        "WHERE teams_match_id IS NULL OR teams_match_id=''"
    ):
        add_issue(
            connection, run_id, severity="info",
            issue_type="missing_teams_match_id", match_key=row["match_key"],
            details={"quarantined": True, "reason": "no_unique_teams_evidence"},
        )

    for row in connection.execute(
        "SELECT source_name,source_key,match_key,euro_complete,asian_complete,"
        "totals_complete FROM market_snapshots "
        "WHERE source_name='prediction_archive' AND "
        "(euro_complete=0 OR asian_complete=0 OR totals_complete=0)"
    ):
        add_issue(
            connection, run_id, severity="warning",
            issue_type="three_market_incomplete", match_key=row["match_key"],
            source_name=row["source_name"], source_key=row["source_key"],
            details={
                "euro_complete": bool(row["euro_complete"]),
                "asian_complete": bool(row["asian_complete"]),
                "totals_complete": bool(row["totals_complete"]),
            },
        )

    for row in connection.execute(
        "SELECT source_name,source_key,match_key,status FROM results "
        "WHERE status IN ('mismatch','quarantined')"
    ):
        issue_type = (
            "quarantined_result"
            if row["status"] == "quarantined"
            else "result_mismatch"
        )
        add_issue(
            connection, run_id,
            severity="warning" if issue_type == "quarantined_result" else "error",
            issue_type=issue_type, match_key=row["match_key"],
            source_name=row["source_name"], source_key=row["source_key"],
            details={"status": row["status"]},
        )


def load_sources(runtime_dir: Path) -> Dict[str, Dict[str, Any]]:
    sources = {}
    for source_name, filename in SOURCE_FILES.items():
        path = runtime_dir / filename
        raw = path.read_bytes()
        payload = json.loads(raw)
        records = records_from_source(source_name, payload)
        sources[source_name] = {
            "path": path,
            "raw": raw,
            "payload": payload,
            "records": records,
            "hash": sha256_bytes(raw),
        }
    return sources


def build_report(result: Dict[str, Any]) -> str:
    source_counts = result["source_counts"]
    summary = result["database"]
    issues = result["issues_by_type"]
    rows = "\n".join(
        f"| `{name}` | {source_counts[name]} | `{result['source_hashes'][name]}` |"
        for name in SOURCE_FILES
    )
    issue_rows = "\n".join(
        f"| `{issue_type}` | {count} |" for issue_type, count in sorted(issues.items())
    ) or "| 无 | 0 |"
    result_rows = "\n".join(
        f"| `{name}` | {values['records']} | {values['with_score']} | "
        f"{values['completed']} |"
        for name, values in sorted(result["audit"]["results_by_source"].items())
    )
    example_rows = []
    for issue_type, examples in sorted(result["audit"]["issue_examples"].items()):
        for example in examples:
            detail = canonical_json(example["details"])
            example_rows.append(
                f"| `{issue_type}` | `{example.get('source_key') or '-'}` | "
                f"`{detail}` |"
            )
    examples_text = "\n".join(example_rows) or "| 无 | - | - |"
    readiness = result.get("sot_readiness") or {}
    blocker_rows = "\n".join(
        f"- `{blocker}`" for blocker in readiness.get("cutover_blockers", [])
    ) or "- 无"
    return f"""# SQLite 影子存储迁移与核对报告

- 运行 ID：`{result['run_id']}`
- 状态：`{result['status']}`
- 数据库：`{result['db_path']}`
- 投影版本：`{result['projection_version']}`
- 源组合哈希：`{result['source_bundle_hash']}`
- 球队别名表哈希：`{result['alias_map_hash']}`
- 生成时间：`{result['generated_at']}`

## 迁移边界

- 原有 JSON 文件继续作为正式事实来源，迁移过程只读。
- SQLite 仅保存规范化摘要、源键和 SHA-256，不复制完整预测正文。
- `as_of_time` 缺失时保持 `NULL`，不以归档或重分析时间代替。
- 身份冲突只写入 reconciliation，不覆盖已写入的非空身份字段。

## 源数据

| 来源 | 记录数 | SHA-256 |
|---|---:|---|
{rows}

## 入库计数

| 表/指标 | 数量 |
|---|---:|
| matches | {summary['matches']} |
| source_records | {summary['source_records']} |
| predictions | {summary['predictions']} |
| prediction_history | {summary['prediction_history']} |
| prediction_scores | {summary['prediction_scores']} |
| market_snapshots | {summary['market_snapshots']} |
| market_snapshot_history | {summary['market_snapshot_history']} |
| results | {summary['results']} |
| completed_results | {summary['completed_results']} |
| results_with_score | {summary['results_with_score']} |
| predictions_with_as_of_time | {summary['predictions_with_as_of_time']} |
| three_market_complete | {summary['three_market_complete']} |
| quarantined_results | {summary['quarantined_results']} |

## 赛果覆盖

| 来源 | 结果记录 | 有比分 | completed |
|---|---:|---:|---:|
{result_rows}

## 核对问题

| 类型 | 数量 |
|---|---:|
{issue_rows}

### 问题样例

每类最多列出 5 条；完整明细保存在 `reconciliation_issues` 表。

| 类型 | 源键 | 详情 |
|---|---|---|
{examples_text}

## 结论

源记录计数与 `source_records` 分来源计数一致：`{result['source_count_check']}`。
本轮迁移未改写正式 JSON：`{result['sources_unchanged']}`。
SQLite `quick_check`：`{result['audit']['quick_check']}`；外键违规：
`{result['audit']['foreign_key_violations']}`；跨源比分冲突：
`{result['audit']['actual_score_conflicts']}`。
剩余 reconciliation 项均为已显式 quarantine 的证据缺口，不代表可安全推断或补写的数据。

## SoT 切换就绪度

- 影子读取就绪：`{readiness.get('shadow_read_ready', False)}`
- 机器 SoT 切换就绪：`{readiness.get('machine_sot_cutover_ready', False)}`
- 当前正式 SoT：`{readiness.get('current_sot', 'json')}`

切换阻断项：

{blocker_rows}
"""


def audit_projection(store: ShadowStore) -> Dict[str, Any]:
    connection = store.read_connection()
    try:
        results_by_source = {}
        for row in connection.execute(
            "SELECT source_name,COUNT(*) AS records,"
            "SUM(CASE WHEN actual_score IS NOT NULL AND actual_score<>'' THEN 1 ELSE 0 END) "
            "AS with_score,"
            "SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) AS completed "
            "FROM results GROUP BY source_name"
        ):
            results_by_source[row["source_name"]] = {
                "records": row["records"],
                "with_score": row["with_score"],
                "completed": row["completed"],
            }
        issue_examples: Dict[str, List[Dict[str, Any]]] = {}
        for row in connection.execute(
            "SELECT issue_type,source_key,match_key,details_json FROM ("
            "SELECT *,ROW_NUMBER() OVER(PARTITION BY issue_type ORDER BY issue_id) AS rank "
            "FROM reconciliation_issues) WHERE rank<=5 ORDER BY issue_type,rank"
        ):
            issue_examples.setdefault(row["issue_type"], []).append({
                "source_key": row["source_key"],
                "match_key": row["match_key"],
                "details": json.loads(row["details_json"]),
            })
        return {
            "quick_check": connection.execute("PRAGMA quick_check").fetchone()[0],
            "foreign_key_violations": len(
                connection.execute("PRAGMA foreign_key_check").fetchall()
            ),
            "actual_score_conflicts": connection.execute(
                "SELECT COUNT(*) FROM reconciliation_issues "
                "WHERE issue_type='actual_score_conflict'"
            ).fetchone()[0],
            "results_by_source": results_by_source,
            "issue_examples": issue_examples,
            "db_size_bytes": store.path.stat().st_size,
        }
    finally:
        connection.close()


def _bundle_state(base_dir: Path) -> Dict[str, Any]:
    runtime_dir = base_dir / ".okooo-scraper" / "runtime"
    sources = load_sources(runtime_dir)
    source_hashes = {name: source["hash"] for name, source in sources.items()}
    alias_path = base_dir / "okooo_team_aliases.json"
    alias_map_hash = sha256_bytes(alias_path.read_bytes()) if alias_path.is_file() else ""
    bundle_hash = sha256_bytes(canonical_json({
        "projection_version": PROJECTION_VERSION,
        "source_hashes": source_hashes,
        "alias_map_hash": alias_map_hash,
    }).encode())
    return {
        "sources": sources,
        "source_hashes": source_hashes,
        "alias_map_hash": alias_map_hash,
        "bundle_hash": bundle_hash,
    }


def _write_report(report_path: Path, result: Dict[str, Any]) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = report_path.with_suffix(report_path.suffix + ".tmp")
    temporary.write_text(build_report(result), encoding="utf-8")
    temporary.replace(report_path)


def _merge_history(old_path: Path, new_path: Path) -> None:
    """Carry append-only histories across an atomic projection rebuild."""
    if not old_path.is_file():
        return
    old = sqlite3.connect(old_path.resolve().as_uri() + "?mode=ro", uri=True)
    new = sqlite3.connect(new_path)
    old.row_factory = sqlite3.Row
    new.row_factory = sqlite3.Row
    try:
        old_tables = {
            row[0] for row in old.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        for table, version_column, hash_column in (
            ("prediction_history", "version", "prediction_hash"),
            ("market_snapshot_history", "snapshot_version", "snapshot_hash"),
        ):
            if table not in old_tables:
                continue
            columns = [
                row[1] for row in new.execute(f"PRAGMA table_info({table})")
            ]
            old_rows = old.execute(
                f"SELECT {','.join(columns)} FROM {table} "
                f"ORDER BY source_name,source_key,{version_column}"
            ).fetchall()
            grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
            for row in old_rows:
                grouped.setdefault(
                    (row["source_name"], row["source_key"]), []
                ).append(dict(row))
            for (source_name, source_key), historical_rows in grouped.items():
                current_rows = [
                    dict(row) for row in new.execute(
                        f"SELECT {','.join(columns)} FROM {table} "
                        "WHERE source_name=? AND source_key=? "
                        f"ORDER BY {version_column}",
                        (source_name, source_key),
                    )
                ]
                ordered: List[Dict[str, Any]] = []
                seen_hashes = set()
                for row in historical_rows + current_rows:
                    value_hash = row[hash_column]
                    if value_hash in seen_hashes:
                        continue
                    seen_hashes.add(value_hash)
                    ordered.append(row)
                new.execute(
                    f"DELETE FROM {table} WHERE source_name=? AND source_key=?",
                    (source_name, source_key),
                )
                placeholders = ",".join("?" for _ in columns)
                for version, row in enumerate(ordered, 1):
                    row[version_column] = version
                    new.execute(
                        f"INSERT INTO {table}({','.join(columns)}) "
                        f"VALUES({placeholders})",
                        tuple(row[column] for column in columns),
                    )
                if table == "prediction_history" and current_rows:
                    current_hash = current_rows[-1][hash_column]
                    current_version = next(
                        row[version_column]
                        for row in ordered
                        if row[hash_column] == current_hash
                    )
                    new.execute(
                        "UPDATE predictions SET version=? "
                        "WHERE source_name=? AND source_key=?",
                        (current_version, source_name, source_key),
                    )
        new.commit()
    finally:
        old.close()
        new.close()


def migrate(base_dir: Path, db_path: Path, report_path: Optional[Path] = None,
            rebuild: bool = False) -> Dict[str, Any]:
    base_dir, db_path = Path(base_dir).resolve(), Path(db_path).resolve()
    if rebuild:
        temporary_db = db_path.with_name(f".{db_path.name}.rebuild-{os.getpid()}")
        for candidate in (
            temporary_db,
            Path(str(temporary_db) + "-wal"),
            Path(str(temporary_db) + "-shm"),
        ):
            candidate.unlink(missing_ok=True)
        result = migrate(base_dir, temporary_db)
        _merge_history(db_path, temporary_db)
        checkpoint = sqlite3.connect(temporary_db)
        try:
            checkpoint.execute("PRAGMA wal_checkpoint(FULL)")
            checkpoint.execute("PRAGMA journal_mode=DELETE").fetchone()
            if checkpoint.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("temporary_shadow_store_quick_check_failed")
        finally:
            checkpoint.close()
        if db_path.is_file():
            old = sqlite3.connect(db_path)
            try:
                old.execute("PRAGMA wal_checkpoint(FULL)")
                old.execute("PRAGMA journal_mode=DELETE").fetchone()
            finally:
                old.close()
        for suffix in ("-wal", "-shm"):
            Path(str(db_path) + suffix).unlink(missing_ok=True)
        os.replace(temporary_db, db_path)
        for suffix in ("-wal", "-shm"):
            Path(str(temporary_db) + suffix).unlink(missing_ok=True)
        result["db_path"] = str(db_path)
        result["idempotent_reuse"] = False
        rebuilt_store = ShadowStore(db_path)
        result["database"] = rebuilt_store.summary()
        result["audit"] = audit_projection(rebuilt_store)
        summary_connection = sqlite3.connect(db_path)
        try:
            summary_connection.execute(
                "UPDATE migration_runs SET summary_json=? WHERE run_id=?",
                (canonical_json(result), result["run_id"]),
            )
            summary_connection.commit()
        finally:
            summary_connection.close()
        if report_path:
            report_path = Path(report_path).resolve()
            _write_report(report_path, result)
            result["report_path"] = str(report_path)
        return result

    runtime_dir = base_dir / ".okooo-scraper" / "runtime"
    state = _bundle_state(base_dir)
    sources = state["sources"]
    alias_map = load_team_alias_map(str(base_dir))
    source_hashes = state["source_hashes"]
    alias_map_hash = state["alias_map_hash"]
    bundle_hash = state["bundle_hash"]
    run_id = f"shadow-{bundle_hash[:16]}"
    if db_path.is_file():
        current_bundle_hash = ""
        try:
            current = sqlite3.connect(
                db_path.resolve().as_uri() + "?mode=ro", uri=True
            )
            try:
                row = current.execute(
                    "SELECT source_bundle_hash FROM projection_state WHERE singleton=1"
                ).fetchone()
                current_bundle_hash = str(row[0] or "") if row else ""
            finally:
                current.close()
        except sqlite3.Error:
            current_bundle_hash = ""
        if current_bundle_hash != bundle_hash:
            rebuilt = migrate(
                base_dir,
                db_path,
                report_path=report_path,
                rebuild=True,
            )
            rebuilt["automatic_rebuild"] = True
            return rebuilt
    store = ShadowStore(db_path)

    with store.transaction() as connection:
        existing = store.existing_run(connection, bundle_hash)
        if existing and existing["status"] == "completed":
            result = existing["summary"]
            result["idempotent_reuse"] = True
        else:
            store.start_run(connection, run_id, bundle_hash)
            for source_name, source in sources.items():
                store.register_source(
                    connection,
                    source_name=source_name,
                    payload_hash=source["hash"],
                    source_path=str(source["path"]),
                    byte_size=len(source["raw"]),
                    record_count=len(source["records"]),
                    run_id=run_id,
                )
                for source_key, record in source["records"]:
                    proposed_key, identity = identity_for(record, source_key)
                    identity = canonicalize_identity(identity, alias_map)
                    match_key = resolve_match_key(
                        connection, proposed_key, identity, alias_map
                    )
                    conflicts = store.upsert_match(connection, match_key, identity)
                    for field, (existing_value, incoming_value) in conflicts.items():
                        add_issue(
                            connection, run_id, severity="warning",
                            issue_type="identity_conflict", match_key=match_key,
                            source_name=source_name, source_key=source_key,
                            details={
                                "field": field, "existing": existing_value,
                                "incoming": incoming_value,
                            },
                        )
                    record_hash = sha256_bytes(canonical_json(record).encode())
                    old = connection.execute(
                        "SELECT source_record_hash FROM source_records "
                        "WHERE source_name=? AND source_key=?",
                        (source_name, source_key),
                    ).fetchone()
                    if old and old[0] != record_hash:
                        add_issue(
                            connection, run_id, severity="error",
                            issue_type="source_key_payload_conflict", match_key=match_key,
                            source_name=source_name, source_key=source_key,
                            details={"existing_hash": old[0], "incoming_hash": record_hash},
                        )
                        continue
                    connection.execute(
                        "INSERT OR IGNORE INTO source_records VALUES(?,?,?,?,?,?)",
                        (source_name, source_key, record_hash, source["hash"], match_key, run_id),
                    )
                    prediction = prediction_row(
                        source_name, source_key, match_key, record
                    )
                    store.replace_row(
                        connection, "predictions", prediction, PREDICTION_COLUMNS
                    )
                    history_payload = {
                        key: prediction.get(key)
                        for key in PREDICTION_COLUMNS
                        if key not in {"source_name", "source_key", "match_key"}
                    }
                    connection.execute(
                        "INSERT OR IGNORE INTO prediction_history"
                        "(source_name,source_key,version,match_key,prediction_hash,"
                        "frozen,as_of_time,payload_json,imported_at,run_id)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (
                            source_name, source_key, prediction["version"], match_key,
                            prediction["prediction_hash"], prediction["frozen"],
                            prediction["as_of_time"], canonical_json(history_payload),
                            datetime.now(timezone.utc).isoformat(), run_id,
                        ),
                    )
                    connection.execute(
                        "DELETE FROM prediction_scores WHERE source_name=? AND source_key=?",
                        (source_name, source_key),
                    )
                    for rank, score, probability in score_rows(record):
                        connection.execute(
                            "INSERT INTO prediction_scores VALUES(?,?,?,?,?)",
                            (source_name, source_key, rank, score, probability),
                        )
                    market = market_row(source_name, source_key, match_key, record)
                    if market:
                        store.replace_row(connection, "market_snapshots", market, MARKET_COLUMNS)
                        captured_at = (
                            nonempty(record.get("as_of_time"))
                            or nonempty(record.get("saved_at"))
                            or nonempty(record.get("archived_at"))
                        )
                        connection.execute(
                            "INSERT OR IGNORE INTO market_snapshot_history"
                            "(source_name,source_key,snapshot_version,match_key,"
                            "snapshot_hash,captured_at,payload_json,imported_at,run_id)"
                            " VALUES(?,?,?,?,?,?,?,?,?)",
                            (
                                source_name, source_key, 1, match_key,
                                market["snapshot_hash"], captured_at,
                                canonical_json(market_payload(record)["_raw"]),
                                datetime.now(timezone.utc).isoformat(), run_id,
                            ),
                        )
                    actual_score = nonempty(record.get("actual_score"))
                    status = nonempty(record.get("status"))
                    if actual_score or status:
                        result_row = {
                            "source_name": source_name,
                            "source_key": source_key,
                            "match_key": match_key,
                            "status": status,
                            "actual_score": actual_score,
                            "actual_winner": nonempty(
                                record.get("actual_winner") or record.get("actual_result")
                            ),
                            "result_synced_at": nonempty(record.get("result_synced_at")),
                        }
                        store.replace_row(connection, "results", result_row, RESULT_COLUMNS)
                        if status == "completed" and not actual_score:
                            add_issue(
                                connection, run_id, severity="warning",
                                issue_type="completed_without_score", match_key=match_key,
                                source_name=source_name, source_key=source_key,
                            )
                    if source_name == "prediction_archive" and not record.get("as_of_time"):
                        add_issue(
                            connection, run_id, severity="info",
                            issue_type="archive_missing_as_of_time", match_key=match_key,
                            source_name=source_name, source_key=source_key,
                            details={
                                "quarantined": True,
                                "reason": nonempty(
                                    record.get("historical_quarantine_reason")
                                ) or "unknown_prediction_time",
                            },
                        )

            add_cross_source_issues(connection, run_id)
            database = store.summary(connection)
            issues_by_type = {
                row[0]: row[1] for row in connection.execute(
                    "SELECT issue_type,COUNT(*) FROM reconciliation_issues "
                    "WHERE run_id=? GROUP BY issue_type", (run_id,)
                )
            }
            source_counts = {
                name: len(source["records"]) for name, source in sources.items()
            }
            projected_source_counts = database["sources"]
            source_count_check = all(
                int(projected_source_counts.get(name, 0)) == int(count)
                for name, count in source_counts.items()
            ) and all(
                name in source_counts
                for name in projected_source_counts
            )
            result = {
                "run_id": run_id,
                "status": "completed",
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "db_path": str(db_path),
                "projection_version": PROJECTION_VERSION,
                "source_bundle_hash": bundle_hash,
                "alias_map_hash": alias_map_hash,
                "source_hashes": source_hashes,
                "source_counts": source_counts,
                "database": database,
                "issues_by_type": issues_by_type,
                "source_count_check": source_count_check,
                "sources_unchanged": all(
                    sha256_bytes(source["path"].read_bytes()) == source["hash"]
                    for source in sources.values()
                ),
                "idempotent_reuse": False,
                "sot_readiness": {
                    "shadow_read_ready": (
                        source_count_check
                        and not any(
                            issues_by_type.get(name)
                            for name in (
                                "external_id_collision",
                                "source_key_payload_conflict",
                                "actual_score_conflict",
                                "result_mismatch",
                            )
                        )
                    ),
                    "machine_sot_cutover_ready": False,
                    "current_sot": "json",
                    "cutover_blockers": [
                        "json_write_paths_not_dual_written_to_sqlite",
                        "sqlite_write_transaction_contract_not_integrated",
                        "cutover_and_rollback_drill_not_executed",
                    ],
                },
            }
            connection.execute(
                "INSERT OR REPLACE INTO projection_state"
                "(singleton,source_bundle_hash,source_hashes_json,alias_map_hash,"
                "projection_version,refreshed_at,run_id) VALUES(1,?,?,?,?,?,?)",
                (
                    bundle_hash, canonical_json(source_hashes), alias_map_hash,
                    PROJECTION_VERSION, datetime.now(timezone.utc).isoformat(), run_id,
                ),
            )
            store.finish_run(connection, run_id, result)

    result["audit"] = audit_projection(store)
    if report_path:
        report_path = Path(report_path).resolve()
        _write_report(report_path, result)
        result["report_path"] = str(report_path)
    return result


def ensure_current_shadow_store(
    base_dir: Path,
    db_path: Path,
    report_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """读取前核验源哈希；缺库、旧 schema 或源变化时原子重建。"""
    base_dir, db_path = Path(base_dir).resolve(), Path(db_path).resolve()
    expected = _bundle_state(base_dir)
    current_hash = ""
    if db_path.is_file():
        try:
            connection = ShadowStore(db_path).read_connection()
            try:
                row = connection.execute(
                    "SELECT source_bundle_hash,projection_version "
                    "FROM projection_state WHERE singleton=1"
                ).fetchone()
                if row and row["projection_version"] == PROJECTION_VERSION:
                    current_hash = row["source_bundle_hash"]
            finally:
                connection.close()
        except sqlite3.Error:
            current_hash = ""
    if current_hash == expected["bundle_hash"]:
        return {
            "status": "current",
            "rebuilt": False,
            "source_bundle_hash": current_hash,
            "db_path": str(db_path),
        }
    result = migrate(base_dir, db_path, report_path=report_path, rebuild=True)
    result["rebuilt"] = True
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--db-path", type=Path)
    parser.add_argument("--report-path", type=Path)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    db_path = args.db_path or (
        args.base_dir / ".okooo-scraper" / "runtime" / "prediction_shadow.sqlite3"
    )
    result = migrate(args.base_dir, db_path, args.report_path, args.rebuild)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            f"{result['status']}: {result['database']['source_records']} source records, "
            f"{result['database']['matches']} matches, "
            f"{result['database']['reconciliation_issues']} issues"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
