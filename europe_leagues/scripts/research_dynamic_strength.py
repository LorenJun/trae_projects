"""动态攻防与独立平局/弱方残差的同队列逐日消融。"""
import hashlib
import json
from pathlib import Path

from domain.research_dynamic_strength import (
    STATE_POLICY, HEAD_POLICY, dynamic_state, fit_event, apply_events,
)
from domain.research_draw_models import enrich, fit_score, score_lambdas, distribution, tune_rho, describe_arm, auc
from scripts.research_native_walkforward import LEAGUES, queue

ARMS = ("baseline", "fixed_family", "previous_gate", "dynamic_attack",
        "dynamic_conversion", "dynamic_dc", "draw_residual", "weak_residual", "joint_residual")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n")


def event_metrics(rows, arm, *, market):
    scored, tp, fp, actual = [], 0, 0, 0
    for r in rows:
        ref = r["market_binding"]["market_prob"] if market else r["arms"]["dynamic_dc"]["prob"]
        if abs(ref[0]-ref[2]) < 1e-12:
            continue
        weak = 2 if ref[0] > ref[2] else 0
        p, y = r["arms"][arm]["prob"], r["label"] == weak
        pick = max(range(3), key=p.__getitem__) == weak
        actual += y
        tp += y and pick
        fp += not y and pick
        scored.append({"q": p[weak], "y": y})
    return {"actual": actual, "tp": tp, "fp": fp,
            "recall": tp/actual if actual else None, "precision": tp/(tp+fp) if tp+fp else None,
            "auc": auc(scored, "q", lambda r: r["y"]),
            "brier": sum((r["q"]-r["y"])**2 for r in scored)/len(scored)}


