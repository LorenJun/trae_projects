"""第138轮58/122维匹配独立联赛凸分类与完整重拟合验收。"""
import argparse
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from scripts.research_change_compact import compact
from scripts.research_change_direction import summarize
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, FOLDER, hashes_readback

SPECS = {f"exposure138_{design}_ridge{ridge}": {"design": design, "ridge": ridge}
    for design in ("compact", "expanded") for ridge in (.3, 3.)}
POLICY = {"round": 138, "design_widths": {"compact": 58, "expanded": 122},
    "same_training_ids": True, "same_beijing_day_exclusive": True,
    "league_independent": True, "old_weight": .25, "intercept_l2": .1,
    "minimum_training_rows": 30, "required_classes": [0, 1, 2],
    "specs": SPECS, "full_target_denominator": 258,
    "inherited_arms": 126, "new_arms": 12, "untouched_holdout": False,
    "round94_role": "fixed_target_fusion_not_homogeneous_historical_oof",
    "production_activation": False}
RECEIPT = WORK/"change_direction_round138_verification_2026-11-01.json"


def vector(row, design):
    values = compact(row["change_features"])
    return values if design == "compact" else values+row["exposure_features"]


def objective(beta, x, y, w, penalty):
    b = beta.reshape(x.shape[1], 3)
    z = x @ b
    p = softmax(z, axis=1)
    value = np.average(logsumexp(z, axis=1)-z[np.arange(len(y)), y], weights=w)
    value += .5*np.sum(penalty[:, None]*b*b)
    p[np.arange(len(y)), y] -= 1
    g = x.T @ (p*w[:, None])/w.sum()+penalty[:, None]*b
    return float(value), g.ravel()


def scalar_probabilities(targets, spec, mean, scale, beta):
    b = np.asarray(beta).reshape(-1, 3)
    results = []
    for r in targets:
        xx = [1.]+[(v-m)/s for v, m, s in zip(vector(r, spec["design"]), mean, scale)]
        z = [math.fsum(float(a)*float(bb[c]) for a, bb in zip(xx, b)) for c in range(3)]
        ex = [math.exp(v-max(z)) for v in z]
        results.append([v/math.fsum(ex) for v in ex])
    return results


def fit_predict(past, targets, spec):
    y = np.asarray([r["label"] for r in past], dtype=int)
    learned = len(past) >= 30 and set(y) == {0, 1, 2}
    meta = {"training_ids": [r["id"] for r in past], "learned": learned,
        "width": 58 if spec["design"] == "compact" else 122,
        "cold_start": None if learned else "fewer_than30_or_missing_class"}
    if not learned:
        return [r["arms"]["market"] for r in targets], meta, None
    v = np.asarray([vector(r, spec["design"]) for r in past], dtype=float)
    w = np.asarray([.25 if r["season"] == "2025" else 1. for r in past])
    mean = np.average(v, axis=0, weights=w)
    variance = np.average((v-mean)**2, axis=0, weights=w)
    scale = np.sqrt(variance)
    scale[scale < 1e-12] = 1.
    x = np.c_[np.ones(len(past)), (v-mean)/scale]
    penalty = np.r_[.1, np.full(v.shape[1], spec["ridge"])]
    args = x, y, w, penalty
    fit = minimize(objective, np.zeros(x.shape[1]*3), args=args, jac=True,
        method="L-BFGS-B", options={"maxiter": 1000, "ftol": 1e-14, "gtol": 1e-9})
    assert fit.success, fit.message
    value, g = objective(fit.x, *args)
    assert np.max(np.abs(g)) < 1e-6
    t = np.c_[np.ones(len(targets)),
        (np.asarray([vector(r, spec["design"]) for r in targets])-mean)/scale]
    scalar = scalar_probabilities(targets, spec, mean, scale, fit.x)
    np.testing.assert_allclose(scalar, softmax(t @ fit.x.reshape(-1, 3), axis=1),
        rtol=0, atol=1e-12)
    meta.update(beta=fit.x.tolist(), scaler_mean=mean.tolist(), scaler_scale=scale.tolist(),
        scaler_variance=variance.tolist(), objective=value,
        max_fitted_gradient=float(np.max(np.abs(g))))
    return scalar, meta, args


