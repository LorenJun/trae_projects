"""第141轮目标市场邻域的联赛独立趋势NLL与逐目标独立核验。"""
import argparse
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_market_exposure_models import (
    vector, objective, independent_objective, scalar_probabilities)
from scripts.research.research_market_local_weights import weights, independent_weights, eligible
from scripts.research.research_state_exposure import WORK, hashes_readback

FOLDER = WORK/"change_direction_round141_2026-11-01"
SYNTHETIC = WORK/"change_direction_round141_model_synthetic_2026-11-01.json"
RECEIPT = WORK/"change_direction_round141_verification_2026-11-01.json"
SPECS = {f"market_local141_{d}_h{h}": {"design": d, "ridge": .3, "bandwidth": h}
    for d in ("compact", "expanded") for h in (.5, 1.)}
POLICY = {"round": 141, "specs": SPECS, "design_widths": {"compact": 58, "expanded": 122},
    "same_training_ids": True, "same_beijing_day_exclusive": True, "league_independent": True,
    "old_weight": .25, "intercept_l2": .1, "minimum_training_rows": 30,
    "minimum_effective_sample_size": 30, "required_classes": [0, 1, 2],
    "offset": "log_actual_three_market_euro_probability", "loss": "weighted_multiclass_nll",
    "weight": "season_times_clr_gaussian_kernel", "weight_normalization": "divide_by_max",
    "target_covariate_local_fit": True, "neighbor_truncation": False,
    "full_target_denominator": 258, "training_pool": 1433, "inherited_arms": 162,
    "new_arms": 12, "untouched_holdout": False, "production_activation": False,
    "round94_role": "fixed_target_fusion_not_homogeneous_historical_oof"}


def fit_predict(past, target, spec):
    width = 58 if spec["design"] == "compact" else 122
    meta = {"training_ids": [r["id"] for r in past], "target_id": target["id"],
        "raw_training_rows": len(past), "width": width}
    if past:
        raw, distance, kernel, ess = weights(past, target, spec["bandwidth"])
        learned, reasons = eligible(past, raw, ess)
        w = raw/raw.max()
        meta.update(effective_sample_size=ess, normalized_weights=w.tolist(),
            raw_weights=raw.tolist(), squared_clr_distances=distance.tolist(),
            kernel_range=[float(kernel.min()), float(kernel.max())],
            raw_weight_range=[float(raw.min()), float(raw.max())],
            class_rows={str(c): sum(r["label"] == c for r in past) for c in range(3)},
            class_normalized_weight={str(c): float(sum(w[i] for i, r in enumerate(past)
                if r["label"] == c)) for c in range(3)})
    else:
        learned, reasons = False, ["fewer_than30_rows", "missing_class", "effective_sample_size_below30"]
        meta.update(effective_sample_size=0., normalized_weights=[], raw_weights=[],
            squared_clr_distances=[], kernel_range=None, raw_weight_range=None,
            class_rows={str(c): 0 for c in range(3)},
            class_normalized_weight={str(c): 0. for c in range(3)})
    meta.update(learned=learned, cold_start_reasons=reasons)
    if not learned:
        return target["arms"]["market"], meta, None
    v = np.asarray([vector(r, spec["design"]) for r in past])
    mean = np.average(v, axis=0, weights=w)
    variance = np.average((v-mean)**2, axis=0, weights=w)
    scale = np.sqrt(variance)
    scale[scale < 1e-12] = 1.
    x = np.c_[np.ones(len(past)), (v-mean)/scale]
    y = np.asarray([r["label"] for r in past], dtype=int)
    offset = np.log([r["arms"]["market"] for r in past])
    penalty = np.r_[.1, np.full(width, spec["ridge"])]
    args = x, y, w, penalty, offset
    fit = minimize(objective, np.zeros((width+1)*3), args=args, jac=True,
        method="L-BFGS-B", options={"maxiter": 1000, "ftol": 1e-14, "gtol": 1e-9})
    assert fit.success, fit.message
    value, g = objective(fit.x, *args)
    assert max(abs(g)) < 1e-6
    p = scalar_probabilities([target], spec, mean, scale, fit.x)[0]
    xx = np.r_[1., (np.asarray(vector(target, spec["design"]))-mean)/scale]
    np.testing.assert_allclose(p, softmax(np.log(target["arms"]["market"])+
        xx@fit.x.reshape(-1, 3)), atol=1e-12, rtol=0)
    meta.update(beta=fit.x.tolist(), scaler_mean=mean.tolist(), scaler_scale=scale.tolist(),
        scaler_variance=variance.tolist(), objective=value, max_fitted_gradient=float(max(abs(g))))
    return p, meta, args


