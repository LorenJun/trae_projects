"""Standalone, predeclared score-shape experiment; never activates live routes."""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import copy
import json
import math
from collections import Counter
from pathlib import Path
import sys

WORK = Path(__file__).resolve().parents[1]
ROOT = WORK / "europe_leagues"
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.stats import binomtest
from scripts.research import research_joint_score_totals as joint
from scripts.research import research_joint_data_ablation as clean
from domain import league_score_runtime as score

ARMS = {"one_goal_margin": [0], "both_score": [1], "joint_shape": [0, 1]}
F = np.c_[(np.abs(joint.H-joint.A).ravel() == 1).astype(float),
          ((joint.H > 0) & (joint.A > 0)).ravel().astype(float)]
# Compact exact sufficient cells: outcome, total goals, two binary features.
CODE = joint.O * 404 + joint.T * 4 + F[:, 0].astype(int) * 2 + F[:, 1].astype(int)
POLICY = {
    "schema": "score_top1_shape_fixed_margins_v1",
    "arms": ARMS, "minimum_train": 20, "ridge": 1.0,
    "coefficient_cap": 0.75, "shrink": "n/(n+40)",
    "training": "same_league_strictly_earlier_Beijing_date_actual_OOF_matrices",
    "baseline": "current_257_score_recipe_with_49_EPL_clean_joint_overlays",
    "constraints": "exact_1X2_and_entire_total_goal_distribution",
    "selection": "prior_30_rows_full_and_two_date_halves_Top1_strict_gain_Top2_Top3_NLL_Brier_nonworse",
    "activation": False, "untouched_holdout": False,
    "qualification": "historical_postmatch_research_not_live_acceptance",
}


def read(name):
    return json.loads((WORK / name).read_text())


def save(name, obj):
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+"\n")


def compact(q):
    return np.bincount(CODE, weights=q, minlength=1212).reshape(3, 101, 4)


def balance(c, p, totals, beta, names, tol=2e-11):
    shape = np.array([[0, 0], [0, 1], [1, 0], [1, 1]], float)
    z = c * np.exp(shape[:, names] @ beta)[None, None, None, :]
    for step in range(500):
        z *= np.divide(p, z.sum((2, 3)), out=np.ones_like(p),
                       where=z.sum((2, 3)) > 0)[:, :, None, None]
        current = z.sum((1, 3))
        z *= np.divide(totals, current, out=np.ones_like(current),
                       where=current > 0)[:, None, :, None]
        if np.max(np.abs(z.sum((2, 3))-p)) < tol:
            return z
    raise ValueError("shape_projection_not_converged")


def project(q, beta, names):
    c = compact(q)[None, ...]
    p = c.sum((2, 3))
    totals = c.sum((1, 3))
    z = balance(c, p, totals, beta, names, tol=2e-13)[0].ravel()
    original = c[0].ravel()
    ratio = np.divide(z, original, out=np.ones_like(z), where=original > 0)
    return q * ratio[CODE]


def fit(past, matrices, names, alternate=False):
    ids = [r["id"] for r in past]
    if len(past) < POLICY["minimum_train"]:
        return {"beta": [0.]*len(names), "training_ids": ids, "trained": False}
    c = np.array([compact(matrices[r["id"]]) for r in past])
    p, totals = c.sum((2, 3)), c.sum((1, 3))
    actual = np.array([r["goals"][0]*51+r["goals"][1] for r in past])
    codes = CODE[actual]
    index = np.arange(len(past))
    def objective(beta):
        z = balance(c, p, totals, beta, names)
        prob = z.reshape(len(past), -1)[index, codes]
        return float(-np.log(prob).mean()+.5*np.dot(beta, beta))
    method = "BFGS" if alternate else "L-BFGS-B"
    options = {"gtol": 3e-6, "maxiter": 100}
    if not alternate:
        options["ftol"] = 1e-12
    fitted = minimize(objective, np.zeros(len(names)), method=method, options=options)
    if not fitted.success and np.max(np.abs(fitted.jac)) > 3e-5:
        raise ValueError("shape_head_not_converged:"+str(fitted.message))
    beta = np.clip(fitted.x, -.75, .75)*len(past)/(len(past)+40)
    return {"beta": beta.tolist(), "training_ids": ids, "trained": True}


