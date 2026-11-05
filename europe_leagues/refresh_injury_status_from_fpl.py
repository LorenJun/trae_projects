#!/usr/bin/env python3
"""从 FPL bootstrap-static 拉取英超球员**当前伤停/可用状态**，刷新球员 JSON。

为什么单独写这个刷新器（而不用 enrich_premier_league_players_from_live_stats.py）：
- enrich 脚本是“全量补强”，会**覆盖 stats.minutes 为本赛季分钟**。而伤停球员本赛季
  分钟通常为 0，会把伤停折减(team_strength._apply_injury_adjustment)赖以衡量“球员
  重要度”的出场时间份额清零，令新通道失效。本刷新器**只改可用性字段、保留 stats**
  （历史出场时间作为重要度代理）。
- enrich 只写**队级** last_updated(RFC2822)；而伤停折减的新鲜度硬闸读的是**球员级**
  last_updated(ISO)。本刷新器为每个被更新球员写 ISO 的 player['last_updated']，让
  freshness guard 能正确判定“当前伤病”。
- FPL status 的正确口径：i=伤病、s=停赛、u=不可用（**多为转会离队**，如“Has joined
  Al Hilal permanently”，绝不能当伤病）、d=存疑（有出场概率，保守起见不计为整场缺阵）、
  a=可用。enrich 脚本把 u 也当 injured 是错的，本刷新器按 news 关键词区分。

用法：
    python3 refresh_injury_status_from_fpl.py            # 刷新并写回
    python3 refresh_injury_status_from_fpl.py --dry-run  # 只打印，不写文件
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from email.utils import formatdate
from pathlib import Path
from typing import Any, Dict, List, Tuple

from enrich_premier_league_players_from_live_stats import (
    build_fpl_index,
    fetch_fpl,
    match_player,
)

BASE_DIR = Path(__file__).resolve().parent
PLAYERS_DIR = BASE_DIR / "premier_league" / "players"

# 可用性字段（只改这些 + last_updated；stats/身价/技术统计等一律不动）。
_AVAILABILITY_KEYS = (
    "chance_of_playing_this_round",
    "chance_of_playing_next_round",
)

# 明确的“已离队/转会/租借”原因特征：只有 injury_reason 命中这些才敢把旧的
# injured/suspended 误标纠正为 transferred（避免把真正的伤病误清）。
_TRANSFER_REASON_RE = re.compile(
    r"has joined|on loan|permanently|left the club|signed for|transfer",
    re.I,
)


def _map_fpl_status(status: str, news: str) -> str:
    """FPL status/news → transfer_status（i/s/u/d/a 正确口径）。"""
    status = (status or "").lower()
    news_l = (news or "").lower()
    if status == "s" or "suspend" in news_l:
        return "suspended"
    if status == "i":
        return "injured"
    if status == "u":
        # 不可用：伤病归伤病，其余（转会/离队/解约）归 transferred，绝不当伤病计。
        if "injur" in news_l or "knock" in news_l or "strain" in news_l or "fitness" in news_l:
            return "injured"
        return "transferred"
    if status == "d":
        # 存疑：仍有出场概率，保守不计为整场缺阵（不落 injured/suspended）。
        return "doubtful"
    return "current"


def refresh_team_file(
    file_path: Path,
    fpl_index: Dict[str, List[Dict[str, Any]]],
    now_iso: str,
    now_rfc: str,
    dry_run: bool,
) -> Tuple[int, int, int, int]:
    """刷新单个球队文件的伤停状态。返回 (matched, injured, suspended, corrected)。"""
    data = json.loads(file_path.read_text(encoding="utf-8"))
    team_cn = data.get("name") or file_path.stem
    players = data.get("players", [])
    candidates = fpl_index.get(team_cn, [])

    matched = 0
    injured = 0
    suspended = 0
    corrected = 0
    for player in players:
        english_name = player.get("english_name") or player.get("name") or ""
        fpl = match_player(candidates, english_name)
        if not fpl:
            # 已离开 FPL 名单（转会/租借出走）却仍旧标着 injured/suspended：
            # 若 injury_reason 明确是转会离队特征，就地纠正为 transferred，
            # 清 stale 伤病原因。绝不动 stats/身价，也不误清真正的伤病（无转会特征则不动）。
            if player.get("transfer_status") in ("injured", "suspended"):
                reason = player.get("injury_reason") or ""
                if _TRANSFER_REASON_RE.search(reason):
                    player["transfer_status"] = "transferred"
                    player.pop("injury_reason", None)
                    corrected += 1
            continue
        matched += 1
        new_status = _map_fpl_status(fpl.get("status", ""), fpl.get("news", ""))
        old_status = player.get("transfer_status")
        player["transfer_status"] = new_status
        # 伤/停原因：有则写、状态恢复则清，避免旧伤原因残留。
        if new_status in ("injured", "suspended") and fpl.get("news"):
            player["injury_reason"] = fpl.get("news")
        elif new_status == "current":
            player.pop("injury_reason", None)
        for key in _AVAILABILITY_KEYS:
            player[key] = fpl.get(key)
        # 仅在状态或可用性确有关联字段时更新球员级 last_updated（供 freshness guard）。
        player["last_updated"] = now_iso
        if new_status == "injured":
            injured += 1
        elif new_status == "suspended":
            suspended += 1

    data["last_updated"] = now_rfc
    if not dry_run:
        file_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return matched, injured, suspended, corrected


def main() -> int:
    parser = argparse.ArgumentParser(description="从 FPL 刷新英超球员当前伤停状态")
    parser.add_argument("--dry-run", action="store_true", help="只打印统计，不写文件")
    args = parser.parse_args()

    fpl = fetch_fpl()
    fpl_index = build_fpl_index(fpl)
    now = datetime.now(timezone.utc)
    now_iso = now.astimezone().replace(microsecond=0).isoformat()
    now_rfc = formatdate(usegmt=True)

    total_matched = 0
    total_injured = 0
    total_suspended = 0
    total_corrected = 0
    for file_path in sorted(PLAYERS_DIR.glob("*.json")):
        matched, injured, suspended, corrected = refresh_team_file(
            file_path, fpl_index, now_iso, now_rfc, args.dry_run
        )
        total_matched += matched
        total_injured += injured
        total_suspended += suspended
        total_corrected += corrected
        note = f" corrected={corrected}" if corrected else ""
        print(
            f"{file_path.stem}: matched={matched} injured={injured} suspended={suspended}{note}"
        )

    mode = "DRY-RUN" if args.dry_run else "WRITTEN"
    print(
        f"[{mode}] TOTAL: matched={total_matched} injured={total_injured} "
        f"suspended={total_suspended} corrected={total_corrected} last_updated={now_iso}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
