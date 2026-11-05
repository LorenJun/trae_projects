"""固定市场进球率、分开惩罚平局混合，并以严格更早时间留出选择启用。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logit, gammaln
from scipy.stats import poisson, skellam
from sklearn.preprocessing import StandardScaler
from scripts.research_change_beta_allocation import joint_inputs
from scripts.research_change_diagonal_score_mixture import vector, FEATURES, independent_marginal
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

SPECS = {"diagonal_only_ridge001": .001, "diagonal_only_ridge01": .01}
MAX_MIXTURE = .35
PRIOR_MIXTURE = .03
INTERCEPT_RIDGE = .0001


def weights(rows):
    return np.array([1. if r["season"] == "2026" else .25 for r in rows])


def eta(beta, X):
    return MAX_MIXTURE*expit(logit(PRIOR_MIXTURE/MAX_MIXTURE)+X@beta)


def score_logs(rows):
    rates = np.array([r["priced_features"][:2] for r in rows])
    goals = np.array([r["goals"] for r in rows])
    base = np.sum(goals*np.log(rates)-rates-gammaln(goals+1), axis=1)
    lam = np.sqrt(rates.prod(axis=1))
    diagonal = np.where(goals[:, 0] == goals[:, 1],
        goals[:, 0]*np.log(lam)-lam-gammaln(goals[:, 0]+1), -np.inf)
    return base, diagonal


def objective(beta, X, base, diagonal, w, ridge):
    mixture = eta(beta, X)
    a, b = np.log1p(-mixture)+base, np.log(mixture)+diagonal
    logp = np.logaddexp(a, b)
    responsibility = np.exp(b-logp)
    w = w/w.sum()
    penalty = np.r_[INTERCEPT_RIDGE, np.full(len(beta)-1, ridge)]
    derivative = ((1-responsibility)*mixture/(1-mixture)-responsibility)
    derivative *= 1-mixture/MAX_MIXTURE
    loss = -w@logp+.5*np.dot(penalty, beta*beta)
    gradient = X.T@(w*derivative)+penalty*beta
    return float(loss), gradient


def fit(rows, ridge):
    w = weights(rows)
    scaler = StandardScaler().fit([vector(r) for r in rows], sample_weight=w)
    X = np.c_[np.ones(len(rows)), scaler.transform([vector(r) for r in rows])]
    base, diagonal = score_logs(rows)
    result = minimize(objective, np.zeros(X.shape[1]), args=(X, base, diagonal, w, ridge),
        jac=True, method="L-BFGS-B", bounds=[(-8., 8.)]+[(None, None)]*(X.shape[1]-1),
        options={"maxiter": 500, "ftol": 1e-12, "gtol": 1e-7})
    assert result.success, result.message
    return scaler, result.x


def predict(rows, fitted):
    mixture = np.zeros(len(rows))
    if fitted is not None:
        scaler, beta = fitted
        X = np.c_[np.ones(len(rows)), scaler.transform([vector(r) for r in rows])]
        mixture = eta(beta, X)
    ps, evidence = [], []
    for r, mix in zip(rows, mixture):
        home, away = r["priced_features"][:2]
        p = (1-mix)*np.array([skellam.sf(0, home, away), skellam.pmf(0, home, away),
                             skellam.cdf(-1, home, away)])
        p[1] += mix
        np.testing.assert_allclose(p.sum(), 1., atol=1e-12, rtol=0)
        ps.append(p.tolist())
        evidence.append({"home_rate": float(home), "away_rate": float(away),
            "diagonal_rate": float(np.sqrt(home*away)), "diagonal_weight": float(mix)})
    return ps, evidence


def independent_score_loss(rows, evidence):
    goals = np.array([r["goals"] for r in rows])
    h = np.array([e["home_rate"] for e in evidence])
    a = np.array([e["away_rate"] for e in evidence])
    mix = np.array([e["diagonal_weight"] for e in evidence])
    diag = np.array([e["diagonal_rate"] for e in evidence])
    base = poisson.pmf(goals[:, 0], h)*poisson.pmf(goals[:, 1], a)
    diagonal = np.where(goals[:, 0] == goals[:, 1], poisson.pmf(goals[:, 0], diag), 0.)
    return float(-np.average(np.log((1-mix)*base+mix*diagonal), weights=weights(rows)))


def select(past):
    days = sorted({r["date"] for r in past})
    split = days[max(1, int(.8*len(days)))]
    train = [r for r in past if r["date"] < split]
    valid = [r for r in past if r["date"] >= split]
    assert max(r["date"] for r in train) < min(r["date"] for r in valid)
    fits, scores = {}, {}
    # Ordering makes ties retain the independent market score model.
    names = ["pricing_scores", *SPECS]
    for name in names:
        fits[name] = None if name == "pricing_scores" else fit(train, SPECS[name])
        _, e = predict(valid, fits[name])
        base, diag = score_logs(valid)
        mix = np.array([q["diagonal_weight"] for q in e])
        if name == "pricing_scores":
            logp = base
        else:
            logp = np.logaddexp(np.log1p(-mix)+base, np.log(mix)+diag)
        scores[name] = float(-np.average(logp, weights=weights(valid)))
        np.testing.assert_allclose(scores[name], independent_score_loss(valid, e),
                                   atol=1e-12, rtol=0)
    chosen = min(names, key=scores.__getitem__) if len(train) >= 80 and len(valid) >= 20 else names[0]
    return chosen, {"split_date": split, "inner_training_ids": [r["id"] for r in train],
        "inner_validation_ids": [r["id"] for r in valid], "validation_score_nll": scores,
        "chosen": chosen, "selection_minimum_train": 80, "selection_minimum_valid": 20}


def execute(source, priced, incumbent, output, verify, window_receipt, pricing_receipt, receipt):
    features, before = joint_inputs(source, priced, incumbent)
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
    refits = probes = marginals = likelihoods = gradients = selection_checks = 0
    max_error = 0.
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [fi[r["id"]] for r in originals]
            chosen, selection = select(past)
            selection_checks += 3
            refits += 2
            folds.append({"date": day, "league": league,
                "training_ids": [r["id"] for r in past],
                "target_ids": [r["id"] for r in targets], "selection": selection})
            results = {"pricing_scores": predict(targets, None)}
            for name, ridge in SPECS.items():
                fitted = fit(past, ridge)
                results[name] = predict(targets, fitted)
                refits += 1
                if verify and league not in probed:
                    changed = copy.deepcopy(targets)
                    for r in changed:
                        r.update(label=2, goals=[80, 90], xg=[30., 40.],
                                 process_statistics=[[99.]*8]*2, season="1900")
                    assert predict(changed, fitted) == results[name]
                    probes += 1
                    scaler, _ = fitted
                    X = np.c_[np.ones(len(past)), scaler.transform([vector(r) for r in past])]
                    base, diag = score_logs(past)
                    params = np.random.default_rng(731).normal(0., .1, X.shape[1])
                    args = (X, base, diag, weights(past), ridge)
                    loss, gradient = objective(params, *args)
                    evidence = predict(past, (scaler, params))[1]
                    penalty = np.r_[INTERCEPT_RIDGE, np.full(len(params)-1, ridge)]
                    independent = independent_score_loss(past, evidence)+.5*np.dot(penalty, params*params)
                    np.testing.assert_allclose(loss, independent, atol=1e-12, rtol=0)
                    likelihoods += 1
                    for k in range(len(params)):
                        hi, lo = params.copy(), params.copy()
                        hi[k] += 1e-5
                        lo[k] -= 1e-5
                        finite = (objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5
                        error = abs(finite-gradient[k])
                        assert error < 1e-6, (k, error)
                        max_error = max(max_error, error)
                        gradients += 1
            probed.add(league)
            results["nested_diagonal"] = results[chosen]
            for j, r in enumerate(originals):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                evidence = {}
                for name, (ps, es) in results.items():
                    arms[name], evidence[name] = ps[j], es[j]
                    if name != "pricing_scores":
                        for w in (.25, .5):
                            arms[name+"_incumbent"+str(int(100*w))] = (
                                w*np.array(ps[j])+(1-w)*best).tolist()
                    if verify:
                        np.testing.assert_allclose(independent_marginal(es[j]), ps[j], atol=1e-12, rtol=0)
                        marginals += 1
                row = {**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                       "diagonal_only_evidence": evidence, "selected_model": chosen, "arms": arms}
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
            "complete_outer_and_inner_refits": refits, "target_pollution_probes": probes,
            "independent_score_matrix_marginals": marginals,
            "independent_inner_validation_likelihood_checks": selection_checks,
            "independent_training_likelihood_checks": likelihoods,
            "gradient_coordinates": gradients, "max_gradient_error": max_error,
            "window_receipt": str(window_receipt), "pricing_receipt": str(pricing_receipt),
            "untouched_holdout": False, "production_activation": False})
    else:
        policy = {**load(source/"policy.json"), "native_training_pool": 3686,
            "priced_training_intersection": 1433, "full_market_denominator": 258,
            "features": FEATURES, "parameter_count_per_model": 9, "slopes_l2": SPECS,
            "intercept_l2": INTERCEPT_RIDGE, "intercept_bounds": [-8, 8],
            "max_diagonal_weight": MAX_MIXTURE, "zero_parameter_weight": PRIOR_MIXTURE,
            "market_rates": "fixed_original_real_pricing_no_native_rate_correction",
            "inner_split": "first_80_percent_unique_prior_days_train_last_20_percent_validate",
            "selection_loss": "season_weighted_joint_score_NLL",
            "selection_candidates": ["pricing_scores", *SPECS],
            "all_outer_training_dates_strictly_before_target": True,
            "target_result_consumed": False, "prediction_support": "infinite_integer_joint_scores",
            "market_repricing_after_mixture": False, "legacy_format_inference_retained": True,
            "untouched_holdout": False, "production_activation": False}
        for name, value in (("predictions", rows), ("folds", folds), ("specs", SPECS),
                            ("summary", {**values, "policy": policy})):
            save(output/(name+".json"), value)
        paths = list(load(source/"source_hashes.json"))+list(load(priced/"source_hashes.json"))
        paths += [str(source/"features.json"), str(priced/"features.json"),
            str(incumbent/"predictions.json"), str(Path(__file__)),
            str(ROOT/"scripts/research_change_diagonal_score_mixture.py"),
            str(ROOT/"scripts/research_change_beta_allocation.py"),
            str(ROOT/"scripts/research_change_priced_conditional_count.py")]
        save(output/"source_hashes.json", {
            path: hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in paths})
    print("PASS" if verify else sorted((n, m["hits"]) for n, m in values["overall"].items()), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "priced", "incumbent", "output",
                 "window-receipt", "pricing-receipt", "receipt"):
        parser.add_argument("--"+name)
    a = parser.parse_args()
    execute(*[Path(v).resolve() for v in (a.source, a.priced, a.incumbent, a.output)], a.verify,
        *[Path(v).resolve() if v else None for v in (a.window_receipt, a.pricing_receipt, a.receipt)])
