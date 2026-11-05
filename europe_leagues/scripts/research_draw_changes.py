"""Reproduce per-league prematch draw changes with independent dated information."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import NormalDist
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from domain.draw_research import (ARM_FEATURES, STATIC, MOVEMENT, GOALS, XG, apply_offset,
                                  fit_offset, historical_features, history_from_fixtures,
                                  market_features)
from fetch_understat_team_xg import fetch_understat_league
from sync_other_leagues_players_from_understat import LEAGUES as MAPPINGS
from validate_league_draw_models import (LEAGUES, CN, load, digest, extract_shadow,
                                         poisson_vector, scores)


ARMS = (*ARM_FEATURES, "independent_goals", "independent_xg")


def read_fixtures(path, canonical):
    """Read only the six-column fact rows; don't use the inference cache."""
    fixtures = {}
    for line in path.read_text().splitlines():
        if not line.startswith("| 20"):
            continue
        cells = [v.strip() for v in line.strip().strip("|").split("|")]
        if len(cells) < 6:
            continue
        day, _, home, score, away = cells[:5]
        if "进行中" in cells[5]:
            continue
        try:
            datetime.strptime(day, "%Y-%m-%d")
            hg, ag = map(int, score.split("-"))
        except ValueError:
            continue
        key = (day, canonical(home), canonical(away))
        r = {"date": day, "home": key[1], "away": key[2], "hg": hg, "ag": ag}
        if key in fixtures and fixtures[key] != r:
            raise ValueError(f"conflicting SoT fixture {key}")
        fixtures[key] = r
    return list(fixtures.values())


def get_xg(league, source, output, fixture_rows, cutoff, fetch):
    path = output/"sources"/f"understat_{league}_2026.json"
    if fetch:
        try:
            raw = fetch_understat_league(MAPPINGS[league]["understat"])
            path.write_text(json.dumps({"retrieved_at": datetime.now(timezone.utc).isoformat(),
                                        "url": f"https://understat.com/getLeagueData/{MAPPINGS[league]['understat']}/2026",
                                        "payload": raw}, ensure_ascii=False))
        except Exception as exc:
            return [], {"status": "fetch_failed", "error": str(exc)}
    if not path.exists():
        return [], {"status": "not_fetched"}
    raw = load(path)["payload"]
    mapping = MAPPINGS[league]["team_map"]
    aliases = load(source/"inputs/audited_inputs.json.gz")["aliases"].get(league, {})
    canon = lambda name: aliases.get(name, name)
    indexed = {(r["date"], r["home"], r["away"]): r for r in fixture_rows}
    accepted, excluded, conflicts = [], Counter(), []
    used = set()
    for r in raw.get("dates") or []:
        if not r.get("isResult"):
            continue
        try:
            dt = datetime.fromisoformat(r["datetime"]).replace(tzinfo=timezone.utc)
            day = dt.astimezone(timezone(timedelta(hours=8))).date().isoformat()
            if day >= cutoff:
                excluded["same_day_or_future"] += 1
                continue
            home, away = canon(mapping[r["h"]["title"]]), canon(mapping[r["a"]["title"]])
            # Understat kickoffs are UTC; require independent Beijing SoT identity and score.
            key = (day, home, away)
            sot = indexed.get(key)
            if sot is None:
                excluded["no_exact_sot_identity"] += 1
                conflicts.append({"understat_id": r["id"], "beijing_date": day,
                                  "home": home, "away": away, "goals": r["goals"]})
                continue
            hg, ag = int(r["goals"]["h"]), int(r["goals"]["a"])
            if (hg, ag) != (sot["hg"], sot["ag"]):
                excluded["score_conflict"] += 1
                continue
            xh, xa = float(r["xG"]["h"]), float(r["xG"]["a"])
            if min(xh, xa) < 0 or not all(math.isfinite(v) for v in (xh, xa)):
                excluded["invalid_xg"] += 1
                continue
            if key in used:
                excluded["duplicate"] += 1
                continue
            used.add(key)
            accepted.append({**sot, "xh": xh, "xa": xa})
        except (KeyError, TypeError, ValueError):
            excluded["invalid_or_unmapped"] += 1
    return accepted, {"status": "fetched_and_crosschecked", "accepted_n": len(accepted),
                       "excluded": dict(excluded), "source_sha256": digest(path),
                       "identity_conflicts": conflicts,
                       "provenance": "retrospective_dated_source_not_certified_prematch"}


