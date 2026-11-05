"""由更早训练状态的谱固定核容量，不依据赛果调整宽度或正则。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import brentq, minimize
from scipy.special import softmax
from sklearn.preprocessing import StandardScaler
from scripts.research_change_group_information import prepare_inputs, weights
from scripts.research_change_local_error_kernel import vectors
from scripts.research_change_market_error_kernel import objective, BOUND
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

SPECS = {"constant_error": None, "spectral_df10": 10., "spectral_df30": 30.}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "native_pool": 3686, "real_three_market_intersection": 1433,
          "full_market_denominator": 258, "offset": "actual_euro_probabilities",
          "old_weight": .25, "current_weight": 1.,
          "kernel_width": "median_nonzero_prior_training_pair_squared_distance",
          "kernel_centering": "prior_season_weighted_mean",
          "ridge": "solve_sum_eigen_over_eigen_plus_lambda_equals_fixed_df",
          "spectrum": "weighted_centered_gram_times_fixed_one_third_curvature",
          "intercept_l2": .1, "fixed_df_specs": SPECS, "logit_bound": BOUND,
          "hyperparameters_consume_labels": False, "selection": "none_all_fixed_arms",
          "scope": "previously_inspected_historical_research",
          "untouched_holdout": False, "production_activation": False}


def distance(a, b):
    return sum(np.square(a[:, None, lo:hi]-b[None, :, lo:hi]).mean(axis=2)
               for lo, hi in ((0, 28), (28, 58), (58, 98)))/3


def prepare(past, targets):
    w = weights(past)
    wn = w/w.sum()
    scaler = StandardScaler().fit(vectors(past), sample_weight=w)
    x, t = scaler.transform(vectors(past)), scaler.transform(vectors(targets))
    d = distance(x, x)
    positive = d[np.triu_indices(len(x), 1)]
    width = float(np.median(positive[positive > 1e-12]))
    assert width > 0
    gram = np.exp(-d/width)
    means = gram@wn
    grand = float(wn@means)
    centered = gram-means[:, None]-means[None, :]+grand
    eigen, basis = np.linalg.eigh(centered)
    keep = eigen > 1e-10
    eigen, basis = eigen[keep], basis[:, keep]
    projection = basis/np.sqrt(eigen)
    phi = np.c_[np.ones(len(x)), basis*np.sqrt(eigen)]
    kt = np.exp(-distance(t, x)/width)
    ct = kt-(kt@wn)[:, None]-means[None, :]+grand
    tp = np.c_[np.ones(len(t)), ct@projection]
    sw = np.sqrt(wn)
    spectrum = np.linalg.eigvalsh(centered*sw[:, None]*sw[None, :]/3)
    spectrum = spectrum[spectrum > 1e-12]
    return phi, tp, (scaler, x, projection, wn, means, grand, width, spectrum)


def regularizer(spectrum, df):
    target = min(df, len(spectrum)*.8)
    ridge = brentq(lambda v: float(np.sum(spectrum/(spectrum+v)))-target,
                  1e-14, max(1., float(spectrum.sum())), xtol=1e-15)
    return ridge, target


def fit_predict(past, targets, df, prepared):
    phi, tp, state = prepared
    if df is None:
        phi, tp = phi[:, :1], tp[:, :1]
        ridge, capacity = 0., 0.
    else:
        ridge, capacity = regularizer(state[-1], df)
    penalty = np.r_[.1, np.full(phi.shape[1]-1, ridge)]
    args = (phi, np.log([r["market_probability"] for r in past]),
            np.array([r["label"] for r in past]), weights(past), penalty)
    result = minimize(objective, np.zeros(phi.shape[1]*3), args=args, jac=True,
        method="L-BFGS-B", options={"maxiter": 600, "ftol": 1e-12, "gtol": 1e-7})
    assert result.success, result.message
    beta = result.x.reshape(phi.shape[1], 3)
    p = softmax(np.log([r["market_probability"] for r in targets])+
                BOUND*np.tanh(tp@beta/BOUND), axis=1).tolist()
    return p, {"ridge": ridge, "effective_df": capacity}, (beta, args, result.x)


def execute(source, priced, incumbent, output, verify=False,
            window_receipt=None, pricing_receipt=None, receipt=None):
    features, before = prepare_inputs(source, priced, incumbent)
    fi = {r["id"]: r for r in features}
    if verify:
        assert receipt.parent.is_dir() and not receipt.exists()
        assert load(window_receipt)["status"] == load(pricing_receipt)["status"] == "PASS"
        for path, digest in load(output/"source_hashes.json").items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
        saved = {r["id"]: r for r in load(output/"predictions.json")}
        assert len(saved) == 258 and set(saved) == {r["id"] for r in before}
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
    rows, folds, probed = [], [], set()
    refits = pollution = scalar = likelihood = gradients = capacities = 0
    max_error = 0.
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [fi[r["id"]] for r in originals]
            prep = prepare(past, targets)
            results, tuning = {}, {}
            for name, df in SPECS.items():
                results[name], tuning[name], info = fit_predict(past, targets, df, prep)
                refits += 1
                if verify:
                    scaler, x, projection, wn, means, grand, width, spectrum = prep[-1]
                    beta, args, flat = info
                    if df is not None:
                        check = sum(float(e/(e+tuning[name]["ridge"])) for e in spectrum)
                        assert abs(check-tuning[name]["effective_df"]) < 1e-8
                        capacities += 1
                    for r, p in zip(targets, results[name]):
                        v = scaler.transform(vectors([r]))[0]
                        kvals = []
                        for old in x:
                            d = sum(sum((v[i]-old[i])**2 for i in range(lo, hi))/(hi-lo)
                                    for lo, hi in ((0, 28), (28, 58), (58, 98)))/3
                            kvals.append(float(np.exp(-d/width)))
                        kv = np.array(kvals)
                        ct = kv-float(kv@wn)-means+grand
                        ph = np.r_[1., ct@projection] if df is not None else np.ones(1)
                        z = np.log(r["market_probability"])+BOUND*np.tanh(ph@beta/BOUND)
                        ex = np.array([float(np.exp(v-max(z))) for v in z])
                        np.testing.assert_allclose(p, ex/ex.sum(), atol=1e-10, rtol=0)
                        scalar += 1
                    if league not in probed:
                        changed = copy.deepcopy(targets)
                        for r in changed:
                            r.update(label=2, goals=[90, 80], xg=[50., 60.],
                                     process_statistics=[[99.]*8]*2, season="1900")
                        other, tune, _ = fit_predict(past, changed, df, prepare(past, changed))
                        np.testing.assert_allclose(results[name], other, atol=1e-12, rtol=0)
                        assert tune == tuning[name]
                        pollution += 1
                        changed_past = copy.deepcopy(past)
                        for r in changed_past:
                            r.update(label=2, goals=[90, 80], xg=[50., 60.])
                        cp = prepare(changed_past, targets)
                        np.testing.assert_array_equal(prep[0], cp[0])
                        np.testing.assert_array_equal(prep[1], cp[1])
                        np.testing.assert_array_equal(prep[-1][-1], cp[-1][-1])
                        q = np.random.default_rng(731).normal(0, .005, len(flat))
                        val, grad = objective(q, *args)
                        phi, offset, y, w, penalty = args
                        z = offset+BOUND*np.tanh(phi@q.reshape(-1, 3)/BOUND)
                        ll = np.array([float(np.log(sum(np.exp(v-max(v))))+max(v)-v[yi])
                                       for v, yi in zip(z, y)])
                        independent = w@ll/w.sum()+.5*np.sum(q.reshape(-1, 3)**2*penalty[:, None])
                        np.testing.assert_allclose(val, independent, atol=1e-12, rtol=0)
                        likelihood += 1
                        for k in sorted({0, len(q)//4, len(q)//2, 3*len(q)//4, len(q)-1}):
                            hi, lo = q.copy(), q.copy()
                            hi[k] += 1e-5
                            lo[k] -= 1e-5
                            err = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-grad[k])
                            assert err < 1e-6, err
                            max_error = max(max_error, err)
                            gradients += 1
            probed.add(league)
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets],
                          "squared_distance_width": prep[-1][-2], "spectral_tuning": tuning})
            for j, r in enumerate(originals):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for name, p in results.items():
                    arms[name] = p[j]
                    arms[name+"_incumbent50"] = (.5*np.array(p[j])+.5*best).tolist()
                row = {**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                       "arms": arms}
                if verify:
                    sr = saved[row["id"]]
                    assert all(row[k] == sr[k] for k in row if k != "arms")
                    for name in arms:
                        np.testing.assert_allclose(arms[name], sr["arms"][name], atol=1e-10, rtol=0)
                rows.append(row)
        print(day, len(rows), refits, "verified" if verify else "trained", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    if verify:
        assert summary == load(output/"summary.json")
        saved_folds = load(output/"folds.json")
        assert len(folds) == len(saved_folds)
        for f, sf in zip(folds, saved_folds):
            assert all(f[k] == sf[k] for k in ("date", "league", "training_ids", "target_ids"))
            assert abs(f["squared_distance_width"]-sf["squared_distance_width"]) < 1e-12
            for name in SPECS:
                np.testing.assert_allclose(list(f["spectral_tuning"][name].values()),
                    list(sf["spectral_tuning"][name].values()), atol=1e-12, rtol=0)
        save(receipt, {"status": "PASS", "full_market_denominator": 258,
            "complete_refits": refits, "complete_folds": len(folds), "target_pollution_probes": pollution,
            "prior_label_independent_preprocessing_checks": pollution,
            "independent_scalar_predictions": scalar, "independent_likelihood_checks": likelihood,
            "gradient_coordinates": gradients, "max_gradient_error": max_error,
            "independent_effective_capacity_checks": capacities,
            "window_receipt": str(window_receipt), "pricing_receipt": str(pricing_receipt),
            "production_activation": False})
    else:
        for name, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(name+".json"), value)
        paths = list(load(source/"source_hashes.json"))+list(load(priced/"source_hashes.json"))
        paths += [str(source/"features.json"), str(priced/"features.json"), str(incumbent/"predictions.json"),
                  str(Path(__file__))]
        paths += [str(ROOT/"scripts"/name) for name in (
            "research_change_group_information.py", "research_change_local_error_kernel.py",
            "research_change_market_error_kernel.py", "research_change_three_seasons.py",
            "research_change_compact.py", "research_change_direction.py",
            "research_change_beta_allocation.py", "research_change_priced_conditional_count.py")]
        save(output/"source_hashes.json", {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths})
    print("PASS" if verify else sorted((k, v["hits"]) for k, v in summary["overall"].items()), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "priced", "incumbent", "output", "window-receipt", "pricing-receipt", "receipt"):
        parser.add_argument("--"+name)
    a = parser.parse_args()
    execute(*[Path(v).resolve() for v in (a.source, a.priced, a.incumbent, a.output)], a.verify,
            *[Path(v).resolve() if v else None for v in (a.window_receipt, a.pricing_receipt, a.receipt)])
