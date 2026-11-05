"""十五个联赛赛季独立前日训练、固定特征消融与当前三盘残差复核。"""
import argparse
import copy
from datetime import datetime
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp, expit
from scipy.stats import poisson
from domain.direction_training import FEATURES, vector
from domain.fotmob_history import fixtures, match
from scripts.research import research_weak_movement_state as residual

WORK = ROOT.parent
CORE = [FEATURES[i] for i in (0, 1, 9, 10)]
GROUPS = {
    "baseline12": FEATURES,
    "core": CORE,
    "draw_balance": CORE + ["poisson_low_draw", "poisson_high_draw", "one_goal_mass", "balanced_low"],
    "pace": CORE + ["recent_low_score_rate", "recent_pace_change", "recent_btts", "pace_variance"],
    "conversion": CORE + ["signed_finishing_gap", "mean_log_finishing", "signed_conceding_gap"],
    "trend": CORE + ["signed_recent_gap_change", "attack_trend", "defense_trend", "trend_support"],
    "venue": CORE + ["venue_gap_change", "venue_support"],
    "uncertainty": CORE + ["pace_variance", "xgd_variance", "window_support", "trend_support"],
}
POLICY = {
    "schema": "native_15_season_league_ablation_v1", "groups": GROUPS,
    "ridge": .15, "minimum_training_rows": 20, "minimum_team_history": 3,
    "history_window": "same_league_same_season_strictly_before_Beijing_target_day",
    "training_window": "same_league_same_season_expanding_before_Beijing_target_day",
    "season_2025_gap": "one_Beijing_day_exact_native_kickoff_replaces_old_two_day_gap",
    "optimizer": "converged_LBFGS_not_production_180_step_optimizer",
    "standardization": "training_only_scale_floor_0.1", "feature_clip": None,
    "previous_season_transfer": "previous_season_only_same_league_no_target_season_labels",
    "market_residual_ridge": 4., "market_draw_cap": .25, "market_direction_cap": .4,
    "market_train": "same_league_admitted_strictly_prior_day_current_season_only",
    "historical_source": "FotMob_published_team_xg_all_three_seasons",
    "old_season_market_data": "unavailable_not_imputed",
    "historical_research_only": True, "prematch_availability_backdated": False,
    "untouched_holdout": False, "production_activation": False,
    "older_season_stable_rule": "both_old_seasons_NLL_Brier_improve_and_combined_net_hits_nonnegative",
    "current_retention": "per_league_hits_nondecrease_NLL_Brier_decrease_draw_FP_nonincrease",
}


def read(p):
    return json.loads(Path(p).read_text())


def dump(p, value):
    Path(p).write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2)+"\n")


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load():
    folder = WORK/"fotmob_full_history_2026-11-02"
    facts = read(folder/"facts.json")
    assert read(folder/"audit.json")["full_coverage"] and len(facts) == 3950
    rows = []
    for f in facts:
        goals = [f["score"][s] for s in ("home", "away")]
        rows.append({"id": "fotmob:"+f["native_event_id"], "league": f["league"],
                     "season": f["native_season"],
                     "date": datetime.fromisoformat(f["kickoff"]).astimezone(
                         ZoneInfo("Asia/Shanghai")).date().isoformat(),
                     "kickoff": f["kickoff"], "home_id": f["teams"]["home"]["team_id"],
                     "away_id": f["teams"]["away"]["team_id"], "goals": goals,
                     "xg": [f["xg"][s] for s in ("home", "away")],
                     "label": 0 if goals[0] > goals[1] else 2 if goals[0] < goals[1] else 1})
    assert len({r["id"] for r in rows}) == len(rows)
    return sorted(rows, key=lambda r: (r["league"], r["season"], r["date"], r["kickoff"], r["id"]))