def independent_checks(past, target, spec, p, meta, args):
    result = {"gradient_coordinates": 0, "scalar_probabilities": 3,
        "max_numeric_gradient_error": 0., "max_scalar_gradient_error": 0.,
        "target_pollution_checks": 1, "zero_beta_market_checks": 1,
        "independent_kernel_checks": 1}
    for r in past+[target]:
        v = r["change_features"]
        expected = v[32:60]+v[108:132]+[(v[60]+v[85])/2, (v[84]+v[61])/2,
            (v[64]+v[89])/2, (v[88]+v[65])/2, v[68]+v[92], v[69]+v[93]]
        if spec["design"] == "expanded":
            expected += r["exposure_features"]
        assert expected == vector(r, spec["design"])
    assert meta["training_ids"] == [r["id"] for r in past]
    if past:
        raw, distances, kernels, ess = independent_weights(past, target, spec["bandwidth"])
        w = [v/max(raw) for v in raw]
        np.testing.assert_allclose(raw, meta["raw_weights"], atol=1e-12, rtol=1e-12)
        np.testing.assert_allclose(distances, meta["squared_clr_distances"], atol=1e-12, rtol=1e-12)
        np.testing.assert_allclose(w, meta["normalized_weights"], atol=1e-12, rtol=1e-12)
        np.testing.assert_allclose([min(kernels), max(kernels)], meta["kernel_range"],
            atol=1e-12, rtol=1e-12)
        assert abs(ess-meta["effective_sample_size"]) < 1e-9
        assert meta["class_rows"] == {str(c): sum(r["label"] == c for r in past) for c in range(3)}
        for c in range(3):
            total = math.fsum(w[i] for i, r in enumerate(past) if r["label"] == c)
            assert abs(total-meta["class_normalized_weight"][str(c)]) < 1e-9
        reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
            ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])+(
            ["effective_sample_size_below30"] if ess < 30 else [])
    else:
        reasons = ["fewer_than30_rows", "missing_class", "effective_sample_size_below30"]
    assert meta["cold_start_reasons"] == reasons
    assert meta["learned"] == (not reasons) == (args is not None)
    if args is not None:
        x, y, actual_w, penalty, offset = args
        np.testing.assert_allclose(actual_w, w, atol=1e-12, rtol=1e-12)
        values = [vector(r, spec["design"]) for r in past]
        mean = [math.fsum(ww*row[j] for ww, row in zip(w, values))/math.fsum(w)
            for j in range(meta["width"])]
        variance = [math.fsum(ww*(row[j]-mean[j])**2 for ww, row in zip(w, values))
            /math.fsum(w) for j in range(meta["width"])]
        scale = [math.sqrt(v) if math.sqrt(v) >= 1e-12 else 1. for v in variance]
        np.testing.assert_allclose(mean, meta["scaler_mean"], atol=1e-10, rtol=0)
        np.testing.assert_allclose(variance, meta["scaler_variance"], atol=1e-9, rtol=0)
        np.testing.assert_allclose(scale, meta["scaler_scale"], atol=1e-9, rtol=0)
        np.testing.assert_allclose(scalar_probabilities([target], spec, mean, scale, meta["beta"])[0],
            p, atol=1e-10, rtol=0)
        np.testing.assert_allclose(scalar_probabilities([target], spec, mean, scale,
            np.zeros(len(meta["beta"])))[0], target["arms"]["market"], atol=5e-16, rtol=0)
        np.testing.assert_allclose(offset, [[math.log(v) for v in r["arms"]["market"]]
            for r in past], atol=1e-14, rtol=0)
        probe = np.linspace(-.004, .005, len(meta["beta"]))
        value, g = objective(probe, *args)
        sv, sg = independent_objective(probe, *args)
        assert abs(value-sv) < 1e-11
        result["max_scalar_gradient_error"] = float(max(abs(g-sg)))
        assert result["max_scalar_gradient_error"] < 1e-10
        for k in range(len(probe)):
            hi, lo = probe.copy(), probe.copy()
            hi[k] += 1e-5
            lo[k] -= 1e-5
            error = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-g[k])
            assert error < 1e-6
            result["gradient_coordinates"] += 1
            result["max_numeric_gradient_error"] = max(result["max_numeric_gradient_error"], error)
        sv, sg = independent_objective(meta["beta"], *args)
        assert abs(sv-meta["objective"]) < 1e-11 and max(abs(sg)) < 1e-6
    else:
        assert p == target["arms"]["market"]
    poisoned = copy.deepcopy(target)
    poisoned.update(label=-999, goals=[888, 777], xg=[999., 888.], season="1900",
        process_statistics=[[999.]*8]*2, shot_statistics=[[999.]*13]*2, future_results=[888])
    pp, mm, _ = fit_predict(past, poisoned, spec)
    assert pp == p and mm == meta
    return result


