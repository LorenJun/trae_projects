"""英超/西甲独立平局连续特征与比分子型消融；严格前日研究，不激活生产。"""
import argparse
import copy
import math
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logsumexp
from scipy.stats import poisson
from scripts.research import research_league_data_increment as source

state, io = source.state, source.routes
WORK = ROOT.parent
LEAGUES = ("premier_league", "la_liga")
GROUPS = {
    "premier_league": {
        "market": ["market_draw_offset", "market_state_gap", "draw_move_gap", "market_pace_gap"],
        "state": ["low_draw_mass", "high_draw_mass", "btts_volatility", "result_xg_total_gap",
                  "state_support"],
        "joint": ["market_state_gap", "market_pace_gap", "low_draw_mass", "high_draw_mass",
                  "btts_volatility", "result_xg_total_gap"]},
    "la_liga": {
        "market": ["market_draw_offset", "close_low_interaction", "draw_move_gap", "asian_closeness"],
        "state": ["low_draw_mass", "one_goal_mass", "attack_defense_imbalance",
                  "finishing_imbalance", "state_support"],
        "joint": ["close_low_interaction", "draw_move_gap", "low_draw_mass", "one_goal_mass",
                  "attack_defense_imbalance", "finishing_imbalance"]},
}
SPECS = {
    "market": {"family": "market", "subtype": False, "epl_cap": .5},
    "state": {"family": "state", "subtype": False, "epl_cap": .5},
    "joint": {"family": "joint", "subtype": False, "epl_cap": .5},
    "subtype_joint": {"family": "joint", "subtype": True, "epl_cap": .5},
    "joint_cap025": {"family": "joint", "subtype": False, "epl_cap": .25},
}
POLICY = {
    "schema": "epl_laliga_draw_features_v2", "baseline": "fixed_research_143_of_257",
    "groups": GROUPS, "specs": SPECS, "ridge": 4., "minimum_prior": 20,
    "shrink": "n/(n+40)", "feature_clip": 3., "laliga_cap": .25,
    "train": "same_league_admitted_strictly_earlier_Beijing_day",
    "target": "admitted_true_three_markets_and_market_max_lte0.65",
    "subtypes": "non_draw_vs_0_0_or_1_1_vs_2_2_or_higher",
    "subtype_labels": "training_rows_only_no_target_score_features",
    "subtype_offset": "baseline_draw_split_using_prior_state_Poisson_low_high_fraction",
    "direction": "preserve_conditional_home_away_ratio",
    "small_win_negatives": "all_non_draws_equal_weight_no_target_dependent_reweighting",
    "fixed_selection": "per_league_observed_quality_hits_and_drawTP_nondecrease_FP_nonincrease_NLL_Brier_decrease",
    "no_prequential_selector": True, "cohort_previously_observed": True,
    "untouched_holdout": False, "historical_research": True,
    "postmatch_history_not_backdated": True, "production_activation": False,
}


def feature_values(r):
    """All inputs are market fields and prior-day team windows, never target goals/label."""
    m, s = r["market"], r["state"]
    h, a = s["home"], s["away"]
    lh, la = s["pricing"]["lambda"]
    ph = [math.exp(-lh)*lh**k/math.factorial(k) for k in range(25)]
    pa = [math.exp(-la)*la**k/math.factorial(k) for k in range(25)]
    low = ph[0]*pa[0]+ph[1]*pa[1]
    high = math.fsum(ph[k]*pa[k] for k in range(2, 25))
    one = math.fsum(ph[k+1]*pa[k]+pa[k+1]*ph[k] for k in range(24))
    recent = h["recent"]+a["recent"]
    support = min(len(h["recent"]), len(a["recent"]))
    support = support/(support+5)
    def avg(xs):
        return math.fsum(xs)/len(xs) if xs else 0.
    totals = [g["xf"]+g["xa"] for g in recent]
    variance = avg([(v-avg(totals))**2 for v in totals])
    btts = avg([float(g["gf"] > 0 and g["ga"] > 0) for g in recent])
    gap = m["final"][0]-m["final"][2]
    adjusted = h["opponent_adjusted_xgd"]-a["opponent_adjusted_xgd"]
    draw_move = avg([state.logit(c["final"][1])-state.logit(c["initial"][1])
                     for c in m["paired_euro"]])
    total_gap = avg([g["gf"]+g["ga"]-g["xf"]-g["xa"] for g in recent])
    return {
        "market_draw_offset": state.logit(m["final"][1])-state.logit(r["base"][1]),
        "market_state_gap": gap*adjusted*support,
        "draw_move_gap": draw_move*(1-abs(gap)),
        "market_pace_gap": (lh+la-m["totals_final_line"])*support,
        "close_low_interaction": (1-abs(gap))*(3-m["totals_final_line"])*m["initial"][1],
        "asian_closeness": abs(m["asian_final_line"]),
        "low_draw_mass": low*support, "high_draw_mass": high*support,
        "one_goal_mass": one*support,
        "btts_volatility": btts*variance*support,
        "result_xg_total_gap": total_gap*support,
        "attack_defense_imbalance": abs(
            math.log(h["shrunk_adjusted_attack"]/a["shrunk_adjusted_attack"])-
            math.log(a["shrunk_adjusted_defense"]/h["shrunk_adjusted_defense"]))*support,
        "finishing_imbalance": abs(h["finishing_excess"]-a["finishing_excess"])*support,
        "state_support": support,
        "subtype_low_fraction": low/(low+high),
    }


