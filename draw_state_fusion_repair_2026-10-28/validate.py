"""Reproducible dated research; never overwrite production evidence or authorize deployment."""
from copy import deepcopy
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent / "europe_leagues"
sys.path.insert(0, str(ROOT))
from domain.adjustment_ledger import AdjustmentLedger, OUTCOME_KEYS
from domain.draw_validation_state import capture, restore
from domain.draw_joint_model import projected, ranked_candidate, qualification
from domain.draw_market_model import candidate
from domain.draw_classifier import fit, predict, outcome_probabilities
from domain.draw_joint_model import PROFILES
from domain.fusion_learning import fit_family_weights, mixture, paired_quality
from domain.prediction_evidence import metrics
from ml_prediction_models import MultiModelFusion


def vec(p):
    return [p[k] for k in OUTCOME_KEYS] if isinstance(p, dict) else list(p)


def top(p):
    return max(range(3), key=p.__getitem__)


def score(rows, key):
    m = metrics([(r[key], r["y"]) for r in rows])
    picks = [r for r in rows if top(r[key]) == 1]
    draws = sum(r["y"] == 1 for r in rows)
    hits = sum(r["y"] == 1 for r in picks)
    return {**m, "actual_draws": draws, "draw_picks": len(picks),
            "draw_hits": hits, "false_draws": len(picks)-hits,
            "draw_recall": hits/draws if draws else None,
            "draw_precision": hits/len(picks) if picks else None}


training = json.loads((ROOT/"config/draw_market_training_2026-27.json").read_text())["rows"]
indexed = {r["id"]: deepcopy(r) for r in training}
records, exclusions, sources = [], {}, {}
for file in sorted((BASE.parent/"joint_draw_models_2026-10-28/full_chain_joint").glob("*.json.gz")):
    sources[str(file)] = hashlib.sha256(file.read_bytes()).hexdigest()
    data = json.load(gzip.open(file, "rt"))
    assert not data["failures"]
    for item in data["matches"]:
        fact, arm = item["record"], item["arms"]["after"]
        if not fact["after_gate"]["passed"]:
            continue
        ctx, core = arm["context_audit"], arm["core"]
        diag = ctx["draw_market_model"]
        hg, ag = map(int, fact["actual"].split("-"))
        row = {
            "id": fact["match_id"], "league": fact["league"], "date": fact["date"],
            "home": fact["home"], "away": fact["away"], "y": 0 if hg>ag else 1 if hg==ag else 2,
            "baseline": diag["baseline"], "final": vec(core["final_probabilities"]),
            "market": diag["market"], "model_only": vec(core["fusion_result"]["model_only"]),
            "models": {n: vec(p) for n,p in core["fusion_result"]["all_models"].items()
                       if all(k in p for k in OUTCOME_KEYS)},
        }
        snapshot = deepcopy(ctx["adjustment_ledger"])
        entries = []
        for e in snapshot["entries"]:
            if e["stage"] in ("draw_market_model", "actuarial_draw_calibration"):
                break
            entries.append(e)
        snapshot["entries"] = entries
        snapshot["baseline"] = ctx["execution_provenance"]["stages"]["market_fused"]
        snapshot["final"] = dict(zip(OUTCOME_KEYS, row["baseline"]))
        snapshot["migration_used"] = AdjustmentLedger._migration(snapshot["baseline"], snapshot["final"])
        flips = [e["top_after"] for e in entries if e["accepted"] and e["top_after"] != e["top_before"]]
        snapshot["flip_target"] = flips[0] if flips else ""
        snapshot["flip_count"] = int(bool(flips))
        accepted = [e for e in entries if e["accepted"]]
        snapshot["final_decision"] = accepted[-1]["top_after"] if accepted else AdjustmentLedger._top(snapshot["baseline"])
        try:
            ledger = AdjustmentLedger.from_snapshot(snapshot)
            policy = ctx["league_strategy_policy"].get("outcome_stage_flip_permissions") or {}
            row["validation_state"] = capture(
                ledger, league=row["league"], match_id=row["id"], match_date=row["date"],
                baseline=row["baseline"], locked=ctx.get("experience_gate_locked", False),
                flip_permission=policy.get("draw_market_model", True), source="dated_reconstruction")
            restore(row, evidence_mode="research")
            row["state_verified"] = True
        except (ValueError, KeyError, TypeError) as exc:
            row["state_verified"] = False
            reason = str(exc)
            exclusions[reason] = exclusions.get(reason, 0)+1
        if row["id"] in indexed:
            feature_row = indexed[row["id"]]
            row.update(features=feature_row["features"], history_audit=feature_row["history_audit"])
            if row["state_verified"]:
                feature_row.update(baseline=row["baseline"], validation_state=row["validation_state"])
        elif diag.get("available"):
            # A query may be excluded from bootstrap training but still be evaluable.
            row.update(features=diag["features"], history_audit=diag["history_audit"])
        records.append(row)

