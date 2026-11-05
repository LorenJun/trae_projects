"""同联赛更早比分学习动态进球率与对角平局混合成分。"""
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
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

SPECS = {"diagonal_score_ridge03": .3, "diagonal_score_ridge3": 3.}
FEATURES = ["x50", "x51", "x54_minus_x50", "x55_minus_x51",
            "abs_x50", "x50_squared", "x51_squared", "abs_x54_minus_abs_x50"]
MAX_MIXTURE = .35
PRIOR_MIXTURE = .03


def vector(row):
    x = row["change_features"]
    values = [x[50], x[51], x[54]-x[50], x[55]-x[51], abs(x[50]),
              x[50]**2, x[51]**2, abs(x[54])-abs(x[50])]
    assert len(values) == 8 and np.isfinite(values).all()
    return values


def components(params, X, offsets):
    beta = params.reshape(3, X.shape[1])
    bounded = .5*np.tanh(X@beta[:2].T/.5)
    rates = np.exp(offsets+bounded)
    eta = MAX_MIXTURE*expit(logit(PRIOR_MIXTURE/MAX_MIXTURE)+X@beta[2])
    diagonal_rate = np.sqrt(rates[:, 0]*rates[:, 1])
    return rates, eta, diagonal_rate, bounded


def objective(params, X, offsets, goals, weights, ridge):
    rates, eta, diagonal_rate, bounded = components(params, X, offsets)
    independent_logp = np.sum(goals*np.log(rates)-rates-gammaln(goals+1), axis=1)
    is_draw = goals[:, 0] == goals[:, 1]
    diagonal_logp = goals[:, 0]*np.log(diagonal_rate)-diagonal_rate-gammaln(goals[:, 0]+1)
    lp1 = np.log1p(-eta)+independent_logp
    lp2 = np.where(is_draw, np.log(eta)+diagonal_logp, -np.inf)
    logp = np.logaddexp(lp1, lp2)
    responsibility = np.exp(lp2-logp)
    weights = weights/weights.sum()
    rate_loss = -(1-responsibility[:, None])*(goals-rates)
    rate_loss -= responsibility[:, None]*.5*(goals[:, :1]-diagonal_rate[:, None])
    rate_loss *= 1-(bounded/.5)**2
    mixture_loss = ((1-responsibility)*eta/(1-eta)-responsibility)*(1-eta/MAX_MIXTURE)
    gradient = np.vstack([(weights[:, None]*rate_loss).T@X,
                          (weights*mixture_loss)@X])
    loss = -weights@logp+.5*ridge*(params@params)
    return float(loss), gradient.ravel()+ridge*params


def prepare(past):
    weights = np.array([1. if r["season"] == "2026" else .25 for r in past])
    scaler = StandardScaler().fit([vector(r) for r in past], sample_weight=weights)
    X = np.c_[np.ones(len(past)), scaler.transform([vector(r) for r in past])]
    offsets = np.log([r["priced_features"][:2] for r in past])
    return scaler, (X, offsets, np.array([r["goals"] for r in past]), weights)


def fit(past, ridge):
    scaler, args = prepare(past)
    result = minimize(objective, np.zeros(3*args[0].shape[1]), args=(*args, ridge),
        method="L-BFGS-B", jac=True, options={"maxiter": 500, "ftol": 1e-12, "gtol": 1e-7})
    assert result.success, result.message
    return scaler, result.x


def predict(targets, fitted):
    scaler, params = fitted
    X = np.c_[np.ones(len(targets)), scaler.transform([vector(r) for r in targets])]
    offsets = np.log([r["priced_features"][:2] for r in targets])
    rates, eta, diagonal_rate, _ = components(params, X, offsets)
    probabilities, evidence = [], []
    for (home, away), mix, draw_rate in zip(rates, eta, diagonal_rate):
        p = (1-mix)*np.array([skellam.sf(0, home, away), skellam.pmf(0, home, away),
                             skellam.cdf(-1, home, away)])
        p[1] += mix
        np.testing.assert_allclose(p.sum(), 1., atol=1e-12, rtol=0)
        assert (p > 0).all()
        probabilities.append(p.tolist())
        evidence.append({"home_rate": float(home), "away_rate": float(away),
            "diagonal_rate": float(draw_rate), "diagonal_weight": float(mix)})
    return probabilities, evidence


def independent_marginal(evidence):
    # Theoretical model has infinite support. This separate numerical check truncates at 80.
    n = np.arange(81)
    h, a = poisson.pmf(n, evidence["home_rate"]), poisson.pmf(n, evidence["away_rate"])
    diagonal = poisson.pmf(n, evidence["diagonal_rate"])
    assert max(1-h.sum(), 1-a.sum(), 1-diagonal.sum()) < 1e-12
    matrix = (1-evidence["diagonal_weight"])*np.outer(h, a)
    matrix[np.diag_indices(81)] += evidence["diagonal_weight"]*diagonal
    return np.array([np.tril(matrix, -1).sum(), np.trace(matrix), np.triu(matrix, 1).sum()])


