"""三季变化学习总进球分布与进球分配，独立核验联合比分边际。"""
import argparse
import copy
import hashlib
from math import comb
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.stats import binom
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_direction import summarize

SPECS = {"count_allocation_leaf4": 4, "count_allocation_leaf8": 8}


def marginal(count_probabilities, share):
    """Sum the exact finite count distribution; its final bin is expanded first."""
    outcomes = np.zeros(3)
    for total, probability in enumerate(count_probabilities):
        for home in range(total+1):
            allocation = comb(total, home)*share**home*(1-share)**(total-home)
            outcome = 0 if 2*home > total else 1 if 2*home == total else 2
            outcomes[outcome] += probability*allocation
    return (outcomes/outcomes.sum()).tolist()


def fit_predict(past, targets, leaves):
    X = np.array([design(r) for r in past])
    T = np.array([design(r) for r in targets])
    weights = np.array([.25 if r["season"] != "2026" else 1. for r in past])
    goals = np.array([r["goals"] for r in past], dtype=int)
    assert (goals >= 0).all()
    totals = goals.sum(axis=1)
    common = dict(max_iter=80, max_leaf_nodes=leaves, min_samples_leaf=25,
                  l2_regularization=20., learning_rate=.04,
                  early_stopping=False, random_state=731)
    count_model = HistGradientBoostingClassifier(**common)
    count_model.fit(X, np.minimum(totals, 5), sample_weight=weights)
    bins = np.zeros((len(targets), 6))
    bins[:, count_model.classes_] = count_model.predict_proba(T)
    positive = totals > 0
    share_model = HistGradientBoostingRegressor(loss="squared_error", **common)
    # Positive-count goals carry allocation evidence; 0-0 carries count evidence only.
    share_model.fit(X[positive], goals[positive, 0]/totals[positive],
                    sample_weight=weights[positive]*totals[positive])
    shares = np.clip(share_model.predict(T), .05, .95)
    maximum = max(5, int(totals.max()))
    counts = np.zeros((len(targets), maximum+1))
    counts[:, :5] = bins[:, :5]
    tail_weights = np.bincount(totals[totals >= 5],
                              weights=weights[totals >= 5], minlength=maximum+1)[5:]
    assert tail_weights.sum() > 0
    counts[:, 5:] = bins[:, 5, None]*(tail_weights/tail_weights.sum())
    np.testing.assert_allclose(counts.sum(axis=1), 1., atol=1e-12, rtol=0)
    probabilities = [marginal(count, share) for count, share in zip(counts, shares)]
    return probabilities, [{"total_count_probabilities": count.tolist(),
                            "home_allocation_probability": float(share)}
                           for count, share in zip(counts, shares)]


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    features = load(source/"features.json")
    fi = {r["id"]: r for r in features}
    before = load(incumbent/"predictions.json")
    assert len(fi) == len(features) == 3686 and len(before) == 258
    assert len({r["id"] for r in before}) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            native_targets = [fi[r["id"]] for r in targets]
            assert all(all(r[k] == n[k] for k in ("id", "date", "league", "label", "goals"))
                       for r, n in zip(targets, native_targets))
            results = {name: fit_predict(past, native_targets, leaves)
                       for name, leaves in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for name, (p, _) in results.items():
                    arms[name] = p[j]
                    for base in ("market", "round22_best"):
                        for weight in (.25, .5):
                            arms[name+"_"+base+str(int(100*weight))] = (
                                weight*np.array(p[j])+(1-weight)*np.array(arms[base])).tolist()
                rows.append({**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")},
                    "latent_score_distribution": {name: evidence[j]
                                                 for name, (_, evidence) in results.items()},
                    "arms": arms})
        print(day, len(rows), "count allocation folds complete", flush=True)
    policy = {**load(source/"policy.json"), "native_training_rows": 3686,
              "full_market_denominator": 258, "total_count_bins": [0, 1, 2, 3, 4, "5+"],
              "tail_expansion": "past_only_weighted_empirical_total_count",
              "allocation": "binomial_given_predicted_total",
              "allocation_weights": "season_weight_times_observed_past_total",
              "target_result_consumed": False, "target_market_in_latent_model": False,
              "limitations": "binomial allocation restricts conditional score correlation",
              "production_activation": False, "untouched_holdout": False}
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": policy}
    for name, value in (("predictions", rows), ("folds", folds), ("summary", summary),
                        ("specs", SPECS)):
        save(output/(name+".json"), value)
    paths = [source/"features.json", source/"source_hashes.json",
             incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_three_seasons.py",
             ROOT/"scripts/research_change_compact.py",
             ROOT/"scripts/research_change_direction.py"]
    save(output/"source_hashes.json", {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


def verify(source, incumbent, output, window_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(window_receipt)["status"] == "PASS"
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    features = load(source/"features.json")
    fi = {r["id"]: r for r in features}
    predictions = load(output/"predictions.json")
    pi = {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before)
    refits, probes, marginals, blends = 0, 0, 0, 0
    probed = set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in features
               if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past = [fi[k] for k in ids]
        targets = [fi[k] for k in fold["target_ids"]]
        assert all(r["league"] == fold["league"] and r["date"] == fold["date"] for r in targets)
        for name, leaves in SPECS.items():
            ps, latent = fit_predict(past, targets, leaves)
            refits += 1
            for r, p, evidence in zip(targets, ps, latent):
                saved = pi[r["id"]]
                assert all(saved[k] == before[r["id"]][k] == r[k]
                           for k in ("date", "league", "label", "goals"))
                np.testing.assert_allclose(saved["arms"][name], p, atol=1e-12, rtol=0)
                assert saved["latent_score_distribution"][name] == evidence
                # Independent SciPy binomial CDF/PMF rather than the production sum.
                count = np.array(evidence["total_count_probabilities"])
                share = evidence["home_allocation_probability"]
                independent = np.zeros(3)
                for total, mass in enumerate(count):
                    independent[0] += mass*binom.sf(total//2, total, share)
                    independent[1] += mass*(binom.pmf(total//2, total, share)
                                             if total % 2 == 0 else 0.)
                    independent[2] += mass*binom.cdf((total-1)//2, total, share)
                np.testing.assert_allclose(independent, p, atol=1e-12, rtol=0)
                marginals += 1
                best = before[r["id"]]["arms"]["gate_ridge3.0"]
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                market = before[r["id"]]["arms"]["market"]
                np.testing.assert_allclose(saved["arms"]["market"], market, atol=1e-12, rtol=0)
                for base, vector in (("market", market), ("round22_best", best)):
                    for weight in (.25, .5):
                        np.testing.assert_allclose(saved["arms"][name+"_"+base+str(int(100*weight))],
                            weight*np.array(p)+(1-weight)*np.array(vector), atol=1e-12, rtol=0)
                        blends += 1
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[80, 90], xg=[30., 40.],
                             process_statistics=[[99.]*8]*2, season="1900")
                altered, altered_latent = fit_predict(past, changed, leaves)
                np.testing.assert_allclose(altered, ps, atol=1e-12, rtol=0)
                assert altered_latent == latent
                probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "count allocation refits verified", flush=True)
    summary = load(output/"summary.json")
    for name, value in summarize(predictions, list(predictions[0]["arms"])).items():
        assert value == summary[name]
    save(receipt, {"status": "PASS", "complete_model_refits": refits,
                  "target_result_inference_probes": probes,
                  "independent_score_marginals": marginals, "blend_checks": blends,
                  "full_market_denominator": 258,
                  "source_window_verification": str(window_receipt),
                  "production_activation": False, "untouched_holdout": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "incumbent", "output", "window-receipt", "receipt"):
        parser.add_argument("--"+name)
    args = parser.parse_args()
    paths = [Path(value).resolve() for value in (args.source, args.incumbent, args.output)]
    if args.verify:
        verify(*paths, Path(args.window_receipt).resolve(), Path(args.receipt).resolve())
    else:
        run(*paths)
