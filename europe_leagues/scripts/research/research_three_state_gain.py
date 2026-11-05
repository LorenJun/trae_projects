"""第137轮：全部历史分歧的三状态期望收益；固定阈值与共同资格。"""
import argparse
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp, softmax
from sklearn.preprocessing import StandardScaler
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research_change_group_information import weights
from scripts.research.research_latent_gain_gate import assemble, vector
from scripts.research.research_uniform_gain import SPECS as PARENT, hashes_readback

SPECS = {n.replace("uniform_", "three_state_"): copy.deepcopy(s) for n, s in PARENT.items()}
POLICY = {"round": 137, "specs": SPECS, "full_target_denominator": 258,
    "historical_oof_denominator": 1433, "same_beijing_day_exclusive": True,
    "league_independent": True, "minimum_pairs": 30, "required_classes": [0, 1, 2],
    "threshold": .05, "states": ["baseline_correct", "candidate_correct", "both_wrong"],
    "new_arms": 4, "inherited_arms": 122, "untouched_holdout": False,
    "production_activation": False}


def objective(beta, x, y, w, penalty):
    b = beta.reshape(x.shape[1], 3)
    z = x @ b
    p = softmax(z, axis=1)
    value = np.average(logsumexp(z, axis=1)-z[np.arange(len(y)), y], weights=w)
    value += .5*np.sum(penalty[:, None]*b*b)
    residual = p.copy()
    residual[np.arange(len(y)), y] -= 1
    gradient = x.T @ (residual*w[:, None])/w.sum()+penalty[:, None]*b
    return float(value), gradient.ravel()


def fit_predict(past, targets, spec):
    names = spec["names"]
    pairs = [(r, n) for r in past for n in names
        if np.argmax(r["baseline"]) != np.argmax(r["arms"][n])]
    y = np.asarray([0 if np.argmax(r["baseline"]) == r["label"] else
        1 if np.argmax(r["arms"][n]) == r["label"] else 2 for r, n in pairs], dtype=int)
    meta = {"disagreement_pairs": [[r["id"], n] for r, n in pairs],
        "supervision_states": y.tolist(), "learned": len(pairs) >= 30 and set(y) == {0, 1, 2}}
    scores = np.zeros((len(targets), len(names), 3))
    info = None
    if meta["learned"]:
        w = weights([r for r, n in pairs])/len(names)
        values = [vector(r, n, names) for r, n in pairs]
        values = np.asarray(values)
        # Centered weighted moments avoid negative roundoff variance on constants.
        scaler = StandardScaler()
        scaler.mean_ = np.average(values, axis=0, weights=w)
        scaler.var_ = np.average((values-scaler.mean_)**2, axis=0, weights=w)
        scaler.scale_ = np.sqrt(scaler.var_)
        scaler.scale_[scaler.scale_ < 1e-12] = 1.
        scaler.n_features_in_ = values.shape[1]
        scaler.n_samples_seen_ = float(w.sum())
        x = np.c_[np.ones(len(pairs)), scaler.transform(values)]
        penalty = np.r_[.1, np.full(x.shape[1]-1, spec["ridge"])]
        args = x, y, w, penalty
        fit = minimize(objective, np.zeros(x.shape[1]*3), args=args, jac=True,
            method="L-BFGS-B", options={"maxiter": 500, "ftol": 1e-13, "gtol": 1e-8})
        assert fit.success, fit.message
        assert np.max(np.abs(objective(fit.x, *args)[1])) < 1e-6
        t = np.c_[np.ones(len(targets)*len(names)), scaler.transform(
            [vector(r, n, names) for r in targets for n in names])]
        scores = softmax(t @ fit.x.reshape(x.shape[1], 3), axis=1).reshape(
            len(targets), len(names), 3)
        # Use deterministic scalar summation for candidate ties across BLAS layouts.
        b = fit.x.reshape(x.shape[1], 3)
        scalar = np.zeros_like(scores)
        for j, r in enumerate(targets):
            for k, n in enumerate(names):
                xx = [1.]+[(a-m)/s for a, m, s in zip(
                    vector(r, n, names), scaler.mean_, scaler.scale_)]
                z = [math.fsum(a*float(bb[c]) for a, bb in zip(xx, b)) for c in range(3)]
                ex = [math.exp(a-max(z)) for a in z]
                scalar[j, k] = [a/math.fsum(ex) for a in ex]
        np.testing.assert_allclose(scalar, scores, atol=1e-12, rtol=0)
        scores = scalar
        meta.update(beta=fit.x.tolist(), scaler_mean=scaler.mean_.tolist(),
            scaler_scale=scaler.scale_.tolist(), objective=float(fit.fun))
        info = scaler, fit.x, args
    selected, probabilities = [], []
    for j, r in enumerate(targets):
        choices = [(float(scores[j, k, 1]-scores[j, k, 0]), k, n)
            for k, n in enumerate(names)
            if np.argmax(r["baseline"]) != np.argmax(r["arms"][n])
            and scores[j, k, 1]-scores[j, k, 0] > .05]
        chosen = min(choices, key=lambda v: (-v[0], v[1]))[2] if choices else "uniform_baseline"
        selected.append(chosen)
        probabilities.append(r["baseline"] if chosen == "uniform_baseline" else r["arms"][chosen])
    meta.update(state_probabilities=scores.tolist(), selected=selected)
    return probabilities, meta, info