def build_rows(source, output, cutoff, fetch):
    extracted, exclusions = extract_shadow(source)
    jobs = {j["record"]["match_id"]: j for j in load(source/"inputs/audited_inputs.json.gz")["jobs"]}
    aliases = load(source/"inputs/audited_inputs.json.gz")["aliases"]
    rows, coverage, paths = [], {}, []
    for league in LEAGUES:
        canonical = lambda name: aliases.get(league, {}).get(name, name)
        sot = ROOT/league/"teams_2026-27.md"
        paths.append(sot)
        fixtures = read_fixtures(sot, canonical)
        old_path = ROOT/league/"season_fixtures_understat.json"
        old = []
        if old_path.exists():
            paths.append(old_path)
            for f in load(old_path)["fixtures"]:
                old.append({"date": f["date"], "home": canonical(f["home"]), "away": canonical(f["away"]),
                            "hg": f["home_goals"], "ag": f["away_goals"]})
        goal_history = history_from_fixtures(old + fixtures)
        fresh, xg_audit = get_xg(league, source, output, fixtures, cutoff, fetch)
        # Previous-season xG remains independent dated history, never season-mean context.
        old_xg_path = ROOT/league/"team_xg_understat.json"
        paths.append(old_xg_path)
        xg_history = defaultdict(list)
        for team, info in load(old_xg_path).get("teams", {}).items():
            for r in info.get("matches") or []:
                if r["date"] < "2026-07-01":
                    xg_history[canonical(team)].append({"date": r["date"], "gf": r["scored"],
                        "ga": r["missed"], "xf": r["xg_for"], "xa": r["xga"]})
        for team, history in history_from_fixtures(fresh).items():
            xg_history[team].extend(history)
        count = Counter()
        for r in extracted:
            if r["league"] != league or r["date"] >= cutoff or not r["prematch_capture"]:
                continue
            # Preserve observed prematch capture identity, but do not certify requested metadata.
            r = dict(r)
            r["home"], r["away"] = canonical(r["home"]), canonical(r["away"])
            market, feature, audit = market_features(jobs[r["id"]]["after"])
            r["market"] = market
            hist, history_audit, rates = historical_features(goal_history, xg_history,
                                                            r["home"], r["away"], r["date"])
            r.update(features={**feature, **hist}, movement_audit=audit,
                     history_audit=history_audit, rates=rates)
            for name in ("goal", "xg"):
                if rates[name]:
                    count[f"{name}_available"] += 1
                # "Recent" xG explicitly requires BOTH teams' observations in this season.
                available = history_audit[name]
                if all(available[s] and available[s]["last_date"] >= "2026-07-01"
                       for s in ("home", "away")):
                    count[f"{name}_current_season"] += 1
            r["captured_at"] = jobs[r["id"]]["record"]["captured_at"]
            rows.append(r)
        coverage[league] = {"sot_fixtures": len(fixtures), "previous_fixtures": len(old),
                            "xg_fetch": xg_audit, "features": dict(count)}
    return rows, coverage, exclusions, paths