print("STATE", len(records), sum(r["state_verified"] for r in records), exclusions, flush=True)
evaluated, foundation, folds = [], [], []
for league in PROFILES:
    cohort = [r for r in records if r["league"] == league]
    train_rows = [r for r in indexed.values() if r["league"] == league]
    prior = {n:w for n,w in MultiModelFusion.base_weights_for_league(league).items() if w>0}
    day_cache = {}
    for day in sorted({r["date"] for r in cohort}):
        prior_models = [{**r, "actual": r["y"]} for r in cohort if r["date"] < day
                        and all(n in r["models"] for n in prior)]
        if len(prior_models) >= 60:
            weights = fit_family_weights(prior_models, prior)
            for r in (r for r in cohort if r["date"] == day):
                if all(n in r["models"] for n in prior):
                    foundation.append({**r, "family": mixture(weights,r["models"])})
        old_artifact = fit(train_rows, league=league, cutoff=day, arm="league_joint",
                           feature_keys=PROFILES[league])
        if old_artifact is None:
            continue
        for row in (r for r in cohort if r["date"] == day and r.get("features")
                    and r["state_verified"]):
            if not all(row["history_audit"]["availability"].values()):
                continue
            ranked, rank_diag = ranked_candidate(train_rows, league=league, cutoff=day,
                                                  values=row["features"], baseline=row["baseline"])
            old, diag = candidate(train_rows, league=league, cutoff=day,
                                  values=row["features"], baseline=row["baseline"])
            joint_q = predict(row["features"], old_artifact, league=league, cutoff=day)
            old_joint = outcome_probabilities(joint_q, row["baseline"])
            eligible = diag["adjustment_eligible"]
            ref = projected(row["baseline"], old, diag, validation_row=row, evidence_mode="research") \
                if league == "la_liga" else row["baseline"]
            jd = {"adjustment_eligible": eligible, "allow_flip": eligible and top(old_joint)==1}
            rd = {"adjustment_eligible": eligible, "allow_flip": eligible and top(ranked)==1}
            evaluated.append({**row, "reference": ref, "old_raw": old_joint, "rank_raw": ranked,
                "old_actual": projected(row["baseline"],old_joint,jd,validation_row=row,evidence_mode="research"),
                "rank_actual": projected(row["baseline"],ranked,rd,validation_row=row,evidence_mode="research"),
                "old_clean": projected(row["baseline"],old_joint,jd),
                "rank_clean": projected(row["baseline"],ranked,rd)})
        folds.append({"league":league,"date":day,
                      "training_n":old_artifact["training_n"],
                      "training_max_date":old_artifact["training_max_date"]})
    print("LEAGUE", league, "draw",sum(r["league"]==league for r in evaluated),
          "family",sum(r["league"]==league for r in foundation),flush=True)

arms = ("reference","old_raw","old_actual","old_clean","rank_raw","rank_actual","rank_clean")
result = {
    "evidence":"dated_reconstruction_only_not_deployment_authorization",
    "state":{"all":len(records),"verified":sum(r["state_verified"] for r in records),"excluded":exclusions,
             "certified_state_rows":sum("validation_state" in r for r in training)},
    "baseline":score(records,"final"),
    "draw_all":{a:score(evaluated,a) for a in arms},
    "by_league":{},
    "source_sha256":sources, "folds":folds,
}
for league in PROFILES:
    d = [r for r in evaluated if r["league"]==league]
    f = [r for r in foundation if r["league"]==league]
    gate = qualification([{**r,"joint":r["rank_actual"]} for r in d])
    gate["deployment_authorized"] = False
    result["by_league"][league] = {
        "draw":{a:score(d,a) for a in arms},"ranking_gate_research":gate,
        "family":{a:score(f,a) for a in ("model_only","market","family")},
        "family_vs_original":paired_quality([(r["date"],r["model_only"],r["family"],r["y"]) for r in f]),
        "family_vs_market":paired_quality([(r["date"],r["market"],r["family"],r["y"]) for r in f]),
    }
(BASE/"metrics.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
(BASE/"reconstructed_states.json").write_text(json.dumps(
    [{k:r[k] for k in ("id","league","date","baseline","validation_state")} for r in records if r["state_verified"]],
    ensure_ascii=False,indent=2))
with (BASE/"cases.csv").open("w") as out:
    keys = ["id","league","date","home","away","y",*arms]
    writer=csv.DictWriter(out,fieldnames=keys)
    writer.writeheader()
    writer.writerows({k:r[k] if k not in arms else json.dumps(r[k]) for k in keys} for r in evaluated)
print(json.dumps(result["draw_all"],ensure_ascii=False),flush=True)
