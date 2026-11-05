"""三季变化的加性样条及较深树对照，保留全部目标与过去折。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.preprocessing import StandardScaler, SplineTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from scripts.research_change_three_seasons import load, save, design, POLICY
from scripts.research_change_direction import summarize

SPECS = {"spline003": ("spline", .03), "spline03": ("spline", .3),
         "tree8": ("tree", 8), "tree16": ("tree", 16)}


def fit_predict(past, targets, spec):
    X, T = np.array([design(r) for r in past]), np.array([design(r) for r in targets])
    y = np.array([r["label"] for r in past])
    w = np.array([.25 if r["season"] != "2026" else 1. for r in past])
    kind, strength = spec
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    if kind == "spline":
        transform = SplineTransformer(n_knots=4, degree=2, knots="quantile",
                                      extrapolation="constant", include_bias=False)
        X, T = transform.fit_transform(X), transform.transform(T)
        model = LogisticRegression(C=strength, max_iter=800, random_state=731)
    else:
        model = HistGradientBoostingClassifier(max_iter=120, max_leaf_nodes=strength,
            min_samples_leaf=35, l2_regularization=20., learning_rate=.035,
            early_stopping=False, random_state=731)
    model.fit(X, y, sample_weight=w)
    p = np.full((len(T), 3), 1e-12)
    p[:, model.classes_] = model.predict_proba(T)
    return (p/p.sum(axis=1, keepdims=True)).tolist()


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    features = load(source/"features.json")
    index = {r["id"]: r for r in features}
    before = load(incumbent/"predictions.json")
    assert len(features) == 3474 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            outputs = {n: fit_predict(past, [index[r["id"]] for r in targets], spec)
                       for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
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
                    "id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
        print(day, len(rows), "three-season nonlinear folds complete", flush=True)
    assert len(rows) == 258
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": {
        **POLICY, "spline_knots": "past_only_quantiles_4", "spline_degree": 2,
        "spline_extrapolation": "constant", "tree_minimum_leaf": 35,
        "tree_l2": 20., "feature_rows": len(features)}}
    for n, data in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", SPECS)):
        save(output/(n+".json"), data)
    paths = [source/"features.json", incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_three_seasons.py"]
    save(output/"source_hashes.json", {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


def verify(source, incumbent, output, source_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(source_receipt)["status"] == "PASS"
    for p, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    features, predictions = load(source/"features.json"), load(output/"predictions.json")
    fi, pi = {r["id"]: r for r in features}, {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before)
    refits, probes, blends = 0, 0, 0
    probed = set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in features if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past, targets = [fi[id_] for id_ in ids], [fi[id_] for id_ in fold["target_ids"]]
        for n, spec in SPECS.items():
            ps = fit_predict(past, targets, spec)
            refits += 1
            for r, p in zip(targets, ps):
                saved = pi[r["id"]]
                assert all(saved[k] == before[r["id"]][k] for k in ("label", "date", "league", "goals"))
                np.testing.assert_allclose(saved["arms"][n], p, atol=1e-10, rtol=0)
                best = np.array(before[r["id"]]["arms"]["gate_ridge3.0"])
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                for w in (.25, .5):
                    q = w*np.array(p)+(1-w)*best
                    name = n+"_incumbent"+str(int(100*w))
                    np.testing.assert_allclose(saved["arms"][name], q, atol=1e-12, rtol=0)
                    cond = q[[0, 2]]/q[[0, 2]].sum()
                    np.testing.assert_allclose(saved["arms"][name+"_draw"],
                        [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]], atol=1e-12, rtol=0)
                    blends += 2
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[70, 90], xg=[30., 40.], process_statistics=[[99.]*8]*2)
                np.testing.assert_allclose(fit_predict(past, changed, spec), ps, atol=1e-10, rtol=0)
                probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "nonlinear refits verified", flush=True)
    summary = load(output/"summary.json")
    for k, v in summarize(predictions, list(predictions[0]["arms"])).items():
        assert v == summary[k]
    save(receipt, {"status": "PASS", "complete_model_refits": refits,
        "target_inference_probes": probes, "independent_blend_checks": blends,
        "source_verification": str(source_receipt), "full_market_denominator": 258,
        "untouched_holdout": False, "production_activation": False})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    for n in ("source", "incumbent", "output", "source-receipt", "receipt"):
        p.add_argument("--"+n)
    a = p.parse_args()
    args = [Path(x).resolve() for x in (a.source, a.incumbent, a.output)]
    if a.verify:
        verify(*args, Path(a.source_receipt).resolve(), Path(a.receipt).resolve())
    else:
        run(*args)
