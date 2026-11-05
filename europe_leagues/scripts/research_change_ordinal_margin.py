"""统一窗口变化学习有序净胜球，再汇总胜平负概率。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_direction import summarize

SPECS = {"ordinal_r01": ("ordinal", .1), "ordinal_r1": ("ordinal", 1.),
         "margin_bins_c003": ("bins", .03), "margin_bins_c03": ("bins", .3)}


def probabilities(X, beta, thresholds):
    cumulative = expit(thresholds[None, :]-X@beta[:, None])
    p = np.diff(np.c_[np.zeros(len(X)), cumulative, np.ones(len(X))], axis=1)
    return np.maximum(p, 1e-12)


def fit_predict(past, targets, spec):
    X, T = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
    w = np.array([.25 if r["season"] != "2026" else 1. for r in past])
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    y = np.array([min(3, max(-3, r["goals"][0]-r["goals"][1]))+3 for r in past])
    kind, strength = spec
    if kind == "bins":
        model = LogisticRegression(C=strength, max_iter=800, random_state=731)
        model.fit(X, y, sample_weight=w)
        p = np.full((len(T), 7), 1e-12)
        p[:, model.classes_] = model.predict_proba(T)
        p /= p.sum(axis=1, keepdims=True)
    else:
        w = w/w.sum()
        f = X.shape[1]
        cdf = np.clip(np.cumsum(np.bincount(y, weights=w, minlength=7))[:-1], .001, .999)
        initial_thresholds = np.log(cdf/(1-cdf))
        initial = np.r_[np.zeros(f), initial_thresholds]
        def objective(params):
            beta, thresholds = params[:f], params[f:]
            s = expit(thresholds[None, :]-X@beta[:, None])
            p = np.maximum(np.diff(np.c_[np.zeros(len(X)), s, np.ones(len(X))], axis=1), 1e-12)
            chosen = p[np.arange(len(y)), y]
            loss = -w@np.log(chosen)+.5*strength*np.sum(beta*beta)
            derivative = s*(1-s)
            # d log p_y / d eta uses upper minus lower cumulative derivatives.
            up = np.where(y < 6, derivative[np.arange(len(y)), np.minimum(y, 5)], 0.)
            low = np.where(y > 0, derivative[np.arange(len(y)), np.maximum(y-1, 0)], 0.)
            grad_beta = X.T@(w*(up-low)/chosen)+strength*beta
            grad_threshold = np.zeros(6)
            for k in range(6):
                grad_threshold[k] = -np.sum(w*(y == k)*derivative[:, k]/chosen)
                grad_threshold[k] += np.sum(w*(y == k+1)*derivative[:, k]/chosen)
            return loss, np.r_[grad_beta, grad_threshold]
        def constraint(params):
            return np.diff(params[f:])-.02
        jac_constraint = np.zeros((5, f+6))
        for k in range(5):
            jac_constraint[k, f+k] = -1
            jac_constraint[k, f+k+1] = 1
        result = minimize(objective, initial, jac=True, method="SLSQP",
            constraints={"type": "ineq", "fun": constraint, "jac": lambda _: jac_constraint},
            options={"maxiter": 300, "ftol": 1e-9})
        assert result.success, result.message
        assert min(np.diff(result.x[f:])) >= .02-1e-8
        p = probabilities(T, result.x[:f], result.x[f:])
        p /= p.sum(axis=1, keepdims=True)
    return np.c_[p[:, 4:].sum(axis=1), p[:, 3], p[:, :3].sum(axis=1)].tolist()


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    features = load(source/"features.json")
    fi = {r["id"]: r for r in features}
    before = load(incumbent/"predictions.json")
    assert len(features) == 3474 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            outputs = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                       for n, spec in SPECS.items()}
            folds.append({"league": league, "date": day,
                          "training_ids": [r["id"] for r in past], "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for n, p in outputs.items():
                    arms[n] = p[j]
                    for w in (.25, .5):
                        q = w*np.array(p[j])+(1-w)*best
                        name = n+"_incumbent"+str(int(100*w))
                        arms[name] = q.tolist()
                        cond = q[[0, 2]]/q[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "ordinal goal-margin folds complete", flush=True)
    assert len(rows) == 258
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": {
        **load(source/"policy.json"), "goal_margin_bins": [-3, -2, -1, 0, 1, 2, 3],
        "tail_bins": "clipped_not_exact_score_distribution", "minimum_threshold_gap": .02,
        "ordinal_model": "proportional_odds_logistic", "target_goal_fields_consumed": False}}
    for n, v in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", SPECS)):
        save(output/(n+".json"), v)
    paths = [source/"features.json", source/"source_hashes.json", incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_three_seasons.py"]
    save(output/"source_hashes.json", {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "incumbent", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(*[Path(x).resolve() for x in (a.source, a.incumbent, a.output)])
