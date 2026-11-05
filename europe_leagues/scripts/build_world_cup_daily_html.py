#!/usr/bin/env python3
"""世界杯每日预测网页生成器。

显式传入当天比赛清单，对每场重跑正式 `predict-match --json` 取最新完整数据，
渲染暗色卡片 HTML（胜平负概率 + 比分 + 大小球 + 真实欧赔/亚盘/凯利原始盘口
+ 三轴研判 + 临场资金质检 + 爆冷预警）。

- 数据源：每场重新调用 `prediction_system.py predict-match`（用户口径，盘口最新）。
- 输出：world_cup/analysis/predictions/<date>_predictions.html。
- 不发起额外网络请求，仅复用正式预测链；盘口缺失时如实标注。

用法：
    python3 scripts/build_world_cup_daily_html.py --date 2026-06-17 \
        --match 法国,塞内加尔,03:00 \
        --match 伊拉克,挪威,06:00 \
        --match 阿根廷,阿尔及利亚,09:00 \
        --match 奥地利,约旦,12:00

    # 或从 JSON 文件读清单：[{"home":"法国","away":"塞内加尔","time":"03:00"}, ...]
    python3 scripts/build_world_cup_daily_html.py --date 2026-06-17 --matches-file matches.json
"""

from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from domain.score_projection import project_scores_for_side

PRED_DIR = PROJECT_ROOT / "world_cup" / "analysis" / "predictions"
TEAMS_MD = PROJECT_ROOT / "world_cup" / "teams_2026.md"
PLAYERS_DIR = PROJECT_ROOT / "world_cup" / "players"

WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

_ROSTER_CACHE: dict[str, list[dict]] = {}


def _norm_player_name(name: str) -> str:
    return re.sub(r"[\s·•・.．,，-]+", "", str(name or "").lower())


def _team_roster(team: str) -> list[dict]:
    team = str(team or "").strip()
    if not team:
        return []
    if team in _ROSTER_CACHE:
        return _ROSTER_CACHE[team]
    path = PLAYERS_DIR / f"{team}.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        _ROSTER_CACHE[team] = []
        return []
    players = payload.get("players") if isinstance(payload, dict) else []
    roster = players if isinstance(players, list) else []
    _ROSTER_CACHE[team] = roster
    return roster


def _roster_name_keys(team: str) -> set[str]:
    keys: set[str] = set()
    for p in _team_roster(team):
        if not isinstance(p, dict):
            continue
        for field in ("name_cn", "name", "short_name", "known_as"):
            key = _norm_player_name(p.get(field) or "")
            if key:
                keys.add(key)
    return keys


def _lineup_matches_roster(items: list, team: str) -> bool:
    """澳客阵容页偶发串场；低命中率时不使用该侧阵容。"""
    names = [_norm_player_name((p or {}).get("name") or "") for p in (items or []) if isinstance(p, dict)]
    names = [n for n in names if n]
    if len(names) < 4:
        return True
    roster_keys = _roster_name_keys(team)
    if not roster_keys:
        return True
    hits = sum(1 for n in names if n in roster_keys or any(n and (n in r or r in n) for r in roster_keys))
    return hits >= max(2, int(len(names) * 0.35))


def _fallback_regular_xi(team: str) -> list[dict]:
    """用本地世界杯大名单兜底生成常规阵容骨架，避免串用其他国家球员。"""
    roster = [p for p in _team_roster(team) if isinstance(p, dict)]
    if not roster:
        return []
    plan = [("门将", 1), ("后卫", 4), ("中场", 3), ("前锋", 3)]
    picked: list[dict] = []
    seen: set[int] = set()
    for pos, limit in plan:
        for idx, p in enumerate(roster):
            if idx in seen or pos not in str(p.get("position") or ""):
                continue
            picked.append({
                "number": p.get("number") or p.get("shirt_number"),
                "name": p.get("name_cn") or p.get("name") or "",
                "position": p.get("position") or "",
                "_source": "local_world_cup_roster_fallback",
            })
            seen.add(idx)
            if sum(1 for x in picked if pos in str(x.get("position") or "")) >= limit:
                break
    if len(picked) < 11:
        for idx, p in enumerate(roster):
            if idx in seen:
                continue
            picked.append({
                "number": p.get("number") or p.get("shirt_number"),
                "name": p.get("name_cn") or p.get("name") or "",
                "position": p.get("position") or "",
                "_source": "local_world_cup_roster_fallback",
            })
            if len(picked) >= 11:
                break
    return picked[:11]


def _player_identity_key(p: dict) -> str:
    name = _norm_player_name((p or {}).get("name") or "")
    number = str((p or {}).get("number") or (p or {}).get("shirt_number") or "").strip()
    if name:
        return name
    return f"#{number}" if number else ""


def _complete_regular_xi(team: str, items: list | None) -> tuple[list[dict], bool]:
    """把澳客只渲染出 6~10 人的首发名单补齐到 11 人。

    澳客阵容 tab 本身应提供 11 人；这里仅处理「已从 tab 解析出部分球员」的兼容补齐，
    不在阵容页完全缺失/某侧 0 人时用本地大名单冒充首发。
    """
    existing = [dict(p) for p in (items or []) if isinstance(p, dict) and ((p.get("name") or p.get("number")))]
    if len(existing) >= 11:
        return existing[:11], False
    if not existing:
        return [], False

    fallback = _fallback_regular_xi(team)
    if not fallback:
        return existing[:11], False

    seen = {_player_identity_key(p) for p in existing if _player_identity_key(p)}
    completed = list(existing)
    for p in fallback:
        key = _player_identity_key(p)
        if key and key in seen:
            continue
        completed.append(dict(p))
        if key:
            seen.add(key)
        if len(completed) >= 11:
            break
    return completed[:11], len(completed) >= 11 and len(existing) < 11


def _validated_lineup(d: dict) -> tuple[dict, dict]:
    ms = d.get("market_snapshot") or {}
    src = ms.get("阵容") or {}
    home = d.get("home_team") or ""
    away = d.get("away_team") or ""
    if not isinstance(src, dict) or not (src.get("available") or src.get("found")):
        return {}, {"home_fallback": False, "away_fallback": False, "home_completed": False, "away_completed": False}
    lineup = dict(src)
    meta = {"home_fallback": False, "away_fallback": False, "home_completed": False, "away_completed": False}
    for side, team in (("home", home), ("away", away)):
        key = f"{side}_starting_xi"
        items = lineup.get(key) or []
        if not _lineup_matches_roster(items, team):
            lineup[key] = []
            lineup[f"{side}_starting_value_wan"] = None
            lineup[f"{side}_injury_count"] = None
            lineup[f"{side}_lineup_warning"] = "okooo_lineup_identity_mismatch"
        else:
            lineup[key] = [dict(p) for p in items if isinstance(p, dict)][:11]
            if len(lineup[key]) != 11:
                lineup[f"{side}_lineup_warning"] = "okooo_lineup_partial"
    from domain.lineup_quality import assess_lineup
    quality = assess_lineup(
        lineup, as_of_time=d.get("as_of_time") or d.get("timestamp"),
        match_id=str(d.get("match_id") or ""),
    )
    meta["lineup_quality"] = quality
    lineup["lineup_quality"] = quality
    return lineup, meta


