"""真实三盘与统一变化的类别树概率残差，直接优化Brier平方误差。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from catboost import CatBoostRegressor, Pool
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_direction import summarize

SPECS = {f"residual_{scope}_d{depth}": (scope, depth)
         for scope in ("numeric", "native_ids") for depth in (4, 6)}


def data(rows, scope):
    X = [r["market_features"]+design(r) for r in rows]
    categorical = []
    if scope == "native_ids":
        categorical = [len(X[0]), len(X[0])+1]
        X = [v+[r["home_id"], r["away_id"]] for v, r in zip(X, rows)]
    return X, categorical


def fit_predict(past, targets, spec):
    scope, depth = spec
    past = sorted(past, key=lambda r: (r["date"], r["id"]))
    X, categorical = data(past, scope)
    T, tcategorical = data(targets, scope)
    assert categorical == tcategorical
    y = np.eye(3)[[r["label"] for r in past]]-np.array([r["arms"]["market"] for r in past])
    w = [.25 if r["season"] != "2026" else 1. for r in past]
    model = CatBoostRegressor(iterations=120, depth=depth, learning_rate=.035,
        l2_leaf_reg=15., loss_function="MultiRMSE", boosting_type="Plain",
        has_time=True, random_seed=731, thread_count=1, verbose=False,
        allow_writing_files=False, bootstrap_type="No", nan_mode="Min")
    model.fit(Pool(X, label=y, weight=w, cat_features=categorical))
    correction = model.predict(Pool(T, cat_features=categorical))
    correction -= correction.mean(axis=1, keepdims=True)
    p = np.array([r["arms"]["market"] for r in targets])+np.clip(correction, -.2, .2)
    p = np.maximum(p, .01)
    return (p/p.sum(axis=1, keepdims=True)).tolist()


def run(source, market, incumbent, output):
    import catboost
    assert output.parent.is_dir() and not output.exists()
    native = {r["id"]: r for r in load(source/"features.json")}
    market_rows = load(market/"features.json")
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(native) == 3686 and len(market_rows) == 1433 and len(before) == 258
    features = []
    for r in market_rows:
        n = native[r["id"]]
        assert all(n[k] == r[k] for k in ("id", "league", "date", "label", "season", "home_id", "away_id"))
        features.append({**n, "market_features": r["market_features"], "arms": r["arms"],
                         "market_evidence": r["market_evidence"]})
    targets_all = [r for r in features if r["id"] in before]
    assert len(targets_all) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in targets_all}):
        for league in sorted({r["league"] for r in targets_all if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in targets_all if r["league"] == league and r["date"] == day]
            outputs = {n: fit_predict(past, targets, spec) for n, spec in SPECS.items()}
            folds.append({"league": league, "date": day, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(before[r["id"]]["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for n, p in outputs.items():
                    arms[n] = p[j]
                    arms[n+"_incumbent50"] = ((np.array(p[j])+best)/2).tolist()
                rows.append({**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
        print(day, len(rows), "categorical market Brier residual folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": {
        **load(source/"policy.json"), "native_training_rows": 3686, "three_market_training_rows": 1433,
        "catboost_version": catboost.__version__, "loss": "MultiRMSE_truth_minus_market_probability",
        "maximum_additive_probability_correction": .2, "minimum_probability": .01,
        "boosting_type": "Plain", "has_time": True, "iterations": 120,
        "native_id_categorical_statistics": "training_only",
        "target_market_probability_consumed": True, "target_result_consumed": False}}
    for n, v in (("features", features), ("predictions", rows), ("folds", folds),
                 ("summary", summary), ("specs", SPECS)):
        save(output/(n+".json"), v)
    paths = [source/"features.json", market/"features.json", incumbent/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_three_seasons.py"]
    save(output/"source_hashes.json", {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


def verify(source, market, incumbent, output, window_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(window_receipt)["status"] == "PASS"
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    native = {r["id"]: r for r in load(source/"features.json")}
    original_market = {r["id"]: r for r in load(market/"features.json")}
    features, predictions = load(output/"features.json"), load(output/"predictions.json")
    fi, pi = {r["id"]: r for r in features}, {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(fi) == 1433 and len(pi) == len(predictions) == 258 and set(pi) == set(before)
    vector_checks, refits, probes, blends = 0, 0, 0, 0
    for r in features:
        assert r["change_features"] == native[r["id"]]["change_features"]
        assert r["style_features"] == native[r["id"]]["style_features"]
        assert r["market_features"] == original_market[r["id"]]["market_features"]
        assert r["arms"]["market"] == original_market[r["id"]]["arms"]["market"]
        for scope in ("numeric", "native_ids"):
            X, cat = data([r], scope)
            expected = r["market_features"]+design(r)
            if scope == "native_ids":
                expected += [r["home_id"], r["away_id"]]
            # NaN market fields are retained, not converted to fabricated odds.
            for a, b in zip(X[0], expected):
                assert a == b or (isinstance(a, float) and isinstance(b, float)
                                  and np.isnan(a) and np.isnan(b))
            assert cat == ([113, 114] if scope == "native_ids" else [])
            vector_checks += 1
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
                np.testing.assert_allclose(saved["arms"][n+"_incumbent50"],
                                          (np.array(p)+best)/2, atol=1e-12, rtol=0)
                blends += 1
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[80, 90], xg=[30., 40.], process_statistics=[[99.]*8]*2)
                np.testing.assert_allclose(fit_predict(past, changed, spec), ps, atol=1e-10, rtol=0)
                probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "Brier residual refits verified", flush=True)
    summary = load(output/"summary.json")
    for k, v in summarize(predictions, list(predictions[0]["arms"])).items():
        assert v == summary[k]
    save(receipt, {"status": "PASS", "complete_model_refits": refits, "target_inference_probes": probes,
        "independent_joint_vector_checks": vector_checks, "independent_blend_checks": blends,
        "full_market_denominator": 258, "untouched_holdout": False, "production_activation": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    for n in ("source", "market", "incumbent", "output", "window-receipt", "receipt"):
        p.add_argument("--"+n)
    a = p.parse_args()
    args = [Path(x).resolve() for x in (a.source, a.market, a.incumbent, a.output)]
    if a.verify:
        verify(*args, Path(a.window_receipt).resolve(), Path(a.receipt).resolve())
    else:
        run(*args)
