#!/usr/bin/env python3
"""预测准确率仪表盘生成器。

复用已通过指纹校验的最新代码全量CLI历史复算，
导出一个**自包含、可在浏览器直接打开**的 HTML 仪表盘 accuracy_dashboard.html。

- 不发起任何网络请求、不改动任何数据，只读统计。
- 数据口径与 `prediction_system.py accuracy` 完全一致（同一 LatestAccuracyView）。

用法：
    python3 scripts/build_accuracy_dashboard.py
    python3 scripts/build_accuracy_dashboard.py --days 3650 --output accuracy_dashboard.html
"""

from __future__ import annotations

import argparse
from html import escape
import json
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from domain.note_parsing import (  # noqa: E402
    parse_predicted_narrative,
    parse_predicted_ou,
    parse_predicted_scores,
    parse_predicted_stake,
    parse_predicted_winner,
)
from result_manager import LEAGUE_NAMES, LEAGUE_SHORT_NAMES, ResultManager  # noqa: E402

WINNER_TEXT = {"home": "主胜", "draw": "平局", "away": "客胜"}

# 三大统计分组
FIVE_LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")

# 世界杯已从本仪表盘移除：数据采集与前端展示均不含世界杯赛事。
EXCLUDED_LEAGUES = ("world_cup",)

# 五大联赛在页面内的固定层级顺序（用于按联赛分区展示）。
LEAGUE_ORDER = {code: idx for idx, code in enumerate(FIVE_LEAGUES)}


def _group_of(code: str | None) -> str:
    """把联赛代码归入两大分组之一：five（五大联赛）/ others（非五大联赛）。"""
    if code in FIVE_LEAGUES:
        return "five"
    return "others"


def _empty_agg() -> dict:
    return {
        "total": 0,
        "correct": 0,
        "total_score": 0,
        "correct_score": 0,
        "total_ou": 0,
        "correct_ou": 0,
    }


def _finalize_agg(agg: dict) -> dict:
    agg["win_accuracy"] = round(agg["correct"] / agg["total"] * 100, 2) if agg["total"] else 0.0
    agg["score_accuracy"] = round(agg["correct_score"] / agg["total_score"] * 100, 2) if agg["total_score"] else 0.0
    agg["ou_accuracy"] = round(agg["correct_ou"] / agg["total_ou"] * 100, 2) if agg["total_ou"] else 0.0
    return agg


def _winner_label(home: str, away: str, code: str | None) -> str:
    if code == "home":
        return f"{home} 胜"
    if code == "away":
        return f"{away} 胜"
    if code == "draw":
        return "平局"
    return "—"


def _normalize_ou(value) -> dict | None:
    """把预测大小球归一为 {'side': '大'/'小', 'line': float}。兼容多种存储形态。"""
    if not value:
        return None
    if isinstance(value, dict):
        side = str(value.get("side") or "").strip()
        line = value.get("line")
        if side in ("大", "小") and line is not None:
            try:
                return {"side": side, "line": float(line)}
            except (TypeError, ValueError):
                return None
        return None
    text = str(value).strip()
    if not text:
        return None
    side = "大" if "大" in text else ("小" if "小" in text else "")
    if not side:
        return None
    import re as _re

    m = _re.search(r"(\d+(?:\.\d+)?)", text)
    if not m:
        return None
    return {"side": side, "line": float(m.group(1))}


def _parse_score_pair(score: str) -> tuple[int, int] | None:
    import re as _re

    m = _re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", str(score or ""))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def _fmt_line(line: float) -> str:
    return str(int(line)) if float(line).is_integer() else str(line)


def _display_scores(predicted_scores: list, top_scores: list, limit: int = 3) -> list[str]:
    """合并出"最多 limit 个"候选比分用于展示。

    优先用备注解析出的 predicted_scores（已按预测方向对齐），再用 archive 的
    top_scores（含概率的模型原始 Top-N）补足到 limit 个，去重且保持顺序。
    这样即使某场的 predicted_scores 只存了 2 个，也能补到 3 个候选比分。
    """
    out: list[str] = []
    for sc in predicted_scores or []:
        s = str(sc).strip()
        if s and s not in out:
            out.append(s)
        if len(out) >= limit:
            return out
    for item in top_scores or []:
        if isinstance(item, (list, tuple)) and item:
            s = str(item[0]).strip()
        else:
            s = str(item).strip()
        if s and s not in out:
            out.append(s)
        if len(out) >= limit:
            break
    return out