def independent_checks(past, targets, spec, ps, meta, info):
    top = lambda p: max(range(3), key=lambda k: p[k])
    names = spec["names"]
    pairs, labels = [], []
    for r in past:
        for n in names:
            if top(r["baseline"]) != top(r["arms"][n]):
                pairs.append((r, n))
                labels.append(0 if top(r["baseline"]) == r["label"] else
                    1 if top(r["arms"][n]) == r["label"] else 2)
    assert [[r["id"], n] for r, n in pairs] == meta["disagreement_pairs"]
    assert labels == meta["supervision_states"]
    assert (len(pairs) >= 30 and set(labels) == {0, 1, 2}) == meta["learned"] == (info is not None)
    error, coordinates, scores = 0., 0, np.zeros((len(targets), len(names), 3))
    if info is not None:
        scaler, beta, args = info
        vv = np.asarray([vector(r, n, names) for r, n in pairs])
        ww = np.asarray([1. if r["season"] == "2026" else .25 for r, n in pairs])/len(names)
        np.testing.assert_allclose(ww, args[2], atol=0, rtol=0)
        mean = np.average(vv, axis=0, weights=ww)
        var = np.average((vv-mean)**2, axis=0, weights=ww)
        np.testing.assert_allclose(mean, scaler.mean_, atol=1e-12, rtol=0)
        np.testing.assert_allclose(var, scaler.var_, atol=1e-12, rtol=0)
        b = beta.reshape(-1, 3)
        for j, r in enumerate(targets):
            for k, n in enumerate(names):
                xx = [1.]+[(a-m)/s for a, m, s in zip(
                    vector(r, n, names), scaler.mean_, scaler.scale_)]
                z = [math.fsum(a*float(bb[c]) for a, bb in zip(xx, b)) for c in range(3)]
                ex = [math.exp(a-max(z)) for a in z]
                scores[j, k] = [a/math.fsum(ex) for a in ex]
        probe = np.linspace(-.006, .007, len(beta))
        value, gradient = objective(probe, *args)
        x, y, w, penalty = args
        probe_b = probe.reshape(-1, 3)
        losses = []
        for row, label in zip(x, y):
            z = [math.fsum(float(a)*float(bb[c]) for a, bb in zip(row, probe_b)) for c in range(3)]
            losses.append(max(z)+math.log(math.fsum(math.exp(a-max(z)) for a in z))-z[label])
        other = math.fsum(float(a)*b for a, b in zip(w, losses))/math.fsum(w)
        other += .5*math.fsum(float(p)*float(v)**2 for p, row in zip(penalty, probe_b) for v in row)
        assert abs(other-value) < 1e-12
        for k in range(len(beta)):
            hi, lo = probe.copy(), probe.copy()
            hi[k] += 1e-5
            lo[k] -= 1e-5
            delta = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-gradient[k])
            assert delta < 1e-6
            error, coordinates = max(error, delta), coordinates+1
    np.testing.assert_allclose(scores, meta["state_probabilities"], atol=1e-12, rtol=0)
    for j, r in enumerate(targets):
        choices = [(float(scores[j, k, 1]-scores[j, k, 0]), k, n)
            for k, n in enumerate(names) if top(r["baseline"]) != top(r["arms"][n])
            and scores[j, k, 1]-scores[j, k, 0] > .05]
        chosen = min(choices, key=lambda v: (-v[0], v[1]))[2] if choices else "uniform_baseline"
        assert chosen == meta["selected"][j]
        assert ps[j] == (r["baseline"] if chosen == "uniform_baseline" else r["arms"][chosen])
    changed = copy.deepcopy(targets)
    for r in changed:
        r.update(label=-999, goals=[999, 888], xg=[777., 666.], season="1900",
            process_statistics=[[999.]*8]*2, future_results=[999])
    assert fit_predict(past, changed, spec)[:2] == (ps, meta)
    return {"pairs": len(pairs), "choices": len(targets), "gradient_coordinates": coordinates,
        "scalar_scores": len(targets)*len(names)*3 if info is not None else 0,
        "max_gradient_error": error}