def walk(rows):
    predictions, folds = [], []
    for day in sorted({r["date"] for r in rows}):
        train = [r for r in rows if r["date"] < day]
        draws = sum(r["y"] == 1 for r in train)
        if len(train) < 30 or min(draws, len(train)-draws) < 5:
            continue
        fits = {a: fit_offset(train, keys) for a, keys in ARM_FEATURES.items()}
        folds.append({"date": day, "training_cutoff_exclusive": day, "fits": fits})
        for row in (r for r in rows if r["date"] == day):
            r = dict(row)
            for a, fit in fits.items():
                assert fit["training_max_date"] < day
                r[a] = apply_offset(r, fit)
            for arm, key in (("independent_goals", "goal"), ("independent_xg", "xg")):
                # A missing source is a genuine unavailable challenger, not a market fallback.
                r[arm] = poisson_vector(*r["rates"][key]) if r["rates"][key] else None
            predictions.append(r)
    return predictions, folds


def pair(rows, arm, baseline):
    rows = [r for r in rows if r.get(arm) is not None and r.get(baseline) is not None]
    if not rows:
        return {"n": 0, "passed": False}
    a, b = scores(rows, arm), scores(rows, baseline)
    daily = defaultdict(list)
    for r in rows:
        daily[r["date"]].append(math.log(max(r[baseline][r["y"]], 1e-12)) -
                                math.log(max(r[arm][r["y"]], 1e-12)))
    n, g = len(rows), len(daily)
    delta = sum(map(sum, daily.values()))/n
    se = math.sqrt(g/(g-1)*sum((sum(v)-len(v)*delta)**2 for v in daily.values()))/n if g > 1 else None
    # Account for all 5 leagues x 7 candidates x 3 promotion-reference comparisons.
    upper = delta + NormalDist().inv_cdf(1-.05/105)*se if se is not None else None
    return {"n": n, "dates": g, "baseline": baseline, "hits_delta": a["hits"]-b["hits"],
            "nll_delta": delta, "brier_delta": a["brier"]-b["brier"],
            "draw_brier_delta": a["draw_brier"]-b["draw_brier"],
            "nll_95_interval": [delta-1.96*se, delta+1.96*se] if se is not None else None,
            "bonferroni_upper": upper,
            "passed": bool(n >= 30 and g >= 5 and upper is not None and upper < 0
                           and a["brier"] < b["brier"] and a["hits"] >= b["hits"])}


def conditions(r):
    f = r["features"]
    return {
        "low_balanced": bool(f["low_balanced"]),
        "draw_supported": f["draw_probability_change"] >= .01,
        "line_drop": f["total_line_drop"] is not None and f["total_line_drop"] >= .25,
        "handicap_retreat": f["handicap_retreat"] is not None and f["handicap_retreat"] >= .25,
        "low_balanced_draw_supported": bool(f["low_balanced"]) and f["draw_probability_change"] >= .01,
        "low_balanced_line_drop": bool(f["low_balanced"]) and f["total_line_drop"] is not None
                                  and f["total_line_drop"] >= .25,
        "goals_low_balanced": f.get("goal_total") is not None and f["goal_total"] <= 2.5
                             and f["goal_gap"] <= .35,
        "xg_low_balanced": f.get("xg_total") is not None and f["xg_total"] <= 2.5
                          and f["xg_gap"] <= .35,
    }


def descriptive(rows):
    comparisons = {}
    for k in STATIC + MOVEMENT + GOALS + XG:
        group = [[r["features"][k] for r in rows if r["features"].get(k) is not None
                  and (r["y"] == 1) == draw] for draw in (True, False)]
        comparisons[k] = {"draw_n": len(group[0]), "non_draw_n": len(group[1]),
                          "draw_mean": sum(group[0])/len(group[0]) if group[0] else None,
                          "non_draw_mean": sum(group[1])/len(group[1]) if group[1] else None}
    cells = {}
    for name in conditions(rows[0]) if rows else []:
        rs = [r for r in rows if conditions(r)[name]]
        n, d = len(rs), sum(r["y"] == 1 for r in rs)
        if not n:
            cells[name] = {"n": 0}
            continue
        z = 1.96
        center = (d/n+z*z/(2*n))/(1+z*z/n)
        half = z*math.sqrt(d/n*(1-d/n)/n+z*z/(4*n*n))/(1+z*z/n)
        cells[name] = {"n": n, "draws": d, "draw_rate": d/n, "wilson_95": [center-half, center+half],
                       "market_draw_mean": sum(r["market"][1] for r in rs)/n,
                       "examples": [{"id": r["id"], "date": r["date"], "home": r["home"],
                                     "away": r["away"], "score": f'{r["hg"]}-{r["ag"]}',
                                     "features": r["features"]} for r in rs]}
    return {"comparisons": comparisons, "conditions": cells}