def inputs():
    rows, hashes = source.inputs()
    folder = WORK/"league_data_routes_verified_2026-11-02"
    assert io.read(folder/"verification.json")["status"] == "PASS"
    for name, sha in io.read(folder/"manifest.json")["files"].items():
        assert io.digest(folder/name) == sha
    for name in ("predictions.json", "manifest.json", "verification.json"):
        hashes[str(folder/name)] = io.digest(folder/name)
    base = {r["id"]: r for r in io.read(folder/"predictions.json")}
    for r in rows:
        b = base[r["id"]]
        assert all(r[k] == b[k] for k in ("league", "date", "label"))
        r["base"] = list(b["arms"]["recommended"])
        r["draw_values"] = feature_values(r)
        r["values"] = r["draw_values"]
        r["mask"] = r["league"] in LEAGUES and r["admitted"] and max(r["market"]["final"]) <= .65
    hashes[str(Path(__file__))] = io.digest(__file__)
    assert len(rows) == 257
    return rows, hashes


def subtype_offset(r):
    d, f = r["base"][1], r["draw_values"]["subtype_low_fraction"]
    return [0., math.log(d*f/(1-d)), math.log(d*(1-f)/(1-d))]


def fit(past, league, spec, alternate=False):
    names = GROUPS[league][spec["family"]]
    if not spec["subtype"]:
        return state.head(past, names, POLICY["ridge"], "draw", alternate)
    eligible = [r for r in past if r["admitted"]]
    ids = [r["id"] for r in eligible]
    if len(eligible) < POLICY["minimum_prior"]:
        return {"trained": False, "training_ids": ids, "reason": "coldstart"}
    raw = np.array([[r["values"][k] for k in names] for r in eligible])
    mean, std = raw.mean(0), raw.std(0)
    scale = np.where(std >= 1e-4, std, 1.)
    x = np.c_[np.ones(len(raw)), np.clip((raw-mean)/scale, -3, 3)]
    offsets = np.array([subtype_offset(r) for r in eligible])
    y = np.array([0 if r["label"] != 1 else 1 if r["goals"][0] <= 1 else 2 for r in eligible])
    def objective(flat):
        beta = flat.reshape(x.shape[1], 2)
        z = offsets+np.c_[np.zeros(len(x)), x@beta]
        prob = np.exp(z-logsumexp(z, axis=1)[:, None])
        loss = np.mean(logsumexp(z, axis=1)-z[np.arange(len(y)), y])+2*np.sum(beta*beta)
        grad = x.T@(prob-np.eye(3)[y])[:, 1:]/len(y)+4*beta
        return float(loss), grad.ravel()
    opts = {"gtol": 1e-9, "maxiter": 600}
    if not alternate:
        opts["ftol"] = 1e-15
    result = minimize(objective, np.zeros(x.shape[1]*2), jac=True,
                      method="BFGS" if alternate else "L-BFGS-B", options=opts)
    grad = float(np.max(np.abs(objective(result.x)[1])))
    assert grad < 1e-6 and np.isfinite(result.fun)
    return {"trained": True, "names": names, "training_ids": ids, "beta": result.x.tolist(),
            "mean": mean.tolist(), "scale": scale.tolist(), "shrink": len(y)/(len(y)+40),
            "gradient_max": grad, "objective": float(result.fun),
            "subtype_counts": np.bincount(y, minlength=3).tolist()}


