"""仅用更早新季观察校正旧季变化分布，完整三盘队列对照。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from scripts.research_change_three_seasons import load, save, design
from scripts.research_change_direction import summarize

SPECS = {f"align_{mode}_c{c}": (mode, c)
         for mode in ("mean", "covariance") for c in (.03, .3)}


def moments(X, weights):
    weights = weights/weights.sum()
    mean = weights@X
    centered = X-mean
    covariance = (centered*weights[:, None]).T@centered
    # Strong diagonal shrinkage bounds inversion with few current observations.
    covariance = .5*covariance+.5*np.diag(np.diag(covariance))+1e-3*np.eye(X.shape[1])
    return mean, covariance


def root_matrix(covariance, inverse=False):
    values, vectors = np.linalg.eigh(covariance)
    powers = np.maximum(values, 1e-3)**(-.5 if inverse else .5)
    return (vectors*powers)@vectors.T


def prepare(past, targets, mode):
    X = np.array([design(r) for r in past])
    T = np.array([design(r) for r in targets])
    weights = np.array([1. if r["season"] == "2026" else .25 for r in past])
    scaler = StandardScaler().fit(X, sample_weight=weights)
    X, T = scaler.transform(X), scaler.transform(T)
    current = np.array([r["season"] == "2026" for r in past])
    active = int(current.sum()) >= 20 and int((~current).sum()) >= 60
    if active:
        old_mean, old_cov = moments(X[~current], weights[~current])
        new_mean, new_cov = moments(X[current], weights[current])
        operator = (np.eye(X.shape[1]) if mode == "mean" else
                    root_matrix(old_cov, inverse=True)@root_matrix(new_cov))
        # Half alignment retains actual old observations rather than fully
        # trusting the small new-season covariance.
        aligned = (X[~current]-old_mean)@operator+new_mean
        X[~current] = .5*X[~current]+.5*aligned
    return X, T, weights, active


def fit_predict(past, targets, spec):
    mode, c = spec
    X, T, weights, active = prepare(past, targets, mode)
    model = LogisticRegression(C=c, max_iter=600, random_state=731)
    model.fit(X, [r["label"] for r in past], sample_weight=weights)
    assert list(model.classes_) == [0, 1, 2]
    return model.predict_proba(T).tolist(), active


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    features = load(source/"features.json")
    fi = {r["id"]: r for r in features}
    before = load(incumbent/"predictions.json")
    assert len(features) == 3686 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            outputs = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                       for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets],
                          "alignment_active": {n: pair[1] for n, pair in outputs.items()}})
            for j, r in enumerate(targets):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for n, (ps, _) in outputs.items():
                    arms[n] = ps[j]
                    for w in (.25, .5):
                        q = w*np.array(ps[j])+(1-w)*best
                        name = n+"_incumbent"+str(int(100*w))
                        arms[name] = q.tolist()
                        cond = q[[0, 2]]/q[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
        print(day, len(rows), "past-only seasonal alignment complete", flush=True)
    policy = {**load(source/"policy.json"), "native_training_rows": 3686,
              "alignment_reference": "same_league_strictly_earlier_current_season_only",
              "target_covariates_used_for_alignment": False,
              "minimum_current_rows": 20, "minimum_old_rows": 60,
              "covariance_diagonal_shrinkage": .5, "alignment_strength": .5,
              "covariance_eigenvalue_floor": .001}
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": policy}
    for n, value in (("predictions", rows), ("folds", folds), ("summary", summary),
                     ("specs", SPECS)):
        save(output/(n+".json"), value)
    paths = [source/"features.json", incumbent/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_three_seasons.py",
             ROOT/"scripts/research_change_compact.py"]
    save(output/"source_hashes.json", {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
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
    refits, probes, matrix_checks, blends = 0, 0, 0, 0
    probed = set()
    for fold in load(output/"folds.json"):
        ids = [r["id"] for r in features if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert ids == fold["training_ids"]
        past, targets = [fi[k] for k in ids], [fi[k] for k in fold["target_ids"]]
        assert all(r["league"] == fold["league"] and r["date"] == fold["date"] for r in targets)
        for n, spec in SPECS.items():
            ps, active = fit_predict(past, targets, spec)
            assert active == fold["alignment_active"][n]
            refits += 1
            for r, p in zip(targets, ps):
                saved, original = pi[r["id"]], before[r["id"]]
                assert all(saved[k] == original[k] for k in ("date", "league", "label", "goals"))
                np.testing.assert_allclose(saved["arms"][n], p, atol=1e-10, rtol=0)
                best = np.array(original["arms"]["gate_ridge3.0"])
                np.testing.assert_allclose(saved["arms"]["round22_best"], best, atol=1e-12, rtol=0)
                np.testing.assert_allclose(saved["arms"]["market"], original["arms"]["market"],
                                           atol=1e-12, rtol=0)
                for w in (.25, .5):
                    q = w*np.array(p)+(1-w)*best
                    name = n+"_incumbent"+str(int(100*w))
                    np.testing.assert_allclose(saved["arms"][name], q, atol=1e-12, rtol=0)
                    cond = q[[0, 2]]/q[[0, 2]].sum()
                    np.testing.assert_allclose(saved["arms"][name+"_draw"],
                        [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]], atol=1e-12, rtol=0)
                    blends += 2
            if fold["league"] not in probed:
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[80, 90], xg=[30., 40.],
                             process_statistics=[[99.]*8]*2, season="2024")
                other, _ = fit_predict(past, changed, spec)
                np.testing.assert_allclose(other, ps, atol=1e-10, rtol=0)
                probes += 1
        if fold["league"] not in probed:
            X = np.array([design(r) for r in past])
            w = np.array([1. if r["season"] == "2026" else .25 for r in past])
            _, cov = moments(X, w)
            root, inv = root_matrix(cov), root_matrix(cov, inverse=True)
            np.testing.assert_allclose(root@root, cov, atol=1e-8, rtol=1e-8)
            np.testing.assert_allclose(inv@cov@inv, np.eye(len(cov)), atol=1e-8, rtol=1e-8)
            matrix_checks += 2
        probed.add(fold["league"])
        print(fold["date"], fold["league"], refits, "alignment refits verified", flush=True)
    summary = load(output/"summary.json")
    for k, value in summarize(predictions, list(predictions[0]["arms"])).items():
        assert value == summary[k]
    save(receipt, {"status": "PASS", "complete_model_refits": refits,
        "target_inference_probes": probes, "matrix_identity_checks": matrix_checks,
        "independent_blend_checks": blends, "full_market_denominator": 258,
        "source_window_verification": str(window_receipt),
        "untouched_holdout": False, "production_activation": False})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    for n in ("source", "incumbent", "output", "window-receipt", "receipt"):
        p.add_argument("--"+n)
    a = p.parse_args()
    args = [Path(v).resolve() for v in (a.source, a.incumbent, a.output)]
    if a.verify:
        verify(*args, Path(a.window_receipt).resolve(), Path(a.receipt).resolve())
    else:
        run(*args)
