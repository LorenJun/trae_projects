#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性历史回填：把各联赛 teams_*.md 备注里的「比分:」字段（方案 A 前的方向硬切结果）
归一化为模型概率序 Top-3，与网页主 chip / 临场预测同源。

比分源优先级：
  1) archive 的 top_scores（经 MatchID 精确关联）——权威源
  2) 同行文本「最可能比分A(nn%)、B(nn%)、C(nn%)」——备源
  3) 都缺 → 跳过并报告，不猜测、不改写

默认 dry-run，仅打印将发生的变更；--apply 才落盘（落盘前自动 .bak 备份）。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / ".okooo-scraper" / "runtime" / "prediction_archive.json"
TEAMS_MDS = [
    "premier_league/teams_2026-27.md", "premier_league/teams_2025-26.md",
    "la_liga/teams_2026-27.md", "la_liga/teams_2025-26.md",
    "serie_a/teams_2026-27.md", "serie_a/teams_2025-26.md",
    "bundesliga/teams_2026-27.md", "bundesliga/teams_2025-26.md",
    "ligue_1/teams_2026-27.md", "ligue_1/teams_2025-26.md",
]

SCORE_RE = re.compile(r'比分:([0-9]+-[0-9]+(?:/[0-9]+-[0-9]+)*)')
MATCHID_RE = re.compile(r'MatchID:(\d+)')
LIKELY_RE = re.compile(r'最可能比分([0-9]+-[0-9]+)\((\d+)%\)(?:、([0-9]+-[0-9]+)\((\d+)%\))?(?:、([0-9]+-[0-9]+)\((\d+)%\))?')


def load_archive_by_matchid():
    idx = {}
    if not ARCHIVE.exists():
        return idx
    data = json.load(open(ARCHIVE, encoding="utf-8"))
    for entry in data.values():
        # teams md 行里的 MatchID:<数字> 对应 archive 的 external_match_id。
        mid = str(entry.get("external_match_id") or "").strip()
        top = entry.get("top_scores") or []
        scores = [str(x[0]).strip() for x in top if isinstance(x, (list, tuple)) and x][:3]
        if mid and scores:
            idx[mid] = scores
    return idx


def top3_from_line(line: str, archive_idx: dict):
    """返回 (new_scores:list, source:str) 或 (None, reason)。"""
    mid_m = MATCHID_RE.search(line)
    if mid_m and mid_m.group(1) in archive_idx:
        return archive_idx[mid_m.group(1)], "archive"
    lk = LIKELY_RE.search(line)
    if lk:
        scores = [g for g in (lk.group(1), lk.group(3), lk.group(5)) if g]
        if scores:
            return scores, "line_text"
    return None, "no_source"


def process(apply: bool):
    archive_idx = load_archive_by_matchid()
    print(f"archive 索引: {len(archive_idx)} 场有 top_scores\n")
    total, changed, unchanged, skipped = 0, 0, 0, 0
    changes_preview, skips = [], []

    for rel in TEAMS_MDS:
        p = ROOT / rel
        if not p.exists():
            continue
        original_text = p.read_text(encoding="utf-8")
        lines = original_text.splitlines(keepends=True)
        file_changed = False
        for i, line in enumerate(lines):
            sm = SCORE_RE.search(line)
            if not sm:
                continue
            total += 1
            old = sm.group(1)
            new_scores, source = top3_from_line(line, archive_idx)
            if not new_scores:
                skipped += 1
                skips.append((rel, i + 1, old))
                continue
            new = "/".join(new_scores)
            if new == old:
                unchanged += 1
                continue
            changed += 1
            teams = re.search(r'\|\s*[\d-]+\s*\|\s*[\d:]+\s*\|\s*(\S+)\s*\|.*?\|\s*(\S+)\s*\|', line)
            label = f"{teams.group(1)} vs {teams.group(2)}" if teams else rel
            changes_preview.append((rel, i + 1, label, old, new, source))
            lines[i] = SCORE_RE.sub(f"比分:{new}", line, count=1)
            file_changed = True
        if apply and file_changed:
            bak = p.with_suffix(p.suffix + ".bak")
            if not bak.exists():
                bak.write_text(original_text, encoding="utf-8")
            p.write_text("".join(lines), encoding="utf-8")

    print("=== 将变更的行 ===")
    for rel, ln, label, old, new, src in changes_preview:
        print(f"  [{rel}:{ln}] {label}: 比分:{old} → 比分:{new}  ({src})")
    print("\n=== 无源可回填（跳过，不改写）===")
    for rel, ln, old in skips:
        print(f"  [{rel}:{ln}] 比分:{old}")
    print(f"\n合计 比分行={total} | 将变更={changed} | 已一致={unchanged} | 跳过={skipped}")
    return changes_preview


if __name__ == "__main__":
    process(apply="--apply" in sys.argv)