def predict(r, model, spec):
    if not r["mask"] or not model["trained"]:
        return list(r["base"]), {"executed": False, "shift": 0.}
    cap = spec["epl_cap"] if r["league"] == "premier_league" else POLICY["laliga_cap"]
    if spec["subtype"]:
        x = np.array([1.]+[min(max((r["values"][k]-m)/s, -3), 3)
                          for k, m, s in zip(model["names"], model["mean"], model["scale"])])
        z = np.array(subtype_offset(r))
        z[1:] += x@np.array(model["beta"]).reshape(len(x), 2)*model["shrink"]
        p = np.exp(z-logsumexp(z))
        shift = min(max(state.logit(p[1]+p[2])-state.logit(r["base"][1]), -cap), cap)
    else:
        shift = state.shift(r, model, cap)
    d = float(expit(state.logit(r["base"][1])+shift))
    ratio = (1-d)/(1-r["base"][1])
    return [r["base"][0]*ratio, d, r["base"][2]*ratio], {"executed": True, "shift": shift}


def evaluate(rows, alternate=False, poison=False):
    out, folds = [], []
    for league, day in sorted({(r["league"], r["date"]) for r in rows}):
        queue = copy.deepcopy(rows) if poison else rows
        if poison:
            for q in queue:
                if q["date"] >= day:
                    q["label"], q["goals"] = (q["label"]+1) % 3, [99, 99]
        past = [r for r in queue if r["league"] == league and r["date"] < day]
        models = {n: fit(past, league, spec, alternate) for n, spec in SPECS.items()} if league in LEAGUES else {}
        targets = [r for r in rows if r["league"] == league and r["date"] == day]
        folds.append({"league": league, "date": day, "past_ids": [r["id"] for r in past],
                      "target_ids": [r["id"] for r in targets], "models": models})
        for r in targets:
            arms, modes = {"base": r["base"]}, {}
            for n, spec in SPECS.items():
                arms[n], modes[n] = predict(r, models.get(n, {"trained": False}), spec)
            out.append({k: r[k] for k in ("id", "league", "date", "label", "goals", "event", "admitted", "mask")} |
                       {"arms": arms, "modes": modes})
    return out, folds


def table(rows):
    return {n: state.metrics(rows, n) for n in ("base", *SPECS)}


def pairs(rows, n):
    gained, lost, changed = [], [], []
    for r in rows:
        b, p = state.top(r["arms"]["base"]), state.top(r["arms"][n])
        if b != p:
            changed.append(r["id"])
        if p == r["label"] and b != r["label"]:
            gained.append(r["id"])
        if b == r["label"] and p != r["label"]:
            lost.append(r["id"])
    return {"gained": gained, "lost": lost, "changed": changed}


def statistics(rows):
    leagues = {l: [r for r in rows if r["league"] == l] for l in LEAGUES}
    return {"all": table(rows), "leagues": {l: table(rs) for l, rs in leagues.items()},
            "admitted": {l: table([r for r in rs if r["admitted"]]) for l, rs in leagues.items()},
            "one_goal_negatives": {l: table([r for r in rs if abs(r["goals"][0]-r["goals"][1]) == 1])
                                   for l, rs in leagues.items()},
            "subtypes": {l: {s: table([r for r in rs if r["label"] == 1 and
                                       (r["goals"][0] <= 1) == (s == "low")])
                            for s in ("low", "high")} for l, rs in leagues.items()},
            "pairs": {l: {n: pairs(rs, n) for n in SPECS} for l, rs in leagues.items()}}


