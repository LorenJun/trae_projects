#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性历史回填：把 MEMORY.md 滚动记忆里旧口径的「比分: A > B > C」归一化为模型概率序
top_scores 的 Top-3，与网页主 chip / teams md / 临场预测同源（方案 A 统一口径）。

背景：方案 A 后 persistence.format_memory_prediction_entry 已优先取 top_scores，但历史滚动
记忆条目仍是旧的盘口方向投影结果，导致「记忆比分」与模型最可能比分相反，污染人工复盘阅读。
MEMORY.md 的「比分:」是展示性滚动日志（复盘统计实际读 archive.predicted_scores，已单独回填），
本脚本仅做展示口径对齐。

比分源：archive 的 top_scores（经每条记忆上一行的 `MatchID: <数字>` 精确关联）——唯一权威源。
无法关联到 archive top_scores 的记录 → 跳过并报告，不猜测、不改写。

默认 dry-run，仅打印将发生的变更；--apply 才落盘（落盘前自动 .bak 备份一次）。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # europe_leagues/
PROJECT_ROOT = ROOT.parent                              # trae_projects/
MEMORY = PROJECT_ROOT / "MEMORY.md"
ARCHIVE = ROOT / ".okooo-scraper" / "runtime" / "prediction_archive.json"

# 记忆条目分隔符统一用 ' > '，与 persistence.format_memory_prediction_entry 一致。
SCORE_RE = re.compile(r'(比分[:：]\s*)([0-9]+-[0-9]+(?:\s*>\s*[0-9]+-[0-9]+)*)')
MATCHID_RE = re.compile(r'MatchID[:：]\s*(\d+)')


def load_top_by_matchid() -> dict:
    idx = {}
    if not ARCHIVE.exists():
        return idx
    data = json.loads(ARCHIVE.read_text(encoding="utf-8"))
    for entry in data.values():
        if not isinstance(entry, dict):
            continue
        mid = str(entry.get("external_match_id") or "").strip()
        top = [str(x[0]).strip() for x in (entry.get("top_scores") or [])
               if isinstance(x, (list, tuple)) and x][:3]
        if mid and top:
            idx[mid] = top
    return idx


def process(apply: bool) -> None:
    from storage._textio import text_transaction
    with text_transaction(MEMORY):
        return _process_locked(apply)


def _process_locked(apply: bool) -> None:
    top_by_mid = load_top_by_matchid()
    print(f"archive 索引: {len(top_by_mid)} 场有 external_match_id + top_scores\n")

    original_text = MEMORY.read_text(encoding="utf-8")
    lines = original_text.splitlines(keepends=True)

    cur_mid = None
    total, changed, unchanged, skipped = 0, 0, 0, 0
    changes, skips = [], []

    for i, line in enumerate(lines):
        mid_m = MATCHID_RE.search(line)
        if mid_m:
            cur_mid = mid_m.group(1)
        sm = SCORE_RE.search(line)
        if not sm:
            continue
        total += 1
        old = re.sub(r'\s*>\s*', ' > ', sm.group(2).strip())
        if not cur_mid or cur_mid not in top_by_mid:
            skipped += 1
            skips.append((i + 1, old, cur_mid))
            continue
        new = ' > '.join(top_by_mid[cur_mid])
        if new == old:
            unchanged += 1
            cur_mid = None
            continue
        changed += 1
        changes.append((i + 1, cur_mid, old, new))
        lines[i] = SCORE_RE.sub(lambda m: f"{m.group(1)}{new}", line, count=1)
        cur_mid = None

    if apply and changed:
        bak = MEMORY.with_suffix(MEMORY.suffix + ".bak")
        if not bak.exists():
            bak.write_text(original_text, encoding="utf-8")
        from storage._textio import atomic_write_text
        atomic_write_text(MEMORY, "".join(lines))

    print("=== 将回填的记忆比分 (旧口径 → 模型 top_scores) ===")
    for ln, mid, old, new in changes:
        print(f"  [L{ln} MatchID {mid}] {old}  →  {new}")
    if skips:
        print("\n=== 无 archive top_scores 关联（跳过，不改写）===")
        for ln, old, mid in skips:
            print(f"  [L{ln}] 比分: {old}  (MatchID={mid})")
    print(f"\n合计 比分行={total} | 将回填={changed} | 已一致={unchanged} | 跳过={skipped}")
    print("模式:", "APPLY(已落盘)" if apply else "dry-run(未改写，加 --apply 落盘)")


if __name__ == "__main__":
    process(apply="--apply" in sys.argv)
