#!/usr/bin/env python3
"""从 Understat 抓取各联赛球队级 xG(进攻)/xGA(防守) 表。

数据源：understat getLeagueData/<League>/2026（26-27 赛季），其中 teams[*].history
逐场携带 xG / xGA / date / scored / missed。落盘两份产物：
  1. 逐场 history（供 backtest 做 leak-free walk-forward：只用 match_date 之前的场次）；
  2. 赛季累计均值 season_xg_for_avg / season_xga_avg（供 team_strength 在实盘/未来预测
     路径直接读取——对未来比赛用赛季累计合法无泄漏）。

复用 sync_other_leagues_players_from_understat.py 的联赛/队名映射，保持与现有
players/*.json 队名一致，team_strength 可直接按中文队名索引。
"""

from __future__ import annotations

import json
from email.utils import formatdate
from pathlib import Path
from typing import Any, Dict, List

import requests

from sync_other_leagues_players_from_understat import (
    LEAGUES,
    _current_team_title,
    _safe_float,
    _safe_int,
)

BASE_DIR = Path(__file__).resolve().parent

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "X-Requested-With": "XMLHttpRequest",
}


def fetch_understat_league(understat_code: str) -> Dict[str, Any]:
    url = f"https://understat.com/getLeagueData/{understat_code}/2026"
    resp = requests.get(url, headers=HEADERS, timeout=60)
    from domain.source_capture import capture_json_response
    data, reference = capture_json_response(resp, base_dir=BASE_DIR, provider="understat",
                                           source_url=url, entity=understat_code + ":2026")
    from domain.native_source_facts import record_native_source_facts
    record_native_source_facts(BASE_DIR, reference)
    data["_source_capture"] = reference
    return data


