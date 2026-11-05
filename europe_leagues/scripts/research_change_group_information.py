"""更早时间留出检验三组原生特征相对真实欧赔的增量信息。"""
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
from scripts.research_change_beta_allocation import joint_inputs
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_direction import summarize

GROUPS = {"strength": (0, 28), "process": (28, 58), "style": (58, 98)}
RIDGE = 3.
BOUND = .6


def weights(rows):
    return np.array([1. if r["season"] == "2026" else .25 for r in rows])


def vector(row, group):
    lo, hi = GROUPS[group]
    v = design(row)
    assert len(v) == 98
    return v[lo:hi]


def objective(flat, X, offset, y, w):
    beta = flat.reshape(3, X.shape[1])
    correction = BOUND*np.tanh(X@beta.T/BOUND)
    z = offset+correction
    p = softmax(z, axis=1)
    w = w/w.sum()
    penalty = np.r_[.1, np.full(X.shape[1]-1, RIDGE)]
    loss = w@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
    loss += .5*np.sum(beta*beta*penalty)
    derivative = (p-np.eye(3)[y])*(1-(correction/BOUND)**2)
    gradient = (w[:, None]*derivative).T@X+beta*penalty
    return float(loss), gradient.ravel()


def fit(rows, group):
    w = weights(rows)
    scaler = StandardScaler().fit([vector(r, group) for r in rows], sample_weight=w)
    X = np.c_[np.ones(len(rows)), scaler.transform([vector(r, group) for r in rows])]
    args = (X, np.log([r["market_probability"] for r in rows]),
            np.array([r["label"] for r in rows]), w)
    result = minimize(objective, np.zeros(3*X.shape[1]), args=args, jac=True,
        method="L-BFGS-B", options={"maxiter": 400, "ftol": 1e-12, "gtol": 1e-7})
    assert result.success, result.message
    return scaler, result.x


def predict(rows, group, fitted):
    offset = np.log([r["market_probability"] for r in rows])
    if group == "market":
        return [r["market_probability"] for r in rows]
    scaler, params = fitted
    T = np.c_[np.ones(len(rows)), scaler.transform([vector(r, group) for r in rows])]
    correction = BOUND*np.tanh(T@params.reshape(3, T.shape[1]).T/BOUND)
    return softmax(offset+correction, axis=1).tolist()


def loss(rows, probabilities):
    y = [r["label"] for r in rows]
    return float(-np.average(np.log(np.array(probabilities)[np.arange(len(rows)), y]),
                             weights=weights(rows)))


def prepare_inputs(source, priced, incumbent):
    features, before = joint_inputs(source, priced, incumbent)
    prices = {r["id"]: r for r in load(priced/"features.json")}
    features = [{**r, "market_probability": prices[r["id"]]["arms"]["market"]} for r in features]
    assert all(np.isfinite(r["market_probability"]).all() and
               min(r["market_probability"]) > 0 for r in features)
    return features, before


