#!/usr/bin/env python3
"""每天中午统计五大联赛准确率与比分命中情况，推送一张飞书汇总卡片。

- 胜负(1X2)、比分与大小球读取通过指纹核验的最新代码全量CLI复算。
- 历史复算保持影子身份，不代表新赛前实战收益。
- 比分命中口径：实际比分命中模型 top1/top2/top3 预测比分中任意一个即算命中。
- 额外附「今日战报」：列出当天已完赛的五大联赛比赛及其胜负/比分是否命中。
- 只需 FEISHU_WEBHOOK_URL 即可发卡（无需 APP_ID/SECRET）。

用法:
    source feishu_credentials.sh
    python3 send_five_leagues_accuracy_card.py            # 当前赛季全量最新复算
    python3 send_five_leagues_accuracy_card.py --dry-run  # 只打印不发送
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from result_manager import ResultManager, LEAGUE_NAMES  # noqa: E402
from runtime.latest_accuracy import LatestAccuracyView  # noqa: E402
from result_manager_common import LEAGUE_SHORT_NAMES, PREDICTED_WINNER_TEXT  # noqa: E402
from feishu_enhanced_cards import FeishuEnhancedSender  # noqa: E402

# 五大联赛，固定展示顺序。
FIVE_LEAGUES = ["premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1"]


def _norm_score(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "").strip())


def _top123_candidate_scores(sample: Dict[str, Any]) -> List[str]:
    """只读取同次最新复算的前三比分，禁止跨版本并集扩大命中集合。"""
    return [_norm_score(s) for s in (sample.get("predicted_scores") or [])[:3]]


def collect_accuracy(rm: ResultManager, days: int) -> Dict[str, Any]:
    """计算总体与五大联赛各自的胜负/比分/大小球准确率。

    胜负(1X2)与大小球沿用 ResultManager.calculate_accuracy；
    比分命中改为「实际比分命中 top1/top2/top3 任意一个即算命中」，
    从统一样本重新统计后覆盖 score_* 字段。
    """
    overall = rm.calculate_accuracy(days=days)
    by_league: Dict[str, Dict[str, Any]] = {}
    for code in FIVE_LEAGUES:
        by_league[code] = rm.calculate_accuracy(league=code, days=days)

    # 用 top1/2/3 候选集重算比分命中，覆盖各 stats 的 score_* 字段。
    score_counts: Dict[Optional[str], List[int]] = {None: [0, 0]}  # code -> [hit, total]
    for code in FIVE_LEAGUES:
        score_counts[code] = [0, 0]
    for sample in rm._build_unified_prediction_samples(days=days).values():
        code = str(sample.get("league") or "")
        if code not in FIVE_LEAGUES:
            continue
        predicted_winner = sample.get("predicted_winner")
        actual_winner = sample.get("actual_winner")
        if predicted_winner not in PREDICTED_WINNER_TEXT or actual_winner not in PREDICTED_WINNER_TEXT:
            continue
        candidates = _top123_candidate_scores(sample)
        if not candidates:
            continue
        hit = _norm_score(sample.get("actual_score")) in candidates
        for key in (None, code):
            score_counts[key][1] += 1
            if hit:
                score_counts[key][0] += 1

    def _apply(stats: Dict[str, Any], key: Optional[str]) -> None:
        hit, total = score_counts.get(key, [0, 0])
        stats["correct_score_predictions"] = hit
        stats["total_score_predictions"] = total
        stats["score_accuracy"] = round(hit / total * 100, 2) if total else 0.0

    _apply(overall, None)
    for code in FIVE_LEAGUES:
        _apply(by_league[code], code)

    return {"overall": overall, "by_league": by_league}


def _kickoff_dt(match_date: str, match_time: str) -> Optional[datetime]:
    """把 match_date(+match_time) 拼成开球 datetime，解析失败返回 None。"""
    md = (match_date or "").strip()
    if not md:
        return None
    mt = (match_time or "").strip() or "00:00"
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(f"{md} {mt}", fmt)
        except ValueError:
            continue
    try:
        return datetime.strptime(md, "%Y-%m-%d")
    except ValueError:
        return None


def collect_latest_matchday(rm: ResultManager, days: int, today: str, lookback_hours: int = 20) -> Dict[str, Any]:
    """挑出「最近一轮已完赛」的五大联赛比赛，标注胜负/top1-3 比分是否命中。

    历史 bug：原实现按 `match_date == 今天` 严格过滤，但日报由 launchd 在 13:00 触发，
    而五大联赛多在当地晚上开踢，换算北京时间的开球日期(match_date)落在「昨天晚上~今天凌晨」。
    13:00 跑日报时，昨晚+今晨刚踢完的一整轮比赛 match_date 记的是昨天，被 `==今天` 全部漏掉，
    只剩当天白天极少数已完赛的场次（如 2 场）。

    单纯改成「取最大 match_date」也不行：同一轮周末比赛横跨「昨晚(9-12)~今晨(9-13 凌晨)」两个
    日历日，按单日聚合会把这一轮割裂，只拿到凌晨那一小撮。

    修复：改用「开球时刻的滚动时间窗」聚合——先取所有已完赛五大联赛比赛里最晚的开球时刻，
    再纳入其前 lookback_hours 小时内开球的全部已完赛比赛。这样「昨晚 20:00 ~ 今晨 03:00」的
    整轮比赛会被完整聚合，且自然排除更早那一轮（前晚凌晨场）。返回 {"date": 战报日期区间, "rows": [...]}。
    """
    samples = rm._build_unified_prediction_samples(days=days)
    finished: List[Dict[str, Any]] = []
    for sample in samples.values():
        if str(sample.get("league") or "") not in FIVE_LEAGUES:
            continue
        predicted_winner = sample.get("predicted_winner")
        actual_winner = sample.get("actual_winner")
        if predicted_winner not in PREDICTED_WINNER_TEXT or actual_winner not in PREDICTED_WINNER_TEXT:
            continue
        md = str(sample.get("match_date") or "")
        mt = str(sample.get("match_time") or "")
        kickoff = _kickoff_dt(md, mt)
        if kickoff is None:
            continue
        candidates = _top123_candidate_scores(sample)
        actual_score = _norm_score(sample.get("actual_score"))
        # DOUBLE_CHANCE(爆冷≥90) 双选场：命中口径为「实际结果 ∈ 双选并集」，与 calculate_accuracy
        # 同口径。非双选场按单一 predicted_winner 计分。方向文案标注「双选(弱队不败)」以透明化口径。
        dc_winners = [w for w in (sample.get("double_chance_winners") or []) if w in PREDICTED_WINNER_TEXT]
        if dc_winners:
            win_hit = actual_winner in set(dc_winners)
            winner_text = "双选:" + "/".join(PREDICTED_WINNER_TEXT.get(w, w) for w in dc_winners)
        else:
            win_hit = predicted_winner == actual_winner
            winner_text = PREDICTED_WINNER_TEXT.get(predicted_winner, predicted_winner)
        # 德甲大球 EV 影子标记（只读）：仅当该场备注含 `大球EV:` token（德甲 over 侧 edge≥阈值）
        # 才点亮。命中口径 = 实际总进球 > 盘口线（走盘/小球均视为未命中），仅供追踪后验，不计分。
        ou_ev = sample.get("ou_ev_signal") if isinstance(sample.get("ou_ev_signal"), dict) else None
        ou_ev_edge = None
        ou_ev_line = None
        ou_ev_hit: Optional[bool] = None
        if ou_ev:
            try:
                ou_ev_edge = float(ou_ev.get("edge")) if ou_ev.get("edge") is not None else None
            except (TypeError, ValueError):
                ou_ev_edge = None
            try:
                ou_ev_line = float(ou_ev.get("line")) if ou_ev.get("line") is not None else None
            except (TypeError, ValueError):
                ou_ev_line = None
            m = re.match(r"^(\d+)-(\d+)$", actual_score)
            if m and ou_ev_line is not None:
                total_goals = int(m.group(1)) + int(m.group(2))
                ou_ev_hit = total_goals > ou_ev_line
        finished.append({
            "kickoff": kickoff,
            "match_date": md,
            "league": str(sample.get("league") or ""),
            "home_team": sample.get("home_team") or "?",
            "away_team": sample.get("away_team") or "?",
            "match_time": mt,
            "actual_score": actual_score,
            "win_hit": win_hit,
            "double_chance": bool(dc_winners),
            "predicted_winner_text": winner_text,
            "predicted_scores": candidates,
            "score_hit": bool(candidates) and actual_score in candidates,
            "ou_ev_edge": ou_ev_edge,
            "ou_ev_line": ou_ev_line,
            "ou_ev_hit": ou_ev_hit,
        })
    if not finished:
        return {"date": today, "rows": []}
    # 以最晚开球时刻为锚，纳入其前 lookback_hours 小时内开球的全部已完赛比赛（= 最近一整轮）。
    latest_kickoff = max(r["kickoff"] for r in finished)
    window_start = latest_kickoff - timedelta(hours=lookback_hours)
    rows = [r for r in finished if window_start < r["kickoff"] <= latest_kickoff]
    rows.sort(key=lambda r: (r["kickoff"], FIVE_LEAGUES.index(r["league"])))
    dates = sorted({r["match_date"] for r in rows})
    date_label = dates[0] if len(dates) == 1 else f"{dates[0]}~{dates[-1]}"
    return {"date": date_label, "rows": rows}


def _acc_line(stats: Dict[str, Any]) -> str:
    """构造 `胜负 X% (n/N) · 比分 Y% (n/N)` 的紧凑行。"""
    win = f"{stats.get('win_accuracy', 0):.1f}% ({stats.get('correct_predictions', 0)}/{stats.get('total_predictions', 0)})"
    score = f"{stats.get('score_accuracy', 0):.1f}% ({stats.get('correct_score_predictions', 0)}/{stats.get('total_score_predictions', 0)})"
    return win, score


def build_card(data: Dict[str, Any], report_matchday: Dict[str, Any], days: int, now: datetime) -> Dict[str, Any]:
    overall = data["overall"]
    by_league = data["by_league"]
    report_date = report_matchday.get("date") or now.strftime("%Y-%m-%d")
    today_rows = report_matchday.get("rows") or []
    elements: List[Dict[str, Any]] = []

    ov_win, ov_score = _acc_line(overall)
    ou_line = ""
    if overall.get("total_ou_predictions"):
        ou_line = (
            f"\n**🎱 大小球**：{overall.get('ou_accuracy', 0):.1f}% "
            f"({overall.get('correct_ou_predictions', 0)}/{overall.get('total_ou_predictions', 0)})"
        )
    elements.append({
        "tag": "div",
        "fields": [
            {"is_short": True, "text": {"tag": "lark_md", "content": f"**✅ 胜负(1X2)命中**\n<font color='blue'>{ov_win}</font>"}},
            {"is_short": True, "text": {"tag": "lark_md", "content": f"**🎯 比分命中(top1/2/3)**\n<font color='green'>{ov_score}</font>"}},
        ],
        "padding": "12px 0",
        "background_style": "grey",
    })
    if ou_line:
        elements.append({"tag": "div", "text": {"tag": "lark_md", "content": ou_line.strip()}, "padding": "0 0 8px 0"})
    elements.append({"tag": "hr"})

    # 逐联赛
    elements.append({"tag": "div", "text": {"tag": "lark_md", "content": "**📈 各联赛命中率**（胜负 / 比分 top1/2/3）"}, "padding": "6px 0 0 0"})
    for code in FIVE_LEAGUES:
        stats = by_league.get(code, {})
        short = LEAGUE_SHORT_NAMES.get(code, code)
        total = stats.get("total_predictions", 0)
        if not total:
            elements.append({"tag": "div", "text": {"tag": "lark_md", "content": f"**{short}**：<font color='grey'>暂无已完赛样本</font>"}, "padding": "4px 0"})
            continue
        win, score = _acc_line(stats)
        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": f"**{short}**　✅ {win}　🎯 {score}"},
            "padding": "4px 0",
        })

    # 战报（最近一个已完赛比赛日：通常是昨晚+今晨那一轮）
    elements.append({"tag": "hr"})
    if today_rows:
        win_hits = sum(1 for r in today_rows if r["win_hit"])
        score_hits = sum(1 for r in today_rows if r["score_hit"])
        # 德甲大球 EV 影子标记的后验小结（只读，不并入胜负/比分口径）。
        ev_rows = [r for r in today_rows if r.get("ou_ev_edge") is not None]
        ev_settled = [r for r in ev_rows if r.get("ou_ev_hit") is not None]
        ev_hits = sum(1 for r in ev_settled if r.get("ou_ev_hit"))
        header_content = (
            f"**🗓️ 最近赛报（{report_date}，{len(today_rows)} 场已完赛）**\n"
            f"胜负命中 {win_hits}/{len(today_rows)} · 比分命中(top1/2/3) {score_hits}/{len(today_rows)}"
        )
        if ev_rows:
            header_content += (
                f"\n<font color='orange'>🐂 德甲大球EV影子 {ev_hits}/{len(ev_settled)} 命中</font>"
                f"<font color='grey'>（只读追踪，不计入命中率）</font>"
            )
        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": header_content},
            "padding": "6px 0",
            "background_style": "yellow",
        })
        for r in today_rows:
            short = LEAGUE_SHORT_NAMES.get(r["league"], r["league"])
            win_icon = "✅" if r["win_hit"] else "❌"
            score_icon = "🎯" if r["score_hit"] else "·"
            pred_scores = "/".join(r["predicted_scores"]) if r["predicted_scores"] else "-"
            ev_line = ""
            if r.get("ou_ev_edge") is not None:
                line_txt = f"{r['ou_ev_line']:g}" if r.get("ou_ev_line") is not None else "?"
                if r.get("ou_ev_hit") is True:
                    ev_icon = "✅"
                elif r.get("ou_ev_hit") is False:
                    ev_icon = "❌"
                else:
                    ev_icon = "·"
                ev_line = (
                    f"\n<font color='orange'>🐂 大球EV影子 edge{r['ou_ev_edge']:+.2f}@{line_txt} "
                    f"{ev_icon}(只读)</font>"
                )
            elements.append({
                "tag": "div",
                "text": {"tag": "lark_md", "content": (
                    f"[{short}] {r['home_team']} {r['actual_score'] or '?'} {r['away_team']}\n"
                    f"<font color='grey'>{win_icon}{r['predicted_winner_text']} {score_icon}预测比分 {pred_scores}</font>"
                    f"{ev_line}"
                )},
                "padding": "3px 0",
            })
    else:
        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": f"**🗓️ 最近赛报（{report_date}）**\n<font color='grey'>近{days}天暂无五大联赛已完赛比赛</font>"},
            "padding": "6px 0",
        })

    elements.append({"tag": "hr"})
    elements.append({
        "tag": "div",
        "text": {"tag": "lark_md", "content": (
            f"💡 统计口径：最新代码全量CLI历史复算，{' 至 '.join(data.get('date_range', []))}；三盘不全不计入。\n"
            f"{data.get('note', '历史影子证据，不代表新赛前实战收益。')}\n"
            f"🎯 比分命中 = 实际比分命中模型 top1/top2/top3 预测比分中任意一个即算命中。\n"
            f"🤖 {now.strftime('%Y-%m-%d %H:%M:%S')} · 仅供参考"
        )},
        "padding": "12px 0 0 0",
    })

    ov_total = overall.get("total_predictions", 0)
    return {
        "config": {"wide_screen_mode": True, "enable_forward": True},
        "header": {
            "title": {"tag": "plain_text", "content": "📊 五大联赛预测命中率日报"},
            "subtitle": {"tag": "plain_text", "content": f"{now.strftime('%Y-%m-%d')} · 最新代码赛季复算 · 共{ov_total}场样本"},
            "template": "blue",
        },
        "elements": elements,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="推送五大联赛准确率与 top3 比分命中日报卡片到飞书")
    parser.add_argument("--days", type=int, default=0, help="保留参数兼容；最新代码统计始终使用已认证的全量赛季")
    parser.add_argument("--webhook", default="", help="飞书 webhook，默认取环境变量 FEISHU_WEBHOOK_URL")
    parser.add_argument("--dry-run", action="store_true", help="只打印统计与卡片元素数量，不实际发送")
    args = parser.parse_args()

    now = datetime.now()
    today = now.strftime("%Y-%m-%d")

    rm = LatestAccuracyView()
    print("📊 校验并读取五大联赛最新代码赛季复算...")
    data = collect_accuracy(rm, args.days)
    data["date_range"] = rm.metrics["date_range"]
    data["evaluation_mode"] = rm.evaluation_mode
    data["note"] = rm.metrics["note"]
    data["input_provenance"] = rm.metrics.get("input_provenance", {})
    report_matchday = collect_latest_matchday(rm, args.days, today)

    ov = data["overall"]
    print(
        f"✅ 总体：胜负 {ov.get('win_accuracy', 0)}% "
        f"({ov.get('correct_predictions', 0)}/{ov.get('total_predictions', 0)}) · "
        f"比分 top1/2/3 {ov.get('score_accuracy', 0)}% "
        f"({ov.get('correct_score_predictions', 0)}/{ov.get('total_score_predictions', 0)})"
    )
    for code in FIVE_LEAGUES:
        s = data["by_league"][code]
        print(f"   {LEAGUE_NAMES.get(code, code)}: 胜负 {s.get('win_accuracy', 0)}% · 比分top1/2/3 {s.get('score_accuracy', 0)}% (样本 {s.get('total_predictions', 0)})")
    print(f"🗓️ 最近赛报（{report_matchday.get('date')}）已完赛五大联赛比赛：{len(report_matchday.get('rows') or [])} 场")

    card = build_card(data, report_matchday, args.days, now)

    if args.dry_run:
        print(f"🧪 dry-run：卡片包含 {len(card['elements'])} 个元素，未发送。")
        return 0

    webhook = args.webhook or os.environ.get("FEISHU_WEBHOOK_URL")
    if not webhook:
        print("❌ 缺少 webhook：请先 source feishu_credentials.sh 或传 --webhook")
        return 1

    print(f"📤 发送卡片（{len(card['elements'])} 个元素）...")
    sender = FeishuEnhancedSender(webhook)
    ok = sender.send_card(card)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
