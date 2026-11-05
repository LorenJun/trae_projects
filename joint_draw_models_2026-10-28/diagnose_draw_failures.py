"""Reproduce draw failure attribution from frozen CLI evidence; no live writes."""
import csv
import gzip
import hashlib
import json
import math
import random
from collections import Counter
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent / "europe_leagues"))
from domain.adjustment_ledger import AdjustmentLedger
from domain.draw_classifier import outcome_probabilities
from domain.draw_joint_model import projected, qualification

NAMES = ("home_win", "draw", "away_win")


def vector(p):
    return [p[k] for k in NAMES] if isinstance(p, dict) else p


def top(p):
    return max(range(3), key=vector(p).__getitem__)


def auc(rows, key):
    a = [r[key] for r in rows if r["y"] == 1]
    b = [r[key] for r in rows if r["y"] != 1]
    return (sum((x > y) + .5 * (x == y) for x in a for y in b) /
            (len(a) * len(b))) if a and b else None


def auc_interval(rows, arm):
    """Seeded date-block bootstrap, preserving within-day dependence."""
    days = sorted({r["date"] for r in rows})
    batches = {day: [r for r in rows if r["date"] == day] for day in days}
    rng = random.Random(20261028)
    values = []
    for _ in range(1000):
        sample = [r for day in rng.choices(days, k=len(days)) for r in batches[day]]
        value = auc([{**r, "score": r[arm][1]} for r in sample], "score")
        if value is not None:
            values.append(value)
    values.sort()
    return [values[int(.025*len(values))], values[min(len(values)-1, int(.975*len(values)))]]


def scores(rows, key):
    hits = picks = draws = tp = 0
    nll = brier = 0.
    for r in rows:
        p, y = vector(r[key]), r["y"]
        hit = top(p) == y
        hits += hit
        picks += top(p) == 1
        draws += y == 1
        tp += hit and y == 1
        nll -= math.log(max(1e-15, p[y]))
        brier += sum((v - (j == y)) ** 2 for j, v in enumerate(p))
    return dict(n=len(rows), hits=hits, draw_picks=picks, actual_draws=draws,
                draw_hits=tp, false_draws=picks-tp,
                nll=nll/len(rows) if rows else None,
                brier=brier/len(rows) if rows else None)


def state_before_draw(context, diag):
    """Restore actual upstream state, including spent budget and prior flip/source."""
    source = context["adjustment_ledger"]
    exact_baseline = context["execution_provenance"]["stages"]["market_fused"]
    ledger = AdjustmentLedger(exact_baseline,
                              migration_budget=source["migration_budget"])
    ledger.current = dict(zip(NAMES, diag["baseline"]))
    ledger.migration_used = ledger._migration(ledger.baseline, ledger.current)
    ledger.decision_top = ledger._top(ledger.current)
    for entry in source["entries"]:
        if entry["stage"] in ("draw_market_model", "actuarial_draw_calibration"):
            break
        if entry["accepted"]:
            ledger._applied_sources.add(entry["source_group"])
            if entry["top_before"] != entry["top_after"] and not ledger._flip_target:
                ledger._flip_target = entry["top_after"]
    return ledger


def draw_cost(p):
    # Minimum mass transfer to bring draw level with every rival.
    anchor = target = p[1]
    active = []
    for rival in sorted((p[0], p[2]), reverse=True):
        if rival <= target:
            break
        active.append(rival)
        target = (anchor + sum(active))/(len(active)+1)
    return target-anchor


