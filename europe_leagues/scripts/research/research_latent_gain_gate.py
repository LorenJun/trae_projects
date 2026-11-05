"""第135轮六/九候选条件收益门控；共同资格六候选为匹配对照。"""
import argparse
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.preprocessing import StandardScaler
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research_change_group_information import prepare_inputs, weights
from scripts.research_change_compact import draw_design
from scripts.research_change_expanded_advantage_gate import NAMES as LEGACY
from scripts.research_change_spectral_advantage_gate import objective
from scripts.research.research_latent_history_oof import NAMES as LATENT

SPECS = {f"gain_{kind}_ridge{ridge}": {"names": list(LEGACY)+(list(LATENT) if kind == "expanded9" else []),
    "matched": kind != "legacy6", "ridge": ridge}
    for kind in ("legacy6", "matched6", "expanded9") for ridge in (.3, 3.)}
POLICY = {"round": 135, "specs": SPECS, "full_target_denominator": 258,
    "historical_oof_denominator": 1433, "same_beijing_day_exclusive": True,
    "league_independent": True, "replacement_threshold": .55,
    "minimum_decisive_pairs": 20, "required_decisive_classes": [0, 1],
    "scaler": "all_prior_disagreements_before_decisive_filter",
    "current_baseline": "actual_round94_prior_day_OOF_for_258_rows",
    "other_baseline": "actual_market_OOF",
    "transfer_assumption": "old_market_gain_transfers_to_current_incumbent_conditioned_on_pair",
    "pair_weight": "season_weight_divided_by_number_of_candidates",
    "both_wrong_pairs": "not_decisive_no_gain_supervision",
    "probability": "selected_original_candidate_or_incumbent",
    "untouched_holdout": False, "production_activation": False}


def vector(row, name, names):
    b, p = np.asarray(row["baseline"]), np.asarray(row["arms"][name])
    gaps = [float(np.sort(a)[-1]-np.sort(a)[-2]) for a in (b, p)]
    v = b.tolist()+p.tolist()+(np.log(p)-np.log(b)).tolist()+[float(b.max()), float(p.max())]
    v += gaps+draw_design(row["change_features"])+[float(name == n) for n in names]
    assert len(v) == 34+len(names) and np.isfinite(v).all()
    return v


def fit_predict(past, targets, spec):
    names, ridge = spec["names"], spec["ridge"]
    pairs = [(r, n) for r in past for n in names
        if np.argmax(r["baseline"]) != np.argmax(r["arms"][n])]
    decisive = [i for i, (r, n) in enumerate(pairs)
        if (np.argmax(r["baseline"]) == r["label"]) != (np.argmax(r["arms"][n]) == r["label"])]
    y = np.array([int(np.argmax(pairs[i][0]["arms"][pairs[i][1]]) == pairs[i][0]["label"])
                  for i in decisive])
    scores = np.zeros((len(targets), len(names)))
    info = None
    meta = {"disagreement_pairs": [[r["id"], n] for r, n in pairs],
        "decisive_pairs": [[pairs[i][0]["id"], pairs[i][1]] for i in decisive],
        "learned": len(decisive) >= 20 and set(y) == {0, 1}}
    if meta["learned"]:
        w = weights([r for r, _ in pairs])/len(names)
        scaler = StandardScaler().fit([vector(r, n, names) for r, n in pairs], sample_weight=w)
        all_x = scaler.transform([vector(r, n, names) for r, n in pairs])
        x = np.c_[np.ones(len(decisive)), all_x[decisive]]
        penalty = np.r_[.1, np.full(34+len(names), ridge)]
        args = x, y, w[decisive], penalty
        result = minimize(objective, np.zeros(x.shape[1]), args=args, jac=True,
            method="L-BFGS-B", options={"maxiter": 400, "ftol": 1e-12, "gtol": 1e-7})
        assert result.success, result.message
        t = np.c_[np.ones(len(targets)*len(names)), scaler.transform(
            [vector(r, n, names) for r in targets for n in names])]
        scores = expit(t@result.x).reshape(len(targets), len(names))
        meta.update(beta=result.x.tolist(), scaler_mean=scaler.mean_.tolist(),
            scaler_scale=scaler.scale_.tolist(), objective=float(result.fun))
        info = scaler, result.x, args
    selected, probabilities = [], []
    for j, r in enumerate(targets):
        masked = scores[j].copy()
        for k, n in enumerate(names):
            if np.argmax(r["baseline"]) == np.argmax(r["arms"][n]):
                masked[k] = 0.
        k = int(masked.argmax())
        chosen = names[k] if masked[k] > .55 else "round94_best"
        selected.append(chosen)
        probabilities.append(r["baseline"] if chosen == "round94_best" else r["arms"][chosen])
    meta.update(gain_probabilities=scores.tolist(), selected=selected)
    return probabilities, meta, info