def load_actual_results(date: str) -> dict:
    """从 teams_2026.md 读取指定日期已回填的真实赛果。
    返回 {(主队, 客队): "比分"}，比分为 "-" 视为未完赛、跳过。
    """
    results: dict = {}
    if not TEAMS_MD.exists():
        return results
    for line in TEAMS_MD.read_text(encoding="utf-8").splitlines():
        if not line.startswith(f"| {date} "):
            continue
        cols = [c.strip() for c in line.split("|")]
        if len(cols) < 7:
            continue
        home, score, away = cols[3], cols[4], cols[5]
        if re.match(r"^\d+-\d+$", score):
            results[(home, away)] = score
    return results



def _fmt_pct(x: float) -> str:
    return f"{round(float(x or 0.0) * 100, 1)}%"


def _fmt_num(x, nd: int = 2) -> str:
    try:
        return f"{float(x):.{nd}f}"
    except (TypeError, ValueError):
        return "—"


def _fmt_line(line) -> str:
    try:
        f = float(line)
        return str(int(f)) if f.is_integer() else str(f)
    except (TypeError, ValueError):
        return "—"


def _company_mode_label(mode: str, consensus: dict | None) -> str:
    consensus = consensus or {}
    if mode == "multi_company_consensus":
        n = consensus.get("company_count") or len(consensus.get("all_companies") or [])
        return f"{n}家共识" if n else "多家共识"
    if mode == "single_company":
        return "单家"
    if mode == "average_row_fallback":
        return "均盘兜底"
    return mode or "—"


def run_prediction(home: str, away: str, date: str, time: str | None, match_id: str | None = None) -> dict:
    """调用正式 predict-match 取单场完整 JSON。"""
    cmd = [
        sys.executable,
        "prediction_system.py",
        "predict-match",
        "--league",
        "world_cup",
        "--home-team",
        home,
        "--away-team",
        away,
        "--date",
        date,
        "--json",
    ]
    if time:
        cmd += ["--time", time]
    if match_id:
        cmd += ["--match-id", str(match_id)]
    proc = subprocess.run(
        cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True
    )
    if proc.returncode != 0:
        raise RuntimeError(f"predict-match 失败 ({home} vs {away}):\n{proc.stderr[-2000:]}")
    # stdout 可能含非 JSON 前缀，定位首个 '{'
    out = proc.stdout
    idx = out.find("{")
    if idx < 0:
        raise RuntimeError(f"未取到 JSON 输出 ({home} vs {away})")
    payload = json.loads(out[idx:])
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise RuntimeError(f"预测结果结构异常 ({home} vs {away})")
    return data


def _verdict_block(d: dict) -> tuple[str, str]:
    pred = d.get("prediction") or ""
    conf = d.get("confidence") or 0.0
    cls = "v-draw"
    if pred == "主胜":
        cls = "v-home"
    elif pred == "客胜":
        cls = "v-away"
    return cls, f"{pred} · {_fmt_pct(conf)}"


def _odds_box(d: dict) -> str:
    ms = d.get("market_snapshot") or {}
    from domain.market_water import normalize_market_water
    ms = normalize_market_water(ms)
    eu = ms.get("欧赔") or {}
    ya = ms.get("亚值") or {}
    ke = ms.get("凯利") or {}
    ou = ms.get("大小球") or {}

    lines = []
    # 欧赔
    ei, ef = eu.get("initial") or {}, eu.get("final") or {}
    if ef:
        mode = _company_mode_label(eu.get("company_mode"), eu.get("consensus"))
        lines.append(
            f'<div class="odds-line"><span class="k">欧赔</span><span class="v">'
            f'开 {_fmt_num(ei.get("home"))} / {_fmt_num(ei.get("draw"))} / {_fmt_num(ei.get("away"))} '
            f'→ 终 <b>{_fmt_num(ef.get("home"))} / {_fmt_num(ef.get("draw"))} / {_fmt_num(ef.get("away"))}</b> '
            f'<em>（{mode}）</em></span></div>'
        )
    # 亚盘
    ai, af = ya.get("initial") or {}, ya.get("final") or {}
    if af:
        mode = _company_mode_label(ya.get("company_mode"), ya.get("consensus"))
        it = ai.get("handicap_text") or "—"
        ft = af.get("handicap_text") or "—"
        fv = af.get("handicap_value")
        ft_full = f"{ft}({_fmt_num(fv)})" if fv is not None else ft
        hw, aw = af.get("home_water"), af.get("away_water")
        water = f" 小数赔率 {_fmt_num(hw)}/{_fmt_num(aw)}" if hw is not None else ""
        if it == ft:
            body = f"{ft_full}未动{water}"
        else:
            iv = ai.get("handicap_value")
            it_full = f"{it}({_fmt_num(iv)})" if iv is not None else it
            body = f"开 {it_full} → 终 <b>{ft_full}</b>{water}"
        lines.append(
            f'<div class="odds-line"><span class="k">亚盘</span><span class="v">{body} <em>（{mode}）</em></span></div>'
        )
    # 凯利
    kf = ke.get("final") or {}
    if kf:
        lines.append(
            f'<div class="odds-line"><span class="k">凯利</span><span class="v">'
            f'主 {_fmt_num(kf.get("home"))} / 平 {_fmt_num(kf.get("draw"))} / 客 {_fmt_num(kf.get("away"))}</span></div>'
        )
    # 大小
    of = ou.get("final") or {}
    if of:
        lines.append(
            f'<div class="odds-line"><span class="k">大小</span><span class="v">'
            f'大 {_fmt_num(of.get("over"))} / 小 {_fmt_num(of.get("under"))} @ {_fmt_line(of.get("line"))}</span></div>'
        )
    if not lines:
        return ""
    return (
        '<div class="odds-box">\n'
        '        <div class="obx-title">真实盘口原始数据 <span>· 澳客实时采集</span></div>\n        '
        + "\n        ".join(lines)
        + "\n      </div>"
    )


