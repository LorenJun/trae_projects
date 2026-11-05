"""真实变化特征的有序提升树与原生球队类别对照。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from catboost import CatBoostClassifier, Pool
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_direction import summarize

SPECS = {f"ordered_{scope}_d{depth}": (scope, depth)
         for scope in ("numeric", "native_ids") for depth in (4, 6)}


def data(rows, scope):
    X = [design(r) for r in rows]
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
    w = [.25 if r["season"] != "2026" else 1. for r in past]
    train = Pool(X, label=[r["label"] for r in past], weight=w, cat_features=categorical)
    test = Pool(T, cat_features=categorical)
    model = CatBoostClassifier(iterations=240, depth=depth, learning_rate=.025,
        l2_leaf_reg=10., loss_function="MultiClass", boosting_type="Ordered",
        has_time=True, random_seed=731, thread_count=1, verbose=False,
        allow_writing_files=False, bootstrap_type="No")
    model.fit(train)
    p = np.full((len(T), 3), 1e-12)
    p[:, model.classes_.astype(int)] = model.predict_proba(test)
    return (p/p.sum(axis=1, keepdims=True)).tolist()


def run(source, incumbent, output):
    import catboost
    assert output.parent.is_dir() and not output.exists()
    features = load(source/"features.json")
    fi = {r["id"]: r for r in features}
    before = load(incumbent/"predictions.json")
    assert len(features) == 3686 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            outputs = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                       for n, spec in SPECS.items()}
            folds.append({"league": league, "date": day, "training_ids": [r["id"] for r in past],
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
        print(day, len(rows), "ordered native boosting folds complete", flush=True)
    assert len(rows) == 258
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": {
        **load(source/"policy.json"), "library": "catboost", "version": catboost.__version__,
        "boosting_type": "Ordered", "iterations": 240, "learning_rate": .025,
        "has_time": True, "training_sort": "date_then_immutable_id",
        "categorical_identity": "numeric_native_provider_team_ids_only_no_names",
        "same_day_outer_cutoff": "strictly_excluded_from_training",
        "categorical_stats": "internal_ordered_training_statistics_not_prematch_feature_claim",
        "base_has_market_inputs": False, "no_target_result_inputs": True}}
    for n, v in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", SPECS)):
        save(output/(n+".json"), v)
    paths = [source/"features.json", source/"source_hashes.json",
             incumbent/"predictions.json", Path(__file__), ROOT/"scripts/research_change_three_seasons.py"]
    save(output/"source_hashes.json", {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


def verify(source, incumbent, output, window_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(window_receipt)["status"] == "PASS"
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    features, predictions = load(source/"features.json"), load(output/"predictions.json")
    fi, pi = {r["id"]: r for r in features}, {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before)
    refits, probes, blends, vector_checks = 0, 0, 0, 0
    for r in features:
        for scope in ("numeric", "native_ids"):
            X, cat = data([r], scope)
            assert X[0][:98] == design(r) and len(design(r)) == 98
            if scope == "native_ids":
                assert X[0][-2:] == [r["home_id"], r["away_id"]] and cat == [98, 99]
            else:
                assert cat == [] and len(X[0]) == 98
            changed = {**r, "label": 2, "goals": [80, 90], "xg": [30., 40.],
                       "process_statistics": [[99.]*8]*2, "arms": {"market": [.99, .005, .005]}}
            assert data([changed], scope) == (X, cat)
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
                    r.update(label=2, goals=[80, 90], xg=[30., 40.], process_statistics=[[99.]*8]*2)
                np.testing.assert_allclose(fit_predict(past, changed, spec), ps, atol=1e-10, rtol=0)
                probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "ordered boosting refits verified", flush=True)
    summary = load(output/"summary.json")
    for k, v in summarize(predictions, list(predictions[0]["arms"])).items():
        assert v == summary[k]
    save(receipt, {"status": "PASS", "complete_model_refits": refits,
        "target_inference_probes": probes, "target_vector_field_checks": vector_checks,
        "independent_blend_checks": blends, "source_window_verification": str(window_receipt),
        "full_market_denominator": 258, "untouched_holdout": False, "production_activation": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    for n in ("source", "incumbent", "output", "window-receipt", "receipt"):
        p.add_argument("--"+n)
    a = p.parse_args()
    args = [Path(x).resolve() for x in (a.source, a.incumbent, a.output)]
    if a.verify:
        verify(*args, Path(a.window_receipt).resolve(), Path(a.receipt).resolve())
    else:
        run(*args)
