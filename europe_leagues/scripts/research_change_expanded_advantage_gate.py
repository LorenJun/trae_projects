"""扩展候选相对已核验基准的条件优势；仅更早真实OOF训练。"""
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
from scripts.research_change_spectral_advantage_gate import objective
from scripts.research_change_expanded_native_oof import BASES

NAMES = list(BASES)+["spectral_df10", "spectral_df30"]
SPECS = {"expanded_gain_ridge0.3": .3, "expanded_gain_ridge3": 3.}
POLICY = {
    "league_independent": True, "same_beijing_day_exclusive": True,
    "full_target_denominator": 258, "historical_oof_denominator": 1433,
    "candidates": NAMES, "vector_dimension": 40, "specs": SPECS,
    "current_baseline": "actual_round94_advantage_ridge3_prior_day_OOF",
    "old_baseline": "actual_market_OOF",
    "transfer_assumption": "old_market_gain_transfers_to_current_incumbent_conditioned_on_pair",
    "minimum_decisive_pairs": 20, "required_decisive_classes": [0, 1],
    "scaler": "all_prior_disagreements_before_decisive_label_filter",
    "loss": "exactly_one_correct_both_wrong_zero_regret",
    "old_weight": .25, "current_weight": 1.,
    "pair_weight": "season_weight_divided_by_six_candidates",
    "intercept_l2": .1, "replacement_threshold": .55,
    "selection": "largest_gain_above_threshold_among_disagreeing_candidates",
    "probability": "retain_selected_original_candidate_probability",
    "scope": "previously_inspected_historical_research",
    "untouched_holdout": False, "production_activation": False,
}


def vector(r, name):
    b, p = np.array(r["baseline"]), np.array(r["arms"][name])
    gaps = [float(np.sort(v)[-1]-np.sort(v)[-2]) for v in (b, p)]
    v = b.tolist()+p.tolist()+(np.log(p)-np.log(b)).tolist()+[float(b.max()), float(p.max())]
    v += gaps+draw_design(r["change_features"])+[float(name == n) for n in NAMES]
    assert len(v) == 40 and np.isfinite(v).all()
    return v


def fit_predict(past, targets, ridge):
    pairs = [(r, n) for r in past for n in NAMES
             if np.argmax(r["baseline"]) != np.argmax(r["arms"][n])]
    decisive = [i for i, (r, n) in enumerate(pairs)
                if (np.argmax(r["baseline"]) == r["label"]) !=
                   (np.argmax(r["arms"][n]) == r["label"])]
    y = np.array([int(np.argmax(pairs[i][0]["arms"][pairs[i][1]]) == pairs[i][0]["label"])
                  for i in decisive])
    meta = {"disagreement_pairs": [[r["id"], n] for r, n in pairs],
            "decisive_pairs": [[pairs[i][0]["id"], pairs[i][1]] for i in decisive],
            "learned": len(decisive) >= 20 and set(y) == {0, 1}}
    scores = np.zeros((len(targets), len(NAMES)))
    info = None
    if meta["learned"]:
        w = weights([r for r, _ in pairs])/len(NAMES)
        scaler = StandardScaler().fit([vector(r, n) for r, n in pairs], sample_weight=w)
        A = scaler.transform([vector(r, n) for r, n in pairs])
        X = np.c_[np.ones(len(decisive)), A[decisive]]
        penalty = np.r_[.1, np.full(40, ridge)]
        args = (X, y, w[decisive], penalty)
        result = minimize(objective, np.zeros(41), args=args, jac=True,
            method="L-BFGS-B", options={"maxiter": 400, "ftol": 1e-12, "gtol": 1e-7})
        assert result.success, result.message
        T = np.c_[np.ones(len(targets)*len(NAMES)), scaler.transform(
            [vector(r, n) for r in targets for n in NAMES])]
        scores = expit(T@result.x).reshape(len(targets), len(NAMES))
        info = scaler, result.x, args
    selected, ps = [], []
    for i, r in enumerate(targets):
        s = scores[i].copy()
        for j, n in enumerate(NAMES):
            if np.argmax(r["baseline"]) == np.argmax(r["arms"][n]):
                s[j] = 0.
        j = int(s.argmax())
        chosen = NAMES[j] if s[j] > .55 else "round94_best"
        selected.append(chosen)
        ps.append(r["baseline"] if chosen == "round94_best" else r["arms"][chosen])
    meta.update(gain_probabilities=scores.tolist(), selected=selected)
    return ps, meta, info


