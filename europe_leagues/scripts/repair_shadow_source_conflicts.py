#!/usr/bin/env python3
"""修复影子核对发现的源 JSON 身份冲突与可证明缺失字段。"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collectors.aliasing import load_team_alias_map, normalize_team_name
from runtime.match_ids import normalize_external_match_id
from scripts.migrate_shadow_store import market_row
from storage._jsonio import commit_snapshot, read_snapshot


SOURCE_FILES = {
    "prediction_archive": "prediction_archive.json",
    "result_sync_registry": "result_sync_registry.json",
    "prediction_memory_odds_samples": "prediction_memory_odds_samples.json",
}
TEAMS_ID_PATTERN = re.compile(r"^[a-z0-9_]+_\d{8}_.+_.+$")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# 这三项来自赛程快照，作为历史异常覆盖的明确证据。
EXTERNAL_FIXTURE_OVERRIDES = {
    "1292919": ("serie_a", "2026-05-10", "拉齐奥", "国际米兰"),
    "1300078": ("bundesliga", "2026-05-16", "拜仁慕尼黑", "科隆"),
    "1302911": ("la_liga", "2026-05-18", "毕尔巴鄂竞技", "塞尔塔"),
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _teams_match_id(record: Dict[str, Any], source_key: str = "") -> str:
    for value in (
        record.get("teams_match_id"),
        record.get("internal_match_id"),
        record.get("match_id"),
        source_key,
    ):
        candidate = _text(value)
        if TEAMS_ID_PATTERN.match(candidate):
            return candidate
    return ""


def _league(record: Dict[str, Any]) -> str:
    return _text(record.get("league_code") or record.get("league"))


def _iter_records(
    payloads: Dict[str, Dict[str, Any]],
) -> Iterable[Tuple[str, str, Dict[str, Any]]]:
    for source_name in ("prediction_archive", "result_sync_registry"):
        for source_key, record in payloads[source_name].items():
            if isinstance(record, dict):
                yield source_name, str(source_key), record
    leagues = payloads["prediction_memory_odds_samples"].get("records_by_league", {})
    if not isinstance(leagues, dict):
        return
    for league_code, records in leagues.items():
        if not isinstance(records, list):
            continue
        for index, record in enumerate(records):
            if not isinstance(record, dict):
                continue
            record.setdefault("league_code", league_code)
            source_key = _text(record.get("match_id")) or f"{league_code}:{index}"
            yield "prediction_memory_odds_samples", source_key, record


def _normalized_name(
    league_code: str,
    name: Any,
    alias_map: Dict[str, Dict[str, str]],
) -> str:
    return re.sub(
        r"\s+",
        "",
        normalize_team_name(league_code, _text(name), alias_map=alias_map),
    )


def _names_match(
    league_code: str,
    left: Any,
    right: Any,
    alias_map: Dict[str, Dict[str, str]],
    *,
    allow_prefix: bool = False,
) -> bool:
    left_name = _normalized_name(league_code, left, alias_map)
    right_name = _normalized_name(league_code, right, alias_map)
    if not left_name or not right_name:
        return False
    if left_name == right_name:
        return True
    return allow_prefix and (
        left_name.startswith(right_name) or right_name.startswith(left_name)
    )


def _date_delta_days(left: str, right: str) -> Optional[int]:
    try:
        return abs(
            (
                datetime.strptime(left, "%Y-%m-%d")
                - datetime.strptime(right, "%Y-%m-%d")
            ).days
        )
    except (TypeError, ValueError):
        return None


def _fixture_matches(
    fixture: Tuple[str, str, str, str],
    record: Dict[str, Any],
    alias_map: Dict[str, Dict[str, str]],
    *,
    allow_nearby_date: bool = True,
    allow_prefix: bool = True,
) -> bool:
    league_code, match_date, home_team, away_team = fixture
    if _league(record) and _league(record) != league_code:
        return False
    record_date = _text(record.get("match_date") or record.get("date"))
    if record_date:
        delta = _date_delta_days(record_date, match_date)
        if delta is None or delta > (1 if allow_nearby_date else 0):
            return False
    return _names_match(
        league_code, record.get("home_team"), home_team, alias_map,
        allow_prefix=allow_prefix,
    ) and _names_match(
        league_code, record.get("away_team"), away_team, alias_map,
        allow_prefix=allow_prefix,
    )


def _one_oriented_team_matches(
    fixture: Tuple[str, str, str, str],
    record: Dict[str, Any],
    alias_map: Dict[str, Dict[str, str]],
) -> bool:
    league_code, match_date, home_team, away_team = fixture
    record_date = _text(record.get("match_date") or record.get("date"))
    delta = _date_delta_days(record_date, match_date)
    if _league(record) != league_code or delta is None or delta > 1:
        return False

    def loose(left: Any, right: Any) -> bool:
        raw_left, raw_right = _text(left), _text(right)
        raw_match = bool(raw_left and raw_right) and (
            raw_left.startswith(raw_right) or raw_right.startswith(raw_left)
        )
        return raw_match or _names_match(
            league_code, left, right, alias_map, allow_prefix=True
        )

    return loose(record.get("home_team"), home_team) or loose(
        record.get("away_team"), away_team
    )


def _load_team_rows(base_dir: Path) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for path in sorted(base_dir.glob("*/teams_*.md")):
        league_code = path.parent.name
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip().startswith("|"):
                continue
            columns = [part.strip() for part in line.strip().strip("|").split("|")]
            if len(columns) != 6 or not DATE_PATTERN.match(columns[0]):
                continue
            match_date, match_time, home_team, score, away_team, note = columns
            rows.append({
                "league_code": league_code,
                "match_date": match_date,
                "match_time": "" if match_time in {"-", "--:--"} else match_time,
                "home_team": home_team,
                "away_team": away_team,
                "score": score,
                "note": note,
                "external_match_id": (
                    re.search(r"\bMatchID:(\d+)\b", note).group(1)
                    if re.search(r"\bMatchID:(\d+)\b", note)
                    else ""
                ),
                "path": str(path),
            })
    return rows


def _find_team_row(
    record: Dict[str, Any],
    team_rows: List[Dict[str, str]],
    alias_map: Dict[str, Dict[str, str]],
    *,
    allow_prefix: bool = False,
) -> Optional[Dict[str, str]]:
    league_code = _league(record)
    match_date = _text(record.get("match_date") or record.get("date"))
    candidates = []
    for row in team_rows:
        if row["league_code"] != league_code:
            continue
        if not _names_match(
            league_code, record.get("home_team"), row["home_team"], alias_map,
            allow_prefix=allow_prefix,
        ):
            continue
        if not _names_match(
            league_code, record.get("away_team"), row["away_team"], alias_map,
            allow_prefix=allow_prefix,
        ):
            continue
        delta = _date_delta_days(match_date, row["match_date"])
        if delta is None or delta > 1:
            continue
        candidates.append((delta, row))
    if not candidates:
        return None
    best_delta = min(delta for delta, _ in candidates)
    best = [row for delta, row in candidates if delta == best_delta]
    return best[0] if len(best) == 1 else None


def _team_row_fixture(row: Dict[str, str]) -> Tuple[str, str, str, str]:
    return (
        row["league_code"],
        row["match_date"],
        row["home_team"],
        row["away_team"],
    )


def _find_team_row_by_external_id(
    external_id: str,
    team_rows: List[Dict[str, str]],
) -> Optional[Dict[str, str]]:
    matches = [
        row for row in team_rows
        if row.get("external_match_id") == external_id
    ]
    return matches[0] if len(matches) == 1 else None


def _canonical_teams_id(fixture: Tuple[str, str, str, str]) -> str:
    league_code, match_date, home_team, away_team = fixture
    return f"{league_code}_{match_date.replace('-', '')}_{home_team}_{away_team}"


def _load_schedule_fixtures(base_dir: Path) -> Dict[str, List[Tuple[str, str, str, str]]]:
    output: Dict[str, List[Tuple[str, str, str, str]]] = defaultdict(list)
    schedule_root = base_dir / ".okooo-scraper" / "schedules"
    for path in sorted(schedule_root.glob("*/*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        records = payload.get("matches", []) if isinstance(payload, dict) else []
        if not isinstance(records, list):
            continue
        for record in records:
            if not isinstance(record, dict):
                continue
            external_id = normalize_external_match_id(record.get("match_id"))
            home_team = _text(record.get("home_team"))
            away_team = _text(record.get("away_team"))
            if not all((external_id, home_team, away_team)):
                continue
            fixture = (path.parent.name, path.stem, home_team, away_team)
            if fixture not in output[external_id]:
                output[external_id].append(fixture)
    return output


def _load_schedule_results(base_dir: Path) -> Dict[str, List[Dict[str, str]]]:
    output: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    schedule_root = base_dir / ".okooo-scraper" / "schedules"
    for path in sorted(schedule_root.glob("*/*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        records = payload.get("matches", []) if isinstance(payload, dict) else []
        for record in records if isinstance(records, list) else []:
            if not isinstance(record, dict):
                continue
            external_id = normalize_external_match_id(record.get("match_id"))
            score = _text(record.get("score")).replace(":", "-").replace(" ", "")
            if not external_id or not re.match(r"^\d{1,2}-\d{1,2}$", score):
                continue
            result = {
                "league_code": path.parent.name,
                "match_date": path.stem,
                "home_team": _text(record.get("home_team")),
                "away_team": _text(record.get("away_team")),
                "score": score,
                "status": _text(record.get("status")),
                "path": str(path),
            }
            if result not in output[external_id]:
                output[external_id].append(result)
    return output


def _unique_schedule_result(
    source_key: str,
    record: Dict[str, Any],
    schedule_results: Dict[str, List[Dict[str, str]]],
) -> Optional[Dict[str, str]]:
    external_id = normalize_external_match_id(
        record.get("external_match_id") or source_key
    )
    if not external_id:
        return None
    candidates = [
        candidate for candidate in schedule_results.get(external_id, [])
        if candidate["league_code"] == _league(record)
        and candidate["match_date"] == _text(
            record.get("match_date") or record.get("date")
        )
    ]
    return candidates[0] if len(candidates) == 1 else None


def _load_issue_targets(db_path: Path) -> Dict[str, Any]:
    if not db_path.is_file():
        raise FileNotFoundError(f"shadow database not found: {db_path}")
    identity_targets = set()
    collision_ids = set()
    connection = sqlite3.connect(db_path)
    try:
        rows = connection.execute(
            "SELECT issue_type,source_name,source_key,details_json "
            "FROM reconciliation_issues "
            "WHERE issue_type IN ('external_id_collision','identity_conflict')"
        )
        for issue_type, source_name, source_key, details_json in rows:
            details = json.loads(details_json or "{}")
            if issue_type == "external_id_collision":
                external_id = normalize_external_match_id(
                    details.get("external_match_id")
                )
                if external_id:
                    collision_ids.add(external_id)
            elif source_name and source_key:
                identity_targets.add((str(source_name), str(source_key)))
    finally:
        connection.close()
    return {
        "collision_ids": collision_ids,
        "identity_targets": identity_targets,
    }


def _set_field(
    record: Dict[str, Any],
    field: str,
    value: Any,
    changes: List[Dict[str, Any]],
    source_name: str,
    source_key: str,
    reason: str,
) -> None:
    if record.get(field) == value:
        return
    changes.append({
        "source": source_name,
        "source_key": source_key,
        "field": field,
        "before": record.get(field),
        "after": value,
        "reason": reason,
    })
    record[field] = value


def _apply_fixture(
    record: Dict[str, Any],
    fixture: Tuple[str, str, str, str],
    *,
    match_time: str,
    source_name: str,
    source_key: str,
    changes: List[Dict[str, Any]],
    reason: str,
    rewrite_match_id: bool = True,
) -> None:
    league_code, match_date, home_team, away_team = fixture
    teams_id = _canonical_teams_id(fixture)
    for field, value in (
        ("league_code", league_code),
        ("match_date", match_date),
        ("home_team", home_team),
        ("away_team", away_team),
        ("teams_match_id", teams_id),
    ):
        _set_field(record, field, value, changes, source_name, source_key, reason)
    if rewrite_match_id:
        _set_field(
            record, "match_id", teams_id, changes, source_name, source_key, reason
        )
    if "internal_match_id" in record:
        _set_field(
            record, "internal_match_id", teams_id, changes, source_name, source_key, reason
        )
    if match_time:
        _set_field(
            record, "match_time", match_time, changes, source_name, source_key, reason
        )


def _canonical_collision_fixture(
    external_id: str,
    records: List[Tuple[str, str, Dict[str, Any]]],
    schedules: Dict[str, List[Tuple[str, str, str, str]]],
    team_rows: List[Dict[str, str]],
    alias_map: Dict[str, Dict[str, str]],
) -> Optional[Tuple[Tuple[str, str, str, str], str]]:
    evidence = schedules.get(external_id, [])
    override = EXTERNAL_FIXTURE_OVERRIDES.get(external_id)
    if override:
        evidence = [override]
    if not evidence:
        record_rows = []
        for _, _, record in records:
            row = _find_team_row(record, team_rows, alias_map)
            if row:
                record_rows.append(row)
        unique_record_rows = {
            _team_row_fixture(row): row["match_time"] for row in record_rows
        }
        if len(unique_record_rows) == 1:
            fixture, match_time = next(iter(unique_record_rows.items()))
            return fixture, match_time
    if len(evidence) != 1:
        return None
    schedule_fixture = evidence[0]
    schedule_rows = [
        row for row in team_rows
        if _fixture_matches(schedule_fixture, row, alias_map)
    ]
    unique_schedule_rows = {
        _team_row_fixture(row): row["match_time"] for row in schedule_rows
    }
    if len(unique_schedule_rows) == 1:
        fixture, match_time = next(iter(unique_schedule_rows.items()))
        return fixture, match_time
    matching_records = [
        record for _, _, record in records
        if _fixture_matches(schedule_fixture, record, alias_map)
    ]
    matching_rows = []
    for record in matching_records:
        row = _find_team_row(record, team_rows, alias_map)
        if row and _fixture_matches(schedule_fixture, row, alias_map):
            matching_rows.append(row)
    unique_rows = {
        _team_row_fixture(row): row["match_time"] for row in matching_rows
    }
    if len(unique_rows) == 1:
        fixture, match_time = next(iter(unique_rows.items()))
        return fixture, match_time
    if matching_records:
        best = max(
            matching_records,
            key=lambda record: (
                bool(_teams_match_id(record)),
                len(_text(record.get("home_team"))) + len(_text(record.get("away_team"))),
            ),
        )
        fixture = (
            _league(best) or schedule_fixture[0],
            _text(best.get("match_date") or best.get("date")) or schedule_fixture[1],
            _text(best.get("home_team")),
            _text(best.get("away_team")),
        )
        return fixture, _text(best.get("match_time"))
    return None


def _find_schedule_external_id(
    record: Dict[str, Any],
    schedules: Dict[str, List[Tuple[str, str, str, str]]],
    alias_map: Dict[str, Dict[str, str]],
) -> str:
    matches = []
    for external_id, fixtures in schedules.items():
        for fixture in fixtures:
            if _fixture_matches(
                fixture, record, alias_map, allow_nearby_date=False
            ):
                matches.append(external_id)
                break
    return matches[0] if len(set(matches)) == 1 else ""


def _parse_timestamp(value: Any) -> Optional[datetime]:
    text = _text(value)
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _safe_before_kickoff(timestamp: str, registry: Dict[str, Any]) -> bool:
    prediction_at = _parse_timestamp(timestamp)
    kickoff_at = _parse_timestamp(registry.get("kickoff_at"))
    if kickoff_at is None:
        match_date = _text(registry.get("match_date"))
        match_time = _text(registry.get("match_time"))
        kickoff_at = _parse_timestamp(
            f"{match_date}T{match_time}:00"
            if match_date and re.match(r"^\d{2}:\d{2}$", match_time)
            else ""
        )
    if prediction_at is None or kickoff_at is None:
        return False
    if prediction_at.tzinfo and not kickoff_at.tzinfo:
        prediction_at = prediction_at.replace(tzinfo=None)
    elif kickoff_at.tzinfo and not prediction_at.tzinfo:
        kickoff_at = kickoff_at.replace(tzinfo=None)
    return prediction_at <= kickoff_at


def _actual_winner(score: str) -> str:
    home, away = (int(value) for value in score.split("-", 1))
    return "home" if home > away else "away" if away > home else "draw"


def _build_registry_indexes(
    registry: Dict[str, Any],
) -> Tuple[Dict[str, List[Tuple[str, Dict[str, Any]]]], Dict[str, List[Tuple[str, Dict[str, Any]]]]]:
    by_teams_id: Dict[str, List[Tuple[str, Dict[str, Any]]]] = defaultdict(list)
    by_external_id: Dict[str, List[Tuple[str, Dict[str, Any]]]] = defaultdict(list)
    for source_key, record in registry.items():
        if not isinstance(record, dict):
            continue
        teams_id = _teams_match_id(record, str(source_key))
        external_id = normalize_external_match_id(record.get("external_match_id"))
        if teams_id:
            by_teams_id[teams_id].append((str(source_key), record))
        if external_id:
            by_external_id[external_id].append((str(source_key), record))
    return by_teams_id, by_external_id


def _registry_match(
    source_key: str,
    archive_record: Dict[str, Any],
    registry: Dict[str, Any],
    by_teams_id: Dict[str, List[Tuple[str, Dict[str, Any]]]],
    by_external_id: Dict[str, List[Tuple[str, Dict[str, Any]]]],
) -> Optional[Dict[str, Any]]:
    direct = registry.get(source_key)
    if isinstance(direct, dict):
        return direct
    teams_id = _teams_match_id(archive_record, source_key)
    candidates = by_teams_id.get(teams_id, []) if teams_id else []
    if len(candidates) == 1:
        return candidates[0][1]
    external_id = normalize_external_match_id(archive_record.get("external_match_id"))
    candidates = by_external_id.get(external_id, []) if external_id else []
    return candidates[0][1] if len(candidates) == 1 else None


def _format_report(result: Dict[str, Any]) -> str:
    counts = result["counts"]
    source_rows = "\n".join(
        f"| `{name}` | {count} |" for name, count in sorted(counts["changes_by_source"].items())
    ) or "| 无 | 0 |"
    return f"""# 影子源数据冲突修复报告

