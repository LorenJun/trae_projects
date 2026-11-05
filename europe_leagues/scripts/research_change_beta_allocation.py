"""更早真实比分学习进球份额与Beta二项离散度，对市场计数分布积分。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import betaln, digamma, expit, gammaln, logit
from scipy.stats import betabinom
from sklearn.preprocessing import StandardScaler
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_priced_conditional_count import inputs, count_evidence
from scripts.research_change_direction import summarize

SPECS = {"beta_allocation_ridge3": 3., "beta_allocation_ridge10": 10.}
PRIOR_THETA = np.log(48.)


def objective(params, X, offset, home, total, weights, ridge):
    raw = X @ params[:-1]
    bounded = .75*np.tanh(raw/.75)
    s = expit(offset+bounded)
    mean = .02+.96*s
    kappa = 2.+np.exp(params[-1])
    a, b = kappa*mean, kappa*(1-mean)
    logp = (gammaln(total+1)-gammaln(home+1)-gammaln(total-home+1)
            +betaln(home+a, total-home+b)-betaln(a, b))
    da = digamma(home+a)-digamma(a)
    db = digamma(total-home+b)-digamma(b)
    dm = kappa*(da-db)
    dk = mean*da+(1-mean)*db-digamma(total+kappa)+digamma(kappa)
    w = weights/weights.sum()
    loss = -w@logp+.5*ridge*np.square(params[:-1]).sum()
    loss += .01*(params[-1]-PRIOR_THETA)**2
    grad_beta = -X.T@(w*dm*.96*s*(1-s)*(1-(bounded/.75)**2))+ridge*params[:-1]
    grad_theta = -w@dk*np.exp(params[-1])+.02*(params[-1]-PRIOR_THETA)
    return float(loss), np.r_[grad_beta, grad_theta]


def allocation_offset(rows):
    share = np.array([r["priced_features"][0]/r["priced_features"][2] for r in rows])
    assert ((share > 0) & (share < 1)).all()
    # Invert the same bounded-mean link used in the objective.
    return logit(np.clip((share-.02)/.96, 1e-6, 1-1e-6))


def prepare(past):
    positive = [r for r in past if sum(r["goals"]) > 0]
    weights = np.array([1. if r["season"] == "2026" else .25 for r in positive])
    X = np.array([design(r) for r in positive])
    scaler = StandardScaler().fit(X, sample_weight=weights)
    X = np.c_[np.ones(len(X)), scaler.transform(X)]
    goals = np.array([r["goals"] for r in positive])
    return scaler, (X, allocation_offset(positive), goals[:, 0], goals.sum(axis=1), weights)


def integrate(counts, mean, kappa):
    n = np.arange(len(counts))
    a, b = mean*kappa, (1-mean)*kappa
    p = np.array([counts@betabinom.sf(n//2, n, a, b),
                  counts@(np.where(n % 2 == 0, betabinom.pmf(n//2, n, a, b), 0.)),
                  counts@betabinom.cdf((n-1)//2, n, a, b)])
    np.testing.assert_allclose(p.sum(), 1., atol=1e-12, rtol=0)
    return p.tolist()


def fit_predict(past, targets, ridge):
    scaler, args = prepare(past)
    initial = np.r_[np.zeros(args[0].shape[1]), PRIOR_THETA]
    result = minimize(objective, initial, args=(*args, ridge), jac=True,
                      method="L-BFGS-B", bounds=[(None, None)]*(len(initial)-1)+[(-3., 8.)],
                      options={"maxiter": 250, "ftol": 1e-12, "gtol": 1e-7})
    assert result.success, result.message
    T = np.c_[np.ones(len(targets)), scaler.transform([design(r) for r in targets])]
    mean = .02+.96*expit(allocation_offset(targets)+.75*np.tanh(T@result.x[:-1]/.75))
    kappa = float(2.+np.exp(result.x[-1]))
    evidences = [{"total_count_probabilities": count_evidence(r)["total_count_probabilities"],
                  "mean_home_share": float(m), "allocation_concentration": kappa}
                 for r, m in zip(targets, mean)]
    return [integrate(np.array(e["total_count_probabilities"]), e["mean_home_share"], kappa)
            for e in evidences], evidences


def joint_inputs(source, priced, incumbent):
    features, _, prices, before = inputs(source, priced, incumbent)
    merged = []
    for r in features:
        if r["id"] not in prices:
            continue
        p = prices[r["id"]]
        assert all(r[k] == p[k] for k in (
            "id", "date", "league", "season", "label", "goals", "home_id", "away_id"))
        merged.append({**r, "priced_features": p["priced_features"]})
    assert len(merged) == len(prices) == 1433
    return merged, before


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
    rows, folds, refits, probes, marginals, gradients, likelihoods = [], [], 0, 0, 0, 0, 0
    max_gradient_error, probed = 0., set()
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [fi[r["id"]] for r in originals]
            fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                    "positive_training_ids": [r["id"] for r in past if sum(r["goals"]) > 0],
                    "target_ids": [r["id"] for r in originals]}
            folds.append(fold)
            results = {}
            for name, ridge in SPECS.items():
                results[name] = fit_predict(past, targets, ridge)
                refits += 1
                if verify and league not in probed:
                    altered = copy.deepcopy(targets)
                    for r in altered:
                        r.update(label=2, goals=[80, 90], xg=[30., 40.],
                                 process_statistics=[[99.]*8]*2, season="1900")
                    changed, evidence = fit_predict(past, altered, ridge)
                    np.testing.assert_allclose(changed, results[name][0], atol=1e-12, rtol=0)
                    assert evidence == results[name][1]
                    probes += 1
                    _, args = prepare(past)
                    params = np.r_[np.random.default_rng(731).normal(0, .005, args[0].shape[1]),
                                   PRIOR_THETA-.5]
                    value, grad = objective(params, *args, ridge)
                    mean = .02+.96*expit(args[1]+.75*np.tanh(args[0]@params[:-1]/.75))
                    kappa = 2.+np.exp(params[-1])
                    independent = -np.average(betabinom.logpmf(
                        args[2], args[3], mean*kappa, (1-mean)*kappa), weights=args[4])
                    independent += .5*ridge*np.square(params[:-1]).sum()
                    independent += .01*(params[-1]-PRIOR_THETA)**2
                    np.testing.assert_allclose(independent, value, atol=1e-12, rtol=0)
                    likelihoods += 1
                    for k in (0, 1, 18, 23, len(params)-1):
                        high, low = params.copy(), params.copy()
                        high[k] += 1e-5
                        low[k] -= 1e-5
                        finite = (objective(high, *args, ridge)[0]-objective(low, *args, ridge)[0])/2e-5
                        error = abs(finite-grad[k])
                        assert error < 1e-6, (k, error)
                        max_gradient_error = max(max_gradient_error, error)
                        gradients += 1
            probed.add(league)
            for j, original in enumerate(originals):
                best = np.array(original["arms"]["gate_ridge3.0"])
                arms = {"market": original["arms"]["market"], "round22_best": best.tolist()}
                evidence_out = {}
                for name, (ps, evidences) in results.items():
                    arms[name], evidence_out[name] = ps[j], evidences[j]
                    for weight in (.25, .5):
                        arms[name+"_incumbent"+str(int(weight*100))] = (
                            weight*np.array(ps[j])+(1-weight)*best).tolist()
                    if verify:
                        e = evidences[j]
                        independent = np.zeros(3)
                        for n, mass in enumerate(e["total_count_probabilities"]):
                            q = betabinom.pmf(np.arange(n+1), n,
                                              e["mean_home_share"]*e["allocation_concentration"],
                                              (1-e["mean_home_share"])*e["allocation_concentration"])
                            for h, allocation in enumerate(q):
                                c = 0 if 2*h > n else 1 if 2*h == n else 2
                                independent[c] += mass*allocation
                        np.testing.assert_allclose(independent, ps[j], atol=1e-12, rtol=0)
                        marginals += 1
                row = {**{k: original[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")},
                    "beta_allocation_evidence": evidence_out, "arms": arms}
                if verify:
                    assert row == si[row["id"]]
                rows.append(row)
        print(day, len(rows), refits, "beta allocation verified" if verify else "beta allocation trained",
              flush=True)
    summary_values = summarize(rows, list(rows[0]["arms"]))
    if verify:
        assert folds == load(output/"folds.json")
        summary = load(output/"summary.json")
        for k, v in summary_values.items():
            assert v == summary[k]
        save(receipt, {"status": "PASS", "full_market_denominator": 258,
                      "complete_model_refits": refits, "target_pollution_probes": probes,
                      "independent_allocation_marginals": marginals,
                      "independent_likelihood_checks": likelihoods,
                      "gradient_coordinates": gradients, "max_gradient_error": max_gradient_error,
                      "window_receipt": str(window_receipt), "pricing_receipt": str(pricing_receipt),
                      "untouched_holdout": False, "production_activation": False})
    else:
        policy = {**load(source/"policy.json"), "native_training_pool": 3686,
                  "priced_training_intersection": 1433, "full_market_denominator": 258,
                  "mean_offset": "verified_priced_home_share",
                  "concentration": "league_specific_positive_count_likelihood_with_fixed_prior",
                  "positive_counts_training_only": True, "target_count_consumed": False,
                  "count_distribution": "verified_market_poisson_0_to_80",
                  "untouched_holdout": False, "production_activation": False}
        for name, v in (("predictions", rows), ("folds", folds), ("specs", SPECS),
                        ("summary", {**summary_values, "policy": policy})):
            save(output/(name+".json"), v)
        paths = [source/"features.json", source/"source_hashes.json", priced/"features.json",
                 priced/"source_hashes.json", incumbent/"predictions.json", Path(__file__),
                 ROOT/"scripts/research_change_priced_conditional_count.py",
                 ROOT/"scripts/research_change_conditional_count.py",
                 ROOT/"scripts/research_change_priced_goal_distribution.py",
                 ROOT/"scripts/research_change_three_seasons.py",
                 ROOT/"scripts/research_change_compact.py", ROOT/"scripts/research_change_direction.py"]
        save(output/"source_hashes.json", {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print("PASS" if verify else sorted((n, m["hits"]) for n, m in summary_values["overall"].items()),
          flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "priced", "incumbent", "output", "window-receipt", "pricing-receipt", "receipt"):
        parser.add_argument("--"+name)
    args = parser.parse_args()
    execute(*[Path(v).resolve() for v in (args.source, args.priced, args.incumbent, args.output)],
            args.verify, *[Path(v).resolve() if v else None for v in (
                args.window_receipt, args.pricing_receipt, args.receipt)])
