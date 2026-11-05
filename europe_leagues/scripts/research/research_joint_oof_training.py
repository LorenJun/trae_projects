"""Joint 1X2 pooling and compact stacking with strict prior-day OOF calibration."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from scripts.research.research_complete_chain_oof import load, digest
from scripts.research_change_three_seasons import save
from scripts.research_change_direction import summarize
from scripts.research_market_direction_residual import metrics

COMPONENTS = ("complete_chain", "market", "style", "shots", "roster",
              "compact", "graph", "spectral_df10", "spectral_df30")
SPECS = {f"{kind}_{loss}": (kind, loss)
         for kind in ("pool", "compact") for loss in ("NLL", "Brier")}
POLICY = {
    "model": "joint_oof_training_v2", "components": COMPONENTS, "specs": SPECS,
    "same_beijing_day_exclusive": True, "league_independent": True,
    "training": "real_complete_chain_eligible_OOF_only",
    "minimum_training_rows": 60, "old_season_weight": .25,
    "pool": "convex_probability_pool_nonnegative_sum_one",
    "pool_prior": "complete_chain_weight_one", "pool_l2": .05,
    "compact_design": "two_market_log_odds_and_two_component_vs_market_log_odds_each",
    "compact_l2": .3, "intercept_l2": .1,
    "compact_offset": "actual_market_probability", "logit_clipping": False,
    "objective": "NLL_or_multiclass_Brier", "hyperparameter_search": False,
    "calibration": "prior_candidate_OOF_temperature_and_centered_intercepts",
    "calibration_minimum_rows": 60, "calibration_l2": .5,
    "selector": "last_80_prior_league_predictions_minimum_40",
    "selector_gate": "NLL_Brier_not_worse_net_hits_positive_draw_FP_not_increased",
    "scope": "observed_historical_postmatch_refetch_research",
    "untouched_holdout": False, "production_activation": False,
}


def weights(rs):
    w = np.array([.25 if r["season"] == "2025" else 1. for r in rs])
    return w/w.sum()


def compact_vector(r):
    market = np.array(r["arms"]["market"])
    v = [np.log(market[0]/market[2]), np.log(market[1]/market[2])]
    for n in COMPONENTS:
        if n == "market":
            continue
        delta = np.log(np.array(r["arms"][n])/market)
        v += [delta[0]-delta[2], delta[1]-delta[2]]
    return v


def fit(rs, name):
    kind, loss = SPECS[name]
    w, y = weights(rs), np.array([r["label"] for r in rs])
    truth = np.eye(3)[y]
    if kind == "pool":
        P = np.array([[r["arms"][n] for n in COMPONENTS] for r in rs])
        prior = np.eye(len(COMPONENTS))[0]
        def objective(beta):
            p = np.einsum("nmc,m->nc", P, beta)
            if loss == "NLL":
                value = -w@np.log(p[np.arange(len(y)), y])
                gradient = -np.einsum("n,nm->m", w/p[np.arange(len(y)), y],
                                      P[np.arange(len(y)), :, y])
            else:
                error = p-truth
                value = w@np.square(error).sum(axis=1)
                gradient = 2*np.einsum("n,nc,nmc->m", w, error, P)
            return float(value+.025*np.square(beta-prior).sum()), gradient+.05*(beta-prior)
        result = minimize(objective, prior, jac=True, method="SLSQP",
            bounds=[(0., 1.)]*len(prior),
            constraints={"type": "eq", "fun": lambda x: x.sum()-1,
                         "jac": lambda x: np.ones(len(x))},
            options={"maxiter": 500, "ftol": 1e-12})
        assert result.success, result.message
        beta = np.maximum(result.x, 0)
        beta /= beta.sum()
        return {"kind": kind, "weights": beta.tolist()}, objective
    X = np.c_[np.ones(len(rs)), [compact_vector(r) for r in rs]]
    offset = np.log([r["arms"]["market"] for r in rs])
    penalty = np.r_[.1, np.full(X.shape[1]-1, .3)]
    def objective(flat):
        beta = flat.reshape(-1, 3)
        z = offset+X@beta
        p = softmax(z, axis=1)
        if loss == "NLL":
            value = w@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
            dz = p-truth
        else:
            error = p-truth
            value = w@np.square(error).sum(axis=1)
            dz = 2*p*(error-(p*error).sum(axis=1, keepdims=True))
        return float(value+.5*np.sum(penalty[:, None]*beta*beta)), (
            X.T@(w[:, None]*dz)+penalty[:, None]*beta).ravel()
    result = minimize(objective, np.zeros(X.shape[1]*3), jac=True, method="L-BFGS-B",
                      options={"maxiter": 600, "ftol": 1e-12, "gtol": 1e-8})
    assert result.success, result.message
    return {"kind": kind, "beta": result.x.reshape(-1, 3).tolist()}, objective


def predict(model, r, scalar=False):
    if model["kind"] == "pool":
        return [sum(w*r["arms"][n][k] for n, w in zip(COMPONENTS, model["weights"]))
                for k in range(3)]
    x = [1.]+compact_vector(r)
    b = np.array(model["beta"])
    delta = [sum(v*coef for v, coef in zip(x, b[:, k])) for k in range(3)]
    z = np.log(r["arms"]["market"])+delta
    if scalar:
        ex = [float(np.exp(v-max(z))) for v in z]
        return [v/sum(ex) for v in ex]
    return softmax(z).tolist()


def calibrate(rs, arm):
    if len(rs) < 60:
        return {"temperature": 1., "bias": [0., 0., 0.], "trained": False}
    X = np.log([r["arms"][arm] for r in rs])
    y, w = np.array([r["label"] for r in rs]), weights(rs)
    def objective(b):
        scale = np.exp(b[0])
        z = scale*X+b[1:]-np.mean(b[1:])
        p = softmax(z, axis=1)
        dz = w[:, None]*(p-np.eye(3)[y])
        value = w@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])+.25*b@b
        return float(value), np.r_[np.sum(dz*X)*scale, dz.sum(axis=0)]+.5*b
    result = minimize(objective, np.zeros(4), jac=True, method="L-BFGS-B",
                      bounds=[(-.7, .7)]+[(None, None)]*3,
                      options={"ftol": 1e-12})
    assert result.success
    return {"temperature": float(np.exp(-result.x[0])),
            "bias": (result.x[1:]-result.x[1:].mean()).tolist(), "trained": True}


def selector(previous, names):
    rs = sorted(previous, key=lambda r: (r["date"], r["id"]))[-80:]
    if len(rs) < 40:
        return "complete_chain", {"n": len(rs), "qualified": []}
    baseline = metrics(rs, "complete_chain")
    scores = {n: metrics(rs, n) for n in names}
    qualified = [n for n, m in scores.items()
        if m["nll"] <= baseline["nll"] and m["brier"] <= baseline["brier"] and
        m["hits"] > baseline["hits"] and
        m["draw_false_positives"] <= baseline["draw_false_positives"]]
    chosen = min(qualified, key=lambda n: (scores[n]["nll"], scores[n]["brier"])) if qualified else "complete_chain"
    return chosen, {"n": len(rs), "ids": [r["id"] for r in rs],
                    "qualified": qualified, "metrics": scores, "baseline": baseline}


def execute(work, verify=False):
    source = work/"complete_chain_oof_2026-11-01"
    out = work/"joint_oof_training_v2_2026-11-01"
    out.mkdir(exist_ok=True)
    assert load(source/"final_verification.json")["status"] == "PASS_RESEARCH_READBACK"
    raw = load(source/"oof.json")
    assert len(raw) == len({r["id"] for r in raw}) == 1433
    paths = [source/"oof.json", source/"final_verification.json",
             source/"component_verification.json", Path(__file__),
             ROOT/"scripts/research_market_direction_residual.py"]
    hashes = {str(p): digest(p) for p in paths}
    policy = json.loads(json.dumps(POLICY))
    saved = saved_folds = None
    if verify:
        assert hashes == load(out/"source_hashes.json") and policy == load(out/"policy.json")
        saved = {r["id"]: r for r in load(out/"predictions.json")}
        saved_folds = load(out/"folds.json")
    else:
        save(out/"policy.json", policy)
        save(out/"source_hashes.json", hashes)
    data = [{k: r[k] for k in ("id", "date", "league", "season", "label", "eligible",
             "reference_target", "market_fields_complete", "goals", "home_id", "away_id")} |
            {"arms": {n: r["arms"][n] for n in COMPONENTS}} for r in raw]
    rows, folds, probes = [], [], set()
    names = list(SPECS)+[n+"_calibrated" for n in SPECS]
    checks = {"target_pollution": 0, "scalar_probabilities": 0,
              "gradient_coordinates": 0, "prior_training_edges": 0}
    for day, league in sorted({(r["date"], r["league"]) for r in data}):
        past = [r for r in data if r["league"] == league and r["date"] < day and r["eligible"]]
        today = [r for r in data if r["league"] == league and r["date"] == day]
        previous = [r for r in rows if r["league"] == league and r["date"] < day and r["joint_fitted"]]
        ready = len(past) >= 60 and {r["label"] for r in past} == {0, 1, 2}
        checks["prior_training_edges"] += len(past)+len(previous)
        fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                "calibration_ids": [r["id"] for r in previous], "target_ids": [r["id"] for r in today],
                "learned": ready, "models": {}, "calibrators": {}}
        choice, selection = selector(previous, names)
        fold["choice"], fold["selection"] = choice, selection
        ps = {}
        for name in SPECS:
            if ready:
                model, objective = fit(past, name)
                fold["models"][name] = model
                ps[name] = [predict(model, r) for r in today]
                if verify and (league, name) not in probes:
                    probes.add((league, name))
                    changed = copy.deepcopy(today)
                    for r in changed:
                        r.update(label=2, goals=[90, 80], xg=[50., 60.],
                                 process_statistics=[[99.]*8]*2)
                    assert ps[name] == [predict(model, r) for r in changed]
                    checks["target_pollution"] += len(today)
                    beta = np.array(model.get("weights", model.get("beta"))).ravel()
                    if model["kind"] == "pool":
                        beta = np.full(len(beta), 1/len(beta))
                    grad = objective(beta)[1]
                    for k in range(len(beta)):
                        hi, lo = beta.copy(), beta.copy()
                        hi[k] += 1e-6
                        lo[k] -= 1e-6
                        assert abs((objective(hi)[0]-objective(lo)[0])/2e-6-grad[k]) < 1e-6
                        checks["gradient_coordinates"] += 1
                for r, p in zip(today, ps[name]):
                    np.testing.assert_allclose(predict(model, r, scalar=True), p, atol=1e-12)
                    checks["scalar_probabilities"] += 1
            else:
                ps[name] = [r["arms"]["complete_chain"] for r in today]
            cal = calibrate(previous, name)
            fold["calibrators"][name] = cal
            ps[name+"_calibrated"] = [
                softmax(np.log(p)/cal["temperature"]+cal["bias"]).tolist() for p in ps[name]]
        for i, r in enumerate(today):
            arms = {**r["arms"], **{n: p[i] for n, p in ps.items()}}
            arms["selected"] = arms[choice]
            row = {**r, "joint_fitted": ready and r["eligible"], "choice": choice, "arms": arms}
            if verify:
                sr = saved[row["id"]]
                assert all(sr[k] == row[k] for k in row if k != "arms")
                for n, p in arms.items():
                    np.testing.assert_allclose(p, sr["arms"][n], atol=1e-10, rtol=0)
            rows.append(row)
        if verify:
            sf = saved_folds[len(folds)]
            assert {k:v for k,v in fold.items() if k != "models"} == {k:v for k,v in sf.items() if k != "models"}
            for n, m in fold["models"].items():
                for k in m:
                    if k == "kind":
                        assert m[k] == sf["models"][n][k]
                    else:
                        np.testing.assert_allclose(m[k], sf["models"][n][k], atol=1e-10, rtol=0)
        folds.append(fold)
        if len(folds) % 50 == 0:
            print(day, league, len(rows), "/", len(data), "verify" if verify else "train", flush=True)
    targets = [r for r in rows if r["reference_target"]]
    assert len(targets) == 258
    all_names = ["complete_chain", "market", *names, "selected"]
    summary = {n: summarize(rs, all_names) for n, rs in (
        ("current_258", targets), ("all_1433", rows),
        ("fitted", [r for r in rows if r["joint_fitted"]]),
        ("current_complete_fields", [r for r in targets if r["market_fields_complete"]]))}
    if verify:
        assert summary == load(out/"summary.json")
        assert all(digest(Path(p)) == sha for p, sha in hashes.items())
        save(out/"verification.json", {"status": "PASS_FULL_REFIT", **checks,
            "folds": len(folds), "historical_rows": len(rows), "current_rows": len(targets),
            "joint_fitted_rows": sum(r["joint_fitted"] for r in rows),
            "source_hashes": hashes, "production_activation": False})
    else:
        for n, v in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(out/(n+".json"), v)
        models = {}
        for league in sorted({r["league"] for r in data}):
            past = [r for r in data if r["league"] == league and r["eligible"]]
            previous = [r for r in rows if r["league"] == league and r["joint_fitted"]]
            models[league] = {"cutoff_exclusive": "2026-11-01", "training_ids": [r["id"] for r in past],
                "models": {n: fit(past, n)[0] for n in SPECS},
                "calibrators": {n: calibrate(previous, n) for n in SPECS}}
        save(out/"trained_models.json", {"policy": policy, "leagues": models, "production_activation": False})
    print(json.dumps(summary["current_258"]["overall"], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    execute(args.work.resolve(), args.verify)
