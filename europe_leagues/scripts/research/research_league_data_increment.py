"""交锋内容、攻防趋势、市场共识与可靠性新增数据消融；五联赛前日独立训练。"""
import argparse
import copy
import json
import math
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import expit
from scripts.research import research_weak_movement_state as state
from scripts.research import research_weak_league_routes as routes
from scripts.research import research_league_increment_stack as stack

WORK = ROOT.parent
GROUPS = {
    "h2h": {
        "direction": ["h2h_xgd", "h2h_score_excess", "h2h_vs_recent", "h2h_support"],
        "draw": ["h2h_draw_residual", "h2h_low_score_residual", "h2h_balance", "h2h_support"]},
    "trend": {
        "direction": ["attack_trend_edge", "defense_trend_edge", "finishing_edge", "trend_reliability"],
        "draw": ["trend_total_change", "trend_balance_change", "low_score_rate", "trend_reliability"]},
    "consensus": {
        "direction": ["company_edge_move", "company_move_agreement", "company_move_dispersion",
                      "market_state_disagreement"],
        "draw": ["company_draw_move", "company_draw_dispersion", "totals_move", "low_score_rate"]},
    "uncertainty": {
        "direction": ["state_vs_market", "result_content_gap", "window_support_gap", "rest_edge"],
        "draw": ["state_draw_logit_residual", "recent_variance", "window_support", "low_score_rate"]},
}
GROUPS["joint"] = {
    "direction": ["h2h_xgd", "attack_trend_edge", "defense_trend_edge", "company_edge_move",
                  "market_state_disagreement", "result_content_gap", "window_support"],
    "draw": ["h2h_draw_residual", "trend_total_change", "company_draw_move",
             "state_draw_logit_residual", "recent_variance", "window_support"]}
GROUPS["joint_direction"] = {"direction": GROUPS["joint"]["direction"], "draw": []}
SPECS = {f"{family}_r{ridge}": {"family": family, "ridge": float(ridge)}
         for family in GROUPS for ridge in (1, 4)}
POLICY = {
    "schema": "league_new_data_increment_research_v1",
    "baseline": "fixed_prior_league_stack_142_of_257",
    "groups": GROUPS, "specs": SPECS,
    "target_gate": "admitted_before_kickoff_and_market_max_probability_lte0.65",
    "new_training": "same_league_strictly_earlier_Beijing_day_admitted_rows",
    "h2h": "up_to6_same_pair_prior_matches_recency_half_life365days_support_n/(n+4)",
    "missing_h2h": "zero_centered_residual_plus_explicit_zero_support_not_equal_strength_claim",
    "trend_missing": "zero_centered_change_plus_zero_reliability",
    "company_consensus": "same_company_initial_final_pairs_not_mixed_companies",
    "fit": "offset_binary_draw_and_conditional_home_heads_L2_all_coefficients",
    "shrink": "n/(n+40)", "caps": {"direction": .4, "draw": .25},
    "minimum_prior_admitted": 20, "minimum_non_draw": 12,
    "original_draw_guard": "protect_two_Top1_draws_of_original140_base_only",
    "current_stack_draws": "new_draw_head_can_correct_existing_stack_false_draws",
    "selector": "same_league_prior_actual_OOF_min20_changed5_quality_and_two_date_halves",
    "candidate_mapping_previously_observed": True,
    "training_dates_strict": True, "untouched_holdout": False,
    "historical_research": True, "production_activation": False,
    "postmatch_facts_not_backdated": True,
}
POLICY = json.loads(json.dumps(POLICY))


def average(values):
    return math.fsum(values)/len(values) if values else 0.