def execute(source, priced, incumbent, output, verify, window_receipt, pricing_receipt, receipt):
    features, before = prepare_inputs(source, priced, incumbent)
    fi = {r["id"]: r for r in features}
    if verify:
        assert receipt.parent.is_dir() and not receipt.exists()
        assert load(window_receipt)["status"] == load(pricing_receipt)["status"] == "PASS"
        for path, digest in load(output/"source_hashes.json").items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
        saved = load(output/"predictions.json")
        si = {r["id"]: r for r in saved}
        assert len(si) == len(saved) == 258 and set(si) == {r["id"] for r in before}
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
    rows, folds, probed = [], [], set()
    refits = probes = gradients = independent_predictions = 0
    max_error = 0.
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [fi[r["id"]] for r in originals]
            days = sorted({r["date"] for r in past})
            split = days[int(.8*len(days))]
            inner = [r for r in past if r["date"] < split]
            valid = [r for r in past if r["date"] >= split]
            assert inner and valid and max(r["date"] for r in inner) < split < day
            scores = {"market": loss(valid, predict(valid, "market", None))}
            results = {}
            for group in GROUPS:
                scores[group] = loss(valid, predict(valid, group, fit(inner, group)))
                fitted = fit(past, group)
                results[group] = predict(targets, group, fitted)
                refits += 2
                if verify and league not in probed:
                    changed = copy.deepcopy(targets)
                    for r in changed:
                        r.update(label=2, goals=[80, 90], xg=[30., 40.],
                                 process_statistics=[[99.]*8]*2, season="1900")
                    assert predict(changed, group, fitted) == results[group]
                    probes += 1
                    scaler, params = fitted
                    X = np.c_[np.ones(len(past)), scaler.transform([vector(r, group) for r in past])]
                    offset = np.log([r["market_probability"] for r in past])
                    y = np.array([r["label"] for r in past])
                    p = np.random.default_rng(731).normal(0., .005, len(params))
                    args = (X, offset, y, weights(past))
                    value, gradient = objective(p, *args)
                    probabilities = predict(past, group, (scaler, p))
                    penalty = np.r_[.1, np.full(X.shape[1]-1, RIDGE)]
                    independent = loss(past, probabilities)+.5*np.sum(p.reshape(3, -1)**2*penalty)
                    np.testing.assert_allclose(value, independent, atol=1e-12, rtol=0)
                    for k in (0, 1, X.shape[1]-1, X.shape[1], len(p)-1):
                        hi, lo = p.copy(), p.copy()
                        hi[k] += 1e-5
                        lo[k] -= 1e-5
                        finite = (objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5
                        error = abs(finite-gradient[k])
                        assert error < 1e-6, (k, error)
                        max_error = max(max_error, error)
                        gradients += 1
                if verify:
                    scaler, params = fitted
                    for r, probability in zip(targets, results[group]):
                        x = np.r_[1., scaler.transform([vector(r, group)])[0]]
                        corrections = [BOUND*np.tanh(sum(a*b for a, b in zip(x, beta))/BOUND)
                                       for beta in params.reshape(3, -1)]
                        z = np.log(r["market_probability"])+corrections
                        ex = np.array([float(np.exp(v-max(z))) for v in z])
                        np.testing.assert_allclose(ex/ex.sum(), probability, atol=1e-12, rtol=0)
                        independent_predictions += 1
            probed.add(league)
            chosen = min(["market", *GROUPS], key=scores.__getitem__)
            if len(inner) < 80 or len(valid) < 20:
                chosen = "market"
            results["selected_group"] = predict(targets, "market", None) if chosen == "market" else results[chosen]
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                "target_ids": [r["id"] for r in targets], "split_date": split,
                "inner_training_ids": [r["id"] for r in inner],
                "inner_validation_ids": [r["id"] for r in valid],
                "validation_nll": scores, "chosen": chosen})
            for j, r in enumerate(originals):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for group, ps in results.items():
                    arms[group] = ps[j]
                    for weight in (.25, .5):
                        arms[group+"_incumbent"+str(int(weight*100))] = (
                            weight*np.array(ps[j])+(1-weight)*best).tolist()
                row = {**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                       "arms": arms, "selected_group": chosen}
                if verify:
                    assert row == si[row["id"]]
                rows.append(row)
        print(day, len(rows), refits, "verified" if verify else "trained", flush=True)
    values = summarize(rows, list(rows[0]["arms"]))
    if verify:
        assert folds == load(output/"folds.json")
        for key, value in values.items():
            assert value == load(output/"summary.json")[key]
        save(receipt, {"status": "PASS", "full_market_denominator": 258,
            "complete_outer_inner_refits": refits, "target_pollution_probes": probes,
            "independent_scalar_predictions": independent_predictions,
            "gradient_coordinates": gradients, "max_gradient_error": max_error,
            "complete_temporal_selection_folds": len(folds), "independent_likelihood_probes": 15,
            "window_receipt": str(window_receipt), "pricing_receipt": str(pricing_receipt),
            "production_activation": False, "untouched_holdout": False})
    else:
        policy = {**load(source/"policy.json"), "native_training_pool": 3686,
            "priced_training_intersection": 1433, "full_market_denominator": 258,
            "groups_zero_based_slice": GROUPS, "slopes_l2": RIDGE, "intercept_l2": .1,
            "train_and_infer_logit_bound": BOUND, "old_weight": .25,
            "base": "actual_euro_market_probabilities",
            "inner_split": "80_percent_unique_prior_days_train_20_percent_validation",
            "selection_loss": "weighted_1X2_NLL", "minimum_inner_train_valid": [80, 20],
            "target_result_consumed": False, "production_activation": False, "untouched_holdout": False}
        for name, value in (("predictions", rows), ("folds", folds),
                            ("summary", {**values, "policy": policy})):
            save(output/(name+".json"), value)
        paths = list(load(source/"source_hashes.json"))+list(load(priced/"source_hashes.json"))
        paths += [str(source/"features.json"), str(priced/"features.json"),
                  str(incumbent/"predictions.json"), str(Path(__file__)),
                  str(ROOT/"scripts/research_change_beta_allocation.py"),
                  str(ROOT/"scripts/research_change_priced_conditional_count.py")]
        save(output/"source_hashes.json", {
            path: hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in paths})
    print("PASS" if verify else sorted((k, v["hits"]) for k, v in values["overall"].items()), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "priced", "incumbent", "output", "window-receipt", "pricing-receipt", "receipt"):
        parser.add_argument("--"+name)
    a = parser.parse_args()
    execute(*[Path(v).resolve() for v in (a.source, a.priced, a.incumbent, a.output)], a.verify,
        *[Path(v).resolve() if v else None for v in (a.window_receipt, a.pricing_receipt, a.receipt)])
