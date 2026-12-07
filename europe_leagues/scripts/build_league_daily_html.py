#!/usr/bin/env python3
"""五大联赛每日预测网页生成器（逐日 <date>_predictions.html 精美卡片页）。

与世界杯的 `build_world_cup_daily_html.py` 同款暗色卡片，但剔除世界杯专属逻辑
（淘汰赛晋级横幅、国家队大名单阵容校验、小组赛状态），改用联赛口径：
  - 比赛清单默认从该联赛当前赛季 SoT（teams_{SEASON}.md）按日期自动读取，
    也支持 --match / --matches-file 显式传入。
  - 每场重跑正式 `predict-match --league <code> --json` 取最新完整数据（含澳客实时盘口）。
  - 参考预测块用联赛近期战绩（本赛季 SoT 已完赛场次）替代世界杯小组赛状态。
  - 已完赛场次读取 SoT 比分列渲染真实赛果 + 命中标记。

输出：<league>/analysis/predictions/<date>_predictions.html。
不发起额外网络请求，仅复用正式预测链与卡片渲染层；盘口缺失时如实标注。

用法：
    # 自动读取西甲 2026-08-16 当天赛程并逐场预测
    python3 scripts/build_league_daily_html.py --league la_liga --date 2026-08-16

    # 显式指定比赛
    python3 scripts/build_league_daily_html.py --league premier_league --date 2026-08-16 \
        --match 阿森纳,曼城,20:30

    # 一次生成某日全部五大联赛（各联赛各一页）
    python3 scripts/build_league_daily_html.py --date 2026-08-16 --all-leagues
"""

from __future__ import annotations

import argparse
import html
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# 复用世界杯生成器里已沉淀、且与联赛口径通用的卡片渲染层与页面外壳。
from scripts.build_world_cup_daily_html import (
    build_page,
    _bars,
    _fmt_num,
    _fmt_pct,
    _institution_lean,
    _odds_box,
    _ou_row,
    _prediction_label,
    _result_banner,
    _stakes_block,
    _style_summary,
    _total_goals_row,
    _tri_block,
    _upset_block,
    _upset_score_text,
    _verdict_block,
)
from result_manager import LEAGUE_NAMES, LEAGUE_SHORT_NAMES
from runtime.paths import current_season, get_default_paths
from storage import PredictionArchiveStore

FIVE_LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")

WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

_PATHS = get_default_paths(str(PROJECT_ROOT))
_ARCHIVE = PredictionArchiveStore(str(PROJECT_ROOT))


# ----------------------------- SoT 读取 -----------------------------

def _teams_rows(league: str) -> list[dict]:
    """读取某联赛当前赛季 SoT 的所有比赛行（6 列表格）。"""
    path = _PATHS.teams_file(league)
    if not path.exists():
        return []
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("|"):
            continue
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cols) != 6:
            continue
        date, time, home, score, away, note = cols
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            continue
        rows.append({
            "date": date,
            "time": time,
            "home": home,
            "score": score,
            "away": away,
            "note": note,
        })
    return rows


def matches_for_date(league: str, date: str) -> list[dict]:
    """某联赛某日的比赛清单（按开赛时间升序），供自动模式使用。"""
    out = []
    for r in _teams_rows(league):
        if r["date"] != date:
            continue
        out.append({"home": r["home"], "away": r["away"], "time": r["time"]})
    out.sort(key=lambda m: m.get("time") or "99:99")
    return out


def load_actual_results(league: str, date: str) -> dict:
    """该联赛该日已回填真实赛果 {(主队, 客队): 比分}，'-' 视为未开赛。"""
    results: dict = {}
    for r in _teams_rows(league):
        if r["date"] != date:
            continue
        if re.match(r"^\d+-\d+$", r["score"]):
            results[(r["home"], r["away"])] = r["score"]
    return results