- 模式：`{result['mode']}`
- 生成时间：`{result['generated_at']}`
- 总字段变更：{counts['field_changes']}
- 冲突 MatchID：{counts['target_collision_ids']}
- 身份冲突记录：{counts['target_identity_records']}

## 修复结果

| 指标 | 数量 |
|---|---:|
| 规范化冲突记录 | {counts['collision_records_normalized']} |
| 解除错误 MatchID 绑定 | {counts['external_ids_detached']} |
| 修正错误 MatchID 绑定 | {counts['external_ids_corrected']} |
| 规范化身份记录 | {counts['identity_records_normalized']} |
| 安全回填 `as_of_time` | {counts['as_of_time_filled']} |
| 仍缺 `as_of_time` | {counts['as_of_time_unresolved']} |
| 从 teams SoT 回填比分 | {counts['scores_filled']} |
| completed 仍缺比分 | {counts['scores_unresolved']} |
| 延期伪赛果隔离 | {counts['postponed_results_quarantined']} |
| 唯一证据补齐 external ID | {counts['external_ids_filled']} |
| 唯一证据补齐 teams ID | {counts['teams_ids_filled']} |
| 可证明 mismatch 赛果修复 | {counts['mismatch_results_repaired']} |
| 不可证明赛果隔离 | {counts['results_quarantined']} |
| 未知预测时点隔离 | {counts['prediction_times_quarantined']} |
| 身份缺口隔离 | {counts['identities_quarantined']} |
| 三盘不完整预测隔离 | {counts['markets_quarantined']} |

