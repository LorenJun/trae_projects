"""独立历史平局头扩容；历史无盘口不补造，仅与目标真实市场融合。"""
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
from domain import direction_training as history
from domain.direction_market_training import score_features
from scripts.research import research_market_conditional_direction as source
from scripts.research import research_market_advantage_fusion as shared
from scripts.train_fotmob_market_score_models import metrics

NAMES = tuple(f"{base}_r{ridge}_a{alpha}" for base in ("market_power", "draw_base")
              for ridge in (1, 0.3) for alpha in (25, 50))
POLICY = {
    "schema": "market_draw_history_expansion_research_v1",
    "history_source": "verified_FotMob_1901_feature_rows",
    "standalone_head": "Poisson_diagonal_logit_offset_binary_draw",
    "features": ["expected_total", "absolute_gap", "recent_low_score_rate", "p11_over_diagonal"],
    "ridges": [1, .3], "old_season_weight": .25,
    "minimum_prior_history_rows": 120, "blends": [25, 50],
    "bases": ["market_power", "draw_base"],
    "historical_market_imputation": False, "league_independent": True,
    "same_beijing_day_excluded": True, "target_market_required": True,
    "selector": "prior_actual_OOF_two_halves_vs_draw_base_same_as_direction_research",
    "parameter_search": False, "historical_research": True, "untouched_holdout": False,
    "production_activation": False,
}


def design(r):
    f = r["direction_features"]
    score = score_features(f[0], f[1])
    q = score[4]
    return [f[1], f[2], f[6], score[1]/q], math.log(q/(1-q))


def inputs(work, recompute=False):
    rows, hashes = source.inputs(work)
    directory = work/"fotmob_direction_training_2026-11-02"
    original = shared.read(work/"fotmob_market_score_verified_2026-11-02/registration.json")["source_hashes"]
    for name in ("raw_rows.json", "summary.json"):
        p = directory/name
        if shared.digest(p) != original[str(p)]:
            raise ValueError("history_expansion_original_source_changed")
    raw, prepared = shared.read(directory/"raw_rows.json"), shared.read(directory/"training_rows.json")
    cutoff = shared.read(directory/"summary.json")["cutoff_exclusive"]
    if len(raw) != 2199 or len(prepared) != 1901:
        raise ValueError("history_expansion_fixed_source_denominator_changed")
    raw_index = {r["id"]: r for r in raw}
    for r in prepared:
        original_row = raw_index[r["id"]]
        if any(r[k] != v for k, v in original_row.items()):
            raise ValueError("history_expansion_native_fixture_conflict")
        label = 0 if r["goals"][0] > r["goals"][1] else 2 if r["goals"][0] < r["goals"][1] else 1
        if r["label"] != label or r["maximum_dependency_date"] >= r["date"]:
            raise ValueError("history_expansion_label_or_cutoff_conflict")
    if recompute:
        recovered = {}
        for r in raw:
            if r["date"] >= cutoff:
                continue
            f = history.vector(r, raw)
            if f:
                recovered[r["id"]] = f
        if set(recovered) != {r["id"] for r in prepared}:
            raise ValueError("history_expansion_full_feature_denominator_conflict")
        for r in prepared:
            if any(r[k] != v for k, v in recovered[r["id"]].items()):
                raise ValueError("history_expansion_raw_feature_recomputation_conflict")
    for p in (Path(__file__), directory/"raw_rows.json", directory/"summary.json",
              directory/"training_rows.json", ROOT/"domain/direction_training.py"):
        hashes[str(p)] = shared.digest(p)
    return rows, prepared, raw, hashes


def fit(past, ridge, alternate=False):
    if len(past) < 120:
        return {"trained": False}
    values = [design(r) for r in past]
    raw = np.array([v[0] for v in values])
    offset = np.array([v[1] for v in values])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    w /= w.sum()
    mean = w@raw
    scale = np.maximum(np.sqrt(w@((raw-mean)**2)), 1e-6)
    X = np.c_[np.ones(len(raw)), (raw-mean)/scale]
    y = np.array([r["label"] == 1 for r in past], float)
    def objective(beta):
        z = offset+X@beta
        return float(w@(np.logaddexp(0, z)-y*z)+ridge/2*(beta@beta)), (
            X.T@(w*(expit(z)-y))+ridge*beta)
    options = {"gtol": 1e-9, "maxiter": 600}
    if not alternate:
        options["ftol"] = 1e-15
    result = minimize(objective, np.zeros(X.shape[1]), jac=True,
                      method="BFGS" if alternate else "L-BFGS-B", options=options)
    if not np.isfinite(result.fun) or max(abs(objective(result.x)[1])) > 1e-6:
        raise ValueError("history_expansion_optimizer_failed")
    return {"trained": True, "ridge": ridge, "mean": mean.tolist(), "scale": scale.tolist(),
            "beta": result.x.tolist()}


