"""真实市场对数概率初值的CatBoost联合变化修正。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import softmax
from catboost import CatBoostClassifier, Pool
from scripts.research_change_three_seasons import load, save
from scripts.research_change_categorical_market_residual import data
from scripts.research_change_direction import summarize

SPECS = {f"log_offset_{scope}": scope for scope in ("numeric", "native_ids")}


def fit_predict(past, targets, scope):
    past = sorted(past, key=lambda r: (r["date"], r["id"]))
    X, cat = data(past, scope)
    T, _ = data(targets, scope)
    offsets = np.log([r["arms"]["market"] for r in past])
    target_offsets = np.log([r["arms"]["market"] for r in targets])
    w = [.25 if r["season"] != "2026" else 1. for r in past]
    model = CatBoostClassifier(iterations=100, depth=4, learning_rate=.025,
        l2_leaf_reg=20., loss_function="MultiClass", boosting_type="Plain",
        has_time=True, random_seed=731, thread_count=1, verbose=False,
        allow_writing_files=False, bootstrap_type="No", nan_mode="Min")
    model.fit(Pool(X, label=[r["label"] for r in past], weight=w,
                   baseline=offsets, cat_features=cat))
    assert list(model.classes_) == [0, 1, 2]
    # Predict raw tree correction without Pool baseline, then add the actual
    # current market explicitly once. This avoids baseline double addition.
    correction = np.asarray(model.predict(Pool(T, cat_features=cat),
                                         prediction_type="RawFormulaVal"))
    correction -= correction.mean(axis=1, keepdims=True)
    return softmax(target_offsets+np.clip(correction, -.75, .75), axis=1).tolist()


def joined_features(source, market):
    native = {r["id"]: r for r in load(source/"features.json")}
    assert len(native) == 3686
    features = []
    for r in load(market/"features.json"):
        n = native[r["id"]]
        assert all(n[k] == r[k] for k in (
            "id", "league", "date", "label", "season", "home_id", "away_id"))
        features.append({**n, "market_features": r["market_features"],
                         "arms": r["arms"], "market_evidence": r["market_evidence"]})
    assert len(features) == 1433
    return features


def run(source, market, incumbent, output):
    import catboost
    assert output.parent.is_dir() and not output.exists()
    features = joined_features(source, market)
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    targets_all = [r for r in features if r["id"] in before]
    assert len(before) == len(targets_all) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in targets_all}):
        for league in sorted({r["league"] for r in targets_all if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in targets_all if r["league"] == league and r["date"] == day]
            outputs = {n: fit_predict(past, targets, spec) for n, spec in SPECS.items()}
            folds.append({"league": league, "date": day,
                          "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(before[r["id"]]["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for n, p in outputs.items():
                    arms[n] = p[j]
                    arms[n+"_incumbent50"] = ((np.array(p[j])+best)/2).tolist()
                rows.append({**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
        print(day, len(rows), "categorical market log offset complete", flush=True)
    policy = {**load(source/"policy.json"), "native_training_rows": 3686,
              "three_market_training_rows": 1433, "library": "catboost",
              "version": catboost.__version__, "loss": "MultiClass",
              "baseline": "log_actual_market_probability",
              "inference_baseline_additions": 1,
              "maximum_centered_logit_correction": .75,
              "boosting_type": "Plain", "has_time": True,
              "iterations": 100, "depth": 4, "learning_rate": .025,
              "l2_leaf_reg": 20., "target_result_consumed": False,
              "categorical_statistics": "training_only"}
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": policy}
    for n, value in (("predictions", rows), ("folds", folds), ("summary", summary),
                     ("specs", SPECS)):
        save(output/(n+".json"), value)
    paths = [source/"features.json", market/"features.json", incumbent/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_categorical_market_residual.py",
             ROOT/"scripts/research_change_three_seasons.py",
             ROOT/"scripts/research_change_compact.py"]
    save(output/"source_hashes.json", {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


def verify(source, market, incumbent, output, window_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(window_receipt)["status"] == "PASS"
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    features = joined_features(source, market)
    fi = {r["id"]: r for r in features}
    predictions = load(output/"predictions.json")
    pi = {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before)
    refits, probes, blends = 0, 0, 0
    probed = set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in features if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past, targets = [fi[k] for k in ids], [fi[k] for k in fold["target_ids"]]
        assert all(r["league"] == fold["league"] and r["date"] == fold["date"] for r in targets)
        for n, spec in SPECS.items():
            ps = fit_predict(past, targets, spec)
            refits += 1
            for r, p in zip(targets, ps):
                saved, original = pi[r["id"]], before[r["id"]]
                assert all(saved[k] == original[k] for k in ("date", "league", "label", "goals"))
                np.testing.assert_allclose(saved["arms"][n], p, atol=1e-10, rtol=0)
                best = np.array(original["arms"]["gate_ridge3.0"])
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"]["market"], r["arms"]["market"], atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"][n+"_incumbent50"],
                                          (np.array(p)+best)/2, atol=1e-12, rtol=0)
                blends += 1
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[80, 90], xg=[30., 40.],
                             process_statistics=[[99.]*8]*2)
                np.testing.assert_allclose(fit_predict(past, changed, spec), ps, atol=1e-10, rtol=0)
                probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "log offset refits verified", flush=True)
    summary = load(output/"summary.json")
    for k, value in summarize(predictions, list(predictions[0]["arms"])).items():
        assert value == summary[k]
    save(receipt, {"status": "PASS", "complete_model_refits": refits,
        "target_inference_probes": probes, "independent_blend_checks": blends,
        "full_market_denominator": 258, "source_window_verification": str(window_receipt),
        "untouched_holdout": False, "production_activation": False})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    for n in ("source", "market", "incumbent", "output", "window-receipt", "receipt"):
        p.add_argument("--"+n)
    a = p.parse_args()
    args = [Path(v).resolve() for v in (a.source, a.market, a.incumbent, a.output)]
    if a.verify:
        verify(*args, Path(a.window_receipt).resolve(), Path(a.receipt).resolve())
    else:
        run(*args)