def values(row, facts):
    s, m = row["state"], row["market"]
    home, away = s["home"], s["away"]
    tid, aid = home["team_id"], away["team_id"]
    day = row["date"]
    prior = [f for f in facts if f["league"] == row["league"] and f["_day"] < day
             and {f["teams"]["home"]["team_id"], f["teams"]["away"]["team_id"]} == {tid, aid}]
    prior = sorted(prior, key=lambda f: f["kickoff"], reverse=True)[:6]
    h2h = []
    for f in prior:
        own = "home" if f["teams"]["home"]["team_id"] == tid else "away"
        other = "away" if own == "home" else "home"
        days = (state.parse_time(day+"T00:00:00").date()-
                state.parse_time(f["kickoff"]).astimezone(ZoneInfo("Asia/Shanghai")).date()).days
        h2h.append((f, own, other, 2**(-days/365)))
    n = len(h2h)
    support = n/(n+4)
    def hw(function):
        return math.fsum(function(f, own, other)*weight for f, own, other, weight in h2h)/math.fsum(
            w for _, _, _, w in h2h) if n else 0.
    hg = hw(lambda f, o, a: f["score"][o]-f["score"][a])
    hx = hw(lambda f, o, a: f["xg"][o]-f["xg"][a])
    hd = hw(lambda f, o, a: int(f["score"][o] == f["score"][a]))
    hl = hw(lambda f, o, a: int(f["score"][o]+f["score"][a] <= 2))
    base = row["base"]
    recent_edge = home["opponent_adjusted_xgd"]-away["opponent_adjusted_xgd"]
    pairs = m["paired_euro"]
    edge_moves = [math.log(c["final"][0]/c["final"][2])-
                  math.log(c["initial"][0]/c["initial"][2]) for c in pairs]
    draw_moves = [state.logit(c["final"][1])-state.logit(c["initial"][1]) for c in pairs]
    dm = average(edge_moves)
    recent = home["recent"]+away["recent"]
    totals = [g["xf"]+g["xa"] for g in recent]
    supporth, supporta = home["recent_n"]/(home["recent_n"]+5), away["recent_n"]/(away["recent_n"]+5)
    def change(t, key):
        previous = row["previous_games"][t["team_id"]]
        if len(previous) < 3 or len(t["recent"]) < 3:
            return 0.
        return (average([g[key] for g in t["recent"]])-average([g[key] for g in previous]))*len(
            previous)/(len(previous)+5)
    xa, xb = change(home, "xf"), change(away, "xf")
    da, db = change(home, "xa"), change(away, "xa")
    contentgap = ((home["gf"]-home["ga"]-home["xgd"])*supporth-
                  (away["gf"]-away["ga"]-away["xgd"])*supporta)
    stateedge = math.log(s["pricing"]["probability"][0]/s["pricing"]["probability"][2])
    marketedge = math.log(m["final"][0]/m["final"][2])
    row["values"] = row["values"] | {
        "h2h_xgd": hx*support,
        "h2h_score_excess": (hg-hx)*support,
        "h2h_vs_recent": (hx-recent_edge)*support,
        "h2h_support": support,
        "h2h_draw_residual": (hd-base[1])*support,
        "h2h_low_score_residual": (hl-row["values"]["low_score_rate"])*support,
        "h2h_balance": abs(hx)*support,
        "trend_total_change": xa+xb+da+db,
        "trend_balance_change": (xa-da)-(xb-db),
        "company_edge_move": dm,
        "company_move_agreement": average([1. if v*dm > 0 else -1. if v*dm < 0 else 0. for v in edge_moves]),
        "company_move_dispersion": float(np.std(edge_moves)) if edge_moves else 0.,
        "company_draw_move": average(draw_moves),
        "company_draw_dispersion": float(np.std(draw_moves)) if draw_moves else 0.,
        "market_state_disagreement": dm*(stateedge-marketedge),
        "state_vs_market": stateedge-marketedge,
        "result_content_gap": contentgap,
        "window_support": min(supporth, supporta),
        "window_support_gap": supporth-supporta,
        "recent_variance": float(np.var(totals)) if totals else 0.,
        "state_draw_logit_residual": state.logit(s["pricing"]["probability"][1])-state.logit(base[1]),
    }
    row["new_evidence"] = {"h2h_ids": ["fotmob:"+f["native_event_id"] for f in prior],
                           "h2h_n": n, "paired_companies": len(pairs),
                           "trend_available": len(home["previous_ids"]) >= 3 and len(away["previous_ids"]) >= 3,
                           "home_recent_n": home["recent_n"], "away_recent_n": away["recent_n"]}
    return row