def assemble(workspace):
    features, before = prepare_inputs(workspace/"change_direction_recovered_history_2026-10-31",
        workspace/"change_direction_round39_2026-10-31", workspace/"change_direction_round22_2026-10-31")
    fi = {r["id"]: r for r in features}
    legacy = load(workspace/"change_direction_round95_2026-10-31/oof.json")
    latent = {r["id"]: r for r in load(workspace/"change_direction_round135_latent_oof_2026-11-01/oof.json")}
    baseline = {r["id"]: r for r in load(workspace/"change_direction_round94_2026-10-31/predictions.json")}
    assert len(fi) == len(legacy) == len(latent) == 1433 and len(baseline) == len(before) == 258
    rows = []
    for r in legacy:
        q, l = fi[r["id"]], latent[r["id"]]
        assert all(q[k] == r[k] == l[k] for k in ("id", "date", "league", "season", "label", "goals"))
        if r["id"] in baseline:
            assert all(q[k] == baseline[r["id"]][k] for k in ("id", "date", "league", "label", "goals"))
        b = baseline[r["id"]]["arms"]["advantage_ridge3"] if r["id"] in baseline else r["arms"]["market"]
        rows.append({**q, **r, "baseline": b, "latent_eligible": l["eligible"],
            "arms": {**r["arms"], **l["arms"]}})
    assert set(fi) == {r["id"] for r in rows} == set(latent)
    assert all(r["eligible"] and r["latent_eligible"] for r in rows if r["id"] in baseline)
    return rows, before


def sources(workspace):
    paths, hashes = [], {}
    for n in (132, 134):
        path = workspace/f"change_direction_round{n}_final_audit_2026-11-01.json"
        receipt = load(path)
        assert receipt["status"] == "PASS_FINAL_READBACK"
        hashes.update(receipt["source_hashes"])
        paths.append(path)
    for n in (94, 95, 96):
        folder = workspace/f"change_direction_round{n}_2026-10-31"
        hashes.update(load(folder/"source_hashes.json"))
        paths += [folder/(s+".json") for s in ("predictions", "folds", "source_hashes")]
        p = workspace/f"change_direction_round{n}_verification_2026-10-31.json"
        assert load(p)["status"] == "PASS"
        paths.append(p)
    oof = workspace/"change_direction_round135_latent_oof_2026-11-01"
    hashes.update(load(oof/"source_hashes.json"))
    paths += [oof/(s+".json") for s in ("oof", "folds", "summary", "policy", "source_hashes")]
    receipt_path = workspace/"change_direction_round135_oof_verification_2026-11-01.json"
    assert load(receipt_path)["status"] == "PASS"
    paths += [receipt_path, Path(__file__).resolve()]
    hashes.update({str(p): digest(p) for p in paths})
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    return hashes


def independent_checks(past, targets, spec, ps, meta, info):
    names = spec["names"]
    top = lambda p: max(range(3), key=lambda k: p[k])
    pairs, decisive = [], []
    for r in past:
        b = top(r["baseline"])
        for n in names:
            c = top(r["arms"][n])
            if b != c:
                pairs.append([r["id"], n])
                if (b == r["label"]) != (c == r["label"]):
                    decisive.append([r["id"], n])
    assert pairs == meta["disagreement_pairs"] and decisive == meta["decisive_pairs"]
    error = 0.
    if info is not None:
        scaler, beta, args = info
        scalar = [[float(expit(float(np.r_[1., scaler.transform([vector(r, n, names)])[0]]@beta)))
                   for n in names] for r in targets]
        np.testing.assert_allclose(scalar, meta["gain_probabilities"], atol=1e-12, rtol=0)
        x, y, w, penalty = args
        q = np.linspace(-.006, .007, len(beta))
        value, gradient = objective(q, *args)
        logits = x@q
        other = float(np.average(np.logaddexp(0., logits)-y*logits, weights=w)
                      +.5*np.sum(penalty*q*q))
        assert abs(value-other) < 1e-12
        for k in range(len(q)):
            hi, lo = q.copy(), q.copy()
            hi[k] += 1e-5
            lo[k] -= 1e-5
            ge = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-gradient[k])
            assert ge < 1e-6
            error = max(error, ge)
        # Reconstruct weighted moments over all disagreements, before filtering.
        by_id = {r["id"]: r for r in past}
        vectors = np.asarray([vector(by_id[i], n, names) for i, n in pairs])
        ww = weights([by_id[i] for i, n in pairs])/len(names)
        mean = np.average(vectors, axis=0, weights=ww)
        variance = np.average((vectors-mean)**2, axis=0, weights=ww)
        np.testing.assert_allclose(mean, scaler.mean_, atol=1e-12, rtol=0)
        np.testing.assert_allclose(variance, scaler.var_, atol=1e-12, rtol=0)
    for j, r in enumerate(targets):
        choices = [(meta["gain_probabilities"][j][k], k, n) for k, n in enumerate(names)
            if top(r["baseline"]) != top(r["arms"][n]) and meta["gain_probabilities"][j][k] > .55]
        chosen = min(choices, key=lambda v: (-v[0], v[1]))[2] if choices else "round94_best"
        assert chosen == meta["selected"][j]
        assert ps[j] == (r["baseline"] if chosen == "round94_best" else r["arms"][chosen])
    changed = copy.deepcopy(targets)
    for r in changed:
        r.update(label=-999, goals=[999, 888], xg=[777., 666.], season="1900",
            process_statistics=[[999.]*8]*2, future_results=[999])
    p, m, _ = fit_predict(past, changed, spec)
    assert p == ps and m == meta
    return {"pairs": len(pairs), "choices": len(targets),
        "scalar_scores": len(targets)*len(names) if info is not None else 0,
        "gradient_coordinates": len(info[1]) if info is not None else 0,
        "max_gradient_error": error}


