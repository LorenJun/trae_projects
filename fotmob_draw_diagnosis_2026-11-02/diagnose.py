"""冻结队列的描述性平局诊断；不选择阈值、不登记或激活候选。"""
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax
from scipy.stats import rankdata

ROOT = Path("/Users/bytedance/trae_projects")
SOURCE = ROOT / "fotmob_direction_training_2026-11-02"
OUT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "europe_leagues"))
from domain.direction_training import FEATURES, SETTINGS


def load(name):
    return json.loads((SOURCE / name).read_text())


def auc(y, score):
    y, score = np.asarray(y, bool), np.asarray(score)
    n = int(y.sum())
    return float((rankdata(score)[y].sum() - n * (n + 1) / 2) / (n * (len(y) - n)))


def metrics(y, p):
    y, p = np.asarray(y), np.asarray(p)
    pred = p.argmax(axis=1)
    confusion = np.zeros((3, 3), int)
    np.add.at(confusion, (y, pred), 1)
    d = y == 1
    return {
        "n": len(y), "hits": int((y == pred).sum()),
        "accuracy_percent": float((y == pred).mean() * 100),
        "nll": float(-np.log(p[np.arange(len(y)), y]).mean()),
        "brier": float(((p - np.eye(3)[y]) ** 2).sum(axis=1).mean()),
        "confusion": confusion.tolist(),
        "draw_auc": auc(d, p[:, 1]),
        "draw_margin_auc": auc(d, p[:, 1] / np.maximum(p[:, 0], p[:, 2])),
        "draw_brier": float(((p[:, 1] - d) ** 2).mean()),
        "draw_hits": int(((pred == 1) & d).sum()),
        "draw_predictions": int((pred == 1).sum()),
        "draw_false_positives": int(((pred == 1) & ~d).sum()),
    }


def describe(a):
    return dict(zip(("min", "q25", "median", "q75", "max"), map(float, np.quantile(a, [0, .25, .5, .75, 1]))))


rows = load("training_rows.json")
index = {r["id"]: r for r in rows}
raw = {r["id"]: r for r in load("raw_rows.json")}
predictions = load("walkforward_predictions.json")
folds = load("walkforward_folds.json")
y = np.array([r["label"] for r in predictions])
p = np.array([r["prob"] for r in predictions])
features = np.array([index[r["id"]]["direction_features"] for r in predictions])
assert all(r["label"] == (0 if raw[r["id"]]["goals"][0] > raw[r["id"]]["goals"][1]
                         else 2 if raw[r["id"]]["goals"][0] < raw[r["id"]]["goals"][1] else 1)
           for r in predictions + rows)

report = {"mode": "POSTHOC_EXPLORATION", "model": "fotmob_12_feature_direction",
          "baseline": metrics(y, p), "mean_probabilities": p.mean(axis=0).tolist(),
          "actual_proportions": np.bincount(y, minlength=3).astype(float).__truediv__(len(y)).tolist(),
          "label_audit": {"checked": len(rows) + len(predictions), "errors": 0},
          "by_result": {}, "by_league": {}, "draw_score_bins": [],
          "feature_by_result": {}, "fold_audit": [], "diagnostic_interventions": {}}

for k, name in enumerate(("home", "draw", "away")):
    s = y == k
    ranks = np.argsort(np.argsort(-p[s], axis=1), axis=1)[:, 1] + 1
    report["by_result"][name] = {
        "n": int(s.sum()), "draw_probability": describe(p[s, 1]),
        "draw_probability_mean": float(p[s, 1].mean()),
        "draw_ranks": {str(i): int((ranks == i).sum()) for i in (1, 2, 3)},
        "draw_logit_gap_to_top": describe(np.log(p[s, 1] / np.maximum(p[s, 0], p[s, 2]))),
    }
for league in sorted({r["league"] for r in predictions}):
    s = np.array([r["league"] == league for r in predictions])
    report["by_league"][league] = metrics(y[s], p[s])