def collect_dashboard_data(rm: ResultManager, days: int) -> dict:
    """从 ResultManager 拉取真实统计，整理为前端需要的结构。

    准确率拆为两大分组：five（五大联赛）/ others（非五大联赛）。世界杯已移除，不纳入统计。
    另附赛程（未结束赛事）滚动数据，预测从赛程备注中解析。
    逐场明细与赛程在前端按联赛（英超/西甲/意甲/德甲/法甲…）分区展示。
    """
    overall = rm.calculate_accuracy(days=days)

    # 各联赛准确率（带分组归属）
    by_league = []
    for code in LEAGUE_NAMES:
        if code in EXCLUDED_LEAGUES:
            continue
        stats = rm.calculate_accuracy(league=code, days=days)
        if int(stats.get("total_predictions", 0) or 0) <= 0:
            continue
        by_league.append(
            {
                "code": code,
                "group": _group_of(code),
                "name": LEAGUE_NAMES.get(code, code),
                "short": LEAGUE_SHORT_NAMES.get(code, code),
                "order": LEAGUE_ORDER.get(code, 99),
                "total": int(stats.get("total_predictions", 0) or 0),
                "correct": int(stats.get("correct_predictions", 0) or 0),
                "win_accuracy": float(stats.get("win_accuracy", 0.0) or 0.0),
                "score_accuracy": float(stats.get("score_accuracy", 0.0) or 0.0),
                "ou_accuracy": float(stats.get("ou_accuracy", 0.0) or 0.0),
                "total_ou": int(stats.get("total_ou_predictions", 0) or 0),
            }
        )
    by_league.sort(key=lambda x: (-x["total"], -x["win_accuracy"]))

    # 两大分组聚合
    groups = {"five": _empty_agg(), "others": _empty_agg()}

    matches = []
    samples = rm._build_unified_prediction_samples(days=days)
    for mid, s in samples.items():
        code = s.get("league")
        if code in EXCLUDED_LEAGUES:
            continue
        pw = s.get("predicted_winner")
        aw = s.get("actual_winner")
        if pw not in WINNER_TEXT or aw not in WINNER_TEXT:
            continue
        grp = _group_of(code)
        pred_scores = [str(x).strip() for x in (s.get("predicted_scores") or []) if str(x).strip()]
        display_scores = _display_scores(pred_scores, s.get("top_scores") or [], limit=3)
        actual_score = str(s.get("actual_score") or "").strip()
        score_hit = bool(pred_scores) and actual_score in pred_scores

        # 逐场大小球判定：预测方向/盘口 vs 实际总进球
        ou = _normalize_ou(s.get("predicted_ou"))
        ou_pred_label = ""
        ou_actual_label = ""
        ou_status = ""  # hit / miss / push / ""
        score_pair = _parse_score_pair(actual_score)
        if ou:
            ou_pred_label = f"{ou['side']}{_fmt_line(ou['line'])}"
            if score_pair is not None:
                total = score_pair[0] + score_pair[1]
                line = float(ou["line"])
                if abs(total - line) < 1e-9:
                    ou_status = "push"
                    ou_actual_label = f"{total}球 走水"
                else:
                    actual_side = "大" if total > line else "小"
                    ou_status = "hit" if actual_side == ou["side"] else "miss"
                    ou_actual_label = f"{total}球·{actual_side}"

        # 累加到所属分组
        agg = groups[grp]
        agg["total"] += 1
        if pw == aw:
            agg["correct"] += 1
        if pred_scores:
            agg["total_score"] += 1
            if score_hit:
                agg["correct_score"] += 1

        matches.append(
            {
                "match_id": mid,
                "league": code,
                "group": grp,
                "league_short": LEAGUE_SHORT_NAMES.get(code, code or "—"),
                "league_name": LEAGUE_NAMES.get(code, code or "—"),
                "league_order": LEAGUE_ORDER.get(code, 99),
                "date": s.get("match_date") or "",
                "time": s.get("match_time") or "",
                "home": s.get("home_team") or "",
                "away": s.get("away_team") or "",
                "predicted_winner": pw,
                "predicted_winner_label": _winner_label(s.get("home_team") or "", s.get("away_team") or "", pw),
                "actual_winner": aw,
                "actual_winner_label": _winner_label(s.get("home_team") or "", s.get("away_team") or "", aw),
                "win_hit": pw == aw,
                "predicted_scores": display_scores,
                "actual_score": actual_score,
                "score_hit": score_hit,
                "has_score": bool(pred_scores) and bool(actual_score),
                "ou_pred_label": ou_pred_label,
                "ou_actual_label": ou_actual_label,
                "ou_status": ou_status,
                "market_grade": str(s.get("market_grade") or "").strip(),
                "market_style": str(s.get("market_style") or "").strip(),
                "recommended_market": str(s.get("recommended_market") or "").strip(),
                "recommended_secondary_markets": [
                    str(item).strip() for item in (s.get("recommended_secondary_markets") or []) if str(item).strip()
                ],
                "market_caution": bool(s.get("market_caution")),
                "market_avoid": bool(s.get("market_avoid")),
                "market_note": str(s.get("market_note") or "").strip(),
            }
        )
    matches.sort(key=lambda m: (m["date"], m["time"]), reverse=True)

    # 大小球命中并入分组（calculate_accuracy 的口径，已含在 by_league 中，按联赛回填分组）
    for lg in by_league:
        agg = groups[lg["group"]]
        agg["total_ou"] += lg["total_ou"]
        # 由 ou_accuracy 反推命中场次
        agg["correct_ou"] += int(round(lg["ou_accuracy"] / 100.0 * lg["total_ou"]))

    for key in groups:
        _finalize_agg(groups[key])

    # 赛程（未结束赛事），预测从备注解析
    schedule = []
    for row in rm._iter_teams_rows():
        code = row.get("league")
        if code in EXCLUDED_LEAGUES:
            continue
        score_text = str(row.get("score_text") or "").strip()
        if score_text and score_text not in ("-", "—", "VS", "vs"):
            continue  # 已有比分=已结束，归入历史不进赛程
        note = str(row.get("note") or "")
        pw = parse_predicted_winner(note)
        ou = parse_predicted_ou(note)
        scores = parse_predicted_scores(note)
        stake = parse_predicted_stake(note)
        narrative = parse_predicted_narrative(note)
        schedule.append(
            {
                "league": code,
                "group": _group_of(code),
                "league_short": LEAGUE_SHORT_NAMES.get(code, code or "—"),
                "league_name": LEAGUE_NAMES.get(code, code or "—"),
                "league_order": LEAGUE_ORDER.get(code, 99),
                "date": row.get("match_date") or "",
                "time": row.get("match_time") or "",
                "home": row.get("home_team") or "",
                "away": row.get("away_team") or "",
                "status": note.strip()[:12] if note.strip() else "未开始",
                "predicted_winner_label": _winner_label(
                    row.get("home_team") or "", row.get("away_team") or "", pw
                )
                if pw
                else "",
                "predicted_scores": scores[:3],
                "predicted_ou": (f"{ou['side']}{ou['line']}" if ou else ""),
                "predicted_stake": stake or "",
                "narrative": narrative or "",
                "market_grade": "",
                "market_style": "",
                "recommended_market": "",
                "recommended_secondary_markets": [],
                "market_caution": False,
                "market_avoid": False,
                "market_note": "",
            }
        )
    schedule.sort(key=lambda m: (m["date"], m["time"]))

    def _slice_stats(items: list[dict], *, include_ou: bool = True) -> dict:
        total = len(items)
        win_hit = sum(1 for item in items if item.get("win_hit"))
        score_rows = [item for item in items if item.get("has_score")]
        score_hit = sum(1 for item in score_rows if item.get("score_hit"))
        ou_rows = [item for item in items if item.get("ou_status") in ("hit", "miss")]
        ou_hit = sum(1 for item in ou_rows if item.get("ou_status") == "hit")
        return {
            "matches": total,
            "win_accuracy": round(win_hit / total * 100, 2) if total else 0.0,
            "score_accuracy": round(score_hit / len(score_rows) * 100, 2) if score_rows else 0.0,
            "ou_accuracy": round(ou_hit / len(ou_rows) * 100, 2) if include_ou and ou_rows else 0.0,
        }

    market_slices = {
        "all": _slice_stats(matches),
        "grade_s": _slice_stats([m for m in matches if str(m.get("market_grade") or "").startswith("S")]),
        "grade_a": _slice_stats([m for m in matches if str(m.get("market_grade") or "") in ("A", "A-")]),
        "grade_specialized": _slice_stats([m for m in matches if str(m.get("market_grade") or "") == "specialized"]),
        "ah_primary": _slice_stats([m for m in matches if str(m.get("recommended_market") or "") == "ah"]),
        "one_x_two_primary": _slice_stats([m for m in matches if str(m.get("recommended_market") or "") == "1x2"]),
        "top3_secondary": _slice_stats([m for m in matches if "top3" in [str(item).strip() for item in (m.get("recommended_secondary_markets") or [])]]),
        "style_deep_direction": _slice_stats([m for m in matches if str(m.get("market_style") or "") == "deep-direction-selective-ou"]),
        "style_strong_home": _slice_stats([m for m in matches if str(m.get("market_style") or "") == "strong-home-deep-direction"]),
        "caution_tagged": _slice_stats([m for m in matches if m.get("market_caution")]),
        "avoid_tagged": _slice_stats([m for m in matches if m.get("market_avoid")]),
    }
    baseline_effect = market_slices.get("all") or {"win_accuracy": 0.0, "score_accuracy": 0.0, "ou_accuracy": 0.0}
    for stats in market_slices.values():
        stats["win_delta"] = round(float(stats.get("win_accuracy") or 0.0) - float(baseline_effect.get("win_accuracy") or 0.0), 2)
        stats["score_delta"] = round(float(stats.get("score_accuracy") or 0.0) - float(baseline_effect.get("score_accuracy") or 0.0), 2)
        stats["ou_delta"] = round(float(stats.get("ou_accuracy") or 0.0) - float(baseline_effect.get("ou_accuracy") or 0.0), 2)

    # 让球盘（亚盘）cover 命中率：复用 ResultManager 常驻统计，整理为前端结构。
    ah_report = rm.calculate_asian_handicap_report(days=days)
    ah_by_league = []
    for code, summary in (ah_report.get("by_league") or {}).items():
        if code in EXCLUDED_LEAGUES:
            continue
        ah_by_league.append(
            {
                "code": code,
                "name": LEAGUE_NAMES.get(code, code),
                "short": LEAGUE_SHORT_NAMES.get(code, code),
                "order": LEAGUE_ORDER.get(code, 99),
                "settleable_count": int(summary.get("settleable_count", 0) or 0),
                "push_count": int(summary.get("push_count", 0) or 0),
                "direction_hit": int(summary.get("direction_hit", 0) or 0),
                "direction_hit_rate": float(summary.get("direction_hit_rate", 0.0) or 0.0),
                "score_pick_count": int(summary.get("score_pick_count", 0) or 0),
                "score_hit": int(summary.get("score_hit", 0) or 0),
                "score_hit_rate": float(summary.get("score_hit_rate", 0.0) or 0.0),
                "home_cover_baseline_rate": float(summary.get("home_cover_baseline_rate", 0.0) or 0.0),
            }
        )
    ah_by_league.sort(key=lambda x: (-x["settleable_count"], x["order"]))

    ah_by_bucket = []
    for bucket, summary in (ah_report.get("by_line_bucket") or {}).items():
        ah_by_bucket.append(
            {
                "bucket": str(bucket),
                "settleable_count": int(summary.get("settleable_count", 0) or 0),
                "push_count": int(summary.get("push_count", 0) or 0),
                "direction_hit": int(summary.get("direction_hit", 0) or 0),
                "direction_hit_rate": float(summary.get("direction_hit_rate", 0.0) or 0.0),
                "home_cover_baseline_rate": float(summary.get("home_cover_baseline_rate", 0.0) or 0.0),
            }
        )
    ah_by_bucket.sort(key=lambda x: -x["settleable_count"])

    asian_handicap = {
        "overall": ah_report.get("overall") or {},
        "by_league": ah_by_league,
        "by_line_bucket": ah_by_bucket,
    }

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "days": days,
        "overall": {
            "total": int(overall.get("total_predictions", 0) or 0),
            "correct": int(overall.get("correct_predictions", 0) or 0),
            "win_accuracy": float(overall.get("win_accuracy", 0.0) or 0.0),
            "score_accuracy": float(overall.get("score_accuracy", 0.0) or 0.0),
            "correct_score": int(overall.get("correct_score_predictions", 0) or 0),
            "total_score": int(overall.get("total_score_predictions", 0) or 0),
            "ou_accuracy": float(overall.get("ou_accuracy", 0.0) or 0.0),
            "total_ou": int(overall.get("total_ou_predictions", 0) or 0),
            "correct_ou": int(overall.get("correct_ou_predictions", 0) or 0),
        },
        "groups": groups,
        "by_league": by_league,
        "matches": matches,
        "schedule": schedule,
        "market_effects": market_slices,
        "asian_handicap": asian_handicap,
    }


