"""仅以更早真实组合预测误差学习趋势状态的核残差。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from sklearn.preprocessing import StandardScaler
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_direction import summarize

BOUND = .75
MINIMUM = 20
SPECS = {"global_error_ridge0.3": (None, .3),
         **{f"local_error_width{width}_ridge{ridge}": (width, ridge)
            for width in (.5, 2.) for ridge in (.3, 3.)}}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "full_market_denominator": 258, "minimum_prior_forecasts": MINIMUM,
          "cold_start": "unchanged_round22_best",
          "offset": "actual_earlier_round22_out_of_day_forecasts",
          "training_pool": "earlier_new_season_evaluation_forecasts_only",
          "state": "strength28_process30_style40_equal_group_distance",
          "kernel": "constant_plus_rbf", "specifications": SPECS,
          "logit_bound": BOUND, "selection": "no_selection_all_fixed_arms",
          "scope": "previously_inspected_historical_research",
          "untouched_holdout": False, "production_activation": False}


def vectors(rows):
    x = np.array([design(r) for r in rows])
    assert x.shape == (len(rows), 98) and np.isfinite(x).all()
    return x


def kernel(a, b, width):
    if width is None:
        return np.ones((len(a), len(b)))
    distances = sum(np.square(a[:, None, lo:hi]-b[None, :, lo:hi]).mean(axis=2)
                    for lo, hi in ((0, 28), (28, 58), (58, 98)))/3
    return 1.+np.exp(-distances/(2*width**2))


def objective(flat, phi, offset, y, ridge):
    beta = flat.reshape(phi.shape[1], 3)
    u = phi@beta
    t = np.tanh(u/BOUND)
    z = offset+BOUND*t
    loss = np.mean(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
    loss += .5*ridge*np.square(beta).sum()
    gradient = phi.T@((softmax(z, axis=1)-np.eye(3)[y])*(1-t*t))/len(y)+ridge*beta
    return float(loss), gradient.ravel()


def fit_predict(past, targets, spec, details=False):
    if len(past) < MINIMUM:
        p = [r["forecast"] for r in targets]
        return (p, None) if details else p
    width, ridge = spec
    scaler = StandardScaler().fit(vectors(past))
    x, t = scaler.transform(vectors(past)), scaler.transform(vectors(targets))
    k = kernel(x, x, width)
    values, basis = np.linalg.eigh(k)
    keep = values > 1e-10
    values, basis = values[keep], basis[:, keep]
    phi = basis*np.sqrt(values)
    projection = basis/np.sqrt(values)
    target_phi = kernel(t, x, width)@projection
    args = (phi, np.log([r["forecast"] for r in past]),
            np.array([r["label"] for r in past]), ridge)
    result = minimize(objective, np.zeros(phi.shape[1]*3), args=args, jac=True,
        method="L-BFGS-B", options={"maxiter": 400, "ftol": 1e-12, "gtol": 1e-7})
    assert result.success, result.message
    beta = result.x.reshape(phi.shape[1], 3)
    p = softmax(np.log([r["forecast"] for r in targets])+
                BOUND*np.tanh(target_phi@beta/BOUND), axis=1).tolist()
    info = (scaler, x, projection, beta, args, result.x)
    return (p, info) if details else p


def execute(source, incumbent, output, verify=False, window_receipt=None, receipt=None):
    raw = {r["id"]: r for r in load(source/"features.json")}
    before = load(incumbent/"predictions.json")
    assert len(before) == len({r["id"] for r in before}) == 258
    features = []
    for r in before:
        f = raw[r["id"]]
        assert all(f[k] == r[k] for k in ("date", "league", "label", "goals"))
        features.append({**f, "forecast": r["arms"]["gate_ridge3.0"]})
    if verify:
        assert receipt.parent.is_dir() and not receipt.exists()
        assert load(window_receipt)["status"] == "PASS"
        for path, digest in load(output/"source_hashes.json").items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
        saved = {r["id"]: r for r in load(output/"predictions.json")}
        assert len(saved) == 258 and set(saved) == {r["id"] for r in before}
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
    rows, folds, probed = [], [], set()
    refits = probes = gradients = scalar_predictions = likelihood_checks = 0
    max_error = 0.
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in features if r["league"] == league and r["date"] == day]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            learned = len(past) >= MINIMUM
            ps = {}
            for name, spec in SPECS.items():
                ps[name], info = fit_predict(past, targets, spec, details=True)
                refits += int(learned)
                if verify and learned:
                    scaler, x, projection, beta, args, flat = info
                    for r, p in zip(targets, ps[name]):
                        v = scaler.transform(vectors([r]))[0]
                        kvals = []
                        for old in x:
                            distance = sum(sum((v[i]-old[i])**2 for i in range(lo, hi))/(hi-lo)
                                           for lo, hi in ((0, 28), (28, 58), (58, 98)))/3
                            kvals.append(1. if spec[0] is None else
                                         1.+np.exp(-distance/(2*spec[0]**2)))
                        target_phi = np.array(kvals)@projection
                        z = np.log(r["forecast"])+BOUND*np.tanh(target_phi@beta/BOUND)
                        ex = np.array([float(np.exp(zj-max(z))) for zj in z])
                        np.testing.assert_allclose(p, ex/ex.sum(), atol=1e-11, rtol=0)
                        scalar_predictions += 1
                    if league not in probed:
                        changed = copy.deepcopy(targets)
                        for r in changed:
                            r.update(label=2, goals=[90, 80], xg=[50., 60.],
                                     process_statistics=[[99.]*8]*2, season="1900")
                        np.testing.assert_allclose(fit_predict(past, changed, spec), ps[name],
                                                  atol=1e-12, rtol=0)
                        probes += 1
                        q = np.random.default_rng(731).normal(0, .005, len(flat))
                        value, gradient = objective(q, *args)
                        phi, offset, y, ridge = args
                        z = offset+BOUND*np.tanh(phi@q.reshape(-1, 3)/BOUND)
                        independent = sum(float(np.log(sum(np.exp(v-max(v))))+max(v)-v[yi])
                                          for v, yi in zip(z, y))/len(y)
                        independent += .5*ridge*float(q@q)
                        np.testing.assert_allclose(value, independent, atol=1e-12, rtol=0)
                        likelihood_checks += 1
                        for index in sorted({0, len(q)//4, len(q)//2, 3*len(q)//4, len(q)-1}):
                            hi, lo = q.copy(), q.copy()
                            hi[index] += 1e-5
                            lo[index] -= 1e-5
                            error = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5
                                        -gradient[index])
                            assert error < 1e-6, error
                            max_error = max(max_error, error)
                            gradients += 1
            if learned:
                probed.add(league)
            folds.append({"date": day, "league": league, "learned": learned,
                          "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(originals):
                arms = {"market": r["arms"]["market"],
                        "round22_best": r["arms"]["gate_ridge3.0"]}
                arms.update({name: p[j] for name, p in ps.items()})
                row = {**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                       "arms": arms}
                if verify:
                    assert row == saved[row["id"]]
                rows.append(row)
        print(day, len(rows), refits, "verified" if verify else "trained", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    if verify:
        assert summary == load(output/"summary.json")
        assert folds == load(output/"folds.json")
        save(receipt, {"status": "PASS", "full_market_denominator": 258,
                      "complete_learned_model_refits": refits, "complete_folds": len(folds),
                      "target_pollution_probes": probes, "independent_scalar_predictions": scalar_predictions,
                      "independent_likelihood_checks": likelihood_checks,
                      "gradient_coordinates": gradients, "max_gradient_error": max_error,
                      "window_receipt": str(window_receipt), "production_activation": False})
    else:
        for n, v in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(n+".json"), v)
        paths = list(load(source/"source_hashes.json"))
        paths += [str(source/"features.json"), str(incumbent/"predictions.json"), str(Path(__file__)),
                  str(ROOT/"scripts/research_change_three_seasons.py"),
                  str(ROOT/"scripts/research_change_compact.py"),
                  str(ROOT/"scripts/research_change_direction.py")]
        save(output/"source_hashes.json", {
            p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths})
    print("PASS" if verify else sorted((k, v["hits"]) for k, v in summary["overall"].items()), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "incumbent", "output", "window-receipt", "receipt"):
        parser.add_argument("--"+name)
    a = parser.parse_args()
    execute(*[Path(v).resolve() for v in (a.source, a.incumbent, a.output)], a.verify,
            *[Path(v).resolve() if v else None for v in (a.window_receipt, a.receipt)])