def _institution_lean(d: dict) -> str:
    """从真实盘口推导「机构看好走向」：方向（欧赔隐含概率+亚盘水位佐证）+ 大小球（大小赔率对比）。
    纯盘口口径、不依赖模型，并与模型预测对比标注一致/分歧。盘口缺失则不渲染对应行。
    """
    ms = d.get("market_snapshot") or {}
    eu = (ms.get("欧赔") or {}).get("final") or {}
    ya = (ms.get("亚值") or {}).get("final") or {}
    ou = (ms.get("大小球") or {}).get("final") or {}

    rows = []

    # 方向：欧赔去水归一隐含概率，取最高一项
    h, dr, a = eu.get("home"), eu.get("draw"), eu.get("away")
    inst_dir = None
    dir_txt = ""
    try:
        if h and dr and a:
            ih, idr, ia = 1.0 / float(h), 1.0 / float(dr), 1.0 / float(a)
            s = ih + idr + ia
            pairs = [("主胜", ih / s, "var(--home)"), ("平局", idr / s, "var(--draw)"),
                     ("客胜", ia / s, "var(--away)")]
            pairs.sort(key=lambda x: x[1], reverse=True)
            inst_dir, p_top, color = pairs[0]
            dir_txt = f'<b style="color:{color}">{inst_dir}</b>（隐含 {_fmt_pct(p_top)}）'
    except (TypeError, ValueError, ZeroDivisionError):
        dir_txt = ""

    # 亚盘水位佐证：低水一方为机构受注方
    hw, aw = ya.get("home_water"), ya.get("away_water")
    try:
        if hw is not None and aw is not None and abs(float(hw) - float(aw)) >= 0.02:
            side = "上盘(主)" if float(hw) < float(aw) else "下盘(客)"
            dir_txt += f'，亚盘{side}低水 {_fmt_num(min(float(hw), float(aw)))} 受注'
    except (TypeError, ValueError):
        pass

    if dir_txt:
        model_dir = d.get("prediction") or ""
        agree = ""
        if inst_dir and model_dir:
            agree = ('<span class="inst-ok">与模型一致</span>' if inst_dir == model_dir
                     else '<span class="inst-diff">与模型分歧</span>')
        rows.append(f'<div class="inst-line"><span class="inst-k">方向</span>'
                    f'<span class="inst-v">{dir_txt} {agree}</span></div>')

    # 大小球：低赔一方为机构看好侧
    ov, un, line = ou.get("over"), ou.get("under"), ou.get("line")
    try:
        if ov and un:
            ovf, unf = float(ov), float(un)
            if abs(ovf - unf) < 0.04:
                ou_txt = f'<b>中性</b>（大 {_fmt_num(ovf)} ≈ 小 {_fmt_num(unf)} @ {_fmt_line(line)}）'
                inst_ou = None
            else:
                inst_ou = "大球" if ovf < unf else "小球"
                ou_txt = f'<b>{inst_ou}</b>（大 {_fmt_num(ovf)} / 小 {_fmt_num(unf)} @ {_fmt_line(line)}）'
            mou = d.get("over_under") or {}
            model_neutral = bool(mou.get("ou_neutral") or mou.get("stakes_neutral"))
            agree = ""
            if inst_ou and not model_neutral:
                # 大小球 side 边界口径统一（2026-08-24）：与后端 result_manager / persistence /
                # rag_store 一致采用严格 `>`，over==under 归「小球」，避免网页与落库/复盘边界分歧。
                model_ou = "大球" if (mou.get("over") or 0.0) > (mou.get("under") or 0.0) else "小球"
                agree = ('<span class="inst-ok">与模型一致</span>' if inst_ou == model_ou
                         else '<span class="inst-diff">与模型分歧</span>')
            elif inst_ou and model_neutral:
                agree = '<span class="inst-diff">模型中性·不下注</span>'
            rows.append(f'<div class="inst-line"><span class="inst-k">大小球</span>'
                        f'<span class="inst-v">{ou_txt} {agree}</span></div>')
    except (TypeError, ValueError):
        pass

    if not rows:
        return ""
    return (
        '<div class="inst-box">\n'
        '        <div class="inst-title">🏦 机构看好走向 <span>· 盘口隐含、非模型</span></div>\n        '
        + "\n        ".join(rows)
        + "\n      </div>"
    )


def _lineup_block(d: dict) -> str:
    """淘汰赛阵容信息：优先展示澳客阵容页首发/预计首发，缺失时安全降级。"""
    lineup, meta = _validated_lineup(d)
    if not lineup:
        return ""

    def _team_list(items: list) -> str:
        rows = []
        for p in (items or [])[:11]:
            if not isinstance(p, dict):
                continue
            number = p.get("number")
            name = str(p.get("name") or "").strip()
            pos = str(p.get("position") or "").strip()
            if not name:
                continue
            shirt = f"{int(number)}号 " if isinstance(number, (int, float)) else (f"{html.escape(str(number))}号 " if number else "")
            pos_txt = f"<em>{html.escape(pos)}</em>" if pos else ""
            rows.append(f"<span>{shirt}{html.escape(name)}{pos_txt}</span>")
        return "".join(rows)

    home_xi = _team_list(lineup.get("home_starting_xi") or [])
    away_xi = _team_list(lineup.get("away_starting_xi") or [])
    if not home_xi and not away_xi:
        return ""

    home = html.escape(d.get("home_team") or "主队")
    away = html.escape(d.get("away_team") or "客队")

    def _value(v) -> str:
        try:
            return f"{float(v):.0f}万"
        except (TypeError, ValueError):
            return "—"

    hv = _value(lineup.get("home_starting_value_wan"))
    av = _value(lineup.get("away_starting_value_wan"))
    hi = "—" if lineup.get("home_injury_count") is None else int(lineup.get("home_injury_count") or 0)
    ai = "—" if lineup.get("away_injury_count") is None else int(lineup.get("away_injury_count") or 0)
    quality = meta.get("lineup_quality") or {}
    source_notes = ["已确认且在有效时间内"] if quality.get("allowed") else ["未通过首发确认或时效校验，仅供观察"]
    if lineup.get("home_lineup_warning") or lineup.get("away_lineup_warning"):
        source_notes.append("名单缺失或不完整，保留实际采集人数")
    source_note = f"；{'；'.join(source_notes)}" if source_notes else ""
    return (
        '<div class="lineup-box">\n'
        '        <div class="lineup-title">📋 阵容页名单 <span>· 确认状态见下方说明</span></div>\n'
        f'        <div class="lineup-meta">首发身价：{home} {hv} / {away} {av}；伤停计数：{home} {hi} / {away} {ai}{source_note}</div>\n'
        '        <div class="lineup-cols">\n'
        f'          <div><b style="color:var(--home)">{home}</b>{home_xi or "<span>暂无</span>"}</div>\n'
        f'          <div><b style="color:var(--away)">{away}</b>{away_xi or "<span>暂无</span>"}</div>\n'
        '        </div>\n'
        '      </div>'
    )


