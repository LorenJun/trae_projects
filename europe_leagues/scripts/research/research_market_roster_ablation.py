"""复用澳客阵容/伤停接入市场平局候选；分开确认首发、伤停与阵容参考。"""
import argparse
import copy
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from domain.market_roster_features import FEATURES, extract, apply_roster_model
from domain.prediction_evidence import parse_time
from scripts.research import research_market_conditional_direction as source
from scripts.research import research_market_advantage_fusion as shared
from scripts.train_fotmob_market_score_models import metrics

POLICY = {
    "schema": "market_roster_ablation_research_v1", "families": FEATURES,
    "baseline": "market_power_plus_original_draw_L2_1_alpha100",
    "minimum_eligible_training_rows": 12, "ridge": 1.,
    "residual": "standardized_multinomial_logoffset_vs_base",
    "missing_roster_features": "preserve_baseline_not_zero_impute_training",
    "own_roster_timestamp_required": True, "maximum_roster_age_hours": 6,
    "comparison": "dated_prematch_unconfirmed_not_official_XI",
    "injuries": "injured_or_suspended_player_values_doubtful_excluded",
    "same_beijing_day_excluded": True, "league_independent": True,
    "historical_research": True, "untouched_holdout": False,
    "production_activation": False, "parameter_search": False,
}


def inputs(work):
    rows, hashes = source.inputs(work)
    path = work/"fotmob_market_score_verified_2026-11-02/training_rows.json"
    snapshots = {r["id"]: r for r in shared.read(path)}
    prepared = []
    for r in rows:
        t = snapshots[r["id"]]
        roster = extract(t["market_snapshot"], kickoff=t["kickoff"], as_of_time=t["kickoff"])
        prepared.append(r | {"roster": roster, "snapshot": t["market_snapshot"], "kickoff": t["kickoff"]})
    for p in (Path(__file__), ROOT/"domain/market_roster_features.py",
              ROOT/"domain/lineup_quality.py", path):
        hashes[str(p)] = shared.digest(p)
    return prepared, hashes


def fit(past, family, alternate=False):
    eligible = [r for r in past if r["roster"]["gates"][family]["allowed"]]
    ids = [r["id"] for r in eligible]
    if len(eligible) < 12:
        return {"trained": False, "training_ids": ids, "reason": "eligible_roster_training_coldstart"}
    raw = np.array([r["roster"]["values"][family] for r in eligible])
    mean, scale = raw.mean(0), np.maximum(raw.std(0), 1e-6)
    X = np.c_[np.ones(len(raw)), (raw-mean)/scale]
    offset = np.log([r["arms"]["base"] for r in eligible])
    y = np.array([r["label"] for r in eligible])
    truth = np.eye(3)[y]
    def objective(flat):
        beta = flat.reshape(X.shape[1], 3)
        z = offset+X@beta
        loss = (logsumexp(z, axis=1)-z[np.arange(len(y)), y]).mean()+.5*np.sum(beta**2)
        grad = X.T@(softmax(z, axis=1)-truth)/len(y)+beta
        return float(loss), grad.ravel()
    options = {"gtol": 1e-9, "maxiter": 600}
    if not alternate:
        options["ftol"] = 1e-15
    result = minimize(objective, np.zeros(X.shape[1]*3), jac=True,
                      method="BFGS" if alternate else "L-BFGS-B", options=options)
    if max(abs(objective(result.x)[1])) > 1e-6:
        raise ValueError("roster_residual_optimizer_failed")
    return {"trained": True, "training_ids": ids, "means": mean.tolist(), "scales": scale.tolist(),
            "beta": result.x.reshape(X.shape[1], 3).tolist()}


def predict(r, family, model):
    return apply_roster_model(r["arms"]["base"], r["roster"], family=family, model=model)


def evaluate(rows, alternate=False, poison=False):
    outputs, folds = [], []
    for league in sorted({r["league"] for r in rows}):
        for day in sorted({r["date"] for r in rows if r["league"] == league}):
            queue = copy.deepcopy(rows) if poison else rows
            if poison:
                for r in queue:
                    if r["date"] >= day:
                        r["label"], r["goals"], r["xg"] = (r["label"]+1) % 3, [99, 0], [99., 0.]
            past = [r for r in queue if r["league"] == league and r["date"] < day]
            draw_model = source.draw.fit(past, "original", alternate)
            # Each training row's base is its own target-exclusive frozen OOF.
            prior = [r for r in outputs if r["league"] == league and r["date"] < day]
            training = [r | {"arms": r["arms"] | {"base": next(p["arms"]["base"] for p in prior
                                                            if p["id"] == r["id"])}}
                        for r in past]
            models = {family: fit(training, family, alternate) for family in FEATURES}
            targets = [r for r in rows if r["league"] == league and r["date"] == day]
            folds.append({"league": league, "date": day, "past_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets],
                          "draw_model": draw_model, "models": models})
            for target in targets:
                r = next(q for q in queue if q["id"] == target["id"])
                base = source.draw.predict(r, draw_model, 1.)
                item = r | {"arms": {"market_power": r["arms"]["market_power"], "base": base}}
                modes = {}
                for family in FEATURES:
                    item["arms"][family], modes[family] = predict(item, family, models[family])
                outputs.append({k: target[k] for k in ("id", "league", "date", "label", "roster")} |
                               {"arms": item["arms"], "modes": modes})
    return outputs, folds


