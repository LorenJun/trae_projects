"""本季完整模型真实OOF的总平局/1:1残差、严格前序收益门控。"""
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
from scipy.special import expit
from scripts.research.research_draw_subtype_optimization import complete, shares, metrics
from scripts.research.research_draw_subtype_features import BASE, LEAGUES
from scripts.research.research_incumbent_residual import save, changes

SPECS = {f"oof_{head}_ridge{ridge}": (head, ridge)
         for head in ("draw", "one_one") for ridge in (3., 12.)}
POLICY = {
    "specs": SPECS, "training": "current_season_actual_round94_oof_before_beijing_day_same_league",
    "minimum_rows": 20, "minimum_positive_negative": 4, "intercept_penalty": 12.,
    "shrinkage_prior": 40, "delta_clip": .35,
    "features": ["baseline_draw", "market_model_draw_logit_gap", "baseline_direction_gap",
                 "recent_goals_gap", "recent_goals_total", "pace_change",
                 "balance_gap_change", "joint_defense_change", "totals_line", "totals_change"],
    "gate": "20_actual_earlier_trained_oof_hits_ge_drawhits_gt_falsealarms_le_nll_le_brier_le",
    "one_one_gate_extra": "one_one_hits_gt",
    "protected": "baseline_top1_draw_including_existing_falsealarms",
    "production_activation": False, "untouched_holdout": False,
    "latest_research_cutoff": "2026-11-01",
}


def logit(p):
    return math.log(p/(1-p))


def design(r):
    b, m, x = r["baseline"], r["market_features"], r["change_features"]
    return [b[1], logit(m[1])-logit(b[1]), abs(math.log(b[0]/b[2])),
            abs(x[54]), x[55], x[55]-x[51], abs(x[54])-abs(x[50]),
            x[3]+x[19], m[8], m[9]]


def usable(r):
    return complete(r) and all(math.isfinite(v) for v in design(r))


def offset(r, head):
    return logit(r["baseline"][1] if head == "draw" else r["baseline"][1]*shares(r)[1])


def objective(beta, X, y, offsets, penalty):
    z = offsets+X@beta
    return (float(np.sum(np.logaddexp(0, z)-y*z)+.5*np.sum(penalty*beta**2)),
            X.T@(expit(z)-y)+penalty*beta)


def fit(rows, head, ridge):
    y = np.array([r["label"] == 1 if head == "draw" else r["goals"] == [1, 1]
                  for r in rows], float)
    count = int(y.sum())
    if len(rows) < 20 or min(count, len(rows)-count) < 4:
        return None, None
    a = np.array([design(r) for r in rows])
    mean, scale = a.mean(axis=0), a.std(axis=0)
    scale[scale < 1e-12] = 1.
    X = np.c_[np.ones(len(rows)), (a-mean)/scale]
    offsets = np.array([offset(r, head) for r in rows])
    penalty = np.r_[12., np.full(a.shape[1], ridge)]
    args = X, y, offsets, penalty
    beta = np.zeros(X.shape[1])
    for _ in range(100):
        value, grad = objective(beta, *args)
        if np.max(np.abs(grad)) < 1e-7:
            break
        p = expit(offsets+X@beta)
        hessian = X.T@((p*(1-p))[:, None]*X)+np.diag(penalty)
        step = np.linalg.solve(hessian, grad)
        rate = 1.
        for _ in range(40):
            candidate = beta-rate*step
            if objective(candidate, *args)[0] <= value+1e-12:
                break
            rate *= .5
        beta = candidate
    assert np.max(np.abs(objective(beta, *args)[1])) < 1e-6
    return {"beta": beta.tolist(), "mean": mean.tolist(), "scale": scale.tolist(),
            "n": len(rows), "positives": count, "training_ids": [r["id"] for r in rows]}, args


def predict(model, r, head, scalar=False):
    b = r["baseline"]
    if model is None or not usable(r) or max(range(3), key=lambda k: b[k]) == 1:
        return b
    v = [1.]+[(x-m)/s for x, m, s in zip(design(r), model["mean"], model["scale"])]
    delta = math.fsum(x*c for x, c in zip(v, model["beta"])) if scalar else float(
        np.array(v)@np.array(model["beta"]))
    delta = max(-.35, min(.35, delta*model["n"]/(model["n"]+40)))
    if scalar:
        odd = math.exp(offset(r, head)+delta)
        p = odd/(1+odd)
    else:
        p = float(expit(offset(r, head)+delta))
    if head == "draw":
        d = p
    else:
        old = b[1]*shares(r)[1]
        d = (b[1]-old+p)/(1-old+p)
    return [(1-d)*b[0]/(b[0]+b[2]), d, (1-d)*b[2]/(b[0]+b[2])]


