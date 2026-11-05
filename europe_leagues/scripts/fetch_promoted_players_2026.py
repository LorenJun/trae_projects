#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性：只为 2026-27 升班马抓取 understat 2026 赛季球员档案，落 players/<canonical>.json。

背景：赛季初 understat 2026 每队仅 1~2 场，全量 sync 会用 1 场噪声覆盖在册球队既有的
~38 场赛季先验。因此本脚本只处理「当前名单里、但 players 目录还没有对应 canonical 文件」
的升班马，不动任何在册球队文件。队名映射与球员字段完全复用 sync_other_leagues_...，
保证与现有 players/*.json 同构、team_strength 可按 canonical 中文名直接索引。

Bundesliga 2026 数据 understat 尚未开放（返回空），其升班马本次无法抓取，脚本会跳过并报告。
"""
import glob
import json
import os
import sys
from email.utils import formatdate
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from collectors.aliasing import load_team_alias_map, normalize_team_name  # noqa: E402
from sync_other_leagues_players_from_understat import (  # noqa: E402
    LEAGUES,
    _current_team_title,
    _normalize_name,
    build_base_team_json,
    build_player_row,
    enrich_heatmaps,
    fetch_understat_league,
)

LEAGUE_CODES = ("la_liga", "premier_league", "serie_a", "bundesliga", "ligue_1")


def _roster(league_code: str) -> list:
    fn = ROOT / league_code / "teams_2026-27.md"
    teams, seg = [], False
    for line in fn.read_text(encoding="utf-8").splitlines():
        if "## 参赛球队" in line:
            seg = True
            continue
        if seg and line.startswith("## ") and "参赛球队" not in line:
            break
        if seg:
            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 3 and parts[1].isdigit():
                teams.append(parts[2])
    return teams


def process(apply: bool) -> None:
    alias_map = load_team_alias_map()
    total_new = 0
    for league_code in LEAGUE_CODES:
        cfg = LEAGUES[league_code]
        target = {normalize_team_name(league_code, n, alias_map) for n in _roster(league_code)}
        existing = {
            os.path.splitext(os.path.basename(p))[0]
            for p in glob.glob(str(ROOT / league_code / "players" / "*.json"))
        }
        missing = sorted(target - existing)
        print(f"\n=== {league_code}: 缺失 canonical 文件 {len(missing)} 支 -> {missing} ===")
        if not missing:
            continue
        try:
            data = fetch_understat_league(cfg["understat"])
        except Exception as exc:  # noqa: BLE001
            print(f"  抓取失败，跳过：{type(exc).__name__}: {exc}")
            continue
        raw_players = data.get("players") or []
        if not raw_players:
            print("  understat 该赛季无球员数据（可能尚未开放），全部跳过。")
            continue
        grouped: dict = {}
        for raw in raw_players:
            team_en = _current_team_title(raw.get("team_title", ""))
            team_cn = cfg["team_map"].get(team_en)
            if team_cn:
                grouped.setdefault(team_cn, []).append(raw)
        for team_cn in missing:
            rows = grouped.get(team_cn)
            if not rows:
                print(f"  {team_cn}: understat 无对应球队数据，跳过（不猜测）。")
                continue
            players = [build_player_row(p) for p in rows]
            seen, deduped = set(), []
            for p in players:
                key = _normalize_name(p.get("english_name", ""))
                if not key or key in seen:
                    continue
                seen.add(key)
                deduped.append(p)
            if apply:
                enrich_heatmaps(deduped)
            payload = build_base_team_json(league_code, team_cn)
            payload["players"] = deduped
            payload["last_updated"] = formatdate(usegmt=True)
            out = ROOT / league_code / "players" / f"{team_cn}.json"
            print(f"  {team_cn}: {len(deduped)} players -> {out.name}"
                  + ("" if apply else "  (dry-run)"))
            if apply:
                out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                total_new += 1
    print(f"\n合计新建 players 文件={total_new} 模式:",
          "APPLY(已落盘)" if apply else "dry-run(未落盘，加 --apply)")


if __name__ == "__main__":
    process(apply="--apply" in sys.argv)
