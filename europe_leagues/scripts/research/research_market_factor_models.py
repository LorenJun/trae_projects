"""第142轮平局/非平局方向分解NLL与完整独立逐折核验。"""
import argparse
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_market_exposure_models import vector
from scripts.research.research_market_factor_loss import (
    objective, independent_objective, scalar_probabilities)
from scripts.research.research_state_exposure import WORK, hashes_readback

FOLDER = WORK/"change_direction_round142_2026-11-01"
SYNTHETIC = WORK/"change_direction_round142_model_synthetic_2026-11-01.json"
RECEIPT = WORK/"change_direction_round142_verification_2026-11-01.json"
SPECS = {f"market_factor142_{d}_ridge{ridge}": {"design": d, "ridge": ridge}
    for d in ("compact", "expanded") for ridge in (.3, 3.)}
POLICY = {"round": 142, "specs": SPECS, "design_widths": {"compact": 58, "expanded": 122},
    "same_training_ids": True, "same_beijing_day_exclusive": True, "league_independent": True,
    "old_weight": .25, "intercept_l2": .1, "minimum_training_rows": 30,
    "minimum_conditional_training_rows": 30, "required_classes": [0, 1, 2],
    "shared_scaler": "all_strict_prior_rows_season_weight", "loss": "two_binary_weighted_nll",
    "draw_offset": "log_actual_market_draw_over_non_draw",
    "direction_offset": "log_actual_market_home_over_away",
    "full_target_denominator": 258, "training_pool": 1433, "inherited_arms": 174,
    "new_arms": 12, "untouched_holdout": False, "production_activation": False,
    "round94_role": "fixed_target_fusion_not_homogeneous_historical_oof"}


def cold_reasons(past):
    decisive = [r for r in past if r["label"] != 1]
    reasons = []
    if len(past) < 30:
        reasons.append("fewer_than30_rows")
    if {r["label"] for r in past} != {0, 1, 2}:
        reasons.append("missing_class")
    if len(decisive) < 30:
        reasons.append("fewer_than30_conditional_rows")
    if {r["label"] for r in decisive} != {0, 2}:
        reasons.append("missing_conditional_class")
    return reasons, decisive


def fit_predict(past, targets, spec):
    reasons, decisive = cold_reasons(past)
    width = 58 if spec["design"] == "compact" else 122
    meta = {"training_ids": [r["id"] for r in past],
        "conditional_training_ids": [r["id"] for r in decisive],
        "raw_training_rows": len(past), "conditional_training_rows": len(decisive),
        "learned": not reasons, "cold_start_reasons": reasons, "width": width}
    if reasons:
        return [r["arms"]["market"] for r in targets], meta, None
    values = np.asarray([vector(r, spec["design"]) for r in past])
    w = np.asarray([.25 if r["season"] == "2025" else 1. for r in past])
    mean = np.average(values, axis=0, weights=w)
    variance = np.average((values-mean)**2, axis=0, weights=w)
    scale = np.sqrt(variance)
    scale[scale < 1e-12] = 1.
    x = np.c_[np.ones(len(past)), (values-mean)/scale]
    labels = np.asarray([r["label"] for r in past])
    mask = labels != 1
    p = np.asarray([r["arms"]["market"] for r in past])
    penalty = np.r_[.1, np.full(width, spec["ridge"])]
    args = [(x, (labels == 1).astype(float), w, penalty, np.log(p[:, 1]/(p[:, 0]+p[:, 2]))),
        (x[mask], (labels[mask] == 0).astype(float), w[mask], penalty, np.log(p[mask, 0]/p[mask, 2]))]
    betas, fitted = [], []
    for stage_args in args:
        fit = minimize(objective, np.zeros(width+1), args=stage_args, jac=True,
            method="L-BFGS-B", options={"maxiter": 1000, "ftol": 1e-14, "gtol": 1e-9})
        assert fit.success, fit.message
        value, gradient = objective(fit.x, *stage_args)
        assert max(abs(gradient)) < 1e-6
        betas.append(fit.x.tolist())
        fitted.append({"objective": value, "max_fitted_gradient": float(max(abs(gradient)))})
    result = scalar_probabilities(targets, spec, mean, scale, betas, vector)
    tx = np.c_[np.ones(len(targets)),
        (np.asarray([vector(r, spec["design"]) for r in targets])-mean)/scale]
    tp = np.asarray([r["arms"]["market"] for r in targets])
    d = expit(np.log(tp[:, 1]/(tp[:, 0]+tp[:, 2]))+tx@betas[0])
    h = expit(np.log(tp[:, 0]/tp[:, 2])+tx@betas[1])
    np.testing.assert_allclose(result, np.c_[(1-d)*h, d, (1-d)*(1-h)], atol=1e-12, rtol=0)
    meta.update(betas=betas, stages=fitted, scaler_mean=mean.tolist(),
        scaler_variance=variance.tolist(), scaler_scale=scale.tolist())
    return result, meta, args