def statistics(outputs):
    names = ("market_power", "base", *FEATURES)
    result = {"all": {n: metrics(outputs, n) for n in names},
              "availability": {}, "modes": {}, "paired": {}, "leagues": {}}
    for family in FEATURES:
        result["availability"][family] = dict(Counter(r["roster"]["gates"][family]["reason"] for r in outputs))
        result["modes"][family] = dict(Counter(r["modes"][family] for r in outputs))
        gain = [r["id"] for r in outputs if shared.top(r["arms"][family]) == r["label"]
                and shared.top(r["arms"]["base"]) != r["label"]]
        loss = [r["id"] for r in outputs if shared.top(r["arms"][family]) != r["label"]
                and shared.top(r["arms"]["base"]) == r["label"]]
        result["paired"][family] = {"gained": gain, "lost": loss, "net": len(gain)-len(loss)}
    for league in sorted({r["league"] for r in outputs}):
        result["leagues"][league] = {n: metrics([r for r in outputs if r["league"] == league], n)
                                    for n in names}
    return result


def run(work, out):
    if out.exists() or not out.parent.is_dir():
        raise ValueError("roster_ablation_output_must_be_new")
    rows, hashes = inputs(work)
    out.mkdir()
    shared.save(out/"registration.json", {"policy": POLICY, "source_hashes": hashes,
                  "created_at": datetime.now(timezone.utc).isoformat()})
    outputs, folds = evaluate(rows)
    shared.save(out/"predictions.json", outputs)
    shared.save(out/"folds.json", folds)
    result = statistics(outputs) | {"source_hashes": hashes,
                                    "registration_sha256": shared.digest(out/"registration.json")}
    shared.save(out/"summary.json", result)
    if hashes != {p: shared.digest(p) for p in hashes}:
        raise ValueError("roster_ablation_source_changed")
    print(json.dumps({k: v for k, v in result.items() if k not in
                      ("source_hashes", "leagues", "registration_sha256")}, ensure_ascii=False, indent=2))