def _group_stage_form(team: str) -> dict:
    """从 teams_2026.md 小组赛赛程提取球队近期世界杯表现。"""
    stat = {"played": 0, "win": 0, "draw": 0, "loss": 0, "gf": 0, "ga": 0, "results": []}
    if not TEAMS_MD.exists():
        return stat
    in_group_stage = False
    score_re = re.compile(r"^(\d+)-(\d+)$")
    for line in TEAMS_MD.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("### "):
            in_group_stage = stripped.startswith("### 小组赛")
            continue
        if not in_group_stage or not stripped.startswith("|"):
            continue
        cols = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cols) < 6:
            continue
        date, _time, home, score, away, _note = cols[:6]
        m = score_re.match(score)
        if not m or team not in {home, away}:
            continue
        hs, as_ = int(m.group(1)), int(m.group(2))
        is_home = team == home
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
        opp = away if is_home else home
        stat["results"].append(f"{date[5:]} {tag}{opp}{gf}-{ga}")
    return stat


def _form_text(team: str) -> str:
    st = _group_stage_form(team)
    if not st.get("played"):
        return f"{team}小组赛样本缺失"
    recent = "、".join(st.get("results")[-3:])
    return (
        f"{team}小组赛{st['win']}胜{st['draw']}平{st['loss']}负，"
        f"进{st['gf']}失{st['ga']}；{recent}"
    )