def _league_form(league: str, team: str, limit: int = 5) -> dict:
    """从当前赛季 SoT 已完赛场次统计球队近期战绩（最近 limit 场）。"""
    stat = {"played": 0, "win": 0, "draw": 0, "loss": 0, "gf": 0, "ga": 0, "results": []}
    score_re = re.compile(r"^(\d+)-(\d+)$")
    for r in _teams_rows(league):
        m = score_re.match(r["score"])
        if not m or team not in {r["home"], r["away"]}:
            continue
        hs, as_ = int(m.group(1)), int(m.group(2))
        is_home = team == r["home"]
        gf, ga = (hs, as_) if is_home else (as_, hs)
        stat["played"] += 1
        stat["gf"] += gf
        stat["ga"] += ga
        if gf > ga:
            stat["win"] += 1
            tag = "胜"
        elif gf < ga:
            stat["loss"] += 1
            tag = "负"
        else:
            stat["draw"] += 1
            tag = "平"
        opp = r["away"] if is_home else r["home"]
        loc = "主" if is_home else "客"
        stat["results"].append(f"{r['date'][5:]}{loc}{tag}{opp}{gf}-{ga}")
    # 仅保留最近 limit 场（SoT 已按赛程日期升序）
    stat["results"] = stat["results"][-limit:]
    return stat


def _form_text(league: str, team: str) -> str:
    st = _league_form(league, team)
    if not st.get("played"):
        return f"{team}本赛季暂无已完赛样本（新赛季初）"
    recent = "、".join(st["results"])
    return (
        f"{team}近{st['played']}场{st['win']}胜{st['draw']}平{st['loss']}负，"
        f"进{st['gf']}失{st['ga']}；{recent}"
    )


# ----------------------------- 预测调用 -----------------------------

def run_prediction(league: str, home: str, away: str, date: str, time: str | None) -> dict:
    """调用正式 predict-match 取单场完整 JSON（联网抓最新盘口）。"""
    cmd = [
        sys.executable,
        "prediction_system.py",
        "predict-match",
        "--league",
        league,
        "--home-team",
        home,
        "--away-team",
        away,
        "--date",
        date,
        "--json",
    ]
    if time and time not in ("-", "--:--"):
        cmd += ["--time", time]
    proc = subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True)
    out = proc.stdout or ""
    idx = out.find("{")
    if idx < 0:
        raise RuntimeError(
            f"未取到 JSON 输出 ({home} vs {away})\n{(proc.stderr or '')[-1500:]}"
        )
    import json

    payload, _ = json.JSONDecoder().raw_decode(out[idx:])
    if not payload.get("success"):
        raise RuntimeError(f"预测未成功 ({home} vs {away}): {payload.get('error')}")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise RuntimeError(f"预测结果结构异常 ({home} vs {away})")
    return data


# ----------------------------- 单一数据源：md/archive 比分 -----------------------------

def _archive_entry(league: str, home: str, away: str, date: str) -> dict | None:
    """读取本场在 prediction_archive.json 里的归档记录。

    predict-match 每次成功都会同步落库（archived/memory_updated/dashboard_refreshed），
    因此本次重跑后的 archive 即为最新单一事实来源。键格式与 result_manager 保持一致。
    """
    key = f"{league}_{date.replace('-', '')}_{home}_{away}"
    try:
        archive = _ARCHIVE.load()
    except Exception:
        return None
    entry = archive.get(key)
    return entry if isinstance(entry, dict) else None


def enrich_with_sot(d: dict, league: str, date: str) -> dict:
    """把本次落库后的 archive 比分口径回灌进 data，供卡片渲染统一使用。

    - predicted_scores：方向对齐后的比分顺序（archive/md 同源，网页仅有 top_scores 时缺失）。
    - top_scores：含概率、已在方向网格内归一到 100% 的模型 Top-N（与 md/记忆一致）。
    这样网页 chip/主推比分与 teams_*.md、MEMORY、dashboard 完全一致，避免各自重算。
    """
    entry = _archive_entry(league, d.get("home_team") or "", d.get("away_team") or "", date)
    if not entry:
        return d
    if entry.get("predicted_scores"):
        d["predicted_scores"] = entry["predicted_scores"]
    if entry.get("top_scores"):
        d["top_scores"] = entry["top_scores"]
    return d


