#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 爆冷案例库.json 重新生成 爆冷案例库.md：
1) 用 upset_case_library.导出Markdown 生成全量案例正文（与 JSON 同步）；
2) 在标题下重建 AI-Friendly 的「速读摘要(TL;DR) + 案例检索目录」块（导出器本身不产出）。
"""
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # europe_leagues/
sys.path.insert(0, ROOT)

from upset_case_library import 爆冷案例库

MD_PATH = os.path.join(ROOT, "爆冷案例库.md")


def build_tldr(lib) -> str:
    cases = lib.案例列表
    stats = lib.统计爆冷规律()
    total = stats["总案例数"]

    def top(dist: dict):
        k, v = max(dist.items(), key=lambda kv: kv[1])
        return k, v, (v / total * 100 if total else 0.0)

    lg_k, lg_v, lg_p = top(stats["按联赛分布"])
    lv_k, lv_v, lv_p = top(stats["按等级分布"])
    ty_k, ty_v, ty_p = top(stats["按类型分布"])

    # 按日期分组的检索目录
    by_date = defaultdict(list)
    for c in cases:
        by_date[c.比赛日期].append(c)
    dir_rows = []
    for date in sorted(by_date):
        items = by_date[date]
        pairs = " / ".join(f"{c.主队} vs {c.客队}" for c in items)
        leagues = "·".join(dict.fromkeys(c.联赛 for c in items))  # 去重保序
        mmdd = date[5:] if len(date) >= 10 else date
        dir_rows.append(f"> | {mmdd} | {pairs} | {leagues} |")

    lines = [
        "> ## 速读摘要（TL;DR）",
        f"> 本库共 {total} 个真实爆冷案例，读不全也能用——按下方检索目录精确跳转到目标案例，不要全文吞。",
        ">",
        "> - **本文是什么**：已结案/待验证比赛的爆冷复盘库，每个案例含赛前预测、实际赛果、偏离原因。",
        f"> - **规模**：{total} 例；{lv_k}占比最高（{lv_p:.1f}%，{lv_v} 例）；"
        f"类型以「{ty_k}」为主（{ty_p:.1f}%，{ty_v} 例）；{lg_k}最多（{lg_v} 例）。",
        "> - **文档结构**：① 统计概览（联赛/等级/类型分布）② 高风险场景分析 ③ 改进建议汇总 ④ 爆冷案例详情（全文）。",
        "> - **怎么用**：想看某场 → 用下方「案例检索目录」按日期/对阵跳转；想找规律 → 读「统计概览」+「改进建议汇总」即可。",
        "> - **相关文档**：预警机制怎么用看 [`docs/upset_warning_guide.md`](docs/upset_warning_guide.md)；找其他文档看 [`docs/INDEX.md`](docs/INDEX.md)。",
        ">",
        "> ### 案例检索目录（按日期）",
        ">",
        "> | 日期 | 对阵 | 联赛 |",
        "> |---|---|---|",
        *dir_rows,
        ">",
        "> 详情见文末「## 爆冷案例详情」分节，各案例标题与上表对阵一致，可直接搜对阵名跳转。",
    ]
    return "\n".join(lines)


def main() -> None:
    lib = 爆冷案例库()
    lib.导出Markdown(MD_PATH)  # 生成全量正文（覆盖旧 md）
    body = open(MD_PATH, encoding="utf-8").read()

    tldr = build_tldr(lib)
    title = "# 爆冷案例库报告"
    if body.startswith(title):
        rest = body[len(title):].lstrip("\n")
        new_md = f"{title}\n\n{tldr}\n\n{rest}"
    else:
        new_md = f"{tldr}\n\n{body}"

    open(MD_PATH, "w", encoding="utf-8").write(new_md)
    n = new_md.count("\n") + 1
    print(f"已重建 {MD_PATH}：{len(lib.案例列表)} 例 | {n} 行")


if __name__ == "__main__":
    main()