def independent_likelihood(params, args, ridge):
    rates, eta, diagonal_rate, _ = components(params, args[0], args[1])
    goals, weights = args[2:]
    base = poisson.pmf(goals[:, 0], rates[:, 0])*poisson.pmf(goals[:, 1], rates[:, 1])
    diag = np.where(goals[:, 0] == goals[:, 1],
                    poisson.pmf(goals[:, 0], diagonal_rate), 0.)
    return -np.average(np.log((1-eta)*base+eta*diag), weights=weights)+.5*ridge*(params@params)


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
    refits = probes = marginals = likelihoods = gradients = 0
    max_error = 0.
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [fi[r["id"]] for r in originals]
            folds.append({"date": day, "league": league,
                "training_ids": [r["id"] for r in past], "target_ids": [r["id"] for r in targets]})
            results = {}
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
                    _, args = prepare(past)
                    params = np.random.default_rng(731).normal(0., .025, len(fitted[1]))
                    loss, gradient = objective(params, *args, ridge)
                    np.testing.assert_allclose(loss, independent_likelihood(params, args, ridge),
                                               atol=1e-12, rtol=0)
                    likelihoods += 1
                    for k in range(len(params)):
                        hi, lo = params.copy(), params.copy()
                        hi[k] += 1e-5
                        lo[k] -= 1e-5
                        finite = (objective(hi, *args, ridge)[0]-objective(lo, *args, ridge)[0])/2e-5
                        error = abs(finite-gradient[k])
                        assert error < 1e-6, (k, error)
                        max_error = max(max_error, error)
                        gradients += 1
            probed.add(league)
            for j, r in enumerate(originals):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                evidence = {}
                for name, (ps, es) in results.items():
                    arms[name], evidence[name] = ps[j], es[j]
                    for weight in (.25, .5):
                        arms[name+"_incumbent"+str(int(100*weight))] = (
                            weight*np.array(ps[j])+(1-weight)*best).tolist()
                    if verify:
                        np.testing.assert_allclose(independent_marginal(es[j]), ps[j],
                                                   atol=1e-12, rtol=0)
                        marginals += 1
                row = {**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")},
                    "joint_score_mixture_evidence": evidence, "arms": arms}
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
            "complete_model_refits": refits, "target_pollution_probes": probes,
            "independent_score_matrix_marginals": marginals,
            "independent_scipy_score_likelihood_checks": likelihoods,
            "gradient_coordinates": gradients, "max_gradient_error": max_error,
            "window_receipt": str(window_receipt), "pricing_receipt": str(pricing_receipt),
            "untouched_holdout": False, "production_activation": False})
    else:
        policy = {**load(source/"policy.json"), "native_training_pool": 3686,
            "priced_training_intersection": 1433, "full_market_denominator": 258,
            "features": FEATURES, "parameter_count": 27,
            "score_model": "independent_poisson_mixture_diagonal_poisson",
            "diagonal_poisson_rate": "sqrt_corrected_home_rate_times_away_rate",
            "maximum_diagonal_mixture": MAX_MIXTURE, "zero_parameter_diagonal_weight": PRIOR_MIXTURE,
            "log_rate_bound": .5, "old_weight": .25,
            "training": "all_strictly_prior_same_league_goals_including_zero",
            "target_result_consumed": False, "legacy_format_inference_retained": True,
            "prediction_support": "infinite_nonnegative_integer_joint_scores",
            "independent_check_support": "0_to_80_each_team_tail_less_1e_minus12",
            "untouched_holdout": False, "production_activation": False}
        for name, value in (("predictions", rows), ("folds", folds), ("specs", SPECS),
                            ("summary", {**values, "policy": policy})):
            save(output/(name+".json"), value)
        paths = list(load(priced/"source_hashes.json"))
        paths += list(load(source/"source_hashes.json"))
        paths += [str(priced/"features.json"), str(source/"features.json"),
                  str(incumbent/"predictions.json"), str(Path(__file__)),
                  str(ROOT/"scripts/research_change_beta_allocation.py"),
                  str(ROOT/"scripts/research_change_priced_conditional_count.py")]
        save(output/"source_hashes.json", {
            path: hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in paths})
    print("PASS" if verify else sorted((n, m["hits"]) for n, m in values["overall"].items()),
          flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "priced", "incumbent", "output",
                 "window-receipt", "pricing-receipt", "receipt"):
        parser.add_argument("--"+name)
    a = parser.parse_args()
    execute(*[Path(v).resolve() for v in (a.source, a.priced, a.incumbent, a.output)], a.verify,
        *[Path(v).resolve() if v else None for v in (a.window_receipt, a.pricing_receipt, a.receipt)])