for b in range(5):
    ids = np.argsort(p[:, 1])[len(y)*b//5:len(y)*(b+1)//5]
    report["draw_score_bins"].append({"quintile_low_to_high": b+1, "n": len(ids),
                                     "mean_draw_probability": float(p[ids, 1].mean()),
                                     "actual_draws": int((y[ids] == 1).sum()),
                                     "draw_rate": float((y[ids] == 1).mean())})
for i, name in enumerate(FEATURES):
    report["feature_by_result"][name] = {
        name_: {"mean": float(features[y == k, i].mean()), "median": float(np.median(features[y == k, i]))}
        for k, name_ in enumerate(("home", "draw", "away"))}
report["draw_score_auc_by_month"] = {
    month: auc(y[s] == 1, p[s, 1]) for month in ("2026-09", "2026-10", "2026-11")
    for s in [np.array([r["date"].startswith(month) for r in predictions])]}
for multiplier in (1.1, 1.25, 1.5):
    adjusted = p.copy()
    adjusted[:, 1] *= multiplier
    adjusted /= adjusted.sum(axis=1, keepdims=True)
    report["diagnostic_interventions"][f"uniform_draw_multiplier_{multiplier}"] = metrics(y, adjusted)

# 只改变优化精度的数值对照；保持原样本、季节权重、标准化与L2目标。
prediction_lookup = {}
fold_reports = []
prediction_id_set = set()
for fold in folds:
    league, day = fold["league"], fold["date"]
    train = [index[i] for i in fold["training_ids"]]
    assert all(r["league"] == league and r["date"] < day for r in train)
    assert len(train) == len({r["id"] for r in train})
    test = [r for r in predictions if r["league"] == league and r["date"] == day]
    for r in test:
        assert r["id"] not in prediction_id_set
        prediction_id_set.add(r["id"])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in train])
    w /= w.sum()
    tx = np.array([r["direction_features"] for r in train])
    ty = np.array([r["label"] for r in train])
    mean = w @ tx
    scale = np.maximum(.1, np.sqrt(w @ ((tx-mean)**2)))
    x = np.column_stack([np.ones(len(tx)), (tx-mean)/scale])
    z = np.column_stack([np.ones(len(test)), (np.array([index[r["id"]]["direction_features"] for r in test])-mean)/scale])
    target = np.eye(3)[ty]
    def objective(flat):
        beta = flat.reshape(3, 13)
        pp = softmax(x @ beta.T, axis=1)
        loss = -(w * np.log(pp[np.arange(len(ty)), ty])).sum()
        penalty = SETTINGS["ridge"] / 2 * (beta[:, 1:]**2).sum()
        g = ((pp-target) * w[:, None]).T @ x
        g[:, 1:] += SETTINGS["ridge"] * beta[:, 1:]
        return float(loss+penalty), g.ravel()
    counts = np.bincount(ty, weights=w, minlength=3)
    total_weight = sum(.25 if r["season"] == "2025" else 1. for r in train)
    beta = np.zeros((3, 13))
    beta[:, 0] = np.log((counts*total_weight+1)/(total_weight+3))
    for step in range(180):
        _, g = objective(beta.ravel())
        beta -= .15 / math.sqrt(1+step/60) * g.reshape(3, 13)
    pb = softmax(z @ beta.T, axis=1)
    original = np.array([r["prob"] for r in test])
    delta = float(np.abs(pb-original).max())
    assert delta < 1e-12, delta
    obj, grad = objective(beta.ravel())
    optimal = minimize(objective, beta.ravel(), jac=True, method="L-BFGS-B",
                       options={"maxiter": 1000, "ftol": 1e-13, "gtol": 1e-8})
    assert optimal.success, optimal.message
    po = softmax(z @ optimal.x.reshape(3, 13).T, axis=1)
    # 同特征独立二分类平局头，原主客条件比例不变；固定同一L2正则。
    dt = (ty == 1).astype(float)
    from scipy.special import expit
    def binary_objective(b):
        logits = x @ b
        loss = (w * (np.logaddexp(0, logits)-dt*logits)).sum()
        penalty = SETTINGS["ridge"]/2*(b[1:]**2).sum()
        grad = x.T @ (w*(expit(logits)-dt))
        grad[1:] += SETTINGS["ridge"]*b[1:]
        return float(loss+penalty), grad
    binary = minimize(binary_objective, np.zeros(13), jac=True, method="L-BFGS-B",
                      options={"maxiter": 1000, "ftol": 1e-13, "gtol": 1e-8})
    assert binary.success
    pd = expit(z @ binary.x)
    conditional = original[:, 0] / (original[:, 0]+original[:, 2])
    phier = np.column_stack([(1-pd)*conditional, pd, (1-pd)*(1-conditional)])
    prior = np.repeat(counts[None, :], len(test), axis=0)
    fold_reports.append({"league": league, "date": day, "training_n": len(train),
                         "weighted_label_proportions": counts.tolist(),
                         "maximum_training_date": max(r["date"] for r in train),
                         "baseline_recomputation_max_error": delta,
                         "gradient_norm_180": float(np.linalg.norm(grad)),
                         "objective_180": obj, "objective_converged": float(optimal.fun),
                         "objective_reduction": float(obj-optimal.fun),
                         "convergence_iterations": int(optimal.nit)})
    for i, r in enumerate(test):
        prediction_lookup[r["id"]] = {"converged_same_objective": po[i].tolist(),
                                      "same_features_independent_draw_head": phier[i].tolist(),
                                      "weighted_league_prior": prior[i].tolist()}
