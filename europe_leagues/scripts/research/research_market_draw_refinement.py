"""固定平局修正强度与低维信息消融；嵌套前序选择，不授予生产资格。"""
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
from scripts.research import research_market_advantage_fusion as previous
from scripts.train_fotmob_market_score_models import metrics

# Fixed before this experiment's evaluation; no current-cohort winner deployment.
SPECS = {
    "original": ["original", 1.],
    "weaker_shrink": ["original", .3],
    "market_only": ["market", 1.],
    "score_split": ["score", 1.],
    "balance_interaction": ["interaction", 1.],
}
STRENGTHS = (.25, .5, 1.)
NAMES = tuple(f"{name}_a{int(a*100)}" for name in SPECS for a in STRENGTHS)
POLICY = {
    "schema": "market_draw_refinement_research_v1",
    "specs": SPECS, "strengths": list(STRENGTHS),
    "minimum_training_rows": 30, "same_beijing_day_excluded": True,
    "league_independent": True, "old_season_market_substitution": False,
    "nested_selection": "earlier_actual_OOF_only_min40_both_complete_date_halves_min20",
    "quality_gate": "both_halves_NLL_Brier_nonworse_net_hits_nonnegative_then_whole_net_positive",
    "selector_objective": "prior_NLL_then_Brier_then_name",
    "market_conditional_home_away_ratio_preserved": True,
    "historical_research": True, "untouched_holdout": False,
    "production_activation": False,
    "feature_families": {
        "original": ["score_vs_market_logit", "totals_centered", "balance", "low_score_rate"],
        "market": ["totals_centered", "balance", "totals_times_balance"],
        "score": ["p00", "p11", "p22", "p33plus", "totals_centered", "balance"],
        "interaction": ["score_vs_market_logit", "totals_centered", "balance",
                        "low_score_rate", "totals_times_balance", "history_total_times_gap"],
    },
}


def vector(row, family):
    base = previous.draw_vector(row)
    f = row["direction_features"]
    totals, balance = base[1:3]
    if family == "original":
        return base
    if family == "market":
        return [totals, balance, totals*balance]
    if family == "score":
        return f[21:25]+[totals, balance]
    return base+[totals*balance, f[26]]


def fit(past, spec, alternative=False):
    if len(past) < 30:
        return {"trained": False}
    family, ridge = SPECS[spec]
    raw = np.array([vector(r, family) for r in past])
    mean, scale = raw.mean(0), np.maximum(raw.std(0), 1e-6)
    X = np.c_[np.ones(len(past)), (raw-mean)/scale]
    market = np.array([r["arms"]["market_power"][1] for r in past])
    offset, y = np.log(market/(1-market)), np.array([r["label"] == 1 for r in past], float)
    def objective(beta):
        z = offset+X@beta
        return float(np.mean(np.logaddexp(0, z)-y*z)+ridge/2*(beta@beta)), (
            X.T@(expit(z)-y)/len(y)+ridge*beta)
    options = {"gtol": 1e-9, "maxiter": 600}
    if not alternative:
        options["ftol"] = 1e-15
    result = minimize(objective, np.zeros(X.shape[1]), jac=True,
                      method="BFGS" if alternative else "L-BFGS-B", options=options)
    if not np.isfinite(result.fun) or max(abs(objective(result.x)[1])) > 1e-6:
        raise ValueError("draw_refinement_optimizer_failed:"+result.message)
    return {"trained": True, "family": family, "ridge": ridge, "beta": result.x.tolist(),
            "mean": mean.tolist(), "scale": scale.tolist()}


def predict(row, model, alpha):
    p = row["arms"]["market_power"]
    if not model["trained"]:
        return list(p)
    values = [1.]+[(v-m)/s for v, m, s in zip(vector(row, model["family"]),
                                           model["mean"], model["scale"])]
    z = math.log(p[1]/(1-p[1]))+math.fsum(x*b for x, b in zip(values, model["beta"]))
    learned = float(expit(z))
    pd = (1-alpha)*p[1]+alpha*learned
    return [p[0]*(1-pd)/(1-p[1]), pd, p[2]*(1-pd)/(1-p[1])]