def probability(r, model, alpha, base):
    if not model["trained"]:
        return list(base)
    raw, offset = design(r)
    x = [1.]+[(v-m)/s for v, m, s in zip(raw, model["mean"], model["scale"])]
    q = float(expit(offset+math.fsum(a*b for a, b in zip(x, model["beta"]))))
    pd = (1-alpha)*base[1]+alpha*q
    return [base[0]*(1-pd)/(1-base[1]), pd, base[2]*(1-pd)/(1-base[1])]


def select(prior, alternate=False):
    metric = shared.independent_metrics if alternate else metrics
    if len(prior) < 40:
        return "draw_base"
    days = sorted({r["date"] for r in prior})
    split = min(days[1:], key=lambda d: abs(sum(r["date"] < d for r in prior)-len(prior)/2))
    halves = [[r for r in prior if r["date"] < split], [r for r in prior if r["date"] >= split]]
    qualified = []
    for n in NAMES:
        passed = []
        for half in halves:
            b, m = metric(half, "draw_base"), metric(half, n)
            passed.append(len(half) >= 20 and m["hits"] >= b["hits"] and
                          m["nll"] <= b["nll"] and m["brier"] <= b["brier"])
        if all(passed) and metric(prior, n)["hits"] > metric(prior, "draw_base")["hits"]:
            qualified.append(n)
    return min(qualified, key=lambda n: (metric(prior, n)["nll"], metric(prior, n)["brier"], n)) \
        if qualified else "draw_base"


def evaluate(rows, prepared, alternate=False, poison=False):
    outputs, folds = [], []
    for league in sorted({r["league"] for r in rows}):
        for day in sorted({r["date"] for r in rows if r["league"] == league}):
            queue = copy.deepcopy(prepared) if poison else prepared
            if poison:
                for r in queue:
                    if r["date"] >= day:
                        r["label"] = (r["label"]+1) % 3
                        r["goals"], r["xg"] = [99, 0], [99., 0.]
            past = [r for r in queue if r["league"] == league and r["date"] < day]
            market_past = [r for r in rows if r["league"] == league and r["date"] < day]
            models = {str(ridge): fit(past, ridge, alternate) for ridge in (1, .3)}
            draw_model = source.draw.fit(market_past, "original", alternate)
            prior = [r for r in outputs if r["league"] == league and r["date"] < day]
            chosen = select(prior, alternate)
            targets = [r for r in rows if r["league"] == league and r["date"] == day]
            folds.append({"league": league, "date": day, "history_training_ids": [r["id"] for r in past],
                          "market_training_ids": [r["id"] for r in market_past],
                          "selection_ids": [r["id"] for r in prior], "models": models,
                          "draw_model": draw_model, "selected": chosen,
                          "target_ids": [r["id"] for r in targets]})
            for target in targets:
                r = copy.deepcopy(target) if poison else target
                if poison:
                    r["label"], r["goals"], r["xg"] = 1, [99, 0], [99., 0.]
                arms = {"market_power": r["arms"]["market_power"],
                        "draw_base": source.draw.predict(r, draw_model, 1.)}
                for base in ("market_power", "draw_base"):
                    for ridge in (1, .3):
                        for alpha in (25, 50):
                            arms[f"{base}_r{ridge}_a{alpha}"] = probability(r, models[str(ridge)],
                                                                          alpha/100, arms[base])
                arms["selected"] = arms[chosen]
                outputs.append({k: target[k] for k in ("id", "league", "date", "label")} |
                               {"arms": arms, "selected": chosen})
    return outputs, folds


def statistics(outputs):
    result = {"all": {}, "leagues": {}, "paired": {}}
    for n in ("market_power", "draw_base", *NAMES, "selected"):
        result["all"][n] = metrics(outputs, n)
        gains = [r["id"] for r in outputs if shared.top(r["arms"][n]) == r["label"]
                 and shared.top(r["arms"]["draw_base"]) != r["label"]]
        losses = [r["id"] for r in outputs if shared.top(r["arms"][n]) != r["label"]
                  and shared.top(r["arms"]["draw_base"]) == r["label"]]
        result["paired"][n] = {"gained": gains, "lost": losses, "net": len(gains)-len(losses)}
    for league in sorted({r["league"] for r in outputs}):
        result["leagues"][league] = {n: metrics([r for r in outputs if r["league"] == league], n)
                                    for n in result["all"]}
    return result


