"""真实三盘初值与更早逐场变化的有界残差，训练推理使用同一变换。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp, softmax
from sklearn.preprocessing import StandardScaler
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_direction import summarize
from scripts.research_change_categorical_log_offset import joined_features

SPECS = {f"trajectory_offset_{scope}_ridge{ridge}": (scope, ridge)
         for scope in ("sequence", "joint") for ridge in (1., 3.)}
BOUND = .75


def features(row, scope):
    result = row["market_features"]+row["trajectory_features"]
    return result+design(row) if scope == "joint" else result


def prepare(past, targets, scope):
    X = np.array([features(r, scope) for r in past])
    T = np.array([features(r, scope) for r in targets])
    mx, mt = np.isnan(X), np.isnan(T)
    medians = [float(np.median(X[~mx[:, j], j])) if (~mx[:, j]).any() else 0.
               for j in range(X.shape[1])]
    X, T = np.where(mx, medians, X), np.where(mt, medians, T)
    weights = np.array([.25 if r["season"] != "2026" else 1. for r in past])
    scaler = StandardScaler().fit(X, sample_weight=weights)
    return (np.column_stack([np.ones(len(X)), scaler.transform(X), mx]),
            np.column_stack([np.ones(len(T)), scaler.transform(T), mt]), weights)


def objective(flat, X, offsets, labels, weights, ridge):
    beta = flat.reshape(3, X.shape[1])
    raw = X@beta.T
    raw -= raw.mean(axis=1, keepdims=True)
    transformed = np.tanh(raw/BOUND)
    logits = offsets+BOUND*transformed
    loss = np.average(logsumexp(logits, axis=1)-logits[np.arange(len(X)), labels],
                      weights=weights)+.5*ridge*np.square(beta).sum()
    residual = (softmax(logits, axis=1)-np.eye(3)[labels])*(1-transformed**2)
    residual -= residual.mean(axis=1, keepdims=True)
    gradient = (residual*weights[:, None]).T@X/weights.sum()+ridge*beta
    return float(loss), gradient.ravel()


def fit_predict(past, targets, spec):
    scope, ridge = spec
    X, T, weights = prepare(past, targets, scope)
    offsets = np.log([r["arms"]["market"] for r in past])
    target_offsets = np.log([r["arms"]["market"] for r in targets])
    labels = np.array([r["label"] for r in past])
    fit = minimize(objective, np.zeros(3*X.shape[1]),
                   args=(X, offsets, labels, weights, ridge), jac=True,
                   method="L-BFGS-B", options={"maxiter": 250, "ftol": 1e-12, "gtol": 1e-7})
    assert fit.success, fit.message
    raw = T@fit.x.reshape(3, X.shape[1]).T
    raw -= raw.mean(axis=1, keepdims=True)
    return softmax(target_offsets+BOUND*np.tanh(raw/BOUND), axis=1).tolist()


def run(source, market, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    rows_in = joined_features(source, market)
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    target_all = [r for r in rows_in if r["id"] in before]
    assert len(target_all) == len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in target_all}):
        for league in sorted({r["league"] for r in target_all if r["date"] == day}):
            past = [r for r in rows_in if r["league"] == league and r["date"] < day]
            targets = [r for r in target_all if r["league"] == league and r["date"] == day]
            results = {name: fit_predict(past, targets, spec) for name, spec in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(before[r["id"]]["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for name, p in results.items():
                    arms[name] = p[j]
                    arms[name+"_incumbent50"] = ((np.array(p[j])+best)/2).tolist()
                    conditional = best[[0, 2]]/best[[0, 2]].sum()
                    pd = p[j][1]
                    arms[name+"_incumbent_direction"] = [
                        (1-pd)*conditional[0], pd, (1-pd)*conditional[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
        print(day, len(rows), "trajectory market offset complete", flush=True)
    policy = {"league_independent": True, "same_beijing_day_exclusive": True,
              "native_rows": 3686, "actual_market_training_rows": 1433,
              "full_market_denominator": 258, "old_weight": .25,
              "maximum_logit_correction": BOUND,
              "training_inference_bound": "same_centered_tanh_transformation",
              "missing_fields": "past_medians_with_explicit_masks",
              "target_result_consumed": False,
              "scope": "previously_inspected_research",
              "untouched_holdout": False, "production_activation": False}
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": policy}
    for name, value in (("predictions", rows), ("folds", folds), ("summary", summary),
                        ("specs", SPECS)):
        save(output/(name+".json"), value)
    paths = [source/"features.json", source/"source_hashes.json", market/"features.json",
             incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_categorical_log_offset.py",
             ROOT/"scripts/research_change_three_seasons.py",
             ROOT/"scripts/research_change_compact.py",
             ROOT/"scripts/research_change_direction.py"]
    save(output/"source_hashes.json", {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


def verify(source, market, incumbent, output, sequence_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(sequence_receipt)["status"] == "PASS"
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    rows_in = joined_features(source, market)
    fi = {r["id"]: r for r in rows_in}
    predictions = load(output/"predictions.json")
    pi = {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before)
    refits, probes, blends, gradient_checks, max_gradient_error = 0, 0, 0, 0, 0.
    probed = set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in rows_in
               if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past = [fi[k] for k in ids]
        targets = [fi[k] for k in fold["target_ids"]]
        assert all(r["league"] == fold["league"] and r["date"] == fold["date"] for r in targets)
        for name, spec in SPECS.items():
            ps = fit_predict(past, targets, spec)
            refits += 1
            for r, p in zip(targets, ps):
                saved, original = pi[r["id"]], before[r["id"]]
                assert all(saved[k] == original[k] == r[k] for k in ("date", "league", "label", "goals"))
                np.testing.assert_allclose(saved["arms"][name], p, atol=1e-12, rtol=0)
                best = np.array(original["arms"]["gate_ridge3.0"])
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"]["market"], r["arms"]["market"], atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"][name+"_incumbent50"],
                                          (np.array(p)+best)/2, atol=1e-12, rtol=0)
                conditional = best[[0, 2]]/best[[0, 2]].sum()
                np.testing.assert_allclose(saved["arms"][name+"_incumbent_direction"],
                    [(1-p[1])*conditional[0], p[1], (1-p[1])*conditional[1]], atol=1e-12, rtol=0)
                blends += 2
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[80, 90], xg=[30., 40.],
                             process_statistics=[[99.]*8]*2, season="1900")
                np.testing.assert_allclose(fit_predict(past, changed, spec), ps, atol=1e-12, rtol=0)
                probes += 1
                X, _, weights = prepare(past, targets, spec[0])
                labels = np.array([r["label"] for r in past])
                offsets = np.log([r["arms"]["market"] for r in past])
                beta = np.random.default_rng(731).normal(0, .005, 3*X.shape[1])
                args = (X, offsets, labels, weights, spec[1])
                _, grad = objective(beta, *args)
                for index in (0, X.shape[1]+3, 2*X.shape[1]+7):
                    high, low = beta.copy(), beta.copy()
                    high[index] += 1e-6
                    low[index] -= 1e-6
                    numerical = (objective(high, *args)[0]-objective(low, *args)[0])/2e-6
                    error = abs(numerical-grad[index])
                    assert error < 1e-6, error
                    max_gradient_error = max(max_gradient_error, error)
                    gradient_checks += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "trajectory offset refits verified", flush=True)
    summary = load(output/"summary.json")
    for name, value in summarize(predictions, list(predictions[0]["arms"])).items():
        assert value == summary[name]
    save(receipt, {"status": "PASS", "complete_model_refits": refits,
                  "target_inference_probes": probes, "independent_blend_checks": blends,
                  "finite_difference_gradient_coordinates": gradient_checks,
                  "maximum_gradient_error": max_gradient_error,
                  "sequence_source_verification": str(sequence_receipt),
                  "full_market_denominator": 258,
                  "production_activation": False, "untouched_holdout": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "market", "incumbent", "output", "sequence-receipt", "receipt"):
        parser.add_argument("--"+name)
    args = parser.parse_args()
    paths = [Path(value).resolve() for value in (
        args.source, args.market, args.incumbent, args.output)]
    if args.verify:
        verify(*paths, Path(args.sequence_receipt).resolve(), Path(args.receipt).resolve())
    else:
        run(*paths)