def inputs():
    rows, hashes = state.inputs(WORK)
    source = WORK/"league_increment_stack_final_2026-11-02"
    assert routes.read(source/"verification.json")["status"] == "PASS"
    for name, sha in routes.read(source/"manifest.json")["files"].items():
        assert routes.digest(source/name) == sha, name
    for name in ("predictions.json", "verification.json", "manifest.json"):
        hashes[str(source/name)] = routes.digest(source/name)
    current = {r["id"]: r for r in routes.read(source/"predictions.json")}
    facts = routes.read(WORK/"fotmob_full_history_2026-11-02/facts.json")
    for f in facts:
        f["_day"] = state.parse_time(f["kickoff"]).astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
    for r in rows:
        q = current[r["id"]]
        assert all(r[k] == q[k] for k in ("league", "date", "label", "admitted"))
        r["original_base"] = r["base"]
        r["base"] = q["arms"][stack.FULL]
        r["mask"] = r["admitted"] and max(r["market"]["final"]) <= .65
        values(r, facts)
    hashes[str(Path(__file__))] = routes.digest(__file__)
    return rows, hashes


def fit(past, spec, alternate=False):
    names = GROUPS[spec["family"]]
    return {kind: state.head(past, names[kind], spec["ridge"], kind, alternate)
            if names[kind] else {"trained": False, "kind": kind, "reason": "disabled"}
            for kind in ("direction", "draw")}


def predict(row, model):
    if not row["mask"]:
        return list(row["base"]), {"mode": "outside_target_gate", "guard": False}
    if not any(m["trained"] for m in model.values()):
        return list(row["base"]), {"mode": "training_coldstart", "guard": False}
    h = state.shift(row, model["direction"], .4)
    d = state.shift(row, model["draw"], .25)
    probability = stack.probability(stack.coordinates(row["base"])+np.array([d, h]))
    guard = state.top(row["original_base"]) == 1 and state.top(probability) != 1
    return (list(row["base"]) if guard else probability), {
        "mode": "new_data_trained", "guard": guard, "direction_shift": h, "draw_shift": d}


def evaluate(rows, alternate=False, poison=False):
    outputs, folds = [], []
    for league, day in sorted({(r["league"], r["date"]) for r in rows}):
        queue = copy.deepcopy(rows) if poison else rows
        if poison:
            for r in queue:
                if r["date"] >= day:
                    r["label"] = (r["label"]+1) % 3
                    r["goals"] = [99, 0]
        past = [r for r in queue if r["league"] == league and r["date"] < day]
        models = {name: fit(past, spec, alternate) for name, spec in SPECS.items()}
        prior = [r for r in outputs if r["league"] == league and r["date"] < day]
        selected, receipt = routes.select(prior, list(SPECS))
        targets = [r for r in rows if (r["league"], r["date"]) == (league, day)]
        folds.append({"league": league, "date": day, "past_ids": [r["id"] for r in past],
                      "target_ids": [r["id"] for r in targets], "models": models,
                      "prior_selection_ids": [r["id"] for r in prior], "selected": selected,
                      "selection_receipt": receipt})
        for r in targets:
            arms, modes = {"base": r["base"]}, {}
            for name, model in models.items():
                arms[name], modes[name] = predict(r, model)
            arms["prequential"] = list(arms[selected])
            outputs.append({k: r[k] for k in ("id", "league", "date", "label", "event", "admitted", "mask")} |
                           {"arms": arms, "modes": modes, "selected": selected})
    return outputs, folds


def statistics(rows):
    names = list(rows[0]["arms"])
    groups = {"all": rows, "target_gate": [r for r in rows if r["mask"]]}
    result = {g: {n: routes.metric(rs, n) for n in names} for g, rs in groups.items()}
    result["leagues"] = {l: {n: routes.metric([r for r in rows if r["league"] == l], n) for n in names}
                         for l in stack.WEAK}
    result["paired"] = {}
    for n in names:
        gained = [r["id"] for r in rows if state.top(r["arms"][n]) == r["label"]
                  and state.top(r["arms"]["base"]) != r["label"]]
        lost = [r["id"] for r in rows if state.top(r["arms"][n]) != r["label"]
                and state.top(r["arms"]["base"]) == r["label"]]
        result["paired"][n] = {"gained": gained, "lost": lost, "net": len(gained)-len(lost)}
    result["league_qualified_fixed"] = {}
    for l, table in result["leagues"].items():
        qualified = [n for n in SPECS if routes.quality(table[n], table["base"], True)]
        result["league_qualified_fixed"][l] = sorted(qualified, key=lambda n: (table[n]["nll"], n))
    return result