def independent_checks(past, targets, spec, ps, meta, args):
    result = {"gradient_coordinates": 0, "scalar_probabilities": len(targets)*3,
        "max_numeric_gradient_error": 0., "max_scalar_gradient_error": 0.,
        "target_pollution_checks": 1, "zero_beta_market_checks": len(targets),
        "binary_refits": 2 if args is not None else 0}
    decisive = [r for r in past if r["label"] in (0, 2)]
    reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
        ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])+(
        ["fewer_than30_conditional_rows"] if len(decisive) < 30 else [])+(
        ["missing_conditional_class"] if {r["label"] for r in decisive} != {0, 2} else [])
    assert meta["cold_start_reasons"] == reasons
    assert meta["learned"] == (not reasons) == (args is not None)
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["conditional_training_ids"] == [r["id"] for r in decisive]
    for r in past+targets:
        v = r["change_features"]
        expected = v[32:60]+v[108:132]+[(v[60]+v[85])/2, (v[84]+v[61])/2,
            (v[64]+v[89])/2, (v[88]+v[65])/2, v[68]+v[92], v[69]+v[93]]
        if spec["design"] == "expanded":
            expected += r["exposure_features"]
        assert expected == vector(r, spec["design"])
    if args is not None:
        w = [.25 if r["season"] == "2025" else 1. for r in past]
        values = [vector(r, spec["design"]) for r in past]
        mean = [math.fsum(ww*row[j] for ww, row in zip(w, values))/math.fsum(w)
            for j in range(meta["width"])]
        variance = [math.fsum(ww*(row[j]-mean[j])**2 for ww, row in zip(w, values))
            /math.fsum(w) for j in range(meta["width"])]
        scale = [math.sqrt(v) if math.sqrt(v) >= 1e-12 else 1. for v in variance]
        np.testing.assert_allclose(mean, meta["scaler_mean"], atol=1e-10, rtol=0)
        np.testing.assert_allclose(variance, meta["scaler_variance"], atol=1e-9, rtol=0)
        np.testing.assert_allclose(scale, meta["scaler_scale"], atol=1e-9, rtol=0)
        xx = [[1.]+[(v-m)/s for v, m, s in zip(row, mean, scale)] for row in values]
        for stage, selected in enumerate((past, decisive)):
            x, y, ww, penalty, offset = args[stage]
            ix = [i for i, r in enumerate(past) if stage == 0 or r["label"] != 1]
            np.testing.assert_allclose(x, [xx[i] for i in ix], atol=1e-10, rtol=0)
            assert y.tolist() == [float(r["label"] == (1 if stage == 0 else 0)) for r in selected]
            assert ww.tolist() == [w[i] for i in ix]
            assert penalty.tolist() == [.1]+[spec["ridge"]]*meta["width"]
            expected_offset = [math.log(r["arms"]["market"][1]/(
                r["arms"]["market"][0]+r["arms"]["market"][2])) if stage == 0 else
                math.log(r["arms"]["market"][0]/r["arms"]["market"][2]) for r in selected]
            np.testing.assert_allclose(offset, expected_offset, atol=1e-14, rtol=0)
            beta = meta["betas"][stage]
            probe = np.linspace(-.004, .005, len(beta))
            value, gradient = objective(probe, *args[stage])
            sv, sg = independent_objective(probe, *args[stage])
            assert abs(value-sv) < 1e-11
            error = float(max(abs(gradient-sg)))
            assert error < 1e-10
            result["max_scalar_gradient_error"] = max(result["max_scalar_gradient_error"], error)
            for k in range(len(probe)):
                hi, lo = probe.copy(), probe.copy()
                hi[k] += 1e-5
                lo[k] -= 1e-5
                error = abs((objective(hi, *args[stage])[0]-objective(lo, *args[stage])[0])
                    /2e-5-gradient[k])
                assert error < 1e-6
                result["gradient_coordinates"] += 1
                result["max_numeric_gradient_error"] = max(result["max_numeric_gradient_error"], error)
            sv, sg = independent_objective(beta, *args[stage])
            assert abs(sv-meta["stages"][stage]["objective"]) < 1e-11 and max(abs(sg)) < 1e-6
        np.testing.assert_allclose(scalar_probabilities(targets, spec, mean, scale,
            meta["betas"], vector), ps, atol=1e-10, rtol=0)
        zeros = [[0.]*(meta["width"]+1)]*2
        np.testing.assert_allclose(scalar_probabilities(targets, spec, mean, scale, zeros, vector),
            [r["arms"]["market"] for r in targets], atol=5e-16, rtol=0)
    else:
        assert ps == [r["arms"]["market"] for r in targets]
    poisoned = copy.deepcopy(targets)
    for r in poisoned:
        r.update(label=-999, goals=[888, 777], xg=[999., 888.], season="1900",
            process_statistics=[[999.]*8]*2, shot_statistics=[[999.]*13]*2, future_results=[888])
    pp, mm, _ = fit_predict(past, poisoned, spec)
    assert pp == ps and mm == meta
    return result


