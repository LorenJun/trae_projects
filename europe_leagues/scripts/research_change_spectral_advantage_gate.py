"""真实更早OOF候选替换得失的联赛独立条件优势门控。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import expit
from scipy.optimize import minimize
from sklearn.preprocessing import StandardScaler
from scripts.research_change_compact import draw_design
from scripts.research_change_group_information import prepare_inputs, weights
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

NAMES = ["spectral_df10", "spectral_df30"]
SPECS = {"advantage_ridge0.3": .3, "advantage_ridge3": 3.}
POLICY = {
    "league_independent": True, "same_beijing_day_exclusive": True,
    "full_target_denominator": 258, "historical_market_pool": 1433,
    "old_baseline": "actual_market_OOF", "current_baseline": "actual_round22_OOF",
    "transfer_assumption": "market_advantage_transfers_to_incumbent_conditioned_on_observed_pair",
    "training_pairs": "all_earlier_eligible_disagreements",
    "loss_pairs": "exactly_one_correct_only_both_wrong_zero_top1_regret",
    "evaluation_filter": "none", "minimum_decisive_pairs": 20,
    "scaler": "all_earlier_disagreement_pairs_before_decisive_label_filter",
    "vector_dimension": 35, "old_weight": .25, "current_weight": 1.,
    "intercept_l2": .1, "specs": SPECS, "replacement_threshold": .55,
    "choice": "largest_conditional_gain_probability_above_threshold_else_incumbent",
    "probability": "retain_selected_candidate_probability_no_posthoc_probability_repair",
    "scope": "previously_inspected_historical_research",
    "untouched_holdout": False, "production_activation": False,
}


def vector(r, name):
    b, p = np.array(r["baseline"]), np.array(r["arms"][name])
    gaps = [float(np.sort(v)[-1]-np.sort(v)[-2]) for v in (b, p)]
    v = b.tolist()+p.tolist()+(np.log(p)-np.log(b)).tolist()+[float(b.max()), float(p.max())]
    v += gaps+draw_design(r["change_features"])+[float(name == "spectral_df30")]
    assert len(v) == 35 and np.isfinite(v).all()
    return v


def objective(beta, X, y, w, penalty):
    z = X@beta
    w = w/w.sum()
    return float(w@(np.logaddexp(0, z)-y*z)+.5*np.sum(penalty*beta*beta)), (
        X.T@(w*(expit(z)-y))+penalty*beta)


def fit_predict(past, targets, ridge):
    pairs = [(r, name) for r in past for name in NAMES
             if np.argmax(r["baseline"]) != np.argmax(r["arms"][name])]
    decisive = [i for i, (r, name) in enumerate(pairs)
                if (np.argmax(r["baseline"]) == r["label"]) !=
                   (np.argmax(r["arms"][name]) == r["label"])]
    y = np.array([int(np.argmax(pairs[i][0]["arms"][pairs[i][1]]) == pairs[i][0]["label"])
                  for i in decisive])
    meta = {"all_disagreement_pairs": [[r["id"], n] for r, n in pairs],
            "decisive_pairs": [[pairs[i][0]["id"], pairs[i][1]] for i in decisive],
            "learned": len(decisive) >= 20 and set(y) == {0, 1}}
    scores = np.zeros((len(targets), 2))
    info = None
    if meta["learned"]:
        w_all = weights([r for r, _ in pairs])/2
        scaler = StandardScaler().fit([vector(r, n) for r, n in pairs], sample_weight=w_all)
        A = scaler.transform([vector(r, n) for r, n in pairs])
        X = np.c_[np.ones(len(decisive)), A[decisive]]
        penalty = np.r_[.1, np.full(35, ridge)]
        args = (X, y, w_all[decisive], penalty)
        result = minimize(objective, np.zeros(36), args=args, jac=True,
            method="L-BFGS-B", options={"maxiter": 400, "ftol": 1e-12, "gtol": 1e-7})
        assert result.success, result.message
        T = np.c_[np.ones(2*len(targets)), scaler.transform(
            [vector(r, n) for r in targets for n in NAMES])]
        scores = expit(T@result.x).reshape(len(targets), 2)
        info = (scaler, result.x, args)
    selected, probabilities = [], []
    for i, r in enumerate(targets):
        s = scores[i].copy()
        for j, name in enumerate(NAMES):
            if np.argmax(r["baseline"]) == np.argmax(r["arms"][name]):
                s[j] = 0.
        choice = int(s.argmax())
        name = NAMES[choice] if s[choice] > .55 else "round22_best"
        selected.append(name)
        probabilities.append(r["baseline"] if name == "round22_best" else r["arms"][name])
    meta.update(conditional_gain_probability=scores.tolist(), selected=selected)
    return probabilities, meta, info


def execute(source, priced, incumbent, oof, oof_receipt, output, verify, receipt):
    features, before = prepare_inputs(source, priced, incumbent)
    fi = {r["id"]: r for r in features}
    bi = {r["id"]: r for r in before}
    assert load(oof_receipt)["status"] == "PASS"
    raw = load(oof/"predictions.json")
    assert len(raw) == 1433 and set(fi) == {r["id"] for r in raw}
    data = []
    for r in raw:
        assert all(fi[r["id"]][k] == r[k] for k in ("id", "date", "league", "label", "goals", "season"))
        baseline = bi[r["id"]]["arms"]["gate_ridge3.0"] if r["id"] in bi else r["arms"]["market"]
        data.append({**fi[r["id"]], **r, "baseline": baseline})
    di = {r["id"]: r for r in data}
    paths = list(load(oof/"source_hashes.json"))+[
        str(oof/"predictions.json"), str(oof_receipt), str(Path(__file__))]
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    for p, digest in load(oof/"source_hashes.json").items():
        assert hashes[p] == digest
    if verify:
        assert receipt.parent.is_dir() and not receipt.exists()
        assert hashes == load(output/"source_hashes.json") and POLICY == load(output/"policy.json")
        saved = {r["id"]: r for r in load(output/"predictions.json")}
        saved_folds = load(output/"folds.json")
        assert len(saved) == 258 and set(saved) == set(bi)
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
            assert all(r["eligible"] for r in targets) and len(past) >= 30
            fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in targets], "selection": {}}
            results = {}
            for name, ridge in SPECS.items():
                results[name], fold["selection"][name], info = fit_predict(past, targets, ridge)
                if info is not None:
                    refits += 1
                    if verify:
                        scaler, beta, args = info
                        ps = []
                        for r in targets:
                            ps.append([float(expit(float(np.r_[1., scaler.transform([vector(r, n)])[0]]@beta)))
                                       for n in NAMES])
                        np.testing.assert_allclose(ps, fold["selection"][name]["conditional_gain_probability"],
                                                   atol=1e-12, rtol=0)
                        scalar += 2*len(targets)
                        if league not in probed:
                            changed = copy.deepcopy(targets)
                            for r in changed:
                                r.update(label=2, goals=[90, 80], xg=[50., 60.],
                                         process_statistics=[[99.]*8]*2, season="1900")
                            p, meta, _ = fit_predict(past, changed, ridge)
                            assert p == results[name] and meta == fold["selection"][name]
                            pollution += 1
                            q = np.random.default_rng(731).normal(0, .005, 36)
                            val, grad = objective(q, *args)
                            X, y, w, penalty = args
                            losses = [np.log(1+np.exp(float(v@q)))-yi*float(v@q)
                                      for v, yi in zip(X, y)]
                            independent = w@np.array(losses)/w.sum()+.5*np.sum(penalty*q*q)
                            np.testing.assert_allclose(val, independent, atol=1e-12, rtol=0)
                            likelihood += 1
                            for k in range(36):
                                hi, lo = q.copy(), q.copy()
                                hi[k] += 1e-5
                                lo[k] -= 1e-5
                                err = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-grad[k])
                                assert err < 1e-6
                                max_error = max(max_error, err)
                                gradients += 1
            if any(m["learned"] for m in fold["selection"].values()):
                probed.add(league)
            if verify:
                assert fold == saved_folds[len(folds)]
            folds.append(fold)
            for j, r in enumerate(originals):
                arms = {"market": r["arms"]["market"], "round22_best": r["arms"]["gate_ridge3.0"]}
                arms.update({n: p[j] for n, p in results.items()})
                row = {**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                       "arms": arms}
                if verify:
                    assert row == saved[r["id"]]
                rows.append(row)
        print(day, len(rows), refits, "gate verified" if verify else "gate trained", flush=True)
    assert len(rows) == len({r["id"] for r in rows}) == 258
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    if verify:
        assert len(folds) == len(saved_folds) and summary == load(output/"summary.json")
        assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == d for p, d in hashes.items())
        save(receipt, {"status": "PASS", "full_target_denominator": 258, "complete_folds": len(folds),
            "complete_refits": refits, "scalar_gain_probabilities": scalar, "target_pollution": pollution,
            "independent_likelihood": likelihood, "gradient_coordinates": gradients,
            "max_gradient_error": max_error, "source_hash_count": len(hashes),
            "oof_receipt": str(oof_receipt), "production_activation": False})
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
