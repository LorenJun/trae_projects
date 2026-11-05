"""Second predeclared experiment: fixed direction and mean, learned low-score shape."""
import research as first
import copy
import math
import json
import numpy as np
from scipy.special import logsumexp
from scipy.optimize import minimize
from scipy.stats import binomtest

OUT = first.OUT
ARMS = {"low_total": [0], "draw_subtype": [1, 2], "dispersion": [3]}
POLICY = {
    "schema": "score_top1_low_score_fixed_direction_mean_v1",
    "arms": ARMS, "minimum_train": 20, "ridge": 1.0,
    "shrink": "n/(n+40)", "coefficient_cap": .75,
    "fixed": "current_1X2_and_joint_matrix_mean",
    "training": "same_league_strictly_earlier_Beijing_day_actual_OOF_matrices",
    "baseline": first.POLICY["baseline"], "activation": False,
    "qualification": "historical_research_previously_inspected_targets",
    "selector": "prior_30_full_and_date_halves_Top1_gain_all_score_and_OU_metrics_nonworse",
}
T = np.arange(101)[None, None, :]
O = np.arange(3)[None, :, None]


def save(name, obj):
    first.save("low_"+name, obj)


def inputs(past, matrices, names):
    qs = np.array([first.compact(matrices[r["id"]]).sum(-1) for r in past])
    p = qs.sum(-1)
    mean = (qs*T).sum((1, 2))
    features = np.stack([
        np.broadcast_to(T <= 1, qs.shape),
        np.broadcast_to((O == 1) & (T == 0), qs.shape),
        np.broadcast_to((O == 1) & (T == 2), qs.shape),
        np.broadcast_to(np.log1p((T-mean[:, None, None])**2), qs.shape)
    ], axis=-1).astype(float)[..., names]
    logq = np.full_like(qs, -np.inf)
    np.log(qs, out=logq, where=qs > 0)
    return qs, logq, p, mean, features


def balanced(logq, p, mean, features, theta):
    logbase = logq+features@theta
    lamb = np.zeros(len(p))
    for _ in range(120):
        z = logbase+lamb[:, None, None]*T
        q = np.exp(z-logsumexp(z, axis=-1)[..., None])*p[..., None]
        current = (q*T).sum((1, 2))
        variance = (q*T*T).sum((1, 2))-((q*T).sum(-1)**2/p).sum(-1)
        error = current-mean
        if np.max(np.abs(error)) < 2e-11:
            return q
        lamb -= np.clip(error/np.maximum(variance, 1e-8), -.5, .5)
    raise ValueError("low_score_mean_projection_not_converged")


def objective(theta, data, goals):
    qs, logq, p, mean, features = data
    q = balanced(logq, p, mean, features, theta)
    labels = np.array([0 if h>a else 1 if h==a else 2 for h,a in goals])
    totals = np.array([h+a for h,a in goals])
    index = np.arange(len(goals))
    actual_features = features[index, labels, totals]
    expected_group = (q[..., None]*features).sum(2)/p[..., None]
    group_t = (q*T).sum(-1)/p
    cov = (q[..., None]*(T-group_t[..., None])[..., None]*features).sum((1, 2))
    variance = (q*(T-group_t[..., None])**2).sum((1, 2))
    gradient = (expected_group[index, labels]-actual_features
                -cov/variance[:, None]*(group_t[index, labels]-totals)[:, None])
    loss = -np.log(q[index, labels, totals]).mean()+.5*np.dot(theta, theta)
    return float(loss), gradient.mean(0)+theta


def fit(past, matrices, names, alternate=False):
    ids = [r["id"] for r in past]
    if len(past) < 20:
        return {"beta": [0.]*len(names), "training_ids": ids, "trained": False}, 0.
    data = inputs(past, matrices, names)
    goals = [r["goals"] for r in past]
    opts = {"gtol": 1e-8, "maxiter": 300}
    if not alternate:
        opts["ftol"] = 1e-15
    fitted = minimize(objective, np.zeros(len(names)), args=(data, goals), jac=True,
                      method="BFGS" if alternate else "L-BFGS-B", options=opts)
    if max(abs(objective(fitted.x, data, goals)[1])) > 1e-6:
        raise ValueError("low_score_fit_not_converged")
    gradient_error = 0.
    probe = np.full(len(names), .03)
    analytic = objective(probe, data, goals)[1]
    for i in range(len(names)):
        hi, lo = probe.copy(), probe.copy()
        hi[i] += 1e-5
        lo[i] -= 1e-5
        finite = (objective(hi, data, goals)[0]-objective(lo, data, goals)[0])/2e-5
        gradient_error = max(gradient_error, abs(finite-analytic[i]))
    if gradient_error > 1e-6:
        raise ValueError("low_score_gradient_audit_failed")
    return {"beta": (np.clip(fitted.x, -.75, .75)*len(past)/(len(past)+40)).tolist(),
            "training_ids": ids, "trained": True}, gradient_error