## 分来源变更

| 来源 | 字段变更 |
|---|---:|
{source_rows}

## 证据边界

- MatchID 仅依据本地赛程快照与明确历史覆盖表归并。
- `as_of_time` 仅使用注册表中的 `last_prediction_timestamp`，且必须不晚于开球。
- 赛果仅使用对应赛季 `teams_*.md` 或唯一 MatchID 的本地赛程快照中可解析的完赛比分。
- 无法唯一证明的字段保持原状，不用归档时间或推测值代替。
- 无法证明的赛果、身份和预测时间写入 quarantine 元数据，禁止进入历史训练。
"""


def repair(
    base_dir: Path,
    *,
    apply: bool = False,
    db_path: Optional[Path] = None,
    report_path: Optional[Path] = None,
    issue_targets: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    base_dir = Path(base_dir).resolve()
    runtime_dir = base_dir / ".okooo-scraper" / "runtime"
    db_path = Path(db_path or runtime_dir / "prediction_shadow.sqlite3").resolve()
    targets = issue_targets or _load_issue_targets(db_path)
    collision_ids = set(targets.get("collision_ids", set()))
    identity_targets = set(targets.get("identity_targets", set()))

    payloads = {
        source_name: read_snapshot(runtime_dir / filename)
        for source_name, filename in SOURCE_FILES.items()
    }
    alias_map = load_team_alias_map(str(base_dir))
    team_rows = _load_team_rows(base_dir)
    schedules = _load_schedule_fixtures(base_dir)
    schedule_results = _load_schedule_results(base_dir)
    changes: List[Dict[str, Any]] = []
    counters = defaultdict(int)

    records = list(_iter_records(payloads))

    # 已确认延期的 archive 先归一到当前 teams SoT，避免旧库 collision issue 再次拆散同一事件。
    for source_name, source_key, record in records:
        if (
            source_name != "prediction_archive"
            or _text(record.get("status")) != "quarantined"
            or _text(record.get("result_quarantine_reason"))
            != "teams_sot_fixture_not_finished"
        ):
            continue
        external_id = normalize_external_match_id(
            record.get("external_match_id")
            or record.get("identity_repair_previous_external_match_id")
        )
        row = _find_team_row_by_external_id(external_id, team_rows)
        if (
            not external_id
            or not row
            or re.fullmatch(r"\d+-\d+", row["score"].replace(":", "-"))
        ):
            continue
        fixture = _team_row_fixture(row)
        canonical_teams_id = _canonical_teams_id(fixture)
        if (
            _text(record.get("match_date")) == row["match_date"]
            and _teams_match_id(record, source_key) == canonical_teams_id
            and _fixture_matches(
                fixture, record, alias_map,
                allow_nearby_date=False, allow_prefix=False,
            )
        ):
            continue
        _set_field(
            record, "external_match_id", external_id, changes,
            source_name, source_key, "restore_postponed_fixture_external_id",
        )
        _set_field(
            record, "identity_repair_previous_teams_match_id",
            _teams_match_id(record, source_key), changes,
            source_name, source_key, "teams_sot_postponed_fixture",
        )
        _set_field(
            record, "identity_repair_previous_match_date",
            _text(record.get("match_date") or record.get("date")), changes,
            source_name, source_key, "teams_sot_postponed_fixture",
        )
        _apply_fixture(
            record, fixture, match_time=row["match_time"],
            source_name=source_name, source_key=source_key, changes=changes,
            reason="teams_sot_postponed_fixture",
        )
        record["identity_repair_status"] = "postponed_fixture_recanonicalized"
        record.pop("identity_quarantine_reason", None)
        counters["postponed_identities_recanonicalized"] += 1

    sample_groups: Dict[str, List[Tuple[str, Dict[str, Any]]]] = defaultdict(list)
    for source_name, source_key, record in records:
        if source_name == "prediction_memory_odds_samples":
            sample_groups[_text(record.get("match_id"))].append((source_key, record))
    for duplicated_id, grouped in sample_groups.items():
        if not duplicated_id or len(grouped) < 2:
            continue
        if not any(_text(record.get("teams_match_id")) for _, record in grouped):
            continue
        for source_key, record in grouped:
            if _text(record.get("teams_match_id")):
                continue
            external_id = normalize_external_match_id(
                record.get("external_match_id")
            )
            if external_id:
                _set_field(
                    record, "match_id", external_id, changes,
                    "prediction_memory_odds_samples", source_key,
                    "restore_duplicate_sample_source_key",
                )
                counters["sample_source_keys_restored"] += 1

    by_external_id: Dict[str, List[Tuple[str, str, Dict[str, Any]]]] = defaultdict(list)
    for source_name, source_key, record in records:
        external_id = normalize_external_match_id(record.get("external_match_id"))
        if external_id:
            by_external_id[external_id].append((source_name, source_key, record))

    for external_id in sorted(collision_ids):
        grouped = by_external_id.get(external_id, [])
        canonical = _canonical_collision_fixture(
            external_id, grouped, schedules, team_rows, alias_map
        )
        if not canonical:
            counters["collision_ids_unresolved"] += 1
            continue
        fixture, match_time = canonical
        evidence_fixtures = schedules.get(external_id, [])
        if external_id in EXTERNAL_FIXTURE_OVERRIDES:
            evidence_fixtures = [EXTERNAL_FIXTURE_OVERRIDES[external_id]]
        for source_name, source_key, record in grouped:
            compatible = _fixture_matches(fixture, record, alias_map) or any(
                _fixture_matches(
                    evidence, record, alias_map, allow_nearby_date=False
                )
                for evidence in evidence_fixtures
            )
            if evidence_fixtures:
                compatible = any(
                    _fixture_matches(
                        evidence, record, alias_map, allow_nearby_date=False
                    )
                    for evidence in evidence_fixtures
                )
            if (
                not compatible
                and source_key == external_id
                and _one_oriented_team_matches(fixture, record, alias_map)
            ):
                compatible = True
            if compatible:
                before = len(changes)
                _apply_fixture(
                    record, fixture, match_time=match_time,
                    source_name=source_name, source_key=source_key, changes=changes,
                    reason="canonical_external_fixture",
                    rewrite_match_id=(
                        source_name != "prediction_memory_odds_samples"
                    ),
                )
                if len(changes) > before:
                    counters["collision_records_normalized"] += 1
                continue
            previous = normalize_external_match_id(record.get("external_match_id"))
            _set_field(
                record, "external_match_id", "", changes, source_name, source_key,
                "external_id_fixture_mismatch",
            )
            if "external_id" in record:
                _set_field(
                    record, "external_id", "", changes, source_name, source_key,
                    "external_id_fixture_mismatch",
                )
            record["identity_repair_status"] = "detached_mismatched_external_id"
            record["identity_repair_previous_external_match_id"] = previous
            record["identity_repair_reason"] = "schedule_fixture_mismatch"
            counters["external_ids_detached"] += 1

    record_lookup = {
        (source_name, source_key): record
        for source_name, source_key, record in records
    }
    for source_name, source_key in sorted(identity_targets):
        record = record_lookup.get((source_name, source_key))
        if not record:
            counters["identity_records_unresolved"] += 1
            continue
        row = _find_team_row(record, team_rows, alias_map)
        if not row:
            counters["identity_records_unresolved"] += 1
            continue
        fixture = _team_row_fixture(row)
        target_teams_id = _teams_match_id(record, source_key)
        related = []
        for candidate_source, candidate_key, candidate in records:
            candidate_teams_id = _teams_match_id(candidate, candidate_key)
            if (
                candidate_key == source_key
                or (target_teams_id and candidate_teams_id == target_teams_id)
                or _fixture_matches(
                    fixture, candidate, alias_map,
                    allow_nearby_date=True, allow_prefix=False,
                )
            ):
                related.append((candidate_source, candidate_key, candidate))
        expected_external_id = _find_schedule_external_id(record, schedules, alias_map)
        for candidate_source, candidate_key, candidate in related:
            before = len(changes)
            _apply_fixture(
                candidate, fixture, match_time=row["match_time"],
                source_name=candidate_source, source_key=candidate_key,
                changes=changes, reason="teams_markdown_identity",
            )
            if not row["match_time"] and _text(candidate.get("match_time")):
                _set_field(
                    candidate, "match_time", "", changes, candidate_source,
                    candidate_key, "unproven_conflicting_match_time",
                )
            if expected_external_id:
                _set_field(
                    candidate, "external_match_id", expected_external_id, changes,
                    candidate_source, candidate_key, "schedule_fixture_external_id",
                )
            if len(changes) > before:
                counters["identity_records_normalized"] += 1

    # 对所有来源做一次唯一证据补全，避免修复范围依赖旧 reconciliation。
    for source_name, source_key, record in records:
        if not _teams_match_id(record, source_key):
            row = _find_team_row(record, team_rows, alias_map)
            if row:
                before = len(changes)
                _apply_fixture(
                    record, _team_row_fixture(row), match_time=row["match_time"],
                    source_name=source_name, source_key=source_key, changes=changes,
                    reason="unique_teams_markdown_fixture",
                    rewrite_match_id=False,
                )
                if len(changes) > before:
                    counters["teams_ids_filled"] += 1
        if not normalize_external_match_id(record.get("external_match_id")):
            external_id = _find_schedule_external_id(record, schedules, alias_map)
            if external_id:
                _set_field(
                    record, "external_match_id", external_id, changes,
                    source_name, source_key, "unique_schedule_fixture",
                )
                counters["external_ids_filled"] += 1

    # 已有 external ID 也必须与本地唯一赛程严格同日同场，防止相邻日期误绑。
    for source_name, source_key, record in records:
        external_id = normalize_external_match_id(record.get("external_match_id"))
        fixtures = schedules.get(external_id, []) if external_id else []
        if len(fixtures) != 1:
            continue
        fixture = fixtures[0]
        if _fixture_matches(
            fixture, record, alias_map,
            allow_nearby_date=False, allow_prefix=True,
        ):
            if not _teams_match_id(record, source_key):
                before = len(changes)
                _apply_fixture(
                    record, fixture, match_time="",
                    source_name=source_name, source_key=source_key, changes=changes,
                    reason="unique_schedule_teams_identity",
                    rewrite_match_id=False,
                )
                if len(changes) > before:
                    counters["teams_ids_filled"] += 1
            continue
        expected_external_id = _find_schedule_external_id(
            record, schedules, alias_map
        )
        if not expected_external_id or expected_external_id == external_id:
            continue
        _set_field(
            record, "external_match_id", expected_external_id, changes,
            source_name, source_key, "correct_mismatched_schedule_external_id",
        )
        if "external_id" in record:
            _set_field(
                record, "external_id", expected_external_id, changes,
                source_name, source_key, "correct_mismatched_schedule_external_id",
            )
        record["identity_repair_status"] = "corrected_mismatched_external_id"
        record["identity_repair_previous_external_match_id"] = external_id
        record["identity_repair_reason"] = "unique_schedule_fixture"
        counters["external_ids_corrected"] += 1

        embedded_ids = {
            normalize_external_match_id(
                nested.get("match_id") if isinstance(nested, dict) else ""
            )
            for nested in (
                record.get("realtime", {}).get("okooo", {})
                if isinstance(record.get("realtime"), dict) else {},
                record.get("full_prediction", {}).get("realtime", {}).get("okooo", {})
                if isinstance(record.get("full_prediction"), dict)
                and isinstance(record.get("full_prediction", {}).get("realtime"), dict)
                else {},
            )
        }
        full_prediction = (
            record.get("full_prediction")
            if isinstance(record.get("full_prediction"), dict)
            else {}
        )
        embedded_ids.add(
            normalize_external_match_id(full_prediction.get("external_match_id"))
        )
        if source_name == "prediction_archive" and external_id in embedded_ids:
            for candidate in (record, full_prediction):
                candidate["market_identity_status"] = "quarantined"
                candidate["market_quarantine_reason"] = (
                    "external_match_id_fixture_mismatch"
                )
            counters["market_identity_quarantined"] += 1

    # finished 记录允许按唯一相邻日 teams SoT 纠正日期，但不凭相似名称改写赛果。
    for source_name, source_key, record in records:
        actual_score = _text(record.get("actual_score")).replace(":", "-")
        if not re.fullmatch(r"\d+-\d+", actual_score):
            continue
        row = _find_team_row(record, team_rows, alias_map, allow_prefix=True)
        if not row or row["match_date"] == _text(record.get("match_date")):
            continue
        if row["score"].replace(":", "-") != actual_score:
            continue
        before = len(changes)
        _apply_fixture(
            record, _team_row_fixture(row), match_time=row["match_time"],
            source_name=source_name, source_key=source_key, changes=changes,
            reason="unique_nearby_finished_teams_fixture",
        )
        if len(changes) > before:
            counters["shifted_finished_dates_corrected"] += 1
        if not normalize_external_match_id(record.get("external_match_id")):
            expected_external_id = _find_schedule_external_id(
                record, schedules, alias_map
            )
            if expected_external_id:
                _set_field(
                    record, "external_match_id", expected_external_id, changes,
                    source_name, source_key,
                    "shifted_fixture_unique_schedule_external_id",
                )
                counters["external_ids_filled"] += 1

    # MatchID 可跨延期保持不变；当前 teams SoT 未完赛时，历史 completed 赛果必须撤销。
    for source_name, source_key, record in records:
        external_id = normalize_external_match_id(record.get("external_match_id"))
        row = _find_team_row_by_external_id(external_id, team_rows)
        actual_score = _text(record.get("actual_score")).replace(":", "-")
        needs_recanonicalization = (
            source_name == "prediction_archive"
            and _text(record.get("status")) == "quarantined"
            and _text(record.get("result_quarantine_reason"))
            == "teams_sot_fixture_not_finished"
            and row is not None
            and row["match_date"] != _text(record.get("match_date"))
        )
        if (
            not row
            or re.fullmatch(r"\d+-\d+", row["score"].replace(":", "-"))
            or (
                not re.fullmatch(r"\d+-\d+", actual_score)
                and not needs_recanonicalization
            )
        ):
            continue
        for field in ("actual_score", "actual_winner", "actual_result"):
            if field in record:
                _set_field(
                    record, field, "", changes, source_name, source_key,
                    "teams_sot_fixture_not_finished",
                )
        full_prediction = (
            record.get("full_prediction")
            if isinstance(record.get("full_prediction"), dict)
            else {}
        )
        for field in ("actual_score", "actual_winner", "actual_result"):
            if field in full_prediction:
                _set_field(
                    full_prediction, field, "", changes, source_name, source_key,
                    "teams_sot_fixture_not_finished",
                )
        if source_name == "result_sync_registry":
            _apply_fixture(
                record, _team_row_fixture(row), match_time=row["match_time"],
                source_name=source_name, source_key=source_key, changes=changes,
                reason="teams_sot_postponed_fixture",
            )
            _set_field(
                record, "completed_status_reset_reason",
                "teams_sot_result_invalidation", changes,
                source_name, source_key, "teams_sot_fixture_not_finished",
            )
            _set_field(
                record, "status", "pending", changes, source_name, source_key,
                "teams_sot_fixture_not_finished",
            )
            _set_field(
                record, "result_synced_at", "", changes, source_name, source_key,
                "teams_sot_fixture_not_finished",
            )
            _set_field(
                record, "last_error", "result_invalidated_by_teams_sot",
                changes, source_name, source_key,
                "teams_sot_fixture_not_finished",
            )
        else:
            _set_field(
                record, "identity_repair_previous_teams_match_id",
                _teams_match_id(record, source_key), changes,
                source_name, source_key, "teams_sot_postponed_fixture",
            )
            _set_field(
                record, "identity_repair_previous_match_date",
                _text(record.get("match_date") or record.get("date")), changes,
                source_name, source_key, "teams_sot_postponed_fixture",
            )
            _apply_fixture(
                record, _team_row_fixture(row), match_time=row["match_time"],
                source_name=source_name, source_key=source_key, changes=changes,
                reason="teams_sot_postponed_fixture",
            )
            _set_field(
                record, "status", "quarantined", changes, source_name, source_key,
                "teams_sot_fixture_not_finished",
            )
            record["historical_eligibility"] = "quarantined"
            record["historical_quarantine_reason"] = (
                "fixture_postponed_or_cancelled"
            )
            record["result_quarantine_reason"] = (
                "teams_sot_fixture_not_finished"
            )
        counters["postponed_results_quarantined"] += 1

    archive = payloads["prediction_archive"]
    registry = payloads["result_sync_registry"]
    by_teams_id, by_external_id = _build_registry_indexes(registry)
    for source_key, record in archive.items():
        if not isinstance(record, dict) or _text(record.get("as_of_time")):
            continue
        matched = _registry_match(
            str(source_key), record, registry, by_teams_id, by_external_id
        )
        timestamp = _text((matched or {}).get("last_prediction_timestamp"))
        if matched and timestamp and _safe_before_kickoff(timestamp, matched):
            _set_field(
                record, "as_of_time", timestamp, changes, "prediction_archive",
                str(source_key), "registry_prematch_timestamp",
            )
            record["as_of_time_repair_source"] = (
                "result_sync_registry.last_prediction_timestamp"
            )
            counters["as_of_time_filled"] += 1

    for source_key, record in archive.items():
        if not isinstance(record, dict) or _text(record.get("as_of_time")):
            continue
        before = len(changes)
        _set_field(
            record, "historical_eligibility", "quarantined", changes,
            "prediction_archive", str(source_key), "unknown_prediction_time",
        )
        if not _text(record.get("historical_quarantine_reason")):
            _set_field(
                record, "historical_quarantine_reason", "unknown_prediction_time",
                changes, "prediction_archive", str(source_key),
                "unknown_prediction_time",
            )
        if len(changes) > before:
            counters["prediction_times_quarantined"] += 1

    for source_key, record in archive.items():
        if not isinstance(record, dict):
            continue
        market = market_row(
            "prediction_archive", str(source_key), "", record
        )
        if not market or all(
            market[field] == 1
            for field in ("euro_complete", "asian_complete", "totals_complete")
        ):
            continue
        before = len(changes)
        _set_field(
            record, "prediction_storage_status", "blocked_shadow_prediction",
            changes, "prediction_archive", str(source_key),
            "three_market_incomplete",
        )
        _set_field(
            record, "market_quality_status", "incomplete_three_market",
            changes, "prediction_archive", str(source_key),
            "three_market_incomplete",
        )
        _set_field(
            record, "market_quarantine_reason", "three_market_incomplete",
            changes, "prediction_archive", str(source_key),
            "three_market_incomplete",
        )
        _set_field(
            record, "historical_eligibility", "quarantined", changes,
            "prediction_archive", str(source_key), "three_market_incomplete",
        )
        if len(changes) > before:
            counters["markets_quarantined"] += 1

    for source_key, record in registry.items():
        if not isinstance(record, dict):
            continue
        if _text(record.get("status")) != "completed" or _text(record.get("actual_score")):
            continue
        row = _find_team_row(record, team_rows, alias_map)
        score = _text((row or {}).get("score"))
        if not re.match(r"^\d{1,2}\s*[-:]\s*\d{1,2}$", score):
            continue
        score = score.replace(":", "-").replace(" ", "")
        _set_field(
            record, "actual_score", score, changes, "result_sync_registry",
            str(source_key), "teams_markdown_finished_score",
        )
        _set_field(
            record, "actual_winner", _actual_winner(score), changes,
            "result_sync_registry", str(source_key), "teams_markdown_finished_score",
        )
        record["result_repair_source"] = "teams_markdown_finished"
        counters["scores_filled"] += 1

    for source_key, record in registry.items():
        if (
            not isinstance(record, dict)
            or _text(record.get("status")) not in {"mismatch", "quarantined"}
        ):
            continue
        row = _find_team_row(
            record, team_rows, alias_map, allow_prefix=True
        )
        score = _text((row or {}).get("score"))
        evidence_source = "teams_markdown_finished"
        if not re.match(r"^\d{1,2}\s*[-:]\s*\d{1,2}$", score):
            schedule_result = _unique_schedule_result(
                str(source_key), record, schedule_results
            )
            score = _text((schedule_result or {}).get("score"))
            evidence_source = "schedule_snapshot_finished"
        if re.match(r"^\d{1,2}\s*[-:]\s*\d{1,2}$", score):
            score = score.replace(":", "-").replace(" ", "")
            _set_field(
                record, "actual_score", score, changes, "result_sync_registry",
                str(source_key), "teams_markdown_mismatch_resolution",
            )
            _set_field(
                record, "actual_winner", _actual_winner(score), changes,
                "result_sync_registry", str(source_key),
                "teams_markdown_mismatch_resolution",
            )
            _set_field(
                record, "status", "completed", changes, "result_sync_registry",
                str(source_key), "teams_markdown_mismatch_resolution",
            )
            _set_field(
                record, "result_repair_source", evidence_source,
                changes, "result_sync_registry", str(source_key),
                "finished_result_evidence",
            )
            counters["mismatch_results_repaired"] += 1
            continue
        _set_field(
            record, "status", "quarantined", changes, "result_sync_registry",
            str(source_key), "unverified_result_mismatch",
        )
        _set_field(
            record, "result_quarantine_reason", "no_unique_finished_result_evidence",
            changes, "result_sync_registry", str(source_key),
            "unverified_result_mismatch",
        )
        _set_field(
            record, "historical_eligibility", "quarantined", changes,
            "result_sync_registry", str(source_key), "unverified_result_mismatch",
        )
        if _text(record.get("status")) == "quarantined":
            counters["results_quarantined"] += 1

    for source_name, source_key, record in records:
        missing = []
        if not normalize_external_match_id(record.get("external_match_id")):
            missing.append("external_match_id")
        if not _teams_match_id(record, source_key):
            missing.append("teams_match_id")
        if not missing:
            continue
        before = len(changes)
        _set_field(
            record, "identity_repair_status", "quarantined_missing_identity",
            changes, source_name, source_key, "no_unique_identity_evidence",
        )
        _set_field(
            record, "identity_quarantine_reason",
            "missing:" + ",".join(missing), changes, source_name, source_key,
            "no_unique_identity_evidence",
        )
        if len(changes) > before:
            counters["identities_quarantined"] += 1

    counters["as_of_time_unresolved"] = sum(
        1 for record in archive.values()
        if isinstance(record, dict) and not _text(record.get("as_of_time"))
    )
    counters["scores_unresolved"] = sum(
        1 for record in registry.values()
        if isinstance(record, dict)
        and _text(record.get("status")) == "completed"
        and not _text(record.get("actual_score"))
    )

    if apply and changes:
        for source_name, filename in SOURCE_FILES.items():
            commit_snapshot(runtime_dir / filename, payloads[source_name])

    changes_by_source: Dict[str, int] = defaultdict(int)
    for change in changes:
        changes_by_source[change["source"]] += 1
    result = {
        "mode": "apply" if apply else "dry-run",
        "generated_at": datetime.now().astimezone().isoformat(),
        "counts": {
            "field_changes": len(changes),
            "target_collision_ids": len(collision_ids),
            "target_identity_records": len(identity_targets),
            "collision_records_normalized": counters["collision_records_normalized"],
            "external_ids_detached": counters["external_ids_detached"],
            "external_ids_corrected": counters["external_ids_corrected"],
            "identity_records_normalized": counters["identity_records_normalized"],
            "as_of_time_filled": counters["as_of_time_filled"],
            "as_of_time_unresolved": counters["as_of_time_unresolved"],
            "scores_filled": counters["scores_filled"],
            "scores_unresolved": counters["scores_unresolved"],
            "external_ids_filled": counters["external_ids_filled"],
            "teams_ids_filled": counters["teams_ids_filled"],
            "mismatch_results_repaired": counters["mismatch_results_repaired"],
            "results_quarantined": counters["results_quarantined"],
            "prediction_times_quarantined": counters[
                "prediction_times_quarantined"
            ],
            "identities_quarantined": counters["identities_quarantined"],
            "sample_source_keys_restored": counters[
                "sample_source_keys_restored"
            ],
            "markets_quarantined": counters["markets_quarantined"],
            "market_identity_quarantined": counters[
                "market_identity_quarantined"
            ],
            "shifted_finished_dates_corrected": counters[
                "shifted_finished_dates_corrected"
            ],
            "postponed_results_quarantined": counters[
                "postponed_results_quarantined"
            ],
            "postponed_identities_recanonicalized": counters[
                "postponed_identities_recanonicalized"
            ],
            "collision_ids_unresolved": counters["collision_ids_unresolved"],
            "identity_records_unresolved": counters["identity_records_unresolved"],
            "changes_by_source": dict(sorted(changes_by_source.items())),
        },
        "changes": changes,
    }
    if report_path:
        report_path = Path(report_path).resolve()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = report_path.with_suffix(report_path.suffix + ".tmp")
        temporary.write_text(_format_report(result), encoding="utf-8")
        temporary.replace(report_path)
        result["report_path"] = str(report_path)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--db-path", type=Path)
    parser.add_argument("--report-path", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = repair(
        args.base_dir,
        apply=args.apply,
        db_path=args.db_path,
        report_path=args.report_path,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        counts = result["counts"]
        print(
            f"{result['mode']}: {counts['field_changes']} field changes, "
            f"{counts['as_of_time_filled']} as_of_time filled, "
            f"{counts['scores_filled']} scores filled"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
