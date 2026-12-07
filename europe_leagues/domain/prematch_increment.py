"""Prospective shadow residuals. Real inputs, prior-day learning, immutable paired scores."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import hashlib
import math
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, expit

from domain.adjustment_ledger import AdjustmentLedger, OUTCOME_KEYS
from domain.market_process import observe_process, quote_panel, process_features
from domain.prediction_evidence import BEIJING, parse_time
from domain.selection_policy import build_selection_policy, LABEL_TO_CODE
from domain.selection_solver import SelectionConstraints, solve_selection
from storage.revisions import RevisionRepository, digest

SCHEMA = "all_prematch_information_shadow_v1"
POLICY = {
    "schema": SCHEMA, "training": "same_league_strict_prior_beijing_day",
    "minimum_matches": 60, "minimum_dates": 10, "minimum_per_class": 5,
    "ridge": 1., "scale_floor": .1, "feature_clip": 3., "shrinkage": 100,
    "maximum_migration": .02, "production_qualified": False,
    "baseline_mandatory_covers_locked": True, "baseline_minimum_count_locked": True,
    "conditional_top1_locked": True, "joint_top1_locked": False,
    "sampling": "first_frozen_record_per_target_and_window",
    "windows": {"T60": [50, 60], "T30": [20, 30], "T10": [5, 15]},
    "minimum_nonzero_validation": 50, "minimum_validation_dates": 20,
    "bootstrap_seed": 20261107, "bootstrap_replicates": 10000,
    "acceptance": "NLL_CI_upper<0;Brier,Top1,Top2,coverage,cost_not_worse",
    "hyperparameter_search": False,
}
MODULES = ("market_process", "jingcai_presale", "jingcai_postsale",
           "confirmed_lineup", "injury_observations", "formation",
           "cross_competition_load", "conditional_cover", "favorite_qualification",
           "international_return_load", "favorite_data_anomaly")


def is_jingcai(name):
    # Native Okooo company 2 is displayed as 竞**方 in captured current pages.
    return ("竞彩" in name or name == "竞**方" or
            name.casefold() in ("okooo:2", "jingcai", "china sports lottery"))


def window(kickoff, clock):
    minutes = (parse_time(kickoff) - parse_time(clock)).total_seconds()/60
    for name, (lo, hi) in POLICY["windows"].items():
        if lo <= minutes <= hi:
            return name
    return "early" if minutes > 60 else "other_prematch"


def policy_version():
    # Different executable feature/model versions cannot silently share training.
    return digest({"policy": POLICY,
        "sales_capture": (Path(__file__).parents[1]/"collectors/jingcai_sales.py").read_text(),
        "code": {
        name: Path(__file__).with_name(name+".py").read_text()
        for name in ("prematch_increment", "prematch_information", "market_process",
                     "selection_policy", "selection_solver", "international_return", "favorite_anomaly")},
        "international_capture": (Path(__file__).parents[1]/"collectors/fotmob_international.py").read_text()})


def validate_sources(sources, directory, *, cutoff):
    """Recheck preserved bytes and actual acquisition times before scores or learning."""
    for source in sources:
        captured = parse_time(source.get("captured_at"))
        if not captured or captured >= cutoff:
            raise ValueError("shadow_source_at_or_after_cutoff")
        if source.get("raw_file"):
            root = Path(directory).resolve()
            path = (root/source["raw_file"]).resolve()
            if not path.is_relative_to(root):
                raise ValueError("shadow_raw_path_conflict")
            raw = gzip.decompress(path.read_bytes())
            if hashlib.sha256(raw).hexdigest() != source["sha256"]:
                raise ValueError("shadow_raw_evidence_hash_conflict")


def baseline_key(projection):
    refs = projection["candidate_trial_refs"]
    return digest({k: refs.get(k) for k in ("direction", "score", "totals", "clean_shot", "paired_odds")})


def feature_bundle(snapshot, target, context, process):
    """Unavailable is None; provider absence observations are never definite injuries."""
    groups = {name: {"available": False, "reason": "missing_evidence", "values": None}
              for name in MODULES}
    ordinary_points = deepcopy(process.get("points") or [])
    for point in ordinary_points:
        point["panels"]["欧赔"] = {n: v for n, v in point["panels"]["欧赔"].items()
            if not is_jingcai(n)}
    ordinary = process_features(ordinary_points)
    if process.get("available") and ordinary["available"]:
        f = ordinary["features"]
        values = list(f["velocity_pp_per_hour"])
        optional = [f["home_max_drawdown_pp"], f["away_max_drawdown_pp"],
                    f["company_dispersion_mean_pp"], f["company_dispersion_min_pp"]]
        # Known zero after prior-only centering plus explicit missing masks.
        values += [v if v is not None else 0. for v in optional]
        values += [float(v is None) for v in optional]
        first, last = ordinary_points[0], ordinary_points[-1]
        for market in ("亚值", "大小球"):
            names = ordinary["common_companies"][market]
            values += [float(np.mean([last["panels"][market][n]["line"] -
                                     first["panels"][market][n]["line"] for n in names])),
                       float(np.mean([last["panels"][market][n]["probabilities"][0] -
                                     first["panels"][market][n]["probabilities"][0] for n in names]))]
        names = ordinary["common_companies"]["欧赔"]
        values.append(float(np.mean([sum(1/p for p in last["panels"]["欧赔"][n]["prices"]) -
                                     sum(1/p for p in first["panels"]["欧赔"][n]["prices"])
                                     for n in names])))
        groups["market_process"] = {"available": True, "reason": "real_multi_point_three_markets",
                                    "values": values, "missing_masks": [v is None for v in optional]}
    else:
        groups["market_process"]["reason"] = process.get("reason") if not process.get("available") else ordinary["reason"]
    panel, _ = quote_panel(snapshot)
    euro = panel["欧赔"]
    official = [n for n in euro if is_jingcai(n)]
    other = [n for n in euro if n not in official]
    sale = context.get("jingcai_sales") or snapshot.get("jingcai_sales") or {}
    stopped = parse_time(sale.get("stopped_at"))
    clock = parse_time(process["as_of"])
    phase = "unknown"
    if (sale.get("verified") is True and sale.get("source") and
            parse_time(sale.get("captured_at")) and parse_time(sale["captured_at"]) <= clock
            and str(sale.get("match_id")) == str(snapshot.get("match_id"))):
        phase = "postsale" if stopped and stopped <= clock else (
            "presale" if sale.get("status") == "on_sale" and not stopped else "unknown")
    jc = {"phase": phase, "sales_evidence": deepcopy(sale), "available": False,
          "reason": (sale.get("reason") or "actual_sales_phase_unverified") if sale.get("verified") is False else
                    "actual_sales_phase_unverified", "last_observed_quote": None}
    # Stop-time anchor must have been actually seen before stop, not fabricated from current price.
    points = process.get("points") or []
    if len(official) == 1 and other:
        name = official[0]
        jc["last_observed_quote"] = {"company": name, **deepcopy(euro[name]),
                                    "captured_at": snapshot.get("captured_at"),
                                    "proven_stop_final": False}
        anchor = euro[name]["probabilities"]
        if phase == "postsale":
            prior = [p for p in points if parse_time(p["captured_at"]) <= stopped
                     and name in p["panels"]["欧赔"]]
            if prior:
                observed = prior[-1]
                anchor = observed["panels"]["欧赔"][name]["probabilities"]
                jc["anchor"] = {**deepcopy(observed["panels"]["欧赔"][name]),
                                "captured_at": observed["captured_at"],
                                "proven_stop_final": False}
            else:
                phase = "unknown"
                jc["reason"] = "no_observed_pre_stop_anchor"
        if phase != "unknown":
            market = np.mean([euro[n]["probabilities"] for n in other], axis=0)
            current = [float(a-b) for a, b in zip(anchor, market)]
            path = [p for p in points if name in p["panels"]["欧赔"] and
                    all(n in p["panels"]["欧赔"] for n in other) and
                    (parse_time(p["captured_at"]) >= stopped if phase == "postsale" else
                     not stopped or parse_time(p["captured_at"]) < stopped)]
            velocity, change, elapsed = [0.]*3, [0.]*3, 0.
            path_available = len(path) >= 2
            residuals = []
            for point in path:
                quotes = point["panels"]["欧赔"]
                official_p = anchor if phase == "postsale" else quotes[name]["probabilities"]
                market_p = np.mean([quotes[n]["probabilities"] for n in other], axis=0)
                residuals.append([float(a-b) for a, b in zip(official_p, market_p)])
            if path_available:
                elapsed = (parse_time(path[-1]["captured_at"]) -
                           parse_time(path[0]["captured_at"])).total_seconds()/3600
                path_available = elapsed > 0
                if path_available:
                    change = [a-b for a, b in zip(residuals[-1], residuals[0])]
                    velocity = [v/elapsed for v in change]
            groups["jingcai_"+phase] = {"available": True, "reason": "verified_sales_phase",
                "values": current+change+velocity+[float(not path_available), elapsed],
                "path_available": path_available, "fixed_other_companies": other,
                "path_residuals": residuals, "path_points": len(path)}
            jc.update(available=True, phase=phase, reason="verified_sales_phase",
                      movement_contributor="other_companies_only" if phase == "postsale" else "both_panels")
    native = context.get("match_context") or {}
    for name in ("confirmed_lineup", "formation"):
        groups[name]["reason"] = native.get("lineup_reason") or "missing_native_lineup"
    for name in ("jingcai_presale", "jingcai_postsale"):
        if not groups[name]["available"]:
            groups[name]["reason"] = jc["reason"]
    for name in ("conditional_cover", "favorite_qualification"):
        groups[name]["reason"] = "no_unambiguous_jingcai_and_other_company_panel"
    teams = native.get("teams") or {}
    if native.get("identity_verified") and all(side in teams for side in ("home", "away")):
        captured = parse_time(native.get("captured_at"))
        valid = bool(captured and captured <= clock < parse_time(target["kickoff"]))
        if valid and all(teams[s].get("absences_available") for s in ("home", "away")):
            counts = []
            for side in ("home", "away"):
                absent = teams[side]["unavailable_observations"]
                counts += [len(absent), sum("doubt" in str(p.get("provider_status")).lower() for p in absent),
                           sum("training" in str(p.get("provider_status")).lower() for p in absent)]
            groups["injury_observations"] = {
                "available": True, "reason": "provider_status_counts_not_definite_absences", "values": counts}
        if valid and native.get("confirmed_xi_available"):
            ids = [teams[s]["starter_ids"] for s in ("home", "away")]
            previous = context.get("previous_confirmed_xi") or {}
            if all(previous.get(s) for s in ("home", "away")):
                groups["confirmed_lineup"] = {
                    "available": True, "reason": "confirmed_xi_changes_from_strict_prior_day",
                    "values": [len(set(x)-set(previous[s])) for s, x in zip(("home", "away"), ids)]}
            else:
                groups["confirmed_lineup"]["reason"] = "no_prior_day_confirmed_player_ids"
            formations = [teams[s].get("formation_observed") for s in ("home", "away")]
            try:
                parts = [[int(v) for v in str(f).split("-")] for f in formations]
                if all(len(p) >= 3 and sum(p) == 10 for p in parts):
                    groups["formation"] = {"available": True, "reason": "confirmed_team_formation",
                        "values": [v for p in parts for v in (p[0], p[1], sum(p[2:]))]}
            except ValueError:
                pass
    from domain.prematch_context import cross_competition_load
    from domain.international_return import observe as international_observe
    international = international_observe(context, target, as_of=process["as_of"])
    groups["international_return_load"] = international
    load = cross_competition_load(context.get("schedule_bundle"),
        dict(target, team_id_namespace="fotmob"), as_of=process["as_of"])
    if load.get("available"):
        sides = [load["features"][s] for s in ("home", "away")]
        rest = [s["days_since_previous_kickoff"] for s in sides]
        if all(r is not None for r in rest):
            groups["cross_competition_load"] = {"available": True, "reason": "covered_prior_day_schedule",
                "values": [sides[0]["fixtures_7d"]-sides[1]["fixtures_7d"],
                           math.log1p(min(rest[0], 14))-math.log1p(min(rest[1], 14))]}
    p = [target["baseline"][k] for k in OUTCOME_KEYS]
    top = int(np.argmax(p))
    a, b = (0, 2) if top == 1 else (1, 2 if top == 0 else 0)
    if len(official) == 1 and other:
        market = np.mean([euro[n]["probabilities"] for n in other], axis=0)
        jp = euro[official[0]]["probabilities"]
        dispersion = np.std([euro[n]["probabilities"] for n in other], axis=0)
        groups["conditional_cover"] = {"available": True, "reason": "real_current_company_residuals",
            "values": [math.log(market[a]/market[b])-math.log(p[a]/p[b]),
                       math.log(jp[a]/jp[b])-math.log(market[a]/market[b]), float(dispersion[a])],
            "alternatives": [a, b], "top": top}
        groups["favorite_qualification"] = {"available": True, "reason": "real_current_company_residuals",
            "values": [float(market[top]-p[top]), float(jp[top]-market[top]), float(dispersion[top])],
            "top": top}
    # Keep native XI/status/formation raw observations, even when rotation history is missing.
    return {"groups": groups, "jingcai": jc, "context": deepcopy(context), "process": process,
            "top": top, "alternatives": [a, b]}


def train(rows, current, name):
    """Fixed residual fit, explicitly gated; no old research labels or target-day rows."""
    target = current["target"]
    admitted = []
    for r in rows:
        p = r["payload"]
        if (p["policy_version"] != current["policy_version"]
                or p["baseline_version"] != current["baseline_version"]
                or p["target"]["league"] != target["league"]
                or p["target"]["date"] >= target["date"] or p["target"]["id"] == target["id"]
                or p["window"] != current["window"] or not p["features"]["groups"][name]["available"]):
            continue
        admitted.append(p)
    # One target in each fold regardless of the number of capture points.
    prior = {}
    for p in sorted(admitted, key=lambda p: p["frozen_at"]):
        prior.setdefault(p["target"]["id"], p)
    data = list(prior.values())
    conditional = name == "conditional_cover"
    binary = name in ("conditional_cover", "favorite_qualification")
    if conditional:
        data = [p for p in data if p["label"] != p["features"]["top"]]
    labels = [int(p["label"] == (p["features"]["alternatives"][0] if conditional
                                else p["features"]["top"])) if binary else p["label"] for p in data]
    counts = Counter(labels)
    diag = {"trained": False, "training_ids": [p["target"]["id"] for p in data],
            "training_dates": sorted({p["target"]["date"] for p in data}),
            "class_counts": dict(counts), "reason": "prior_day_training_coldstart"}
    if (len(prior) < POLICY["minimum_matches"] or len(data) < (8 if conditional else 60)
            or len(diag["training_dates"]) < POLICY["minimum_dates"]
            or any(counts[i] < (3 if binary else POLICY["minimum_per_class"])
                   for i in range(2 if binary else 3))):
        return diag
    raw = np.array([p["features"]["groups"][name]["values"] for p in data], dtype=float)
    mean, scale = raw.mean(0), np.maximum(raw.std(0), POLICY["scale_floor"])
    x = np.clip((raw-mean)/scale, -3, 3)
    now_x = np.clip((np.array(current["features"]["groups"][name]["values"])-mean)/scale, -3, 3)
    bases = np.array([[p["baseline"][k] for k in OUTCOME_KEYS] for p in data])
    y = np.array(labels)
    if binary:
        offsets = []
        for p in data:
            probs = p["baseline"]
            top, (a, b) = p["features"]["top"], p["features"]["alternatives"]
            offsets.append(math.log(probs[OUTCOME_KEYS[a]]/probs[OUTCOME_KEYS[b]]) if conditional
                           else math.log(probs[OUTCOME_KEYS[top]]/(1-probs[OUTCOME_KEYS[top]])))
        def objective(w):
            z = np.array(offsets)+x@w
            return float(np.mean(np.logaddexp(0, z)-y*z)+np.sum(w*w)/2), (
                x.T@(expit(z)-y)/len(y)+w)
        shape = (x.shape[1],)
    else:
        offsets = np.log(bases)
        onehot = np.eye(3)[y]
        def objective(weights):
            w = weights.reshape(x.shape[1], 3)
            logits = offsets+x@w
            probabilities = softmax(logits, axis=1)
            loss = -np.mean(np.log(np.maximum(probabilities[np.arange(len(y)), y], 1e-15)))+np.sum(w*w)/2
            return float(loss), (x.T@(probabilities-onehot)/len(y)+w).ravel()
        shape = (x.shape[1], 3)
    solved = minimize(objective, np.zeros(np.prod(shape)), jac=True, method="L-BFGS-B",
                      options={"maxiter": 600, "gtol": 1e-9, "ftol": 1e-15})
    gradient = float(max(abs(objective(solved.x)[1])))
    if not np.isfinite(solved.fun) or gradient > 1e-6:
        return {**diag, "reason": "optimizer_not_converged", "maximum_gradient": gradient}
    return {**diag, "trained": True, "reason": "prior_day_fitted_shadow",
            "mean": mean.tolist(), "scale": scale.tolist(), "weights": solved.x.reshape(shape).tolist(),
            "residual": (now_x@solved.x.reshape(shape)*len(data)/(len(data)+100)).tolist(),
            "maximum_gradient": gradient}


def candidate_probabilities(current, name, model):
    base = np.array([current["baseline"][k] for k in OUTCOME_KEYS])
    if not model["trained"]:
        return dict(current["baseline"])
    top, (a, b) = current["features"]["top"], current["features"]["alternatives"]
    if name == "conditional_cover":
        q = expit(math.log(base[a]/base[b])+model["residual"])
        delta = (base[a]+base[b])*q-base[a]
        delta = max(max(-.02, base[b]-base[top]+1e-12),
                    min(min(.02, base[top]-base[a]-1e-12), delta))
        p = base.copy()
        p[a] += delta
        p[b] -= delta
    elif name == "favorite_qualification":
        q = expit(math.log(base[top]/(1-base[top]))+model["residual"])
        ratios = base[[a, b]]/(1-base[top])
        q = max(max(ratios)/(1+max(ratios))+1e-12, min(base[top]+.02, max(base[top]-.02, q)))
        p = base.copy()
        p[top], p[a], p[b] = q, (1-q)*ratios[0], (1-q)*ratios[1]
    else:
        p = softmax(np.log(base)+np.array(model["residual"]))
    difference = p-base
    if max(abs(difference)) > .02:
        p = base+difference*.02/max(abs(difference))
    return dict(zip(OUTCOME_KEYS, map(float, p)))


def guarded_selection(projection, probabilities):
    view = deepcopy(projection)
    view.update(prediction_blocked=False, final_probabilities=probabilities)
    proposal = build_selection_policy(view)
    original = projection["selection_policy"]["selection_constraints"]
    new = proposal["selection_constraints"]
    mandatory = tuple(dict.fromkeys(original["mandatory_labels"]+new["mandatory_labels"]))
    solved = solve_selection(SelectionConstraints(
        minimum_count=max(original["minimum_count"], new["minimum_count"]),
        maximum_count=3, mandatory_labels=mandatory,
        ranking=tuple(dict.fromkeys(proposal["selections"]+list(mandatory)))))
    if solved["status"] != "complete":
        raise ValueError("shadow_selection_constraint_conflict")
    return {"selection_codes": [LABEL_TO_CODE[s] for s in solved["selections"]],
            "mandatory_labels": list(mandatory), "baseline_constraints": deepcopy(original),
            "proposed_policy": proposal}


def freeze(base_dir, projection, direction, context, *, clock=None):
    """Pair at this real inference clock; baseline receipt retains its original earlier clock."""
    from domain.selection_decision import verified
    from domain.market_quality import assess_full_real_market
    verified(projection)
    clock = clock or datetime.now(timezone.utc).isoformat()
    target = deepcopy(direction["calculated"]["target"])
    snapshot = projection["market_snapshot"]
    if (not parse_time(snapshot["captured_at"]) <= parse_time(direction["inputs"]["as_of"])
            <= parse_time(clock) < parse_time(target["kickoff"])
            or not assess_full_real_market(snapshot)["passed"]):
        raise ValueError("shadow_capture_inference_or_three_market_gate")
    repository = RevisionRepository(base_dir)
    target["baseline"] = deepcopy(projection["final_probabilities"])
    if context.get("sources"):
        validate_sources(context["sources"], context["evidence_directory"], cutoff=parse_time(clock))
    from domain.international_return import validate as validate_international
    validate_international(context, target)
    process_target = {**target, "market_snapshot": snapshot}
    process = observe_process(repository, process_target, as_of=clock)
    features = feature_bundle(snapshot, target, context, process)
    from domain.favorite_anomaly import observe as observe_anomaly
    anomaly = observe_anomaly(base_dir, projection, records=repository.list_records("prematch_increment_inference"))
    primary, form = anomaly.get("primary_quote") or {}, anomaly.get("club_form") or {}
    available = anomaly["available"] and form.get("available") is True
    features["groups"]["favorite_data_anomaly"] = {
        "available": available, "reason": anomaly["reason"], "values": (
            [primary["price_gap"], primary["win_but_lose_handicap_probability"],
             primary["conditional_win_but_lose_handicap"], form["xgd_change"],
             form["attack_change"], form["recent_mean_goal_margin"]] if available else None)}
    body = {"schema": SCHEMA, "target": target, "baseline": target.pop("baseline"),
            "baseline_as_of": direction["inputs"]["as_of"], "inference_at": clock,
            "baseline_key": baseline_key(projection),
            "baseline_refs": deepcopy(projection["candidate_trial_refs"]),
            "baseline_version": digest({k: v for k, v in projection["candidate_trial_refs"].items()
                                       if k == "authorization"}),
            "policy_version": policy_version(), "policy": POLICY,
            "window": window(target["kickoff"], clock), "features": features,
            "baseline_selection": deepcopy(projection["selection_policy"]),
            "snapshot_sha256": digest(snapshot), "market_snapshot": deepcopy(snapshot), "candidates": {},
            "production_qualified": False, "formal_probabilities_changed": False,
            "favorite_data_anomaly": anomaly}
    prior_latest = {}
    for r in repository.list_records("prematch_increment_scored"):
        if parse_time(r["recorded_at"]) <= parse_time(clock):
            prior_latest[r["entity"]] = r
    prior = list(prior_latest.values())
    ledger = AdjustmentLedger(body["baseline"], migration_budget=.02)
    for name in MODULES:
        group = features["groups"][name]
        model = train(prior, body, name) if group["available"] else {
            "trained": False, "reason": group["reason"], "training_ids": [], "training_dates": []}
        probabilities = candidate_probabilities(body, name, model)
        row = {"probabilities": probabilities, "model": model,
               "model_consumed": model["trained"], "features_available": group["available"],
               "probability_adjustment_applied": any(
                   abs(probabilities[k] - body["baseline"][k]) > 1e-12 for k in OUTCOME_KEYS),
               "selection": guarded_selection(projection, probabilities)}
        body["candidates"][name] = row
        if model["trained"]:
            # Conditional alternatives and favorite qualification are independent diagnostic arms.
            # Their overlapping market source is not counted twice in the joint residual.
            if name not in ("conditional_cover", "favorite_qualification", "favorite_data_anomaly"):
                increment = {k: ledger.current[k]+probabilities[k]-body["baseline"][k] for k in OUTCOME_KEYS}
                ledger.apply(stage=name, candidate=increment, source_group=name,
                             evidence=model["training_ids"], allow_flip=True)
    combined = dict(ledger.current) if ledger.entries else deepcopy(body["baseline"])
    ledger_snapshot = ledger.snapshot(exact=True)
    if not ledger.entries:
        ledger_snapshot.update(baseline=deepcopy(combined), final=deepcopy(combined))
    body["candidates"]["combined"] = {
        "probabilities": combined, "model_consumed": bool(ledger.entries),
        "probability_adjustment_applied": any(
            abs(combined[k] - body["baseline"][k]) > 1e-12 for k in OUTCOME_KEYS),
        "selection": guarded_selection(projection, combined), "ledger": ledger_snapshot}
    from domain.international_return import risk, protect
    body["international_return_risk"] = risk(projection, features["groups"]["international_return_load"])
    body["risk_guarded_selection"] = protect(projection["selection_policy"],
        projection["final_probabilities"], body["international_return_risk"])
    body["frozen_at"] = datetime.now(timezone.utc).isoformat()
    if not parse_time(clock) <= parse_time(body["frozen_at"]) < parse_time(target["kickoff"]):
        raise ValueError("shadow_freeze_at_or_after_kickoff")
    return repository.append("prematch_increment_inference", body["baseline_key"], body)


def attach(base_dir, projection):
    """Pure read/replay on rendering. Client shadow fields are never trusted."""
    rows = RevisionRepository(base_dir).history("prematch_increment_inference", baseline_key(projection))
    if rows:
        row = rows[-1]
        body = row["payload"]
        if (digest(projection["market_snapshot"]) != body["snapshot_sha256"]
                or projection["final_probabilities"] != body["baseline"]
                or baseline_key(projection) != body["baseline_key"]):
            raise ValueError("shadow_baseline_binding_conflict")
        projection["new_information_shadow"] = {
            "reference": {k: row[k] for k in ("record_id", "payload_hash")},
            **deepcopy(body), "status": "frozen_paired_candidate",
            "validation": "awaiting_results_or_sufficient_prospective_samples"}
        if body.get("international_return_risk", {}).get("triggered"):
            projection["selection_policy"] = deepcopy(body["risk_guarded_selection"])
    return projection


def metrics(probabilities, selection, label):
    p = [probabilities[k] for k in OUTCOME_KEYS]
    ranking = sorted(range(3), key=lambda i: p[i], reverse=True)
    codes = selection["selection_codes"]
    return {"nll": -math.log(max(p[label], 1e-15)),
            "brier": sum((v-int(i == label))**2 for i, v in enumerate(p)),
            "hit": int(ranking[0] == label), "top2": int(label in ranking[:2]),
            "coverage": int(("3", "1", "0")[label] in codes), "cost": len(codes)}


def review(base_dir, *, refresh_results=False, as_of=None):
    """Automatic immutable result binding and paired scores; no fitting or promotion."""
    from domain.fotmob_runtime import resolve_batch, reference
    repository = RevisionRepository(base_dir)
    clock = as_of or datetime.now(timezone.utc).isoformat()
    all_rows = repository.list_records("prematch_increment_inference")
    chosen = {}
    for r in sorted(all_rows, key=lambda r: r["recorded_at"]):
        b = r["payload"]
        chosen.setdefault((b["target"]["id"], b["window"], b["policy_version"]), r)
    # Optional network refresh is used by the scheduler, never by rendering.
    if refresh_results:
        from domain.prematch_information import capture_results
        capture_results(base_dir, list(chosen.values()))
        if as_of is None:
            clock = datetime.now(timezone.utc).isoformat()
    batches, waiting, failures = {}, [], []
    for r in chosen.values():
        b, target = r["payload"], r["payload"]["target"]
        try:
            snapshot = b["market_snapshot"]
            kickoff = parse_time(target["kickoff"])
            if (digest(snapshot) != b["snapshot_sha256"] or not
                    parse_time(snapshot["captured_at"]) <= parse_time(b["baseline_as_of"])
                    <= parse_time(b["inference_at"]) <= parse_time(b["frozen_at"])
                    <= parse_time(r["recorded_at"]) < kickoff
                    or target["date"] != kickoff.astimezone(BEIJING).date().isoformat()
                    or b["window"] != window(kickoff, b["inference_at"])):
                raise ValueError("shadow_input_or_inference_time_conflict")
            context = b["features"]["context"]
            if context.get("sources"):
                validate_sources(context["sources"], context["evidence_directory"],
                                 cutoff=parse_time(b["inference_at"]))
        except (ValueError, KeyError, TypeError, OSError, EOFError) as exc:
            failures.append({"target": target["id"], "reason": str(exc)})
            continue
        if parse_time(clock) <= kickoff:
            waiting.append(target["id"])
            continue
        from domain.freeze_scoring import resolve_result, result_qualification
        try:
            resolved = resolve_result(repository, target, as_of=clock)
        except (ValueError, KeyError, TypeError, OSError, EOFError) as exc:
            failures.append({"target": target["id"], "reason": str(exc)})
            continue
        if resolved is None:
            waiting.append(target["id"])
            continue
        ref, fact = resolved
        if not fact or fact["status"] != "finished":
            waiting.append(target["id"])
            continue
        if (parse_time(fact["kickoff"]) != parse_time(target["kickoff"])
                or [fact["teams"][s]["team_id"] for s in ("home", "away")] !=
                   [target["home_id"], target["away_id"]]
                or not parse_time(b["frozen_at"]) < parse_time(fact["kickoff"]) < parse_time(clock)):
            failures.append({"target": target["id"], "reason": "result_identity_or_time_conflict"})
            continue
        h, a = fact["score"]["home"], fact["score"]["away"]
        label = 0 if h > a else 1 if h == a else 2
        scored = {**deepcopy(b), "label": label, "result_reference": ref,
                  "result_fact": fact, "inference_reference": {k: r[k] for k in ("record_id", "payload_hash")},
                  "metrics": {"baseline": metrics(b["baseline"], b["baseline_selection"], label),
                      **{name: metrics(c["probabilities"], c["selection"], label)
                         for name, c in b["candidates"].items()}},
                  "score_period": fact.get("score_period", "provider_unspecified"),
                  "result_qualification": result_qualification(
                      fact.get("score_period", "provider_unspecified"))}
        if b.get("risk_guarded_selection"):
            scored["international_return_guard_metrics"] = metrics(
                b["baseline"], b["risk_guarded_selection"], label)
        if b.get("favorite_data_anomaly"):
            from domain.favorite_anomaly import score_observation
            scored["favorite_data_anomaly_metrics"] = score_observation(b["favorite_data_anomaly"], h, a)
        # Result revisions stay visible; duplicates are not extra statistical observations.
        repository.append("prematch_increment_scored", r["record_id"], scored)
    result = {"schema": SCHEMA, "evaluated_at": clock, "frozen_targets": len(chosen),
            "waiting": sorted(set(waiting)), "failures": failures,
            "production_qualified": False, "accuracy_improvement_claimed": False}
    from storage._jsonio import atomic_write_json
    atomic_write_json(Path(base_dir)/".okooo-scraper/runtime/prematch_information_validation.json",
                      {"review": result, "validation": report(base_dir)})
    return result


def report(base_dir):
    """Separate league/window/version denominators, including missing and coldstart arms."""
    repository = RevisionRepository(base_dir)
    latest = {}
    for r in repository.list_records("prematch_increment_scored"):
        latest[r["entity"]] = r
    cohorts = {}
    for r in latest.values():
        b = r["payload"]
        key = ":".join((b["target"]["league"], b["window"], b["policy_version"], b["baseline_version"]))
        cohorts.setdefault(key, []).append(b)
    output = {}
    for key, rows in cohorts.items():
        summary = {}
        # Historical frozen cohorts retain their recorded module set.
        for name in rows[0]["candidates"]:
            delta = [{m: r["metrics"][name][m]-r["metrics"]["baseline"][m]
                      for m in r["metrics"]["baseline"]} for r in rows]
            dates = sorted({r["target"]["date"] for r in rows})
            nonzero = [r for r in rows if r["candidates"][name]["probability_adjustment_applied"]]
            ci = None
            if len(dates) >= 2:
                totals = np.array([sum(d["nll"] for r, d in zip(rows, delta) if r["target"]["date"] == day)
                                   for day in dates])
                ns = np.array([sum(r["target"]["date"] == day for r in rows) for day in dates])
                sample = np.random.default_rng(20261107).integers(0, len(dates), (10000, len(dates)))
                ci = np.quantile(totals[sample].sum(1)/ns[sample].sum(1), [.025, .975]).tolist()
            changes = {m: sum(d[m] for d in delta)/len(delta) for m in delta[0]}
            passed = (len(nonzero) >= 50 and len({r["target"]["date"] for r in nonzero}) >= 20
                      and ci is not None and ci[1] < 0 and changes["brier"] <= 0
                      and all(changes[m] >= 0 for m in ("hit", "top2", "coverage")) and changes["cost"] <= 0)
            summary[name] = {"paired_n": len(rows), "nonzero_n": len(nonzero),
                "coldstart_or_missing_n": sum(not r["candidates"][name]["model_consumed"] for r in rows),
                "dates": dates, "mean_candidate_minus_baseline": changes, "nll_date_cluster_95_ci": ci,
                "prospective_validation_passed": passed, "production_qualified": False}
        output[key] = summary
        guarded = [r for r in rows if r.get("international_return_guard_metrics")]
        if guarded:
            summary["international_return_guard"] = {
                "paired_n": len(guarded),
                "triggered_n": sum(r["international_return_risk"]["triggered"] for r in guarded),
                "mean_guard_minus_baseline": {m: sum(
                    r["international_return_guard_metrics"][m]-r["metrics"]["baseline"][m]
                    for r in guarded)/len(guarded) for m in ("coverage", "cost")},
                "probabilities_changed": False, "production_qualified": False}
        diagnosed = [r["favorite_data_anomaly_metrics"] for r in rows if r.get("favorite_data_anomaly_metrics")]
        if diagnosed:
            summary["favorite_data_anomaly_validation"] = {
                "paired_n": len(diagnosed),
                "mean_handicap_brier": sum(r["handicap_brier"] for r in diagnosed)/len(diagnosed),
                "mean_win_but_lose_brier": sum(r["win_but_lose_brier"] for r in diagnosed)/len(diagnosed),
                "actual_settlements": dict(Counter(r["actual_settlement"]["label"] for r in diagnosed)),
                "signals": {name: {"triggered_n": sum(r["signals"][name] for r in diagnosed),
                    "settlements": dict(Counter(r["actual_settlement"]["label"] for r in diagnosed if r["signals"][name]))}
                    for name in ("pricing_tension", "form_price_conflict", "win_cover_divergence", "joint_signal")},
                "national_causality_verified": False, "production_qualified": False}
    return {"schema": SCHEMA, "cohorts": output, "production_qualified": False}
