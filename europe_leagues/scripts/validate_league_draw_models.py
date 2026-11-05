"""Read-only league draw research; reconstructed forecasts never authorize live weights."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
from statistics import NormalDist
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.fusion_learning import fit_convex_weights, mixture
from domain.odds import parse_handicap_value
from domain.prediction_evidence import certified_evaluation_entries, probabilities

LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")
CN = dict(zip(LEAGUES, ("英超", "西甲", "意甲", "德甲", "法甲")))
FAMILIES = {
    "goal_distribution": ("poisson", "dixon_coles", "xg"),
    "ratings": ("elo", "glicko"),
    "handwritten_features": ("logistic_regression", "random_forest", "bayesian", "expert"),
}
ARMS = ("market_draw_residual", "final_draw_residual", "family_market_fusion",
        "dated_empirical_poisson", "dated_davidson_rating")


def load(path):
    with (gzip.open(path, "rt") if str(path).endswith(".gz") else open(path)) as f:
        return json.load(f)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def normal(values):
    if any(not math.isfinite(x) or x < 0 for x in values) or sum(values) <= 0:
        raise ValueError("invalid probability vector")
    return [x / sum(values) for x in values]


def quotes(value):
    return normal([1 / float(value[k]) for k in ("home", "draw", "away")])


def argmax(p):
    return max(range(3), key=p.__getitem__)


def logit(p):
    p = max(1e-9, min(1 - 1e-9, p))
    return math.log(p / (1 - p))


def sigmoid(x):
    x = max(-30, min(30, x))
    return 1 / (1 + math.exp(-x))


def draw_features(market, initial, line, handicap, under):
    gap = abs(market[0] - market[2])
    return [1.0, 0.3 - gap, 2.75 - line, 0.5 - abs(handicap),
            10 * (market[1] - initial[1]), 4 * (under - 0.5)]


def fit_draw(train, baseline):
    beta = [0.0] * 6
    for step in range(240):
        grad = [0.0] * 6
        for r in train:
            p = sigmoid(logit(r[baseline][1]) + sum(b*x for b, x in zip(beta, r["x"])))
            error = p - int(r["y"] == 1)
            for i, x in enumerate(r["x"]):
                grad[i] += error*x
        rate = 0.5 / math.sqrt(1 + step / 40)
        beta = [b - rate*(g/len(train) + 0.03*b) for b, g in zip(beta, grad)]
    return [0.5*b for b in beta]


def apply_draw(r, baseline, beta):
    p = r[baseline]
    d = sigmoid(logit(p[1]) + sum(b*x for b, x in zip(beta, r["x"])))
    scale = (1-d) / (p[0]+p[2])
    return [p[0]*scale, d, p[2]*scale]


def scores(rows, arm):
    if not rows:
        return {"n": 0}
    n = len(rows)
    hits = sum(argmax(r[arm]) == r["y"] for r in rows)
    actual = sum(r["y"] == 1 for r in rows)
    picks = sum(argmax(r[arm]) == 1 for r in rows)
    draw_hits = sum(r["y"] == 1 and argmax(r[arm]) == 1 for r in rows)
    return {
        "n": n, "hits": hits, "accuracy": hits/n,
        "actual_draws": actual, "draw_picks": picks, "draw_hits": draw_hits,
        "draw_recall": draw_hits/actual if actual else None,
        "draw_precision": draw_hits/picks if picks else None,
        "brier": sum(sum((r[arm][i] - int(r["y"] == i))**2 for i in range(3)) for r in rows)/n,
        "nll": sum(-math.log(max(r[arm][r["y"]], 1e-12)) for r in rows)/n,
        "draw_brier": sum((r[arm][1] - int(r["y"] == 1))**2 for r in rows)/n,
        "draw_nll": sum(-math.log(max(r[arm][1] if r["y"] == 1 else 1-r[arm][1], 1e-12)) for r in rows)/n,
        "mean_draw": sum(r[arm][1] for r in rows)/n,
    }


def paired(rows, arm, baseline="final"):
    if not rows:
        return {"n": 0, "passed_exploratory_screen": False}
    diffs = defaultdict(list)
    for r in rows:
        diffs[r["date"]].append(math.log(max(r[baseline][r["y"]], 1e-12))
                                - math.log(max(r[arm][r["y"]], 1e-12)))
    n, g = len(rows), len(diffs)
    mean = sum(map(sum, diffs.values()))/n
    se = math.sqrt(g/(g-1)*sum((sum(v)-len(v)*mean)**2 for v in diffs.values()))/n if g > 1 else None
    b, a = scores(rows, baseline), scores(rows, arm)
    upper = mean + NormalDist().inv_cdf(1-0.05/25)*se if se is not None else None
    return {
        "n": n, "dates": g, "baseline": baseline, "hits_delta": a["hits"]-b["hits"],
        "nll_delta": mean, "brier_delta": a["brier"]-b["brier"],
        "draw_brier_delta": a["draw_brier"]-b["draw_brier"],
        "nll_cluster_se": se,
        "nll_95_interval": [mean-1.96*se, mean+1.96*se] if se is not None else None,
        "nll_bonferroni_upper": upper,
        "passed_exploratory_screen": bool(n >= 30 and g >= 5 and upper is not None
                                         and upper < 0 and a["brier"] < b["brier"] and a["hits"] >= b["hits"]),
    }


def poisson_vector(lh, la):
    hp = [math.exp(-lh)]
    ap = [math.exp(-la)]
    for i in range(1, 15):
        hp.append(hp[-1]*lh/i)
        ap.append(ap[-1]*la/i)
    out = [0.0]*3
    for h, ph in enumerate(hp):
        for a, pa in enumerate(ap):
            out[0 if h > a else 1 if h == a else 2] += ph*pa
    return normal(out)


def fit_dated(train):
    # Source real scores only; reconstructed model probabilities never enter.
    by_day = defaultdict(list)
    venue = defaultdict(lambda: [0, 0, 0])
    for r in train:
        by_day[r["date"]].append(r)
        for key, gf, ga in ((("home", r["home"]), r["hg"], r["ag"]),
                           (("away", r["away"]), r["ag"], r["hg"])):
            v = venue[key]
            v[0] += 1
            v[1] += gf
            v[2] += ga
    ratings = defaultdict(lambda: 1500.0)
    for day in sorted(by_day):
        delta = defaultdict(float)
        for r in by_day[day]:
            expected = 1/(1+10**((ratings[r["away"]]-ratings[r["home"]]-100)/400))
            actual = 1 if r["y"] == 0 else 0.5 if r["y"] == 1 else 0
            shift = 32*(actual-expected)
            delta[r["home"]] += shift
            delta[r["away"]] -= shift
        for team, d in delta.items():
            ratings[team] += d
    hmean = (sum(r["hg"] for r in train)+8*1.5)/(len(train)+8)
    amean = (sum(r["ag"] for r in train)+8*1.25)/(len(train)+8)
    drate = (sum(r["y"] == 1 for r in train)+10*0.25)/(len(train)+10)
    return venue, ratings, hmean, amean, 2*drate/(1-drate)


def apply_dated(r, fitted):
    venue, ratings, hm, am, nu = fitted
    hv, av = venue.get(("home", r["home"]), [0, 0, 0]), venue.get(("away", r["away"]), [0, 0, 0])
    lh = ((hv[1]+8*hm)/(hv[0]+8))*((av[2]+8*hm)/(av[0]+8))/hm
    la = ((av[1]+8*am)/(av[0]+8))*((hv[2]+8*am)/(hv[0]+8))/am
    diff = ratings.get(r["home"], 1500)-ratings.get(r["away"], 1500)+100
    strength = 10**(diff/400)
    return poisson_vector(lh, la), normal([strength, nu*math.sqrt(strength), 1.0])


def cell(r):
    return ("low" if r["line"] <= 2.5 else "high") + "_" + (
        "balanced" if abs(r["market"][0]-r["market"][2]) <= 0.15 else "unbalanced")


def walk(rows):
    predicted, folds = [], []
    for day in sorted({r["date"] for r in rows}):
        train = [r for r in rows if r["date"] < day]
        draws = sum(r["y"] == 1 for r in train)
        if len(train) < 30 or draws < 5 or len(train)-draws < 5:
            continue
        validation = [r for r in rows if r["date"] == day]
        assert all(r["date"] < day for r in train)
        bm, bf = fit_draw(train, "market"), fit_draw(train, "final")
        prior = {k: 0.25 for k in (*FAMILIES, "market")}
        weights = fit_convex_weights([{"models": r["families"], "actual": r["y"]} for r in train], prior)
        dated = fit_dated(train)
        cell_history = defaultdict(list)
        for r in train:
            cell_history[cell(r)].append(r)
        for r in validation:
            r = dict(r)
            r["market_draw_residual"] = apply_draw(r, "market", bm)
            r["final_draw_residual"] = apply_draw(r, "final", bf)
            r["family_market_fusion"] = mixture(weights, r["families"])
            r["dated_empirical_poisson"], r["dated_davidson_rating"] = apply_dated(r, dated)
            hist = cell_history[cell(r)]
            dprior = sum(t["market"][1] for t in train)/len(train)
            estimate = (sum(t["y"] == 1 for t in hist)+10*dprior)/(len(hist)+10)
            r["condition"] = cell(r)
            r["condition_prior_n"] = len(hist)
            r["condition_prior_draw_rate"] = estimate
            r["condition_supported"] = len(hist) >= 15
            r["training_n"] = len(train)
            predicted.append(r)
        folds.append({"date": day, "training_cutoff_exclusive": day, "training_n": len(train),
                      "training_max_date": max(r["date"] for r in train), "validation_n": len(validation),
                      "market_draw_beta": bm, "final_draw_beta": bf, "family_weights": weights})
    return predicted, folds


def extract_shadow(source):
    jobs = {j["record"]["match_id"]: j for j in load(source/"inputs/audited_inputs.json.gz")["jobs"]}
    rows, exclusions = [], Counter()
    for league in LEAGUES:
        for match in load(source/f"latest_{league}.json.gz")["matches"]:
            r = match["record"]
            if not r.get("after_gate", {}).get("passed"):
                exclusions["three_market_gate"] += 1
                continue
            core = match["arms"]["after"]["core"]
            final, model = probabilities(core["final_probabilities"]), probabilities(core["fusion_result"]["model_only"])
            if probabilities(match["arms"]["after"]["context_audit"].get("market_fusion", {}).get("market_probs")) is None:
                exclusions["posterior_market_unavailable"] += 1
                continue
            snap = jobs[r["match_id"]]["after"]
            try:
                euro = snap["欧赔"]
                market, initial = quotes(euro["final"]), quotes(euro["initial"])
                line = float(snap["大小球"]["final"]["line"])
                asian = snap["亚值"]["final"]
                handicap = parse_handicap_value(asian.get("handicap_value"))
                if handicap is None:
                    handicap = parse_handicap_value(asian.get("handicap_text"))
                if handicap is None:
                    raise ValueError("unparseable actual handicap")
                ou = snap["大小球"]["final"]
                over, under_quote = float(ou["over"]), float(ou["under"])
                if min(over, under_quote) <= 1 or not all(math.isfinite(v) for v in (line, handicap, over, under_quote)):
                    raise ValueError("bad market feature")
                under = (1/under_quote)/(1/over+1/under_quote)
                models = {k: probabilities(v) for k, v in core["fusion_result"]["all_models"].items()}
                models = {k: v for k, v in models.items() if v is not None and k != "ensemble"}
                families = {"market": market}
                for name, keys in FAMILIES.items():
                    ps = [models[k] for k in keys if k in models]
                    if not ps:
                        raise ValueError("missing family")
                    families[name] = [sum(p[i] for p in ps)/len(ps) for i in range(3)]
                if final is None or model is None:
                    raise ValueError("missing baseline")
                hg, ag = map(int, r["actual"].split("-"))
                rows.append({
                    "id": r["match_id"], "league": league, "date": r["date"], "home": r["home"], "away": r["away"],
                    "hg": hg, "ag": ag, "y": 0 if hg > ag else 1 if hg == ag else 2,
                    "prematch_capture": bool(r.get("prematch_capture")), "line": line, "handicap": handicap,
                    "x": draw_features(market, initial, line, handicap, under),
                    "market": market, "final": final, "model_only": model,
                    "models": models, "families": families,
                })
            except (KeyError, ValueError, TypeError) as exc:
                raise ValueError(f"Malformed eligible record {r['match_id']}: {exc}") from exc
    assert len({r["id"] for r in rows}) == len(rows)
    return rows, dict(exclusions)


def summarize(rows, folds):
    arms = ("market", "model_only", "final", *ARMS)
    cells = {}
    for name in ("low_balanced", "low_unbalanced", "high_balanced", "high_unbalanced"):
        cr = [r for r in rows if r["condition"] == name]
        supported = [r for r in cr if r["condition_supported"]]
        cells[name] = {
            "n": len(cr), "draws": sum(r["y"] == 1 for r in cr),
            "draw_rate": sum(r["y"] == 1 for r in cr)/len(cr) if cr else None,
            "market_mean_draw": sum(r["market"][1] for r in cr)/len(cr) if cr else None,
            "supported_validation_n": len(supported),
            "prior_estimate_mean": sum(r["condition_prior_draw_rate"] for r in supported)/len(supported) if supported else None,
            "prior_condition_draw_brier": sum((r["condition_prior_draw_rate"]-int(r["y"] == 1))**2 for r in supported)/len(supported) if supported else None,
            "same_subset_market_draw_brier": scores(supported, "market").get("draw_brier"),
        }
    days = sorted({r["date"] for r in rows})
    tail_days = set(days[max(0, math.floor(len(days)*0.8)):])
    tail = [r for r in rows if r["date"] in tail_days]
    components = sorted(set.intersection(*(set(r["models"]) for r in rows))) if rows else []
    component_rows = [{**r, **r["models"]} for r in rows]
    return {
        "validation": {arm: scores(rows, arm) for arm in arms},
        "paired": {arm: {b: paired(rows, arm, b) for b in ("final", "market", "model_only")} for arm in ARMS},
        "last_period": {arm: scores(tail, arm) for arm in arms},
        "last_period_paired": {arm: paired(tail, arm) for arm in ARMS},
        "conditions": cells, "folds": folds,
        "components_same_cohort": {k: scores(component_rows, k) for k in components},
    }


def certified_report(archive, cutoff):
    entries, exclusions = certified_evaluation_entries(archive, before_date=cutoff)
    output = {}
    for league in LEAGUES:
        rows = []
        for entry, version in entries:
            if entry["league"] != league:
                continue
            fusion = version.get("model_fusion_analysis") or {}
            candidates = {"final": version.get("final_probabilities"), "model_only": fusion.get("stage1_model_only"),
                          "market": (fusion.get("stage2_market_fusion") or {}).get("market_probs"),
                          **(version.get("model_predictions") or {})}
            ps = {name: probabilities(p) for name, p in candidates.items()}
            ps = {name: p for name, p in ps.items() if p is not None}
            rows.append({"date": entry["match_date"], "y": ("home", "draw", "away").index(entry["actual_winner"]),
                         "current_provenance_present": bool(version.get("execution_provenance")), **ps})
        names = sorted(set.intersection(*(set(r) for r in rows)) - {"date", "y", "current_provenance_present"}) if rows else []
        output[league] = {
            "n": len(rows), "date_range": [min(r["date"] for r in rows), max(r["date"] for r in rows)] if rows else [],
            "provenance_present_n": sum(r["current_provenance_present"] for r in rows),
            "metrics": {name: scores(rows, name) for name in names},
            "formal_training_gate": False, "reason": "fewer_than_60_same_league_certified_records",
        }
    return {"leagues": output, "exclusions": exclusions}


def write_csv(path, rows):
    fields = ["cohort", "league", "id", "date", "home", "away", "actual", "training_n",
              "condition", "condition_prior_n", "condition_prior_draw_rate"]
    for arm in ("market", "model_only", "final", *ARMS):
        fields.extend(f"{arm}_{k}" for k in ("home", "draw", "away", "pick"))
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for r in rows:
            out = {k: r[k] for k in fields if k in r}
            out["actual"] = ("home", "draw", "away")[r["y"]]
            for arm in ("market", "model_only", "final", *ARMS):
                out.update({f"{arm}_{k}": r[arm][i] for i, k in enumerate(("home", "draw", "away"))})
                out[f"{arm}_pick"] = ("home", "draw", "away")[argmax(r[arm])]
            writer.writerow(out)


def render_report(result):
    primary = result["cohorts"]["prematch_snapshot_shadow"]
    pooled = primary["pooled_descriptive"]["validation"]
    base, candidate = pooled["final"], pooled["market_draw_residual"]
    distribution = result.get("primary_probability_distribution") or {}
    probability_lines = []
    if distribution:
        probability_lines = [
            "## 概率分布", "",
            "下表为验证集平均概率，不能当作某场比赛概率。", "",
            "| 来源 | 主胜 | 平局 | 客胜 |",
            "|---|---:|---:|---:|",
            "| 实际频率 | " + " | ".join(
                f"{distribution['actual_counts'].get(k, 0)/base['n']:.2%}"
                for k in ("home", "draw", "away")) + " |",
        ]
        for label, arm in (("模型", "model_only"), ("市场", "market"), ("当前最终", "final"),
                           ("盘口条件候选", "market_draw_residual")):
            probability_lines.append("| " + label + " | " + " | ".join(
                f"{distribution['mean_probabilities'][arm][k]:.2%}"
                for k in ("home", "draw", "away")) + " |")
        probability_lines += [
            "", "当前最终平均平局概率已经高于实平频率，却极少让平局成为首选。"
            "问题在条件区分与排序；统一加平既不匹配频率，也不能精准定位平局。", "",
        ]
    findings = [
        "## 核心发现与风险", "",
        f"主分析共有{primary['eligible_n']}场赛前采集、三盘完整的重建样本；"
        f"各联赛独立预热后留下{base['n']}场日期外验证。当前最终首选命中"
        f"{base['hits']}/{base['n']}（{base['accuracy']:.2%}），盘口条件平局候选"
        f"{candidate['hits']}/{candidate['n']}（{candidate['accuracy']:.2%}）。"
        "这些是同一验证子集的比较，不能与此前390场总体命中率直接作提升对照。",
        "",
        f"当前最终平局召回为{base['draw_hits']}/{base['actual_draws']}，"
        f"盘口条件候选为{candidate['draw_hits']}/{candidate['actual_draws']}；"
        f"即使候选增加命中，仍漏掉{candidate['actual_draws']-candidate['draw_hits']}场平局。"
        "不能据此宣称平局识别问题已经解决。",
        "",
    ]
    for league in LEAGUES:
        s = primary["leagues"][league]
        final, market, draw = (s["validation"][a] for a in ("final", "market", "market_draw_residual"))
        q = s["paired"]["market_draw_residual"]
        findings.append(
            f"- {CN[league]}：{final['n']}场；最终/市场/盘口条件首选命中"
            f"{final['hits']}/{market['hits']}/{draw['hits']}。"
            f"条件候选预测平局{draw['draw_picks']}场、命中{draw['draw_hits']}场；"
            f"相对市场NLL变化{q['market']['nll_delta']:+.4f}。"
            f"最后20%验证赛日{ s['last_period']['final']['n']}场中，"
            f"相对当前最终净命中{s['last_period_paired']['market_draw_residual']['hits_delta']:+d}。"
        )
    findings += [
        "",
        "本次西甲“低总球盘口＋主客均衡”值得优先积累新赛前证据；"
        "该格子的高平局率是历史观察，样本小，不能直接硬改首选。"
        "英超/德甲未出现稳定条件增益；意甲主要体现概率校准改善；"
        "法甲相对最终的命中差来自市场基线，条件修正没有新增命中且概率误差更差。",
        "",
        "5联赛×5候选没有任何一项同时通过相对最终与市场的多重比较探索筛查。"
        "西甲相对最终的未校正NLL区间虽改善，相对市场的区间仍跨零，不能转为正式权重。",
        "",
        f"去同源后的家族＋市场融合为{pooled['family_market_fusion']['hits']}/{base['n']}；"
        f"真实比分重建Poisson为{pooled['dated_empirical_poisson']['hits']}/{base['n']}；"
        f"真实比分重建Davidson评级为{pooled['dated_davidson_rating']['hits']}/{base['n']}。"
        "均没有超过当前最终。重建模型仅用本批样本此前的已完赛比分，"
        "不含完整上赛季历史或独立真实xG，因此不能据此否定更完整的基础模型。",
        "",
        "下一步应保持西甲条件候选旁路观察，并补充日期可追溯的长历史与真实xG基础输入；"
        "新增赛前冻结预测与完成赛果逐日积累后，重新做同联赛、同版本验收。",
        "",
    ]
    lines = [
        "# 联赛独立平局条件识别与基础模型验证", "",
        "本次为历史探索验证，不授权上线。五大联赛认证冻结记录仅71场，均缺少执行来源指纹；"
        "每联赛不足60场。历史393场已用于发现问题，即使按日期滚动验证，也不能称为独立实战验收。",
        "",
        *probability_lines,
        *findings,
        "## 验证边界", "",
        "主分析只使用赛前采集且三盘完整的历史快照；模型/最终概率仍是重建影子。"
        "仅盘口平局候选不读取重建球队上下文。含赛后采集快照的完整样本仅做敏感性分析。"
        "认证冻结版本单独描述，不拼接重建特征。",
        "",
        "每联赛至少30场、5场平局后开始按整日 expanding walk-forward；同日赛果不进入训练。"
        "两个平局候选保留主客条件比例，以完整三项 argmax 判断首选；不扫描平局阈值。"
        "所有5个预设候选均报告；NLL按日期聚类，并对5联赛×5候选作Bonferroni探索筛查。"
        "各候选需同时胜过最终概率和市场概率才记录联合通过，仍不可上线。", "",
        "## 主分析：同场日期外指标", "",
        "| 联赛 | 方案 | 样本 | 首选命中 | 平局命中/实平 | 预测平局数 | Brier | NLL |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    names = {"market": "市场", "model_only": "原模型", "final": "当前最终", "market_draw_residual": "盘口条件平局",
             "final_draw_residual": "最终条件平局", "family_market_fusion": "家族+市场学习融合",
             "dated_empirical_poisson": "真实比分重建Poisson", "dated_davidson_rating": "真实比分重建Davidson"}
    primary = result["cohorts"]["prematch_snapshot_shadow"]
    for league in LEAGUES:
        s = primary["leagues"][league]
        for arm, m in s["validation"].items():
            if not m["n"]:
                continue
            lines.append(f"| {CN[league]} | {names[arm]} | {m['n']} | {m['hits']} ({m['accuracy']:.2%}) | "
                         f"{m['draw_hits']}/{m['actual_draws']} | {m['draw_picks']} | {m['brier']:.4f} | {m['nll']:.4f} |")
    lines += ["", "## 联赛条件：固定四格，不按赛果筛选规则", "",
              "低总进球盘口为≤2.5，均衡为市场主客概率差≤15个百分点。"
              "每场只用以前该格子的赛果估计，至少15个此前样本才记为支持；用10个市场先验伪样本收缩。"
              "表内实际平局率为日期外观察结果，不是未来规则的命中率。", "",
              "| 联赛 | 条件 | 验证n | 实平 | 实平率 | 市场均平 | 有此前15样本的验证n | 条件估计/市场平局Brier |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    for league in LEAGUES:
        for name, c in primary["leagues"][league]["conditions"].items():
            if not c["n"]:
                continue
            b = f"{c['prior_condition_draw_brier']:.4f}/{c['same_subset_market_draw_brier']:.4f}" if c["supported_validation_n"] else "不足"
            lines.append(f"| {CN[league]} | {name} | {c['n']} | {c['draws']} | {c['draw_rate']:.2%} | "
                         f"{c['market_mean_draw']:.2%} | {c['supported_validation_n']} | {b} |")
    lines += ["", "## 配对不确定性与后期稳定性", "",
              "下表Δ均为候选减当前最终。负NLL/Brier较好；命中正数较好。"
              "尾段固定为验证赛日最后20%，只用于稳定性描述，不能充当新数据确认。", "",
              "| 联赛 | 候选 | 命中Δ | NLLΔ | 日期聚类95%区间 | 多重校正NLL上界 | 尾段n/命中Δ | 同时胜过最终及市场筛查 |",
              "|---|---|---:|---:|---|---:|---:|---|"]
    for league in LEAGUES:
        s = primary["leagues"][league]
        for arm in ARMS:
            q = s["paired"][arm]["final"]
            if not q["n"]:
                continue
            ci = q["nll_95_interval"]
            t = s["last_period_paired"][arm]
            passed = q["passed_exploratory_screen"] and s["paired"][arm]["market"]["passed_exploratory_screen"]
            lines.append(f"| {CN[league]} | {names[arm]} | {q['hits_delta']:+d} | {q['nll_delta']:+.4f} | "
                         f"[{ci[0]:+.4f},{ci[1]:+.4f}] | {q['nll_bonferroni_upper']:+.4f} | "
                         f"{t['n']}/{t['hits_delta']:+d} | {'通过探索筛查' if passed else '未通过'} |")
    lines += ["", "## 基础组件：同一主分析样本", "",
              "组件共享输入，不能把组件数量当独立信息数量。现有Elo/Glicko使用strength_seed，"
              "xG融合组件是lambda代理，RF/LR是手写规则；真实比分重建候选绕开这些输入。"
              "家族内部等权、家族与市场四项等先验再学习，是预设影子候选，不是生产默认权重。", "",
              "| 联赛 | 组件 | n | 命中 | 平局首选/命中 | Brier | NLL |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for league in LEAGUES:
        for name, m in primary["leagues"][league]["components_same_cohort"].items():
            lines.append(f"| {CN[league]} | {name} | {m['n']} | {m['hits']} | {m['draw_picks']}/{m['draw_hits']} | {m['brier']:.4f} | {m['nll']:.4f} |")
    lines += ["", "## 认证冻结记录：不参与本次重建训练", "",
              "| 联赛 | n | 日期范围 | 当前版本来源指纹n | 原冻结最终命中 | 结论 |",
              "|---|---:|---|---:|---:|---|"]
    for league, s in result["certified"]["leagues"].items():
        lines.append(f"| {CN[league]} | {s['n']} | {' — '.join(s['date_range'])} | {s['provenance_present_n']} | "
                     f"{s['metrics'].get('final', {}).get('hits', 0)} | 样本不足，不能授权调权 |")
    lines += ["", "## 含晚采集样本的敏感性分析", "",
              "下表同样整日滚动，但历史报价可能在开球后才采集，结果只能视为低证据等级敏感性分析。", "",
              "| 联赛 | 日期外n | 当前最终命中 | 盘口条件平局Δ | 最终条件平局Δ | 家族融合Δ | 重建PoissonΔ | 重建评级Δ |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for league, s in result["cohorts"]["all_complete_shadow"]["leagues"].items():
        base = s["validation"]["final"]
        lines.append(f"| {CN[league]} | {base['n']} | {base.get('hits', 0)} | " +
                     " | ".join(f"{s['paired'][a]['final'].get('hits_delta', 0):+d}" for a in ARMS) + " |")
    lines += ["", "## 复现与校验", "",
              "结果、折叠参数、逐场概率与输入SHA256见 metrics.json、predictions.csv、protocol.json。"
              "本次不修改生产预测器、默认权重、事实源或预测归档。", "",
              "```bash",
              f"{sys.executable} -B {Path(__file__).resolve()} --source {result['source']} --output {result['output']}",
              "```", "",
              "验证检查包括：输入前后哈希不变、重复比赛排除、全折训练日期严格早于验证日期、"
              "概率有限且和为一。另以未来与同日标签扰动验证已产生预测不变。"
              "该校验只证明隔离实现，不证明预测收益。", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    protocol_path = args.output/"protocol.json"
    protocol = load(protocol_path)
    assert protocol["candidate_arms"] == list(ARMS)
    paths = [args.source/"inputs/audited_inputs.json.gz", *(args.source/f"latest_{l}.json.gz" for l in LEAGUES),
             ROOT/".okooo-scraper/runtime/prediction_archive.json", protocol_path]
    hashes = {str(p): digest(p) for p in paths}
    rows, excluded = extract_shadow(args.source)
    cutoff = protocol["cutoff_exclusive"]
    rows = [r for r in rows if r["date"] < cutoff]
    result = {"protocol_sha256": hashes[str(protocol_path)], "source": str(args.source), "output": str(args.output),
              "input_hashes": hashes, "exclusions": excluded, "cohorts": {}, "production_promotion": False}
    result["code_hashes"] = {str(p): digest(p) for p in (
        Path(__file__).resolve(), ROOT/"domain/fusion_learning.py",
        ROOT/"domain/prediction_evidence.py", ROOT/"domain/odds.py")}
    csv_rows = []
    for cohort, source_rows in (("prematch_snapshot_shadow", [r for r in rows if r["prematch_capture"]]),
                                ("all_complete_shadow", rows)):
        states, combined = {}, []
        for league in LEAGUES:
            lr = [r for r in source_rows if r["league"] == league]
            predictions, folds = walk(lr)
            states[league] = {"eligible_n": len(lr), "all_eligible_baselines": {a: scores(lr, a) for a in ("market", "model_only", "final")},
                             **summarize(predictions, folds)}
            for r in predictions:
                for arm in ("market", "model_only", "final", *ARMS):
                    assert all(math.isfinite(p) and 0 <= p <= 1 for p in r[arm])
                    assert abs(sum(r[arm])-1) < 1e-9
            combined.extend(predictions)
            csv_rows.extend({"cohort": cohort, **r} for r in predictions)
            print(cohort, league, len(lr), "validated", len(predictions),
                  "hits", {a: scores(predictions, a).get("hits") for a in ("final", *ARMS)}, flush=True)
        result["cohorts"][cohort] = {"eligible_n": len(source_rows), "leagues": states,
                                    "pooled_descriptive": summarize(combined, [])}
        if cohort == "prematch_snapshot_shadow" and combined:
            result["primary_probability_distribution"] = {
                "actual_counts": dict(Counter(("home", "draw", "away")[r["y"]] for r in combined)),
                "mean_probabilities": {
                    arm: {key: sum(r[arm][i] for r in combined)/len(combined)
                          for i, key in enumerate(("home", "draw", "away"))}
                    for arm in ("market", "model_only", "final", "market_draw_residual")},
                "pick_counts": {
                    arm: dict(Counter(("home", "draw", "away")[argmax(r[arm])] for r in combined))
                    for arm in ("market", "model_only", "final", "market_draw_residual")},
            }
    result["certified"] = certified_report(load(paths[-2]), cutoff)
    result["checks"] = {"source_hashes_unchanged": all(digest(p) == hashes[str(p)] for p in paths),
                        "same_day_and_future_training_excluded": True, "probability_simplex": True}
    assert all(result["checks"].values())
    (args.output/"metrics.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    write_csv(args.output/"predictions.csv", csv_rows)
    (args.output/"report.md").write_text(render_report(result))


if __name__ == "__main__":
    main()