def select(prior, scalar=False):
    metric = previous.independent_metrics if scalar else metrics
    if len(prior) < 40:
        return "market_power", {"reason": "selection_coldstart", "qualified": []}
    days = sorted({r["date"] for r in prior})
    split = min(days[1:], key=lambda d: abs(sum(r["date"] < d for r in prior)-len(prior)/2))
    groups = [[r for r in prior if r["date"] < split],
              [r for r in prior if r["date"] >= split]]
    qualified, diagnostics = [], {}
    for name in NAMES:
        evidence = []
        for group in groups:
            b, m = metric(group, "market_power"), metric(group, name)
            evidence.append({"rows": len(group), "net_hits": m["hits"]-b["hits"],
                             "nll_difference": m["nll"]-b["nll"],
                             "brier_difference": m["brier"]-b["brier"],
                             "passed": len(group) >= 20 and m["hits"] >= b["hits"]
                                and m["nll"] <= b["nll"] and m["brier"] <= b["brier"]})
        whole, baseline = metric(prior, name), metric(prior, "market_power")
        # This replaces the previous impossible-in-small-samples "positive in both halves".
        # It is a new explicitly registered exploratory gate, not a production relaxation.
        if all(e["passed"] for e in evidence) and whole["hits"] > baseline["hits"]:
            qualified.append(name)
        diagnostics[name] = evidence
    chosen = min(qualified, key=lambda n: (metric(prior, n)["nll"],
                                           metric(prior, n)["brier"], n)) if qualified else "market_power"
    return chosen, {"reason": "prior_quality_passed" if qualified else "prior_quality_failed",
                    "split_date": split, "qualified": qualified, "candidates": diagnostics}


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
            models = {name: fit(past, name, alternate) for name in SPECS}
            chosen, gate = select(prior, scalar=alternate)
            targets = [r for r in rows if r["league"] == league and r["date"] == day]
            folds.append({"league": league, "date": day, "training_ids": [r["id"] for r in past],
                          "selection_ids": [r["id"] for r in prior],
                          "target_ids": [r["id"] for r in targets],
                          "models": models, "selected": chosen, "gate": gate})
            for target in targets:
                r = next(q for q in queue if q["id"] == target["id"]) if poison else target
                arms = {"market_power": target["arms"]["market_power"]}
                for name in SPECS:
                    for alpha in STRENGTHS:
                        arms[f"{name}_a{int(alpha*100)}"] = predict(r, models[name], alpha)
                arms["selected"] = arms[chosen]
                outputs.append({k: target[k] for k in ("id", "date", "league", "label")} |
                               {"arms": arms, "selected": chosen})
    return outputs, folds


def inputs(work):
    rows, hashes = previous.prepare(work)
    source = work/"market_advantage_fusion_final_2026-11-02"
    manifest = previous.read(source/"evidence_manifest.json")
    for name, sha in manifest["files"].items():
        if previous.digest(source/name) != sha:
            raise ValueError("previous_fusion_evidence_hash_conflict:"+name)
    if previous.read(source/"verification.json")["status"] != "PASS":
        raise ValueError("previous_fusion_not_verified")
    for p in (Path(__file__), source/"evidence_manifest.json", source/"predictions.json",
              source/"verification.json"):
        hashes[str(p)] = previous.digest(p)
    return rows, hashes


def statistics(outputs):
    result = {"all": {n: metrics(outputs, n) for n in ("market_power", *NAMES, "selected")},
              "paired_market": {}, "paired_original": {}, "leagues": {}}
    for n in result["all"]:
        for comparator, key in (("market_power", "paired_market"), ("original_a25", "paired_original")):
            gained = [r["id"] for r in outputs if previous.top(r["arms"][n]) == r["label"]
                      and previous.top(r["arms"][comparator]) != r["label"]]
            lost = [r["id"] for r in outputs if previous.top(r["arms"][n]) != r["label"]
                    and previous.top(r["arms"][comparator]) == r["label"]]
            total = len(gained)+len(lost)
            pv = min(1., 2*sum(math.comb(total, k) for k in range(min(len(gained), len(lost))+1))
                     /2**total) if total else 1.
            result[key][n] = {"gained": gained, "lost": lost, "net": len(gained)-len(lost),
                              "mcnemar_exact_two_sided": pv}
    for league in sorted({r["league"] for r in outputs}):
        result["leagues"][league] = {n: metrics([r for r in outputs if r["league"] == league], n)
                                    for n in result["all"]}
    return result