def _sot_scores(d: dict) -> list[tuple[str, float]]:
    """主比分口径 = 模型 Dixon-Coles 最可能比分（top_scores，带条件概率）。

    统一口径：直接沿用 archive/记忆里已归一到方向网格的 top_scores（模型 Top-N），
    与「数据变化解读」的「最可能比分 x(p)、y(p)、z(p)」同源，保证网页 chip、
    md 短备注、dashboard、分析文本四处比分方向一致，不再各自重算。
    盘口方向重投影结果（predicted_scores）单独放到 `_market_lean_scores` 的
    「盘口倾向比分」行，避免两个不同口径都叫「预测比分」。
    """
    ordered: list[tuple[str, float]] = []
    seen: set[str] = set()
    for item in (d.get("score_probability_audit") or {}).get("top3_absolute") or d.get("top_scores") or []:
        if isinstance(item, (list, tuple)) and item:
            sc = str(item[0]).strip()
            p = float(item[1]) if len(item) > 1 and item[1] is not None else 0.0
        elif isinstance(item, dict):
            sc = str(item.get("score") or "").strip()
            p = float(item.get("prob") or 0.0)
        else:
            continue
        if sc and sc not in seen:
            ordered.append((sc, p))
            seen.add(sc)
    return ordered[:3]


def _market_lean_scores(d: dict) -> list[tuple[str, float]]:
    """盘口倾向比分：archive/记忆里方向对齐的 predicted_scores（project_scores_for_side 投影）。

    概率取自 top_scores（同源、已归一），缺失则记 0。用于与模型主比分并列展示、
    突出「模型 vs 盘口」方向倾向差异。
    """
    prob_map: dict[str, float] = {}
    for item in d.get("top_scores") or []:
        if isinstance(item, (list, tuple)) and item:
            sc = str(item[0]).strip()
            prob_map[sc] = float(item[1]) if len(item) > 1 and item[1] is not None else 0.0
        elif isinstance(item, dict):
            sc = str(item.get("score") or "").strip()
            if sc:
                prob_map[sc] = float(item.get("prob") or 0.0)
    ordered: list[tuple[str, float]] = []
    seen: set[str] = set()
    for sc in d.get("predicted_scores") or []:
        sc = str(sc).strip()
        if sc and sc not in seen:
            ordered.append((sc, prob_map.get(sc, 0.0)))
            seen.add(sc)
    return ordered[:3]


def _scores_row(d: dict) -> str:
    """比分候选行：渲染模型 Top-N（top_scores，带条件概率）。"""
    chips = [
        f'<span class="chip"><b>{html.escape(str(sc))}</b><i>{_fmt_pct(p)}</i></span>'
        for sc, p in _sot_scores(d)
    ]
    if not chips:
        return ""
    from domain.actuarial_calibration import actuarial_display
    audit_text = html.escape(actuarial_display(d)).replace("\n", "<br>")
    from feishu_prediction_layout import compact_score_protection
    protection = html.escape(compact_score_protection(d))
    if protection:
        audit_text += ("<br>" if audit_text else "") + protection
    return ('<div class="scores-row">\n        ' + "\n        ".join(chips)
            + "\n      </div>" + (f'<div class="lean-row">{audit_text}</div>' if audit_text else ""))


