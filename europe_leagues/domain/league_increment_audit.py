"""Observe the fixed recipe without modifying its frozen executable dependencies."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

import numpy as np

from domain import league_market_runtime as runtime
from domain.prediction_evidence import BEIJING, parse_time
from storage.input_objects import load_input_object
from storage.revisions import RevisionRepository

SCHEMA = "league_increment_audit_v1"


def compose_trace(feature, weak, expanded, models):
    """Same coordinate algebra, including internal and aggregate draw restoration."""
    draw, state, stack = runtime.draw, runtime.state, runtime.stack
    base = draw.predict(feature, models["original"], 1.)
    league = feature["league"]
    if league == "bundesliga":
        from domain.direction_training import probabilities
        changed = runtime.history_draw.probability(feature, models["history_draw"], .25, base)
        market = feature["arms"]["market_power"]
        native = probabilities(models["xg"], feature["direction_features"][:12])
        extra = stack.coordinates([.9*p+.1*q for p, q in zip(market, native)])-stack.coordinates(market)
    else:
        changed = draw.predict(feature, models["league_draw"], .5 if league == "premier_league" else 1.)
        extra = np.zeros(2)
    if league == "ligue_1":
        extra = stack.coordinates(runtime.direction.predict(
            feature, models["direction"], 1., base))-stack.coordinates(base)
    weak = deepcopy(weak)
    weak["base"] = base
    wp, wm = state.predict(weak, models["weak"])
    z = stack.coordinates(base)
    stages = []

    def append(name, before, proposed, after, **detail):
        stages.append({"layer": name, "before": list(before), "proposed": list(proposed),
                       "after": list(after), "top1_before": state.top(before),
                       "top1_proposed": state.top(proposed), "top1_after": state.top(after),
                       **detail})

    for name, delta in (
            ("league_draw", np.array([stack.coordinates(changed)[0]-stack.coordinates(base)[0], 0.])),
            ("league_direction", extra),
            ("weak_state", stack.coordinates(wp)-stack.coordinates(base))):
        before = stack.probability(z)
        proposed = stack.probability(z+delta)
        if weak["admitted"]:
            z += delta
        append(name, before, proposed, stack.probability(z),
               applied=bool(weak["admitted"]), gate="admitted" if weak["admitted"] else "outside_target_gate",
               coordinate_delta=delta.tolist(), mode=wm if name == "weak_state" else None)
    raw142 = stack.probability(z)
    guard142 = state.top(base) == 1 and state.top(raw142) != 1
    base142 = list(base) if guard142 else raw142
    append("original_draw_restore_142", raw142, raw142, base142,
           restored=guard142, reason="original_top1_draw" if guard142 else "not_triggered")
    row = deepcopy(expanded)
    row.update(base=base142, original_base=base)
    total = np.zeros(2)
    for layer in ("data", "rolling"):
        before = stack.probability(stack.coordinates(base142)+total)
        if layer not in models:
            append(layer, before, before, before, applied=False, gate="disabled_for_league")
            continue
        p, mode = runtime.data.predict(row, models[layer])
        raw = (stack.probability(stack.coordinates(base142)+np.array([
            mode["draw_shift"], mode["direction_shift"]]))
            if "draw_shift" in mode else list(base142))
        delta = stack.coordinates(p)-stack.coordinates(base142)
        # Both heads use the same base142; they are not sequential model fits.
        total += delta
        append(layer, before, raw, stack.probability(stack.coordinates(base142)+total),
               model_reference_base=list(base142), layer_after_internal_guard=list(p),
               restored=bool(mode.get("guard")), mode=mode, coordinate_delta=delta.tolist())
    raw_final = stack.probability(stack.coordinates(base142)+total)
    guard_final = state.top(base) == 1 and state.top(raw_final) != 1
    final = list(base142) if guard_final else raw_final
    append("original_draw_restore_final", raw_final, raw_final, final,
           restored=guard_final, reason="original_top1_draw" if guard_final else "not_triggered")
    expected = runtime.compose(feature, weak, expanded, models)
    error = max(abs(p-q) for p, q in zip(final, expected["probabilities"]))
    if error > 1e-12:
        raise ValueError("increment_audit_recipe_conflict")
    return {"schema": SCHEMA, "stages": stages, "base140": list(base), "base142": list(base142),
            "probabilities": list(final), "maximum_probability_error": error,
            "restorations": sum(bool(s.get("restored")) for s in stages)}


def frozen_trace(base_dir, direction):
    """Rebuild the feature layers from immutable, already verified receipt inputs."""
    from domain.direction_runtime import history_rows, resolve_route
    from domain.fotmob_runtime import resolve_batch
    inputs, calculated = direction["inputs"], direction["calculated"]
    target = calculated["target"]
    clock, kickoff = parse_time(inputs["as_of"]), parse_time(target["kickoff"])
    captured = parse_time(inputs["snapshot"].get("captured_at"))
    if not clock or not captured or not captured <= clock < kickoff:
        raise ValueError("increment_audit_requires_prematch_input")
    package = runtime.resolve_route(base_dir, inputs["route"], target["league"], inputs["as_of"])
    if not all(k in package for k in ("models", "team_route", "historical_facts")):
        return {"schema": SCHEMA, "available": False, "reason": "legacy_package_missing_model_inputs"}
    repository = RevisionRepository(base_dir)
    route, _, _ = resolve_route(base_dir, package["team_route"], target["league"], as_of=inputs["as_of"])
    _, _, current = resolve_batch(repository, inputs["source"], league=target["league"],
                                  season=route["season"], as_of=inputs["as_of"])
    facts = json.loads(load_input_object(repository, package["historical_facts"]))
    facts = [f for f in facts if f["league"] == target["league"]
             and f["native_season"] != route["season"]]+current
    history = history_rows(facts, target["league"])
    context, market = calculated["state"], calculated["market_review_snapshot"]
    helper = runtime.helper_module(package)
    previous = {}
    for side in ("home", "away"):
        team = target[side+"_id"]
        ids = set(context[side]["previous_ids"])
        previous[team] = [helper.orient(r, team) for r in history if r["id"] in ids]
    weak = {"id": target["id"], "league": target["league"], "date": target["date"],
            "state": context, "market": market, "previous_games": previous,
            "admitted": market["capture_before_kickoff"],
            "weak": max(market["final"]) <= .45 and abs(market["final"][0]-market["final"][2]) <= .10}
    feature = calculated["features"]
    models = package["models"]
    weak["base"] = runtime.draw.predict(feature, models["original"], 1.)
    weak["values"] = runtime.state.state_values(weak)
    interim = runtime.compose(feature, weak, {**weak, "mask": False},
                              {k: v for k, v in models.items() if k not in ("data", "rolling")})
    expanded = deepcopy(weak)
    expanded.update(original_base=weak["base"], base=interim["base142"],
                    mask=weak["admitted"] and max(market["final"]) <= .65)
    dated = [dict(f, _day=parse_time(f["kickoff"]).astimezone(BEIJING).date().isoformat()) for f in facts]
    runtime.data.values(expanded, dated)
    runtime.rolling.add_rolling([expanded], dated, {target["id"]: target["season"]})
    trace = compose_trace(feature, weak, expanded, models)
    error = max(abs(p-q) for p, q in zip(trace["probabilities"], calculated["probabilities"]))
    if error > 1e-12:
        raise ValueError("increment_audit_frozen_probability_conflict")
    trace.update(available=True, captured_at=inputs["snapshot"]["captured_at"],
                 as_of=inputs["as_of"], target=deepcopy(target), maximum_receipt_error=error,
                 production_qualified=False)
    return trace


def candidate_audit(base_dir, projection, direction):
    """Observation attachment; unavailable legacy receipts do not invent layer evidence."""
    from domain.league_trial_delivery import receipt
    from domain.selection_decision import sha
    refs = projection["candidate_trial_refs"]
    if not all(k in direction["inputs"] for k in ("route", "source", "as_of", "identity")):
        return {"schema": SCHEMA, "available": False, "reason": "legacy_receipt_missing_model_inputs"}
    trace = frozen_trace(base_dir, direction)
    if trace.get("available") is False:
        return trace
    repository = RevisionRepository(base_dir)
    before = trace["probabilities"]
    score = receipt(repository, refs["score"], "league_score_inference_receipt")["payload"]
    trace["stages"].append({
        "layer": "selected_score", "receipt": deepcopy(refs["score"]),
        "score_projection": deepcopy(score["score_projection"])})
    if refs.get("totals"):
        totals = receipt(repository, refs["totals"], "league_totals_inference_receipt")["payload"]
        trace["stages"].append({
            "layer": "selected_totals", "receipt": deepcopy(refs["totals"]),
            "totals_projection": deepcopy(totals["totals_projection"])})
    else:
        trace["stages"].append({"layer": "selected_totals", "available": False,
                                "reason": "selected_score_mean_baseline_no_totals_receipt"})
    clean_ref = refs.get("clean_shot")
    if clean_ref:
        clean = receipt(repository, clean_ref, "league_clean_shot_inference_receipt")["payload"]
        after = clean["joint_projection"]["probabilities"]
        trace["stages"].append({"layer": "clean_shot_joint", "before": list(before), "after": list(after),
                                "receipt": deepcopy(clean_ref),
                                "score_projection": deepcopy(clean["joint_projection"]["score_projection"]),
                                "totals_projection": deepcopy(clean["joint_projection"]["totals_projection"])})
        before = after
    final = [projection["final_probabilities"][k] for k in ("home_win", "draw", "away_win")]
    mode = deepcopy(projection.get("paired_odds_adjustment") or {})
    totals_mode = mode.pop("totals_experience", None)
    joint_mode = mode.pop("joint_projection_policy", None)
    trace["stages"].append({"layer": "paired_odds", "before": list(before), "after": final,
                            "receipt": deepcopy(refs.get("paired_odds")),
                            "mode": mode})
    trace["stages"].append({"layer": "current_joint_score_totals", "policy": joint_mode,
                            "available": joint_mode is not None,
                            "reason": "frozen_joint_policy" if joint_mode else "legacy_receipt_without_joint_policy"})
    trace["stages"].append({"layer": "totals_experience", "mode": totals_mode,
                            "available": totals_mode is not None,
                            "before": list(final), "after": list(final),
                            "receipt": deepcopy(refs.get("paired_odds"))})
    trace["stages"].append({"layer": "delivered_joint_distribution",
                            "score_projection": deepcopy(projection["candidate_score_projection"]),
                            "totals_projection": deepcopy(projection["over_under"]),
                            "scope": "final_delivery_only_intermediate_matrices_not_stored"})
    trace.update(delivered_probabilities=final, model_refs=deepcopy(refs),
                 snapshot_sha256=sha(projection["market_snapshot"]),
                 logic_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    return trace
