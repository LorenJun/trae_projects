"""用更早联赛计数先验补足分布尾部，保留原始研究输出。"""
import argparse
import copy
import hashlib
from math import exp, lgamma, log
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.stats import binom, poisson
from scripts.research_change_three_seasons import load, save
from scripts.research_change_count_allocation import marginal
from scripts.research_change_direction import summarize

SMOOTHING = .1


def rebuild(source, counts_source):
    features = load(source/"features.json")
    fi = {r["id"]: r for r in features}
    original = load(counts_source/"predictions.json")
    folds = load(counts_source/"folds.json")
    assert len(fi) == len(features) == 3686 and len(original) == 258
    fold_index = {(r["league"], r["date"]): r for r in folds}
    rows, independent, priors = [], 0, {}
    for original_row in original:
        r = copy.deepcopy(original_row)
        key = r["league"], r["date"]
        if key not in priors:
            ids = [q["id"] for q in features if q["league"] == r["league"] and q["date"] < r["date"]]
            assert ids == fold_index[key]["training_ids"]
            assert r["id"] in fold_index[key]["target_ids"]
            weights = [.25 if fi[k]["season"] != "2026" else 1. for k in ids]
            lam = sum(w*sum(fi[k]["goals"]) for k, w in zip(ids, weights))/sum(weights)
            prior = np.array([exp(n*log(lam)-lam-lgamma(n+1)) for n in range(81)])
            prior /= prior.sum()
            independent_prior = poisson.pmf(np.arange(81), lam)
            independent_prior /= independent_prior.sum()
            np.testing.assert_allclose(prior, independent_prior, atol=1e-12, rtol=0)
            priors[key] = prior, lam
        prior, lam = priors[key]
        assert all(r[k] == fi[r["id"]][k] for k in ("date", "league", "label", "goals"))
        best = np.array(r["arms"]["round22_best"])
        for name, evidence in r["latent_score_distribution"].items():
            old = np.array(evidence["total_count_probabilities"])
            assert len(old) <= 81
            padded = np.pad(old, (0, 81-len(old)))
            counts = (1-SMOOTHING)*padded+SMOOTHING*prior
            assert (counts > 0).all()
            np.testing.assert_allclose(counts.sum(), 1., atol=1e-12, rtol=0)
            evidence["total_count_probabilities"] = counts.tolist()
            share = evidence["home_allocation_probability"]
            p = np.array(marginal(counts, share))
            scalar = np.zeros(3)
            for n, mass in enumerate(counts):
                scalar[0] += mass*binom.sf(n//2, n, share)
                scalar[1] += mass*(binom.pmf(n//2, n, share) if n % 2 == 0 else 0.)
                scalar[2] += mass*binom.cdf((n-1)//2, n, share)
            np.testing.assert_allclose(p, scalar, atol=1e-12, rtol=0)
            independent += 1
            r["arms"][name] = p.tolist()
            for base, vector in (("market", np.array(r["arms"]["market"])), ("round22_best", best)):
                for weight in (.25, .5):
                    r["arms"][name+"_"+base+str(int(100*weight))] = (
                        weight*p+(1-weight)*vector).tolist()
        r["past_only_count_prior_mean"] = lam
        rows.append(r)
    return rows, folds, independent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "counts-source", "output", "count-receipt", "receipt"):
        parser.add_argument("--"+name)
    args = parser.parse_args()
    source, counts_source, output = [Path(v).resolve() for v in (
        args.source, args.counts_source, args.output)]
    rows, folds, checks = rebuild(source, counts_source)
    if args.verify:
        receipt = Path(args.receipt).resolve()
        assert receipt.parent.is_dir() and not receipt.exists()
        assert load(Path(args.count_receipt).resolve())["status"] == "PASS"
        for path, digest in load(output/"source_hashes.json").items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
        assert rows == load(output/"predictions.json") and folds == load(output/"folds.json")
        summary = load(output/"summary.json")
        for name, value in summarize(rows, list(rows[0]["arms"])).items():
            assert value == summary[name]
        save(receipt, {"status": "PASS", "past_only_prior_folds": len(folds),
                      "independent_score_marginals": checks, "full_market_denominator": 258,
                      "count_source_verification": args.count_receipt,
                      "production_activation": False, "untouched_holdout": False})
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        policy = {**load(counts_source/"summary.json")["policy"],
                  "count_tail_smoothing": SMOOTHING, "support": "0_to_80",
                  "prior_mean": "strictly_prior_season_weighted_same_league_observed_total",
                  "target_count_consumed": False, "production_activation": False}
        summary = {**summarize(rows, list(rows[0]["arms"])), "policy": policy}
        for name, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(name+".json"), value)
        paths = [source/"features.json", counts_source/"predictions.json",
                 counts_source/"folds.json", counts_source/"source_hashes.json",
                 Path(__file__), ROOT/"scripts/research_change_count_allocation.py",
                 ROOT/"scripts/research_change_direction.py"]
        save(output/"source_hashes.json", {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
        print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)
        print("independent marginals", checks, flush=True)


if __name__ == "__main__":
    main()