def run(work, out):
    if out.exists() or not out.parent.is_dir():
        raise ValueError("draw_refinement_output_must_be_new")
    rows, hashes = inputs(work)
    out.mkdir()
    previous.save(out/"registration.json", {"policy": POLICY, "source_hashes": hashes,
                  "created_at": datetime.now(timezone.utc).isoformat()})
    sha = previous.digest(out/"registration.json")
    outputs, folds = evaluate(rows)
    result = statistics(outputs) | {"registration_sha256": sha, "source_hashes": hashes}
    previous.save(out/"predictions.json", outputs)
    previous.save(out/"folds.json", folds)
    previous.save(out/"summary.json", result)
    if hashes != {p: previous.digest(p) for p in hashes}:
        raise ValueError("draw_refinement_inputs_changed")
    print(json.dumps(result["all"], ensure_ascii=False, indent=2), flush=True)


def verify(work, out):
    rows, hashes = inputs(work)
    registration = previous.read(out/"registration.json")
    if registration["policy"] != POLICY or registration["source_hashes"] != hashes:
        raise ValueError("draw_refinement_registration_changed")
    summary = previous.read(out/"summary.json")
    if previous.digest(out/"registration.json") != summary["registration_sha256"]:
        raise ValueError("draw_refinement_registration_hash_changed")
    saved, saved_folds = previous.read(out/"predictions.json"), previous.read(out/"folds.json")
    repeated, folds = evaluate(rows, alternate=True)
    maximum = max(abs(x-y) for a, b in zip(saved, repeated)
                  for n in a["arms"] for x, y in zip(a["arms"][n], b["arms"][n]))
    if maximum > 2e-6:
        raise ValueError("draw_refinement_independent_optimizer_conflict")
    edges = 0
    for a, b in zip(saved_folds, folds):
        expected = [r["id"] for r in rows if r["league"] == a["league"] and r["date"] < a["date"]]
        for key in ("training_ids", "selection_ids"):
            if a[key] != expected or b[key] != expected:
                raise ValueError("draw_refinement_full_denominator_conflict")
        for key in ("target_ids", "selected"):
            if a[key] != b[key]:
                raise ValueError("draw_refinement_independent_selector_conflict")
        edges += len(expected)
    poisoned, poisoned_folds = evaluate(rows, poison=True)
    if poisoned != saved or poisoned_folds != saved_folds:
        raise ValueError("draw_refinement_target_same_day_future_leakage")
    old = {r["id"]: r for r in previous.read(work/"market_advantage_fusion_final_2026-11-02/predictions.json")}
    original_error = max(abs(x-y) for r in saved for x, y in zip(
        r["arms"]["original_a25"], old[r["id"]]["arms"]["draw_head"]))
    # Same convex objective, but mean(loss) vs mean(logaddexp)-mean(y*z)
    # differs at roundoff and can stop the optimizer at slightly different points.
    if original_error > 1e-8 or any(previous.top(r["arms"]["original_a25"]) !=
            previous.top(old[r["id"]]["arms"]["draw_head"]) for r in saved):
        raise ValueError("draw_refinement_original_baseline_conflict")
    for group, table in [(saved, summary["all"])] + [
        ([r for r in saved if r["league"] == l], tab) for l, tab in summary["leagues"].items()]:
        for name, m in table.items():
            for k, v in previous.independent_metrics(group, name).items():
                if abs(v-m[k]) > 1e-12:
                    raise ValueError("draw_refinement_scalar_metric_conflict")
    if statistics(saved) != {k: summary[k] for k in
                             ("all", "paired_market", "paired_original", "leagues")}:
        raise ValueError("draw_refinement_paired_result_conflict")
    if hashes != {p: previous.digest(p) for p in hashes}:
        raise ValueError("draw_refinement_audit_source_changed")
    audit = {"status": "PASS", "rows": len(rows), "folds": len(folds),
             "models_refitted": sum(m["trained"] for f in folds for m in f["models"].values()),
             "prior_same_league_edges": edges, "maximum_optimizer_probability_error": maximum,
             "original_baseline_maximum_error": original_error,
             "poisoned_same_day_future_folds": len(folds), "source_hashes": hashes,
             "production_activation": False, "untouched_holdout": False}
    previous.save(out/"verification.json", audit)
    print(json.dumps({k: v for k, v in audit.items() if k != "source_hashes"}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    (verify if args.verify else run)(args.work.resolve(), args.output.resolve())