def execute(workspace, verify=False):
    output = workspace/"change_direction_round135_2026-10-31"
    hashes = sources(workspace)
    data, before = assemble(workspace)
    di = {q["id"]: q for q in data}
    controls = load(workspace/"change_direction_round134_2026-10-31/predictions.json")
    inherited = {q["id"]: q for q in controls}
    old96 = {q["id"]: q for q in load(workspace/"change_direction_round96_2026-10-31/predictions.json")}
    if verify:
        assert hashes == load(output/"source_hashes.json") and POLICY == load(output/"policy.json")
        saved = {q["id"]: q for q in load(output/"predictions.json")}
        saved_folds = load(output/"folds.json")
    else:
        assert not output.exists() and output.parent.is_dir()
        output.mkdir()
        save(output/"source_hashes.json", hashes)
        save(output/"policy.json", POLICY)
    rows, folds = [], []
    checks = {"pairs": 0, "choices": 0, "scalar_scores": 0, "gradient_coordinates": 0}
    error, legacy_error = 0., 0.
    for day, league in sorted({(q["date"], q["league"]) for q in before}):
        originals = [q for q in before if q["date"] == day and q["league"] == league]
        targets = [di[q["id"]] for q in originals]
        fold = {"date": day, "league": league, "target_ids": [q["id"] for q in targets], "schemes": {}}
        results = {}
        for name, spec in SPECS.items():
            past = [q for q in data if q["date"] < day and q["league"] == league and q["eligible"]
                and (not spec["matched"] or q["latent_eligible"])]
            ps, meta, info = fit_predict(past, targets, spec)
            results[name] = ps
            fold["schemes"][name] = {"training_ids": [q["id"] for q in past], **meta}
            if name.startswith("gain_legacy6"):
                oldname = "expanded_gain_ridge0.3" if spec["ridge"] == .3 else "expanded_gain_ridge3"
                for j, q in enumerate(targets):
                    e = max(abs(a-b) for a, b in zip(ps[j], old96[q["id"]]["arms"][oldname]))
                    assert e < 1e-12, ("legacy96_not_reproduced", q["id"], name, e)
                    legacy_error = max(legacy_error, e)
            if verify:
                stats = independent_checks(past, targets, spec, ps, meta, info)
                error = max(error, stats.pop("max_gradient_error"))
                for k, v in stats.items():
                    checks[k] += v
        if verify:
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        for j, q in enumerate(originals):
            row = copy.deepcopy(inherited[q["id"]])
            row["arms"].update({n: p[j] for n, p in results.items()})
            if verify:
                assert row == saved[q["id"]]
            rows.append(row)
        print("GATE135", day, league, len(rows), "verified" if verify else "trained", flush=True)
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(folds) == 88
    summary = summarize(rows, list(rows[0]["arms"]))
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    if verify:
        assert summary == load(output/"summary.json")
        path = workspace/"change_direction_round135_verification_2026-10-31.json"
        assert not path.exists()
        save(path, {"status": "PASS", "full_target_denominator": 258, "complete_folds": 88,
            "gate_fit_attempts": 528, "all_fold_target_pollution_checks": 528,
            "legacy96_probability_error": legacy_error, "max_gradient_error": error,
            **checks, "source_hashes": hashes, "production_activation": False})
    else:
        for n, obj in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(n+".json"), obj)
    print("GATE135_PASS", [(n, summary["overall"][n]["hits"]) for n in SPECS], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    execute(ROOT.parent, p.parse_args().verify)
