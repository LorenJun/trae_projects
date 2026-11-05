"""完整真实三盘训练交集的联赛独立有界核logit残差。"""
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
from scripts.research_change_group_information import prepare_inputs, weights
from scripts.research_change_local_error_kernel import vectors, kernel
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

BOUND = .75
SPECS = {"constant_market_error": None, "trend_kernel_ridge0.3": .3,
         "trend_kernel_ridge3.0": 3.}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "native_pool": 3686, "real_three_market_intersection": 1433,
          "full_market_denominator": 258, "offset": "actual_euro_probabilities",
          "old_season_weight": .25, "current_season_weight": 1.,
          "kernel": "RBF_width0.5_equal_strength_process_style_group_distance",
          "intercept_l2": .1, "kernel_l2_specs": SPECS,
          "logit_bound": BOUND, "selection": "all_fixed_arms_no_league_winner",
          "scope": "previously_inspected_historical_research",
          "untouched_holdout": False, "production_activation": False}


def objective(flat, phi, offset, y, w, penalty):
    beta = flat.reshape(phi.shape[1], 3)
    t = np.tanh(phi@beta/BOUND)
    z = offset+BOUND*t
    w = w/w.sum()
    value = w@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
    value += .5*np.sum(beta*beta*penalty[:, None])
    gradient = phi.T@((softmax(z, axis=1)-np.eye(3)[y])*(1-t*t)*w[:, None])
    gradient += beta*penalty[:, None]
    return float(value), gradient.ravel()


def prepare(past, targets):
    w = weights(past)
    scaler = StandardScaler().fit(vectors(past), sample_weight=w)
    x = scaler.transform(vectors(past))
    t = scaler.transform(vectors(targets))
    gram = kernel(x, x, .5)-1.
    eigenvalues, basis = np.linalg.eigh(gram)
    keep = eigenvalues > 1e-10
    eigenvalues, basis = eigenvalues[keep], basis[:, keep]
    projection = basis/np.sqrt(eigenvalues)
    phi = np.c_[np.ones(len(x)), basis*np.sqrt(eigenvalues)]
    target_phi = np.c_[np.ones(len(t)), (kernel(t, x, .5)-1.)@projection]
    return scaler, x, projection, phi, target_phi


def fit_predict(past, targets, ridge, prepared):
    scaler, x, projection, phi, target_phi = prepared
    if ridge is None:
        phi, target_phi = phi[:, :1], target_phi[:, :1]
    penalty = np.r_[.1, np.full(phi.shape[1]-1, 0. if ridge is None else ridge)]
    args = (phi, np.log([r["market_probability"] for r in past]),
            np.array([r["label"] for r in past]), weights(past), penalty)
    result = minimize(objective, np.zeros(phi.shape[1]*3), args=args, jac=True,
        method="L-BFGS-B", options={"maxiter": 400, "ftol": 1e-12, "gtol": 1e-7})
    assert result.success, result.message
    beta = result.x.reshape(phi.shape[1], 3)
    p = softmax(np.log([r["market_probability"] for r in targets])+
                BOUND*np.tanh(target_phi@beta/BOUND), axis=1).tolist()
    return p, (beta, args, result.x)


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
    refits = pollution = scalar_checks = likelihood = gradients = 0
    max_error = 0.
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [fi[r["id"]] for r in originals]
            assert len(past) >= 30 and {r["label"] for r in past} == {0, 1, 2}
            prep = prepare(past, targets)
            results = {}
            for name, ridge in SPECS.items():
                results[name], info = fit_predict(past, targets, ridge, prep)
                refits += 1
                if verify:
                    scaler, x, projection, _, _ = prep
                    beta, args, flat = info
                    for r, p in zip(targets, results[name]):
                        v = scaler.transform(vectors([r]))[0]
                        kvals = []
                        for old in x:
                            d = sum(sum((v[i]-old[i])**2 for i in range(lo, hi))/(hi-lo)
                                    for lo, hi in ((0, 28), (28, 58), (58, 98)))/3
                            kvals.append(np.exp(-d/(2*.5**2)))
                        ph = np.r_[1., np.array(kvals)@projection] if ridge is not None else np.ones(1)
                        z = np.log(r["market_probability"])+BOUND*np.tanh(ph@beta/BOUND)
                        ex = np.array([float(np.exp(v-max(z))) for v in z])
                        np.testing.assert_allclose(p, ex/ex.sum(), atol=1e-11, rtol=0)
                        scalar_checks += 1
                    if league not in probed:
                        changed = copy.deepcopy(targets)
                        for r in changed:
                            r.update(label=2, goals=[90, 80], xg=[50., 60.],
                                     process_statistics=[[99.]*8]*2, season="1900")
                        changed_p, _ = fit_predict(past, changed, ridge, prepare(past, changed))
                        np.testing.assert_allclose(results[name], changed_p, atol=1e-12, rtol=0)
                        pollution += 1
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
                            error = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-grad[k])
                            assert error < 1e-6, error
                            max_error = max(max_error, error)
                            gradients += 1
            probed.add(league)
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(originals):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for name, p in results.items():
                    arms[name] = p[j]
                    arms[name+"_incumbent50"] = (.5*np.array(p[j])+.5*best).tolist()
                row = {**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                       "arms": arms}
                if verify:
                    assert row == saved[row["id"]]
                rows.append(row)
        print(day, len(rows), refits, "verified" if verify else "trained", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    if verify:
        assert summary == load(output/"summary.json") and folds == load(output/"folds.json")
        save(receipt, {"status": "PASS", "full_market_denominator": 258,
            "complete_model_refits": refits, "complete_folds": len(folds),
            "target_pollution_probes": pollution, "independent_scalar_predictions": scalar_checks,
            "independent_likelihood_checks": likelihood, "gradient_coordinates": gradients,
            "max_gradient_error": max_error, "window_receipt": str(window_receipt),
            "pricing_receipt": str(pricing_receipt), "production_activation": False})
    else:
        for name, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(name+".json"), value)
        paths = list(load(source/"source_hashes.json"))+list(load(priced/"source_hashes.json"))
        paths += [str(source/"features.json"), str(priced/"features.json"),
                  str(incumbent/"predictions.json"), str(Path(__file__)),
                  str(ROOT/"scripts/research_change_group_information.py"),
                  str(ROOT/"scripts/research_change_local_error_kernel.py"),
                  str(ROOT/"scripts/research_change_three_seasons.py"),
                  str(ROOT/"scripts/research_change_compact.py"),
                  str(ROOT/"scripts/research_change_direction.py"),
                  str(ROOT/"scripts/research_change_beta_allocation.py"),
                  str(ROOT/"scripts/research_change_priced_conditional_count.py")]
        save(output/"source_hashes.json", {
            p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths})
    print("PASS" if verify else sorted((k, v["hits"]) for k, v in summary["overall"].items()), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "priced", "incumbent", "output", "window-receipt", "pricing-receipt", "receipt"):
        parser.add_argument("--"+name)
    a = parser.parse_args()
    execute(*[Path(v).resolve() for v in (a.source, a.priced, a.incumbent, a.output)], a.verify,
            *[Path(v).resolve() if v else None for v in (a.window_receipt, a.pricing_receipt, a.receipt)])