def _market_lean_row(d: dict) -> str:
    """盘口倾向比分行：仅当与模型主比分不一致时展示，突出「模型 vs 盘口」分歧。"""
    lean = _market_lean_scores(d)
    if not lean:
        return ""
    model_scores = [sc for sc, _ in _sot_scores(d)]
    lean_scores = [sc for sc, _ in lean]
    if lean_scores == model_scores:
        return ""
    body = " / ".join(html.escape(str(sc)) for sc in lean_scores[:3])
    return (
        '<div class="lean-row"><span class="lean-tag">盘口倾向比分</span>'
        f'<span class="lean-body">{body}</span>'
        '<span class="lean-note">按方向+大小球盘口重投影，供参考</span></div>'
    )


def _score_pick_text(d: dict) -> str:
    """主推比分文案：锚定 md/archive 同源的首选比分，与 chip、短备注口径一致。"""
    scores = _sot_scores(d)
    if not scores:
        return "比分候选不足，倾向以胜平负方向为主。"
    main_score, main_prob = scores[0]
    pred = _prediction_label(d) or d.get("prediction") or "方向未定"
    probs = d.get("all_probabilities") or {}
    prob_txt = ", ".join(f"{k}{_fmt_pct(probs.get(k) or 0.0)}" for k in ["主胜", "平局", "客胜"] if k in probs)
    eg = d.get("expected_goals") or {}
    xg_txt = f"；预期进球{_fmt_num(eg.get('home'))}-{_fmt_num(eg.get('away'))}" if eg else ""
    return f"常规时间主推比分：{main_score}（方向：{pred}，条件概率{_fmt_pct(main_prob)}；{prob_txt}{xg_txt}）。"


# ----------------------------- 联赛参考块 -----------------------------

def _reference_block(league: str, d: dict) -> str:
    """联赛口径参考预测块：近期战绩 + 战术节奏 + 主推比分 + 爆冷比分。"""
    home = html.escape(d.get("home_team") or "主队")
    away = html.escape(d.get("away_team") or "客队")
    form = html.escape(
        _form_text(league, d.get("home_team") or "") + "；" + _form_text(league, d.get("away_team") or "")
    )
    style = html.escape(_style_summary(d))
    main_pick = html.escape(_score_pick_text(d))
    upset_pick = html.escape(_upset_score_text(d))
    eg = d.get("expected_goals") or {}
    xg_line = ""
    if eg:
        xg_line = (
            f'        <div class="ref-line"><b>预期进球</b>：{home} {_fmt_num(eg.get("home"))}'
            f' - {_fmt_num(eg.get("away"))} {away}（合计 {_fmt_num(eg.get("total"))}）</div>\n'
        )
    return (
        '<div class="ref-box">\n'
        '        <div class="ref-title">🧭 参考预测分析 <span>· 近期战绩/战术/比分综合</span></div>\n'
        f'        <div class="ref-line"><b>近期战绩</b>：{form}</div>\n'
        f'{xg_line}'
        f'        <div class="ref-line"><b>战术倾向</b>：{style}</div>\n'
        f'        <div class="ref-line"><b>比分预测</b>：{main_pick}</div>\n'
        f'        <div class="ref-line"><b>爆冷比分</b>：{upset_pick}</div>\n'
        f'        <div class="ref-foot">{home} vs {away} 结论以 90 分钟常规时间口径为准，联赛全 3 分制、无加时；仅供研究参考、非投注建议。</div>\n'
        '      </div>'
    )


def render_placeholder_card(home: str, away: str, time: str | None, reason: str) -> str:
    """预测失败时的占位卡片：宁可如实标注「本场预测暂缺」也绝不静默丢场。

    历史 bug：逐场预测里任何一场 run_prediction 抛错就 continue 跳过，该场直接从
    网页消失（用户侧表现为「逐场明细展示不全」）。改为渲染占位卡片，保证网页场次数
    与当日赛程一致，缺失原因可见、可追。
    """
    h = html.escape(home or "主队")
    a = html.escape(away or "客队")
    t = html.escape((time or "").strip())
    why = html.escape(reason or "预测未成功")
    return (
        f"    <!-- {h} vs {a} -->\n"
        '    <div class="card">\n'
        f'      <div class="matchup"><span class="team" style="color:var(--home)">{h}</span>'
        f'<span class="vs">VS</span><span class="team" style="color:var(--away)">{a}</span></div>\n'
        f'      <div class="time">{t}</div>\n'
        '      <div style="text-align:center;"><span class="verdict draw">⏳ 本场预测暂缺</span></div>\n'
        f'      <div class="ref-box"><div class="ref-line">该场本次未取到有效预测（{why}），'
        '已保留占位，稍后重跑将自动补全。数据源：澳客实时盘口 + 正式预测链。</div></div>\n'
        "    </div>"
    )