def write_report(out, rows, predictions, summary, audit):
    labels = {"ligue_1": "法甲", "bundesliga": "德甲", "premier_league": "英超", "serie_a": "意甲", "la_liga": "西甲"}
    lines = ["# 五联赛新增数据残差研究", "", "## 分母与数据覆盖", "",
             "本轮在上一轮固定联赛组合142/257上研究新增数据，不混用原140场基础或纯xG准确率。"
             "257场共同分母保留，原组合依赖已观察联赛结果，属于历史研究；"
             "禁止把本轮称为未触碰验收。[注册与来源](registration.json)", "",
             "| 联赛 | 场次 | 有≥2场交锋 | 双方趋势可用 | 新增修正目标 |",
             "|---|---|---|---|---|"]
    for l in labels:
        rs = [r for r in rows if r["league"] == l]
        lines.append(f"| {labels[l]} | {len(rs)} | {sum(r['new_evidence']['h2h_n'] >= 2 for r in rs)} | "
                     f"{sum(r['new_evidence']['trend_available'] for r in rs)} | {sum(r['mask'] for r in rs)} |")
    lines += ["", "交锋从已核验FotMob facts按球队ID、同联赛、严格早于目标北京日重算，"
              "最多6次、365天半衰期、n/(n+4)收缩。分别描述净xG、比分超额、交锋与近期内容差异、"
              "历史平局/低比分残差；无交锋用零中心残差及支持度0，不冒称历史均势。"
              "公司共识来自同公司初终盘概率变化的均值、离散度、同向率。"
              "状态可靠性包含近期窗口、进球与净xG背离、xG总量方差、联赛休息天数。"
              "不冒称包含欧战负荷或新首发伤停。[逐场输入](input_rows.json)", "",
              "## 新增训练与消融", "",
              "交锋、趋势、公司共识、状态不确定性、联合双头、联合仅方向共6组，"
              "每组L2=1/4，共12固定候选。五联赛参数独立，"
              "训练仅此前同联赛赛前采集盘口目标；至少20行、条件方向至少12行非平局，"
              "n/(n+40)收缩，方向/平局logit位移上限0.4/0.25。"
              "目标市场最大概率≤65%才执行，7场开球后目标保留基础。"
              "保护原140基础的两场平局；允许新增头纠正上一轮组合的新增假平局。"
              "[真实模型与训练ID](folds.json)", "",
              "| 候选 | 命中/257 | NLL | Brier | 平局命中/误报 |",
              "|---|---|---|---|---|"]
    for n, m in summary["all"].items():
        lines.append(f"| {n} | {m['hits']} | {m['nll']:.6f} | {m['brier']:.6f} | {m['draw_hits']}/{m['draw_false_positives']} |")
    lines += ["", "## 联赛固定改善与前序对照", "",
              "固定改善要求命中和平局命中不降、平局误报不增、NLL和Brier均降；"
              "仅按本批联赛结果列出研究候选，不自动把各联赛最优拼接为验收成绩。"
              "前序选择另按此前OOF两段质量门执行。[逐联赛统计](summary.json)", "",
              "| 联赛 | 基础命中 | 符合固定改善的候选 | 前序命中 | 前序NLL相对基础 |",
              "|---|---|---|---|---|"]
    for l, table in summary["leagues"].items():
        b, p = table["base"], table["prequential"]
        lines.append(f"| {labels[l]} | {b['hits']}/{b['rows']} | "
                     f"{', '.join(summary['league_qualified_fixed'][l]) or '无'} | {p['hits']} | "
                     f"{p['nll']-b['nll']:+.6f} |")
    lines += ["", "## 核验及未覆盖数据", "",
              f"实际拟合{audit['fitted_heads']}个头，检查{audit['training_dependencies']}条训练依赖；"
              f"全部88联赛日期折重新以BFGS拟合，最大参数/概率误差{audit['maximum_refit_error']:.3g}。"
              "目标/同日/未来标签污染不影响模型和预测；交锋ID、原始比分/xG、球队方向、"
              "严格日期截止重新核对。全分母与逐联赛指标由NumPy独立复算。"
              "[核验](verification.json)", "",
              "本轮没有重新联网采集，不倒签历史原文采集时点。"
              "历史交锋可能包含旧阵容和旧战术，时间权重不等于证明可迁移。"
              "未取得可合规使用的完整赛前伤停首发、欧战负荷、红牌时段、"
              "比赛状态分段xG和真实资金成交量，这些不能用赔率变化或姓名猜测替代。"
              "所有新增候选维持研究状态，正式路由、质量门和生产模型未修改。", ""]
    (out/"report.md").write_text("\n".join(lines))