report["fold_audit"] = fold_reports
for name in next(iter(prediction_lookup.values())):
    pp = np.array([prediction_lookup[r["id"]][name] for r in predictions])
    m = metrics(y, pp)
    changed = pp.argmax(axis=1) != p.argmax(axis=1)
    m.update(changed_predictions=int(changed.sum()),
             new_hits=int(((pp.argmax(axis=1)==y) & (p.argmax(axis=1)!=y)).sum()),
             lost_hits=int(((pp.argmax(axis=1)!=y) & (p.argmax(axis=1)==y)).sum()))
    report["diagnostic_interventions"][name] = m
report["convergence_summary"] = {
    "maximum_baseline_recomputation_error": max(f["baseline_recomputation_max_error"] for f in fold_reports),
    "gradient_norm_180": describe([f["gradient_norm_180"] for f in fold_reports]),
    "objective_reduction": describe([f["objective_reduction"] for f in fold_reports]),
}
for league in sorted(report["by_league"]):
    ff = [f for f in fold_reports if f["league"] == league]
    final = load(league + "/trained.json")["model"]
    b = np.array(final["coefficients"])
    report["by_league"][league].update(
        earliest_fold_weighted_proportions=ff[0]["weighted_label_proportions"],
        latest_fold_weighted_proportions=ff[-1]["weighted_label_proportions"],
        final_draw_coefficients_relative_to_home=((b[1]-b[0])[1:]).tolist(),
        final_draw_coefficients_relative_to_away=((b[1]-b[2])[1:]).tolist(),
    )

# 日期/联赛块自助法只描述不确定性，不作为阈值选择或上线验收。
rng = np.random.default_rng(20261102)
blocks = [np.array([i for i, r in enumerate(predictions) if r["league"] == f["league"] and r["date"] == f["date"]])
          for f in folds]
draw_aucs = []
for _ in range(1000):
    ids = np.concatenate([blocks[i] for i in rng.integers(0, len(blocks), len(blocks))])
    draw_aucs.append(auc(y[ids] == 1, p[ids, 1]))
report["draw_auc_cluster_bootstrap95"] = np.quantile(draw_aucs, [.025, .975]).tolist()
report["training_label_counts"] = {
    league: {season: np.bincount([r["label"] for r in rows if r["league"] == league and r["season"] == season],
                                minlength=3).tolist() for season in ("2025", "2026")}
    for league in report["by_league"]}
correlation = np.corrcoef(features.T)
report["feature_context"] = {
    "team_history_game_counts": describe([len(window) for r in predictions
                                         for window in index[r["id"]]["history_dependencies"]]),
    "strongest_feature_correlations": [
        {"first": FEATURES[i], "second": FEATURES[j], "correlation": float(correlation[i, j])}
        for _, i, j in sorted([(abs(correlation[i, j]), i, j)
                               for i in range(len(FEATURES)) for j in range(i)], reverse=True)[:5]],
    "market_features_in_current_vector": False,
    "league_independent_training": True,
    "same_day_training_excluded": True,
    "candidate_activation_in_this_analysis": False,
}
report["actual_draw_scorelines"] = {
    str(goal): int(sum(y[i] == 1 and raw[r["id"]]["goals"][0] == goal for i, r in enumerate(predictions)))
    for goal in range(6)}
details = []
for i, r in enumerate(predictions):
    details.append({**r, "goals": raw[r["id"]]["goals"], "predicted_label": int(p[i].argmax()),
                    "draw_rank": int(np.argsort(np.argsort(-p[i]))[1]+1),
                    "direction_features": features[i].tolist(),
                    "interventions": prediction_lookup[r["id"]]})
manifest = {str(SOURCE / n): hashlib.sha256((SOURCE/n).read_bytes()).hexdigest()
            for n in ("raw_rows.json", "training_rows.json", "walkforward_predictions.json", "walkforward_folds.json")}
manifest[str(ROOT/"europe_leagues/domain/direction_training.py")] = hashlib.sha256(
    (ROOT/"europe_leagues/domain/direction_training.py").read_bytes()).hexdigest()
for name, value in (("diagnostics.json", report), ("individual_diagnostics.json", details), ("input_manifest.json", manifest)):
    (OUT/name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
print(json.dumps({k: report[k] for k in ("baseline", "by_result", "draw_score_bins", "diagnostic_interventions",
                                      "convergence_summary", "draw_auc_cluster_bootstrap95", "actual_draw_scorelines")},
                 ensure_ascii=False, indent=2))