def render_card(league: str, d: dict, time: str | None, actual_score: str | None = None) -> str:
    from domain.publication import delivery_prediction
    d = delivery_prediction(d, channel="html")
    if d["prediction_blocked"]:
        return render_placeholder_card(d.get("home_team", ""), d.get("away_team", ""),
                                       time, "预测阻断：" + d["blocked_reason"])
    home = html.escape(d.get("home_team") or "")
    away = html.escape(d.get("away_team") or "")
    cls, vtext = _verdict_block(d)
    mt = d.get("match_time") or time or ""
    date = d.get("match_date") or ""
    date_short = date[5:] if len(date) >= 10 else date
    time_label = f"{date_short} {mt}".strip()

    parts = [
        f"    <!-- {home} vs {away} -->",
        '    <div class="card">',
        f'      <div class="matchup"><span class="team" style="color:var(--home)">{home}</span>'
        f'<span class="vs">VS</span><span class="team" style="color:var(--away)">{away}</span></div>',
        f'      <div class="time">{html.escape(time_label)}</div>',
    ]
    banner = _result_banner(d, actual_score, score_fn=_sot_scores)
    if banner:
        parts.append(f"      {banner}")
    parts += [
        f'      <div style="text-align:center;"><span class="verdict {cls}">{html.escape(vtext)}</span></div>',
        f"      {_bars(d)}",
        '      <div class="prob-legend"><span>主胜</span><span>平局</span><span>客胜</span></div>',
        f"      {_total_goals_row(d)}",
        f"      {_scores_row(d)}",
        f"      {_market_lean_row(d)}",
        f"      {_ou_row(d)}",
        f"      {_odds_box(d)}",
    ]
    lean = _institution_lean(d)
    if lean:
        parts.append(f"      {lean}")
    parts.append(f"      {_reference_block(league, d)}")
    stakes = _stakes_block(d)
    if stakes:
        parts.append(f"      {stakes}")
    upset = _upset_block(d)
    if upset:
        parts.append(f"      {upset}")
    from feishu_prediction_layout import market_tier_text
    tier_line = market_tier_text(d)
    if tier_line:
        parts.append(f'      <div class="upset-row upset-mid"><b>{html.escape(tier_line)}</b></div>')
    parts.append(f"      {_tri_block(d)}")
    parts.append("    </div>")
    return "\n".join(p for p in parts if p.strip())


from presentation.prediction_html import render_html, render_delivery_card


# ----------------------------- 清单解析 / 主流程 -----------------------------

def parse_matches(league: str, date: str, args) -> list[dict]:
    """优先用显式清单，否则从 SoT 自动读取该日比赛。"""
    matches: list[dict] = []
    if args.matches_file:
        import json

        data = json.loads(Path(args.matches_file).read_text(encoding="utf-8"))
        for item in data:
            matches.append({"home": item["home"], "away": item["away"], "time": item.get("time")})
    for spec in args.match or []:
        parts = [p.strip() for p in spec.split(",")]
        if len(parts) < 2:
            raise SystemExit(f"--match 格式应为 主队,客队[,时间]，收到：{spec}")
        matches.append({"home": parts[0], "away": parts[1], "time": parts[2] if len(parts) > 2 else None})
    if not matches:
        matches = matches_for_date(league, date)
    return matches


