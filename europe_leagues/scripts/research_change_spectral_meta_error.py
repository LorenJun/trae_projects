"""更早真实谱核OOF分歧与固定趋势状态学习有界市场误差。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp, softmax
from sklearn.preprocessing import StandardScaler
from scripts.research_change_compact import draw_design
from scripts.research_change_group_information import prepare_inputs, weights
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

BOUND = .75
SPECS = {"oof_nll_ridge0.3": ("nll", .3), "oof_nll_ridge3": ("nll", 3.),
         "oof_margin_ridge0.3": ("margin", .3)}
POLICY = {
    "league_independent": True, "same_beijing_day_exclusive": True,
    "real_market_pool": 1433, "full_target_denominator": 258,
    "training": "only_earlier_same_league_eligible_round92_actual_oof_rows",
    "minimum_meta_rows": 30, "prior_old_weight": .25, "prior_current_weight": 1.,
    "vector": "market3_two_kernel_logratio3_disagreement1_confidence1_each_plus_fixed_draw_state21",
    "vector_dimension": 34, "baseline": "actual_euro_not_fabricated_historical_round22",
    "intercept_l2": .1, "bounded_logits": BOUND, "margin": .2,
    "specs": SPECS, "incumbent_mixture": .5, "selection": "none_all_fixed_arms",
    "scope": "previously_inspected_historical_research",
    "untouched_holdout": False, "production_activation": False,
}


def vector(r):
    p = np.array(r["arms"]["market"])
    v = p.tolist()
    for name in ("spectral_df10", "spectral_df30"):
        q = np.array(r["arms"][name])
        v += (np.log(q)-np.log(p)).tolist()+[float(q.argmax() != p.argmax()), float(q.max())]
    v += draw_design(r["change_features"])
    assert len(v) == 34 and np.isfinite(v).all()
    return v


def objective(flat, X, offset, y, w, penalty, kind):
    beta = flat.reshape(X.shape[1], 3)
    t = np.tanh(X@beta/BOUND)
    z = offset+BOUND*t
    w = w/w.sum()
    if kind == "nll":
        ll = logsumexp(z, axis=1)-z[np.arange(len(y)), y]
        derivative = softmax(z, axis=1)-np.eye(3)[y]
    else:
        diffs = z-z[np.arange(len(y)), y, None]+.2
        diffs[np.arange(len(y)), y] = -np.inf
        terms = np.c_[np.zeros(len(y)), diffs]
        ll = logsumexp(terms, axis=1)
        derivative = softmax(terms, axis=1)[:, 1:]
        derivative[np.arange(len(y)), y] = -derivative.sum(axis=1)
    value = w@ll+.5*np.sum(beta*beta*penalty[:, None])
    grad = X.T@(derivative*(1-t*t)*w[:, None])+beta*penalty[:, None]
    return float(value), grad.ravel()


def fit_predict(past, targets, spec):
    kind, ridge = spec
    w = weights(past)
    scaler = StandardScaler().fit([vector(r) for r in past], sample_weight=w)
    X = np.c_[np.ones(len(past)), scaler.transform([vector(r) for r in past])]
    T = np.c_[np.ones(len(targets)), scaler.transform([vector(r) for r in targets])]
    penalty = np.r_[.1, np.full(X.shape[1]-1, ridge)]
    args = (X, np.log([r["arms"]["market"] for r in past]),
            np.array([r["label"] for r in past]), w, penalty, kind)
    result = minimize(objective, np.zeros(X.shape[1]*3), args=args, jac=True,
        method="L-BFGS-B", options={"maxiter": 400, "ftol": 1e-12, "gtol": 1e-7})
    assert result.success, result.message
    beta = result.x.reshape(X.shape[1], 3)
    p = softmax(np.log([r["arms"]["market"] for r in targets])+BOUND*np.tanh(T@beta/BOUND), axis=1)
    return p.tolist(), (scaler, beta, args, result.x)


def execute(source, priced, incumbent, oof, oof_receipt, output, verify, receipt):
    features, before = prepare_inputs(source, priced, incumbent)
    fi = {r["id"]: r for r in features}
    original_oof = load(oof/"predictions.json")
    evidence = load(oof_receipt)
    assert evidence["status"] == "PASS" and evidence["historical_denominator"] == 1433
    assert evidence["current_target_denominator"] == 258
    assert len(original_oof) == 1433 and {r["id"] for r in original_oof} == set(fi)
    data = []
    for r in original_oof:
        native = fi[r["id"]]
        assert all(r[k] == native[k] for k in ("id", "date", "league", "season", "label", "goals"))
        np.testing.assert_allclose(r["arms"]["market"], native["market_probability"], atol=1e-12, rtol=0)
        data.append({**native, **r})
    di = {r["id"]: r for r in data}
    paths = list(load(oof/"source_hashes.json")) + [str(oof/"predictions.json"), str(oof/"folds.json"),
        str(oof_receipt), str(Path(__file__))]
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    for p, digest in load(oof/"source_hashes.json").items():
        assert hashes[p] == digest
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
                    scaler, beta, args, flat = info
                    for r, p in zip(targets, results[name]):
                        v = np.r_[1., scaler.transform([vector(r)])[0]]
                        z = np.log(r["arms"]["market"])+BOUND*np.tanh(v@beta/BOUND)
                        ex = np.array([float(np.exp(v-max(z))) for v in z])
                        np.testing.assert_allclose(p, ex/ex.sum(), atol=1e-12, rtol=0)
                        scalar += 1
                    if league not in probed:
                        changed = copy.deepcopy(targets)
                        for r in changed:
                            r.update(label=2, goals=[90, 80], xg=[50., 60.],
                                     process_statistics=[[99.]*8]*2, season="1900")
                        other, _ = fit_predict(past, changed, spec)
                        np.testing.assert_allclose(results[name], other, atol=1e-12, rtol=0)
                        pollution += 1
                        q = np.random.default_rng(731).normal(0, .005, len(flat))
                        value, grad = objective(q, *args)
                        X, offset, y, w, penalty, kind = args
                        z = offset+BOUND*np.tanh(X@q.reshape(-1, 3)/BOUND)
                        if kind == "nll":
                            ll = [np.log(sum(np.exp(v-max(v))))+max(v)-v[c] for v, c in zip(z, y)]
                        else:
                            ll = [np.log(1+sum(np.exp(v[k]-v[c]+.2) for k in range(3) if k != c))
                                  for v, c in zip(z, y)]
                        independent = w@np.array(ll)/w.sum()+.5*np.sum(q.reshape(-1, 3)**2*penalty[:, None])
                        np.testing.assert_allclose(value, independent, atol=1e-12, rtol=0)
                        likelihood += 1
                        for k in sorted({0, len(q)//4, len(q)//2, 3*len(q)//4, len(q)-1}):
                            hi, lo = q.copy(), q.copy()
                            hi[k] += 1e-5
                            lo[k] -= 1e-5
                            err = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-grad[k])
                            assert err < 1e-6
                            max_error = max(max_error, err)
                            gradients += 1
            probed.add(league)
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(originals):
                base = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": base.tolist()}
                for name, p in results.items():
                    arms[name] = p[j]
                    arms[name+"_incumbent50"] = (.5*np.array(p[j])+.5*base).tolist()
                row = {**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                       "arms": arms}
                if verify:
                    assert all(row[k] == saved[row["id"]][k] for k in row if k != "arms")
                    for name in arms:
                        np.testing.assert_allclose(arms[name], saved[row["id"]]["arms"][name], atol=1e-10, rtol=0)
                rows.append(row)
        print(day, len(rows), refits, "verified" if verify else "meta error trained", flush=True)
    assert len(rows) == 258 and len({r["id"] for r in rows}) == 258
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    if verify:
        assert summary == load(output/"summary.json") and folds == load(output/"folds.json")
        assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == d for p, d in hashes.items())
        save(receipt, {"status": "PASS", "full_target_denominator": 258, "complete_refits": refits,
            "complete_folds": len(folds), "target_pollution": pollution, "independent_scalar_predictions": scalar,
            "independent_likelihood": likelihood, "gradient_coordinates": gradients,
            "max_gradient_error": max_error, "oof_receipt": str(oof_receipt),
            "source_hash_count": len(hashes), "production_activation": False})
    else:
        for name, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(name+".json"), value)
    print("PASS" if verify else sorted((k, v["hits"]) for k, v in summary["overall"].items()), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    for name in ("source", "priced", "incumbent", "oof", "oof-receipt", "output"):
        p.add_argument("--"+name, required=True, type=Path)
    p.add_argument("--receipt", type=Path)
    a = p.parse_args()
    execute(*[v.resolve() for v in (a.source, a.priced, a.incumbent, a.oof, a.oof_receipt, a.output)],
            a.verify, a.receipt.resolve() if a.receipt else None)
