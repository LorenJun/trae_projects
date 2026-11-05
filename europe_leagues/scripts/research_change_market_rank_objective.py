"""直接优化平滑Top1效用，训练和推理一致限制市场残差幅度。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from scripts.research_change_joint_markets import design
from scripts.research_change_direction import summarize

SPECS = {f"rank_{scope}_t{temperature}_r{ridge}": (scope, temperature, ridge)
         for scope in ("market", "joint") for temperature in (.15, .35)
         for ridge in (.1, 1.)}
POLICY = {"scope": "postmatch_refetch_research", "production_activation": False,
          "league_independent": True, "same_beijing_day_exclusive": True,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "old_weight": .25, "nll_regularization": .1,
          "training_and_inference_bound": ".75*tanh(raw/.75)",
          "fixed_zero_initialization": True, "nonconvex_objective": True}


def objective(flat, X, offset, y, w, temperature, ridge):
    beta = flat.reshape(3, X.shape[1])
    raw = X@beta.T
    bounded = np.tanh(raw/.75)
    z = offset+.75*bounded
    p, q = softmax(z, axis=1), softmax(z/temperature, axis=1)
    truth = np.eye(3)[y]
    reward = q[np.arange(len(y)), y]
    loss = -w@reward+.1*w@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
    derivative = reward[:, None]*(q-truth)/temperature+.1*(p-truth)
    grad = (derivative*w[:, None]*(1-bounded**2)).T@X+ridge*beta
    return loss+.5*ridge*np.sum(beta**2), grad.ravel()


def fit_predict(past, targets, spec):
    scope, temperature, ridge = spec
    X, T = [np.array([design(r, scope) for r in rows]) for rows in (past, targets)]
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = np.c_[np.ones(len(X)), scaler.transform(X)], np.c_[np.ones(len(T)), scaler.transform(T)]
    offset, target_offset = [np.log([r["arms"]["market"] for r in rows])
                             for rows in (past, targets)]
    y, w = np.array([r["label"] for r in past]), w/w.sum()
    fitted = minimize(objective, np.zeros(3*X.shape[1]),
                      args=(X, offset, y, w, temperature, ridge), jac=True,
                      method="L-BFGS-B", options={"maxiter": 500})
    assert fitted.success, fitted.message
    correction = .75*np.tanh((T@fitted.x.reshape(3, X.shape[1]).T)/.75)
    return softmax(target_offset+correction, axis=1).tolist()


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    paths = [source/"features.json", source/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_joint_markets.py",
             ROOT/"scripts/research_change_compact.py"]
    features, before = [json.loads(p.read_text()) for p in paths[:2]]
    assert len(features) == 1433 and len(before) == 258
    fi = {r["id"]: r for r in features}
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            ps = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                  for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                best = r["arms"]["round13_best"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                for n, p in ps.items():
                    arms[n] = p[j]
                    arms[n+"_blend50"] = (.5*np.array(p[j])+.5*np.array(arms["market"])).tolist()
                    pd = p[j][1]
                    cond = np.array(best)[[0, 2]]/sum(np.array(best)[[0, 2]])
                    arms[n+"_old_direction"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                    cond = np.array(p[j])[[0, 2]]/sum(np.array(p[j])[[0, 2]])
                    arms[n+"_old_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "bounded rank objective complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "feature_rows": len(features)}
    for n, data in (("predictions", rows), ("folds", folds), ("summary", summary),
                    ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(),
                           key=lambda item: item[1]["hits"], reverse=True)[:5], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.source, a.output)
