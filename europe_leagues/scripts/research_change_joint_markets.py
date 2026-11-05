"""核验旧三盘与变化特征联合学习，五联赛完整逐日研究。"""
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
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from scripts.research_change_compact import compact
from scripts.research_change_direction import summarize

POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_weight_grid": [.25, 1.], "complete_market_denominator": 258,
          "production_activation": False, "untouched_holdout": False,
          "previously_inspected_cohort": True, "scope": "postmatch_refetch_research",
          "missing_policy": "past_only_median_and_indicator",
          "maximum_logit_correction": .75}
SPECS = {f"offset_{scope}_r{ridge}_w{weight}": ("offset", scope, ridge, weight)
         for scope in ("market", "joint") for ridge in (.3, 1., 3.) for weight in (.25, 1.)}
SPECS.update({"joint_linear01": ("linear", "joint", .01, .25),
              "joint_linear1": ("linear", "joint", .1, .25),
              "joint_tree4": ("tree", "joint", 4, .25),
              "joint_tree8": ("tree", "joint", 8, .25)})


def design(r, scope):
    market = r["market_features"]
    if scope == "market":
        return market
    c = compact(r["change_features"])
    s = r["style_features"]
    # Fixed interactions preserve missing observations; fitted imputation is past only.
    gap = market[0]-market[2]
    return market+c+s+[gap*s[0], gap*s[1], market[8]*s[36],
                        market[1]*s[32], gap*market[6]]


def fit_predict(past, targets, spec):
    kind, scope, strength, old_weight = spec
    X = np.array([design(r, scope) for r in past])
    T = np.array([design(r, scope) for r in targets])
    w = np.array([old_weight if r["season"] == "2025" else 1. for r in past])
    y = np.array([r["label"] for r in past])
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    if kind != "offset":
        if kind == "linear":
            model = LogisticRegression(C=strength, max_iter=600, random_state=731)
        else:
            model = HistGradientBoostingClassifier(
                max_iter=120, max_leaf_nodes=strength, min_samples_leaf=20,
                l2_regularization=10., learning_rate=.035,
                early_stopping=False, random_state=731)
        model.fit(X, y, sample_weight=w)
        p = np.full((len(T), 3), 1e-12)
        p[:, model.classes_] = model.predict_proba(T)
        return (p/p.sum(axis=1, keepdims=True)).tolist()
    X, T = np.c_[np.ones(len(X)), X], np.c_[np.ones(len(T)), T]
    offset = np.log([r["arms"]["market"] for r in past])
    target_offset = np.log([r["arms"]["market"] for r in targets])
    truth, w = np.eye(3)[y], w/w.sum()

    def objective(flat):
        beta = flat.reshape(3, X.shape[1])
        logits = offset+X@beta.T
        p = softmax(logits, axis=1)
        loss = w@(logsumexp(logits, axis=1)-logits[np.arange(len(y)), y])
        grad = ((p-truth)*w[:, None]).T@X+strength*beta
        return loss+.5*strength*np.sum(beta**2), grad.ravel()

    fitted = minimize(objective, np.zeros(3*X.shape[1]), jac=True, method="L-BFGS-B")
    assert fitted.success, fitted.message
    correction = T@fitted.x.reshape(3, X.shape[1]).T
    correction -= correction.mean(axis=1, keepdims=True)
    return softmax(target_offset+np.clip(correction, -.75, .75), axis=1).tolist()


def run(old, source, market_source, output):
    old, source, market_source, output = map(
        lambda p: Path(p).resolve(), (old, source, market_source, output))
    assert output.parent.is_dir() and (not output.exists() or not any(output.iterdir()))
    paths = [old/"features.json", source/"features.json", source/"predictions.json",
             market_source/"predictions.json", old/"source_hashes.json", Path(__file__),
             ROOT/"scripts/research_change_compact.py", ROOT/"scripts/research_change_direction.py"]
    previous, features, before, markets = [json.loads(p.read_text()) for p in paths[:4]]
    fi = {r["id"]: r for r in features}
    mi = {r["id"]: r for r in markets}
    assert len(features) == 1867 and len(before) == len(markets) == 258
    assert {r["id"] for r in before} == set(mi)
    current = []
    for r in before:
        mf = mi[r["id"]]["residual_features"][-15:]
        np.testing.assert_allclose(mf[:3], r["arms"]["market"], atol=1e-10, rtol=0)
        current.append({**fi[r["id"]], "market_features": mf,
                        "arms": {"market": r["arms"]["market"]},
                        "market_evidence": mi[r["id"]]["market_evidence"]})
    eligible = previous+current
    assert len({r["id"] for r in eligible}) == len(eligible)
    output.mkdir(exist_ok=True)
    rows, folds = [], []
    bi = {r["id"]: r for r in before}
    for day in sorted({r["date"] for r in current}):
        for league in sorted({r["league"] for r in current if r["date"] == day}):
            past = [r for r in eligible if r["league"] == league and r["date"] < day]
            targets = [r for r in current if r["league"] == league and r["date"] == day]
            assert len(past) >= 20 and all(r["date"] < day for r in past)
            probs = {n: fit_predict(past, targets, s) for n, s in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                best = bi[r["id"]]["arms"]["style_linear03_blend50_draw"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                for n, ps in probs.items():
                    arms[n] = ps[j]
                    for blend in (.5,):
                        q = blend*np.array(ps[j])+(1-blend)*np.array(arms["market"])
                        arms[n+"_blend50"] = q.tolist()
                    # Isolate direction improvement and draw improvement against the fixed baseline.
                    cond = np.array(ps[j])[[0, 2]]/sum(np.array(ps[j])[[0, 2]])
                    arms[n+"_old_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                    cond = np.array(best)[[0, 2]]/sum(np.array(best)[[0, 2]])
                    pd = ps[j][1]
                    arms[n+"_old_direction"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "joint market change folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "old_market_training_rows": len(previous), "feature_rows": len(eligible)}
    for n, data in (("features", eligible), ("predictions", rows), ("folds", folds),
                    ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(),
                           key=lambda v: v[1]["hits"], reverse=True)[:8], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("old", "source", "market-source", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.old, a.source, a.market_source, a.output)
