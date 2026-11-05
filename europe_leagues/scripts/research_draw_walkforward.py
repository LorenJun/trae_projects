#!/usr/bin/env python3
"""固定原生回溯队列，逐日独立训练并输出平局三项优化的六组消融。"""
from collections import Counter
import hashlib
import json
from pathlib import Path

from domain.research_draw_models import (
    FEATURE_NAMES, blend, describe_arm, distribution, enrich, fit_score, model_probability,
    score_lambdas, stable_tune, tune_full, tune_rho,
)
from domain.research_walkforward import fit, transformed
from scripts.research_native_walkforward import LEAGUES, queue

ARMS = ["baseline", "fusion", "features", "poisson", "dc", "full"]
SPEC = {
    "schema": "draw_research_spec_v1",
    "mode": "POSTHOC_EXPANDING_WALK_FORWARD",
    "untouched_holdout": False, "production_activation_authorized": False,
    "market_used_as_feature": False,
    "why_no_market_feature": "retained_posthoc_quotes_not_proven_available_prematch",
    "same_day_rule": "exclude_entire_target_beijing_day_in_all_windows_training_tuning",
    "arms": {
        "baseline": "frozen_four_xg_softmax_old_prior_fusion_temperature",
        "fusion": "same_four_xg_model_stable_prior_fusion_shrink50",
        "features": "enriched_softmax_stable_prior_fusion_shrink50",
        "poisson": "venue_xg_offset_past_goal_conversion_ridge1",
        "dc": "poisson_plus_past_oof_dixon_coles_shrink80",
        "full": "past_oof_blend_dc_and_enriched_softmax_shrink80",
    },
    "features": FEATURE_NAMES,
    "fixed_hyperparameters": {"softmax_steps": 400, "softmax_l2": .1,
                             "score_steps": 250, "score_l2": 1,
                             "venue_pseudo_games": 4, "recent_games": 5},
    "acceptance": {
        "classification_vs_baseline": "top1_hits >= baseline; draw_tp > baseline; draw_fp <= baseline; nll <= baseline; brier <= baseline",
        "dc_vs_poisson": "score_nll < poisson; low_draw_brier < poisson; nll <= poisson; brier <= poisson",
        "league_stability": "at least 3 of 5 leagues have nonworse nll and brier",
        "limitations": "diagnostic gates only; previously inspected retrospective sample; no production certificate",
    },
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def compact_score(value):
    return {key: item for key, item in value.items() if key != "cells"}


def run(source_dir, baseline_dir, output, cutoff):
    output, baseline_dir, source_dir = map(lambda p: Path(p).resolve(),
                                          (output, baseline_dir, source_dir))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("research_output_exists_or_parent_missing")
    baseline = json.loads((baseline_dir / "predictions.json").read_text())
    baseline_metrics = json.loads((baseline_dir / "metrics.json").read_text())
    old_packages = json.loads((baseline_dir / "packages.json").read_text())
    if baseline_metrics["cutoff_exclusive_beijing"] != cutoff:
        raise ValueError("baseline_cutoff_conflict")
    baseline_excluded = json.loads((baseline_dir / "excluded.json").read_text())
    frozen = {(row["league"], row["id"]): row for row in baseline}
    if len(frozen) != len(baseline):
        raise ValueError("duplicate_frozen_identity")
    frozen_packages = {(p["league"], p["date"]): p for p in old_packages}
    histories, queues, exclusions, hashes = {}, {}, [], {}
    for code, league in LEAGUES.items():
        path = source_dir / (code + ".raw")
        sha = digest(path)
        if sha != baseline_metrics["native_sources"][league]["sha256"]:
            raise ValueError("native_source_changed:" + league)
        histories[league], rows, removed = queue(json.loads(path.read_text()), league=league, cutoff=cutoff)
        queues[league] = [enrich(row, histories[league]) for row in rows]
        exclusions.extend(removed)
        hashes[league] = sha
    for league, rows in queues.items():
        for row in rows:
            old = frozen.get((league, row["id"]))
            if old is not None and any(row[key] != old[key] for key in
                ("date", "kickoff", "home_id", "away_id", "goals", "label", "features", "history_ids")):
                raise ValueError("frozen_queue_conflict:" + row["id"])
    # Preserve the baseline model cold-start exclusions as well as feature exclusions.
    # The enhanced profile evaluates precisely the frozen prediction set.
    model_excluded = [row for row in baseline_excluded
                      if row["reason"] == "insufficient_prior_model_training"]
    exclusions.extend(model_excluded)
    output.mkdir()
    spec = {**SPEC, "cutoff_exclusive_beijing": cutoff, "native_sha256": hashes,
            "baseline_sha256": {name: digest(baseline_dir / name) for name in
                ("predictions.json", "packages.json", "metrics.json", "excluded.json")},
            "source_sha256": {str(path): digest(path) for path in (
                Path(__file__).resolve(), Path(__file__).resolve().parents[1] / "domain/research_draw_models.py",
                Path(__file__).resolve().parents[1] / "domain/research_walkforward.py")}}
    # Frozen specification exists before any new model fit or metrics.
    dump(output / "spec.json", spec)
    predictions, packages, oof = [], [], {league: [] for league in LEAGUES.values()}
    days = sorted({row["date"] for row in baseline})
    for day in days:
        for league, rows in queues.items():
            queries = [row for row in rows if row["date"] == day and (league, row["id"]) in frozen]
            if not queries:
                continue
            training = [row for row in rows if row["date"] < day]
            previous = [row for row in oof[league] if row["date"] < day]
            old_package = frozen_packages[(league, day)]
            if [row["id"] for row in training] != old_package["training_ids"]:
                raise ValueError("training_ids_not_equal_to_frozen")
            enhanced_model = fit([{**row, "features": row["enriched_features"]} for row in training])
            score_model = fit_score(training)
            simple_tuning = stable_tune([{"model_prob": old["simple_prob"], "prior": old["prior"],
                                         "label": old["label"]} for old in previous])
            enhanced_tuning = stable_tune([{"model_prob": old["enriched_prob"], "prior": old["prior"],
                                            "label": old["label"]} for old in previous])
            rho_tuning, full_weight = tune_rho(previous), tune_full(previous)
            package = {"league": league, "date": day, "enhanced_model": enhanced_model,
                       "score_model": score_model, "simple_tuning": simple_tuning,
                       "enhanced_tuning": enhanced_tuning, "rho_tuning": rho_tuning,
                       "full_score_weight": full_weight, "training_ids": [r["id"] for r in training],
                       "tuning_ids": [r["id"] for r in previous],
                       "training_max_day": max(r["date"] for r in training),
                       "tuning_max_day": max((r["date"] for r in previous), default=None)}
            sha = hashlib.sha256(json.dumps(package, sort_keys=True).encode()).hexdigest()
            packages.append({**package, "sha256": sha})
            for row in queries:
                old = frozen[(league, row["id"])]
                raw_enhanced = model_probability(enhanced_model, row["enriched_features"])
                simple_prob = transformed({"model_prob": old["model_prob"], "prior": old["prior"]},
                                           simple_tuning["weight"], simple_tuning["temperature"])
                feature_prob = transformed({"model_prob": raw_enhanced, "prior": enhanced_model["prior"]},
                                            enhanced_tuning["weight"], enhanced_tuning["temperature"])
                lambdas = score_lambdas(score_model, row)
                poisson, dc = distribution(lambdas), distribution(lambdas, rho_tuning["rho"])
                arms = {"baseline": {"prob": old["prob"]}, "fusion": {"prob": simple_prob},
                        "features": {"prob": feature_prob}, "poisson": compact_score(poisson),
                        "dc": compact_score(dc), "full": {"prob": blend(dc["prob"], feature_prob, full_weight)}}
                prediction = {**row, "market_binding": old["market_binding"], "arms": arms,
                              "package_sha256": sha}
                predictions.append(prediction)
                oof[league].append({"id": row["id"], "date": day, "label": row["label"],
                                   "goals": row["goals"], "prior": old["prior"],
                                   "simple_prob": old["model_prob"], "enriched_prob": raw_enhanced,
                                   "feature_prob": feature_prob, "lambdas": lambdas, "dc_prob": dc["prob"]})
            print(json.dumps({"day": day, "league": league, "training": len(training),
                "past_oof": len(previous), "evaluated": len(queries),
                "fusion_weight": simple_tuning["weight"], "rho": rho_tuning["rho"]}), flush=True)
    if {(r["league"], r["id"]) for r in predictions} != set(frozen):
        raise ValueError("frozen_prediction_set_changed")
    eligible = [row for row in predictions if row["market_binding"]["passed"]]
    summary = {"spec_sha256": digest(output / "spec.json"), "mode": SPEC["mode"],
               "production_activation_authorized": False, "untouched_holdout": False,
               "finished": sum(map(len, histories.values())), "evaluated": len(predictions),
               "three_market_count": len(eligible), "feature_only_count": len(predictions) - len(eligible),
               "denominator_flow": {
                   "raw_finished": baseline_metrics["all_finished_in_raw"],
                   "same_day_or_future_excluded": sum(r["reason"] == "as_of_same_day_or_future" for r in exclusions),
                   "before_cutoff": sum(map(len, histories.values())),
                   "team_history_cold_start": sum(r["reason"] == "fewer_than_three_prior_team_matches" for r in exclusions),
                   "feature_ready": sum(map(len, queues.values())),
                   "model_training_cold_start": len(model_excluded),
                   "evaluated": len(predictions), "three_market_passed": len(eligible),
                   "market_incomplete_or_identity_conflict": len(predictions) - len(eligible)},
               "excluded": dict(Counter(row["reason"] for row in exclusions)),
               "arms": {arm: describe_arm(eligible, arm) for arm in ARMS},
               "leagues": {league: {arm: describe_arm([r for r in eligible if r["league"] == league], arm)
                            for arm in ARMS} for league in LEAGUES.values()},
               "blocks": {block: {arm: describe_arm([r for r in eligible if
                   (r["date"] < "2026-10-01") == (block == "before_october")], arm) for arm in ARMS}
                   for block in ("before_october", "october")},
               "feature_only_diagnostic": {arm: describe_arm(
                   [r for r in predictions if not r["market_binding"]["passed"]], arm) for arm in ARMS}}
    base, poisson = summary["arms"]["baseline"], summary["arms"]["poisson"]
    acceptance = {}
    for arm in ARMS[1:]:
        score = summary["arms"][arm]
        gates = {"top1_nondecreasing": score["top1_hits"] >= base["top1_hits"],
                 "draw_tp_increased": score["draw_tp"] > base["draw_tp"],
                 "draw_fp_nondecreasing_risk": score["draw_fp"] <= base["draw_fp"],
                 "nll_nondegrading": score["nll"] <= base["nll"],
                 "brier_nondegrading": score["brier"] <= base["brier"]}
        stable_leagues = [league for league, arms in summary["leagues"].items()
                         if arms[arm]["nll"] <= arms["baseline"]["nll"] and
                         arms[arm]["brier"] <= arms["baseline"]["brier"]]
        gates["league_stability"] = len(stable_leagues) >= 3
        acceptance[arm] = {"gates": gates, "passed": all(gates.values()),
                           "probability_nondegrading_leagues": stable_leagues}
    dc = summary["arms"]["dc"]
    dc_gates = {"score_nll_improved": dc["score_nll"] < poisson["score_nll"],
                "low_draw_brier_improved": dc["low_draw_brier"] < poisson["low_draw_brier"],
                "nll_nondegrading": dc["nll"] <= poisson["nll"],
                "brier_nondegrading": dc["brier"] <= poisson["brier"]}
    acceptance["dc_vs_poisson"] = {"gates": dc_gates, "passed": all(dc_gates.values())}
    summary["acceptance"] = acceptance
    for name, value in (("predictions.json", predictions), ("packages.json", packages),
                        ("metrics.json", summary), ("excluded.json", exclusions)):
        dump(output / name, value)
    return summary