def main(out, verify=False):
    rows, hashes = inputs()
    if not verify:
        assert out.parent.is_dir() and not out.exists()
        out.mkdir()
        routes.dump(out/"registration.json", POLICY | {"source_hashes": hashes})
        routes.dump(out/"input_rows.json", rows)
        outputs, folds = evaluate(rows)
        routes.dump(out/"predictions.json", outputs)
        routes.dump(out/"folds.json", folds)
        routes.dump(out/"summary.json", statistics(outputs))
        print(json.dumps(statistics(outputs)["all"], ensure_ascii=False, indent=2), flush=True)
        return
    assert routes.read(out/"registration.json") == POLICY | {"source_hashes": hashes}
    assert rows == routes.read(out/"input_rows.json")
    saved, folds = routes.read(out/"predictions.json"), routes.read(out/"folds.json")
    alternate, altfolds = evaluate(rows, True)
    poisoned, pf = evaluate(rows, poison=True)
    assert poisoned == saved and pf == folds
    error, fitted, dependencies = 0., 0, 0
    for f, a in zip(folds, altfolds):
        assert f["selected"] == a["selected"]
        prior = [r for r in rows if r["league"] == f["league"] and r["date"] < f["date"]]
        assert f["past_ids"] == [r["id"] for r in prior]
        for name, spec in SPECS.items():
            for kind in ("direction", "draw"):
                m = f["models"][name][kind]
                if not GROUPS[spec["family"]][kind]:
                    continue
                eligible = [r for r in prior if r["admitted"] and (kind == "draw" or r["label"] != 1)]
                assert m["training_ids"] == [r["id"] for r in eligible]
                dependencies += len(eligible)
                if m["trained"]:
                    fitted += 1
                    error = max(error, max(abs(x-y) for x, y in zip(m["beta"], a["models"][name][kind]["beta"])))
    for r, a in zip(saved, alternate):
        for name in r["arms"]:
            error = max(error, max(abs(p-q) for p, q in zip(r["arms"][name], a["arms"][name])))
            assert state.top(r["arms"][name]) == state.top(a["arms"][name])
            assert abs(sum(r["arms"][name])-1) < 1e-12
            if not r["mask"]:
                assert r["arms"][name] == r["arms"]["base"]
    assert error < 1e-7
    summary = statistics(saved)
    assert summary == routes.read(out/"summary.json")
    checks = 0
    for group, table in [(saved, summary["all"])] + [
        ([r for r in saved if r["league"] == l], t) for l, t in summary["leagues"].items()]:
        y = np.array([r["label"] for r in group])
        for name, m in table.items():
            p = np.array([r["arms"][name] for r in group])
            independent = {"hits": int((p.argmax(1) == y).sum()),
                           "nll": float(-np.log(p[np.arange(len(y)), y]).mean()),
                           "brier": float(((p-np.eye(3)[y])**2).sum(1).mean())}
            assert all(abs(v-m[k]) < 1e-12 for k, v in independent.items())
            checks += 3
    facts = {"fotmob:"+f["native_event_id"]: f for f in routes.read(
        WORK/"fotmob_full_history_2026-11-02/facts.json")}
    edges = 0
    for r in rows:
        for mid in r["new_evidence"]["h2h_ids"]:
            f = facts[mid]
            assert f["league"] == r["league"] and state.parse_time(f["kickoff"]).astimezone(
                ZoneInfo("Asia/Shanghai")).date().isoformat() < r["date"]
            assert {f["teams"]["home"]["team_id"], f["teams"]["away"]["team_id"]} == {
                r["state"]["home"]["team_id"], r["state"]["away"]["team_id"]}
            edges += 1
    assert len(saved) == len({r["id"] for r in saved}) == 257
    assert all(routes.digest(p) == sha for p, sha in hashes.items())
    audit = {"status": "PASS", "rows": 257, "folds": 88, "fitted_heads": fitted,
             "training_dependencies": dependencies, "h2h_raw_edges": edges,
             "independent_numpy_metric_checks": checks, "maximum_refit_error": error,
             "target_same_day_future_poison": True, "production_activation": False}
    routes.dump(out/"verification.json", audit)
    write_report(out, rows, saved, summary, audit)
    routes.dump(out/"manifest.json", {"files": {p.name: routes.digest(p) for p in sorted(out.iterdir())
                                               if p.is_file() and p.name != "manifest.json"}})
    print(json.dumps(audit, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    main(args.output.resolve(), args.verify)
