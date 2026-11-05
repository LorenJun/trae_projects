"""市场条件主客残差＋固定平局头；同联赛前日OOF及独立复验。"""
import argparse
import copy
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scripts.research import research_market_draw_refinement as draw
from scripts.research import research_market_advantage_fusion as shared
from scripts.train_fotmob_market_score_models import metrics

FAMILIES = ("history", "asian", "combined")
ALPHAS = (.25, .5, 1.)
NAMES = tuple(f"{f}_a{int(a*100)}" for f in FAMILIES for a in ALPHAS)
ABLATIONS = tuple(f"{f}_no_draw" for f in FAMILIES)
POLICY = {
    "schema": "market_conditional_direction_research_v1",
    "draw_head": "previous_original_L2_1_alpha100",
    "conditional_home_head": "market_home_over_home_plus_away_logit_offset",
    "features": {
        "history": ["history_gap_minus_market_logratio", "recent_gap_change", "finishing_gap"],
        "asian": ["negative_home_handicap", "asian_water_logit_minus_market_logratio"],
        "combined": ["history_gap_minus_market_logratio", "recent_gap_change", "finishing_gap",
                     "negative_home_handicap", "asian_water_logit_minus_market_logratio"],
    },
    "ridge": 1., "alphas": list(ALPHAS), "direction_only_ablations": list(ABLATIONS),
    "minimum_total_prior": 30, "minimum_non_draw_prior": 20,
    "direction_training": "non_draw_prior_league_rows_only",
    "draw_probability_preserved_when_direction_changes": True,
    "same_beijing_day_excluded": True, "league_independent": True,
    "selector_baseline": "draw_base",
    "selector_gate": "prior_min40_two_date_halves_min20_NLL_Brier_nonworse_hits_nonnegative_whole_positive",
    "selector_tiebreak": "prior_NLL_then_Brier_then_name",
    "historical_research": True, "untouched_holdout": False, "production_activation": False,
    "current_cohort_hyperparameter_search": False,
}


def vector(r, family):
    f, p = r["direction_features"], r["arms"]["market_power"]
    logratio = math.log(p[0]/p[2])
    water = f[18]
    if not 0 < water < 1:
        raise ValueError("conditional_asian_water_invalid")
    h = [f[0]-logratio, f[3], f[4]]
    a = [-f[17], math.log(water/(1-water))-logratio]
    return h if family == "history" else a if family == "asian" else h+a


def fit(past, family, alternate=False):
    eligible = [r for r in past if r["label"] != 1]
    if len(past) < 30 or len(eligible) < 20:
        return {"trained": False, "non_draw_ids": [r["id"] for r in eligible]}
    raw = np.array([vector(r, family) for r in eligible])
    mean, scale = raw.mean(0), np.maximum(raw.std(0), 1e-6)
    X = np.c_[np.ones(len(raw)), (raw-mean)/scale]
    offset = np.array([math.log(r["arms"]["market_power"][0]/r["arms"]["market_power"][2])
                       for r in eligible])
    y = np.array([r["label"] == 0 for r in eligible], float)
    def objective(beta):
        z = offset+X@beta
        return float(np.mean(np.logaddexp(0, z)-y*z)+.5*(beta@beta)), (
            X.T@(expit(z)-y)/len(y)+beta)
    options = {"gtol": 1e-9, "maxiter": 600}
    if not alternate:
        options["ftol"] = 1e-15
    result = minimize(objective, np.zeros(X.shape[1]), jac=True,
                      method="BFGS" if alternate else "L-BFGS-B", options=options)
    if not np.isfinite(result.fun) or max(abs(objective(result.x)[1])) > 1e-6:
        raise ValueError("conditional_direction_fit_failed:"+result.message)
    return {"trained": True, "family": family, "beta": result.x.tolist(),
            "mean": mean.tolist(), "scale": scale.tolist(),
            "non_draw_ids": [r["id"] for r in eligible]}


def predict(r, model, alpha, base):
    market = r["arms"]["market_power"]
    ratio = market[0]/(market[0]+market[2])
    if model["trained"]:
        x = [1.]+[(v-m)/s for v, m, s in zip(vector(r, model["family"]),
                                             model["mean"], model["scale"])]
        z = math.log(market[0]/market[2])+math.fsum(a*b for a, b in zip(x, model["beta"]))
        ratio = (1-alpha)*ratio+alpha*float(expit(z))
    return [(1-base[1])*ratio, base[1], (1-base[1])*(1-ratio)]