def run(source_dir, baseline_dir, output, cutoff, reference_dir):
    source, base, output, reference = map(Path, (source_dir, baseline_dir, output, reference_dir))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_exists_or_parent_missing")
    old = json.loads((base/"predictions.json").read_text())
    previous = json.loads((reference/"predictions.json").read_text())
    spec_old = json.loads((base/"spec.json").read_text())
    reference_spec = json.loads((reference/"spec.json").read_text())
    old_packages = {(p["league"], p["date"]): p for p in
                    json.loads((base/"packages.json").read_text())}
    if (spec_old["cutoff_exclusive_beijing"] != cutoff
            or reference_spec["source_cutoff"] != cutoff
            or reference_spec["input_sha256"] != sha(base/"predictions.json")):
        raise ValueError("source_cutoff_conflict")
    frozen = {(r["league"], r["id"]): r for r in old}
    prev = {(r["league"], r["id"]): r for r in previous}
    if len(frozen) != len(old) or set(frozen) != set(prev):
        raise ValueError("frozen_queue_conflict")
    histories, queues, native_hashes = {}, {}, {}
    for code, league in LEAGUES.items():
        path = source/(code+".raw")
        native_hashes[league] = sha(path)
        if native_hashes[league] != spec_old["native_sha256"][league]:
            raise ValueError("native_source_changed")
        histories[league], rows, _ = queue(json.loads(path.read_text()), league=league, cutoff=cutoff)
        queues[league] = [{**enrich(r, histories[league]),
                          "dynamic_state": dynamic_state(r, histories[league])} for r in rows]
    output.mkdir()
    spec = {"schema": "dynamic_strength_research_v1", "cutoff": cutoff, "arms": ARMS,
            "production_activation_authorized": False, "untouched_holdout": False,
            "market_features_used": False, "weak_training_definition": "pre_residual_model_weaker_decisive_side",
            "state_policy": STATE_POLICY, "head_policy": HEAD_POLICY,
            "score_policy": {"algorithm": "existing_poisson_ridge1_dynamic_offsets", "steps": 250},
            "native_sha256": native_hashes, "baseline_sha256": sha(base/"predictions.json"),
            "reference_sha256": sha(reference/"predictions.json"),
            "sources": {str(p.resolve()): sha(p) for p in
                (Path(__file__), Path(__file__).parents[1]/"domain/research_dynamic_strength.py",
                 Path(__file__).parents[1]/"domain/research_draw_models.py")},
            "gates": "vs fixed_family and previous_gate: accuracy nondecrease, drawTP increase, "
                     "drawFP nonincrease, market_upsetTP increase, market_upsetFP nonincrease, "
                     "NLL/Brier nonworse, >=3 leagues probability quality nonworse"}
    dump(output/"spec.json", spec)
    predictions, packages, oof = [], [], {l: [] for l in LEAGUES.values()}
    for day in sorted({r["date"] for r in old}):
        for league, rows in queues.items():
            queries = [r for r in rows if r["date"] == day and (league, r["id"]) in frozen]
            if not queries:
                continue
            train = [r for r in rows if r["date"] < day]
            if [r["id"] for r in train] != old_packages[(league, day)]["training_ids"]:
                raise ValueError("frozen_training_queue_changed")
            prior = [r for r in oof[league] if r["date"] < day]
            models = {}
            for kind, key in (("attack", "xg_offsets"), ("conversion", "goal_offsets")):
                models[kind] = fit_score([{**r, "score_offsets": r["dynamic_state"][key]} for r in train])
            rho = tune_rho(prior)
            heads = {h: fit_event(prior, h, league=league, cutoff=day) for h in ("draw", "weak")}
            packages.append({"league": league, "date": day, "models": models, "rho": rho,
                             "heads": heads, "training_ids": [r["id"] for r in train],
                             "tuning_ids": [r["id"] for r in prior],
                             "training_max_day": max(r["date"] for r in train),
                             "tuning_max_day": max((r["date"] for r in prior), default=None)})
            for row in queries:
                old_row, previous_row = frozen[(league, row["id"])], prev[(league, row["id"])]
                for key in ("date", "kickoff", "home_id", "away_id", "goals", "features",
                            "enriched_features", "score_offsets"):
                    if row[key] != old_row[key] or old_row[key] != previous_row[key]:
                        raise ValueError("frozen_match_changed")
                if old_row["market_binding"] != previous_row["market_binding"]:
                    raise ValueError("frozen_market_binding_changed")
                arms = {"baseline": old_row["arms"]["baseline"],
                        "fixed_family": previous_row["arms"]["fixed_family"],
                        "previous_gate": previous_row["arms"]["local_gate"]}
                for kind, key in (("attack", "xg_offsets"), ("conversion", "goal_offsets")):
                    lambdas = score_lambdas(models[kind], {**row, "score_offsets": row["dynamic_state"][key]})
                    d = distribution(lambdas)
                    arms["dynamic_"+kind] = {k: v for k, v in d.items() if k != "cells"}
                d = distribution(arms["dynamic_conversion"]["lambdas"], rho["rho"])
                arms["dynamic_dc"] = {k: v for k, v in d.items() if k != "cells"}
                enriched = {**row, "market_binding": old_row["market_binding"], "arms": arms}
                for arm, selected in (("draw_residual", {"draw": heads["draw"]}),
                                      ("weak_residual", {"weak": heads["weak"]}),
                                      ("joint_residual", heads)):
                    arms[arm] = {"prob": apply_events(enriched, selected)}
                predictions.append(enriched)
                oof[league].append({**enriched, "lambdas": arms["dynamic_conversion"]["lambdas"]})
            print(json.dumps({"day": day, "league": league, "training": len(train),
                              "past_oof": len(prior), "heads_ready": {h: heads[h] is not None for h in heads}}), flush=True)
    if {(r["league"], r["id"]) for r in predictions} != set(frozen):
        raise ValueError("frozen_prediction_queue_changed")
    eligible = [r for r in predictions if r["market_binding"]["passed"]]
    scores = {a: {**describe_arm(eligible, a), "market_upset": event_metrics(eligible, a, market=True),
                  "model_weak": event_metrics(eligible, a, market=False)} for a in ARMS}
    leagues = {l: {a: describe_arm([r for r in eligible if r["league"] == l], a) for a in ARMS}
               for l in LEAGUES.values()}
    gates = {}
    for arm in ARMS[3:]:
        gates[arm] = {}
        for reference in ("fixed_family", "previous_gate"):
            s, b = scores[arm], scores[reference]
            conditions = {"accuracy": s["top1_hits"] >= b["top1_hits"],
                          "draw_tp": s["draw_tp"] > b["draw_tp"], "draw_fp": s["draw_fp"] <= b["draw_fp"],
                          "upset_tp": s["market_upset"]["tp"] > b["market_upset"]["tp"],
                          "upset_fp": s["market_upset"]["fp"] <= b["market_upset"]["fp"],
                          "nll": s["nll"] <= b["nll"], "brier": s["brier"] <= b["brier"],
                          "league_stability": sum(v[arm]["nll"] <= v[reference]["nll"] and
                                                   v[arm]["brier"] <= v[reference]["brier"]
                                                   for v in leagues.values()) >= 3}
            gates[arm][reference] = {"passed": all(conditions.values()), "conditions": conditions}
    summary = {"spec_sha256": sha(output/"spec.json"), "evaluated": len(predictions),
               "three_market_count": len(eligible), "feature_only_count": len(predictions)-len(eligible),
               "arms": scores, "leagues": leagues, "acceptance": gates,
               "blocks": {block: {a: describe_arm([r for r in eligible if
                   (r["date"] < "2026-10-01") == (block == "before_october")], a) for a in ARMS}
                   for block in ("before_october", "october")},
               "feature_only": {a: describe_arm([r for r in predictions if not r["market_binding"]["passed"]], a)
                                for a in ARMS}}
    dump(output/"predictions.json", predictions)
    dump(output/"packages.json", packages)
    dump(output/"metrics.json", summary)
    return summary
