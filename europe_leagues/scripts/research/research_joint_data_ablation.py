"""清洗射门及滚动攻防的三轴逐日消融，含截距对照与联合质量门。"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scripts.research import research_joint_score_totals as joint
from scripts.research import research_weak_movement_state as state
from scripts.research import research_league_totals_water as water
from domain import league_score_runtime as score

CLEAN = {
    "calibration_control": [],
    "nonpenalty": ["np_attack_edge", "np_defense_edge", "np_total_ratio"],
    "game_state": ["eleven_attack_edge", "eleven_defense_edge", "eleven_total_ratio",
                   "tied_total_ratio", "tied_fraction"],
    "clean_joint": ["np_attack_edge", "np_defense_edge", "np_total_ratio",
                    "eleven_total_ratio", "tied_fraction"],
}
ROLLING = {
    "calibration_control": [],
    "rolling_total": ["rolling_total_change", "rolling_low_score", "rolling_total_excess",
                      "rolling_support"],
    "rolling_joint": ["rolling_attack_change", "rolling_defense_change",
                      "rolling_total_change", "rolling_venue_edge", "rolling_support"],
}


def total_fit(past, names, alternate=False):
    if len(past) < 20:
        return {"trained": False, "training_ids": [r["id"] for r in past]}
    raw = np.array([[r["values"][k] for k in names] for r in past], float).reshape(len(past), len(names))
    mean, std = raw.mean(0), raw.std(0)
    scale = np.where(std > 1e-4, std, 1.)
    x = np.c_[np.ones(len(past)), np.clip((raw-mean)/scale, -3., 3.)]
    y = np.array([r["total"] for r in past], float)
    offset = np.log([r["base_mean"] for r in past])
    def objective(beta):
        z = offset + x @ beta
        rate = np.exp(z)
        return float(np.mean(rate-y*z)+.5*(beta@beta)), x.T@(rate-y)/len(y)+beta
    options = {"gtol": 1e-9, "maxiter": 500}
    if not alternate:
        options["ftol"] = 1e-15
    fitted = minimize(objective, np.zeros(x.shape[1]), jac=True,
                      method="BFGS" if alternate else "L-BFGS-B", options=options)
    if max(abs(objective(fitted.x)[1])) > 1e-6:
        raise ValueError("joint_total_head_not_converged")
    return {"trained": True, "names": names, "mean": mean.tolist(), "scale": scale.tolist(),
            "beta": fitted.x.tolist(), "shrink": len(past)/(len(past)+40),
            "training_ids": [r["id"] for r in past]}


def fit(past, names, arm, alternate=False):
    return {
        "direction": state.head(past, names, 1., "direction", alternate)
                     if arm != "rolling_total" else {"trained": False, "training_ids": []},
        "draw": state.head(past, names, 1., "draw", alternate)
                if arm != "rolling_total" else {"trained": False, "training_ids": []},
        "total": total_fit(past, names, alternate),
    }


def predict(row, models):
    p = row["base"]
    if not row["eligible"]:
        return list(p), row["base_mean"]
    direction_shift = state.shift(row, models["direction"], .25)
    draw_shift = state.shift(row, models["draw"], .15)
    pd = float(expit(state.logit(p[1])+draw_shift))
    cond = float(expit(math.log(p[0]/p[2])+direction_shift))
    new = [(1-pd)*cond, pd, (1-pd)*(1-cond)]
    total = models["total"]
    if not total["trained"]:
        return new, row["base_mean"]
    x = [1.] + [float(np.clip((row["values"][k]-m)/s, -3, 3))
                for k, m, s in zip(total["names"], total["mean"], total["scale"])]
    shift = float(np.clip(np.dot(x, total["beta"])*total["shrink"], -.15, .15))
    return new, row["base_mean"]*math.exp(shift)


def direction_metrics(rows, arm):
    values = [r["arms"][arm] for r in rows]
    n = len(rows)
    return {"hits": sum(v["direction_hit"] for v in values),
            "draw_hits": sum(v["direction_hit"] and r["label"] == 1 for v, r in zip(values, rows)),
            "draw_false": sum(state.top(v["probabilities"]) == 1 and r["label"] != 1
                              for v, r in zip(values, rows)),
            "nll": sum(v["direction_nll"] for v in values)/n if n else None,
            "brier": sum(v["direction_brier"] for v in values)/n if n else None}


def choose(prior, specs):
    if len(prior) < 30:
        return "baseline"
    dates = sorted({r["date"] for r in prior})
    middle = min(dates[1:], key=lambda d: abs(sum(r["date"] < d for r in prior)-len(prior)/2))
    halves = [[r for r in prior if r["date"] < middle], [r for r in prior if r["date"] >= middle]]
    accepted = []
    for arm in specs:
        ok = True
        for group in (prior, *halves):
            b, c = joint.metrics(group, "baseline"), joint.metrics(group, arm)
            bd, cd = direction_metrics(group, "baseline"), direction_metrics(group, arm)
            active = water.metrics([{"arms": {"active": r["active_totals"]}} for r in group], "active")
            ok &= (all(x >= y for x, y in zip(c["score_hits"], b["score_hits"]))
                   and c["totals_hits"] >= b["totals_hits"]
                   and cd["hits"] >= bd["hits"] and cd["draw_false"] <= bd["draw_false"]
                   and cd["nll"] <= bd["nll"]+1e-12 and cd["brier"] <= bd["brier"]+1e-12
                   and all(c[k] <= b[k]+1e-12 for k in
                           ("score_nll", "score_brier", "totals_nll", "totals_brier"))
                   and c["net_return"] >= b["net_return"]-1e-12)
            ok &= (c["totals_hits"] >= active["hits"]
                   and c["totals_nll"] <= active["nll"]+1e-12
                   and c["totals_brier"] <= active["brier"]+1e-12
                   and c["net_return"] >= active["net_return"]-1e-12)
        b, c = joint.metrics(prior, "baseline"), joint.metrics(prior, arm)
        if ok and (c["score_hits"][2] > b["score_hits"][2] or
                   direction_metrics(prior, arm)["hits"] > direction_metrics(prior, "baseline")["hits"]):
            accepted.append(arm)
    return min(accepted, key=lambda k: (joint.metrics(prior, k)["score_nll"], k)) if accepted else "baseline"


def run(work, out, phase):
    out.mkdir(parents=True, exist_ok=True)
    specs = CLEAN if phase == "clean" else ROLLING
    paths = {
        "rows": work / "league_totals_water_2026-11-03/input_rows.json",
        "market": work / "fotmob_market_score_verified_2026-11-02/training_rows.json",
        "history": work / "fotmob_direction_training_2026-11-02/training_rows.json",
        "direction": work / "league_data_routes_verified_2026-11-02/predictions.json",
        "active_totals": work / "league_totals_water_2026-11-03/predictions.json",
        "features": work / ("clean_shot_history_2026-11-03/input_rows.json" if phase == "clean"
                           else "league_rolling_state_increment_2026-11-02/input_rows.json"),
    }
    hashes = {str(p): joint.sha(p) for p in [*paths.values(), Path(__file__),
               ROOT / "scripts/research/research_joint_score_totals.py",
               ROOT / "scripts/research/research_weak_movement_state.py",
               ROOT / "domain/league_score_runtime.py",
               ROOT / "scripts/research/research_league_totals_water.py"]}
    policy = {"schema": "joint_data_ablation_"+phase+"_v1", "specs": specs,
              "ridge": 1, "minimum_train": 20, "shrink": "n/(n+40)",
              "shift_caps": {"direction": .25, "draw": .15, "total": .15},
              "training": "same_league_strictly_earlier_Beijing_day",
              "baseline": "selected_143_direction_and_selected_score_joint_matrix",
              "totals_reference": "same_score_matrix_baseline_not_independent_runtime_OU",
              "active_totals_comparator": "ES_same_line_water_DE_calibration_others_score_rate_Poisson",
              "calibration_control": "intercept_only_same_eligible_training_queue",
              "selector": "prior_30_actual_OOF_both_date_halves_all_axes_nonworse",
              "model_selection_posthoc": False, "research_history_previously_observed": True,
              "production_activation": False, "sources": hashes}
    joint.dump(out / "policy.json", policy)
    data = {k: joint.read(p) for k, p in paths.items()}
    market = {r["id"]: r for r in data["market"]}
    direction = {r["id"]: r for r in data["direction"]}
    features = {r["id"]: r for r in data["features"]}
    active_totals = {r["id"]: r for r in data["active_totals"]}
    queues, baseline, score_models = [], {}, {}
    for r in data["rows"]:
        m = market[r["id"]]
        key = r["league"], r["date"]
        if key not in score_models:
            score_models[key] = score.fit(*key, data["history"], data["market"])
        p = direction[r["id"]]["arms"]["recommended"]
        q = joint.base_matrix(score_models[key], m["direction_features"], p)
        baseline[r["id"]] = q
        f = features[r["id"]]
        if (f["league"], f["date"], f["goals"]) != (r["league"], r["date"], r["goals"]):
            raise ValueError("joint_feature_target_conflict")
        available = (f["clean_admitted"] if phase == "clean" else
                     r["league"] in ("premier_league", "bundesliga") and f["values"]["rolling_support"] > 0)
        row = copy.deepcopy(r)
        row.update(base=p, base_mean=float(q @ joint.T), label=m["label"],
                   values=f["values"], admitted=available, eligible=available)
        if r["league"] in ("la_liga", "bundesliga"):
            active_arm = "same_line_water" if r["league"] == "la_liga" else "calibration"
            row["active_totals"] = active_totals[r["id"]]["arms"][active_arm]
        else:
            projected = score.project(score_models[key], m["direction_features"], p)
            row["active_totals"] = water.evaluate(r, sum(projected["goal_intensities"].values()))
        queues.append(row)
    records, folds, refit_error, marginal_error = [], [], 0., 0.
    for league in sorted({r["league"] for r in queues}):
        queue = [r for r in queues if r["league"] == league]
        for day in sorted({r["date"] for r in queue}):
            past = [r for r in queue if r["date"] < day and r["eligible"]]
            targets = [r for r in queue if r["date"] == day]
            models = {arm: fit(past, names, arm) for arm, names in specs.items()}
            alternate = {arm: fit(past, names, arm, True) for arm, names in specs.items()}
            # Independent audit of the exact league/day denominator consumed by each head.
            for arm, mm in models.items():
                expected = [r["id"] for r in past]
                if mm["total"]["training_ids"] != expected:
                    raise ValueError("joint_total_training_denominator_conflict")
                for kind in ("direction", "draw"):
                    if arm == "rolling_total":
                        continue
                    expected_ids = [r["id"] for r in past if kind == "draw" or r["label"] != 1]
                    if mm[kind]["training_ids"] != expected_ids:
                        raise ValueError("joint_direction_training_denominator_conflict")
            poisoned = copy.deepcopy(queue)
            for r in poisoned:
                if r["date"] >= day:
                    r["label"], r["total"] = (r["label"]+1) % 3, 99
            poison_past = [r for r in poisoned if r["date"] < day and r["eligible"]]
            if any(fit(poison_past, names, arm) != models[arm] for arm, names in specs.items()):
                raise ValueError("joint_future_label_dependency")
            prior = [r for r in records if r["league"] == league and r["date"] < day]
            selected = choose(prior, specs)
            folds.append({"league": league, "date": day, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets],
                          "prior_selection_ids": [r["id"] for r in prior],
                          "models": models, "selected": selected})
            for r in targets:
                q = baseline[r["id"]]
                arms = {}
                for arm in ("baseline", *specs):
                    if arm == "baseline":
                        p, mean, matrix = r["base"], r["base_mean"], q
                    else:
                        p, mean = predict(r, models[arm])
                        alternate_p, alternate_mean = predict(r, alternate[arm])
                        refit_error = max(refit_error, abs(mean-alternate_mean),
                                          max(abs(x-y) for x, y in zip(p, alternate_p)))
                        matrix = joint.project(q, p, mean)
                    v = joint.evaluate(matrix, r, p)
                    v.update(probabilities=p, direction_hit=int(state.top(p) == r["label"]),
                             direction_nll=-math.log(p[r["label"]]),
                             direction_brier=sum((x-int(k == r["label"]))**2 for k, x in enumerate(p)))
                    marginal_error = max(marginal_error, v["marginal_error"])
                    arms[arm] = v
                arms["selected"] = copy.deepcopy(arms[selected])
                records.append({"id": r["id"], "league": league, "date": day, "label": r["label"],
                                "eligible": r["eligible"], "selected": selected, "arms": arms,
                                "active_totals": r["active_totals"]})
        print("phase", phase, league, "rows", len(queue),
              "usable", sum(r["eligible"] for r in queue), flush=True)
    if len(records) != 250 or len({r["id"] for r in records}) != 250:
        raise ValueError("joint_complete_target_denominator_conflict")
    if refit_error > 2e-6 or marginal_error > 1e-12:
        raise ValueError("joint_head_independent_refit_conflict")
    groups = {"all": records}
    groups.update({l: [r for r in records if r["league"] == l]
                   for l in sorted({r["league"] for r in records})})
    summary = {}
    for group, rr in groups.items():
        summary[group] = {a: joint.metrics(rr, a) | {"direction": direction_metrics(rr, a)}
                          for a in ("baseline", *specs, "selected")}
    paired = {}
    for a in specs:
        paired[a] = {}
        for key in ("direction_hit", "totals_hit"):
            gained = [r["id"] for r in records if r["arms"][a][key] > r["arms"]["baseline"][key]]
            lost = [r["id"] for r in records if r["arms"][a][key] < r["arms"]["baseline"][key]]
            paired[a][key] = {"gained": gained, "lost": lost, "net": len(gained)-len(lost)}
        for k in range(3):
            gained = [r["id"] for r in records if r["arms"][a]["score_hits"][k] > r["arms"]["baseline"]["score_hits"][k]]
            lost = [r["id"] for r in records if r["arms"][a]["score_hits"][k] < r["arms"]["baseline"]["score_hits"][k]]
            paired[a][f"top{k+1}"] = {"gained": gained, "lost": lost, "net": len(gained)-len(lost)}
    for path, value in hashes.items():
        if joint.sha(path) != value:
            raise ValueError("joint_data_source_changed:" + path)
    joint.dump(out / "input_rows.json", queues)
    joint.dump(out / "predictions.json", records)
    joint.dump(out / "folds.json", folds)
    joint.dump(out / "summary.json", {"groups": summary, "paired": paired})
    active_summary = {g: water.metrics(
        [{"arms": {"active": r["active_totals"]}} for r in rr], "active") for g, rr in groups.items()}
    joint.dump(out / "active_totals_comparison.json", active_summary)
    joint.dump(out / "verification.json", {
        "status": "PASS", "targets": 250, "folds": len(folds),
        "independent_optimizer_max_error": refit_error, "maximum_marginal_error": marginal_error,
        "same_day_future_label_poison": True, "full_denominator_checked": True,
        "production_activated": False})
    lines = [f"# {'射门与比赛状态' if phase == 'clean' else '英超德甲滚动攻防'}三轴消融", "",
             "250场真实三盘共同分母；7场盘口时点不合格另见原大小球研究拒绝记录。",
             "训练、标准化、收缩和选择均限同联赛严格前日；完整保留缺窗口目标，"
             "缺信息时保留原概率，不零填特征。",
             "方向基线为当前143/257固定路由的实际OOF，比分为已选联赛配方。"
             "本实验大小球基线从该比分矩阵派生，与独立自动大小球轴不是同一口径。",
             "现行独立大小球轴另列比较；前日联合选择也要求相对现行大小球不退化。",
             "截距对照检验改善是否仅来自再校准；固定分支成绩是历史研究，"
             "selected用此前OOF三轴不退化门，不构成新比赛验收。", "",
             "| 分组/方案 | 方向命中 | Top1/2/3 | 比分NLL | 大小球命中 | 大小球NLL |",
             "|---|---|---|---|---|---|"]
    for group, table in summary.items():
        if phase == "rolling" and group not in ("all", "premier_league", "bundesliga"):
            continue
        for a, m in table.items():
            lines.append(f"| {group}/{a} | {m['direction']['hits']}/{m['rows']} | "
                         f"{'/'.join(map(str,m['score_hits']))} | {m['score_nll']:.6f} | "
                         f"{m['totals_hits']}/{m['nonpush']} | {m['totals_nll']:.6f} |")
    lines += ["", "BFGS独立复拟合、目标/同日/未来标签污染、全部训练ID和完整分母通过。",
              "[方法与源指纹](policy.json)、[窗口](input_rows.json)、[逐场](predictions.json)、"
              "[新增/丢失](summary.json)、[参数与折](folds.json)、[核验](verification.json)。",
              "[当前独立大小球轴对照](active_totals_comparison.json)。",
              "固定历史来源包含赛后补抓，不倒签赛前时点；自动模型未切换。", ""]
    (out / "report.md").write_text("\n".join(lines))
    print(json.dumps({"phase": phase, "all": summary["all"]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("clean", "rolling"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(ROOT.parent, args.output.resolve(), args.phase)