def independent_objective(beta, x, y, w, penalty):
    b = np.asarray(beta).reshape(-1, 3)
    logits = [[math.fsum(float(a)*float(bb[c]) for a, bb in zip(row, b))
        for c in range(3)] for row in x]
    ps, losses = [], []
    for z, label in zip(logits, y):
        ex = [math.exp(v-max(z)) for v in z]
        ps.append([v/math.fsum(ex) for v in ex])
        losses.append(max(z)+math.log(math.fsum(ex))-z[label])
    value = math.fsum(float(a)*v for a, v in zip(w, losses))/math.fsum(w)
    value += .5*math.fsum(float(p)*float(v)**2 for p, row in zip(penalty, b) for v in row)
    gradient = []
    for j in range(len(b)):
        for c in range(3):
            gradient.append(math.fsum(float(row[j])*float(ww)*(pp[c]-int(label == c))
                for row, ww, pp, label in zip(x, w, ps, y))/math.fsum(w)+penalty[j]*b[j, c])
    return value, np.asarray(gradient)


def independent_checks(past, targets, spec, probabilities, meta, args):
    # Check the frozen compact mapping without calling its constructor.
    for r in past+targets:
        x = r["change_features"]
        expected = [x[j] for j in range(32, 60)]+[x[j] for j in range(108, 132)]+[
            (x[60]+x[85])/2, (x[84]+x[61])/2, (x[64]+x[89])/2,
            (x[88]+x[65])/2, x[68]+x[92], x[69]+x[93]]
        if spec["design"] == "expanded":
            expected += list(r["exposure_features"])
        assert expected == vector(r, spec["design"])
    learned = len(past) >= 30 and {r["label"] for r in past} == {0, 1, 2}
    assert learned == meta["learned"] == (args is not None)
    result = {"gradient_coordinates": 0, "scalar_probabilities": len(targets)*3,
        "max_numeric_gradient_error": 0., "max_scalar_gradient_error": 0.,
        "target_pollution_checks": 1}
    if learned:
        x, y, w, penalty = args
        values = [vector(r, spec["design"]) for r in past]
        assert w.tolist() == [.25 if r["season"] == "2025" else 1. for r in past]
        mean = [math.fsum(float(ww)*row[j] for ww, row in zip(w, values))/math.fsum(w)
            for j in range(meta["width"])]
        variance = [math.fsum(float(ww)*(row[j]-mean[j])**2 for ww, row in zip(w, values))
            /math.fsum(w) for j in range(meta["width"])]
        scale = [math.sqrt(v) if math.sqrt(v) >= 1e-12 else 1. for v in variance]
        np.testing.assert_allclose(mean, meta["scaler_mean"], atol=1e-10, rtol=0)
        np.testing.assert_allclose(variance, meta["scaler_variance"], atol=1e-9, rtol=0)
        np.testing.assert_allclose(scale, meta["scaler_scale"], atol=1e-9, rtol=0)
        scalar = scalar_probabilities(targets, spec, mean, scale, meta["beta"])
        np.testing.assert_allclose(scalar, probabilities, atol=1e-10, rtol=0)
        probe = np.linspace(-.004, .005, len(meta["beta"]))
        v, g = objective(probe, *args)
        sv, sg = independent_objective(probe, *args)
        assert abs(v-sv) < 1e-11
        error = float(np.max(np.abs(g-sg)))
        assert error < 1e-10
        result["max_scalar_gradient_error"] = error
        for k in range(len(probe)):
            hi, lo = probe.copy(), probe.copy()
            hi[k] += 1e-5
            lo[k] -= 1e-5
            error = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-g[k])
            assert error < 1e-6
            result["gradient_coordinates"] += 1
            result["max_numeric_gradient_error"] = max(result["max_numeric_gradient_error"], error)
        v, g = independent_objective(meta["beta"], *args)
        assert abs(v-meta["objective"]) < 1e-11 and max(abs(g)) < 1e-6
    else:
        assert probabilities == [r["arms"]["market"] for r in targets]
    poisoned = copy.deepcopy(targets)
    for q in poisoned:
        q.update(label=-999, goals=[888, 777], xg=[999., 999.], season="1900",
            process_statistics=[[999.]*8]*2, future_results=[888], shot_statistics=[[999.]*13]*2)
    other, om, _ = fit_predict(past, poisoned, spec)
    assert other == probabilities and om == meta
    return result


def synthetic():
    rng = np.random.default_rng(138)
    past = [{"id": str(i), "season": "2025" if i < 20 else "2026", "label": i % 3,
        "change_features": rng.normal(size=132).tolist(),
        "exposure_features": rng.normal(size=64).tolist()} for i in range(36)]
    for r in past:
        r["change_features"][32] = 1.
        r["exposure_features"][0] = 0.
    targets = [{**copy.deepcopy(past[i]), "arms": {"market": [.45, .3, .25]}} for i in (0, 1)]
    checks = []
    for n, spec in SPECS.items():
        p, m, args = fit_predict(past, targets, spec)
        checks.append(independent_checks(past, targets, spec, p, m, args))
        p, m, args = fit_predict(past[:12], targets, spec)
        independent_checks(past[:12], targets, spec, p, m, args)
    path = WORK/"change_direction_round138_model_synthetic_2026-11-01.json"
    assert not path.exists()
    save(path, {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "models": 4, "cold_start_checks": 4, "checks": checks,
        "source_hashes": {str(Path(__file__).resolve()): digest(Path(__file__).resolve())}})
    print("MODEL138_SYNTHETIC_PASS", flush=True)