def evaluate(q, goals):
    order = sorted(range(len(q)), key=lambda k: (-q[k], f"{k//51}-{k%51}"))[:3]
    actual = goals[0]*51+goals[1]
    return {"scores": [[f"{k//51}-{k%51}", float(q[k])] for k in order],
            "hits": [int(actual in order[:k]) for k in (1, 2, 3)],
            "nll": -math.log(max(float(q[actual]), 1e-300)),
            "brier": float(q@q-2*q[actual]+1)}


def metrics(records, arm):
    vals = [r["arms"][arm] for r in records]
    n = len(vals)
    return {"n": n, "hits": [sum(v["hits"][k] for v in vals) for k in range(3)],
            "rates": [sum(v["hits"][k] for v in vals)/n for k in range(3)] if n else [],
            **{k: sum(v[k] for v in vals)/n if n else None for k in ("nll", "brier")}}


def acceptable(records, arm):
    b, c = metrics(records, "baseline"), metrics(records, arm)
    return (c["hits"][0] > b["hits"][0]
            and all(x >= y for x, y in zip(c["hits"], b["hits"]))
            and c["nll"] <= b["nll"]+1e-12 and c["brier"] <= b["brier"]+1e-12)


def choose(prior):
    if len(prior) < 30:
        return "baseline"
    dates = sorted({r["date"] for r in prior})
    if len(dates) < 2:
        return "baseline"
    middle = min(dates[1:], key=lambda d: abs(sum(r["date"] < d for r in prior)-len(prior)/2))
    halves = [[r for r in prior if r["date"] < middle], [r for r in prior if r["date"] >= middle]]
    arms = [a for a in ARMS if all(acceptable(rr, a) for rr in [prior, *halves])]
    return min(arms, key=lambda a: (metrics(prior, a)["nll"], a)) if arms else "baseline"