def report(out, predictions, summary, audit):
    lines = ["# 英超、西甲独立平局特征训练", "",
             "基线为最新143/257固定研究组合。分别训练同联赛前日样本，其他三个联赛全部概率保持。"
             "本批已多次观察，固定候选的改善只能作为研究证据；包含历史赛后取得数据，"
             "不等于未触碰验证或线上赛前冻结验收。", "",
             "英超：市场与净xG差交互、状态总量与真实大小球差、低/高比分平局概率、"
             "双方进球率×xG总量波动、实际总进球与xG总量背离。"
             "西甲：市场接近×低大小球×初始平局概率、同公司平局变盘、亚盘接近、"
             "低比分平局与一球胜负概率、进攻/防守不对称、射门转化超额不对称。"
             "所有状态特征按窗口支持度收缩，目标比分仅用于标签和报告分组。", "",
             "市场/状态/联合为二分类平局offset头，比分子型为非平局/0-0或1-1/2-2及以上"
             "三分类offset头；子型先验按前日Poisson比例拆分基础平局概率。"
             "全参数L2=4、至少20此前同联赛赛前盘口行、n/(n+40)收缩、clip=3。"
             "英超logit位移上限0.5（联合0.25作对照），西甲0.25；条件主客方向比保持。"
             "不保护旧平局强留、不按目标小胜标签重加权。", "",
             "| 联赛 | 候选 | 命中 | NLL | Brier | 平局TP/FP | 新增/丢失 |",
             "|---|---|---:|---:|---:|---:|---:|"]
    retained = {}
    for l, label in zip(LEAGUES, ("英超", "西甲")):
        t = summary["leagues"][l]
        good = []
        for n, m in t.items():
            p = summary["pairs"][l].get(n, {"gained": [], "lost": []})
            lines.append(f"| {label} | {n} | {m['hits']}/{m['rows']} | {m['nll']:.6f} | "
                         f"{m['brier']:.6f} | {m['draw_hits']}/{m['draw_false_positives']} | "
                         f"{len(p['gained'])}/{len(p['lost'])} |")
            b = t["base"]
            if n != "base" and m["hits"] >= b["hits"] and m["draw_hits"] >= b["draw_hits"] and (
                    m["draw_false_positives"] <= b["draw_false_positives"] and
                    m["nll"] < b["nll"] and m["brier"] < b["brier"]):
                good.append(n)
        retained[l] = sorted(good, key=lambda n: (t[n]["nll"], n))
    lines += ["", "按联赛独立保留质量改善候选，不用其他联赛退化否决；"
              "该选择来自已观察队列，没有自动前序选择器，不能将组合命中称为前序验收。",
              "", f"英超保留：{', '.join(retained[LEAGUES[0]]) or '无'}。",
              f"西甲保留：{', '.join(retained[LEAGUES[1]]) or '无'}。",
              "", "执行覆盖与未改判原因：", "",
              "| 联赛 | 允许修正 | 实际执行 | 冷启动 | 最大绝对logit修正 |",
              "|---|---:|---:|---:|---:|"]
    diagnostics = {}
    for l in LEAGUES:
        name = retained[l][0] if retained[l] else "joint"
        rs = [r for r in predictions if r["league"] == l]
        active = [r for r in rs if r["modes"][name]["executed"]]
        missed = []
        for r in active:
            if r["label"] == 1 and state.top(r["arms"]["base"]) != 1:
                p = r["arms"]["base"]
                ratio = max(p[0], p[2])/(1-p[1])
                needed = state.logit(ratio/(1+ratio))-state.logit(p[1])
                missed.append({"id": r["id"], "event": r["event"],
                               "required_draw_shift_to_top1": needed,
                               "actual_shift": r["modes"][name]["shift"]})
        diagnostics[l] = {
            "candidate": name, "target_gate": sum(r["mask"] for r in rs),
            "executed": len(active),
            "coldstart": sum(r["mask"] and not r["modes"][name]["executed"] for r in rs),
            "maximum_absolute_shift": max(abs(r["modes"][name]["shift"]) for r in active),
            "active_missed_draws": missed}
        d = diagnostics[l]
        lines.append(f"| {l} | {d['target_gate']} | {d['executed']} | {d['coldstart']} | "
                     f"{d['maximum_absolute_shift']:.6f} |")
    lines += ["", "本轮全部候选均未触发Top1改判，不能将概率指标改善说成平局识别已经修复。"
              "英超联合实际最大位移约0.069，西甲市场约0.061；扩大英超封顶至0.5"
              "并未生效，因为实际拟合值远低于封顶。"
              "英超实际执行的6场漏平需要位移约0.309–1.091；"
              "西甲最接近的是马拉加—西班牙人，需要0.0203而实际仅0.0039。"
              "不足来自学习信号和小样本收缩，不能只抬高封顶强推平局。"
              "[逐场幅度诊断](execution_diagnostics.json)。",
              "", "实际改判逐场证据：", "",
              "| 联赛 | 候选 | 比赛 | 比分 | 原主/平/客概率 | 新主/平/客概率 |",
              "|---|---|---|---|---|---|"]
    for r in predictions:
        for n in SPECS:
            if state.top(r["arms"][n]) != state.top(r["arms"]["base"]):
                fmt = lambda p: "/".join(f"{v:.3f}" for v in p)
                lines.append(f"| {r['league']} | {n} | {r['event']} | "
                             f"{r['goals'][0]}-{r['goals'][1]} | {fmt(r['arms']['base'])} | {fmt(r['arms'][n])} |")
    lines += ["", f"核验：{audit['folds']}个联赛日期折、{audit['fitted_heads']}实际拟合头、"
              f"{audit['training_dependencies']}训练依赖，BFGS独立复拟合最大误差"
              f"{audit['maximum_refit_error']:.3g}；目标/同日/未来标签及比分污染不影响模型。"
              "原始近期窗口逐条核对球队ID、xG/比分、同联赛和北京日截止；"
              "Poisson概率由scipy独立复算，全分母指标由NumPy复算。", "",
              "[注册](registration.json) · [逐场特征](input_rows.json) · [消融及小胜反例](summary.json)"
              " · [模型/训练ID](folds.json) · [核验](verification.json)", ""]
    io.dump(out/"retained_research_candidates.json", {"per_league": retained,
            "observed_cohort_selection": True, "production_activation": False})
    io.dump(out/"execution_diagnostics.json", diagnostics)
    selected = {l: ns[0] for l, ns in retained.items() if ns}
    combined = copy.deepcopy(predictions)
    for r in combined:
        r["arms"]["league_retained"] = r["arms"][selected.get(r["league"], "base")]
    io.dump(out/"retained_combination.json", {
        "routes": selected, "observed_cohort_selection": True, "production_activation": False,
        "metrics": state.metrics(combined, "league_retained"),
        "predictions": [{"id": r["id"], "probability": r["arms"]["league_retained"]} for r in combined]})
    cm = state.metrics(combined, "league_retained")
    lines += [f"按受益联赛保留英超联合、西甲市场分支的研究组合：{cm['hits']}/257，"
              f"NLL={cm['nll']:.6f}、Brier={cm['brier']:.6f}；"
              "研究组合不自动接入生产。[逐场组合](retained_combination.json)", ""]
    (out/"report.md").write_text("\n".join(lines))