def select(prior, alternate=False):
    metric = shared.independent_metrics if alternate else metrics
    if len(prior) < 40:
        return "draw_base", {"reason": "prior_coldstart", "qualified": []}
    days = sorted({r["date"] for r in prior})
    split = min(days[1:], key=lambda d: abs(sum(r["date"] < d for r in prior)-len(prior)/2))
    halves = [[r for r in prior if r["date"] < split], [r for r in prior if r["date"] >= split]]
    qualified, evidence = [], {}
    for n in NAMES:
        values = []
        for half in halves:
            b, m = metric(half, "draw_base"), metric(half, n)
            values.append({"rows": len(half), "net": m["hits"]-b["hits"],
                           "nll_delta": m["nll"]-b["nll"], "brier_delta": m["brier"]-b["brier"],
                           "passed": len(half) >= 20 and m["hits"] >= b["hits"]
                                and m["nll"] <= b["nll"] and m["brier"] <= b["brier"]})
        evidence[n] = values
        if all(v["passed"] for v in values) and metric(prior, n)["hits"] > metric(prior, "draw_base")["hits"]:
            qualified.append(n)
    chosen = min(qualified, key=lambda n: (metric(prior, n)["nll"], metric(prior, n)["brier"], n)) \
        if qualified else "draw_base"
    return chosen, {"split_date": split, "qualified": qualified, "halves": evidence}


def inputs(work):
    rows, hashes = draw.inputs(work)
    source = work/"market_draw_refinement_final_2026-11-02"
    for name, sha in shared.read(source/"evidence_manifest.json")["files"].items():
        if shared.digest(source/name) != sha:
            raise ValueError("conditional_direction_source_audit_changed:"+name)
    if shared.read(source/"verification.json")["status"] != "PASS":
        raise ValueError("conditional_direction_source_not_verified")
    for p in (Path(__file__), source/"predictions.json", source/"evidence_manifest.json",
              source/"verification.json"):
        hashes[str(p)] = shared.digest(p)
    return rows, hashes


def evaluate(rows, alternate=False, poison=False):
    outputs, folds = [], []
    for league in sorted({r["league"] for r in rows}):
        for day in sorted({r["date"] for r in rows if r["league"] == league}):
            queue = copy.deepcopy(rows) if poison else rows
            if poison:
                for r in queue:
                    if r["date"] >= day:
                        r["label"] = (r["label"]+1) % 3
                        r["goals"], r["xg"] = [99, 0], [99., 0.]
            past = [r for r in queue if r["league"] == league and r["date"] < day]
            prior = [r for r in outputs if r["league"] == league and r["date"] < day]
            draw_model = draw.fit(past, "original", alternate)
            models = {f: fit(past, f, alternate) for f in FAMILIES}
            chosen, gate = select(prior, alternate)
            targets = [r for r in rows if r["league"] == league and r["date"] == day]
            folds.append({"league": league, "date": day, "training_ids": [r["id"] for r in past],
                          "selection_ids": [r["id"] for r in prior], "models": models,
                          "draw_model": draw_model, "selected": chosen, "gate": gate,
                          "target_ids": [r["id"] for r in targets]})
            for target in targets:
                r = next(q for q in queue if q["id"] == target["id"]) if poison else target
                base = draw.predict(r, draw_model, 1.)
                arms = {"market_power": r["arms"]["market_power"], "draw_base": base}
                for family in FAMILIES:
                    for alpha in ALPHAS:
                        arms[f"{family}_a{int(alpha*100)}"] = predict(r, models[family], alpha, base)
                    arms[f"{family}_no_draw"] = predict(r, models[family], 1., arms["market_power"])
                arms["selected"] = arms[chosen]
                outputs.append({k: target[k] for k in ("id", "date", "league", "label")} |
                               {"arms": arms, "selected": chosen})
    return outputs, folds


def statistics(outputs):
    names = ("market_power", "draw_base", *NAMES, *ABLATIONS, "selected")
    result = {"all": {n: metrics(outputs, n) for n in names}, "paired": {}, "leagues": {}}
    for n in names:
        result["paired"][n] = {}
        for base in ("market_power", "draw_base"):
            gained = [r["id"] for r in outputs if shared.top(r["arms"][n]) == r["label"]
                      and shared.top(r["arms"][base]) != r["label"]]
            lost = [r["id"] for r in outputs if shared.top(r["arms"][n]) != r["label"]
                    and shared.top(r["arms"][base]) == r["label"]]
            total = len(gained)+len(lost)
            pv = min(1., 2*sum(math.comb(total, k) for k in range(min(len(gained), len(lost))+1))
                     /2**total) if total else 1.
            result["paired"][n][base] = {"gained": gained, "lost": lost, "net": len(gained)-len(lost),
                                         "mcnemar_exact_two_sided": pv}
    for league in sorted({r["league"] for r in outputs}):
        result["leagues"][league] = {n: metrics([r for r in outputs if r["league"] == league], n)
                                    for n in names}
    return result