def build_one_league(league: str, date: str, args) -> Path | None:
    matches = parse_matches(league, date, args)
    if not matches:
        print(f"[{LEAGUE_SHORT_NAMES.get(league, league)}] {date} 无比赛，跳过。", file=sys.stderr)
        return None

    output = (
        Path(args.output)
        if args.output
        else PROJECT_ROOT / league / "analysis" / "predictions" / f"{date}_predictions.html"
    )
    output.parent.mkdir(parents=True, exist_ok=True)

    actual_results = load_actual_results(league, date)
    cards = []
    placeholders = 0
    for m in matches:
        print(f"[预测] [{LEAGUE_SHORT_NAMES.get(league, league)}] {m['home']} vs {m['away']} ...", file=sys.stderr)
        d = None
        last_err = ""
        # 失败重试一次：临场盘口偶发抓取失败/超时，重试常能拿到；仍失败才落占位。
        for attempt in (1, 2):
            try:
                d = run_prediction(league, m["home"], m["away"], date, m.get("time"))
                break
            except RuntimeError as exc:
                last_err = str(exc).splitlines()[0][:120]
                print(f"  ⚠️ 第{attempt}次预测失败：{last_err}", file=sys.stderr)
        if d is None:
            # 关键修复：绝不静默 continue 丢场，改渲染占位卡片，保证网页场次与赛程一致。
            print(f"  ⏳ 两次均失败，渲染占位卡片：{m['home']} vs {m['away']}", file=sys.stderr)
            cards.append(render_placeholder_card(m["home"], m["away"], m.get("time"), last_err))
            placeholders += 1
            continue
        # predict-match 已把本次结果落库（archive/md/dashboard），回灌统一比分口径后再渲染。
        d = enrich_with_sot(d, league, date)
        actual = actual_results.get((m["home"], m["away"]))
        cards.append(render_card(league, d, m.get("time"), actual))

    if not cards:
        print(f"[{LEAGUE_SHORT_NAMES.get(league, league)}] {date} 无有效预测，未生成页面。", file=sys.stderr)
        return None

    output.write_text(render_html(league, date, cards), encoding="utf-8")
    ok = len(cards) - placeholders
    tail = f"（{len(cards)} 场，其中 {placeholders} 场占位待补）" if placeholders else f"（{len(cards)} 场）"
    print(f"[完成] 已生成 {output}{tail}，成功预测 {ok} 场", file=sys.stderr)
    return output


def main() -> int:
    ap = argparse.ArgumentParser(description="五大联赛每日预测网页生成器")
    ap.add_argument("--date", required=True, help="比赛日期 YYYY-MM-DD")
    ap.add_argument("--league", choices=FIVE_LEAGUES, help="联赛代码（不填需配合 --all-leagues）")
    ap.add_argument("--all-leagues", action="store_true", help="对该日全部五大联赛各生成一页")
    ap.add_argument("--match", action="append", help="比赛 主队,客队[,时间]，可重复（仅单联赛模式）")
    ap.add_argument("--matches-file", help="比赛清单 JSON 文件（仅单联赛模式）")
    ap.add_argument("--output", help="输出 HTML 路径（默认 <league>/analysis/predictions/<date>_predictions.html）")
    args = ap.parse_args()

    print(f"[赛季] SEASON={current_season()}", file=sys.stderr)

    if args.all_leagues:
        if args.match or args.matches_file or args.output:
            raise SystemExit("--all-leagues 不能与 --match/--matches-file/--output 同用")
        generated = [build_one_league(lg, args.date, args) for lg in FIVE_LEAGUES]
        print(f"[完成] 全联赛模式：共生成 {sum(1 for g in generated if g)} 页。", file=sys.stderr)
        return 0

    if not args.league:
        raise SystemExit("需要 --league <code>（或用 --all-leagues）")
    build_one_league(args.league, args.date, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
