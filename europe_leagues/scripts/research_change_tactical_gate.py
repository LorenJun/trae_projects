"""新战术候选对既有组合的预测分歧，仅用更早新季误差学习。"""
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
from scripts.research_change_direction import summarize

CANDIDATES = {"tactical_joint": ("49", "tactical_joint_r3.0"),
              "tactical_sensitive": ("49", "tactical_joint_r0.3"),
              "tactical_hierarchy": ("50", "tactical_hierarchy_direction0.3_draw0.3"),
              "tactical_kernel": ("52", "tactical_kernel_market_c3.0")}
SPECS = {f"tactical_gate_{scope}_r{ridge}": (scope, ridge)
         for scope in ("probability", "state") for ridge in (.3, 3.)}
POLICY = {"scope": "postmatch_refetch_research", "league_independent": True,
          "same_beijing_day_exclusive": True, "minimum_earlier_oof": 20,
          "cold_start": "unchanged_round22_baseline", "production_activation": False,
          "previously_inspected_cohort": True, "untouched_holdout": False}


def design(row, scope):
    base = np.array(row["probs"]["incumbent"])
    values = base.tolist()+[float(base.max()), float(abs(base[0]-base[2]))]
    for name in CANDIDATES:
        p = np.array(row["probs"][name])
        values += np.log(p/base).tolist()+[float(p.argmax() != base.argmax())]
    if scope == "state":
        selected = [0, 5, 6, 8, 12, 17, 24, 25, 31, 32]
        values += [row["tactical_features"][i] for i in selected]
        values += [row["tactical_features"][i+39] for i in selected]
    return values


def fit_predict(past, targets, spec):
    scope, ridge = spec
    if len(past) < 20:
        return np.array([r["probs"]["incumbent"] for r in targets])
    X, T = [np.array([design(r, scope) for r in rs]) for rs in (past, targets)]
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    scaler = StandardScaler().fit(X)
    X, T = np.c_[np.ones(len(X)), scaler.transform(X)], np.c_[np.ones(len(T)), scaler.transform(T)]
    y = np.array([r["label"] for r in past])
    offsets = np.log([r["probs"]["incumbent"] for r in past])
    target_offsets = np.log([r["probs"]["incumbent"] for r in targets])
    truth = np.eye(3)[y]
    def loss(flat):
        beta = flat.reshape(3, X.shape[1])
        z = offsets+X@beta.T
        value = np.mean(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
        grad = (softmax(z, axis=1)-truth).T@X/len(y)+ridge*beta
        return value+.5*ridge*np.sum(beta*beta), grad.ravel()
    fitted = minimize(loss, np.zeros(3*X.shape[1]), jac=True, method="L-BFGS-B")
    assert fitted.success
    delta = T@fitted.x.reshape(3, X.shape[1]).T
    delta -= delta.mean(axis=1, keepdims=True)
    return softmax(target_offsets+np.clip(delta, -.6, .6), axis=1)


def run(root, output):
    assert output.parent.is_dir() and not output.exists()
    paths = {n: root/f"change_direction_round{n}_2026-10-31/predictions.json" for n in ("22", "49", "50", "52")}
    indexed = {n: {r["id"]: r for r in json.loads(p.read_text())} for n, p in paths.items()}
    features_path = root/"change_direction_round49_2026-10-31/features.json"
    fi = {r["id"]: r for r in json.loads(features_path.read_text())}
    assert all(len(v) == 258 and set(v) == set(indexed["22"]) for v in indexed.values())
    rows = []
    for r in indexed["22"].values():
        assert all(all(v[r["id"]][k] == r[k] for k in ("date", "league", "label", "goals")) for v in indexed.values())
        probs = {"incumbent": r["arms"]["gate_ridge3.0"]}
        probs.update({n: indexed[i][r["id"]]["arms"][arm] for n, (i, arm) in CANDIDATES.items()})
        rows.append({**r, "probs": probs, "tactical_features": fi[r["id"]]["tactical_features"]})
    output.mkdir()
    results, folds = [], []
    for day in sorted({r["date"] for r in rows}):
        for league in sorted({r["league"] for r in rows if r["date"] == day}):
            past = [r for r in rows if r["league"] == league and r["date"] < day]
            targets = [r for r in rows if r["league"] == league and r["date"] == day]
            ps = {n: fit_predict(past, targets, spec) for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "learned": len(past) >= 20})
            for j, r in enumerate(targets):
                arms = {"market": r["arms"]["market"], "round22_best": r["probs"]["incumbent"]}
                for name, p in ps.items():
                    arms[name] = p[j].tolist()
                    base = np.array(r["probs"]["incumbent"])
                    arms[name+"_blend50"] = ((p[j]+base)/2).tolist()
                results.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                                "arms": arms})
        print(day, len(results), "tactical disagreement gate complete", flush=True)
    summary = {**summarize(results, list(results[0]["arms"])), "policy": POLICY}
    for name, data in (("features", rows), ("predictions", results), ("folds", folds), ("summary", summary),
                       ("specs", SPECS)):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2))
    all_paths = list(paths.values())+[features_path, Path(__file__)]
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in all_paths}, indent=2))
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"], reverse=True)[:6], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(Path(a.root).resolve(), Path(a.output).resolve())