records = []
source_files = []
for file in sorted((BASE/"full_chain_joint").glob("*.json.gz")):
    source_files.append(file)
    data = json.load(gzip.open(file, "rt"))
    assert not data["failures"]
    for match in data["matches"]:
        fact, arm = match["record"], match["arms"]["after"]
        if not fact["after_gate"]["passed"]:
            continue
        hg, ag = map(int, fact["actual"].split("-"))
        y = 0 if hg > ag else 1 if hg == ag else 2
        ctx, core = arm["context_audit"], arm["core"]
        diag = ctx["draw_market_model"]
        final, baseline = vector(core["final_probabilities"]), diag["baseline"]
        row = dict(id=fact["match_id"], league=fact["league"], date=fact["date"],
                   home=fact["home"], away=fact["away"], actual=fact["actual"], y=y,
                   final=final, baseline=baseline,
                   market=diag["market"], reason=diag.get("joint_reason", diag["reason"]),
                   available=diag.get("available", False),
                   applied=diag.get("applied", False),
                   joint_applied=diag.get("joint_applied", False),
                   selected_model=diag.get("selected_model"),
                   model_only=vector(core["fusion_result"]["model_only"]),
                   components={name: vector(values) for name,values in
                               core["fusion_result"]["all_models"].items()
                               if all(k in values for k in NAMES)},
                   raw=baseline, budget=baseline, no_pattern_budget=baseline,
                   training_n=diag.get("training_n"), training_draws=None,
                   q=None, pattern_eligible=diag.get("adjustment_eligible", False),
                   goal_available=None, xg_available=None, gate_passed=False,
                   draw_cost=draw_cost(baseline), ledger_reason=None,
                   ledger_budget_projection=None, q_top_threshold=None,
                   ledger_original_baseline=None, prior_flip=None,
                   migration_budget=ctx["adjustment_ledger"]["migration_budget"],
                   legacy_replay_verified=None,
                   baseline_draw_rank=sorted(range(3), key=baseline.__getitem__,
                                             reverse=True).index(1)+1,
                   features=diag.get("features", {}))
        row["layer"] = "final_draw_hit" if y == 1 and top(final) == 1 else "unclassified"
        if not row["available"]:
            if row["layer"] == "unclassified":
                row["layer"] = "insufficient_training"
        else:
            hist = diag["history_audit"]["availability"]
            row.update(q=diag["draw_probability"], raw=vector(diag["joint_probabilities"]),
                       training_draws=diag["artifact"]["training_draws"],
                       goal_available=hist["goal"], xg_available=hist["xg"],
                       gate_passed=diag["joint_qualification"]["passed"])
            decisive_share = max(baseline[0], baseline[2])/(baseline[0]+baseline[2])
            row["q_top_threshold"] = decisive_share/(1+decisive_share)
            # West diag eligibility may refer to selected legacy; patterns are shared.
            state = state_before_draw(ctx, diag)
            row["ledger_original_baseline"] = vector(state.baseline)
            row["prior_flip"] = state._flip_target
            # Independently restore the actual selected model application.
            if diag.get("adjustment_ledger"):
                selected = dict(zip(NAMES, outcome_probabilities(
                    diag.get("selected_draw_probability", diag["draw_probability"]), baseline)))
                legacy_state = state_before_draw(ctx, diag)
                actual = diag["adjustment_ledger"]
                reproduced, check = legacy_state.apply(
                    stage="draw_market_model", candidate=selected,
                    source_group="draw_market_model", independent=False,
                    allow_flip=diag["allow_flip"], allowed_flip_target="draw")
                assert check["accepted"] == actual["accepted"]
                assert check["reason"] == actual["reason"]
                assert max(abs(reproduced[k]-actual["after"][k]) for k in NAMES) <= 1e-6
                row["legacy_replay_verified"] = True
            result, entry = state.apply(
                stage="draw_market_model", candidate=dict(zip(NAMES, row["raw"])),
                source_group="draw_market_model", independent=False,
                allow_flip=top(row["raw"]) == 1, allowed_flip_target="draw")
            row["no_pattern_budget"] = vector(result)
            row["ledger_reason"] = entry["reason"]
            row["ledger_budget_projection"] = vector(result)
            if row["pattern_eligible"]:
                row["budget"] = vector(result)
            if row["layer"] == "unclassified":
                if not all(hist.values()):
                    row["layer"] = "recent_history_missing"
                elif top(row["raw"]) != 1:
                    row["layer"] = "classifier_not_draw"
                elif not row["pattern_eligible"]:
                    row["layer"] = "pattern_ineligible"
                elif top(row["budget"]) != 1:
                    row["layer"] = "ledger_prevents_draw"
                elif not row["gate_passed"]:
                    row["layer"] = "qualification_blocks_possible_draw"
                else:
                    row["layer"] = "other_downstream"
        records.append(row)