def run(work, out):
    if out.exists() or not out.parent.is_dir():
        raise ValueError("conditional_direction_output_must_be_new")
    rows, hashes = inputs(work)
    out.mkdir()
    shared.save(out/"registration.json", {"policy": POLICY, "source_hashes": hashes,
                "created_at": datetime.now(timezone.utc).isoformat()})
    sha = shared.digest(out/"registration.json")
    outputs, folds = evaluate(rows)
    shared.save(out/"predictions.json", outputs)
    shared.save(out/"folds.json", folds)
    result = statistics(outputs) | {"source_hashes": hashes, "registration_sha256": sha}
    shared.save(out/"summary.json", result)
    if hashes != {p: shared.digest(p) for p in hashes}:
        raise ValueError("conditional_direction_source_changed")
    print(json.dumps(result["all"], ensure_ascii=False, indent=2), flush=True)


def verify(work, out):
    rows, hashes = inputs(work)
    reg, summary = shared.read(out/"registration.json"), shared.read(out/"summary.json")
    if reg["policy"] != POLICY or reg["source_hashes"] != hashes or \
            shared.digest(out/"registration.json") != summary["registration_sha256"]:
        raise ValueError("conditional_direction_registration_changed")
    saved, saved_folds = shared.read(out/"predictions.json"), shared.read(out/"folds.json")
    repeated, folds = evaluate(rows, alternate=True)
    error = max(abs(p-q) for a, b in zip(saved, repeated) for name in a["arms"]
                for p, q in zip(a["arms"][name], b["arms"][name]))
    if error > 2e-6 or [r["id"] for r in saved] != [r["id"] for r in repeated]:
        raise ValueError("conditional_direction_independent_refit_conflict")
    for a, b in zip(saved_folds, folds):
        expected = [r["id"] for r in rows if r["league"] == a["league"] and r["date"] < a["date"]]
        non_draw = [r["id"] for r in rows if r["league"] == a["league"] and
                    r["date"] < a["date"] and r["label"] != 1]
        for key in ("training_ids", "selection_ids"):
            if a[key] != expected or b[key] != expected:
                raise ValueError("conditional_direction_date_denominator_conflict")
        if a["selected"] != b["selected"] or a["target_ids"] != b["target_ids"]:
            raise ValueError("conditional_direction_independent_selector_conflict")
        if any(m["non_draw_ids"] != non_draw for m in a["models"].values()):
            raise ValueError("conditional_direction_non_draw_training_conflict")
    poisoned, poisoned_folds = evaluate(rows, poison=True)
    if poisoned != saved or poisoned_folds != saved_folds:
        raise ValueError("conditional_direction_same_day_future_consumed")
    old = {r["id"]: r for r in shared.read(work/"market_draw_refinement_final_2026-11-02/predictions.json")}
    baseline_error = max(abs(p-q) for r in saved for p, q in zip(
        r["arms"]["draw_base"], old[r["id"]]["arms"]["original_a100"]))
    if baseline_error > 1e-12:
        raise ValueError("conditional_direction_draw_baseline_changed")
    for group, table in [(saved, summary["all"])] + [
            ([r for r in saved if r["league"] == l], tab) for l, tab in summary["leagues"].items()]:
        for n, m in table.items():
            for key, value in shared.independent_metrics(group, n).items():
                if abs(m[key]-value) > 1e-12:
                    raise ValueError("conditional_direction_scalar_metrics_conflict")
    for r in saved:
        for name in NAMES:
            if r["arms"][name][1] != r["arms"]["draw_base"][1]:
                raise ValueError("conditional_direction_draw_probability_changed")
    if statistics(saved) != {k: summary[k] for k in ("all", "paired", "leagues")} or \
            hashes != {p: shared.digest(p) for p in hashes}:
        raise ValueError("conditional_direction_evidence_changed")
    audit = {"status": "PASS", "rows": len(rows), "folds": len(folds),
             "direction_models_refitted": sum(m["trained"] for f in folds for m in f["models"].values()),
             "maximum_refit_probability_error": error, "draw_baseline_error": baseline_error,
             "same_day_future_poisoned_folds": len(folds), "source_hashes": hashes,
             "production_activation": False, "untouched_holdout": False}
    shared.save(out/"verification.json", audit)
    print(json.dumps({k: v for k, v in audit.items() if k != "source_hashes"}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    (verify if args.verify else run)(args.work.resolve(), args.output.resolve())
