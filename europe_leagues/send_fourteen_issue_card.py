#!/usr/bin/env python3
"""把足彩14场某期的预测结果推送为一张飞书汇总卡片。

默认重新抓取最新盘口/阵容快照（force_refresh_odds=True），
从 analyze_issue_as_json 拿到结构化结果后，构建一张紧凑的 14 场汇总卡片。

用法:
    source feishu_credentials.sh
    python3 send_fourteen_issue_card.py --issue 26116
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import domain.fourteen_issue_prediction as fip

EUROPE_LEAGUES_ROOT = os.path.dirname(os.path.abspath(__file__))

PRED_ICONS = {"主胜": "🏠", "平局": "🤝", "客胜": "✈️"}
UPSET_ICONS = {"低": "🟢", "中": "🟡", "中高": "🟠", "高": "🔴"}


def _build_rows(report: Dict[str, Any], *, base_dir=None) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for item in report.get("predictions", []):
        if not isinstance(item, dict):
            continue
        base = {
            "slot": item.get("slot"),
            "league": str(item.get("league_name") or "-"),
            "match": f"{item.get('home_team')} vs {item.get('away_team')}",
            "mode": str(item.get("mode") or "-"),
        }
        if item.get("error"):
            base.update({"prediction": "抓取失败", "confidence": 0.0, "error": item["error"]})
            rows.append(base)
            continue
        from domain.publication import delivery_prediction
        result = delivery_prediction(item.get("result") if isinstance(item.get("result"), dict) else {},
                                     base_dir=base_dir)
        base["match"] = f"{result.get('home_team') or item.get('home_team')} vs {result.get('away_team') or item.get('away_team')}"
        if result.get("prediction_blocked"):
            base.update(blocked=True, prediction="阻断", confidence=0.0,
                        blocked_reason=result.get("blocked_reason") or "publication_rejected")
            rows.append(base)
            continue
        probs = fip._final_probabilities(result)
        ranked = sorted(probs.values(), reverse=True)
        gap = ranked[0] - ranked[1] if len(ranked) >= 2 else 0.0
        ou = fip._ou_detail(result)
        note = fip._note_summary(result)
        prediction = fip._prediction_label(result)
        confidence = fip._confidence_value(result)
        upset = fip._upset_reassessment(
            {
                "prediction": prediction,
                "confidence": confidence,
                "gap": gap,
                "note": note,
                "league": base["league"],
                "ou": ou,
                "probs": probs,
            }
        )
        base.update(
            {
                "prediction": prediction,
                "confidence": confidence,
                "gap": gap,
                "probs": probs,
                "ou": ou,
                "score": fip._score_summary(result),
                "note": note,
                "upset_level": upset["level"],
                "upset_score": upset["score"],
                "advice": fip._selection_advice(result),
                "blocked": bool(result.get("prediction_blocked")),
            }
        )
        rows.append(base)
    rows.sort(key=lambda r: (r.get("slot") or 99))
    return rows


def _ou_text(ou: Dict[str, Any]) -> str:
    if not ou or not ou.get("available"):
        return "盘口缺失"
    line = ou.get("line")
    line_label = f"{float(line):g}" if isinstance(line, (int, float)) else "?"
    if ou.get("neutral"):
        return f"中性{line_label}"
    conf = float(ou.get("confidence") or 0.0)
    return f"{ou.get('direction')}{line_label}({conf:.0%})"


def build_issue_card(report: Dict[str, Any], match_date: str, *, base_dir=None) -> Dict[str, Any]:
    issue = report.get("issue")
    rows = _build_rows(report, base_dir=base_dir)
    ok_rows = [r for r in rows if not r.get("error") and not r.get("blocked")]
    home_wins = sum(1 for r in ok_rows if r["prediction"] == "主胜")
    draws = sum(1 for r in ok_rows if r["prediction"] == "平局")
    away_wins = sum(1 for r in ok_rows if r["prediction"] == "客胜")
    avg_conf = (sum(r["confidence"] for r in ok_rows) / len(ok_rows) * 100) if ok_rows else 0.0

    elements: List[Dict[str, Any]] = []
    elements.append(
        {
            "tag": "div",
            "fields": [
                {
                    "is_short": True,
                    "text": {
                        "tag": "lark_md",
                        "content": f"**📊 预测分布**\n🏠主胜 {home_wins} | 🤝平 {draws} | ✈️客胜 {away_wins}",
                    },
                },
                {
                    "is_short": True,
                    "text": {
                        "tag": "lark_md",
                        "content": f"**🎯 平均信心**\n<font color='blue'>{avg_conf:.1f}%</font>",
                    },
                },
            ],
            "padding": "12px 0",
            "background_style": "grey",
        }
    )
    elements.append({"tag": "hr"})

    # 逐场紧凑行
    for r in rows:
        icon = PRED_ICONS.get(r.get("prediction"), "⚽")
        head = f"**#{r['slot']} [{r['league']}]** {r['match']}"
        if r.get("error"):
            elements.append(
                {
                    "tag": "div",
                    "text": {"tag": "lark_md", "content": f"{head}\n⚠️ 抓取失败：{r['error'][:40]}"},
                    "padding": "6px 0",
                }
            )
            continue
        if r.get("blocked"):
            elements.append({
                "tag": "div", "text": {"tag": "lark_md",
                "content": f"{head}\n⚠️ 预测阻断：{r['blocked_reason']}"},
                "padding": "6px 0"})
            continue
        upset_icon = UPSET_ICONS.get(r.get("upset_level"), "🟢")
        line2 = (
            f"{icon} **{r['prediction']}** {r['confidence']*100:.1f}% · "
            f"比分 {r['score']} · {_ou_text(r.get('ou'))} · "
            f"冷门{upset_icon}{r.get('upset_level')}"
        )
        line3 = f"<font color='grey'>{r.get('advice')}</font>"
        elements.append(
            {
                "tag": "div",
                "text": {"tag": "lark_md", "content": f"{head}\n{line2}\n{line3}"},
                "padding": "6px 0",
            }
        )

    # 亮点提炼
    strong = [r for r in ok_rows if r["confidence"] >= 0.55]
    high_upset = [r for r in ok_rows if r.get("upset_level") in ("高", "中高")]
    elements.append({"tag": "hr"})
    highlight_lines = []
    if strong:
        highlight_lines.append(
            "**💪 强胆候选(置信≥55%)**：" + "、".join(f"#{r['slot']} {r['match']}({r['confidence']*100:.0f}%)" for r in strong)
        )
    if high_upset:
        highlight_lines.append(
            "**🚨 高爆冷(建议复选)**：" + "、".join(f"#{r['slot']} {r['match']}" for r in high_upset)
        )
    if highlight_lines:
        elements.append(
            {
                "tag": "div",
                "text": {"tag": "lark_md", "content": "\n".join(highlight_lines)},
                "padding": "8px 0",
                "background_style": "yellow",
            }
        )

    elements.append(
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": (
                    f"💡 数据源：澳客14场专页(MatchID直取) · 轻量场融合盘口+阵容(身价/伤停)\n"
                    f"🤖 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} · 仅供参考"
                ),
            },
            "padding": "12px 0 0 0",
        }
    )

    return {
        "config": {"wide_screen_mode": True, "enable_forward": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"🏆 足彩14场 第{issue}期 智能预测"},
            "subtitle": {"tag": "plain_text", "content": f"{match_date} · 14场 · AI融合分析"},
            "template": "purple",
        },
        "elements": elements,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="推送足彩14场某期预测汇总卡片到飞书")
    parser.add_argument("--issue", required=True, help="足彩14场期号，例如 26116")
    parser.add_argument("--match-date", default="", help="卡片副标题显示的日期，默认取当天")
    parser.add_argument("--webhook", default="", help="飞书 webhook，默认取环境变量")
    parser.add_argument("--refresh", action="store_true", help="兼容旧参数；当前默认已强制重抓盘口")
    parser.add_argument(
        "--no-refresh-odds",
        action="store_true",
        help="调试/离线回归用：复用本地盘口缓存，不能作为最新预测依据",
    )
    args = parser.parse_args()

    webhook = args.webhook or os.environ.get("FEISHU_WEBHOOK_URL")
    if not webhook:
        print("❌ 缺少 webhook：请先 source feishu_credentials.sh 或传 --webhook")
        return 1

    force_refresh_odds = not bool(args.no_refresh_odds)
    match_date = args.match_date or datetime.now().strftime("%Y-%m-%d")
    print(f"📊 生成第{args.issue}期结构化预测（强制刷新盘口={force_refresh_odds}）...")
    if not force_refresh_odds:
        print("⚠️ 当前为离线/调试模式：复用本地缓存，不能标记为最新预测。")
    report = fip.analyze_issue_as_json(
        base_dir=EUROPE_LEAGUES_ROOT,
        issue=args.issue,
        source="sfc",
        force_refresh_odds=force_refresh_odds,
        write_output=False,
    )
    print(
        f"✅ 结构化完成：成功{report.get('success_count')} / 阻断{report.get('blocked_count')} / 失败{report.get('error_count')}"
    )

    from domain.external_delivery import send_aggregate_card
    entries = []
    for item in report.get("predictions", []):
        source = item.get("result") or {
            "home_team": item.get("home_team"), "away_team": item.get("away_team"),
            "prediction_blocked": True, "blocked_reason": "market_fetch_failed"}
        entries.append({**item, "result": source})
    ok = send_aggregate_card(
        EUROPE_LEAGUES_ROOT, webhook, entries,
        metadata={"layout": "fourteen", "issue": args.issue, "match_date": match_date})
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
