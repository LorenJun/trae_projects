"""更早比分监督条件胜平负，再对赛前预测的总进球分布求和。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_direction import summarize

SPECS = {f"conditional_count{c}_leaf{leaf}": (c, leaf)
         for c in (.003, .03) for leaf in (4, 8)}


def conditioned_vector(row, total):
    native = design(row)
    regime = [float(total == n) for n in (1, 2, 3, 4)]
    regime += [float(total >= 5), float(total % 2 == 0), min(total, 8)/8]
    # Fixed interaction indices: xG rate gap/total and their short changes.
    interactions = [native[k]*v for k in (18, 19, 22, 23) for v in regime[:6]]
    return native+regime+interactions


def fit_predict(past, targets, count_evidence, strength):
    positive = [r for r in past if sum(r["goals"]) > 0]
    X = np.array([conditioned_vector(r, sum(r["goals"])) for r in positive])
    weights = np.array([.25 if r["season"] != "2026" else 1. for r in positive])
    y = np.array([r["label"] for r in positive])
    scaler = StandardScaler().fit(X, sample_weight=weights)
    model = LogisticRegression(C=strength, max_iter=600, random_state=731)
    model.fit(scaler.transform(X), y, sample_weight=weights)
    outputs, evidence_out = [], []
    for row, evidence in zip(targets, count_evidence):
        counts = np.array(evidence["total_count_probabilities"])
        assert len(counts) >= 6 and (counts >= 0).all()
        np.testing.assert_allclose(counts.sum(), 1., atol=1e-12, rtol=0)
        # Every possible count is evaluated. The target's observed count is never read.
        T = np.array([conditioned_vector(row, total) for total in range(1, len(counts))])
        conditionals = np.full((len(counts), 3), 1e-12)
        conditionals[0] = [0., 1., 0.]
        conditionals[1:, model.classes_] = model.predict_proba(scaler.transform(T))
        for total in range(1, len(counts)):
            if total % 2:
                conditionals[total, 1] = 0.
            conditionals[total] /= conditionals[total].sum()
        marginalized = counts@conditionals
        assert (marginalized > 0).all()
        outputs.append(marginalized.tolist())
        evidence_out.append({"count_probabilities": counts.tolist(),
                             "outcome_given_count": conditionals.tolist()})
    return outputs, evidence_out


def run(source, counts_source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    features = load(source/"features.json")
    fi = {r["id"]: r for r in features}
    before = load(incumbent/"predictions.json")
    count_rows = {r["id"]: r for r in load(counts_source/"predictions.json")}
    assert len(fi) == len(features) == 3686 and len(before) == len(count_rows) == 258
    assert {r["id"] for r in before} == set(count_rows)
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            native = [fi[r["id"]] for r in targets]
            assert all(all(r[k] == n[k] == count_rows[r["id"]][k]
                           for k in ("date", "league", "label", "goals"))
                       for r, n in zip(targets, native))
            results = {}
            for name, (strength, leaf) in SPECS.items():
                evidence = [count_rows[r["id"]]["latent_score_distribution"][
                    f"count_allocation_leaf{leaf}"] for r in targets]
                results[name] = fit_predict(past, native, evidence, strength)
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "conditional_training_ids": [r["id"] for r in past if sum(r["goals"]) > 0],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for name, (ps, _) in results.items():
                    arms[name] = ps[j]
                    for weight in (.25, .5):
                        arms[name+"_incumbent"+str(int(100*weight))] = (
                            weight*np.array(ps[j])+(1-weight)*best).tolist()
                rows.append({**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")},
                    "conditional_evidence": {name: evidence[j]
                                             for name, (_, evidence) in results.items()},
                    "arms": arms})
        print(day, len(rows), "conditional count integration complete", flush=True)
    policy = {**load(source/"policy.json"), "native_training_rows": 3686,
              "full_market_denominator": 258, "count_models_source": str(counts_source),
              "training_count": "observed_strictly_prior_match_count_only",
              "inference_count": "integrate_all_predicted_counts_no_observed_target_count",
              "zero_count": "draw_probability_one", "odd_count": "draw_probability_zero",
              "conditional_model": "shared_regularized_multinomial_logistic",
              "production_activation": False, "untouched_holdout": False}
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": policy}
    for name, value in (("predictions", rows), ("folds", folds), ("summary", summary),
                        ("specs", SPECS)):
        save(output/(name+".json"), value)
    paths = [source/"features.json", source/"source_hashes.json",
             counts_source/"predictions.json", counts_source/"folds.json",
             counts_source/"source_hashes.json", incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_three_seasons.py",
             ROOT/"scripts/research_change_compact.py",
             ROOT/"scripts/research_change_direction.py"]
    save(output/"source_hashes.json", {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


def verify(source, counts_source, incumbent, output, count_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(count_receipt)["status"] == "PASS"
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    features = load(source/"features.json")
    fi = {r["id"]: r for r in features}
    predictions = load(output/"predictions.json")
    pi = {r["id"]: r for r in predictions}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    counts = {r["id"]: r for r in load(counts_source/"predictions.json")}
    assert len(pi) == len(predictions) == 258 and set(pi) == set(before) == set(counts)
    source_folds = {(f["league"], f["date"]): f for f in load(counts_source/"folds.json")}
    refits, probes, sums, blends, probed = 0, 0, 0, 0, set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in features
               if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"] == source_folds[fold["league"], fold["date"]]["training_ids"]
        assert fold["target_ids"] == source_folds[fold["league"], fold["date"]]["target_ids"]
        past, targets = [fi[k] for k in ids], [fi[k] for k in fold["target_ids"]]
        assert fold["conditional_training_ids"] == [r["id"] for r in past if sum(r["goals"]) > 0]
        for name, (strength, leaf) in SPECS.items():
            count_evidence = [counts[r["id"]]["latent_score_distribution"][
                f"count_allocation_leaf{leaf}"] for r in targets]
            ps, evidences = fit_predict(past, targets, count_evidence, strength)
            refits += 1
            for r, p, evidence in zip(targets, ps, evidences):
                saved, original = pi[r["id"]], before[r["id"]]
                assert all(saved[k] == original[k] == r[k] for k in ("date", "league", "label", "goals"))
                assert saved["conditional_evidence"][name] == evidence
                independent = [sum(mass*q[c] for mass, q in zip(
                    evidence["count_probabilities"], evidence["outcome_given_count"]))
                    for c in range(3)]
                assert evidence["outcome_given_count"][0] == [0., 1., 0.]
                assert all(q[1] == 0. for total, q in enumerate(
                    evidence["outcome_given_count"]) if total % 2)
                np.testing.assert_allclose(independent, p, atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"][name], p, atol=1e-12, rtol=0)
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
                altered, altered_evidence = fit_predict(past, changed, count_evidence, strength)
                np.testing.assert_allclose(altered, ps, atol=1e-12, rtol=0)
                assert altered_evidence == evidences
                probes += 1
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "conditional count refits verified", flush=True)
    summary = load(output/"summary.json")
    for name, value in summarize(predictions, list(predictions[0]["arms"])).items():
        assert value == summary[name]
    save(receipt, {"status": "PASS", "complete_model_refits": refits,
                  "target_observed_count_pollution_probes": probes,
                  "independent_count_integration_checks": sums, "blend_checks": blends,
                  "count_source_verification": str(count_receipt),
                  "full_market_denominator": 258,
                  "production_activation": False, "untouched_holdout": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("source", "counts-source", "incumbent", "output", "count-receipt", "receipt"):
        parser.add_argument("--"+name)
    args = parser.parse_args()
    paths = [Path(value).resolve() for value in (
        args.source, args.counts_source, args.incumbent, args.output)]
    if args.verify:
        verify(*paths, Path(args.count_receipt).resolve(), Path(args.receipt).resolve())
    else:
        run(*paths)