def _extract_matches(history: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    matches: List[Dict[str, Any]] = []
    for row in history or []:
        date = (row.get("date") or "").split(" ")[0]
        if not date:
            continue
        matches.append(
            {
                "date": date,
                "h_a": row.get("h_a", ""),
                "xg_for": _safe_float(row.get("xG")),
                "xga": _safe_float(row.get("xGA")),
                "scored": _safe_int(row.get("scored")),
                "missed": _safe_int(row.get("missed")),
            }
        )
    matches.sort(key=lambda m: m["date"])
    return matches


def build_league_team_xg(league_code: str) -> Dict[str, Any]:
    cfg = LEAGUES[league_code]
    data = fetch_understat_league(cfg["understat"])
    return build_checked_team_xg(league_code, data)


def build_checked_team_xg(league_code, data, *, base_dir=BASE_DIR, previous=None):
    from storage.frozen_inputs import observe_reads, read_bytes
    from domain.xg_lineage import record_xg_lineage
    with observe_reads() as observation:
        matched, audit, aliases = _match_current_sot(league_code, data, base_dir)
        for name in ("fetch_understat_team_xg.py", "domain/xg_data.py",
                     "collectors/aliasing.py", "result_manager_teams_io.py",
                     "result_manager_parsing.py", "sync_other_leagues_players_from_understat.py"):
            read_bytes(BASE_DIR / name)
    lineage = record_xg_lineage(base_dir, league_code, matched, observation,
                                LEAGUES[league_code]["team_map"], aliases)
    references = _record_xg_evidence(base_dir, league_code, matched, data.get("_source_capture"),
                                    data, lineage=lineage)
    for row in matched:
        row["evidence_reference"] = references.get(row["source_id"])
    from domain.xg_data import team_table
    old_path = Path(base_dir)/league_code/"team_xg_understat.json"
    if previous is None and old_path.exists():
        previous = json.loads(old_path.read_text())
    table = team_table(matched, previous)
    return {
        **table, "league": league_code, "understat": LEAGUES[league_code]["understat"],
        "last_updated": formatdate(usegmt=True), "identity_audit": audit,
        "provenance": "retrospective_dated_source_not_certified_prematch",
        "source_capture": data.get("_source_capture"), "lineage_reference": lineage,
        "evidence_references": references,
    }


def _match_current_sot(league_code, data, base_dir):
    from result_manager import ResultManager
    from collectors.aliasing import load_team_alias_map, normalize_team_name
    from domain.xg_data import crosscheck_fixtures
    manager = ResultManager(str(base_dir))
    fixtures = []
    for row in manager._iter_teams_rows():
        if row["league"] != league_code:
            continue
        pair = manager._parse_completed_score(row["score_text"])
        if pair:
            fixtures.append({"date": row["match_date"], "home": row["home_team"],
                             "away": row["away_team"], "hg": pair[0], "ag": pair[1],
                             "source_path": row["source_path"], "source_row": row,
                             "external_match_id": row["external_match_id"],
                             "match_time": row["match_time"]})
    aliases = load_team_alias_map(str(base_dir))
    canonical = lambda name: normalize_team_name(league_code, name, aliases)
    matched, audit = crosscheck_fixtures(data, fixtures, LEAGUES[league_code]["team_map"], canonical)
    return matched, audit, aliases


def _record_xg_evidence(base_dir, league, rows, reference, source, *, lineage=None):
    """只有账本原文与解析载荷一致、赛事身份/比分核验过才登记逐场观察。"""
    from datetime import datetime, timezone
    from domain.source_capture import load_source_response
    from storage.revisions import RevisionRepository
    from domain.prediction_evidence import parse_time
    repository = RevisionRepository(base_dir)
    if not isinstance(reference, dict):
        return {}
    raw, capture = load_source_response(repository, reference)
    bound = json.loads(raw)
    if bound != {key: value for key, value in source.items() if key != "_source_capture"}:
        raise ValueError("xg_source_payload_mismatch")
    native_rows = {}
    for native in bound.get("dates") or []:
        native_id = str(native.get("id")) if isinstance(native, dict) else ""
        if not native_id or native_id in native_rows:
            raise ValueError("xg_source_identity_duplicate_or_invalid")
        native_rows[native_id] = native
    output = {}
    if lineage:
        from domain.xg_lineage import load_xg_lineage
        lineage_body = load_xg_lineage(repository, lineage)
    for row in rows:
        native = native_rows.get(str(row["source_id"]))
        try:
            exact = (native is not None and native.get("isResult") is True
                     and native["datetime"] == row["source_datetime"]
                     and tuple(int(native["goals"][side]) for side in ("h", "a")) == (row["hg"], row["ag"])
                     and tuple(float(native["xG"][side]) for side in ("h", "a")) == (row["xh"], row["xa"]))
        except (KeyError, TypeError, ValueError):
            exact = False
        if not exact:
            raise ValueError("xg_derived_row_not_bound_to_raw_source")
        if lineage:
            from domain.xg_lineage import verify_xg_lineage_row
            verify_xg_lineage_row(repository, lineage_body, league, row, native)
        # Understat文档中的无时区datetime按其数据契约UTC解析；不借用北京时间默认值。
        source_time = datetime.fromisoformat(row["source_datetime"])
        if source_time.tzinfo is None:
            source_time = source_time.replace(tzinfo=timezone.utc)
        observed = parse_time(capture["first_seen_at"])
        observed_fact = bool(capture["verified"] and source_time <= observed)
        output[row["source_id"]] = repository.append("xg_evidence", league + ":" + row["source_id"], {
            "league": league, "source_id": row["source_id"], "home_team": row["home"],
            "away_team": row["away"], "home_goals": row["hg"], "away_goals": row["ag"],
            "home_xg": row["xh"], "away_xg": row["xa"], "match_date": row["date"],
            "event_time": source_time.isoformat(), "first_seen_at": capture["first_seen_at"],
            "available_at": capture["available_at"] if observed_fact else None,
            "source_published_at": None, "verified": False,
            "identity_checked_against_current_sot": True,
            "missing_reason": ("native_score_and_alias_availability_unverified" if lineage else
                               "immutable_sot_score_revision_binding_required"),
            "source_family": "understat", "transform_version": "identity_checked_xg_v1",
            "dependencies": [reference, lineage] if lineage else [reference],
            **({"lineage_reference": lineage} if lineage else {}),
            "qualification_scope": "observed_fact_not_model_qualification",
        }, idempotency_key=reference["record_id"] + ":" + row["source_id"]
                            + (":" + lineage["record_id"] if lineage else ""))
    return output

def sync_league(league_code: str, source_dir=None) -> int:
    if source_dir:
        source_path = Path(source_dir)/f"understat_{league_code}_2026.json"
        source = json.loads(source_path.read_text())
        payload = build_checked_team_xg(league_code, source["payload"])
        payload["source_url"] = source.get("url")
        payload["retrieved_at"] = source.get("retrieved_at")
        import hashlib
        payload["source_sha256"] = hashlib.sha256(source_path.read_bytes()).hexdigest()
    else:
        payload = build_league_team_xg(league_code)
    out_path = BASE_DIR / league_code / "team_xg_understat.json"
    from storage._jsonio import atomic_write_json
    atomic_write_json(out_path, payload)
    teams = payload["teams"]
    league_avg_for = (
        sum(t["season_xg_for_avg"] for t in teams.values()) / len(teams)
        if teams
        else 0.0
    )
    print(
        f"{league_code}: {len(teams)} teams -> {out_path.name} "
        f"(联赛均 xG-for/场={league_avg_for:.2f})"
    )
    return len(teams)


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, help="复用具有取回时间的原始响应并重新核验")
    args = parser.parse_args()
    total = 0
    for league_code in ("la_liga", "bundesliga", "serie_a", "ligue_1", "premier_league"):
        if league_code not in LEAGUES:
            print(f"{league_code}: 无 understat 映射，跳过")
            continue
        total += sync_league(league_code, args.source_dir)
    print(f"TOTAL teams={total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