def sources():
    w = ROOT.parent
    final_path = w/"change_direction_round136_final_audit_2026-11-01.json"
    final = load(final_path)
    assert final["status"] == "PASS_FINAL_READBACK" and final["full_target_denominator"] == 258
    hashes = {**final["source_hashes"], str(final_path): digest(final_path)}
    synthetic_path = w/"change_direction_round137_synthetic_2026-11-01.json"
    synthetic = load(synthetic_path)
    assert synthetic["status"] == "PASS_SYNTHETIC_ONLY" and synthetic["no_real_model_fit"]
    hashes.update(synthetic["source_hashes"])
    for p in [synthetic_path, Path(__file__).resolve(),
            ROOT/"scripts/research/research_three_state_gain_pipeline.py",
            w/"change_direction_round137_preregistration_2026-11-01.md"]:
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    return hashes


def inputs():
    w = ROOT.parent
    data, before = assemble(w)
    bi = {r["id"]: r for r in load(w/"change_direction_round136_baseline_oof_2026-11-01/oof.json")}
    assert len(data) == len(bi) == 1433
    for r in data:
        assert all(r[k] == bi[r["id"]][k] for k in ("id", "date", "league", "season", "label", "goals"))
    return [{**r, "baseline": bi[r["id"]]["baseline"]} for r in data], before


def execute(verify=False):
    w = ROOT.parent
    hashes = sources()
    data, before = inputs()
    di = {r["id"]: r for r in data}
    inherited = {r["id"]: r for r in load(w/"change_direction_round136_2026-10-31/predictions.json")}
    output = w/"change_direction_round137_2026-10-31"
    if verify:
        assert load(output/"source_hashes.json") == hashes and load(output/"policy.json") == POLICY
        saved = {r["id"]: r for r in load(output/"predictions.json")}
        saved_folds = load(output/"folds.json")
    else:
        assert not output.exists() and output.parent.is_dir()
        output.mkdir()
        save(output/"source_hashes.json", hashes)
        save(output/"policy.json", POLICY)
    rows, folds = [], []
    counts = {"pairs": 0, "choices": 0, "gradient_coordinates": 0, "scalar_scores": 0}
    error = 0.
    for day, league in sorted({(r["date"], r["league"]) for r in before}):
        originals = [r for r in before if r["date"] == day and r["league"] == league]
        targets = [di[r["id"]] for r in originals]
        assert all(r["eligible"] and r["latent_eligible"] for r in targets)
        past = [r for r in data if r["date"] < day and r["league"] == league
            and r["eligible"] and r["latent_eligible"]]
        fold = {"date": day, "league": league, "target_ids": [r["id"] for r in targets], "schemes": {}}
        results = {}
        for n, spec in SPECS.items():
            ps, meta, info = fit_predict(past, targets, spec)
            results[n] = ps
            fold["schemes"][n] = {"training_ids": [r["id"] for r in past], **meta}
            if verify:
                stats = independent_checks(past, targets, spec, ps, meta, info)
                error = max(error, stats.pop("max_gradient_error"))
                for k, v in stats.items():
                    counts[k] += v
        if verify:
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        for j, r in enumerate(originals):
            row = copy.deepcopy(inherited[r["id"]])
            row["arms"].update({n: p[j] for n, p in results.items()})
            assert len(row["arms"]) == 126
            if verify:
                assert row == saved[r["id"]]
            rows.append(row)
        print("GATE137", day, league, len(rows), "verified" if verify else "trained", flush=True)
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    summary = summarize(rows, list(rows[0]["arms"]))
    hashes_readback(hashes)
    if verify:
        assert len(saved_folds) == 88 and summary == load(output/"summary.json")
        receipt = w/"change_direction_round137_verification_2026-10-31.json"
        assert not receipt.exists()
        save(receipt, {"status": "PASS", "full_target_denominator": 258,
            "complete_folds": 88, "gate_fit_attempts": 352, "all_fold_target_pollution_checks": 352,
            **counts, "max_gradient_error": error, "source_hashes": hashes})
    else:
        for n, obj in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(n+".json"), obj)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    execute(parser.parse_args().verify)