def synthetic():
    assert not SYNTHETIC.exists()
    rng = np.random.default_rng(141)
    past = [{"id": str(i), "label": i % 3, "season": "2026",
        "change_features": rng.normal(size=132).tolist(),
        "exposure_features": rng.normal(size=64).tolist(),
        "arms": {"market": [.5, .3, .2]}} for i in range(40)]
    for r in past:
        r["change_features"][32] = 1.
        r["exposure_features"][0] = 0.
    target = {**copy.deepcopy(past[0]), "id": "target"}
    checks = []
    for spec in SPECS.values():
        p, m, args = fit_predict(past, target, spec)
        assert m["learned"]
        checks.append(independent_checks(past, target, spec, p, m, args))
        cold_pools = [[], past[:12], [{**r, "label": 0} for r in past],
            [{**r, "arms": {"market": [.5, .3, .2] if i == 0 else [.001, .001, .998]}}
                for i, r in enumerate(past)]]
        for cold in cold_pools:
            p, m, args = fit_predict(cold, target, spec)
            assert not m["learned"]
            independent_checks(cold, target, spec, p, m, args)
    save(SYNTHETIC, {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "checks": checks, "models": 4, "cold_start_checks": 16,
        "source_hashes": {str(Path(__file__).resolve()): digest(Path(__file__).resolve())}})
    print("MODEL141_SYNTHETIC_PASS", flush=True)


def sources():
    final = WORK/"change_direction_round140_final_audit_2026-11-01.json"
    r = load(final)
    assert r["status"] == "PASS_FINAL_READBACK" and not r["goal_achieved"]
    hashes = {**r["source_hashes"], str(final): digest(final)}
    weight_receipt = WORK/"change_direction_round141_weight_synthetic_2026-11-01.json"
    s = load(weight_receipt)
    assert s["status"] == "PASS_SYNTHETIC_WEIGHTS_ONLY" and s["no_real_model_fit"]
    m = load(SYNTHETIC)
    assert m["status"] == "PASS_SYNTHETIC_ONLY" and m["no_real_model_fit"]
    hashes.update(s["source_hashes"])
    hashes.update(m["source_hashes"])
    for p in (SYNTHETIC, weight_receipt, Path(__file__).resolve(),
            ROOT/"scripts/research/research_market_local_pipeline.py",
            WORK/"change_direction_round140_2026-11-01/predictions.json"):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    return hashes