def run():
    files = ["score_optimized_league_candidate_2026-11-03.json",
             "fotmob_market_score_verified_2026-11-02/training_rows.json",
             "fotmob_direction_training_2026-11-02/training_rows.json",
             "league_data_routes_verified_2026-11-02/predictions.json",
             "joint_clean_shot_ablation_2026-11-03/predictions.json",
             "joint_clean_shot_ablation_2026-11-03/input_rows.json",
             "joint_clean_shot_ablation_2026-11-03/folds.json"]
    frozen = [ROOT/"domain/league_score_runtime.py",
              ROOT/"domain/league_market_runtime.py", ROOT/"domain/league_totals_runtime.py",
              ROOT/"domain/league_clean_shot_runtime.py", Path(joint.__file__), Path(clean.__file__)]
    hashes = {str(p): joint.sha(p) for p in [*(WORK/f for f in files), *frozen, Path(__file__)]}
    save("policy.json", POLICY | {"sources": hashes})
    selected = {r["id"]: r for r in read(files[0])["matches"]}
    markets, history = read(files[1]), read(files[2])
    directions = {r["id"]: r for r in read(files[3])}
    overlays = {r["id"]: r["arms"]["clean_joint"] for r in read(files[4])
                if r["league"] == "premier_league"}
    clean_rows = {r["id"]: r for r in read(files[5])}
    clean_folds = {(r["league"], r["date"]): r for r in read(files[6])}
    matrices, models = {}, {}
    max_baseline_error = 0.
    for row in markets:
        key = row["league"], row["date"]
        if key not in models:
            models[key] = score.fit(*key, history, markets)
        p = directions[row["id"]]["arms"]["recommended"]
        q = joint.base_matrix(models[key], row["direction_features"], p)
        if row["id"] in overlays:
            p, mean = clean.predict(clean_rows[row["id"]], clean_folds[key]["models"]["clean_joint"])
            q = joint.project(q, p, mean)
        matrices[row["id"]] = q
        value = evaluate(q, row["goals"])
        ref = overlays.get(row["id"], selected[row["id"]]["result"])
        hits = ref.get("score_hits", ref.get("hits"))
        nll = ref.get("score_nll", ref.get("nll"))
        max_baseline_error = max(max_baseline_error, abs(value["nll"]-nll))
        if value["hits"] != hits or [x[0] for x in value["scores"]] != [x[0] for x in ref["scores"]]:
            raise ValueError("current_baseline_reproduction_conflict:"+row["id"])
    print("baseline reproduced", len(matrices), "NLL error", max_baseline_error, flush=True)
    records, folds = [], []
    refit_error = 0.
    marginal_error = total_error = 0.
    for league in sorted(score.ROUTES):
        queue = [r for r in markets if r["league"] == league]
        for day in sorted({r["date"] for r in queue}):
            past = [r for r in queue if r["date"] < day]
            targets = [r for r in queue if r["date"] == day]
            mm = {a: fit(past, matrices, names) for a, names in ARMS.items()}
            independent = {a: fit(past, matrices, names, True) for a, names in ARMS.items()}
            poison = copy.deepcopy(queue)
            for r in poison:
                if r["date"] >= day:
                    r["goals"] = [9, 9]
            if any(fit([r for r in poison if r["date"] < day], matrices, names) != mm[a]
                   for a, names in ARMS.items()):
                raise ValueError("same_day_future_label_leak")
            prior = [r for r in records if r["league"] == league and r["date"] < day]
            chosen = choose(prior)
            folds.append({"league": league, "date": day,
                          "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max((r["date"] for r in past), default=None),
                          "target_ids": [r["id"] for r in targets], "models": mm,
                          "prior_selector_ids": [r["id"] for r in prior], "selected": chosen})
            for row in targets:
                q = matrices[row["id"]]
                arms = {"baseline": evaluate(q, row["goals"])}
                for arm, names in ARMS.items():
                    z = project(q, np.array(mm[arm]["beta"]), names)
                    alt = project(q, np.array(independent[arm]["beta"]), names)
                    refit_error = max(refit_error, float(np.max(np.abs(z-alt))))
                    marginal_error = max(marginal_error,
                        max(abs(z[joint.O == k].sum()-q[joint.O == k].sum()) for k in range(3)))
                    total_error = max(total_error, float(np.max(np.abs(
                        np.bincount(joint.T, weights=z)-np.bincount(joint.T, weights=q)))))
                    arms[arm] = evaluate(z, row["goals"])
                arms["selected"] = copy.deepcopy(arms[chosen])
                records.append({"id": row["id"], "league": league, "date": day,
                                "goals": row["goals"], "selected": chosen, "arms": arms})
            print(league, day, "targets", len(targets), "train", len(past), "selected", chosen, flush=True)
    assert len(records) == len({r["id"] for r in records}) == 257
    assert max_baseline_error < 1e-10 and refit_error < 2e-6
    assert marginal_error < 1e-11 and total_error < 1e-11
    groups = {"all": records} | {l: [r for r in records if r["league"] == l] for l in score.ROUTES}
    summary = {l: {a: metrics(rr, a) for a in ("baseline", *ARMS, "selected")}
               for l, rr in groups.items()}
    paired = {}
    for league, rr in groups.items():
        paired[league] = {}
        for arm in (*ARMS, "selected"):
            gained = [r["id"] for r in rr if r["arms"][arm]["hits"][0] > r["arms"]["baseline"]["hits"][0]]
            lost = [r["id"] for r in rr if r["arms"][arm]["hits"][0] < r["arms"]["baseline"]["hits"][0]]
            paired[league][arm] = {"gained": gained, "lost": lost,
                "net": len(gained)-len(lost),
                "paired_exact_p": float(binomtest(len(gained), len(gained)+len(lost), .5).pvalue)
                if gained or lost else 1.,
                "passes_aggregate_gate": acceptable(rr, arm)}
    diagnosis = {l: {"actual": dict(Counter(f'{r["goals"][0]}-{r["goals"][1]}' for r in rr)),
                    "top1_predictions": dict(Counter(r["arms"]["baseline"]["scores"][0][0] for r in rr)),
                    "top1_missed": dict(Counter(f'{r["goals"][0]}-{r["goals"][1]}'
                        for r in rr if not r["arms"]["baseline"]["hits"][0]))}
                 for l, rr in groups.items()}
    for path, expected in hashes.items():
        if joint.sha(path) != expected:
            raise ValueError("source_changed:"+path)
    save("predictions.json", records)
    save("folds.json", folds)
    save("summary.json", {"groups": summary, "paired": paired, "diagnosis": diagnosis})
    save("verification.json", {"status": "PASS", "targets": 257, "EPL_overlay_targets": len(overlays),
        "folds": len(folds), "max_baseline_nll_error": max_baseline_error,
        "max_independent_fit_matrix_error": refit_error, "max_1X2_error": float(marginal_error),
        "max_total_distribution_error": total_error,
        "same_day_future_label_poison": "PASS", "source_hashes_unchanged": True,
        "activation": False, "production_qualified": False})
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    run()
