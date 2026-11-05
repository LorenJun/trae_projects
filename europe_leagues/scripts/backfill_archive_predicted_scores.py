#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性历史回填：把 prediction_archive.json 里的 predicted_scores（方案 A 前的方向投影
结果，多为模型 top_scores 的 2 项前缀）归一化为模型概率序 top_scores 的 Top-3，
与 result_manager 落库链、复盘命中判定、网页主 chip 同源。

背景：方案 A 后 persistence.build_prediction_persistence_payload 已优先取 top_scores，
但历史归档仍是旧口径。复盘命中判定（result_manager_accuracy / review_learning）读的正是
archive 的 predicted_scores，故未完赛场次一旦回填赛果，会用被裁剪的 2 项候选打分，
系统性低估比分命中率。本脚本仅在「predicted_scores 是 top_scores 的真子集/前缀」时回填，
遇到二者集合冲突（预测里出现 top 之外的比分）则跳过并报告，绝不猜测改写。

默认 dry-run，仅打印将发生的变更；--apply 才落盘（落盘前自动 .bak 备份一次）。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / ".okooo-scraper" / "runtime" / "prediction_archive.json"


def _top3(entry: dict) -> list:
    top = entry.get("top_scores") or []
    return [str(x[0]).strip() for x in top if isinstance(x, (list, tuple)) and x][:3]


def _pred(entry: dict) -> list:
    return [str(x or "").strip() for x in (entry.get("predicted_scores") or []) if str(x or "").strip()]


def process(apply: bool) -> None:
    if not ARCHIVE.exists():
        print(f"archive 不存在: {ARCHIVE}")
        return
    original_text = ARCHIVE.read_text(encoding="utf-8")
    data = json.loads(original_text)

    total, changed, unchanged, no_top, conflict = 0, 0, 0, 0, 0
    changes, conflicts = [], []

    for key, entry in data.items():
        if not isinstance(entry, dict):
            continue
        total += 1
        top = _top3(entry)
        ps = _pred(entry)
        if not top:
            no_top += 1
            continue
        if ps == top:
            unchanged += 1
            continue
        # 只在旧口径是新口径的真子集时安全回填；集合冲突（含 top 之外比分）视为口径分歧，跳过。
        if not set(ps).issubset(set(top)):
            conflict += 1
            conflicts.append((key, ps, top))
            continue
        changed += 1
        changes.append((key, ps, top))
        if apply:
            entry["predicted_scores"] = list(top)

    if apply and changed:
        bak = ARCHIVE.with_suffix(ARCHIVE.suffix + ".bak")
        if not bak.exists():
            bak.write_text(original_text, encoding="utf-8")
        ARCHIVE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== 将回填的归档 (predicted_scores → top_scores[:3]) ===")
    for key, ps, top in changes:
        print(f"  {key}: {ps} → {top}")
    if conflicts:
        print("\n=== 口径冲突（跳过，不改写）===")
        for key, ps, top in conflicts:
            print(f"  {key}: predicted={ps} | top={top}")
    print(
        f"\n合计 归档={total} | 将回填={changed} | 已一致={unchanged} "
        f"| 无top_scores={no_top} | 冲突跳过={conflict}"
    )
    print("模式:", "APPLY(已落盘)" if apply else "dry-run(未改写，加 --apply 落盘)")


if __name__ == "__main__":
    process(apply="--apply" in sys.argv)
