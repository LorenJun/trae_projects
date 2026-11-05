"""真实扩展OOF候选分歧学习市场误差；全部目标独立逐日评估。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax
from sklearn.preprocessing import StandardScaler
from scripts.research_change_three_seasons import load, save
from scripts.research_change_group_information import prepare_inputs, weights
from scripts.research_change_compact import draw_design
from scripts.research_change_direction import summarize
from scripts.research_change_spectral_meta_error import objective, BOUND, SPECS
from scripts.research_change_expanded_native_oof import BASES

NAMES = list(BASES)+["spectral_df10", "spectral_df30"]
POLICY = {
    "league_independent": True, "same_beijing_day_exclusive": True,
    "full_target_denominator": 258, "historical_oof_denominator": 1433,
    "candidates": NAMES, "minimum_prior_eligible_rows": 30,
    "vector_dimension": 54, "prior_old_weight": .25, "prior_current_weight": 1.,
    "baseline": "actual_market_all_seasons_no_historical_incumbent_substitution",
    "bounded_logits": BOUND, "intercept_l2": .1,
    "specs": {k: list(v) for k, v in SPECS.items()},
    "incumbent_mixture": .5, "selection": "none_all_fixed_arms",
    "scope": "previously_inspected_historical_research",
    "untouched_holdout": False, "production_activation": False,
}


def vector(r):
    p = np.array(r["arms"]["market"])
    v = p.tolist()
    for n in NAMES:
        q = np.array(r["arms"][n])
        v += (np.log(q)-np.log(p)).tolist()+[float(q.argmax() != p.argmax()), float(q.max())]
    v += draw_design(r["change_features"])
    assert len(v) == 54 and np.isfinite(v).all()
    return v


def fit_predict(past, targets, spec):
    kind, ridge = spec
    w = weights(past)
    scaler = StandardScaler().fit([vector(r) for r in past], sample_weight=w)
    X = np.c_[np.ones(len(past)), scaler.transform([vector(r) for r in past])]
    T = np.c_[np.ones(len(targets)), scaler.transform([vector(r) for r in targets])]
    penalty = np.r_[.1, np.full(54, ridge)]
    args = (X, np.log([r["arms"]["market"] for r in past]),
            np.array([r["label"] for r in past]), w, penalty, kind)
    result = minimize(objective, np.zeros(165), args=args, jac=True,
        method="L-BFGS-B", options={"maxiter": 400, "ftol": 1e-12, "gtol": 1e-7})
    assert result.success, result.message
    beta = result.x.reshape(55, 3)
    p = softmax(np.log([r["arms"]["market"] for r in targets])+BOUND*np.tanh(T@beta/BOUND), axis=1)
    return p.tolist(), (scaler, beta, args)


def execute(source, priced, incumbent, oof, oof_receipt, output, verify, receipt):
    features, before = prepare_inputs(source, priced, incumbent)
    fi = {r["id"]: r for r in features}
    assert load(oof_receipt)["status"] == "PASS"
    raw = load(oof/"oof.json")
    assert len(raw) == 1433 and set(fi) == {r["id"] for r in raw}
    data = []
    for r in raw:
        assert all(r[k] == fi[r["id"]][k] for k in ("id", "date", "league", "season", "label", "goals"))
        np.testing.assert_allclose(r["arms"]["market"], fi[r["id"]]["market_probability"],
                                   atol=1e-12, rtol=0)
        data.append({**fi[r["id"]], **r})
    di = {r["id"]: r for r in data}
    paths = list(load(oof/"source_hashes.json"))+[
        str(oof/"oof.json"), str(oof_receipt), str(Path(__file__)),
        str(ROOT/"scripts/research_change_spectral_meta_error.py")]
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    for p, d in load(oof/"source_hashes.json").items():
        assert hashes[p] == d
    if verify:
        assert receipt.parent.is_dir() and not receipt.exists()
        assert hashes == load(output/"source_hashes.json") and POLICY == load(output/"policy.json")
        saved = {r["id"]: r for r in load(output/"predictions.json")}
        assert len(saved) == 258 and set(saved) == {r["id"] for r in before}
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
        save(output/"source_hashes.json", hashes)
    rows, folds, probed = [], [], set()
    refits = scalar = pollution = likelihood = gradients = 0
    max_error = 0.
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in data if r["league"] == league and r["date"] < day and r["eligible"]]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [di[r["id"]] for r in originals]
            assert len(past) >= 30 and {r["label"] for r in past} == {0, 1, 2}
            assert all(r["eligible"] for r in targets)
            results = {}
            for name, spec in SPECS.items():
                results[name], info = fit_predict(past, targets, spec)
                refits += 1
                if verify:
                    scaler, beta, args = info
                    for r, p in zip(targets, results[name]):
                        v = np.r_[1., scaler.transform([vector(r)])[0]]
                        z = np.log(r["arms"]["market"])+BOUND*np.tanh(v@beta/BOUND)
                        ex = np.array([float(np.exp(a-max(z))) for a in z])
                        np.testing.assert_allclose(p, ex/ex.sum(), atol=1e-12, rtol=0)
                        scalar += 1
                    if league not in probed:
                        changed = copy.deepcopy(targets)
                        for r in changed:
                            r.update(label=2, goals=[90, 80], xg=[50., 60.],
                                     process_statistics=[[99.]*8]*2, season="1900")
                        np.testing.assert_allclose(fit_predict(past, changed, spec)[0],
                                                   results[name], atol=1e-12, rtol=0)
                        pollution += 1
                        q = np.random.default_rng(731).normal(0, .005, 165)
                        val, grad = objective(q, *args)
                        X, offset, y, w, penalty, kind = args
                        z = offset+BOUND*np.tanh(X@q.reshape(55, 3)/BOUND)
                        if kind == "nll":
                            ll = [np.log(sum(np.exp(v-max(v))))+max(v)-v[c] for v, c in zip(z, y)]
                        else:
                            ll = [np.log(1+sum(np.exp(v[k]-v[c]+.2) for k in range(3) if k != c))
                                  for v, c in zip(z, y)]
                        independent = w@np.array(ll)/w.sum()+.5*np.sum(q.reshape(55, 3)**2*penalty[:, None])
                        np.testing.assert_allclose(val, independent, atol=1e-12, rtol=0)
                        likelihood += 1
                        for k in range(165):
                            hi, lo = q.copy(), q.copy()
                            hi[k] += 1e-5
                            lo[k] -= 1e-5
                            error = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-grad[k])
                            assert error < 1e-6
                            max_error = max(max_error, error)
                            gradients += 1
            probed.add(league)
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(originals):
                b = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": b.tolist()}
                for n, p in results.items():
                    arms[n] = p[j]
                    arms[n+"_incumbent50"] = (.5*np.array(p[j])+.5*b).tolist()
                row = {**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                       "arms": arms}
                if verify:
                    assert row == saved[r["id"]]
                rows.append(row)
        print(day, len(rows), refits, "verified" if verify else "expanded meta trained", flush=True)
    assert len(rows) == 258
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    if verify:
        assert summary == load(output/"summary.json") and folds == load(output/"folds.json")
        save(receipt, {"status": "PASS", "full_target_denominator": 258,
            "complete_refits": refits, "complete_folds": len(folds),
            "target_pollution": pollution, "scalar_predictions": scalar,
            "independent_likelihood": likelihood, "gradient_coordinates": gradients,
            "max_gradient_error": max_error, "source_hashes": len(hashes),
            "production_activation": False})
    else:
        for n, v in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(n+".json"), v)
    print("PASS" if verify else sorted((n, v["hits"]) for n, v in summary["overall"].items()),
          flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    for n in ("source", "priced", "incumbent", "oof", "oof-receipt", "output", "receipt"):
        p.add_argument("--"+n)
    a = p.parse_args()
    execute(*[Path(v).resolve() for v in
              (a.source, a.priced, a.incumbent, a.oof, a.oof_receipt, a.output)],
            a.verify, Path(a.receipt).resolve() if a.receipt else None)