def project(row, q, beta, names):
    data = inputs([row], {row["id"]: q}, names)
    z = balanced(*data[1:], np.array(beta))[0].ravel()
    c = data[0][0].ravel()
    ratio = np.divide(z, c, out=np.ones_like(z), where=c > 0)
    return q*ratio[first.joint.O*101+first.joint.T]


def ou_metrics(rows, arm):
    rr = [r for r in rows if "ou" in r["arms"].get(arm, {})]
    vals = [r["arms"][arm]["ou"] for r in rr]
    n = len(vals)
    nonpush = sum(v["nonpush"] for v in vals)
    return {"n": n, "hits": sum(v["totals_hit"] for v in vals), "nonpush": nonpush,
            **{k: sum(v[k] for v in vals)/n if n else None
               for k in ("totals_nll", "totals_brier", "net_return")}}


def acceptable(rows, arm):
    if not first.acceptable(rows, arm):
        return False
    current, candidate, base = ou_metrics(rows, "active"), ou_metrics(rows, arm), ou_metrics(rows, "baseline")
    if not candidate["n"]:
        return True
    return all(candidate["hits"] >= ref["hits"]
               and candidate["totals_nll"] <= ref["totals_nll"]+1e-12
               and candidate["totals_brier"] <= ref["totals_brier"]+1e-12
               and candidate["net_return"] >= ref["net_return"]-1e-12
               for ref in (current, base))


def choose(rows):
    if len(rows) < 30:
        return "baseline"
    days = sorted({r["date"] for r in rows})
    mid = min(days[1:], key=lambda d: abs(sum(r["date"] < d for r in rows)-len(rows)/2))
    halves = [[r for r in rows if r["date"] < mid], [r for r in rows if r["date"] >= mid]]
    valid = [a for a in ARMS if all(acceptable(rr, a) for rr in [rows, *halves])]
    return min(valid, key=lambda a: (first.metrics(rows, a)["nll"], a)) if valid else "baseline"


