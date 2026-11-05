"""赛果仅用于诊断有界平局层的松弛可行上界；禁止作为预测输出。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import linprog
from scipy.special import expit, logit
from scipy.stats import betabinom
from scripts.research_change_three_seasons import load, save


def diagnose(source, baseline, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    for bundle in (source, baseline):
        for path, digest in load(bundle/"source_hashes.json").items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    rows = load(source/"predictions.json")
    base = {r["id"]: r for r in load(baseline/"predictions.json")}
    assert len(rows) == len(base) == 258 and {r["id"] for r in rows} == set(base)
    reach = {str(w): [0, 0, 0] for w in (.25, .5, 1.)}
    details, max_error, max_violation = [], 0., 0.
    for r in rows:
        assert all(r[k] == base[r["id"]][k] for k in ("date", "league", "label", "goals"))
        e = base[r["id"]]["beta_allocation_evidence"]["beta_allocation_ridge10"]
        c = np.array(e["total_count_probabilities"])
        n = np.arange(len(c))
        a = e["mean_home_share"]*e["allocation_concentration"]
        b = (1-e["mean_home_share"])*e["allocation_concentration"]
        tie = np.where(n % 2 == 0, betabinom.pmf(n//2, n, a, b), 0.)
        home, away = betabinom.sf(n//2, n, a, b), betabinom.cdf((n-1)//2, n, a, b)
        ratio = np.divide(home, home+away, out=np.zeros_like(home), where=home+away > 0)
        ev = np.arange(2, len(c), 2)
        lower = expit(logit(np.clip(tie[ev], 1e-12, 1-1e-12))-.75)
        upper = expit(logit(np.clip(tie[ev], 1e-12, 1-1e-12))+.75)
        q = np.c_[(1-tie)*ratio, tie, (1-tie)*(1-ratio)]
        q[0] = [0., 1., 0.]
        coeff = np.c_[-ratio[ev], np.ones(len(ev)), -(1-ratio[ev])].T*c[ev]
        origin = c@q-coeff@tie[ev]
        for weight in (.25, .5, 1.):
            fixed = (1-weight)*np.array(r["arms"]["round22_best"])+weight*origin
            C = weight*coeff
            label = r["label"]
            other = [j for j in range(3) if j != label]
            A = np.array([np.r_[C[j]-C[label], 1.] for j in other])
            B = np.array([fixed[label]-fixed[j] for j in other])
            result = linprog(np.r_[np.zeros(len(ev)), -1.], A_ub=A, b_ub=B,
                bounds=list(zip(lower, upper))+[(None, None)], method="highs",
                options={"primal_feasibility_tolerance": 1e-9,
                         "dual_feasibility_tolerance": 1e-9})
            assert result.success, result.message
            d, margin = result.x[:-1], float(result.x[-1])
            probability = fixed+C@d
            # Rebuild directly by scalar count accumulation, independently of the LP affine form.
            scalar = np.zeros(3)
            replacement = dict(zip(ev, d))
            for total, mass in enumerate(c):
                if total == 0:
                    scalar[1] += mass
                    continue
                draw = replacement.get(total, tie[total])
                scalar += mass*np.array([(1-draw)*ratio[total], draw,
                                          (1-draw)*(1-ratio[total])])
            scalar = weight*scalar+(1-weight)*np.array(r["arms"]["round22_best"])
            np.testing.assert_allclose(scalar, probability, atol=1e-12, rtol=0)
            violation = max(0., float(np.max(A@result.x-B)),
                float(np.max(lower-d)), float(np.max(d-upper)))
            assert violation < 1e-8
            max_violation = max(max_violation, violation)
            max_error = max(max_error, float(abs(probability.sum()-1)))
            # Inclusive near ties deliberately overstate possible successes: conservative upper bound.
            reachable = margin >= -1e-8
            reach[str(weight)][label] += int(reachable)
            details.append({"id": r["id"], "weight": weight, "actual_label": label,
                "max_min_class_margin": margin, "relaxed_reachable": reachable})
    save(receipt, {"status": "PASS_DIAGNOSTIC_ONLY", "full_market_denominator": 258,
        "oracle_uses_target_label": True, "not_predictive_accuracy": True,
        "not_production_activation": True, "independent_per_count_residuals_allowed": True,
        "logit_bound": .75, "allocation_base": "round79_beta_ridge10",
        "count_distribution": "fixed_market_poisson_0_to_80",
        "inclusive_margin_tolerance": 1e-8, "linear_programs": len(details),
        "independent_scalar_rebuilds": len(details), "max_probability_sum_error": max_error,
        "max_constraint_violation": max_violation, "reachable_correct_by_class": reach,
        "relaxed_reachable_total": {k: sum(v) for k, v in reach.items()},
        "details": details, "source_hashes": {
            str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in (
                source/"predictions.json", baseline/"predictions.json", Path(__file__))}})
    print({k: sum(v) for k, v in reach.items()}, "diagnostic bounds only", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "baseline", "receipt"):
        parser.add_argument("--"+name, required=True)
    args = parser.parse_args()
    diagnose(*[Path(v).resolve() for v in (args.source, args.baseline, args.receipt)])
