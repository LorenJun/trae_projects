"""真实价格推导总进球分布，结合三季原生变化学习条件胜平负。"""
import argparse
import copy
import hashlib
from math import exp, lgamma, log
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_conditional_count import fit_predict
from scripts.research_change_priced_goal_distribution import poisson
from scripts.research_change_direction import summarize

SPECS = {"priced_conditional003": .003, "priced_conditional03": .03}


def count_evidence(row):
    lam = row["priced_features"][2]
    assert .1 <= lam <= 12. and abs(sum(row["priced_features"][:2])-lam) < 1e-10
    counts = poisson(lam)
    counts /= counts.sum()
    return {"total_count_probabilities": counts.tolist()}


def inputs(source, priced, incumbent):
    features = load(source/"features.json")
    fi = {r["id"]: r for r in features}
    priced_rows = {r["id"]: r for r in load(priced/"features.json")}
    before = load(incumbent/"predictions.json")
    assert len(fi) == len(features) == 3686 and len(priced_rows) == 1433
    assert len(before) == len({r["id"] for r in before}) == 258
    for r in before:
        assert r["id"] in priced_rows
        n, p = fi[r["id"]], priced_rows[r["id"]]
        assert all(r[k] == n[k] == p[k] for k in ("id", "date", "league", "label", "goals"))
        assert all(n[k] == p[k] for k in ("season", "home_id", "away_id"))
        np.testing.assert_allclose(r["arms"]["market"], p["arms"]["market"], atol=1e-12, rtol=0)
    return features, fi, priced_rows, before


def run(source, priced, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    features, fi, priced_rows, before = inputs(source, priced, incumbent)
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            native = [fi[r["id"]] for r in targets]
            counts = [count_evidence(priced_rows[r["id"]]) for r in targets]
            results = {name: fit_predict(past, native, counts, strength)
                       for name, strength in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "conditional_training_ids": [r["id"] for r in past if sum(r["goals"]) > 0],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for name, (p, _) in results.items():
                    arms[name] = p[j]
                    for weight in (.25, .5):
                        arms[name+"_incumbent"+str(int(100*weight))] = (
                            weight*np.array(p[j])+(1-weight)*best).tolist()
                rows.append({**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")},
                    "conditional_evidence": {name: evidence[j]
                                             for name, (_, evidence) in results.items()},
                    "market_total_lambda": priced_rows[r["id"]]["priced_features"][2],
                    "arms": arms})
        print(day, len(rows), "priced conditional count complete", flush=True)
    policy = {**load(source/"policy.json"), "native_training_rows": 3686,
              "priced_market_source_rows": 1433, "full_market_denominator": 258,
              "count_distribution": "poisson_from_verified_actual_totals_price_lambda",
              "count_support": "0_to_80_renormalized_negligible_tail",
              "conditional_supervision": "strictly_prior_observed_positive_counts",
              "target_count_consumed": False, "target_xg_consumed": False,
              "legacy_format_inference_retained": True,
              "production_activation": False, "untouched_holdout": False}
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": policy}
    for name, value in (("predictions", rows), ("folds", folds), ("summary", summary),
                        ("specs", SPECS)):
        save(output/(name+".json"), value)
    paths = [source/"features.json", source/"source_hashes.json",
             priced/"features.json", priced/"source_hashes.json",
             incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_conditional_count.py",
             ROOT/"scripts/research_change_priced_goal_distribution.py",
             ROOT/"scripts/research_change_three_seasons.py",
             ROOT/"scripts/research_change_compact.py",
             ROOT/"scripts/research_change_direction.py"]
    save(output/"source_hashes.json", {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


def verify(source, priced, incumbent, output, window_receipt, pricing_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(window_receipt)["status"] == "PASS" and load(pricing_receipt)["status"] == "PASS"
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    features, fi, priced_rows, before = inputs(source, priced, incumbent)
    originals = {r["id"]: r for r in before}
    predictions = load(output/"predictions.json")
    pi = {r["id"]: r for r in predictions}
    assert len(pi) == len(predictions) == 258 and set(pi) == set(originals)
    refits, probes, sums, blends, poisson_checks, probed = 0, 0, 0, 0, 0, set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in features
               if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past, targets = [fi[k] for k in ids], [fi[k] for k in fold["target_ids"]]
        assert all(r["league"] == fold["league"] and r["date"] == fold["date"] for r in targets)
        assert fold["conditional_training_ids"] == [r["id"] for r in past if sum(r["goals"]) > 0]
        counts = [count_evidence(priced_rows[r["id"]]) for r in targets]
        for r, evidence in zip(targets, counts):
            lam = priced_rows[r["id"]]["priced_features"][2]
            scalar = np.array([exp(n*log(lam)-lam-lgamma(n+1)) for n in range(81)])
            scalar /= scalar.sum()
            np.testing.assert_allclose(scalar, evidence["total_count_probabilities"], atol=1e-12, rtol=0)
            assert pi[r["id"]]["market_total_lambda"] == lam
            poisson_checks += 1
        for name, strength in SPECS.items():
            ps, evidences = fit_predict(past, targets, counts, strength)
            refits += 1
            for r, p, evidence in zip(targets, ps, evidences):
                saved, original = pi[r["id"]], originals[r["id"]]
                assert all(saved[k] == original[k] == r[k] for k in ("date", "league", "label", "goals"))
                assert saved["conditional_evidence"][name] == evidence
                scalar = [sum(mass*q[c] for mass, q in zip(
                    evidence["count_probabilities"], evidence["outcome_given_count"]))
                    for c in range(3)]
                np.testing.assert_allclose(scalar, p, atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"][name], p, atol=1e-12, rtol=0)
                assert evidence["outcome_given_count"][0] == [0., 1., 0.]
                assert all(q[1] == 0. for n, q in enumerate(evidence["outcome_given_count"]) if n % 2)
                best = np.array(original["arms"]["gate_ridge3.0"])
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"]["market"], original["arms"]["market"], atol=1e-12, rtol=0)
                for weight in (.25, .5):
                    np.testing.assert_allclose(saved["arms"][name+"_incumbent"+str(int(100*weight))],
                        weight*np.array(p)+(1-weight)*best, atol=1e-12, rtol=0)
                    blends += 1
                sums += 1
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[80, 90], xg=[30., 40.],
                             process_statistics=[[99.]*8]*2, season="1900")
                altered, altered_evidence = fit_predict(past, changed, counts, strength)
                np.testing.assert_allclose(altered, ps, atol=1e-12, rtol=0)
                assert altered_evidence == evidences
                probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "priced count refits verified", flush=True)
    summary = load(output/"summary.json")
    for name, value in summarize(predictions, list(predictions[0]["arms"])).items():
        assert value == summary[name]
    save(receipt, {"status": "PASS", "complete_model_refits": refits,
                  "target_count_pollution_probes": probes,
                  "scalar_poisson_distribution_checks": poisson_checks,
                  "scalar_count_integration_checks": sums, "blend_checks": blends,
                  "source_window_verification": str(window_receipt),
                  "pricing_source_verification": str(pricing_receipt),
                  "full_market_denominator": 258,
                  "production_activation": False, "untouched_holdout": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "priced", "incumbent", "output",
                 "window-receipt", "pricing-receipt", "receipt"):
        parser.add_argument("--"+name)
    args = parser.parse_args()
    paths = [Path(value).resolve() for value in (
        args.source, args.priced, args.incumbent, args.output)]
    if args.verify:
        verify(*paths, Path(args.window_receipt).resolve(),
               Path(args.pricing_receipt).resolve(), Path(args.receipt).resolve())
    else:
        run(*paths)