def _lineup_summary(d: dict) -> str:
    home = d.get("home_team") or "主队"
    away = d.get("away_team") or "客队"
    lineup, meta = _validated_lineup(d)
    if not lineup:
        return "阵容页暂无可验证名单，人员配置暂不参与阵容研判。"

    def _safe_float(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    hv = _safe_float(lineup.get("home_starting_value_wan"))
    av = _safe_float(lineup.get("away_starting_value_wan"))
    hxi = lineup.get("home_starting_xi") or []
    axi = lineup.get("away_starting_xi") or []

    def _counts(items):
        out = {"门将": 0, "后卫": 0, "中场": 0, "前锋": 0}
        names = []
        for p in items[:11]:
            if not isinstance(p, dict):
                continue
            pos = str(p.get("position") or "")
            for key in out:
                if key in pos:
                    out[key] += 1
                    break
            if p.get("name"):
                names.append(str(p.get("name")))
        return out, names

    hc, hn = _counts(hxi)
    ac, an = _counts(axi)
    if hv and av:
        ratio = max(hv, av) / max(1.0, min(hv, av))
        stronger = home if hv >= av else away
        gap = "实力差距明显" if ratio >= 2.0 else ("实力略占优" if ratio >= 1.25 else "实力接近")
        value_txt = f"首发身价{home}{hv:.0f}万 vs {away}{av:.0f}万，{stronger}{gap}。"
    else:
        value_txt = "首发身价样本不足，实力差距更多依赖赔率与小组赛表现校准。"
    if meta.get("home_fallback") or meta.get("away_fallback"):
        value_txt += " 阵容页存在球队身份串场，已改用本地世界杯大名单常规骨架兜底。"
    home_shape = f"{home}配置约{hc['后卫']}后卫/{hc['中场']}中场/{hc['前锋']}前锋"
    away_shape = f"{away}配置约{ac['后卫']}后卫/{ac['中场']}中场/{ac['前锋']}前锋"
    key_players = []
    if hn:
        key_players.append(f"{home}常规骨架：{'、'.join(hn[:4])}")
    if an:
        key_players.append(f"{away}常规骨架：{'、'.join(an[:4])}")
    return value_txt + f" {home_shape}，{away_shape}。" + (" " + "；".join(key_players) if key_players else "")


def _style_summary(d: dict) -> str:
    ou = d.get("over_under") or {}
    eg = d.get("expected_goals") or {}
    total_xg = eg.get("total")
    line = ou.get("line")
    try:
        total_f = float(total_xg)
    except (TypeError, ValueError):
        total_f = None
    tempo = "节奏偏谨慎、先防守再寻找转换" if (total_f is not None and total_f <= 2.35) else "节奏具备拉开空间和对攻可能"
    if ou.get("ou_neutral") or ou.get("stakes_neutral"):
        ou_txt = f"大小球@{_fmt_line(line)}为中性，不强行下注，说明节奏分歧仍在。"
    else:
        side = "大球" if (ou.get("over") or 0.0) > (ou.get("under") or 0.0) else "小球"
        ou_txt = f"大小球模型偏{side}@{_fmt_line(line)}。"
    return f"战术节奏判断：{tempo}；{ou_txt}"


def _score_pick_text(d: dict) -> str:
    scores = _model_scores(d)
    if not scores:
        return "比分候选不足，倾向以胜平负方向为主。"
    main_score, main_prob = scores[0]
    pred = _prediction_label(d) or d.get("prediction") or "方向未定"
    probs = d.get("all_probabilities") or {}
    prob_txt = ", ".join(f"{k}{_fmt_pct(probs.get(k) or 0.0)}" for k in ["主胜", "平局", "客胜"] if k in probs)
    eg = d.get("expected_goals") or {}
    xg_txt = ""
    if eg:
        xg_txt = f"；预期进球{_fmt_num(eg.get('home'))}-{_fmt_num(eg.get('away'))}"
    return f"常规时间主推比分：{main_score}（方向：{pred}，条件概率{_fmt_pct(main_prob)}；{prob_txt}{xg_txt}）。"


def _upset_score_text(d: dict) -> str:
    pred = _prediction_label(d)
    probs = d.get("all_probabilities") or {}
    ranked = sorted([(k, float(probs.get(k) or 0.0)) for k in ("主胜", "平局", "客胜")], key=lambda x: x[1], reverse=True)
    runner = next((x for x in ranked if x[0] != pred), ("平局", 0.0))
    runner_label, runner_prob = runner
    if pred == "主胜":
        upset_score = "1-1" if runner_label == "平局" else "0-1"
    elif pred == "客胜":
        upset_score = "1-1" if runner_label == "平局" else "1-0"
    else:
        upset_score = "1-0" if runner_label == "主胜" else "0-1"
    up = d.get("upset_potential") or {}
    lvl = up.get("level") or "低"
    factors = [str(x) for x in (up.get("factors") or [])[:2] if str(x).strip()]
    tri = d.get("tri_axis_consistency") or {}
    drift = ((tri.get("market_drift") or {}).get("drift"))
    if drift is not None:
        try:
            if float(drift) > 0.05:
                factors.append("热门封盘走冷，需防守平/冷门脚本")
            elif float(drift) < -0.05:
                factors.append("热门封盘走热，防范低赔方向过热")
        except (TypeError, ValueError):
            pass
    reason = "；".join(factors) or f"第二方向{runner_label}仍有{_fmt_pct(runner_prob)}，淘汰赛单场制容错低。"
    return f"爆冷/对冲比分：{upset_score}（爆冷等级{lvl}；理由：{reason}）。"


def _reference_prediction_block(d: dict) -> str:
    """后续世界杯赛程统一展示：阵容点评 + 状态战术 + 主推比分 + 爆冷比分。"""
    home = html.escape(d.get("home_team") or "主队")
    away = html.escape(d.get("away_team") or "客队")
    lineup = html.escape(_lineup_summary(d))
    form = html.escape(_form_text(d.get("home_team") or "") + "；" + _form_text(d.get("away_team") or ""))
    style = html.escape(_style_summary(d))
    main_pick = html.escape(_score_pick_text(d))
    upset_pick = html.escape(_upset_score_text(d))
    stakes = d.get("stakes_scenario") or {}
    route = d.get("knockout_route") or {}
    pressure = ""
    if isinstance(stakes, dict) and stakes.get("distortion") and stakes.get("summary"):
        pressure = f"出线/战意：{html.escape(str(stakes.get('summary')))}。"
    elif route:
        pressure = "出线/战意：淘汰赛单场定生死，常规时间若打平仍有加时与点球，强队也会更重视风险控制。"
    return (
        '<div class="ref-box">\n'
        '        <div class="ref-title">🧭 参考预测分析 <span>· 阵容/状态/战术/战意综合</span></div>\n'
        f'        <div class="ref-line"><b>人员配置</b>：{lineup}</div>\n'
        f'        <div class="ref-line"><b>小组赛状态</b>：{form}</div>\n'
        f'        <div class="ref-line"><b>战术倾向</b>：{style}{pressure}</div>\n'
        f'        <div class="ref-line"><b>比分预测</b>：{main_pick}</div>\n'
        f'        <div class="ref-line"><b>爆冷比分</b>：{upset_pick}</div>\n'
        f'        <div class="ref-foot">{home} vs {away} 的结论以90分钟常规时间口径为准；若预测平局，代表更高概率进入加时/点球决胜窗口。</div>\n'
        '      </div>'
    )


def _ou_row(d: dict) -> str:
    ou = d.get("over_under") or {}
    if not ou.get("available"):
        reason = str(ou.get("reason") or "missing_real_market_line").strip()
        reason_label = "缺少真实盘口线" if reason == "missing_real_market_line" else html.escape(reason)
        return (
            f'<div class="ou-row">大小球：<b style="color:var(--draw)">待补真实盘口</b> '
            f'<span style="color:var(--muted)">（{reason_label}）</span></div>'
        )
    over = ou.get("over") or 0.0
    under = ou.get("under") or 0.0
    line = ou.get("line")
    if ou.get("stakes_neutral"):
        # 动机扭曲场次：大小球单边不可信，展示为中性/不建议。
        return (
            f'<div class="ou-row">大小球：<b style="color:var(--draw)">中性·不建议</b> '
            f'@ {_fmt_line(line)} <span style="color:var(--muted)">（出线情景失真）</span></div>'
        )
    if ou.get("ou_neutral"):
        # 大小球转中性：方案 A 恒定中性(无 edge) 或证据不足，均展示为中性/不建议。
        reason_code = ou.get("neutral_reason") or ""
        conv = ou.get("conviction") or {}
        # 升盘反打大球预警优先级最高（91 场样本大球率 64.3%），覆盖底层"无统计优势"文案。
        if conv.get("line_up_over_reversal"):
            init_line = conv.get("initial_line")
            delta = conv.get("line_delta")
            delta_txt = f"+{delta:g}" if isinstance(delta, (int, float)) else ""
            trail = (
                f'<div class="ou-row" style="color:var(--warn,#f5a623);font-weight:600;">'
                f'⚠️ 升盘反打大球预警：盘口从 {_fmt_line(init_line)} 升至 {_fmt_line(line)}({delta_txt})，'
                f'模型预小仅 35.7% 命中，历史大球率 64.3%（14 场样本）</div>'
            )
            return (
                f'<div class="ou-row">大小球：<b style="color:var(--draw)">中性·不建议</b> '
                f'@ {_fmt_line(line)} <span style="color:#f5a623;font-weight:700;">'
                f'（⚠️ 升盘反打大球）</span></div>' + trail
            )
        if reason_code == "high_line_under_guard":
            tag = "⚠️ 高盘预小需谨慎"
        elif reason_code == "ou_neutral_policy":
            tag = "无统计优势"
        elif reason_code == "neutral_line_low_margin":
            tag = "中性盘边际不足"
        else:
            tag = "盘口信号不足"
        return (
            f'<div class="ou-row">大小球：<b style="color:var(--draw)">中性·不建议</b> '
            f'@ {_fmt_line(line)} <span style="color:var(--muted)">（{tag}）</span></div>'
        )
    side = "大球" if over > under else "小球"
    main = max(over, under)
    other = min(over, under)
    other_label = "小球" if side == "大球" else "大球"
    # 盘口漂移
    market = ou.get("market") or {}
    fi = (market.get("initial") or {}).get("line")
    ff = (market.get("final") or {}).get("line")
    drift_txt = "盘口未动 " + _fmt_line(line)
    if fi is not None and ff is not None and float(fi) != float(ff):
        arrow = "升" if float(ff) > float(fi) else "降"
        drift_txt = f"盘口{arrow} {_fmt_line(fi)}→{_fmt_line(ff)}"
    conv = ou.get("conviction") or {}
    xg_badge = ""
    if conv.get("xg_conviction_gate"):
        tl = conv.get("total_lambda")
        tl_txt = f"{tl:.2f}" if isinstance(tl, (int, float)) else "—"
        xg_badge = (
            f'<div class="ou-row" style="color:var(--home,#4FD1B5);font-weight:600;">'
            f'✅ xG 破 push 闸门：预期进球 λ={tl_txt} ∈ [2.7,3.1)，'
            f'93 场样本命中率 70.59%（+15.75pp vs 基线 54.84%）</div>'
        )
    return (
        f'<div class="ou-row">大小球：<b>{side} {_fmt_pct(main)}</b> / {other_label} {_fmt_pct(other)} '
        f'@ {_fmt_line(line)} <span style="color:var(--draw)">（{drift_txt}）</span></div>'
        + xg_badge
    )


def _total_goals_row(d: dict) -> str:
    tg = d.get("total_goals") or {}
    buckets = tg.get("buckets") or {}
    tops = tg.get("top_totals") or []
    if not tops and not buckets:
        return ""

    ou = d.get("over_under") or {}
    line = ou.get("line")
    over_p, under_p = ou.get("over") or 0.0, ou.get("under") or 0.0
    ou_neutral = bool(ou.get("ou_neutral") or ou.get("stakes_neutral"))

    same_side = []
    if buckets and line is not None and not ou_neutral:
        try:
            lf = float(line)
            side = "大" if over_p > under_p else "小"
            picked = []
            for key, prob in buckets.items():
                m = re.match(r"^(\d+)", str(key))
                if not m:
                    continue
                total = int(m.group(1))
                # 尾桶 '7+' 视为该档下界(7)，仍属大球侧
                in_side = total > lf if side == "大" else total < lf
                if in_side:
                    picked.append((str(key), float(prob or 0.0)))
            mass = sum(p for _, p in picked)
            if mass > 0:
                picked = [(k, p / mass) for k, p in picked]
                picked.sort(key=lambda x: x[1], reverse=True)
                same_side = picked[:3]
        except (TypeError, ValueError):
            same_side = []

    if same_side:
        head_k, head_p = same_side[0]
        body = f"<b>{head_k} 球</b>({_fmt_pct(head_p)})"
        rest = " / ".join(f"{k}球({_fmt_pct(p)})" for k, p in same_side[1:3])
        if rest:
            body += f" / {rest}"
        return f'<div class="total-row">最可能总进球：{body}</div>'

    if not tops:
        return ""
    head = tops[0]
    rest = " / ".join(f"{t.get('total')}球({_fmt_pct(t.get('prob'))})" for t in tops[1:3])
    body = f"<b>{head.get('total')} 球</b>({_fmt_pct(head.get('prob'))})"
    if rest:
        body += f" / {rest}"
    return f'<div class="total-row">最可能总进球：{body}</div>'


def _raw_model_scores(d: dict) -> list[tuple[str, float]]:
    """读取模型原始 top_scores，作为投影失败时的降级兜底。"""
    out: list[tuple[str, float]] = []
    for item in (d.get("top_scores") or [])[:3]:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            sc, p = str(item[0]), float(item[1] or 0.0)
        elif isinstance(item, dict):
            sc, p = str(item.get("score")), float(item.get("prob") or 0.0)
        else:
            continue
        if sc:
            out.append((sc, p))
    return out


def _score_outcome(score: str) -> str | None:
    m = re.match(r"^(\d+)-(\d+)$", str(score or "").strip())
    if not m:
        return None
    home, away = int(m.group(1)), int(m.group(2))
    if home > away:
        return "主胜"
    if home < away:
        return "客胜"
    return "平局"


def _prediction_label(d: dict) -> str:
    pred = str(d.get("prediction") or "").strip()
    if pred in {"主胜", "平局", "客胜"}:
        return pred
    probs = d.get("all_probabilities") or {}
    if probs:
        return max(("主胜", "平局", "客胜"), key=lambda k: probs.get(k) or 0.0)
    return ""


def _align_scores_to_prediction(d: dict, scores: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """网页最终兜底：比分候选必须与卡片展示的最终预测方向一致。"""
    prediction = _prediction_label(d)
    cleaned: list[tuple[str, float]] = []
    seen: set[str] = set()
    for sc, p in scores:
        sc = str(sc).strip()
        if not sc or sc in seen or not re.match(r"^\d+-\d+$", sc):
            continue
        seen.add(sc)
        cleaned.append((sc, float(p or 0.0)))

    if prediction == "平局":
        candidates = cleaned + [item for item in _raw_model_scores(d) if item[0] not in seen]
        preferred = next(
            (
                (sc, p)
                for wanted in ["1-1", "0-0", "2-2", "3-3"]
                for sc, p in candidates
                if sc == wanted and _score_outcome(sc) == "平局"
            ),
            None,
        )
        if preferred is None:
            draw_candidate = next(((sc, p) for sc, p in candidates if _score_outcome(sc) == "平局"), None)
            preferred = draw_candidate or ("1-1", max((p for _sc, p in cleaned), default=0.0))
        rest = [(sc, p) for sc, p in cleaned if sc != preferred[0]]
        cleaned = [preferred] + rest
    elif prediction in {"主胜", "客胜"}:
        primary = [(sc, p) for sc, p in cleaned if _score_outcome(sc) == prediction]
        if len(primary) < 3:
            probs = d.get("all_probabilities") or {}
            ordered = sorted(
                ("主胜", "平局", "客胜"),
                key=lambda k: float(probs.get(k) or 0.0),
                reverse=True,
            )
            fallback_dirs = [k for k in ordered if k != prediction]
            pool: list[tuple[str, float]] = list(cleaned)
            for sc, p in _raw_model_scores(d):
                if sc not in {s for s, _ in pool}:
                    pool.append((sc, p))
            picked_scores = {sc for sc, _ in primary}
            for direction in fallback_dirs:
                if len(primary) >= 3:
                    break
                extras = sorted(
                    (
                        (sc, p) for sc, p in pool
                        if _score_outcome(sc) == direction and sc not in picked_scores
                    ),
                    key=lambda x: x[1],
                    reverse=True,
                )
                for sc, p in extras:
                    if len(primary) >= 3:
                        break
                    primary.append((sc, p))
                    picked_scores.add(sc)
        cleaned = primary

    return cleaned[:3]


def _model_scores(d: dict) -> list[tuple[str, float]]:
    """主比分口径 = 模型 Dixon-Coles 最可能比分（top_scores，带条件概率）。

    统一口径：与「数据变化解读」里的「最可能比分 x(p)、y(p)、z(p)」同源，
    避免网页 chip 与分析文本各说各话。仅做方向兜底对齐（不做盘口方向硬切/封顶），
    盘口方向重投影结果单独放到 `_market_lean_scores` 的「盘口倾向比分」行。
    """
    return _align_scores_to_prediction(d, _raw_model_scores(d))


def _market_lean_scores(d: dict) -> list[tuple[str, float]]:
    """盘口倾向比分：按预测方向 + 大小球盘口线重投影的比分（project_scores_for_side）。

    与 MEMORY/teams 滚动备注的 `比分:` 同源，反映盘口/资金方向的倾向，
    与主 chip 的模型最可能比分并列展示、各自标注，不再混为一谈。
    """
    try:
        projected = [(str(sc), float(p or 0.0)) for sc, p in project_scores_for_side(d)[:3] if sc]
    except Exception:
        projected = []
    return projected


def _scores_row(d: dict) -> str:
    chips = []
    for sc, p in _model_scores(d):
        chips.append(f'<span class="chip"><b>{html.escape(str(sc))}</b><i>{_fmt_pct(p)}</i></span>')
    if not chips:
        return ""
    return '<div class="scores-row">\n        ' + "\n        ".join(chips) + "\n      </div>"


def _market_lean_row(d: dict) -> str:
    """盘口倾向比分行：仅当与模型主比分不一致时展示，突出「模型 vs 盘口」分歧。"""
    lean = _market_lean_scores(d)
    if not lean:
        return ""
    model_scores = [sc for sc, _ in _model_scores(d)]
    lean_scores = [sc for sc, _ in lean]
    if lean_scores == model_scores:
        return ""
    body = " / ".join(html.escape(str(sc)) for sc in lean_scores[:3])
    return (
        '<div class="lean-row"><span class="lean-tag">盘口倾向比分</span>'
        f'<span class="lean-body">{body}</span>'
        '<span class="lean-note">按方向+大小球盘口重投影，供参考</span></div>'
    )


def _bars(d: dict) -> str:
    probs = d.get("all_probabilities") or {}
    h = (probs.get("主胜") or 0.0) * 100
    dr = (probs.get("平局") or 0.0) * 100
    a = (probs.get("客胜") or 0.0) * 100
    return (
        '<div class="bar">\n'
        f'        <span class="b-home" style="width:{h:.1f}%">{round(h)}%</span>\n'
        f'        <span class="b-draw" style="width:{dr:.1f}%">{round(dr)}%</span>\n'
        f'        <span class="b-away" style="width:{a:.1f}%">{round(a)}%</span>\n'
        "      </div>"
    )


def _drift_commentary(d: dict) -> str:
    tri = d.get("tri_axis_consistency") or {}
    md = tri.get("market_drift") or {}
    up = d.get("upset_potential") or {}
    fav_side = md.get("favorite_side")
    fav_name = d.get("home_team") if fav_side == "home_win" else (
        d.get("away_team") if fav_side == "away_win" else "热门方"
    )
    drift = md.get("drift")
    conf = md.get("drift_confidence")
    conf_cn = {"high": "共振（high）", "low": "孤证（low）", "n/a": "n/a"}.get(conf, conf or "n/a")
    parts = []
    if drift is not None:
        sign = "+" if float(drift) >= 0 else "−"
        trend = "微升" if abs(float(drift)) < 0.05 and float(drift) >= 0 else (
            "走低" if float(drift) < 0 else "走高"
        )
        parts.append(f"封盘热门（{fav_name}）赔率{trend} {sign}{abs(float(drift)):.3f}（{conf_cn}）")
    ld = (md.get("ou_line_drift") or {}).get("line_drift")
    if ld is not None and abs(float(ld)) > 1e-9:
        parts.append("总进球盘有漂移")
    else:
        parts.append("总进球盘未漂移")
    idx = up.get("index")
    lvl = up.get("level")
    if idx is not None and lvl in ("低", "中", "高"):
        parts.append(f"爆冷{lvl}({int(idx)})")
    return "；".join(parts) + "。"


def _tri_block(d: dict) -> str:
    tri = d.get("tri_axis_consistency") or {}
    agreement = tri.get("agreement")
    summary = tri.get("verdict_summary") or ""
    cls = "tri-mixed"
    tag = "部分一致"
    if agreement == "divergent":
        cls, tag = "tri-diverge", "三轴背离"
    elif agreement == "aligned":
        cls, tag = "tri-aligned", "三轴共振"
    # verdict_summary 已含「方向…大小球…操盘…⇒…」，拆成 tag + 正文
    body = summary
    if "⇒" in summary:
        left, right = summary.split("⇒", 1)
        body = f"{left.strip()} ⇒ <b>{right.strip()}</b>"
    return (
        f'<div class="tri-verdict {cls}">\n'
        f'        <span class="tag">{tag}</span>：{body}<br>\n'
        f'        <span style="color:var(--muted)">临场资金：{_drift_commentary(d)}</span>\n'
        "      </div>"
    )


def _upset_block(d: dict) -> str:
    up = d.get("upset_potential") or {}
    lvl = up.get("level")
    if lvl not in ("中", "高"):
        return ""
    idx = int(up.get("index") or 0)
    emoji = "🔴" if lvl == "高" else "🟡"
    cls = "upset-high" if lvl == "高" else "upset-mid"
    factors = up.get("factors") or []
    hsm = (up.get("handicap_strength_mismatch") or {}).get("warning_factors") or []
    detail = "；".join([str(x) for x in (factors[:2] + hsm[:1])]) or "综合风险偏高，留意冷门方向。"
    return (
        f'<div class="upset-row {cls}">\n'
        f'        <b>{emoji} 爆冷预警 {lvl}({idx})</b>：{html.escape(detail)}\n'
        "      </div>"
    )


def _stakes_block(d: dict) -> str:
    """出线情景 / 动机扭曲提示：只识别情景并提示对冲，不预测剧本方向。"""
    sc = d.get("stakes_scenario") or {}
    if not isinstance(sc, dict) or not sc.get("distortion"):
        return ""
    summary = html.escape(str(sc.get("summary") or "动机扭曲"))
    penalty = sc.get("confidence_penalty") or 0.0
    scale = sc.get("stake_scale")
    bits = []
    try:
        if float(penalty):
            bits.append(f"已降信心 {abs(float(penalty)):.2f}")
    except (TypeError, ValueError):
        pass
    try:
        if scale is not None:
            bits.append("已清仓" if float(scale) == 0.0 else f"仓位×{float(scale):g}")
    except (TypeError, ValueError):
        pass
    if sc.get("ou_neutral"):
        bits.append("大小球转中性")
    tail = ("；".join(bits) + "。") if bits else ""
    return (
        '<div class="upset-row upset-mid">\n'
        f'        <b>🎭 出线情景预警</b>：{summary}。<span style="color:var(--muted)">'
        f'仅对冲不确定性、不预测剧本方向；{tail}</span>\n'
        "      </div>"
    )


def _result_banner(d: dict, actual_score: str | None, score_fn=None) -> str:
    """已完赛场次：渲染真实赛果 + 方向/比分/大小球命中标记。

    score_fn：取「主比分候选列表」的回调，用于比分命中判定。默认 None 时用本模块的
    _model_scores（世界杯页）。联赛页通过共享 import 复用本函数，但其主 chip 用的是
    _sot_scores，两者对同一 d 返回的比分顺序不同；故联赛页须显式传入自己的 _sot_scores，
    保证命中判定与页面实际展示的比分口径完全一致（消除跨模块函数绑定导致的顺序错位）。
    """
    if not actual_score or not re.match(r"^\d+-\d+$", actual_score):
        return ""
    hg, ag = (int(x) for x in actual_score.split("-"))
    total = hg + ag
    actual_dir = "主胜" if hg > ag else ("客胜" if ag > hg else "平局")
    pred = d.get("prediction") or ""
    dir_hit = pred == actual_dir
    # 比分命中：真实比分在主比分 Top3 内（口径由 score_fn 决定，与所在页面主 chip 一致）
    top = [sc for sc, _ in (score_fn or _model_scores)(d)]
    score_hit = actual_score in top
    # 大小球命中：中性场（方案A/动机扭曲/证据不足）不下注、不计命中
    ou = d.get("over_under") or {}
    line = ou.get("line")
    ou_txt = ""
    if ou.get("ou_neutral") or ou.get("stakes_neutral"):
        ou_txt = '<span class="r-tag r-push">大小中性·不计</span>'
    elif line is not None:
        over_p, under_p = ou.get("over") or 0.0, ou.get("under") or 0.0
        pred_side = "大" if over_p > under_p else "小"
        try:
            lf = float(line)
            real_side = "大" if total > lf else ("小" if total < lf else "走")
        except (TypeError, ValueError):
            real_side = "走"
        if real_side == "走":
            ou_txt = f'<span class="r-tag r-push">大小走盘</span>'
        else:
            ou_hit = pred_side == real_side
            mk = "✓" if ou_hit else "✗"
            cls = "r-hit" if ou_hit else "r-miss"
            ou_txt = f'<span class="r-tag {cls}">判{pred_side}球{mk}</span>'
    dmk = "✓" if dir_hit else "✗"
    dcls = "r-hit" if dir_hit else "r-miss"
    smk = "✓" if score_hit else "✗"
    scls = "r-hit" if score_hit else "r-miss"
    return (
        '<div class="result-banner">\n'
        f'        <span class="r-score">终场 {hg}-{ag}</span>\n'
        f'        <span class="r-tag {dcls}">方向{dmk}</span>\n'
        f'        <span class="r-tag {scls}">比分{smk}</span>\n'
        f'        {ou_txt}\n'
        f'        <span class="r-total">{total}球</span>\n'
        "      </div>"
    )


def render_card(d: dict, time: str | None, actual_score: str | None = None) -> str:
    from domain.publication import delivery_prediction
    d = delivery_prediction(d)
    if d["prediction_blocked"]:
        return ('<div class="card"><div class="matchup">' +
                html.escape(str(d.get("home_team", ""))) + " vs " +
                html.escape(str(d.get("away_team", ""))) + '</div><div class="verdict">' +
                html.escape("预测阻断：" + d["blocked_reason"]) + "</div></div>")
    home = html.escape(d.get("home_team") or "")
    away = html.escape(d.get("away_team") or "")
    cls, vtext = _verdict_block(d)
    mt = d.get("match_time") or time or ""
    date = d.get("match_date") or ""
    date_short = date[5:] if len(date) >= 10 else date
    time_label = f"{date_short} {mt}".strip()

    parts = [
        f'    <!-- {home} vs {away} -->',
        '    <div class="card">',
        f'      <div class="matchup"><span class="team" style="color:var(--home)">{home}</span>'
        f'<span class="vs">VS</span><span class="team" style="color:var(--away)">{away}</span></div>',
        f'      <div class="time">{html.escape(time_label)}</div>',
    ]
    banner = _result_banner(d, actual_score)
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
    lineup = _lineup_block(d)
    if lineup:
        parts.append(f"      {lineup}")
    parts.append(f"      {_reference_prediction_block(d)}")
    stakes = _stakes_block(d)
    if stakes:
        parts.append(f"      {stakes}")
    upset = _upset_block(d)
    if upset:
        parts.append(f"      {upset}")
    parts.append(f"      {_tri_block(d)}")
    parts.append("    </div>")
    return "\n".join(p for p in parts if p.strip())


def render_html(date: str, cards: list[str]) -> str:
    """世界杯每日页：淘汰赛横幅 + FIFA 兜底口径说明，其余共享 build_page 页面外壳。"""
    dt = datetime.strptime(date, "%Y-%m-%d")
    weekday = WEEKDAY_CN[dt.weekday()]
    today = datetime.now().strftime("%Y-%m-%d")
    n = len(cards)
    cards_html = "\n\n".join(cards)
    is_knockout = date >= "2026-06-29"
    title_stage = "淘汰赛" if is_knockout else "小组赛"
    knockout_banner = ""
    if is_knockout:
        knockout_banner = """
  <div class="legend-banner knockout-banner">
    <b>世界杯淘汰赛晋级规则</b>：90 分钟常规时间分出胜负，胜者晋级 16 强；
    90 分钟打平 → 30 分钟加时（上下半场各 15 分钟）；加时仍平局 → 点球大战决胜；
    <span style="color:var(--away)">无客场进球规则</span>，单场定生死，输球直接出局。
    <br><b>阵容参考</b>：仅展示阵容页实际采集名单，并标明确认与时效状态；名单缺失或不完整时保留实际人数。
  </div>
"""
    return build_page(
        page_title=f"世界杯 {date} 预测",
        h1_html=f"世界杯{title_stage} · 预测比分",
        sub_html=f"{date}（{weekday}）· 共 {n} 场 · 数据源：澳客实时盘口 + DomainPredictor 正式预测链",
        meta_note_html=(
            "主比分为模型最可能比分（Dixon-Coles 条件概率），胜平负为综合概率；「盘口倾向比分」为按方向+大小球盘口重投影的参考口径，二者不一致时并列展示。\n"
            "    本场次队力多走 FIFA 排名兜底（fallback），结论以市场盘口与模型综合为准，仅供研究参考、非投注建议。"
        ),
        extra_banner_html=knockout_banner,
        cards_html=cards_html,
        footer_html=(
            f"更新时间 {today}（已按最新临场盘口刷新）· europe_leagues 正式预测链 · "
            "三轴综合研判 + 临场资金质检层（仅诊断、不改方向）· 仅供研究参考，非投注建议"
        ),
    )


from presentation.prediction_html import build_page


def parse_matches(args) -> list[dict]:
    matches: list[dict] = []
    if args.matches_file:
        data = json.loads(Path(args.matches_file).read_text(encoding="utf-8"))
        for item in data:
            matches.append(
                {
                    "home": item["home"],
                    "away": item["away"],
                    "time": item.get("time"),
                    "match_id": item.get("match_id") or item.get("MatchID") or "",
                }
            )
    for spec in args.match or []:
        parts = [p.strip() for p in spec.split(",")]
        if len(parts) < 2:
            raise SystemExit(f"--match 格式应为 主队,客队[,时间[,MatchID]]，收到：{spec}")
        matches.append(
            {
                "home": parts[0],
                "away": parts[1],
                "time": parts[2] if len(parts) > 2 else None,
                "match_id": parts[3] if len(parts) > 3 else "",
            }
        )
    if not matches:
        raise SystemExit("未提供比赛清单：请用 --match 或 --matches-file")
    return matches


def main() -> int:
    ap = argparse.ArgumentParser(description="世界杯每日预测网页生成器")
    ap.add_argument("--date", required=True, help="比赛日期 YYYY-MM-DD")
    ap.add_argument(
        "--match",
        action="append",
        help="比赛 主队,客队[,时间]，可重复",
    )
    ap.add_argument("--matches-file", help="比赛清单 JSON 文件")
    ap.add_argument("--output", help="输出 HTML 路径（默认 predictions/<date>_predictions.html）")
    args = ap.parse_args()

    matches = parse_matches(args)
    output = Path(args.output) if args.output else PRED_DIR / f"{args.date}_predictions.html"
    output.parent.mkdir(parents=True, exist_ok=True)

    actual_results = load_actual_results(args.date)
    cards = []
    for m in matches:
        print(f"[预测] {m['home']} vs {m['away']} ...", file=sys.stderr)
        d = run_prediction(m["home"], m["away"], args.date, m.get("time"), m.get("match_id"))
        actual = actual_results.get((m["home"], m["away"]))
        cards.append(render_card(d, m.get("time"), actual))

    output.write_text(render_html(args.date, cards), encoding="utf-8")
    print(f"[完成] 已生成 {output}（{len(cards)} 场）", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
