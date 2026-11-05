"""真实旧三盘局部类似盘残差；限制维度并保留中性先验及有效样本量。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from scripts.research_change_direction import summarize

SPECS = {f"local_{scope}_k{k}_prior{prior}": (scope, k, prior)
         for scope in ("market", "change") for k in (24, 48, 96) for prior in (12, 36)}
POLICY = {"scope": "postmatch_refetch_research", "production_activation": False,
          "league_independent": True, "same_beijing_day_exclusive": True,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "old_weight": .25, "neighbors_order": "distance_then_native_id",
          "residual_bound": .3, "probability_floor": .01,
          "minimum_effective_neighbors": 8}


def design(r, scope):
    m = r["market_features"]
    base = [m[i] for i in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9)]
    if scope == "market":
        return base
    x = r["change_features"]
    return base+[x[i] for i in (50, 51, 54, 55, 56, 57, 108, 109)]


def fit_predict(past, targets, spec):
    scope, k, prior = spec
    X, T = [np.array([design(r, scope) for r in rows]) for rows in (past, targets)]
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    X, T = imputer.fit_transform(X), imputer.transform(T)
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    residual = np.eye(3)[[r["label"] for r in past]]-np.array([r["arms"]["market"] for r in past])
    output, receipts = [], []
    for r, x in zip(targets, T):
        distance = ((X-x)**2).mean(axis=1)
        selected = sorted(range(len(past)), key=lambda i: (distance[i], past[i]["id"]))[:k]
        width = max(float(np.median(distance[selected])), .01)
        weight = w[selected]*np.exp(-distance[selected]/width)
        mass = weight.sum()
        effective = float(mass**2/(weight@weight))
        correction = (weight[:, None]*residual[selected]).sum(axis=0)/(mass+prior)
        if effective < 8:
            correction *= effective/8
        p = np.maximum(.01, np.array(r["arms"]["market"])+np.clip(correction, -.3, .3))
        output.append((p/p.sum()).tolist())
        receipts.append({"id": r["id"], "neighbor_ids": [past[i]["id"] for i in selected],
                         "distances": distance[selected].tolist(), "weights": weight.tolist(),
                         "effective_neighbors": effective, "residual": correction.tolist()})
    return output, receipts


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    paths = [source/"features.json", source/"predictions.json", Path(__file__)]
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
            scores = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                      for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "neighbors": {n: v[1] for n, v in scores.items()}})
            for j, r in enumerate(targets):
                best = r["arms"]["round13_best"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                for n, (p, _) in scores.items():
                    arms[n] = p[j]
                    pd = p[j][1]
                    cond = np.array(best)[[0, 2]]/sum(np.array(best)[[0, 2]])
                    arms[n+"_old_direction"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                    cond = np.array(p[j])[[0, 2]]/sum(np.array(p[j])[[0, 2]])
                    arms[n+"_old_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "local market change complete", flush=True)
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