def execute(source, priced, incumbent, baseline, baseline_receipt, oof, oof_receipt,
            output, verify, receipt):
    features, before = prepare_inputs(source, priced, incumbent)
    fi = {r["id"]: r for r in features}
    bi = {r["id"]: r for r in load(baseline/"predictions.json")}
    assert load(baseline_receipt)["status"] == load(oof_receipt)["status"] == "PASS"
    assert len(bi) == len(before) == 258 and set(bi) == {r["id"] for r in before}
    raw = load(oof/"oof.json")
    assert len(raw) == 1433 and set(fi) == {r["id"] for r in raw}
    data = []
    for r in raw:
        assert all(r[k] == fi[r["id"]][k] for k in ("id", "date", "league", "season", "label", "goals"))
        if r["id"] in bi:
            assert all(r[k] == bi[r["id"]][k] for k in ("id", "date", "league", "label", "goals"))
        b = bi[r["id"]]["arms"]["advantage_ridge3"] if r["id"] in bi else r["arms"]["market"]
        data.append({**fi[r["id"]], **r, "baseline": b})
    di = {r["id"]: r for r in data}
    paths = list(load(oof/"source_hashes.json"))+list(load(baseline/"source_hashes.json"))+[
        str(oof/"oof.json"), str(oof_receipt), str(baseline/"predictions.json"),
        str(baseline_receipt), str(Path(__file__)),
        str(ROOT/"scripts/research_change_spectral_advantage_gate.py")]
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    for parent in (oof, baseline):
        for p, d in load(parent/"source_hashes.json").items():
            assert hashes[p] == d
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
    refits = scalar = pollution = likelihood = gradients = choices = pairs_checked = 0
    max_error = 0.
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in data if r["league"] == league and r["date"] < day and r["eligible"]]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [di[r["id"]] for r in originals]
            assert len(past) >= 30 and all(r["eligible"] for r in targets)
            fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in targets], "selection": {}}
            results = {}
            for name, ridge in SPECS.items():
                results[name], meta, info = fit_predict(past, targets, ridge)
                fold["selection"][name] = meta
                if info is not None:
                    refits += 1
                    if verify:
                        scaler, beta, args = info
                        ps = [[float(expit(float(np.r_[1., scaler.transform([vector(r, n)])[0]]@beta)))
                               for n in NAMES] for r in targets]
                        np.testing.assert_allclose(ps, meta["gain_probabilities"], atol=1e-12, rtol=0)
                        scalar += len(targets)*len(NAMES)
                        if league not in probed:
                            changed = copy.deepcopy(targets)
                            for r in changed:
                                r.update(label=2, goals=[90, 80], xg=[50., 60.],
                                         process_statistics=[[99.]*8]*2, season="1900")
                            p, m, _ = fit_predict(past, changed, ridge)
                            assert p == results[name] and m == meta
                            pollution += 1
                            q = np.random.default_rng(731).normal(0, .005, 41)
                            val, grad = objective(q, *args)
                            X, y, w, penalty = args
                            ll = [np.log(1+np.exp(float(x@q)))-k*float(x@q) for x, k in zip(X, y)]
                            independent = w@np.array(ll)/w.sum()+.5*np.sum(penalty*q*q)
                            np.testing.assert_allclose(val, independent, atol=1e-12, rtol=0)
                            likelihood += 1
                            for k in range(41):
                                hi, lo = q.copy(), q.copy()
                                hi[k] += 1e-5
                                lo[k] -= 1e-5
                                err = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-grad[k])
                                assert err < 1e-6
                                max_error = max(max_error, err)
                                gradients += 1
                if verify:
                    # Reconstruct earlier candidate pairs and choices without fitting helpers.
                    all_pairs, decisive = [], []
                    for r in past:
                        b = int(np.argmax(r["baseline"]))
                        for n in NAMES:
                            c = int(np.argmax(r["arms"][n]))
                            if b != c:
                                all_pairs.append([r["id"], n])
                                if (b == r["label"]) != (c == r["label"]):
                                    decisive.append([r["id"], n])
                    assert all_pairs == meta["disagreement_pairs"] and decisive == meta["decisive_pairs"]
                    pairs_checked += len(all_pairs)
                    for j, r in enumerate(targets):
                        candidates = [(float(meta["gain_probabilities"][j][k]), k, n)
                                      for k, n in enumerate(NAMES)
                                      if np.argmax(r["baseline"]) != np.argmax(r["arms"][n])
                                      and meta["gain_probabilities"][j][k] > .55]
                        chosen = min(candidates, key=lambda v: (-v[0], v[1]))[2] if candidates else "round94_best"
                        assert chosen == meta["selected"][j]
                        assert results[name][j] == (r["baseline"] if chosen == "round94_best" else r["arms"][chosen])
                        choices += 1
            if any(m["learned"] for m in fold["selection"].values()):
                probed.add(league)
            if verify:
                assert fold == saved_folds[len(folds)]
            folds.append(fold)
            for j, r in enumerate(originals):
                arms = {"market": r["arms"]["market"], "round22_best": r["arms"]["gate_ridge3.0"],
                        "round94_best": di[r["id"]]["baseline"]}
                arms.update({n: p[j] for n, p in results.items()})
                row = {**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                       "arms": arms}
                if verify:
                    assert row == saved[r["id"]]
                rows.append(row)
        print(day, len(rows), refits, "verified" if verify else "expanded gain trained", flush=True)
    assert len(rows) == len({r["id"] for r in rows}) == 258
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    if verify:
        assert summary == load(output/"summary.json") and len(folds) == len(saved_folds)
        save(receipt, {"status": "PASS", "full_target_denominator": 258, "complete_folds": len(folds),
            "complete_refits": refits, "scalar_gain_probabilities": scalar, "target_pollution": pollution,
            "independent_likelihood": likelihood, "gradient_coordinates": gradients,
            "max_gradient_error": max_error, "independent_choices": choices,
            "independent_prior_pairs": pairs_checked, "source_hashes": len(hashes),
            "production_activation": False})
    else:
        for n, v in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(n+".json"), v)
    print("PASS" if verify else sorted((n, v["hits"]) for n, v in summary["overall"].items()), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    for n in ("source", "priced", "incumbent", "baseline", "baseline-receipt", "oof",
              "oof-receipt", "output", "receipt"):
        p.add_argument("--"+n)
    a = p.parse_args()
    execute(*[Path(v).resolve() for v in (a.source, a.priced, a.incumbent, a.baseline,
             a.baseline_receipt, a.oof, a.oof_receipt, a.output)], a.verify,
            Path(a.receipt).resolve() if a.receipt else None)