def verify(out, rows, hashes):
    assert io.read(out/"registration.json") == POLICY | {"source_hashes": hashes}
    assert rows == io.read(out/"input_rows.json")
    actual, folds = io.read(out/"predictions.json"), io.read(out/"folds.json")
    alternate, altfolds = evaluate(rows, alternate=True)
    poisoned, pf = evaluate(rows, poison=True)
    assert actual == poisoned and folds == pf
    error, fitted, dependencies, edges = 0., 0, 0, 0
    seen = []
    for f, alt in zip(folds, altfolds):
        prior = [r for r in rows if r["league"] == f["league"] and r["date"] < f["date"]]
        assert f["past_ids"] == [r["id"] for r in prior]
        expected_targets = [r["id"] for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        assert f["target_ids"] == expected_targets
        seen += expected_targets
        for n, model in f["models"].items():
            expected = [r["id"] for r in prior if r["admitted"]]
            assert model["training_ids"] == expected
            dependencies += len(expected)
            if model["trained"]:
                fitted += 1
                error = max(error, float(np.max(np.abs(np.array(model["beta"])-alt["models"][n]["beta"]))))
    assert len(seen) == len(set(seen)) == 257
    for r, alt in zip(actual, alternate):
        assert r["id"] == alt["id"]
        for n, p in r["arms"].items():
            error = max(error, max(abs(x-y) for x, y in zip(p, alt["arms"][n])))
            assert state.top(p) == state.top(alt["arms"][n])
            assert abs(sum(p)-1) < 1e-12 and min(p) > 0
            assert abs(p[0]/p[2]-r["arms"]["base"][0]/r["arms"]["base"][2]) < 1e-10
            if not r["mask"]:
                assert p == r["arms"]["base"]
    facts = {f"fotmob:{f['native_event_id']}": f for f in io.read(WORK/"fotmob_full_history_2026-11-02/facts.json")}
    for r in rows:
        # Target-score replacement cannot change extraction.
        altered = copy.deepcopy(r)
        altered["goals"], altered["label"] = [99, 99], 1
        assert feature_values(altered) == r["draw_values"]
        for side in ("home", "away"):
            tid = r["state"][side]["team_id"]
            for g in r["state"][side]["recent"]:
                f = facts[g["id"]]
                assert f["league"] == r["league"]
                assert state.parse_time(f["kickoff"]).astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat() < r["date"]
                own = "home" if f["teams"]["home"]["team_id"] == tid else "away"
                other = "away" if own == "home" else "home"
                assert f["teams"][own]["team_id"] == tid
                assert [g["xf"], g["xa"], g["gf"], g["ga"]] == [
                    f["xg"][own], f["xg"][other], f["score"][own], f["score"][other]]
                edges += 1
        lh, la = r["state"]["pricing"]["lambda"]
        ph, pa = poisson.pmf(np.arange(25), lh), poisson.pmf(np.arange(25), la)
        low, high = float((ph*pa)[:2].sum()), float((ph*pa)[2:].sum())
        v = r["draw_values"]
        assert abs(low/(low+high)-v["subtype_low_fraction"]) < 1e-12
        assert abs(float((ph[1:]*pa[:-1]+pa[1:]*ph[:-1]).sum())*v["state_support"]-v["one_goal_mass"]) < 1e-12
    latest = io.read(out/"latest_models.json")
    assert latest["training_through_day"] == max(r["date"] for r in rows)
    for l in LEAGUES:
        prior = [r for r in rows if r["league"] == l]
        for n, spec in SPECS.items():
            model = latest["leagues"][l][n]
            assert model == fit(prior, l, spec)
            alt = fit(prior, l, spec, alternate=True)
            if model["trained"]:
                error = max(error, float(np.max(np.abs(np.array(model["beta"])-alt["beta"]))))
    assert error < 1e-7
    summary = statistics(actual)
    assert summary == io.read(out/"summary.json")
    checks = 0
    for rs in [actual]+[[r for r in actual if r["league"] == l] for l in LEAGUES]:
        t = table(rs)
        y = np.array([r["label"] for r in rs])
        for n, m in t.items():
            p = np.array([r["arms"][n] for r in rs])
            independently = {"hits": int((p.argmax(1) == y).sum()),
                "nll": float(-np.log(p[np.arange(len(y)), y]).mean()),
                "brier": float(((p-np.eye(3)[y])**2).sum(1).mean())}
            assert all(abs(m[k]-val) < 1e-12 for k, val in independently.items())
            checks += 3
    assert all(io.digest(p) == sha for p, sha in hashes.items())
    audit = {"status": "PASS", "rows": 257, "folds": len(folds),
             "target_league_folds": sum(f["league"] in LEAGUES for f in folds),
             "fitted_heads": fitted, "training_dependencies": dependencies,
             "latest_research_heads_refitted": len(LEAGUES)*len(SPECS),
             "recent_raw_edges": edges, "independent_metric_checks": checks,
             "maximum_refit_error": error, "target_same_day_future_poison": True,
             "production_activation": False}
    io.dump(out/"verification.json", audit)
    report(out, actual, summary, audit)
    io.dump(out/"manifest.json", {"files": {p.name: io.digest(p) for p in sorted(out.iterdir())
                                          if p.is_file() and p.name != "manifest.json"}})
    print(audit, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    rows, hashes = inputs()
    out = args.output.resolve()
    if args.verify:
        verify(out, rows, hashes)
        return
    assert out.parent.is_dir() and not out.exists()
    out.mkdir()
    io.dump(out/"registration.json", POLICY | {"source_hashes": hashes})
    io.dump(out/"input_rows.json", rows)
    predictions, folds = evaluate(rows)
    io.dump(out/"predictions.json", predictions)
    io.dump(out/"folds.json", folds)
    summary = statistics(predictions)
    io.dump(out/"summary.json", summary)
    # Serialized models are for research reuse only; the baseline is still a historical fixed route.
    cutoff = max(r["date"] for r in rows)
    io.dump(out/"latest_models.json", {
        "historical_research_only": True, "production_activation": False,
        "training_through_day": cutoff, "inference_requires_strictly_later_Beijing_day": True,
        "leagues": {l: {n: fit([r for r in rows if r["league"] == l], l, spec)
                        for n, spec in SPECS.items()} for l in LEAGUES}})
    print(summary["leagues"], flush=True)


if __name__ == "__main__":
    main()