def execute(verify=False):
    hashes = sources()
    features = load(WORK/"change_direction_round139_2026-11-01/features.json")
    inherited = load(WORK/"change_direction_round140_2026-11-01/predictions.json")
    fi = {r["id"]: r for r in features}
    assert len(fi) == len(features) == 1433 and len(inherited) == 258
    if verify:
        assert load(FOLDER/"model_source_hashes.json") == hashes
        assert load(FOLDER/"model_policy.json") == POLICY
        saved_rows = {r["id"]: r for r in load(FOLDER/"predictions.json")}
        saved_folds = load(FOLDER/"folds.json")
    else:
        assert not FOLDER.exists() and FOLDER.parent.is_dir()
        FOLDER.mkdir()
        save(FOLDER/"features.json", features)
        save(FOLDER/"model_source_hashes.json", hashes)
        save(FOLDER/"model_policy.json", POLICY)
    rows, folds, calls = [], [], 0
    checks = {"gradient_coordinates": 0, "scalar_probabilities": 0, "target_pollution_checks": 0,
        "zero_beta_market_checks": 0, "max_numeric_gradient_error": 0.,
        "max_scalar_gradient_error": 0., "independent_kernel_checks": 0}
    for day, league in sorted({(r["date"], r["league"]) for r in inherited}):
        originals = [r for r in inherited if r["date"] == day and r["league"] == league]
        targets = [{**fi[r["id"]], "arms": r["arms"]} for r in originals]
        assert all(all(fi[r["id"]][k] == r[k] for k in
            ("date", "league", "goals", "label", "home", "away")) for r in originals)
        past = [r for r in features if r["date"] < day and r["league"] == league]
        ids = [r["id"] for r in past]
        fold = {"date": day, "league": league, "target_ids": [r["id"] for r in targets],
            "training_ids": ids, "schemes": {n: {"training_ids": ids, "targets": {}}
                for n in SPECS}}
        for original, target in zip(originals, targets):
            row = copy.deepcopy(original)
            for n, spec in SPECS.items():
                p, meta, args = fit_predict(past, target, spec)
                calls += 1
                fold["schemes"][n]["targets"][target["id"]] = meta
                row["arms"][n] = p
                for baseline, suffix in (("market", "_market25"), ("round94_best", "_round94_25")):
                    row["arms"][n+suffix] = [.25*p[k]+.75*original["arms"][baseline][k] for k in range(3)]
                if verify:
                    for k, v in independent_checks(past, target, spec, p, meta, args).items():
                        checks[k] = max(checks[k], v) if k.startswith("max_") else checks[k]+v
            for h in (.5, 1.):
                a, b = [fold["schemes"][f"market_local141_{d}_h{h}"]["targets"][target["id"]]
                    for d in ("compact", "expanded")]
                for key in ("training_ids", "raw_weights", "normalized_weights", "effective_sample_size",
                        "cold_start_reasons", "class_rows", "class_normalized_weight"):
                    assert a[key] == b[key]
            assert len(row["arms"]) == 174
            if verify:
                assert row == saved_rows[row["id"]]
            rows.append(row)
        if verify:
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        print("MODEL141", day, league, len(rows), "verified" if verify else "trained", flush=True)
    assert calls == 1032 and len(folds) == 88 and len(rows) == len({r["id"] for r in rows}) == 258
    summary = summarize(rows, list(rows[0]["arms"]))
    hashes_readback(hashes)
    if verify:
        assert len(saved_folds) == 88 and summary == load(FOLDER/"summary.json")
        assert not RECEIPT.exists()
        save(RECEIPT, {"status": "PASS", "full_target_denominator": 258, "folds": 88,
            "refits": calls, "matching_design_training_sets": 516, **checks, "source_hashes": hashes})
    else:
        for name, data in (("predictions", rows), ("summary", summary), ("folds", folds)):
            save(FOLDER/(name+".json"), data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    synthetic() if args.synthetic else execute(args.verify)