def verify(work, out):
    rows, hashes = inputs(work)
    reg, s = shared.read(out/"registration.json"), shared.read(out/"summary.json")
    if reg["policy"] != POLICY or reg["source_hashes"] != hashes or \
            shared.digest(out/"registration.json") != s["registration_sha256"]:
        raise ValueError("roster_ablation_registration_changed")
    saved, sf = shared.read(out/"predictions.json"), shared.read(out/"folds.json")
    repeated, folds = evaluate(rows, alternate=True)
    error = max(abs(p-q) for a, b in zip(saved, repeated) for n in a["arms"]
                for p, q in zip(a["arms"][n], b["arms"][n]))
    if error > 2e-6 or [r["id"] for r in saved] != [r["id"] for r in repeated]:
        raise ValueError("roster_ablation_independent_refit_conflict")
    for a, b in zip(sf, folds):
        expected = [r for r in rows if r["league"] == a["league"] and r["date"] < a["date"]]
        if a["past_ids"] != [r["id"] for r in expected] or a["target_ids"] != b["target_ids"]:
            raise ValueError("roster_ablation_date_denominator_conflict")
        for family in FEATURES:
            eligible = [r["id"] for r in expected if r["roster"]["gates"][family]["allowed"]]
            if a["models"][family]["training_ids"] != eligible or b["models"][family]["training_ids"] != eligible:
                raise ValueError("roster_ablation_eligible_training_conflict")
    poisoned, pf = evaluate(rows, poison=True)
    if poisoned != saved or pf != sf:
        raise ValueError("roster_ablation_target_same_day_future_leakage")
    # Independently check actual source identity and clocks for every admitted row.
    from urllib.parse import urlparse, parse_qs
    admitted = 0
    independent_roster_values = 0
    for r in rows:
        roster = r["snapshot"].get("阵容") or {}
        if any(g["allowed"] for g in r["roster"]["gates"].values()):
            captured = parse_time(roster["captured_at"])
            start = parse_time(r["kickoff"])
            if not 0 < (start-captured).total_seconds() <= 21600:
                raise ValueError("roster_ablation_independent_clock_conflict")
            url = roster.get("source") or roster.get("url")
            if parse_qs(urlparse(url).query)["MatchID"][0] != str(r["snapshot"]["match_id"]):
                raise ValueError("roster_ablation_independent_identity_conflict")
            admitted += 1
            if r["roster"]["gates"]["injuries"]["allowed"]:
                items = []
                for side in ("home", "away"):
                    players = roster.get(side+"_injuries") or []
                    selected = [p for p in players if p["status"] in ("injured", "suspended")]
                    value = sum(float(p["value_wan"]) for p in selected)/float(roster[side+"_squad_value_wan"])
                    items.append((value, len(selected)))
                expected = [items[1][0]-items[0][0], (items[1][1]-items[0][1])/11]
                if expected != r["roster"]["values"]["injuries"]:
                    raise ValueError("roster_ablation_independent_absence_features_conflict")
                independent_roster_values += 1
            if r["roster"]["gates"]["comparison"]["allowed"]:
                import math
                h, a = [float(roster[s+"_starting_value_wan"]) for s in ("home", "away")]
                hs, ass = [float(roster[s+"_squad_value_wan"]) for s in ("home", "away")]
                expected = [math.log(h/a), math.log(h/hs)-math.log(a/ass)]
                if max(abs(p-q) for p, q in zip(expected, r["roster"]["values"]["comparison"])) > 1e-12:
                    raise ValueError("roster_ablation_independent_comparison_features_conflict")
                independent_roster_values += 1
        # Existing real records: missing timestamp, wrong MatchID, postkickoff
        # must never be admitted. No fabricated test dataset is used.
        for change in ("missing_time", "wrong_id", "postkickoff"):
            mutated = copy.deepcopy(r["snapshot"])
            if change == "missing_time":
                mutated["阵容"].pop("captured_at", None)
            elif change == "wrong_id":
                mutated["阵容"]["match_id"] = "wrong"
            else:
                mutated["阵容"]["captured_at"] = r["kickoff"]
            gated = extract(mutated, kickoff=r["kickoff"], as_of_time=r["kickoff"])
            if any(g["allowed"] for g in gated["gates"].values()):
                raise ValueError("roster_ablation_rejection_failed:"+change)
    for group, table in [(saved, s["all"])] + [
            ([r for r in saved if r["league"] == l], tab) for l, tab in s["leagues"].items()]:
        for n, m in table.items():
            for k, value in shared.independent_metrics(group, n).items():
                if abs(value-m[k]) > 1e-12:
                    raise ValueError("roster_ablation_scalar_metrics_conflict")
    old = {r["id"]: r for r in shared.read(work/"market_draw_refinement_final_2026-11-02/predictions.json")}
    if any(r["arms"]["base"] != old[r["id"]]["arms"]["original_a100"] for r in saved):
        raise ValueError("roster_ablation_baseline_changed")
    for fold in sf:
        for target in fold["target_ids"]:
            r = next(r for r in saved if r["id"] == target)
            for family in FEATURES:
                if r["modes"][family] != "roster_residual_executed":
                    if r["arms"][family] != r["arms"]["base"]:
                        raise ValueError("roster_ablation_unqualified_probability_changed")
                    continue
                model = fold["models"][family]
                x = np.r_[1., (np.array(r["roster"]["values"][family])-model["means"])/model["scales"]]
                check = softmax(np.log(r["arms"]["base"])+x@np.array(model["beta"]))
                if max(abs(p-q) for p, q in zip(check, r["arms"][family])) > 1e-12:
                    raise ValueError("roster_ablation_domain_prediction_conflict")
    if statistics(saved) != {k: s[k] for k in ("all", "availability", "modes", "paired", "leagues")} or \
            hashes != {p: shared.digest(p) for p in hashes}:
        raise ValueError("roster_ablation_evidence_changed")
    audit = {"status": "PASS", "rows": len(rows), "folds": len(folds),
             "maximum_independent_refit_probability_error": error,
             "admitted_roster_rows": admitted,
             "independent_roster_feature_vectors": independent_roster_values,
             "models_refitted": sum(m["trained"] for f in sf for m in f["models"].values()),
             "same_day_future_poisoned_folds": len(folds), "rejection_checks": 3*len(rows),
             "production_activation": False, "untouched_holdout": False, "source_hashes": hashes}
    shared.save(out/"verification.json", audit)
    print(json.dumps({k: v for k, v in audit.items() if k != "source_hashes"}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    (verify if args.verify else run)(args.work.resolve(), args.output.resolve())