def run():
    files = ["score_optimized_league_candidate_2026-11-03.json",
             "fotmob_market_score_verified_2026-11-02/training_rows.json",
             "fotmob_direction_training_2026-11-02/training_rows.json",
             "league_data_routes_verified_2026-11-02/predictions.json",
             "joint_clean_shot_ablation_2026-11-03/predictions.json",
             "joint_clean_shot_ablation_2026-11-03/input_rows.json",
             "joint_clean_shot_ablation_2026-11-03/folds.json"]
    hashes = {str(p): first.joint.sha(p) for p in [*(first.WORK/f for f in files),
              first.Path(__file__), first.Path(first.__file__),
              first.Path(first.joint.__file__), first.Path(first.clean.__file__),
              first.ROOT/"domain/league_score_runtime.py"]}
    save("policy.json", POLICY | {"sources": hashes})
    markets, history = first.read(files[1]), first.read(files[2])
    directions = {r["id"]: r for r in first.read(files[3])}
    clean_records = {r["id"]: r for r in first.read(files[4])}
    rows = {r["id"]: r for r in first.read(files[5])}
    folds = {(r["league"], r["date"]): r for r in first.read(files[6])}
    reference = {r["id"]: r["arms"]["baseline"] for r in
                 json.loads((OUT/"predictions.json").read_text())}
    matrices, models = {}, {}
    for r in markets:
        key = r["league"], r["date"]
        if key not in models:
            models[key] = first.score.fit(*key, history, markets)
        p = directions[r["id"]]["arms"]["recommended"]
        q = first.joint.base_matrix(models[key], r["direction_features"], p)
        if r["league"] == "premier_league" and r["id"] in rows:
            p, mean = first.clean.predict(rows[r["id"]], folds[key]["models"]["clean_joint"])
            q = first.joint.project(q, p, mean)
        v = first.evaluate(q, r["goals"])
        assert v["hits"] == reference[r["id"]]["hits"]
        assert abs(v["nll"]-reference[r["id"]]["nll"]) < 1e-12
        matrices[r["id"]] = q
    records, receipts = [], []
    refit = gradient = marginal = mean_error = 0.
    for league in sorted(first.score.ROUTES):
        queue = [r for r in markets if r["league"] == league]
        for day in sorted({r["date"] for r in queue}):
            past = [r for r in queue if r["date"] < day]
            targets = [r for r in queue if r["date"] == day]
            fitted = {a: fit(past, matrices, names) for a, names in ARMS.items()}
            alternate = {a: fit(past, matrices, names, True) for a, names in ARMS.items()}
            mm = {a: v[0] for a, v in fitted.items()}
            gradient = max(gradient, *(v[1] for v in fitted.values()))
            poison = copy.deepcopy(queue)
            for r in poison:
                if r["date"] >= day:
                    r["goals"] = [9, 8]
            pp = [r for r in poison if r["date"] < day]
            assert all(fit(pp, matrices, names)[0] == mm[a] for a,names in ARMS.items())
            prior = [r for r in records if r["league"] == league and r["date"] < day]
            selected = choose(prior)
            receipts.append({"league": league, "date": day, "models": mm,
                "training_ids": [r["id"] for r in past], "target_ids": [r["id"] for r in targets],
                "maximum_training_date": max((r["date"] for r in past), default=None),
                "selected": selected, "prior_selector_ids": [r["id"] for r in prior]})
            for r in targets:
                q = matrices[r["id"]]
                variants = {"baseline": q} | {a: project(r, q, mm[a]["beta"], names)
                                             for a, names in ARMS.items()}
                arms = {}
                p = [float(q[first.joint.O == i].sum()) for i in range(3)]
                for a, z in variants.items():
                    if a != "baseline":
                        other = project(r, q, alternate[a][0]["beta"], ARMS[a])
                        refit = max(refit, float(np.max(np.abs(z-other))))
                    marginal = max(marginal, max(abs(z[first.joint.O == i].sum()-p[i]) for i in range(3)))
                    mean_error = max(mean_error, abs(float(z@first.joint.T-q@first.joint.T)))
                    arms[a] = first.evaluate(z, r["goals"])
                    if r["id"] in rows:
                        arms[a]["ou"] = first.joint.evaluate(z, rows[r["id"]], p)
                if r["id"] in rows:
                    rec = clean_records[r["id"]]
                    if league == "premier_league":
                        active = rec["arms"]["clean_joint"]
                        active = {k: active[k] for k in
                                  ("totals_hit", "nonpush", "totals_nll", "totals_brier", "net_return")}
                    else:
                        v = rec["active_totals"]
                        active = {"totals_hit": v["hit"], "nonpush": v["nonpush"],
                                  "totals_nll": v["nll"], "totals_brier": v["brier"], "net_return": v["net_return"]}
                    arms["active"] = {"ou": active}
                arms["selected"] = copy.deepcopy(arms[selected])
                records.append({"id": r["id"], "league": league, "date": day, "goals": r["goals"],
                                "selected": selected, "arms": arms})
            print("low-score", league, day, "prior", len(past), "selected", selected, flush=True)
    assert len(records) == len({r["id"] for r in records}) == 257
    assert marginal < 1e-11 and mean_error < 1e-9 and refit < 2e-6 and gradient < 1e-6
    groups = {"all": records} | {l: [r for r in records if r["league"] == l] for l in first.score.ROUTES}
    summary = {l: {a: first.metrics(rr, a) | {"ou": ou_metrics(rr, a)}
                  for a in ("baseline", *ARMS, "selected")} for l,rr in groups.items()}
    paired = {}
    for l, rr in groups.items():
        paired[l] = {}
        for a in (*ARMS, "selected"):
            gains = [r["id"] for r in rr if r["arms"][a]["hits"][0] > r["arms"]["baseline"]["hits"][0]]
            losses = [r["id"] for r in rr if r["arms"][a]["hits"][0] < r["arms"]["baseline"]["hits"][0]]
            paired[l][a] = {"gained": gains, "lost": losses, "net": len(gains)-len(losses),
                "score_gate": first.acceptable(rr, a), "joint_gate": acceptable(rr, a),
                "paired_exact_p": float(binomtest(len(gains), len(gains)+len(losses), .5).pvalue)
                if gains or losses else 1.}
    for path, sha in hashes.items():
        assert first.joint.sha(path) == sha
    save("predictions.json", records)
    save("folds.json", receipts)
    save("summary.json", {"groups": summary, "paired": paired,
                         "current_ou": {l: ou_metrics(rr, "active") for l, rr in groups.items()}})
    save("verification.json", {"status": "PASS", "targets": 257, "market_targets": 250,
        "folds": len(receipts), "maximum_1X2_error": float(marginal), "maximum_mean_error": mean_error,
        "maximum_refit_matrix_error": refit, "maximum_gradient_error": gradient,
        "same_day_future_poison": "PASS", "source_hashes_unchanged": True,
        "activation": False, "production_qualified": False})
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    run()