def synthetic():
    assert not SYNTHETIC.exists()
    rng = np.random.default_rng(142)
    past = [{"id": str(i), "label": i % 3, "season": "2025" if i < 20 else "2026",
        "change_features": rng.normal(size=132).tolist(),
        "exposure_features": rng.normal(size=64).tolist(),
        "arms": {"market": [.5, .3, .2] if i % 2 else [.2, .3, .5]}} for i in range(48)]
    for r in past:
        r["change_features"][32] = 1.
        r["exposure_features"][0] = 0.
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"]} for r in past[:2]]
    checks = []
    for spec in SPECS.values():
        ps, meta, args = fit_predict(past, targets, spec)
        assert meta["learned"]
        checks.append(independent_checks(past, targets, spec, ps, meta, args))
        pools = [[], past[:12], [{**r, "label": 0} for r in past], past[:36]]
        for cold in pools:
            ps, meta, args = fit_predict(cold, targets, spec)
            assert not meta["learned"]
            independent_checks(cold, targets, spec, ps, meta, args)
    paths = [Path(__file__).resolve(), ROOT/"scripts/research/research_market_factor_loss.py",
        WORK/"change_direction_round142_preregistration_2026-11-01.md"]
    save(SYNTHETIC, {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "checks": checks, "models": 4, "cold_start_checks": 16,
        "source_hashes": {str(p): digest(p) for p in paths}})
    print("MODEL142_SYNTHETIC_PASS", flush=True)


def sources():
    final = WORK/"change_direction_round141_final_audit_2026-11-01.json"
    r = load(final)
    assert r["status"] == "PASS_FINAL_READBACK" and not r["goal_achieved"]
    hashes = {**r["source_hashes"], str(final): digest(final)}
    m = load(SYNTHETIC)
    assert m["status"] == "PASS_SYNTHETIC_ONLY" and m["no_real_model_fit"]
    hashes.update(m["source_hashes"])
    for p in (SYNTHETIC, Path(__file__).resolve(),
            ROOT/"scripts/research/research_market_factor_pipeline.py",
            WORK/"change_direction_round141_2026-11-01/predictions.json"):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    return hashes


def execute(verify=False):
    hashes = sources()
    features = load(WORK/"change_direction_round139_2026-11-01/features.json")
    inherited = load(WORK/"change_direction_round141_2026-11-01/predictions.json")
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
    rows, folds = [], []
    checks = {"gradient_coordinates": 0, "scalar_probabilities": 0, "target_pollution_checks": 0,
        "zero_beta_market_checks": 0, "max_numeric_gradient_error": 0.,
        "max_scalar_gradient_error": 0., "binary_refits": 0}
    for day, league in sorted({(r["date"], r["league"]) for r in inherited}):
        originals = [r for r in inherited if r["date"] == day and r["league"] == league]
        targets = [{**fi[r["id"]], "arms": r["arms"]} for r in originals]
        assert all(all(fi[r["id"]][k] == r[k] for k in
            ("date", "league", "goals", "label", "home", "away")) for r in originals)
        past = [r for r in features if r["date"] < day and r["league"] == league]
        fold = {"date": day, "league": league, "target_ids": [r["id"] for r in targets],
            "training_ids": [r["id"] for r in past], "schemes": {}}
        results = {}
        for n, spec in SPECS.items():
            ps, meta, args = fit_predict(past, targets, spec)
            results[n] = ps
            fold["schemes"][n] = meta
            if verify:
                for k, v in independent_checks(past, targets, spec, ps, meta, args).items():
                    checks[k] = max(checks[k], v) if k.startswith("max_") else checks[k]+v
        assert all(m["training_ids"] == fold["training_ids"] for m in fold["schemes"].values())
        assert len({tuple(m["conditional_training_ids"]) for m in fold["schemes"].values()}) == 1
        if verify:
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        for j, original in enumerate(originals):
            row = copy.deepcopy(original)
            for n, ps in results.items():
                row["arms"][n] = ps[j]
                for baseline, suffix in (("market", "_market25"), ("round94_best", "_round94_25")):
                    row["arms"][n+suffix] = [.25*ps[j][k]+.75*original["arms"][baseline][k] for k in range(3)]
            assert len(row["arms"]) == 186
            if verify:
                assert row == saved_rows[row["id"]]
            rows.append(row)
        print("MODEL142", day, league, len(rows), "verified" if verify else "trained", flush=True)
    assert len(folds) == 88 and len(rows) == len({r["id"] for r in rows}) == 258
    summary = summarize(rows, list(rows[0]["arms"]))
    hashes_readback(hashes)
    if verify:
        assert len(saved_folds) == 88 and summary == load(FOLDER/"summary.json")
        assert not RECEIPT.exists()
        save(RECEIPT, {"status": "PASS", "full_target_denominator": 258, "folds": 88,
            "refits": 352, "matching_design_training_sets": 88, **checks, "source_hashes": hashes})
    else:
        for name, data in (("predictions", rows), ("summary", summary), ("folds", folds)):
            save(FOLDER/(name+".json"), data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    synthetic() if args.synthetic else execute(args.verify)