def extract(target, history):
    past = [r for r in history if r["league"] == target["league"] and
            r["season"] == target["season"] and r["date"] < target["date"]]
    # The restored vector's older-season gap is replaced explicitly by exact
    # native kickoff and Beijing-day exclusion; no cross-season rows are passed.
    v = vector(target | {"season": "2026"}, [r | {"season": "2026"} for r in past])
    if v is None:
        return None
    values = dict(zip(FEATURES, v["direction_features"]))
    gap, total = values["signed_expected_gap"], values["expected_total"]
    lh = total*float(expit(gap))
    la = total-lh
    ph, pa = poisson.pmf(np.arange(25), lh), poisson.pmf(np.arange(25), la)
    recent, trends, venue_support, supports = [], [], [], []
    for side, team in enumerate((target["home_id"], target["away_id"])):
        games = [(r, 0 if r["home_id"] == team else 1) for r in past
                 if team in (r["home_id"], r["away_id"])]
        tail, previous = games[-5:], games[-10:-5]
        recent += [(r["xg"][s], r["xg"][1-s], r["goals"][s], r["goals"][1-s]) for r, s in tail]
        n = min(len(tail), len(previous))
        support = n/(n+5) if n >= 3 else 0.
        def avg(gs, against):
            return float(np.mean([r["xg"][s ^ against] for r, s in gs])) if gs else 0.
        trends.append([(avg(tail, k)-avg(previous, k))*support for k in (0, 1)] + [support])
        nv = sum(s == side for _, s in games)
        venue_support.append(nv/(nv+5))
        supports.append(len(games)/(len(games)+5))
    totals = [g[0]+g[1] for g in recent]
    values.update({
        "poisson_low_draw": float((ph*pa)[:2].sum()),
        "poisson_high_draw": float((ph*pa)[2:].sum()),
        "one_goal_mass": float((ph[1:]*pa[:-1]+pa[1:]*ph[:-1]).sum()),
        "balanced_low": math.exp(-abs(gap))/(1+total),
        "recent_btts": float(np.mean([g[2] > 0 and g[3] > 0 for g in recent])),
        "pace_variance": float(np.var(totals)),
        "xgd_variance": float(np.var([g[0]-g[1] for g in recent])),
        "attack_trend": trends[0][0]-trends[1][0],
        "defense_trend": trends[1][1]-trends[0][1],
        "trend_support": min(t[2] for t in trends),
        "window_support": min(supports), "venue_support": min(venue_support),
    })
    assert all(math.isfinite(x) for x in values.values())
    return {"values": values, "dependency_ids": v["denominator_ids"],
            "maximum_dependency_date": v["maximum_dependency_date"]}