def sources():
    path = WORK/"change_direction_round138_feature_verification_2026-11-01.json"
    receipt = load(path)
    assert receipt["status"] == "PASS_PREFIT_INDEPENDENT"
    assert receipt["raw_leaves"] == 2156 and receipt["feature_rows"] == 1867
    assert receipt["target_pollution_checks"] == 258
    hashes = {**receipt["source_hashes"], str(path): digest(path)}
    path = WORK/"change_direction_round138_model_synthetic_2026-11-01.json"
    synthetic = load(path)
    assert synthetic["status"] == "PASS_SYNTHETIC_ONLY" and synthetic["no_real_model_fit"]
    hashes.update(synthetic["source_hashes"])
    for p in [path, Path(__file__).resolve(), ROOT/"scripts/research/research_exposure_pipeline.py"]:
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    return hashes


def execute(verify=False):
    hashes = sources()
    features = load(FOLDER/"features.json")
    inherited = load(WORK/"change_direction_round137_2026-10-31/predictions.json")
    fi = {r["id"]: r for r in features}
    assert len(fi) == len(features) == 1867 and len(inherited) == 258
    if verify:
        assert load(FOLDER/"model_source_hashes.json") == hashes
        assert load(FOLDER/"model_policy.json") == POLICY
        saved_rows = {r["id"]: r for r in load(FOLDER/"predictions.json")}
        saved_folds = load(FOLDER/"folds.json")
    else:
        assert not (FOLDER/"predictions.json").exists()
        save(FOLDER/"model_source_hashes.json", hashes)
        save(FOLDER/"model_policy.json", POLICY)
    rows, folds = [], []
    checks = {"gradient_coordinates": 0, "scalar_probabilities": 0,
        "target_pollution_checks": 0, "max_numeric_gradient_error": 0.,
        "max_scalar_gradient_error": 0.}
    for day, league in sorted({(r["date"], r["league"]) for r in inherited}):
        originals = [r for r in inherited if r["date"] == day and r["league"] == league]
        targets = [{**fi[r["id"]], "arms": r["arms"]} for r in originals]
        assert all(all(fi[r["id"]][k] == r[k] for k in
            ("date", "league", "goals", "label", "home", "away")) for r in originals)
        past = [r for r in features if r["date"] < day and r["league"] == league]
        fold = {"date": day, "league": league, "target_ids": [r["id"] for r in targets],
            "training_ids": [r["id"] for r in past], "schemes": {}}
        ps = {}
        for n, spec in SPECS.items():
            p, meta, args = fit_predict(past, targets, spec)
            ps[n] = p
            fold["schemes"][n] = meta
            if verify:
                check = independent_checks(past, targets, spec, p, meta, args)
                for k, v in check.items():
                    checks[k] = max(checks[k], v) if k.startswith("max_") else checks[k]+v
        assert all(f["training_ids"] == fold["training_ids"] for f in fold["schemes"].values())
        if verify:
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        for j, r in enumerate(originals):
            row = copy.deepcopy(r)
            for n, p in ps.items():
                row["arms"][n] = p[j]
                for baseline, suffix in (("market", "_market25"), ("round94_best", "_round94_25")):
                    row["arms"][n+suffix] = [.25*p[j][k]+.75*r["arms"][baseline][k] for k in range(3)]
            assert len(row["arms"]) == 138
            if verify:
                assert row == saved_rows[row["id"]]
            rows.append(row)
        print("MODEL138", day, league, len(rows), "verified" if verify else "trained", flush=True)
    assert len(folds) == 88 and len(rows) == len({r["id"] for r in rows}) == 258
    summary = summarize(rows, list(rows[0]["arms"]))
    hashes_readback(hashes)
    if verify:
        assert len(saved_folds) == 88 and summary == load(FOLDER/"summary.json")
        assert not RECEIPT.exists()
        save(RECEIPT, {"status": "PASS", "full_target_denominator": 258, "folds": 88,
            "refits": 352, "matching_design_training_sets": 88,
            **checks, "source_hashes": hashes})
    else:
        for name, data in (("predictions", rows), ("summary", summary), ("folds", folds)):
            save(FOLDER/(name+".json"), data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    synthetic() if a.synthetic else execute(a.verify)