assert len(records) == 390 and sum(r["y"] == 1 for r in records) == 94
leagues = sorted({r["league"] for r in records})
summary = {"n": len(records), "by_league": {}, "draw_layers": dict(Counter(
    r["layer"] for r in records if r["y"] == 1))}
for league in leagues:
    cohort = [r for r in records if r["league"] == league]
    eligible = [r for r in cohort if r["available"] and r["goal_available"]
                and r["xg_available"]]
    missing = Counter(r["reason"] for r in cohort)
    summary["by_league"][league] = {
        "final": scores(cohort, "final"),
        "draw_layers": dict(Counter(r["layer"] for r in cohort if r["y"] == 1)),
        "baseline_draw_ranks": dict(Counter(r["baseline_draw_rank"] for r in cohort if r["y"] == 1)),
        "reasons": dict(missing),
        "complete_current_cli": {k: scores(eligible, k) for k in
                                 ("baseline", "market", "raw", "budget", "no_pattern_budget")},
        "ranking_auc": {k: auc([{**r, "score": r[k][1]} for r in eligible], "score")
                        for k in ("baseline", "market", "raw")},
        "ranking_auc_interval": {k: auc_interval(eligible, k) for k in ("market", "raw")},
        "draw_calibration": {
            "actual_rate": sum(r["y"]==1 for r in eligible)/len(eligible),
            "mean_q": sum(r["q"] for r in eligible)/len(eligible),
            "mean_q_actual_draw": sum(r["q"] for r in eligible if r["y"]==1)/
                sum(r["y"]==1 for r in eligible),
            "mean_q_non_draw": sum(r["q"] for r in eligible if r["y"]!=1)/
                sum(r["y"]!=1 for r in eligible),
        },
        "training_n_range": [min(r["training_n"] for r in eligible),
                             max(r["training_n"] for r in eligible)] if eligible else None,
        "training_draw_range": [min(r["training_draws"] for r in eligible),
                                max(r["training_draws"] for r in eligible)] if eligible else None,
        "raw_vs_baseline": {
            "rescued": sum(top(r["baseline"]) != r["y"] and top(r["raw"]) == r["y"] for r in eligible),
            "damaged": sum(top(r["baseline"]) == r["y"] and top(r["raw"]) != r["y"] for r in eligible)},
        "budget_vs_baseline": {
            "rescued": sum(top(r["baseline"]) != r["y"] and top(r["budget"]) == r["y"] for r in eligible),
            "damaged": sum(top(r["baseline"]) == r["y"] and top(r["budget"]) != r["y"] for r in eligible)},
    }

# Compare the same OOF rows against current exact pre-draw CLI baseline.
research = json.loads((BASE/"predictions.json").read_text())
current = {r["id"]: r for r in records}
fresh = []
for r in research:
    c = current[r["id"]]
    assert c["available"] and c["goal_available"] and c["xg_available"]
    assert abs(c["q"]-r["raw_joint"][1]) < 1e-12
    fresh.append({**r, "current_baseline": c["baseline"], "current_final": c["final"],
                  "current_raw": c["raw"], "current_budget": c["budget"],
                  "same_local_budget": projected(c["baseline"], c["raw"], {
                      "adjustment_eligible": c["pattern_eligible"],
                      "allow_flip": c["pattern_eligible"] and top(c["raw"]) == 1})})
summary["reference_comparison"] = {}
for league in leagues:
    rows = [r for r in fresh if r["league"] == league]
    summary["reference_comparison"][league] = {
        "n": len(rows),
        "baseline_direction_changes": sum(top(r["baseline"]) != top(r["current_baseline"]) for r in rows),
        "baseline_probability_changes": sum(max(abs(a-b) for a,b in zip(r["baseline"],r["current_baseline"]))>1e-6 for r in rows),
        "scores": {k: scores(rows, k) for k in ("reference", "current_final", "raw_joint",
                    "current_raw", "joint", "same_local_budget", "current_budget")},
        "fresh_gate": qualification([{**r, "reference":r["current_final"],
                                     "joint":r["current_budget"]} for r in rows]),
    }

