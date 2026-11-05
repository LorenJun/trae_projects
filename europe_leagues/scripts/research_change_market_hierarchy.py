"""完整旧三盘下独立学习平局与非平局方向残差，保留逐日联赛隔离。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from scripts.research_change_compact import compact, draw_design
from scripts.research_change_direction import summarize

SPECS = {f"hierarchy_r{ridge}_w{weight}": (ridge, weight)
         for ridge in (.1, .3, 1., 3.) for weight in (.25, 1.)}
POLICY = {"scope": "postmatch_refetch_research", "production_activation": False,
          "league_independent": True, "same_beijing_day_exclusive": True,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "binary_offset_bound": .75, "draw_design": "symmetric_gap_and_pace",
          "minimum_past_rows": 20}


def design(r, draw):
    m = r["market_features"]
    if draw:
        return [m[1], abs(m[0]-m[2]), abs(m[3]-m[5]), m[4], abs(m[6]),
                abs(m[7]), m[8], m[9], m[11], m[14],
                *draw_design(r["change_features"])]
    return [*m, *compact(r["change_features"]), *r["style_features"]]


def binary(past, targets, spec, draw):
    ridge, old_weight = spec
    train = past if draw else [r for r in past if r["label"] != 1]
    w = np.array([old_weight if r["season"] == "2025" else 1. for r in train])
    X, T = [np.array([design(r, draw) for r in rows]) for rows in (train, targets)]
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = np.c_[np.ones(len(X)), scaler.transform(X)], np.c_[np.ones(len(T)), scaler.transform(T)]
    truth = np.array([r["label"] == (1 if draw else 2) for r in train], dtype=float)

    def offset(rows):
        p = np.array([r["arms"]["market"] for r in rows])
        return np.log(p[:, 1]/(p[:, 0]+p[:, 2])) if draw else np.log(p[:, 2]/p[:, 0])

    o, t = offset(train), offset(targets)
    w /= w.sum()

    def objective(beta):
        z = o+X@beta
        return (w@(np.logaddexp(0, z)-truth*z)+.5*ridge*(beta@beta),
                X.T@(w*(expit(z)-truth))+ridge*beta)

    fitted = minimize(objective, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B")
    assert fitted.success, fitted.message
    return expit(t+np.clip(T@fitted.x, -.75, .75))


def fit_predict(past, targets, spec):
    pd, pa = binary(past, targets, spec, True), binary(past, targets, spec, False)
    return np.c_[(1-pd)*(1-pa), pd, (1-pd)*pa].tolist()


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    paths = [source/"features.json", source/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_compact.py"]
    features, before = [json.loads(p.read_text()) for p in paths[:2]]
    assert len(before) == 258
    fi = {r["id"]: r for r in features}
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            assert len(past) >= 20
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
        print(day, len(rows), "market hierarchy complete", flush=True)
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