def render_report(result, predictions, source):
    arms = ("market", "model_only", "final", *ARMS)
    pooled = {a: scores([r for r in predictions if r.get(a) is not None], a) for a in arms}
    base, candidate = pooled["final"], pooled["static"]
    eligible_n = sum(s["eligible_n"] for s in result["leagues"].values())
    xg_n = sum(c["xg_fetch"].get("accepted_n", 0) for c in result["coverage"].values())
    xg_excluded = sum(sum(c["xg_fetch"].get("excluded", {}).values()) for c in result["coverage"].values())
    names = {"market": "市场", "model_only": "原模型", "final": "原最终",
             "static": "盘口条件", "movement": "条件＋变盘", "goals": "条件＋真实比分",
             "xg": "条件＋真实xG", "joint": "条件＋变盘＋比分＋xG",
             "independent_goals": "独立比分Poisson", "independent_xg": "独立xG Poisson"}
    lines = ["# 联赛独立平局变化研究与观察改进", "",
        f"截止日：{result['protocol']['cutoff_exclusive']}（排他）。"
        "本轮研究以最新留存代码复算作对照；新增加的观察输出不调概率。",
        "历史快照已用于先前研究，本报告为探索证据，不能称为独立实战验收。", "",
        "## 概率与风险先行", "",
        f"同场日期外样本{base['n']}场、实际平局{base['actual_draws']}场；"
        "各联赛独立训练，合计仅用于描述。",
        "实际频率与均值均不是任何一场比赛的预测概率。", "",
        "| 来源 | 主胜 | 平局 | 客胜 |", "|---|---:|---:|---:|"]
    actual = Counter(r["y"] for r in predictions)
    lines.append("| 实际频率 | " + " | ".join(f"{actual[i]/len(predictions):.2%}" for i in range(3)) + " |")
    for arm in ("market", "model_only", "final", "static"):
        lines.append(f"| {names[arm]} | " + " | ".join(
            f"{sum(r[arm][i] for r in predictions)/len(predictions):.2%}" for i in range(3)) + " |")
    lines += ["",
        f"原最终平均平局概率{base['mean_draw']:.2%}，实平频率{base['actual_draws']/base['n']:.2%}，"
        f"首选命中{base['draw_hits']}/{base['actual_draws']}场平局。"
        "这支持条件识别与排序存在缺口，不能据此统一增加平局权重。",
        f"新增盘口条件候选首选{candidate['hits']}/{candidate['n']}（{candidate['accuracy']:.2%}），"
        f"原最终{base['hits']}/{base['n']}（{base['accuracy']:.2%}）；"
        f"候选平局命中{candidate['draw_hits']}/{candidate['actual_draws']}、"
        f"预测平局{candidate['draw_picks']}场。净命中变化{candidate['hits']-base['hits']:+d}场"
        "仅是历史探索，召回仍低，且未通过联合验收。", "",
        "## 联赛发现", "",
        "| 联赛 | 日期外实平/n | 低总球＋主客均衡：实平/n | 模型/盘口/综合结论 |",
        "|---|---:|---:|---|"]
    conclusions = {
        "premier_league": "平局组主客概率差较小；平局概率变动均值与非平局几乎相同，变盘没有独立增益。",
        "la_liga": "低总球＋均衡最突出；攻防差缩小有探索信号；加入变盘与xG均未稳定优于静态条件。",
        "serie_a": "平局组欧赔主客更接近、xG预期进球差更小；低总球条件不能照搬西甲。",
        "bundesliga": "平局组主客赔率并不更均衡；6场验证平局中3场2:2，应区分高总球对攻平局。",
        "ligue_1": "平局组总球盘口较低，近期真实比分节奏下降；变盘加入后概率误差更大。"}
    for l, s in result["leagues"].items():
        cell = s["descriptive_date_out"]["conditions"]["low_balanced"]
        m = s["metrics"]["final"]
        lines.append(f"| {CN[l]} | {m['actual_draws']}/{m['n']} | "
                     f"{cell.get('draws', 0)}/{cell['n']} | {conclusions[l]} |")
    lines += ["", "低总球≤2.5、均衡为归一市场主客概率差≤15个百分点。"
              "西甲9/14的Wilson 95%区间为"
              f"{result['leagues']['la_liga']['descriptive_date_out']['conditions']['low_balanced']['wilson_95'][0]:.1%}—"
              f"{result['leagues']['la_liga']['descriptive_date_out']['conditions']['low_balanced']['wilson_95'][1]:.1%}；"
              "该格子是条件观察，不能称作64.29%的未来命中率。",
              "不存在稳定的五联赛通用“降平赔＋退盘＋降大小球”模式；有些平局发生在升总球盘口中。", "",
              "## 赛前变化：平局组与非平局组", "",
              f"全{eligible_n}场赛前采集影子样本，比较是描述性相关，不是因果或未来规则。"
              "近期为最近5场，变化比较此前5场；不足3场或更早窗口不足3场记缺失。"
              "跨赛季历史保留，缺失指示器与每场窗口日期见逐场数据。", "",
              "| 联赛 | 主客概率差 平/非平 | 总球盘口 平/非平 | 平局概率变化 平/非平 | "
              "真实比分攻防差收敛 平/非平 | xG预期主客进球差 平/非平 |",
              "|---|---:|---:|---:|---:|---:|"]
    for l, s in result["leagues"].items():
        comparisons = s["descriptive_all"]["comparisons"]
        values = []
        for k in ("market_gap", "total_line", "draw_probability_change", "goal_balance_change", "xg_gap"):
            v = comparisons[k]
            fmt = ".2%" if k in ("market_gap", "draw_probability_change") else ".3f"
            values.append("/".join(format(v[t], fmt) if v[t] is not None else "缺失"
                                   for t in ("draw_mean", "non_draw_mean")))
        lines.append(f"| {CN[l]} | " + " | ".join(values) + " |")
    lines += ["", "## 全候选日期外结果", "",
              "| 联赛 | 方案 | n | 首选命中 | 平局命中/实平 | 平局首选数 | NLL | Brier |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    for l, s in result["leagues"].items():
        for arm, m in s["metrics"].items():
            if m["n"]:
                lines.append(f"| {CN[l]} | {names[arm]} | {m['n']} | {m['hits']} | "
                             f"{m['draw_hits']}/{m['actual_draws']} | {m['draw_picks']} | "
                             f"{m['nll']:.4f} | {m['brier']:.4f} |")
    lines += ["", "## 独立信息的增量检验", "",
              "比较基准为同样的静态盘口条件模型。Δ为候选减基准，负NLL较好。"
              "所有预设候选均报告，没有按表现筛掉失败方案。",
              "", "| 联赛 | 加变盘命中Δ / NLLΔ | 加真实比分命中Δ / NLLΔ | 加真实xG命中Δ / NLLΔ |",
              "|---|---:|---:|---:|"]
    for l, s in result["leagues"].items():
        values = [f"{s['paired'][a]['static']['hits_delta']:+d} / "
                  f"{s['paired'][a]['static']['nll_delta']:+.4f}" for a in ("movement", "goals", "xg")]
        lines.append(f"| {CN[l]} | " + " | ".join(values) + " |")
    lines += ["", "真实xG与真实赛果相对于盘口是不同观测来源，但两者可能高度相关。"
              "增加观测来源不等于模型获得了增量预测价值。"
              "现有RF/LR仍为手写评分，融合xG仍为λ代理；本轮真实xG候选绕开代理组件，"
              "但没有证明稳定优于赔率条件。独立Poisson按历史攻防均值构建，未使用本场赔率；"
              "缺失时不回退盘口、不冒充独立模型。",
              "Poisson在总球均值约2.5且双方接近时，平局概率约27%，仍低于主客各约36%；"
              "因此“攻防均衡”不自动让平局成为首选。该数学现象不能直接据此硬提平。",
              "", "## 数据补齐与边界", "",
              "| 联赛 | 当前事实源完赛 | 新取xG精确核对通过 | 隔离数 |",
              "|---|---:|---:|---:|"]
    for l, c in result["coverage"].items():
        x = c["xg_fetch"]
        lines.append(f"| {CN[l]} | {c['sot_fixtures']} | {x.get('accepted_n', 0)} | "
                     f"{sum(x.get('excluded', {}).values())} |")
    lines += ["",
        f"新取{xg_n}场xG，{xg_excluded}场无精确事实源身份匹配被隔离。"
        "本次意甲5场涉及北京时间跨零点，"
        "法甲存在日期冲突和事实源缺项，西甲1场无对应事实源。详细身份见metrics.json的identity_conflicts。"
        "本轮不猜测日期、不自动改比分或事实源。",
        "本地生产xG仍为2025赛季文件；新赛季抓取数据保留在本研究sources目录，未自动覆盖生产。",
        "研究窗口严格排除同日和未来赛果/xG。新取历史xG没有当时采集版本指纹，"
        "只具备事件时间隔离，不能证明当时可获得性或排除源方后续修订。",
        "历史快照的采集时间与请求身份不等于独立核验过的赛前证据；"
        "模型/最终复算继承前轮审查所发现的历史上下文与学习证据缺口。"
        "市场条件候选不读取这些重建模型输入，但依然不是新实战证据。",
        "", "## 验收与实际改进", "",
        "训练至少30场、5场平局与5场非平局；按整日expanding walk-forward，"
        "标准化仅用此前训练数据；固定L2=0.1、50%收缩，不搜索阈值或最优权重。"
        "5联赛×7候选×3对照共105次比较作Bonferroni探索筛查，"
        "NLL按赛日聚类，Brier须改善且首选命中不下降；联合要求胜过原最终与市场，"
        "增量声称还须胜过静态条件。没有候选通过。",
        "验证最后20%赛日仅描述后期稳定性，不充当全新留出集。",
        "",
        "已在正式预测输出、冻结版本及压缩归档中增加draw_condition_observation。"
        "CLI报告、联赛网页与两类飞书卡片通过actuarial_display共用防平观察、应对策略与重要提示。"
        "该字段只观察真实盘口变化，不读取历史赛果、不调概率、不强制改首选或追加投注集合。",
        "同公司水位变化仅在同线且已声明decimal格式时比较；换线或不可比水位记缺失。",
        "生产核心代码指纹随输出接线变化，旧latest_code_accuracy快照需重新认证后才能作为当前代码看板依据，"
        "不能手工更新其指纹以延续旧认证。",
        "",
        "后续优化优先积累西甲低总球均衡、意甲主客实力收敛、法甲近期节奏下降、"
        "德甲对攻高比分平局的真实赛前冻结观测。每联赛独立验收；"
        "本轮不把探索条件变成未经验证的强制调权。",
        "", "## 复现与证据", "",
        f"输入：{source}/inputs/audited_inputs.json.gz与latest_<league>.json.gz；"
        "当前teams_2026-27.md、上赛季比分与逐场xG；Understat来源URL、采集时间与原始响应见sources。",
        "metrics.json包含全部条件格子（含非平局反例）、样本量、区间、日期折参数、"
        f"后期指标与输入/代码SHA256；features.csv为{eligible_n}场特征，"
        f"predictions.jsonl为{len(predictions)}场逐场预测。",
        "verification.json包含同日/未来标签及攻防数据扰动、跨渠道展示、只读性与换线水位隔离检查。",
        "", "```bash",
        "../.venv/bin/python3 -B scripts/research_draw_changes.py "
        "--source ../latest_code_accuracy_2026-10-28 --output ../draw_change_research_2026-10-28",
        "../.venv/bin/python3 -B scripts/verify_draw_research.py "
        "--source ../latest_code_accuracy_2026-10-28 --output ../draw_change_research_2026-10-28",
        "```", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cutoff", default="2026-10-28")
    parser.add_argument("--fetch-xg", action="store_true")
    args = parser.parse_args()
    input_paths = [args.source/"inputs/audited_inputs.json.gz",
                   *(args.source/f"latest_{l}.json.gz" for l in LEAGUES)]
    for league in LEAGUES:
        input_paths.extend(ROOT/league/name for name in
                           ("teams_2026-27.md", "season_fixtures_understat.json",
                            "team_xg_understat.json") if (ROOT/league/name).exists())
    before = {str(p): digest(p) for p in input_paths}
    args.output.mkdir(exist_ok=True)
    (args.output/"sources").mkdir(exist_ok=True)
    protocol = {"cutoff_exclusive": args.cutoff, "candidates": ARM_FEATURES,
                "independent_candidates": ["independent_goals", "independent_xg"],
                "min_training": 30, "min_draws": 5, "ridge": .1, "shrinkage": .5,
                "same_day_excluded": True, "source_role": "historical_exploration",
                "promotion": False, "multiple_comparisons": 105,
                "tail_period": "last_20_percent_of_validation_dates_not_fresh_holdout"}
    (args.output/"protocol.json").write_text(json.dumps(protocol, ensure_ascii=False, indent=2))
    rows, coverage, exclusions, paths = build_rows(args.source, args.output, args.cutoff, args.fetch_xg)
    result = {"protocol": protocol, "coverage": coverage, "exclusions": exclusions,
              "production_promotion": False, "leagues": {}}
    all_predictions = []
    for league in LEAGUES:
        eligible = [r for r in rows if r["league"] == league]
        predicted, folds = walk(eligible)
        days = sorted({r["date"] for r in predicted})
        tail = set(days[math.floor(len(days)*.8):])
        arms = ("market", "model_only", "final", *ARMS)
        result["leagues"][league] = {
            "eligible_n": len(eligible), "eligible_draws": sum(r["y"] == 1 for r in eligible),
            "descriptive_all": descriptive(eligible), "descriptive_date_out": descriptive(predicted),
            "metrics": {a: scores([r for r in predicted if r.get(a) is not None], a) for a in arms},
            "paired": {a: {b: pair(predicted, a, b) for b in ("market", "final", "static")} for a in ARMS},
            "tail": {a: scores([r for r in predicted if r["date"] in tail and r.get(a) is not None], a) for a in arms},
            "folds": folds}
        print(league, "eligible", len(eligible), "validation", len(predicted),
              {a: result["leagues"][league]["metrics"][a].get("hits") for a in arms}, flush=True)
        all_predictions.extend(predicted)
    after = {str(p): digest(p) for p in input_paths}
    if before != after:
        raise RuntimeError("research inputs changed during execution")
    result["input_sha256"] = before
    result["input_hashes_unchanged"] = True
    result["code_sha256"] = {str(p): digest(p) for p in (
        Path(__file__), ROOT/"domain/draw_research.py", ROOT/"scripts/validate_league_draw_models.py")}
    (args.output/"metrics.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    (args.output/"report.md").write_text(render_report(result, all_predictions, args.source))
    with open(args.output/"predictions.jsonl", "w") as f:
        for r in all_predictions:
            f.write(json.dumps(r, ensure_ascii=False)+"\n")
    fields = ["id", "league", "date", "home", "away", "y", "captured_at", *STATIC, *MOVEMENT, *GOALS, *XG]
    with open(args.output/"features.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: (r[k] if k in r else r["features"].get(k)) for k in fields})
    print("report inputs written", args.output, flush=True)


if __name__ == "__main__":
    main()