# Lack of pace information and learned sign/scale are directly observable.
training = json.loads((BASE/"training.json").read_text())["rows"]
artifacts = json.loads((BASE/"fitted_models.json").read_text())
summary["feature_audit"] = {}
for league, artifact in artifacts.items():
    keys = artifact["features"]
    cohort = [r for r in training if r["league"] == league]
    summary["feature_audit"][league] = {
        "training_n": len(cohort), "training_draws": sum(r["y"] == 1 for r in cohort),
        "coefficients": len(artifact["beta"]),
        "features": {key: {"present": sum(r["features"].get(key) is not None for r in cohort),
                          "numeric_beta": artifact["beta"][1+2*j],
                          "missing_beta": artifact["beta"][2+2*j],
                          "center":artifact["centers"][j], "scale":artifact["scales"][j]}
                     for j,key in enumerate(keys)}}

summary["all_available"] = {
    "n": sum(r["available"] for r in records),
    "draws": sum(r["available"] and r["y"]==1 for r in records),
    "gate_passes": sum(r["gate_passed"] for r in records),
    "joint_applies": sum(r["joint_applied"] for r in records),
    "selected_ledger_replay_checks": sum(r["legacy_replay_verified"] is True for r in records),
    "q_threshold_range": [min(r["q_top_threshold"] for r in records if r["available"]),
                          max(r["q_top_threshold"] for r in records if r["available"])],
}
summary["complete_aggregate"] = {
    key: scores([r for r in records if r["available"] and r["goal_available"] and r["xg_available"]], key)
    for key in ("baseline", "final", "market", "raw", "budget", "no_pattern_budget")}
summary["foundation"] = {
    "model_only": scores(records, "model_only"),
    "actual_draw_rank": dict(Counter(
        sorted(range(3), key=r["model_only"].__getitem__, reverse=True).index(1)+1
        for r in records if r["y"]==1)),
    "component_stats": {},
}
for name in sorted({k for r in records for k in r["components"]}):
    subset = [{**r, "p":r["components"][name]} for r in records if name in r["components"]]
    summary["foundation"]["component_stats"][name] = {
        **scores(subset, "p"), "max_draw_probability":max(r["p"][1] for r in subset),
        "mean_draw_probability":sum(r["p"][1] for r in subset)/len(subset)}

out = BASE/"failure_diagnosis"
out.mkdir(exist_ok=True)
(out/"metrics.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n")
(out/"cases.json").write_text(json.dumps(records, ensure_ascii=False, indent=2)+"\n")
(out/"reference_comparison.json").write_text(json.dumps(fresh, ensure_ascii=False, indent=2)+"\n")
columns = ("id","league","date","home","away","actual","y","layer","reason",
           "available","goal_available","xg_available","training_n","training_draws",
           "baseline_draw_rank","q","draw_cost","pattern_eligible","gate_passed",
           "ledger_reason","migration_budget","prior_flip","selected_model","applied","joint_applied")
with (out/"cases.csv").open("w", newline="") as f:
    names = (*columns, *(f"{arm}_{name}" for arm in ("baseline","market","raw","budget","final") for name in NAMES))
    writer = csv.DictWriter(f, fieldnames=names)
    writer.writeheader()
    for r in records:
        writer.writerow({**{k:r[k] for k in columns},
                         **{f"{arm}_{name}":r[arm][i] for arm in ("baseline","market","raw","budget","final")
                            for i,name in enumerate(NAMES)}})
source_files.extend(BASE/name for name in ("training.json","fitted_models.json","predictions.json"))
source_files.extend(BASE.parent/"europe_leagues"/name for name in
                    ("domain/draw_classifier.py", "domain/draw_joint_model.py",
                     "domain/draw_market_model.py", "domain/draw_research.py",
                     "domain/adjustment_ledger.py"))
(out/"manifest.json").write_text(json.dumps({str(p.relative_to(BASE.parent)):
    hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}, indent=2)+"\n")
print(json.dumps({"n":summary["n"], "draw_layers":summary["draw_layers"],
                  "all_available":summary["all_available"],
                  "complete_aggregate":summary["complete_aggregate"]},
                 ensure_ascii=False, indent=2))