def gate(past_predictions, name, head):
    evidence = [r for r in past_predictions if r["trained"][name] and r["usable"]]
    enabled = False
    reasons = ["insufficient_prior_trained_predictions"]
    b, c = None, None
    if len(evidence) >= 20:
        b, c = metrics(evidence, BASE), metrics(evidence, name)
        checks = {"accuracy": c["hits"] >= b["hits"],
                  "draw_hits": c["draw_hits"] > b["draw_hits"],
                  "false_alarms": c["draw_false_alarms"] <= b["draw_false_alarms"],
                  "nll": c["nll"] <= b["nll"], "brier": c["brier"] <= b["brier"]}
        if head == "one_one":
            checks["one_one_hits"] = c["one_one_hits"] > b["one_one_hits"]
        reasons = [k for k, passed in checks.items() if not passed]
        enabled = not reasons
    return {"enabled": enabled, "evidence_ids": [r["id"] for r in evidence],
            "n": len(evidence), "failed_checks": reasons, "baseline": b, "candidate": c}


def report(summary, coverage, verification):
    lines = ["# 完整模型OOF平局修正重训练（2026-11-01）", "",
             "本轮实际更换训练对象：仅用本季round94完整模型真实前序OOF概率与"
             "更早北京日赛果拟合残差，旧季市场误差不参与训练。"
             "4组原始候选及对应4组严格前序门控在运行前固定。"
             "1:1 offset使用原平局概率乘赛前Poisson分型占比，不冒称原模型已输出1:1概率。",
             "", "本轮结论：总平局L2=3原始修正为148/258，平局命中9场、误报11场；"
             "1:1排序AUC升至0.6533，但没有增加1:1命中。"
             "两个1:1原始修正均151/258，平局命中8、误报5。"
             "全部前序门控启用0场，保持153/258基准，不是修正获得了153场命中。"
             "本轮没有通过验收的修正模型，不能发布。"
             "直接学习OOF误差纠正了训练对象，但小样本与特征区分度仍不足，"
             "不支持把训练对象不匹配视为漏判的唯一原因。",
             "", "## 命中、误报与概率质量", "",
             "| 方案 | 命中/258 | 平局命中/误报 | 1:1命中/26 | 1:1 AUC | NLL | Brier |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for n, s in summary["overall"].items():
        lines.append(f'| {n} | {s["hits"]} | {s["draw_hits"]}/{s["draw_false_alarms"]} | '
                     f'{s["one_one_hits"]} | {s["one_one_auc"]:.4f} | '
                     f'{s["nll"]:.6f} | {s["brier"]:.6f} |')
    lines += ["", "## 实际训练与门控分母", "",
              "| 原始候选 | 已可训练目标 | 冷启动 | 缺特征 | 门控启用目标 | 实际改变概率 |",
              "|---|---:|---:|---:|---:|---:|"]
    for n, s in coverage.items():
        lines.append(f'| {n} | {s["trained"]} | {s["cold_start"]} | {s["missing"]} | '
                     f'{s["gate_enabled"]} | {s["gated_changed"]} |')
    lines += ["", "门控仅评价此前已真正生成的原始修正预测，不拿本折拟合后的训练集收益作门控证据。"
              "要求已有至少20场已拟合的可用前序预测、总命中不降、平局命中增加、误报不增、"
              "NLL/Brier不差，1:1头还要求1:1命中增加。"
              "未启用不能解释为该修正已验证成功，只表示当前证据不足或质量门失败。",
              "", "## 256场终盘字段完整子集", "",
              "| 方案 | 命中/256 | 平局命中/误报 | NLL | Brier |",
              "|---|---:|---:|---:|---:|"]
    for n, s in summary["complete_256"].items():
        lines.append(f'| {n} | {s["hits"]} | {s["draw_hits"]}/{s["draw_false_alarms"]} | '
                     f'{s["nll"]:.6f} | {s["brier"]:.6f} |')
    lines += ["", "## 当前研究包", "",
              "latest_models.json保存各联赛截至2026-11-01之前的最终重训练参数、训练ID及冷启动状态，"
              "仅为研究包，不写生产模型指针；这些最终参数不用于回算本批258场命中。"
              "预测结果由逐日模型生成，每折均值/方差也只来自严格更早的可用训练行。"
              "缺字段目标保持原基准并单列，不推断原始盘口不存在。"
              "原Top1平局保护包含原误报，主客条件比例保持原模型。", "",
              "训练/验证证据："+json.dumps(verification, ensure_ascii=False)+"。",
              "门控失败原因、逐场得失、各联赛指标与全部源散列保留于JSON。"
              "本队列已多轮观察，未通过未来赛前冻结验收，不自动上线。", ""]
    return "\n".join(lines)


def execute(work, verify):
    out = work/"draw_oof_correction_2026-11-01"
    paths = [work/"change_direction_round139_2026-11-01/features.json",
             work/"change_direction_round139_2026-11-01/predictions.json",
             work/"change_direction_round39_2026-10-31/features.json", Path(__file__),
             ROOT/"scripts/research/research_draw_subtype_optimization.py",
             ROOT/"scripts/research/research_draw_one_one_diagnosis.py",
             work/"draw_oof_correction_method_2026-11-01.md"]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    raw, original, markets = [json.loads(p.read_text()) for p in paths[:3]]
    fi, mi = {r["id"]: r for r in raw}, {r["id"]: r for r in markets}
    data = []
    for r in original:
        f, m = fi[r["id"]], mi[r["id"]]
        assert all(r[k] == f[k] == m[k] for k in ("id", "date", "league", "label", "goals"))
        data.append({**f, "baseline": r["arms"][BASE], "market_features": m["market_features"]})
    assert len(data) == len({r["id"] for r in data}) == 258
    assert all(r["season"] == "2026" for r in data)
    if verify:
        assert hashes == json.loads((out/"source_hashes.json").read_text())
        assert json.loads(json.dumps(POLICY)) == json.loads((out/"policy.json").read_text())
        saved = json.loads((out/"predictions.json").read_text())
        saved_folds = json.loads((out/"folds.json").read_text())
    else:
        assert out.parent.is_dir()
        if out.exists():
            assert out.is_dir() and {p.name for p in out.iterdir()} <= {
                "source_hashes.json", "policy.json", "predictions.json", "folds.json",
                "summary.json", "coverage.json", "latest_models.json", "verification.json",
                "report.md"}
        else:
            out.mkdir()
        save(out/"source_hashes.json", hashes)
        save(out/"policy.json", POLICY)
    rows, folds, probes = [], [], set()
    checks = {"prior_identities": 0, "gate_prior_identities": 0, "target_mutations": 0,
              "scalar_predictions": 0, "gradient_coordinates": 0, "metric_groups": 0}
    for day in sorted({r["date"] for r in data}):
        for l in sorted({r["league"] for r in data if r["date"] == day}):
            past = [r for r in data if r["league"] == l and r["date"] < day and usable(r)]
            previous = [r for r in rows if r["league"] == l and r["date"] < day]
            today = [r for r in data if r["league"] == l and r["date"] == day]
            fold = {"date": day, "league": l, "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in today], "models": {}, "gates": {}}
            checks["prior_identities"] += len(past)
            models, gates = {}, {}
            for n, (head, ridge) in SPECS.items():
                model, args = fit(past, head, ridge)
                models[n] = model
                gates[n] = gate(previous, n, head)
                checks["gate_prior_identities"] += gates[n]["n"]
                fold["models"][n], fold["gates"][n] = model, gates[n]
                if verify and args is not None and (l, n) not in probes:
                    beta = np.linspace(-.01, .01, len(model["beta"]))
                    grad = objective(beta, *args)[1]
                    for k in range(len(beta)):
                        hi, lo = beta.copy(), beta.copy()
                        hi[k] += 1e-5
                        lo[k] -= 1e-5
                        error = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-grad[k])
                        assert error < 1e-6
                        checks["gradient_coordinates"] += 1
                    probes.add((l, n))
            if verify:
                assert fold == saved_folds[len(folds)]
            folds.append(fold)
            for r in today:
                arms, trained, enabled = {BASE: r["baseline"]}, {}, {}
                for n, (head, _) in SPECS.items():
                    p = predict(models[n], r, head)
                    trained[n] = models[n] is not None and usable(r)
                    enabled[n] = gates[n]["enabled"] and trained[n]
                    arms[n], arms[n+"_gated"] = p, p if enabled[n] else r["baseline"]
                    assert abs(sum(p)-1) < 1e-12 and min(p) > 0
                    assert abs(p[0]/p[2]-r["baseline"][0]/r["baseline"][2]) < 1e-12
                    if verify:
                        dirty = copy.deepcopy(r)
                        dirty.update(label=2, goals=[999, 998], xg=[999., 998.],
                                     process_statistics=[[999.]*8]*2)
                        assert p == predict(models[n], dirty, head)
                        assert max(abs(a-b) for a, b in zip(
                            p, predict(models[n], r, head, True))) < 1e-12
                        checks["target_mutations"] += 1
                        checks["scalar_predictions"] += 1
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals",
                                                  "home", "away")},
                             "usable": usable(r), "complete": complete(r), "trained": trained,
                             "gate_enabled": enabled, "arms": arms})
        print(day, len(rows), "verified" if verify else "OOF residual fitted", flush=True)
    names = list(rows[0]["arms"])
    summary = {"overall": {n: metrics(rows, n) for n in names},
               "complete_256": {n: metrics([r for r in rows if r["complete"]], n) for n in names},
               "by_league": {l: {n: metrics([r for r in rows if r["league"] == l], n) for n in names}
                             for l in LEAGUES},
               "changes": {n: changes(rows, n) for n in names}}
    summary["trained_subsets"] = {
        n: {"baseline": metrics([r for r in rows if r["trained"][n]], BASE),
            "raw_correction": metrics([r for r in rows if r["trained"][n]], n)}
        for n in SPECS}
    coverage = {n: {"trained": sum(r["trained"][n] for r in rows),
                    "cold_start": sum(r["usable"] and not r["trained"][n] for r in rows),
                    "missing": sum(not r["usable"] for r in rows),
                    "gate_enabled": sum(r["gate_enabled"][n] for r in rows),
                    "gated_changed": sum(r["arms"][n+"_gated"] != r["arms"][BASE] for r in rows)}
                for n in SPECS}
    latest = {}
    for l in LEAGUES:
        train = [r for r in data if r["league"] == l and
                 r["date"] < POLICY["latest_research_cutoff"] and usable(r)]
        latest[l] = {n: fit(train, head, ridge)[0] for n, (head, ridge) in SPECS.items()}
    if verify:
        assert rows == saved and summary == json.loads((out/"summary.json").read_text())
        assert coverage == json.loads((out/"coverage.json").read_text())
        assert latest == json.loads((out/"latest_models.json").read_text())
        for pool in [rows, [r for r in rows if r["complete"]],
                     *[[r for r in rows if r["league"] == l] for l in LEAGUES]]:
            for n in names:
                s = metrics(pool, n)
                matrix = [[0]*3 for _ in range(3)]
                for r in pool:
                    matrix[r["label"]][max(range(3), key=lambda k: r["arms"][n][k])] += 1
                assert matrix == s["confusion"]
                assert abs(math.fsum(-math.log(r["arms"][n][r["label"]]) for r in pool)/
                           len(pool)-s["nll"]) < 1e-12
                assert abs(math.fsum(math.fsum((r["arms"][n][k]-int(r["label"] == k))**2
                                              for k in range(3)) for r in pool)/
                           len(pool)-s["brier"]) < 1e-12
                checks["metric_groups"] += 1
        for f in folds:
            assert all(fi[i]["date"] < f["date"] and fi[i]["league"] == f["league"]
                       for i in f["training_ids"])
            assert all(fi[i]["date"] < f["date"] and fi[i]["league"] == f["league"]
                       for g in f["gates"].values() for i in g["evidence_ids"])
        save(out/"verification.json", {"status": "PASS", **checks})
        (out/"report.md").write_text(report(summary, coverage, checks))
    else:
        save(out/"predictions.json", rows)
        save(out/"folds.json", folds)
        save(out/"summary.json", summary)
        save(out/"coverage.json", coverage)
        save(out/"latest_models.json", latest)
    print(json.dumps({"overall": summary["overall"], "coverage": coverage}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    execute(args.work.resolve(), args.verify)
