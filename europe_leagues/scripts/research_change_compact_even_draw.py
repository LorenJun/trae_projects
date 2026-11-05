"""固定22项对称节奏特征学习偶数计数平局残差，完整逐日独立联赛核验。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import expit, logit
from scipy.stats import betabinom
from sklearn.preprocessing import StandardScaler
from scripts.research_change_beta_allocation import joint_inputs
from scripts.research_change_even_draw_residual import (
    fit_allocation, allocation_means, draw_objective, fit_draw, independent_integral)
from scripts.research_change_priced_conditional_count import count_evidence
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

SPECS = {"compact_even_draw_ridge03": .3, "compact_even_draw_ridge3": 3.}
FEATURES = [
    "abs_x50_long_gap", "x51_long_total", "abs_x54_minus_abs_x50_gap_change",
    "x55_minus_x51_total_change", "x50_squared", "x51_squared",
    "count_eq2", "count_eq4", "count_ge6", "min_count8_over8",
] + [f"{numeric}_times_{regime}" for numeric in (
    "abs_long_gap", "long_total", "gap_change", "total_change")
    for regime in ("eq2", "eq4", "ge6")]


def vector(row, total):
    x = row["change_features"]
    numeric = [abs(x[50]), x[51], abs(x[54])-abs(x[50]),
               x[55]-x[51], x[50]**2, x[51]**2]
    regime = [float(total == 2), float(total == 4), float(total >= 6),
              min(total, 8)/8]
    result = numeric+regime+[v*r for v in numeric[:4] for r in regime[:3]]
    assert len(result) == len(FEATURES) == 22 and np.isfinite(result).all()
    return result


def prepare_draw(past, base):
    even = [r for r in past if sum(r["goals"]) > 0 and sum(r["goals"]) % 2 == 0]
    weights = np.array([1. if r["season"] == "2026" else .25 for r in even])
    totals = np.array([sum(r["goals"]) for r in even])
    mean = allocation_means(even, base)
    kappa = 2.+np.exp(base[1][-1])
    tie = betabinom.pmf(totals//2, totals, mean*kappa, (1-mean)*kappa)
    X = np.array([vector(r, n) for r, n in zip(even, totals)])
    scaler = StandardScaler().fit(X, sample_weight=weights)
    return scaler, (np.c_[np.ones(len(X)), scaler.transform(X)],
        logit(np.clip(tie, 1e-12, 1-1e-12)),
        np.array([r["label"] == 1 for r in even], dtype=float), weights)


def predict(targets, base, scaler, beta):
    means = allocation_means(targets, base)
    kappa = float(2.+np.exp(base[1][-1]))
    ps, evidence = [], []
    for row, mean in zip(targets, means):
        counts = np.array(count_evidence(row)["total_count_probabilities"])
        n = np.arange(len(counts))
        home = betabinom.sf(n//2, n, mean*kappa, (1-mean)*kappa)
        away = betabinom.cdf((n-1)//2, n, mean*kappa, (1-mean)*kappa)
        tie = np.where(n % 2 == 0, betabinom.pmf(
            n//2, n, mean*kappa, (1-mean)*kappa), 0.)
        even = np.arange(2, len(counts), 2)
        T = np.c_[np.ones(len(even)), scaler.transform([vector(row, t) for t in even])]
        tie[even] = expit(logit(np.clip(tie[even], 1e-12, 1-1e-12))
                          +.75*np.tanh(T@beta/.75))
        ratio = np.divide(home, home+away, out=np.zeros_like(home), where=home+away > 0)
        q = np.c_[(1-tie)*ratio, tie, (1-tie)*(1-ratio)]
        q[0] = [0., 1., 0.]
        np.testing.assert_allclose(q.sum(axis=1), 1., atol=1e-12, rtol=0)
        p = counts@q
        np.testing.assert_allclose(p.sum(), 1., atol=1e-12, rtol=0)
        ps.append(p.tolist())
        evidence.append({"total_count_probabilities": counts.tolist(),
            "mean_home_share": float(mean), "allocation_concentration": kappa,
            "draw_given_count": tie.tolist(), "outcome_given_count": q.tolist()})
    return ps, evidence


def execute(source, priced, incumbent, baseline, output, verify, base_receipt, receipt):
    features, before = joint_inputs(source, priced, incumbent)
    fi = {r["id"]: r for r in features}
    base_rows = {r["id"]: r for r in load(baseline/"predictions.json")}
    assert set(base_rows) == {r["id"] for r in before} and len(before) == 258
    if verify:
        assert receipt.parent.is_dir() and not receipt.exists()
        assert load(base_receipt)["status"] == "PASS"
        for bundle in (baseline, output):
            for path, digest in load(bundle/"source_hashes.json").items():
                assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
        saved = load(output/"predictions.json")
        si = {r["id"]: r for r in saved}
        assert len(si) == len(saved) == 258
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
    rows, folds, probed = [], [], set()
    refits = probes = integrals = likelihoods = gradients = 0
    max_error = 0.
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [fi[r["id"]] for r in originals]
            folds.append({"date": day, "league": league,
                "training_ids": [r["id"] for r in past],
                "even_positive_training_ids": [r["id"] for r in past
                    if sum(r["goals"]) > 0 and sum(r["goals"]) % 2 == 0],
                "target_ids": [r["id"] for r in targets]})
            base = fit_allocation(past)
            scaler, args = prepare_draw(past, base)
            refits += 1
            results = {}
            for name, ridge in SPECS.items():
                beta = fit_draw(args, ridge)
                results[name] = predict(targets, base, scaler, beta)
                refits += 1
                if verify and league not in probed:
                    changed = copy.deepcopy(targets)
                    for r in changed:
                        r.update(label=2, goals=[80, 90], xg=[30., 40.],
                                 process_statistics=[[99.]*8]*2, season="1900")
                    assert predict(changed, base, scaler, beta) == results[name]
                    probes += 1
                    params = np.random.default_rng(731).normal(0., .005, len(beta))
                    value, gradient = draw_objective(params, *args, ridge)
                    q = expit(args[1]+.75*np.tanh(args[0]@params/.75))
                    independent = -np.average(args[2]*np.log(q)+(1-args[2])*np.log1p(-q),
                        weights=args[3])+.5*ridge*(params@params)
                    np.testing.assert_allclose(value, independent, atol=1e-12, rtol=0)
                    likelihoods += 1
                    for k in range(len(params)):
                        hi, lo = params.copy(), params.copy()
                        hi[k] += 1e-5
                        lo[k] -= 1e-5
                        finite = (draw_objective(hi, *args, ridge)[0]
                                  -draw_objective(lo, *args, ridge)[0])/2e-5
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
                    baseline_e = base_rows[r["id"]]["beta_allocation_evidence"][
                        "beta_allocation_ridge10"]
                    for key in ("mean_home_share", "allocation_concentration",
                                "total_count_probabilities"):
                        assert es[j][key] == baseline_e[key]
                    for w in (.25, .5):
                        arms[name+"_incumbent"+str(int(100*w))] = (
                            w*np.array(ps[j])+(1-w)*best).tolist()
                    if verify:
                        np.testing.assert_allclose(independent_integral(es[j]), ps[j],
                                                   atol=1e-12, rtol=0)
                        integrals += 1
                row = {**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")},
                    "compact_even_draw_evidence": evidence, "arms": arms}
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
            "independent_allocation_marginals": integrals,
            "independent_likelihood_checks": likelihoods, "gradient_coordinates": gradients,
            "max_gradient_error": max_error, "base_receipt": str(base_receipt),
            "training_allocation_offsets": "in_sample_strictly_prior_not_OOF",
            "untouched_holdout": False, "production_activation": False})
    else:
        policy = {**load(source/"policy.json"), "native_training_pool": 3686,
            "priced_training_intersection": 1433, "full_market_denominator": 258,
            "draw_features": FEATURES, "feature_count_excluding_intercept": 22,
            "draw_training": "strictly_prior_same_league_even_positive_counts",
            "training_allocation_offsets": "in_sample_strictly_prior_not_OOF",
            "draw_residual": "bounded_logit_075_preserve_nondraw_home_away_ratio",
            "allocation_base": "fixed_beta_ridge10_previously_inspected_research",
            "zero_count": "must_draw", "odd_count": "cannot_draw",
            "target_count_consumed": False, "target_xg_consumed": False,
            "count_support": "verified_market_poisson_finite_0_to_80",
            "untouched_holdout": False, "production_activation": False}
        for name, value in (("predictions", rows), ("folds", folds), ("specs", SPECS),
                            ("summary", {**values, "policy": policy})):
            save(output/(name+".json"), value)
        paths = list(load(baseline/"source_hashes.json"))
        paths += [str(baseline/"predictions.json"), str(Path(__file__)),
                  str(ROOT/"scripts/research_change_even_draw_residual.py")]
        save(output/"source_hashes.json", {
            path: hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in paths})
    print("PASS" if verify else sorted((n, m["hits"]) for n, m in values["overall"].items()),
          flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "priced", "incumbent", "baseline", "output", "base-receipt", "receipt"):
        parser.add_argument("--"+name)
    a = parser.parse_args()
    execute(*[Path(v).resolve() for v in (
        a.source, a.priced, a.incumbent, a.baseline, a.output)], a.verify,
        *[Path(v).resolve() if v else None for v in (a.base_receipt, a.receipt)])
