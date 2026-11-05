"""真实大小球进球率的原生变化残差，固定条件分配并积分全部计数。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import gammaln
from scipy.stats import poisson as scipy_poisson
from sklearn.preprocessing import StandardScaler
from scripts.research_change_beta_allocation import joint_inputs
from scripts.research_change_priced_goal_distribution import poisson
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_direction import summarize

SPECS = {"priced_count_ridge03": .3, "priced_count_ridge3": 3.}
CONDITIONAL = "even_draw_ridge03"


def objective(beta, X, offset, total, weights, ridge):
    bounded = .5*np.tanh(X@beta/.5)
    log_rate = offset+bounded
    rate = np.exp(log_rate)
    w = weights/weights.sum()
    value = w@(rate-total*log_rate+gammaln(total+1))+.5*ridge*(beta@beta)
    grad = X.T@(w*(rate-total)*(1-(bounded/.5)**2))+ridge*beta
    return float(value), grad


def prepare(past):
    weights = np.array([1. if r["season"] == "2026" else .25 for r in past])
    X = np.array([design(r) for r in past])
    scaler = StandardScaler().fit(X, sample_weight=weights)
    X = np.c_[np.ones(len(past)), scaler.transform(X)]
    return scaler, (X, np.log([r["priced_features"][2] for r in past]),
                    np.array([sum(r["goals"]) for r in past]), weights)


def fit_predict(past, targets, ridge):
    scaler, args = prepare(past)
    result = minimize(objective, np.zeros(args[0].shape[1]), args=(*args, ridge),
                      jac=True, method="L-BFGS-B",
                      options={"maxiter": 300, "ftol": 1e-12, "gtol": 1e-7})
    assert result.success, result.message
    T = np.c_[np.ones(len(targets)), scaler.transform([design(r) for r in targets])]
    offsets = np.log([r["priced_features"][2] for r in targets])
    rates = np.exp(offsets+.5*np.tanh(T@result.x/.5))
    distributions = [poisson(rate) for rate in rates]
    distributions = [(v/v.sum()).tolist() for v in distributions]
    return rates.tolist(), distributions


def execute(source, priced, incumbent, conditional, output, verify, conditional_receipt, receipt):
    features, before = joint_inputs(source, priced, incumbent)
    fi = {r["id"]: r for r in features}
    previous = {r["id"]: r for r in load(conditional/"predictions.json")}
    assert set(previous) == {r["id"] for r in before}
    source_folds = {(r["league"], r["date"]): r for r in load(conditional/"folds.json")}
    if verify:
        assert receipt.parent.is_dir() and not receipt.exists()
        assert load(conditional_receipt)["status"] == "PASS"
        for bundle in (conditional, output):
            for path, digest in load(bundle/"source_hashes.json").items():
                assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
        saved = load(output/"predictions.json")
        si = {r["id"]: r for r in saved}
        assert len(si) == len(saved) == 258 and set(si) == set(previous)
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
    rows, folds, refits, probes, integrals, count_checks = [], [], 0, 0, 0, 0
    likelihoods, gradients, max_error, probed = 0, 0, 0., set()
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [fi[r["id"]] for r in originals]
            fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in targets]}
            for key in ("training_ids", "target_ids"):
                assert fold[key] == source_folds[league, day][key]
            folds.append(fold)
            results = {}
            for name, ridge in SPECS.items():
                results[name] = fit_predict(past, targets, ridge)
                refits += 1
                if verify and league not in probed:
                    changed = copy.deepcopy(targets)
                    for r in changed:
                        r.update(label=2, goals=[80, 90], xg=[30., 40.],
                                 process_statistics=[[99.]*8]*2, season="1900")
                    assert fit_predict(past, changed, ridge) == results[name]
                    probes += 1
                    _, args = prepare(past)
                    beta = np.random.default_rng(731).normal(0., .005, args[0].shape[1])
                    value, gradient = objective(beta, *args, ridge)
                    rate = np.exp(args[1]+.5*np.tanh(args[0]@beta/.5))
                    independent = -np.average(scipy_poisson.logpmf(args[2], rate),
                                               weights=args[3])+.5*ridge*(beta@beta)
                    np.testing.assert_allclose(value, independent, atol=1e-12, rtol=0)
                    likelihoods += 1
                    for k in (0, 1, 18, 23, len(beta)-1):
                        hi, lo = beta.copy(), beta.copy()
                        hi[k] += 1e-5
                        lo[k] -= 1e-5
                        finite = (objective(hi, *args, ridge)[0]-objective(lo, *args, ridge)[0])/2e-5
                        error = abs(finite-gradient[k])
                        assert error < 1e-6, (k, error)
                        max_error = max(max_error, error)
                        gradients += 1
            probed.add(league)
            for j, original in enumerate(originals):
                base = previous[original["id"]]
                assert all(base[key] == original[key] for key in (
                    "id", "date", "league", "label", "goals"))
                q = np.array(base["even_draw_evidence"][CONDITIONAL]["outcome_given_count"])
                assert q.shape == (81, 3) and (q >= 0).all()
                np.testing.assert_allclose(q.sum(axis=1), 1., atol=1e-12, rtol=0)
                best = np.array(original["arms"]["gate_ridge3.0"])
                arms = {"market": original["arms"]["market"], "round22_best": best.tolist()}
                evidence = {}
                for name, (rates, distributions) in results.items():
                    counts = np.array(distributions[j])
                    p = counts@q
                    arms[name] = p.tolist()
                    evidence[name] = {"market_total_rate": targets[j]["priced_features"][2],
                        "corrected_total_rate": rates[j], "total_count_probabilities": counts.tolist()}
                    for w in (.25, .5):
                        arms[name+"_incumbent"+str(int(w*100))] = (w*p+(1-w)*best).tolist()
                    if verify:
                        independent_counts = scipy_poisson.pmf(np.arange(81), rates[j])
                        independent_counts /= independent_counts.sum()
                        np.testing.assert_allclose(counts, independent_counts, atol=1e-12, rtol=0)
                        count_checks += 1
                        independent = [sum(float(mass)*float(v[c]) for mass, v in zip(counts, q))
                                       for c in range(3)]
                        np.testing.assert_allclose(p, independent, atol=1e-12, rtol=0)
                        integrals += 1
                row = {**{k: original[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")},
                    "priced_count_evidence": evidence, "arms": arms}
                if verify:
                    assert row == si[row["id"]]
                rows.append(row)
        print(day, len(rows), refits, "priced count verified" if verify else "priced count trained",
              flush=True)
    values = summarize(rows, list(rows[0]["arms"]))
    if verify:
        assert folds == load(output/"folds.json")
        for key, value in values.items():
            assert value == load(output/"summary.json")[key]
        save(receipt, {"status": "PASS", "full_market_denominator": 258,
            "complete_model_refits": refits, "target_pollution_probes": probes,
            "independent_poisson_distributions": count_checks, "scalar_integrals": integrals,
            "independent_likelihood_checks": likelihoods, "gradient_coordinates": gradients,
            "max_gradient_error": max_error, "conditional_receipt": str(conditional_receipt),
            "untouched_holdout": False, "production_activation": False})
    else:
        policy = {**load(source/"policy.json"), "native_training_pool": 3686,
            "priced_training_intersection": 1433, "full_market_denominator": 258,
            "rate_offset": "verified_actual_totals_price_rate",
            "residual": "native98_plus_intercept_bounded_log_rate_05",
            "conditional_allocation": "fixed_round80_even_draw_ridge03_inspected_research",
            "target_count_consumed": False, "target_xg_consumed": False,
            "count_support": "finite_poisson_0_to_80_normalized",
            "untouched_holdout": False, "production_activation": False}
        for name, value in (("predictions", rows), ("folds", folds), ("specs", SPECS),
                            ("summary", {**values, "policy": policy})):
            save(output/(name+".json"), value)
        paths = list(load(conditional/"source_hashes.json"))
        paths += [str(conditional/"predictions.json"), str(conditional/"folds.json"),
                  str(Path(__file__))]
        save(output/"source_hashes.json", {
            path: hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in paths})
    print("PASS" if verify else sorted((n, m["hits"]) for n, m in values["overall"].items()),
          flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "priced", "incumbent", "conditional", "output",
                 "conditional-receipt", "receipt"):
        parser.add_argument("--"+name)
    args = parser.parse_args()
    execute(*[Path(v).resolve() for v in (
        args.source, args.priced, args.incumbent, args.conditional, args.output)],
        args.verify, *[Path(v).resolve() if v else None for v in (
            args.conditional_receipt, args.receipt)])