def render_html(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    # 数据通过 <script> JSON 注入，前端纯静态渲染，无外部依赖。
    scope = {
        "historical_shadow_replay": "最新代码历史复算，非新赛前实战收益；三盘不全不计入",
        "postmatch_refetch_research": "最新重抓盘口研究复算：赛后采集，非赛前实战准确率；缺盘口不使用旧数据补位",
    }.get(data.get("evaluation_mode"), "历史归档统计，可能包含不同代码版本")
    return _HTML_TEMPLATE.replace("__DASHBOARD_DATA__", payload).replace("__ACCURACY_SCOPE__", scope)


def render_unavailable(reason: str) -> str:
    return (
        '<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>最新准确率待重算</title><body style="font:18px system-ui;'
        'background:#101820;color:#e8edf3;padding:8vw;line-height:1.8">'
        '<h1>最新准确率待重算</h1><p>' + escape(reason) + '</p>'
        '<p>旧批次已退出最新入口。重抓完成后将执行全量正式CLI研究复算，'
        '校验输入与代码指纹并更新本页。</p></body></html>')


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>足球预测准确率仪表盘</title>
<style>
  :root {
    --bg: #070b16;
    --bg-soft: #0e1626;
    --card: rgba(255,255,255,0.045);
    --card-border: rgba(255,255,255,0.09);
    --text: #eef2ff;
    --muted: #8a96b3;
    --accent: #5b8cff;
    --accent2: #22d3ee;
    --green: #34d399;
    --red: #fb7185;
    --amber: #fbbf24;
    --shadow: 0 18px 48px rgba(0,0,0,0.45);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html { scroll-behavior: smooth; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    background: radial-gradient(1200px 700px at 12% -8%, #16224a 0%, transparent 55%),
                radial-gradient(1000px 600px at 100% 0%, #0c2e3a 0%, transparent 50%),
                var(--bg);
    color: var(--text);
    min-height: 100vh;
    padding: 0 0 80px;
    -webkit-font-smoothing: antialiased;
  }
  .wrap { max-width: 1180px; margin: 0 auto; padding: 0 22px; }

  header.hero {
    padding: 56px 0 30px;
    text-align: center;
  }
  .hero h1 {
    font-size: clamp(26px, 4.4vw, 44px);
    font-weight: 800;
    letter-spacing: 0.5px;
    background: linear-gradient(92deg, #fff 0%, #9ec2ff 55%, #5be0ff 100%);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
  }
  .hero p { margin-top: 12px; color: var(--muted); font-size: 14px; }
  .hero .meta { margin-top: 18px; display: inline-flex; gap: 10px; flex-wrap: wrap; justify-content: center; }
  .pill {
    font-size: 12px; color: #cdd8f5; padding: 6px 14px; border-radius: 999px;
    background: var(--card); border: 1px solid var(--card-border);
  }

  .kpis {
    display: grid; gap: 18px; margin-top: 14px;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  }
  .kpi {
    position: relative; overflow: hidden;
    background: var(--card); border: 1px solid var(--card-border);
    border-radius: 20px; padding: 24px 22px; box-shadow: var(--shadow);
    backdrop-filter: blur(8px);
    transition: transform .25s ease, border-color .25s ease;
  }
  .kpi:hover { transform: translateY(-4px); border-color: rgba(91,140,255,0.5); }
  .kpi .label { font-size: 13px; color: var(--muted); display: flex; align-items: center; gap: 8px; }
  .kpi .value { font-size: 40px; font-weight: 800; margin-top: 10px; line-height: 1; }
  .kpi .value small { font-size: 18px; font-weight: 700; opacity: .7; }
  .kpi .sub { margin-top: 10px; font-size: 12.5px; color: var(--muted); }
  .ring {
    position: absolute; right: -26px; top: -26px; width: 110px; height: 110px;
    border-radius: 50%; opacity: .22; filter: blur(2px);
  }
  .kpi.win .ring { background: radial-gradient(circle, var(--accent), transparent 70%); }
  .kpi.score .ring { background: radial-gradient(circle, var(--amber), transparent 70%); }
  .kpi.ou .ring { background: radial-gradient(circle, var(--accent2), transparent 70%); }
  .kpi.total .ring { background: radial-gradient(circle, var(--green), transparent 70%); }

  .progress { height: 7px; border-radius: 999px; background: rgba(255,255,255,0.08); margin-top: 14px; overflow: hidden; }
  .progress > span { display: block; height: 100%; border-radius: 999px; }
  .bar-win { background: linear-gradient(90deg, var(--accent), #8ab4ff); }
  .bar-score { background: linear-gradient(90deg, var(--amber), #ffe08a); }
  .bar-ou { background: linear-gradient(90deg, var(--accent2), #7defff); }

  .section { margin-top: 46px; }
  .section-head { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 16px; flex-wrap: wrap; gap: 8px; }
  .section-head h2 { font-size: 19px; font-weight: 700; }
  .section-head .hint { font-size: 12.5px; color: var(--muted); }

  /* 联赛横向滑动 */
  .scroller {
    display: flex; gap: 16px; overflow-x: auto; padding: 6px 2px 18px;
    scroll-snap-type: x mandatory; -webkit-overflow-scrolling: touch;
  }
  .scroller::-webkit-scrollbar { height: 8px; }
  .scroller::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.16); border-radius: 999px; }
  .league-card {
    scroll-snap-align: start; flex: 0 0 230px; min-width: 230px;
    background: var(--card); border: 1px solid var(--card-border);
    border-radius: 18px; padding: 20px; box-shadow: var(--shadow);
    transition: transform .2s ease, border-color .2s ease;
  }
  .league-card:hover { transform: translateY(-3px); border-color: rgba(34,211,238,0.45); }
  .league-card .lg-name { font-size: 16px; font-weight: 700; display: flex; align-items: center; justify-content: space-between; }
  .league-card .badge { font-size: 11px; padding: 3px 9px; border-radius: 999px; background: rgba(91,140,255,0.16); color: #aec3ff; }
  .league-card .big { font-size: 32px; font-weight: 800; margin: 14px 0 2px; }
  .league-card .rowline { display: flex; justify-content: space-between; font-size: 12.5px; color: var(--muted); margin-top: 8px; }
  .league-card .rowline b { color: var(--text); font-weight: 600; }

  /* 过滤器 */
  .filters { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 16px; }
  .chip {
    font-size: 13px; padding: 7px 15px; border-radius: 999px; cursor: pointer; user-select: none;
    background: var(--card); border: 1px solid var(--card-border); color: var(--muted);
    transition: all .18s ease;
  }
  .chip:hover { color: var(--text); }
  .chip.active { background: linear-gradient(92deg, var(--accent), var(--accent2)); color: #04101f; border-color: transparent; font-weight: 700; }
  .chip .chip-count {
    display: inline-block; margin-left: 5px; padding: 0 6px; border-radius: 999px;
    font-size: 11px; font-weight: 700; background: rgba(255,255,255,0.09); color: inherit;
  }
  .chip.active .chip-count { background: rgba(4,16,31,0.18); }

  /* 赛事明细滚动列表 */
  .matches {
    max-height: 560px; overflow-y: auto; padding-right: 6px;
    display: flex; flex-direction: column; gap: 12px;
    scroll-snap-type: y proximity;
  }
  .matches::-webkit-scrollbar { width: 9px; }
  .matches::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.15); border-radius: 999px; }
  .match {
    scroll-snap-align: start;
    display: grid; grid-template-columns: 86px 1fr; gap: 14px; align-items: start;
    background: var(--card); border: 1px solid var(--card-border);
    border-radius: 16px; padding: 15px 18px;
    transition: transform .15s ease, border-color .15s ease;
    animation: rise .4s ease both;
  }
  .match:hover { transform: translateX(4px); border-color: rgba(91,140,255,0.4); }
  .market-hint { margin-top: 8px; display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .market-chip {
    font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 999px;
    border: 1px solid rgba(255,255,255,0.09); background: rgba(255,255,255,0.04); color: #d8e3ff;
  }
  .market-chip.avoid { background: rgba(251,113,133,0.14); color: var(--red); border-color: rgba(251,113,133,0.32); }
  .market-chip.caution { background: rgba(251,191,36,0.14); color: var(--amber); border-color: rgba(251,191,36,0.32); }
  .market-chip.primary { background: rgba(34,211,238,0.14); color: var(--accent2); border-color: rgba(34,211,238,0.32); }
  .market-note {
    margin-top: 8px; font-size: 11.5px; color: #9fb0d6; line-height: 1.5;
    background: rgba(91,140,255,0.08); border-left: 2px solid rgba(91,140,255,0.5);
    padding: 5px 10px; border-radius: 6px;
  }
  @keyframes rise { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: none; } }
  .m-date { font-size: 12px; color: var(--muted); line-height: 1.5; padding-top: 2px; }
  .m-date .lg { display: inline-block; margin-top: 4px; font-size: 11px; color: #aec3ff; background: rgba(91,140,255,0.14); padding: 2px 8px; border-radius: 999px; }
  .m-core .teams { font-size: 15.5px; font-weight: 650; }
  .m-core .teams .vs { color: var(--muted); margin: 0 8px; font-weight: 400; }
  .m-dims { margin-top: 10px; display: flex; flex-direction: column; gap: 7px; }
  .dim {
    display: grid; grid-template-columns: 52px 1fr auto; gap: 10px; align-items: center;
    background: rgba(255,255,255,0.025); border: 1px solid rgba(255,255,255,0.05);
    border-left: 3px solid rgba(255,255,255,0.12);
    border-radius: 10px; padding: 7px 12px;
  }
  .dim.hit { border-left-color: var(--green); }
  .dim.miss { border-left-color: var(--red); }
  .dim.push { border-left-color: var(--amber); }
  .dim .d-label { font-size: 12px; font-weight: 700; color: #aec3ff; }
  .dim .d-flow { font-size: 12.5px; color: var(--muted); display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .dim .d-flow b { color: #eef2ff; font-weight: 650; }
  .dim .d-pred b { color: #cdd8f5; }
  .dim .d-arrow { color: var(--muted); opacity: .7; }
  .dim .d-badge { font-size: 11px; font-weight: 700; padding: 3px 10px; border-radius: 999px; white-space: nowrap; }
  .d-badge.hit { background: rgba(52,211,153,0.16); color: var(--green); border: 1px solid rgba(52,211,153,0.35); }
  .d-badge.miss { background: rgba(251,113,133,0.14); color: var(--red); border: 1px solid rgba(251,113,133,0.32); }
  .d-badge.push { background: rgba(251,191,36,0.15); color: var(--amber); border: 1px solid rgba(251,191,36,0.33); }
  .d-badge.none { background: rgba(255,255,255,0.05); color: var(--muted); border: 1px solid rgba(255,255,255,0.08); }
  .empty { text-align: center; color: var(--muted); padding: 50px 0; font-size: 14px; }

  /* 联赛分区表头（逐场明细 / 赛程 按联赛层级分组） */
  .league-band {
    display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
    margin: 18px 0 10px; padding: 9px 14px; border-radius: 12px;
    background: linear-gradient(92deg, rgba(91,140,255,0.16), rgba(34,211,238,0.08));
    border: 1px solid rgba(91,140,255,0.28);
  }
  .league-band:first-child { margin-top: 4px; }
  .league-band .lb-name { font-size: 14.5px; font-weight: 750; color: #eaf1ff; }
  .league-band .lb-count { font-size: 11.5px; color: #aec3ff; background: rgba(91,140,255,0.18); padding: 2px 10px; border-radius: 999px; }
  .league-band .lb-acc { font-size: 11.5px; color: var(--muted); margin-left: auto; }
  .league-band .lb-acc b { color: var(--text); font-weight: 650; }

  /* 分组切换标签 */
  .tabs { display: flex; gap: 10px; flex-wrap: wrap; margin: 4px 0 22px; }
  .tab {
    flex: 1; min-width: 160px; cursor: pointer; user-select: none;
    background: var(--card); border: 1px solid var(--card-border); border-radius: 16px;
    padding: 16px 18px; transition: all .2s ease;
  }
  .tab:hover { border-color: rgba(91,140,255,0.45); transform: translateY(-2px); }
  .tab.active { background: linear-gradient(120deg, rgba(91,140,255,0.22), rgba(34,211,238,0.16)); border-color: rgba(91,140,255,0.6); }
  .tab .t-name { font-size: 15px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
  .tab .t-acc { font-size: 28px; font-weight: 800; margin-top: 8px; }
  .tab .t-acc small { font-size: 14px; opacity: .6; }
  .tab .t-sub { font-size: 12px; color: var(--muted); margin-top: 4px; }
  .tab .dot { width: 9px; height: 9px; border-radius: 50%; display: inline-block; }
  .dot.five { background: var(--accent); }
  .dot.others { background: var(--accent2); }

  .group-detail { display: grid; gap: 16px; grid-template-columns: repeat(3, 1fr); margin-bottom: 8px; }
  @media (max-width: 720px){ .group-detail { grid-template-columns: 1fr; } }
  .mini {
    background: var(--card); border: 1px solid var(--card-border); border-radius: 14px; padding: 16px 18px;
  }
  .mini .m-label { font-size: 12.5px; color: var(--muted); }
  .mini .m-val { font-size: 26px; font-weight: 800; margin-top: 6px; }
  .mini .m-val small { font-size: 13px; opacity: .6; }

  /* 赛程滚动 */
  .schedule {
    max-height: 520px; overflow-y: auto; padding-right: 6px;
    display: flex; flex-direction: column; gap: 11px; scroll-snap-type: y proximity;
  }
  .schedule::-webkit-scrollbar { width: 9px; }
  .schedule::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.15); border-radius: 999px; }
  .sch {
    scroll-snap-align: start;
    display: grid; grid-template-columns: 92px 1fr auto; gap: 14px; align-items: center;
    background: var(--card); border: 1px solid var(--card-border); border-radius: 14px;
    padding: 13px 18px; transition: transform .15s ease, border-color .15s ease;
    animation: rise .4s ease both;
  }
  .sch:hover { transform: translateX(4px); border-color: rgba(34,211,238,0.42); }
  .sch .s-date { font-size: 12px; color: var(--muted); line-height: 1.5; }
  .sch .s-date .lg { display: inline-block; margin-top: 4px; font-size: 11px; color: #aec3ff; background: rgba(91,140,255,0.14); padding: 2px 8px; border-radius: 999px; }
  .sch .s-teams { font-size: 15px; font-weight: 650; }
  .sch .s-teams .vs { color: var(--muted); margin: 0 8px; font-weight: 400; }
  .sch .s-pred { margin-top: 6px; font-size: 12px; color: var(--muted); display: flex; gap: 12px; flex-wrap: wrap; }
  .sch .s-pred b { color: #cdd8f5; font-weight: 600; }
  .sch .s-pred .stake { color: var(--green); }
  .sch .s-pred .stake b { color: var(--green); }
  .sch .s-note { margin-top: 6px; font-size: 11.5px; color: #9fb0d6; line-height: 1.5; background: rgba(91,140,255,0.08); border-left: 2px solid rgba(91,140,255,0.5); padding: 5px 10px; border-radius: 6px; }
  .sch .s-status { font-size: 11.5px; font-weight: 700; padding: 4px 11px; border-radius: 999px; white-space: nowrap; background: rgba(34,211,238,0.13); color: var(--accent2); border: 1px solid rgba(34,211,238,0.3); }
  .sch .s-status.live { background: rgba(251,113,133,0.15); color: var(--red); border-color: rgba(251,113,133,0.32); }

  footer { text-align: center; color: var(--muted); font-size: 12px; margin-top: 50px; }
  .scroll-top {
    position: fixed; right: 22px; bottom: 26px; width: 46px; height: 46px; border-radius: 50%;
    background: linear-gradient(92deg, var(--accent), var(--accent2)); color: #04101f;
    border: none; font-size: 20px; cursor: pointer; box-shadow: var(--shadow);
    opacity: 0; pointer-events: none; transition: opacity .25s ease; font-weight: 800;
  }
  .scroll-top.show { opacity: 1; pointer-events: auto; }
</style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <h1>⚽ 足球预测准确率仪表盘</h1>
      <p>数据口径与 <code>prediction_system.py accuracy</code> 一致 · __ACCURACY_SCOPE__</p>
      <div class="meta" id="meta"></div>
    </header>

    <section class="kpis" id="kpis"></section>

    <section class="section">
      <div class="section-head">
        <h2>分组准确率</h2>
        <span class="hint">点击切换：五大联赛 / 非五大联赛</span>
      </div>
      <div class="tabs" id="tabs"></div>
      <div class="group-detail" id="groupDetail"></div>
    </section>

    <section class="section">
      <div class="section-head">
        <h2>各联赛表现</h2>
        <span class="hint">← 左右滑动查看全部联赛 →</span>
      </div>
      <div class="scroller" id="leagues"></div>
    </section>

    <section class="section">
      <div class="section-head">
        <h2>市场过滤效果</h2>
        <span class="hint">对比全样本与高质量市场切片的方向/比分/大小球表现</span>
      </div>
      <div class="group-detail" id="marketEffects"></div>
    </section>

    <section class="section">
      <div class="section-head">
        <h2>让球盘（亚盘）cover 命中率</h2>
        <span class="hint">1X2 方向映射 cover · 走盘不计入分母 · 对比「无脑押主」基准</span>
      </div>
      <div class="group-detail" id="ahOverall"></div>
      <div class="section-head" style="margin-top:26px">
        <h3 style="font-size:16px;font-weight:700">分联赛 cover 命中率</h3>
        <span class="hint">← 左右滑动查看全部联赛 →</span>
      </div>
      <div class="scroller" id="ahLeagues"></div>
      <div class="section-head" style="margin-top:22px">
        <h3 style="font-size:16px;font-weight:700">分盘口档位 cover 命中率</h3>
        <span class="hint">按让球线绝对值分档（2.5 / 2.75 / 3.0 / 3.25+ 等）</span>
      </div>
      <div class="scroller" id="ahBuckets"></div>
    </section>

    <section class="section">
      <div class="section-head">
        <h2>逐场预测明细</h2>
        <span class="hint">↕ 上下滚动浏览每一场比赛</span>
      </div>
      <div class="filters" id="matchGroupFilters"></div>
      <div class="filters" id="filters"></div>
      <div class="filters" id="marketFilters"></div>
      <div class="matches" id="matches"></div>
    </section>

    <section class="section">
      <div class="section-head">
        <h2>赛程（未结束赛事）</h2>
        <span class="hint">↕ 上下滚动浏览赛程及预测</span>
      </div>
      <div class="filters" id="schFilters"></div>
      <div class="filters" id="schWindowFilters"></div>
      <div class="filters" id="schLeagueFilters"></div>
      <div class="schedule" id="schedule"></div>
    </section>

    <footer>
      __ACCURACY_SCOPE__ · 本页为静态快照，重新运行脚本会校验代码及输入指纹
    </footer>
  </div>
  <button class="scroll-top" id="scrollTop" title="回到顶部">↑</button>

<script id="data" type="application/json">__DASHBOARD_DATA__</script>
<script>
  const DATA = JSON.parse(document.getElementById('data').textContent);

  const pct = (v) => (Math.round(v * 100) / 100).toFixed(1);
  const el = (tag, cls, html) => { const n = document.createElement(tag); if (cls) n.className = cls; if (html != null) n.innerHTML = html; return n; };

  // 按联赛层级把列表拆成分区：返回 [{league, name, order, items}]，五大联赛在前按固定顺序，其余随后。
  function groupByLeague(items) {
    const buckets = new Map();
    items.forEach(it => {
      const code = it.league || 'unknown';
      if (!buckets.has(code)) {
        buckets.set(code, {
          league: code,
          name: it.league_name || it.league_short || code,
          order: (it.league_order == null ? 99 : it.league_order),
          items: [],
        });
      }
      buckets.get(code).items.push(it);
    });
    return [...buckets.values()].sort((a, b) => (a.order - b.order) || a.name.localeCompare(b.name, 'zh'));
  }

  // 每个联赛分区表头：显示联赛名、场次、以及（可选）该分区胜负命中率。
  function leagueBand(name, count, sub) {
    const acc = sub ? `<span class="lb-acc">${sub}</span>` : '';
    return el('div', 'league-band',
      `<span class="lb-name">${name}</span><span class="lb-count">${count} 场</span>${acc}`);
  }

  // Meta
  document.getElementById('meta').innerHTML =
    `<span class="pill">生成时间：${DATA.generated_at}</span>` +
    `<span class="pill">统计范围：${DATA.date_range ? DATA.date_range.join(' 至 ') : '近 '+DATA.days+' 天'}</span>` +
    `<span class="pill">已判定样本：${DATA.overall.total} 场</span>`;

  // KPI 卡片
  const o = DATA.overall;
  const kpis = [
    { cls: 'win', label: '胜负命中率', value: pct(o.win_accuracy), unit: '%', sub: `${o.correct} / ${o.total} 场命中`, bar: 'bar-win', w: o.win_accuracy },
    { cls: 'score', label: '比分命中率', value: pct(o.score_accuracy), unit: '%', sub: `${o.correct_score} / ${o.total_score} 场命中`, bar: 'bar-score', w: o.score_accuracy },
    { cls: 'ou', label: '大小球命中率', value: o.total_ou ? pct(o.ou_accuracy) : '—', unit: o.total_ou ? '%' : '', sub: o.total_ou ? `${o.correct_ou} / ${o.total_ou} 场命中` : '暂无可行动结算样本', bar: 'bar-ou', w: o.ou_accuracy },
    { cls: 'total', label: '累计预测场次', value: o.total, unit: '', sub: '已进入准确率统计', bar: null, w: 0 },
  ];
  const kpiWrap = document.getElementById('kpis');
  kpis.forEach(k => {
    const card = el('div', 'kpi ' + k.cls);
    card.appendChild(el('div', 'ring'));
    card.appendChild(el('div', 'label', k.label));
    card.appendChild(el('div', 'value', `${k.value}<small>${k.unit}</small>`));
    card.appendChild(el('div', 'sub', k.sub));
    if (k.bar) {
      const p = el('div', 'progress');
      const s = el('span', k.bar); s.style.width = '0%';
      p.appendChild(s); card.appendChild(p);
      requestAnimationFrame(() => setTimeout(() => { s.style.transition = 'width 1s cubic-bezier(.2,.8,.2,1)'; s.style.width = Math.min(100, k.w) + '%'; }, 80));
    }
    kpiWrap.appendChild(card);
  });

  // 分组标签（五大联赛 / 非五大联赛）
  const GROUP_META = {
    five: { name: '五大联赛', icon: '🏆' },
    others: { name: '非五大联赛', icon: '⚔️' },
  };
  const GROUP_ORDER = ['five', 'others'];
  let activeGroup = 'five';

  const tabsWrap = document.getElementById('tabs');
  const groupDetail = document.getElementById('groupDetail');

  function renderTabs() {
    tabsWrap.innerHTML = '';
    GROUP_ORDER.forEach(key => {
      const g = DATA.groups[key] || {};
      const meta = GROUP_META[key];
      const tab = el('div', 'tab' + (key === activeGroup ? ' active' : ''));
      tab.innerHTML =
        `<div class="t-name"><span class="dot ${key}"></span>${meta.icon} ${meta.name}</div>` +
        `<div class="t-acc">${pct(g.win_accuracy || 0)}<small>%</small></div>` +
        `<div class="t-sub">${g.correct || 0}/${g.total || 0} 场命中 · 胜负命中率</div>`;
      tab.onclick = () => { activeGroup = key; renderTabs(); renderGroupDetail(); renderLeagues(); };
      tabsWrap.appendChild(tab);
    });
  }

  function renderGroupDetail() {
    const g = DATA.groups[activeGroup] || {};
    groupDetail.innerHTML = '';
    const cards = [
      { label: '胜负命中率', val: pct(g.win_accuracy || 0) + '%', sub: `${g.correct || 0}/${g.total || 0} 场` },
      { label: '比分命中率', val: pct(g.score_accuracy || 0) + '%', sub: `${g.correct_score || 0}/${g.total_score || 0} 场` },
      { label: '大小球命中率', val: g.total_ou ? pct(g.ou_accuracy || 0) + '%' : '—', sub: `${g.correct_ou || 0}/${g.total_ou || 0} 场` },
    ];
    cards.forEach(c => {
      const m = el('div', 'mini');
      m.innerHTML = `<div class="m-label">${c.label}</div><div class="m-val">${c.val}</div><div class="m-label" style="margin-top:4px">${c.sub}</div>`;
      groupDetail.appendChild(m);
    });
  }

  // 联赛卡片（按当前分组过滤）
  const lgWrap = document.getElementById('leagues');
  function renderLeagues() {
    lgWrap.innerHTML = '';
    const list = DATA.by_league.filter(l => l.group === activeGroup);
    if (!list.length) { lgWrap.appendChild(el('div', 'empty', '该分组暂无联赛级统计')); return; }
    list.forEach(l => {
      const c = el('div', 'league-card');
      c.innerHTML =
        `<div class="lg-name">${l.name}<span class="badge">${l.total} 场</span></div>` +
        `<div class="big">${pct(l.win_accuracy)}<small style="font-size:16px;opacity:.6">%</small></div>` +
        `<div style="font-size:12px;color:var(--muted)">胜负命中率</div>` +
        `<div class="rowline"><span>比分命中</span><b>${pct(l.score_accuracy)}%</b></div>` +
        `<div class="rowline"><span>大小球命中</span><b>${l.total_ou ? pct(l.ou_accuracy) + '%' : '—'}</b></div>` +
        `<div class="rowline"><span>命中场次</span><b>${l.correct}/${l.total}</b></div>`;
      lgWrap.appendChild(c);
    });
  }

  renderTabs();
  renderGroupDetail();
  renderLeagues();

  const marketEffectsWrap = document.getElementById('marketEffects');
  function renderMarketEffects() {
    marketEffectsWrap.innerHTML = '';
    const defs = [
      { key: 'all', label: '全样本' },
      { key: 'grade_s', label: 'S级样本' },
      { key: 'grade_a', label: 'A级/A-' },
      { key: 'grade_specialized', label: '泛化(specialized)' },
      { key: 'ah_primary', label: '主推亚盘' },
      { key: 'one_x_two_primary', label: '主推胜平负' },
      { key: 'top3_secondary', label: '次选Top3' },
      { key: 'style_strong_home', label: '强主深盘风格' },
      { key: 'style_deep_direction', label: '深盘方向风格' },
      { key: 'caution_tagged', label: '谨慎标签' },
      { key: 'avoid_tagged', label: '回避标签' },
    ];
    defs.forEach(d => {
      const s = DATA.market_effects?.[d.key] || {};
      const m = el('div', 'mini');
      const winDelta = (s.win_delta || 0) >= 0 ? `+${pct(s.win_delta || 0)}` : `${pct(s.win_delta || 0)}`;
      const scoreDelta = (s.score_delta || 0) >= 0 ? `+${pct(s.score_delta || 0)}` : `${pct(s.score_delta || 0)}`;
      const ouDelta = (s.ou_delta || 0) >= 0 ? `+${pct(s.ou_delta || 0)}` : `${pct(s.ou_delta || 0)}`;
      m.innerHTML =
        `<div class="m-label">${d.label}</div>` +
        `<div class="m-val">${pct(s.win_accuracy || 0)}<small>%</small></div>` +
        `<div class="m-label" style="margin-top:4px">胜负命中 · ${s.matches || 0} 场 · 较全样本 ${winDelta}pt</div>` +
        `<div class="m-label" style="margin-top:8px">比分 ${pct(s.score_accuracy || 0)}% (${scoreDelta}pt) · 大小 ${pct(s.ou_accuracy || 0)}% (${ouDelta}pt)</div>`;
      marketEffectsWrap.appendChild(m);
    });
  }
  renderMarketEffects();

  // 让球盘（亚盘）cover 命中率
  const AH = DATA.asian_handicap || { overall: {}, by_league: [], by_line_bucket: [] };
  // cover 方向命中率相对「无脑押主」基准的优势值（正=模型跑赢基准）。
  const ahEdge = (rate, base) => Math.round(((rate || 0) - (base || 0)) * 100) / 100;
  const ahEdgeText = (edge) => (edge >= 0 ? `+${pct(edge)}` : `${pct(edge)}`);

  function renderAhOverall() {
    const wrap = document.getElementById('ahOverall');
    if (!wrap) return;
    const o = AH.overall || {};
    wrap.innerHTML = '';
    const cards = [
      {
        label: '方向口径 cover 命中率',
        val: pct(o.direction_hit_rate || 0) + '%',
        sub: `${o.direction_hit || 0}/${o.settleable_count || 0} 场 · 走盘 ${o.push_count || 0} 场`,
      },
      {
        label: '比分口径 cover 命中率',
        val: (o.score_pick_count ? pct(o.score_hit_rate || 0) + '%' : '—'),
        sub: `${o.score_hit || 0}/${o.score_pick_count || 0} 有比分预测场`,
      },
      {
        label: '无脑押主基准 · 模型优势',
        val: pct(o.home_cover_baseline_rate || 0) + '%',
        sub: `模型方向较基准 ${ahEdgeText(ahEdge(o.direction_hit_rate, o.home_cover_baseline_rate))}pt`,
      },
    ];
    cards.forEach(c => {
      const m = el('div', 'mini');
      m.innerHTML = `<div class="m-label">${c.label}</div><div class="m-val">${c.val}</div><div class="m-label" style="margin-top:4px">${c.sub}</div>`;
      wrap.appendChild(m);
    });
  }

  function renderAhLeagues() {
    const wrap = document.getElementById('ahLeagues');
    if (!wrap) return;
    wrap.innerHTML = '';
    const list = AH.by_league || [];
    if (!list.length) { wrap.appendChild(el('div', 'empty', '暂无让球盘统计')); return; }
    list.forEach(l => {
      const edge = ahEdge(l.direction_hit_rate, l.home_cover_baseline_rate);
      const edgeColor = edge >= 0 ? 'var(--green)' : 'var(--red)';
      const c = el('div', 'league-card');
      c.innerHTML =
        `<div class="lg-name">${l.name}<span class="badge">${l.settleable_count} 场</span></div>` +
        `<div class="big">${pct(l.direction_hit_rate)}<small style="font-size:16px;opacity:.6">%</small></div>` +
        `<div style="font-size:12px;color:var(--muted)">方向口径 cover 命中率</div>` +
        `<div class="rowline"><span>比分口径</span><b>${l.score_pick_count ? pct(l.score_hit_rate) + '%' : '—'}</b></div>` +
        `<div class="rowline"><span>押主基准</span><b>${pct(l.home_cover_baseline_rate)}%</b></div>` +
        `<div class="rowline"><span>模型优势</span><b style="color:${edgeColor}">${ahEdgeText(edge)}pt</b></div>` +
        `<div class="rowline"><span>走盘场次</span><b>${l.push_count}</b></div>`;
      wrap.appendChild(c);
    });
  }

  function renderAhBuckets() {
    const wrap = document.getElementById('ahBuckets');
    if (!wrap) return;
    wrap.innerHTML = '';
    const list = AH.by_line_bucket || [];
    if (!list.length) { wrap.appendChild(el('div', 'empty', '暂无盘口档位统计')); return; }
    list.forEach(b => {
      const edge = ahEdge(b.direction_hit_rate, b.home_cover_baseline_rate);
      const edgeColor = edge >= 0 ? 'var(--green)' : 'var(--red)';
      const c = el('div', 'league-card');
      c.innerHTML =
        `<div class="lg-name">盘口 ${b.bucket}<span class="badge">${b.settleable_count} 场</span></div>` +
        `<div class="big">${pct(b.direction_hit_rate)}<small style="font-size:16px;opacity:.6">%</small></div>` +
        `<div style="font-size:12px;color:var(--muted)">方向口径 cover 命中率</div>` +
        `<div class="rowline"><span>押主基准</span><b>${pct(b.home_cover_baseline_rate)}%</b></div>` +
        `<div class="rowline"><span>模型优势</span><b style="color:${edgeColor}">${ahEdgeText(edge)}pt</b></div>` +
        `<div class="rowline"><span>走盘场次</span><b>${b.push_count}</b></div>`;
      wrap.appendChild(c);
    });
  }

  renderAhOverall();
  renderAhLeagues();
  renderAhBuckets();

  // 逐场明细：分组维度（五大联赛/非五大联赛）
  const matchGroupDefs = [
    { key: 'all', label: '全部' },
    { key: 'five', label: '🏆 五大联赛' },
    { key: 'others', label: '⚔️ 非五大联赛' },
  ];
  let activeMatchGroup = 'all';
  const matchGroupWrap = document.getElementById('matchGroupFilters');

  // 命中/联赛维度过滤器
  let activeFilter = 'all';
  let activeMarketFilter = 'market:all';
  const filterWrap = document.getElementById('filters');
  const marketFilterWrap = document.getElementById('marketFilters');

  function matchesInGroup() {
    return activeMatchGroup === 'all'
      ? DATA.matches
      : DATA.matches.filter(m => m.group === activeMatchGroup);
  }

  // 命中维度过滤器随分组动态重建（联赛 chip 只显示当前分组内联赛）
  function renderFilterChips() {
    filterWrap.innerHTML = '';
    const pool = matchesInGroup();
    const leaguesInPool = [...new Set(pool.map(m => m.league))];
    const filterDefs = [
      { key: 'all', label: '全部' },
      { key: 'hit', label: '✓ 方向命中' },
      { key: 'miss', label: '✗ 方向未中' },
      { key: 'ou_hit', label: '✓ 大小球命中' },
      { key: 'ou_miss', label: '✗ 大小球未中' },
      { key: 'score', label: '★ 比分命中' },
    ].concat(leaguesInPool.map(code => {
      const m = pool.find(x => x.league === code);
      return { key: 'lg:' + code, label: m ? m.league_short : code };
    }));
    filterDefs.forEach((f, i) => {
      const chip = el('div', 'chip' + (f.key === activeFilter ? ' active' : (i === 0 && activeFilter === 'all' ? ' active' : '')), f.label);
      chip.onclick = () => {
        activeFilter = f.key;
        [...filterWrap.children].forEach(c => c.classList.remove('active'));
        chip.classList.add('active');
        renderMatches();
      };
      filterWrap.appendChild(chip);
    });
  }

  function renderMarketFilterChips() {
    marketFilterWrap.innerHTML = '';
    const filterDefs = [
      { key: 'market:all', label: '全部市场' },
      { key: 'grade:S', label: 'S级' },
      { key: 'grade:A', label: 'A级/A-' },
      { key: 'grade:specialized', label: '泛化' },
      { key: 'market:ah', label: '主推亚盘' },
      { key: 'market:1x2', label: '主推胜平负' },
      { key: 'market:top3', label: '次选Top3' },
      { key: 'style:strong-home', label: '强主深盘' },
      { key: 'style:deep-direction', label: '深盘方向' },
      { key: 'state:caution', label: '谨慎' },
      { key: 'state:avoid', label: '回避' },
    ];
    filterDefs.forEach((f, i) => {
      const chip = el('div', 'chip' + (f.key === activeMarketFilter ? ' active' : (i === 0 && activeMarketFilter === 'market:all' ? ' active' : '')), f.label);
      chip.onclick = () => {
        activeMarketFilter = f.key;
        [...marketFilterWrap.children].forEach(c => c.classList.remove('active'));
        chip.classList.add('active');
        renderMatches();
      };
      marketFilterWrap.appendChild(chip);
    });
  }

  matchGroupDefs.forEach((f, i) => {
    const chip = el('div', 'chip' + (i === 0 ? ' active' : ''), f.label);
    chip.onclick = () => {
      activeMatchGroup = f.key;
      activeFilter = 'all';
      [...matchGroupWrap.children].forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      renderFilterChips();
      renderMarketFilterChips();
      renderMatches();
    };
    matchGroupWrap.appendChild(chip);
  });

  const matchWrap = document.getElementById('matches');
  function renderMatches() {
    matchWrap.innerHTML = '';
    let list = matchesInGroup();
    if (activeFilter === 'hit') list = list.filter(m => m.win_hit);
    else if (activeFilter === 'miss') list = list.filter(m => !m.win_hit);
    else if (activeFilter === 'ou_hit') list = list.filter(m => m.ou_status === 'hit');
    else if (activeFilter === 'ou_miss') list = list.filter(m => m.ou_status === 'miss');
    else if (activeFilter === 'score') list = list.filter(m => m.score_hit);
    else if (activeFilter.startsWith('lg:')) list = list.filter(m => m.league === activeFilter.slice(3));

    if (activeMarketFilter === 'grade:S') list = list.filter(m => (m.market_grade || '').startsWith('S'));
    else if (activeMarketFilter === 'grade:A') list = list.filter(m => ['A', 'A-'].includes(m.market_grade || ''));
    else if (activeMarketFilter === 'grade:specialized') list = list.filter(m => (m.market_grade || '') === 'specialized');
    else if (activeMarketFilter === 'market:ah') list = list.filter(m => (m.recommended_market || '') === 'ah');
    else if (activeMarketFilter === 'market:1x2') list = list.filter(m => (m.recommended_market || '') === '1x2');
    else if (activeMarketFilter === 'market:top3') list = list.filter(m => (m.recommended_secondary_markets || []).includes('top3'));
    else if (activeMarketFilter === 'style:strong-home') list = list.filter(m => (m.market_style || '') === 'strong-home-deep-direction');
    else if (activeMarketFilter === 'style:deep-direction') list = list.filter(m => (m.market_style || '') === 'deep-direction-selective-ou');
    else if (activeMarketFilter === 'state:caution') list = list.filter(m => !!m.market_caution);
    else if (activeMarketFilter === 'state:avoid') list = list.filter(m => !!m.market_avoid);

    if (!list.length) { matchWrap.appendChild(el('div', 'empty', '没有符合条件的比赛')); return; }

    const badge = (status) => {
      if (status === 'hit') return '<span class="d-badge hit">✓ 命中</span>';
      if (status === 'miss') return '<span class="d-badge miss">✗ 未中</span>';
      if (status === 'push') return '<span class="d-badge push">― 走水</span>';
      return '<span class="d-badge none">—</span>';
    };
    const dimRow = (label, predHtml, actualHtml, status) =>
      `<div class="dim ${status || 'none'}">` +
        `<span class="d-label">${label}</span>` +
        `<span class="d-flow"><span class="d-pred">${predHtml || '—'}</span>` +
        `<span class="d-arrow">→</span>` +
        `<span class="d-actual">${actualHtml || '—'}</span></span>` +
        badge(status) +
      `</div>`;

    const renderMatchRow = (m, idx) => {
      const row = el('div', 'match');
      row.style.animationDelay = Math.min(idx * 18, 400) + 'ms';

      const date = el('div', 'm-date',
        `${m.date || '—'}<br>${m.time || ''}<br><span class="lg">${m.league_short}</span>`);

      // 方向
      const dirRow = dimRow('方向',
        `<b>${m.predicted_winner_label}</b>`,
        `<b>${m.actual_winner_label}</b>`,
        m.win_hit ? 'hit' : 'miss');

      // 大小球
      const ouRow = m.ou_pred_label
        ? dimRow('大小球',
            `<b>${m.ou_pred_label}</b>`,
            m.ou_actual_label ? `<b>${m.ou_actual_label}</b>` : '—',
            m.ou_status || 'none')
        : '';

      // 比分（最多展示 3 个候选比分）
      const scoreRow = m.has_score
        ? dimRow('比分',
            `<b>${m.predicted_scores.join(' / ')}</b>`,
            `<b>${m.actual_score}</b>`,
            m.score_hit ? 'hit' : 'miss')
        : (m.actual_score
            ? dimRow('比分', '—', `<b>${m.actual_score}</b>`, 'none')
            : '');

      const marketBits = [];
      if (m.market_grade) marketBits.push(`<span class="market-chip ${m.market_avoid ? 'avoid' : m.market_caution ? 'caution' : ''}">${m.market_grade === 'specialized' ? '泛化' : m.market_grade + '级'}</span>`);
      if (m.market_style) marketBits.push(`<span class="market-chip">风格 ${m.market_style}</span>`);
      if (m.recommended_market) marketBits.push(`<span class="market-chip primary">主推 ${m.recommended_market}</span>`);
      if (m.recommended_secondary_markets && m.recommended_secondary_markets.length) {
        marketBits.push(`<span class="market-chip">次选 ${m.recommended_secondary_markets.join(' / ')}</span>`);
      }
      if (m.market_avoid) marketBits.push(`<span class="market-chip avoid">建议回避</span>`);
      else if (m.market_caution) marketBits.push(`<span class="market-chip caution">谨慎</span>`);
      const marketLine = marketBits.length ? `<div class="market-hint">${marketBits.join('')}</div>` : '';
      const marketNote = m.market_note ? `<div class="market-note">🧭 ${m.market_note}</div>` : '';

      const core = el('div', 'm-core',
        `<div class="teams">${m.home}<span class="vs">vs</span>${m.away}</div>` +
        marketLine +
        marketNote +
        `<div class="m-dims">` + dirRow + ouRow + scoreRow + `</div>`);

      row.appendChild(date); row.appendChild(core);
      matchWrap.appendChild(row);
    };

    // 按联赛层级分区展示：每个联赛一个表头 + 该联赛命中率，随后是本联赛比赛卡片。
    let idx = 0;
    groupByLeague(list).forEach(bucket => {
      const winHits = bucket.items.filter(x => x.win_hit).length;
      const sub = `胜负命中 <b>${pct(winHits / bucket.items.length * 100)}%</b>`;
      matchWrap.appendChild(leagueBand(bucket.name, bucket.items.length, sub));
      bucket.items.forEach(m => renderMatchRow(m, idx++));
    });
  }
  renderFilterChips();
  renderMarketFilterChips();
  renderMatches();

  // 赛程（未结束赛事）+ 分组过滤
  const schGroups = [
    { key: 'all', label: '全部' },
    { key: 'five', label: '🏆 五大联赛' },
    { key: 'others', label: '⚔️ 非五大联赛' },
  ];
  let schFilter = 'all';
  const schFilterWrap = document.getElementById('schFilters');
  schGroups.forEach((f, i) => {
    const chip = el('div', 'chip' + (i === 0 ? ' active' : ''), f.label);
    chip.onclick = () => {
      schFilter = f.key;
      [...schFilterWrap.children].forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      renderSchLeagueTabs();
      renderSchedule();
    };
    schFilterWrap.appendChild(chip);
  });

  // 赛程时间窗过滤：默认只看近 7 天，避免整赛季 1700+ 场平铺淹没近期比赛。
  // 参考“今天”取自 data.generated_at（静态快照生成时刻），不依赖浏览器本地时钟。
  const schWindows = [
    { key: '7', label: '📅 近 7 天', days: 7 },
    { key: '30', label: '近 30 天', days: 30 },
    { key: 'all', label: '整赛季全部', days: 0 },
  ];
  let schWindow = '7';
  const schGenDate = String(DATA.generated_at || '').slice(0, 10);
  const schWindowWrap = document.getElementById('schWindowFilters');
  schWindows.forEach((w, i) => {
    const chip = el('div', 'chip' + (w.key === schWindow ? ' active' : ''), w.label);
    chip.onclick = () => {
      schWindow = w.key;
      [...schWindowWrap.children].forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      renderSchLeagueTabs();
      renderSchedule();
    };
    schWindowWrap.appendChild(chip);
  });
  function schCutoffDate() {
    const win = schWindows.find(w => w.key === schWindow);
    if (!win || !win.days || !schGenDate) return '';
    const base = new Date(schGenDate + 'T00:00:00');
    if (isNaN(base)) return '';
    base.setDate(base.getDate() + win.days);
    return base.toISOString().slice(0, 10);
  }

  // 赛程联赛分页：一次只聚焦一个联赛（默认「全部」），避免多联赛长列表堆叠。
  // 标签集合随「分组 + 时间窗」联动刷新，只展示当前筛选下真实存在赛程的联赛。
  let schLeague = 'all';
  const schLeagueWrap = document.getElementById('schLeagueFilters');
  // 返回“经分组 + 时间窗过滤后”的赛程列表（联赛过滤除外），供标签构建与渲染共用。
  function schBaseList() {
    let list = DATA.schedule;
    if (schFilter !== 'all') list = list.filter(s => s.group === schFilter);
    const cutoff = schCutoffDate();
    if (cutoff && schGenDate) {
      list = list.filter(s => {
        const d = String(s.date || '');
        return d && d >= schGenDate && d <= cutoff;
      });
    }
    return list;
  }
  function renderSchLeagueTabs() {
    schLeagueWrap.innerHTML = '';
    const buckets = groupByLeague(schBaseList());
    // 当前选中的联赛若已不在候选集合中，回退到「全部」。
    if (schLeague !== 'all' && !buckets.some(b => b.league === schLeague)) schLeague = 'all';
    const tabs = [{ league: 'all', name: '全部', count: schBaseList().length }]
      .concat(buckets.map(b => ({ league: b.league, name: b.name, count: b.items.length })));
    tabs.forEach(t => {
      const chip = el('div', 'chip' + (t.league === schLeague ? ' active' : ''),
        `${t.name} <span class="chip-count">${t.count}</span>`);
      chip.onclick = () => {
        schLeague = t.league;
        [...schLeagueWrap.children].forEach(c => c.classList.remove('active'));
        chip.classList.add('active');
        renderSchedule();
      };
      schLeagueWrap.appendChild(chip);
    });
  }

  const schWrap = document.getElementById('schedule');
  function renderSchedule() {
    schWrap.innerHTML = '';
    let list = schBaseList();
    if (schLeague !== 'all') list = list.filter(s => (s.league || 'unknown') === schLeague);
    if (!list.length) {
      const tip = (schWindow === 'all')
        ? '暂无赛程'
        : '该时间窗内暂无赛程，点击上方「整赛季全部」查看更多';
      schWrap.appendChild(el('div', 'empty', tip));
      return;
    }

    const renderSchRow = (s, idx) => {
      const row = el('div', 'sch');
      row.style.animationDelay = Math.min(idx * 12, 360) + 'ms';

      const date = el('div', 's-date',
        `${s.date || '待定'}<br>${s.time || ''}<br><span class="lg">${s.league_short}</span>`);

      const preds = [];
      if (s.predicted_winner_label) preds.push(`<span>预测 <b>${s.predicted_winner_label}</b></span>`);
      if (s.predicted_scores && s.predicted_scores.length) preds.push(`<span>比分 <b>${s.predicted_scores.join(' / ')}</b></span>`);
      if (s.predicted_ou) preds.push(`<span>大小 <b>${s.predicted_ou}</b></span>`);
      if (s.predicted_stake) preds.push(`<span class="stake">投注 <b>${s.predicted_stake}</b></span>`);
      const predLine = preds.length ? preds.join('') : '<span style="opacity:.5">尚无预测</span>';

      const narrativeLine = s.narrative
        ? `<div class="s-note">📊 ${s.narrative}</div>`
        : '';

      const core = el('div', '',
        `<div class="s-teams">${s.home}<span class="vs">vs</span>${s.away}</div>` +
        `<div class="s-pred">${predLine}</div>` +
        narrativeLine);

      const isLive = /进行中|加时|中场|上半场|下半场/.test(s.status || '');
      const status = el('span', 's-status' + (isLive ? ' live' : ''), s.status || '未开始');

      row.appendChild(date); row.appendChild(core); row.appendChild(status);
      schWrap.appendChild(row);
    };

    // 赛程同样按联赛层级分区展示。
    let idx = 0;
    groupByLeague(list).forEach(bucket => {
      schWrap.appendChild(leagueBand(bucket.name, bucket.items.length));
      bucket.items.forEach(s => renderSchRow(s, idx++));
    });
  }
  renderSchLeagueTabs();
  renderSchedule();

  // 回到顶部
  const topBtn = document.getElementById('scrollTop');
  window.addEventListener('scroll', () => {
    topBtn.classList.toggle('show', window.scrollY > 400);
  });
  topBtn.onclick = () => window.scrollTo({ top: 0, behavior: 'smooth' });
</script>
</body>
</html>
"""


def build_dashboard(
    base_dir: str | None = None,
    days: int = 3650,
    output: str | None = None,
) -> dict:
    """生成准确率仪表盘 HTML，返回统计数据 dict。

    可复用入口：CLI 与数据更新链（赛果回填后自动重生成）均调用此函数。
    """
    from runtime.latest_accuracy import LatestAccuracyView
    out_path = Path(output) if output else Path(base_dir or PROJECT_ROOT) / "accuracy_dashboard.html"
    try:
        rm = LatestAccuracyView(base_dir)
    except (ValueError, OSError, KeyError) as exc:
        out_path.write_text(render_unavailable(str(exc)), encoding="utf-8")
        raise
    data = collect_dashboard_data(rm, days=int(days))
    data["evaluation_mode"] = rm.evaluation_mode
    data["input_provenance"] = rm.metrics.get("input_provenance", {})
    data["draw_statistics"] = rm.metrics["formal_quality_gate"]
    data["source"] = str(rm.source)
    data["date_range"] = rm.metrics["date_range"]
    data["source_generated_at"] = rm.metrics["generated_at"]
    data["blocked_count"] = rm.metrics["cohort_n"] - len(rm.samples)
    html = render_html(data)
    out_path.write_text(html, encoding="utf-8")
    data["_output"] = str(out_path)
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description="生成最新代码历史复算准确率页面（校验代码及输入指纹）")
    parser.add_argument("--days", type=int, default=3650, help="统计窗口天数（默认 3650，约等于全部历史）")
    parser.add_argument(
        "--output",
        default=str(PROJECT_ROOT / "accuracy_dashboard.html"),
        help="输出 HTML 路径",
    )
    args = parser.parse_args()

    data = build_dashboard(days=int(args.days), output=args.output)
    g = data["groups"]
    print(
        f"已生成仪表盘: {data['_output']}\n"
        f"  总计: {data['overall']['total']} 场已判定 | 胜负 {data['overall']['win_accuracy']}%\n"
        f"  五大联赛: {g['five']['win_accuracy']}% ({g['five']['correct']}/{g['five']['total']}) | "
        f"非五大: {g['others']['win_accuracy']}% ({g['others']['correct']}/{g['others']['total']})\n"
        f"  赛程: {len(data['schedule'])} 场未结束 | 联赛卡片 {len(data['by_league'])} 个"
    )


if __name__ == "__main__":
    main()