def fit(rows, names, alternate=False):
    assert len(rows) >= 20
    raw = np.array([[r["features"]["values"][n] for n in names] for r in rows])
    means, scales = raw.mean(0), np.maximum(.1, raw.std(0))
    x = np.c_[np.ones(len(rows)), (raw-means)/scales]
    y = np.array([r["label"] for r in rows])
    def objective(flat):
        beta = flat.reshape(x.shape[1], 2)
        z = np.c_[np.zeros(len(x)), x@beta]
        p = np.exp(z-logsumexp(z, axis=1)[:, None])
        loss = np.mean(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
        loss += .15/2*np.sum(beta[1:]**2)
        grad = x.T@(p-np.eye(3)[y])[:, 1:]/len(x)
        grad[1:] += .15*beta[1:]
        return float(loss), grad.ravel()
    options = {"gtol": 1e-8, "maxiter": 600}
    if not alternate:
        options["ftol"] = 1e-15
    result = minimize(objective, np.zeros(x.shape[1]*2), jac=True,
                      method="BFGS" if alternate else "L-BFGS-B", options=options)
    gradient = float(np.max(np.abs(objective(result.x)[1])))
    assert gradient < 2e-6, gradient
    return {"names": names, "means": means.tolist(), "scales": scales.tolist(),
            "beta": result.x.reshape(x.shape[1], 2).tolist(),
            "training_ids": [r["id"] for r in rows], "gradient_max": gradient,
            "maximum_training_date": max(r["date"] for r in rows)}


def predict(row, model):
    x = np.array([1.]+[(row["features"]["values"][n]-m)/s for n, m, s in
                      zip(model["names"], model["means"], model["scales"])])
    z = np.r_[0., x@np.array(model["beta"])]
    return np.exp(z-logsumexp(z)).tolist()


def metrics(rows, arm):
    if not rows:
        return None
    p = np.array([r["arms"][arm] for r in rows])
    y = np.array([r["label"] for r in rows])
    top = p.argmax(1)
    return {"n": len(rows), "hits": int((top == y).sum()), "accuracy": float((top == y).mean()),
            "nll": float(-np.log(p[np.arange(len(y)), y]).mean()),
            "brier": float(((p-np.eye(3)[y])**2).sum(1).mean()),
            "actual_draws": int((y == 1).sum()), "draw_tp": int(((top == 1)&(y == 1)).sum()),
            "draw_fp": int(((top == 1)&(y != 1)).sum()),
            "opposite_side_errors": int(((y != 1)&(top != 1)&(y != top)).sum()),
            "missed_low_draws": sum(r["label"] == 1 and max(r["goals"]) <= 1 and
                                   int(np.argmax(r["arms"][arm])) != 1 for r in rows),
            "missed_high_draws": sum(r["label"] == 1 and max(r["goals"]) >= 2 and
                                    int(np.argmax(r["arms"][arm])) != 1 for r in rows)}


def train(rows, out):
    predictions, folds, summaries, transfer = [], [], {}, []
    for league, season in sorted({(r["league"], r["season"]) for r in rows}):
        rs = [r for r in rows if r["league"] == league and r["season"] == season]
        usable = [r for r in rs if r["features"]]
        for day in sorted({r["date"] for r in rs}):
            past = [r for r in usable if r["date"] < day]
            targets = [r for r in usable if r["date"] == day]
            if not targets or len(past) < 20:
                continue
            models = {name: fit(past, names) for name, names in GROUPS.items()}
            fold = {"league": league, "season": season, "date": day,
                    "target_ids": [r["id"] for r in targets], "models": models}
            folds.append(fold)
            for r in targets:
                empirical = [(sum(q["label"] == k for q in past)+1)/(len(past)+3) for k in range(3)]
                predictions.append({k: r[k] for k in ("id", "league", "season", "date", "label", "goals")} |
                                   {"arms": {n: predict(r, m) for n, m in models.items()} |
                                    {"empirical_prior": empirical}})
        ps = [r for r in predictions if r["league"] == league and r["season"] == season]
        days = sorted({r["date"] for r in ps})
        middle = days[len(days)//2]
        sm = {"total_finished": len(rs), "feature_coldstart": len(rs)-len(usable),
              "training_coldstart": len(usable)-len(ps), "evaluated": len(ps),
              "metrics": {n: metrics(ps, n) for n in list(GROUPS)+["empirical_prior"]},
              "chronological_halves": [{n: metrics([r for r in ps if (r["date"] < middle) == before], n)
                                        for n in GROUPS} for before in (True, False)]}
        old = [r for r in rows if r["league"] == league and r["season"] == str(int(season)-1)
               and r["features"]]
        if old:
            assert max(r["date"] for r in old) < min(r["date"] for r in rs)
            tm = {n: fit(old, names) for n, names in GROUPS.items()}
            tp = [{k: r[k] for k in ("id", "league", "season", "date", "label", "goals")} |
                  {"arms": {n: predict(r, m) for n, m in tm.items()}} for r in usable]
            transfer += tp
            sm["previous_season_transfer"] = {n: metrics(tp, n) for n in GROUPS}
        summaries[league+":"+season] = sm
        dump(out/"summary.json", summaries)
        print(json.dumps({"event": "group_complete", "group": league+":"+season,
                          "finished": len(rs), "evaluated": len(ps),
                          "baseline": sm["metrics"]["baseline12"],
                          "candidates": {n: sm["metrics"][n]["hits"] for n in GROUPS}}), flush=True)
    dump(out/"predictions.json", predictions)
    dump(out/"folds.json", folds)
    dump(out/"transfer_predictions.json", transfer)
    return predictions, folds, summaries


def stable_candidates(summaries):
    stable = {}
    for league in sorted({k.split(":")[0] for k in summaries}):
        accepted = []
        for name in GROUPS:
            if name == "baseline12":
                continue
            older = [summaries[league+":"+s]["metrics"] for s in ("2024", "2025")]
            if (all(t[name]["nll"] < t["baseline12"]["nll"] and
                    t[name]["brier"] < t["baseline12"]["brier"] for t in older) and
                    sum(t[name]["hits"]-t["baseline12"]["hits"] for t in older) >= 0):
                accepted.append(name)
        stable[league] = accepted
    return stable


def market(rows, predictions, summaries, out, alternate=False):
    folder = WORK/"league_new_data_increment_2026-11-02"
    current = read(folder/"input_rows.json")
    basefolder = WORK/"league_data_routes_verified_2026-11-02"
    assert read(basefolder/"verification.json")["status"] == "PASS"
    for name, sha in read(basefolder/"manifest.json")["files"].items():
        assert digest(basefolder/name) == sha
    bases = {r["id"]: r for r in read(basefolder/"predictions.json")}
    native = {r["id"]: r for r in rows}
    oof = {r["id"]: r for r in predictions}
    for r in current:
        b, n = bases[r["id"]], native[r["id"]]
        assert all(r[k] == b[k] == n[k] for k in ("league", "date", "label"))
        assert r["state"]["home"]["team_id"] == n["home_id"]
        assert r["state"]["away"]["team_id"] == n["away_id"]
        r["base"] = b["arms"]["recommended"]
    assert metrics([r | {"arms": {"base": r["base"]}} for r in current], "base")["hits"] == 143
    names = ["native_draw_residual", "native_side_residual", "balanced_low", "trend_support"]
    outputs, folds = [], []
    for league, day in sorted({(r["league"], r["date"]) for r in current}):
        targets = [r for r in current if r["league"] == league and r["date"] == day]
        arms = {r["id"]: {"base": list(r["base"])} for r in targets}
        for name in GROUPS:
            enriched = []
            for r in current:
                if r["league"] != league or r["date"] > day or r["id"] not in oof:
                    continue
                q = copy.deepcopy(r)
                p, b = oof[r["id"]]["arms"][name], r["base"]
                v = native[r["id"]]["features"]["values"]
                q["values"] = {"native_draw_residual": residual.logit(p[1])-residual.logit(b[1]),
                               "native_side_residual": math.log(p[0]/p[2])-math.log(b[0]/b[2]),
                               "balanced_low": v["balanced_low"], "trend_support": v["trend_support"]}
                enriched.append(q)
            past = [r for r in enriched if r["date"] < day]
            models = {kind: residual.head(past, names, 4., kind, alternate) for kind in ("draw", "direction")}
            folds.append({"league": league, "date": day, "candidate": name, "models": models})
            lookup = {r["id"]: r for r in enriched}
            for r in targets:
                q = lookup.get(r["id"])
                b = r["base"]
                if q is None or not r["admitted"]:
                    arms[r["id"]][name] = list(b)
                    continue
                d = float(expit(residual.logit(b[1])+residual.shift(q, models["draw"], .25)))
                h = float(expit(math.log(b[0]/b[2])+residual.shift(q, models["direction"], .4)))
                arms[r["id"]][name] = [(1-d)*h, d, (1-d)*(1-h)]
        outputs += [{k: r[k] for k in ("id", "league", "date", "label", "goals", "event", "admitted")} |
                    {"arms": arms[r["id"]]} for r in targets]
    stable = stable_candidates(summaries)
    sm = {}
    routes = {}
    for league in sorted(stable):
        rs = [r for r in outputs if r["league"] == league]
        ms = {n: metrics(rs, n) for n in ["base"]+list(GROUPS)}
        accepted = [n for n in stable[league] if ms[n]["hits"] >= ms["base"]["hits"] and
                    ms[n]["nll"] < ms["base"]["nll"] and ms[n]["brier"] < ms["base"]["brier"]
                    and ms[n]["draw_fp"] <= ms["base"]["draw_fp"]]
        routes[league] = min(accepted, key=lambda n: (ms[n]["nll"], n)) if accepted else "base"
        sm[league] = {"metrics": ms, "older_stable": stable[league], "retained": routes[league]}
    for r in outputs:
        r["arms"]["retained"] = r["arms"][routes[r["league"]]]
    result = {"per_league": sm, "routes": routes,
              "combined": {n: metrics(outputs, n) for n in ("base", "retained")},
              "historical_observed_selection": True, "production_activation": False}
    if not alternate:
        dump(out/"market_predictions.json", outputs)
        dump(out/"market_folds.json", folds)
        dump(out/"market_summary.json", result)
    return outputs, folds, result


def raw_audit():
    folder = WORK/"fotmob_full_history_2026-11-02"
    queue, results = read(folder/"queue.json"), read(folder/"results.json")
    verified = []
    for item in queue["leagues"]:
        raw = gzip.decompress((folder/item["source"]["raw_file"]).read_bytes())
        assert hashlib.sha256(raw).hexdigest() == item["source"]["sha256"]
        assert fixtures(raw, item["league"], item["season"]) == item["fixtures"]
    for target in queue["targets"]:
        item = results[target["native_event_id"]]
        assert item["status"] == "complete"
        raw = gzip.decompress((folder/item["source"]["raw_file"]).read_bytes())
        assert hashlib.sha256(raw).hexdigest() == item["source"]["sha256"]
        assert len(raw) == item["source"]["bytes"]
        verified.append(match(raw, target) | {"source": item["source"]})
    assert verified == read(folder/"facts.json")
    return len(verified)


def verify(rows, predictions, folds, summaries, out):
    seen, refit_error, feature_checks = [], 0., 0
    byid = {r["id"]: r for r in rows}
    bypred = {r["id"]: r for r in predictions}
    for f in folds:
        eligible = [r for r in rows if r["league"] == f["league"] and r["season"] == f["season"]
                    and r["date"] < f["date"] and r["features"]]
        expected = [r["id"] for r in eligible]
        targets = [r for r in rows if r["league"] == f["league"] and r["season"] == f["season"]
                   and r["date"] == f["date"] and r["features"]]
        assert f["target_ids"] == [r["id"] for r in targets]
        seen += f["target_ids"]
        for name, model in f["models"].items():
            assert model["training_ids"] == expected
            alt = fit(eligible, GROUPS[name], alternate=True)
            for r in targets:
                p = predict(r, model)
                assert p == bypred[r["id"]]["arms"][name]
                error = max(abs(a-b) for a, b in zip(p, predict(r, alt)))
                refit_error = max(refit_error, error)
                assert np.argmax(p) == np.argmax(predict(r, alt))
    assert len(seen) == len(set(seen)) == len(predictions)
    for index, r in enumerate(rows):
        if not r["features"]:
            continue
        assert all(byid[i]["date"] < r["date"] and byid[i]["league"] == r["league"]
                   and byid[i]["season"] == r["season"] for i in r["features"]["dependency_ids"])
        # Recompute after destroying all target-day/future outcome fields.
        if index % 17 == 0:
            altered = [q | {"goals": [99, 99], "xg": [99., 99.], "label": 1}
                       if q["date"] >= r["date"] else q for q in rows
                       if q["league"] == r["league"] and q["season"] == r["season"]]
            assert extract(r | {"goals": [99, 99], "label": 1}, altered) == r["features"]
            feature_checks += 1
    actual, mf, ms = market(rows, predictions, summaries, out)
    alt, af, asm = market(rows, predictions, summaries, out, alternate=True)
    market_error = 0.
    for r, q in zip(actual, alt):
        for name in r["arms"]:
            market_error = max(market_error, max(abs(a-b) for a, b in zip(r["arms"][name], q["arms"][name])))
            assert np.argmax(r["arms"][name]) == np.argmax(q["arms"][name])
    assert ms["routes"] == asm["routes"]
    assert refit_error < 1e-6 and market_error < 1e-6
    audit = {"status": "PASS", "raw_facts_reparsed": raw_audit(), "groups": len(summaries),
             "folds": len(folds), "native_models_independently_refitted": len(folds)*len(GROUPS),
             "evaluated_once": len(seen), "feature_future_poison_checks": feature_checks,
             "all_feature_dependencies_cutoff_checked": True,
             "same_day_future_training_excluded": True, "maximum_native_probability_error": refit_error,
             "market_heads_independently_refitted": len(mf)*2,
             "maximum_market_probability_error": market_error,
             "production_activation": False}
    dump(out/"verification.json", audit)
    return audit


def report(summaries, ms, audit, out):
    cn = {"premier_league": "英超", "la_liga": "西甲", "serie_a": "意甲",
          "bundesliga": "德甲", "ligue_1": "法甲"}
    lines = ["# 三赛季 × 五联赛独立训练", "",
             "3950场FotMob正常完赛原文；每个联赛赛季独立标准化、训练和逐日扩展验证。"
             "三盘143/257与以下纯基本面模型不同，旧赛季缺少同口径三盘，未伪造市场先验。"
             "本轮是已观察历史研究，不是赛前冻结实战验证，不激活生产。", "",
             "## 各组结果", "",
             "下表最佳项按本组NLL事后排序，仅用于研究诊断；全部固定八组消融见summary.json。", "",
             "|联赛|赛季|完赛/有效|基线命中|最低NLL分支|分支命中|NLL前→后|平局TP/FP前→后|",
             "|---|---|---|---|---|---|---|---|"]
    for key, sm in summaries.items():
        l, s = key.split(":")
        t = sm["metrics"]
        name = min(GROUPS, key=lambda n: t[n]["nll"])
        b, n = t["baseline12"], t[name]
        lines.append(f"|{cn[l]}|{s}-{str(int(s)+1)[-2:]}|{sm['total_finished']}/{sm['evaluated']}|"
                     f"{b['hits']}|{name}|{n['hits']}|{b['nll']:.5f}→{n['nll']:.5f}|"
                     f"{b['draw_tp']}/{b['draw_fp']}→{n['draw_tp']}/{n['draw_fp']}|")
    lines += ["", "特征冷启动与训练不足分母逐组保留；有效样本要求双方各≥3场历史、"
              "此前≥20条可复算训练记录。对照empirical_prior使用同日前同联赛同赛季平滑赛果分布。"
              "德甲2024-25的一场行政判定赛未纳入正常完赛xG分母。", "",
              "## 跨季与当前三盘", "",
              "旧季稳定规则提前固定：2024-25和2025-26各自NLL、Brier均优于12特征，"
              "两季合计净命中不减。上一季训练、下一季直接预测结果独立列于"
              "summary.json的previous_season_transfer，不能用本季重训改善冒称跨季迁移成功。", "",
              "|联赛|旧两季稳定候选|当前保留|143基线联赛命中→新|NLL前→后|",
              "|---|---|---|---|---|"]
    for l, sm in ms["per_league"].items():
        b, n = sm["metrics"]["base"], sm["metrics"][sm["retained"]]
        lines.append(f"|{cn[l]}|{', '.join(sm['older_stable']) or '无'}|{sm['retained']}|"
                     f"{b['hits']}/{b['n']}→{n['hits']}/{n['n']}|{b['nll']:.6f}→{n['nll']:.6f}|")
    b, n = ms["combined"]["base"], ms["combined"]["retained"]
    lines += ["", f"按联赛保留组合：{b['hits']}/{b['n']}→{n['hits']}/{n['n']}，"
              f"NLL {b['nll']:.6f}→{n['nll']:.6f}，Brier {b['brier']:.6f}→{n['brier']:.6f}。"
              "当前残差训练只用同联赛、此前日期的合格三盘样本，保留旧季稳定方向且当前"
              "命中不减、NLL/Brier改善、平局误报不增；仍为观察样本选择。", "",
              "## 为什么上一轮命中没变", "",
              "上一轮英超/西甲平局概率调整未跨过主平客排序边界。扩大封顶并不能增加"
              "实际学习出的位移。本轮用不同赛季的独立训练区分信息不足、特征冗余与"
              "季节迁移；概率质量、命中、平局误报及主客反判分开评价。", "",
              f"核验：{audit['raw_facts_reparsed']}原文重新解析，{audit['folds']}日期折，"
              f"{audit['native_models_independently_refitted']}个模型BFGS独立复拟合。"
              f"最大概率误差{audit['maximum_native_probability_error']:.3g}。", "",
              "[全部消融与跨季](summary.json) · [当前三盘消融](market_summary.json) · "
              "[逐场预测](predictions.json) · [训练依赖](folds.json) · [核验](verification.json)", ""]
    (out/"report.md").write_text("\n".join(lines))
    csv = ["league,season,candidate,evaluated,hits,nll,brier,draw_tp,draw_fp,opposite_side_errors"]
    for key, sm in summaries.items():
        l, s = key.split(":")
        for name, m in sm["metrics"].items():
            csv.append(",".join(map(str, [l, s, name, m["n"], m["hits"], m["nll"], m["brier"],
                                         m["draw_tp"], m["draw_fp"], m["opposite_side_errors"]])))
    (out/"comparison.csv").write_text("\n".join(csv)+"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    if args.verify:
        rows = read(out/"input_rows.json")
        predictions, folds, summaries = (read(out/n) for n in ("predictions.json", "folds.json", "summary.json"))
        audit = verify(rows, predictions, folds, summaries, out)
        report(summaries, read(out/"market_summary.json"), audit, out)
        assert all(digest(p) == sha for p, sha in read(out/"registration.json")["source_hashes"].items())
        dump(out/"manifest.json", {"files": {p.name: digest(p) for p in sorted(out.iterdir())
                                            if p.is_file() and p.name != "manifest.json"}})
        print(audit, flush=True)
        return
    assert out.parent.is_dir() and not out.exists()
    out.mkdir()
    paths = [Path(__file__), ROOT/"domain/direction_training.py", ROOT/"domain/fotmob_history.py",
             WORK/"fotmob_full_history_2026-11-02/facts.json",
             WORK/"fotmob_full_history_2026-11-02/queue.json",
             WORK/"fotmob_full_history_2026-11-02/results.json",
             WORK/"league_new_data_increment_2026-11-02/input_rows.json",
             WORK/"league_data_routes_verified_2026-11-02/predictions.json"]
    dump(out/"registration.json", POLICY | {"source_hashes": {str(p): digest(p) for p in paths}})
    rows = load()
    for r in rows:
        r["features"] = extract(r, rows)
    dump(out/"input_rows.json", rows)
    ps, folds, sm = train(rows, out)
    _, _, ms = market(rows, ps, sm, out)
    print(ms, flush=True)


if __name__ == "__main__":
    main()