def run(work, out):
    if out.exists() or not out.parent.is_dir():
        raise ValueError("history_expansion_output_must_be_new")
    rows, prepared, _, hashes = inputs(work, recompute=True)
    out.mkdir()
    shared.save(out/"registration.json", {"policy": POLICY, "source_hashes": hashes,
                "created_at": datetime.now(timezone.utc).isoformat()})
    outputs, folds = evaluate(rows, prepared)
    shared.save(out/"predictions.json", outputs)
    shared.save(out/"folds.json", folds)
    result = statistics(outputs) | {"source_hashes": hashes,
                                    "registration_sha256": shared.digest(out/"registration.json")}
    shared.save(out/"summary.json", result)
    if hashes != {p: shared.digest(p) for p in hashes}:
        raise ValueError("history_expansion_source_changed")
    print(json.dumps(result["all"], ensure_ascii=False, indent=2), flush=True)


def verify(work, out):
    rows, prepared, raw, hashes = inputs(work, recompute=True)
    reg, s = shared.read(out/"registration.json"), shared.read(out/"summary.json")
    if reg["policy"] != POLICY or reg["source_hashes"] != hashes or \
            shared.digest(out/"registration.json") != s["registration_sha256"]:
        raise ValueError("history_expansion_registration_changed")
    saved, sf = shared.read(out/"predictions.json"), shared.read(out/"folds.json")
    repeat, folds = evaluate(rows, prepared, alternate=True)
    error = max(abs(p-q) for a, b in zip(saved, repeat) for n in a["arms"]
                for p, q in zip(a["arms"][n], b["arms"][n]))
    if error > 2e-6 or [r["id"] for r in saved] != [r["id"] for r in repeat]:
        raise ValueError("history_expansion_independent_refit_conflict")
    edges = 0
    for a, b in zip(sf, folds):
        expected = [r["id"] for r in prepared if r["league"] == a["league"] and r["date"] < a["date"]]
        if a["history_training_ids"] != expected or b["history_training_ids"] != expected:
            raise ValueError("history_expansion_prior_denominator_conflict")
        for key in ("market_training_ids", "selection_ids", "target_ids", "selected"):
            if a[key] != b[key]:
                raise ValueError("history_expansion_selector_conflict")
        edges += len(expected)
    poisoned, pf = evaluate(rows, prepared, poison=True)
    if poisoned != saved or pf != sf:
        raise ValueError("history_expansion_same_day_future_consumed")
    # Verify raw target/same-day/future poisoning cannot change the feature window.
    raw_index = {r["id"]: r for r in raw}
    for target in rows:
        changed = [dict(r, goals=[99, 0], xg=[99., 0.]) if r["date"] >= target["date"] else r for r in raw]
        recomputed = history.vector(raw_index[target["id"]], changed)
        if recomputed["direction_features"] != target["direction_features"][:12]:
            raise ValueError("history_expansion_raw_future_feature_leakage")
    for group, table in [(saved, s["all"])] + [
            ([r for r in saved if r["league"] == league], tab) for league, tab in s["leagues"].items()]:
        for n, m in table.items():
            for k, value in shared.independent_metrics(group, n).items():
                if abs(m[k]-value) > 1e-12:
                    raise ValueError("history_expansion_scalar_metric_conflict")
    old = {r["id"]: r for r in shared.read(work/"market_draw_refinement_final_2026-11-02/predictions.json")}
    if any(r["arms"]["draw_base"] != old[r["id"]]["arms"]["original_a100"] for r in saved):
        raise ValueError("history_expansion_draw_baseline_conflict")
    if statistics(saved) != {k: s[k] for k in ("all", "leagues", "paired")} or \
            hashes != {p: shared.digest(p) for p in hashes}:
        raise ValueError("history_expansion_evidence_changed")
    audit = {"status": "PASS", "rows": len(rows), "raw_rows": len(raw),
             "history_features_recomputed": len(prepared), "folds": len(folds),
             "standalone_models_refitted": sum(m["trained"] for f in folds for m in f["models"].values()),
             "prior_same_league_history_edges": edges, "maximum_refit_probability_error": error,
             "raw_future_mutation_targets": len(rows), "poisoned_same_day_future_folds": len(folds),
             "production_activation": False, "source_hashes": hashes, "untouched_holdout": False}
    shared.save(out/"verification.json", audit)
    print(json.dumps({k: v for k, v in audit.items() if k != "source_hashes"}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    (verify if args.verify else run)(args.work.resolve(), args.output.resolve())
