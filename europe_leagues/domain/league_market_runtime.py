"""用户选择的固定联赛组合执行路由；候选资格与正式发布资格分离。"""
import copy
from datetime import datetime
import hashlib
import importlib.util
import json
import math
from pathlib import Path

import numpy as np
from requests import RequestException
from runtime.prediction_progress import stage

from domain.prediction_evidence import BEIJING, parse_time
from storage.revisions import RevisionRepository, digest
from storage.input_objects import load_input_object, store_input_object
from scripts.research import research_market_draw_refinement as draw
from scripts.research import research_market_draw_history_expansion as history_draw
from scripts.research import research_market_conditional_direction as direction
from scripts.research import research_weak_movement_state as state
from scripts.research import research_weak_movement_focus as focused
from scripts.research import research_league_increment_stack as stack
from scripts.research import research_league_data_increment as data
from scripts.research import research_league_rolling_state as rolling
from scripts.research.research_league_data_routes import RECOMMENDED

SCHEMA = "fixed_league_market_143_candidate_v1"


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def reference(row):
    return {k: row[k] for k in ("record_id", "payload_hash")}


def source_rows(work):
    market = read(work / "fotmob_market_score_verified_2026-11-02/training_rows.json")
    for row in market:
        row["arms"] = {"market_power": row["market_prior"]}
    return {
        "market": market,
        "native": read(work / "fotmob_direction_training_2026-11-02/training_rows.json"),
        "weak": state.inputs(work)[0],
        "data": read(work / "league_new_data_increment_2026-11-02/input_rows.json"),
        "rolling": read(work / "league_rolling_state_increment_2026-11-02/input_rows.json"),
    }


def fit_models(rows, league, cutoff, alternate=False):
    past = {name: [r for r in queue if r["league"] == league and r["date"] < cutoff]
            for name, queue in rows.items()}
    models = {
        "original": draw.fit(past["market"], "original", alternate),
        "weak": (focused if league == "la_liga" else state).fit(
            past["weak"], league, (focused if league == "la_liga" else state).SPECS[stack.WEAK[league][1]],
            alternate),
        "training_ids": {name: [r["id"] for r in queue] for name, queue in past.items()},
        "maximum_training_date": max(r["date"] for queue in past.values() for r in queue),
        "cutoff": cutoff,
    }
    if league == "bundesliga":
        from domain.direction_training import fit
        models["history_draw"] = history_draw.fit(past["native"], 1., alternate)
        models["xg"] = fit(past["native"], league=league, cutoff=cutoff)
    else:
        family = stack.DRAW[league][1].rsplit("_a", 1)[0]
        models["league_draw"] = draw.fit(past["market"], family, alternate)
    if league == "ligue_1":
        models["direction"] = direction.fit(past["market"], "combined", alternate)
    for layer in ("data", "rolling"):
        arm = RECOMMENDED[layer].get(league)
        if arm:
            module = data if layer == "data" else rolling
            spec = module.SPECS[arm]
            models[layer] = {kind: state.head(past[layer], module.GROUPS[spec["family"]][kind],
                                             spec["ridge"], kind, alternate)
                             for kind in ("direction", "draw")}
    return models


def compose(feature_row, weak_row, data_row, models):
    """精确复用143组合的坐标增量、目标门与原平局保护。"""
    league = feature_row["league"]
    base = draw.predict(feature_row, models["original"], 1.)
    if league == "bundesliga":
        from domain.direction_training import probabilities
        changed_draw = history_draw.probability(feature_row, models["history_draw"], .25, base)
        market = feature_row["arms"]["market_power"]
        native = probabilities(models["xg"], feature_row["direction_features"][:12])
        blended = [.9*p+.1*q for p, q in zip(market, native)]
        extra = stack.coordinates(blended)-stack.coordinates(market)
    else:
        alpha = .5 if league == "premier_league" else 1.
        changed_draw = draw.predict(feature_row, models["league_draw"], alpha)
        extra = np.zeros(2)
    if league == "ligue_1":
        extra = stack.coordinates(direction.predict(
            feature_row, models["direction"], 1., base))-stack.coordinates(base)
    weak_row = copy.deepcopy(weak_row)
    weak_row["base"] = base
    weak_probability, weak_mode = state.predict(weak_row, models["weak"])
    z = stack.coordinates(base)
    if weak_row["admitted"]:
        z += np.array([stack.coordinates(changed_draw)[0]-stack.coordinates(base)[0], 0.])
        z += extra + stack.coordinates(weak_probability)-stack.coordinates(base)
    base142 = stack.probability(z)
    if state.top(base) == 1 and state.top(base142) != 1:
        base142 = list(base)
    row = copy.deepcopy(data_row)
    row.update(base=base142, original_base=base)
    total = np.zeros(2)
    modes = {}
    for layer in ("data", "rolling"):
        if layer in models:
            p, mode = data.predict(row, models[layer])
            total += stack.coordinates(p)-stack.coordinates(base142)
            modes[layer] = mode
    result = stack.probability(stack.coordinates(base142)+total)
    if state.top(base) == 1 and state.top(result) != 1:
        result = list(base142)
    return {"probabilities": result, "market_probability": feature_row["arms"]["market_power"],
            "base140": base, "base142": base142, "weak_mode": weak_mode, "data_modes": modes}


def verify_historical(base_dir, rows):
    """验证执行配方与已核验257场逐日OOF完全一致，不把最终模型用于历史。"""
    work = Path(base_dir).parent
    targets = read(work / "league_data_routes_verified_2026-11-02/predictions.json")
    weak = {r["id"]: r for r in rows["weak"]}
    data_index = {r["id"]: r for r in rows["rolling"]}
    market = {r["id"]: r for r in rows["market"]}
    maximum = 0.
    folds = {}
    for target in targets:
        key = target["league"], target["date"]
        if key not in folds:
            folds[key] = fit_models(rows, *key)
        actual = compose(market[target["id"]], weak[target["id"]], data_index[target["id"]], folds[key])
        maximum = max(maximum, max(abs(p-q) for p, q in zip(
            actual["probabilities"], target["arms"]["recommended"])))
        if state.top(actual["probabilities"]) != state.top(target["arms"]["recommended"]):
            raise ValueError("fixed_league_combination_historical_direction_conflict:"+target["id"])
    if maximum > 2e-6:
        raise ValueError("fixed_league_combination_historical_probability_conflict:"+str(maximum))
    return {"status": "PASS", "rows": len(targets), "folds": len(folds),
            "maximum_probability_error": maximum, "live_acceptance": False}


def enable(base_dir, *, cutoff):
    """冻结参数和所有可执行依赖，登记用户选择；不捏造生产验收。"""
    base = Path(base_dir)
    work = base.parent
    rows = source_rows(work)
    verified = verify_historical(base, rows)
    helper = work / "market_state_pricing_diagnosis_2026-11-02/analyze.py"
    modules = [Path(module.__file__) for module in (
        draw, history_draw, direction, state, focused, stack, data, rolling)]
    modules += [Path(__file__), helper, base / "domain/direction_training.py",
                base / "domain/direction_market_training.py",
                base / "scripts/research/research_market_advantage_fusion.py",
                base / "scripts/research/research_league_data_routes.py"]
    modules += [base / "domain" / name for name in (
        "direction_runtime.py", "fotmob_history.py", "fotmob_runtime.py",
        "market_devig.py", "market_water.py", "market_quality.py", "odds.py")]
    dependencies = {str(p): sha(p) for p in modules}
    packages = {}
    repository = RevisionRepository(base)
    from domain.direction_runtime import selected_route as selected_team_route
    with repository.transaction() as connection:
        historical_facts = store_input_object(repository, (
            work / "fotmob_full_history_2026-11-02/facts.json").read_text(), connection=connection)
    clock = datetime.now(BEIJING).isoformat()
    if cutoff < parse_time(clock).date().isoformat():
        raise ValueError("model_enable_cutoff_in_past")
    for league in stack.WEAK:
        models = fit_models(rows, league, cutoff)
        alternate = fit_models(rows, league, cutoff, True)
        for r in rows["market"]:
            if r["league"] != league:
                continue
            indexes = {name: next(q for q in rows[name] if q["id"] == r["id"])
                       for name in ("weak", "rolling")}
            a = compose(r, indexes["weak"], indexes["rolling"], models)["probabilities"]
            b = compose(r, indexes["weak"], indexes["rolling"], alternate)["probabilities"]
            if max(abs(p-q) for p, q in zip(a, b)) > 2e-6:
                raise ValueError("current_package_independent_optimizer_conflict")
        payload = {"schema": SCHEMA, "league": league, "models": models,
                   "cutoff": cutoff, "effective_at": clock, "execution_selected": True,
                   "production_qualified": False, "live_acceptance": False,
                   "authorization": "user_2026_11_02_enable_current_model",
                   "research_reference": {"hits": 143, "rows": 257, "accuracy": 143/257},
                   "historical_verification": verified, "dependencies": dependencies,
                   "helper_path": str(helper), "historical_facts": historical_facts,
                   "team_route": selected_team_route(base_dir, league)}
        packages[league] = reference(repository.append(
            "league_market_model_route", league, payload, idempotency_key=digest(payload)))
    return {"execution_selected": True, "production_qualified": False,
            "routes": packages, "verification": verified}


def selected_route(base_dir, league):
    rows = RevisionRepository(base_dir).history("league_market_model_route", league)
    return reference(rows[-1]) if rows else None


def resolve_route(base_dir, linked, league, as_of):
    row = RevisionRepository(base_dir).get_record(linked.get("record_id"))
    body = (row or {}).get("payload") or {}
    if (not row or row["kind"] != "league_market_model_route" or row["entity"] != league
            or row["payload_hash"] != linked.get("payload_hash") or digest(body) != row["payload_hash"]
            or body.get("schema") != SCHEMA or body.get("execution_selected") is not True
            or body.get("production_qualified") is not False
            or parse_time(body["effective_at"]) > parse_time(as_of)):
        raise ValueError("league_market_route_invalid")
    for path, expected in body["dependencies"].items():
        if sha(path) != expected:
            raise ValueError("league_market_execution_dependency_changed:"+path)
    return body


def helper_module(package):
    path = package["helper_path"]
    spec = importlib.util.spec_from_file_location("fixed_market_state_recipe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_features(target, facts, snapshot, models, package):
    from domain.direction_runtime import history_rows
    from domain.direction_market_training import vector
    facts = [f for f in facts if f["league"] == target["league"]]
    history = history_rows(facts, target["league"])
    feature = vector(target, history, snapshot)
    if feature is None:
        raise ValueError("league_market_native_history_coldstart")
    feature.update(league=target["league"], arms={"market_power": feature["market_prior"]})
    helper = helper_module(package)
    context = helper.state_context(target, history)
    adapted = company_line_snapshot(snapshot, package)
    m = helper.market_context({"market_snapshot": adapted, "kickoff": target["kickoff"],
                               "market_binding": {}})
    previous = {}
    for side in ("home", "away"):
        team = target[side+"_id"]
        ids = set(context[side]["previous_ids"])
        previous[team] = [helper.orient(r, team) for r in history if r["id"] in ids]
    base = draw.predict(feature, models["original"], 1.)
    weak = {"id": target["id"], "league": target["league"], "date": target["date"],
            "state": context, "market": m, "previous_games": previous, "base": base,
            "admitted": m["capture_before_kickoff"],
            "weak": max(m["final"]) <= .45 and abs(m["final"][0]-m["final"][2]) <= .10}
    weak["values"] = state.state_values(weak)
    interim = compose(feature, weak, {**weak, "mask": False}, {
        k: v for k, v in models.items() if k not in ("data", "rolling")})
    expanded = copy.deepcopy(weak)
    expanded.update(original_base=base, base=interim["base142"],
                    mask=weak["admitted"] and max(m["final"]) <= .65)
    dated = [dict(f, _day=parse_time(f["kickoff"]).astimezone(BEIJING).date().isoformat())
             for f in facts]
    data.values(expanded, dated)
    rolling.add_rolling([expanded], dated, {target["id"]: target["season"]})
    calculated = compose(feature, weak, expanded, models)
    return calculated | {"target": target, "features": feature,
                         "state": context, "market_review_snapshot": m,
                         "new_evidence": expanded["new_evidence"],
                         "rolling_evidence": expanded["rolling_evidence"]}


def company_line_snapshot(snapshot, package):
    """Version the live field adapter; immutable legacy packages keep their original features."""
    version = package.get("company_line_adapter")
    if version is None:
        return snapshot
    if version != "native_company_line_v1":
        raise ValueError("unsupported_company_line_adapter")
    from domain.odds import parse_handicap_value
    adapted = copy.deepcopy(snapshot)
    for row in (adapted.get("亚值") or {}).get("companies") or []:
        for key in ("initial", "final"):
            quote = row.get(key) or {}
            native = parse_handicap_value(quote.get("line"))
            existing = next((value for value in (
                parse_handicap_value(quote.get("handicap_value")),
                parse_handicap_value(quote.get("handicap_text"))) if value is not None), None)
            if native is not None:
                if existing is not None and abs(existing-native) > 1e-9:
                    raise ValueError("asian_company_line_alias_conflict")
                quote["handicap_value"] = native
    return adapted


def calculate(base_dir, package, identity, source, snapshot, clock):
    from domain.direction_runtime import resolve_route as old_resolve
    from domain.fotmob_runtime import resolve_batch
    from domain.market_quality import assess_full_real_market
    from collectors.aliasing import normalize_team_name, parse_team_alias_map
    repository = RevisionRepository(base_dir)
    league = package["league"]
    if not identity.get("passed"):
        raise ValueError("league_market_fixture_identity_blocked:"+str(identity))
    fixture_row = repository.get_record(identity["fixture_record_id"])
    fixture = fixture_row["payload"]
    kickoff = parse_time(fixture["kickoff"])
    day = kickoff.astimezone(BEIJING).date().isoformat()
    if (not parse_time(clock) < kickoff or day < package["cutoff"]
            or day <= package["models"]["maximum_training_date"]):
        raise ValueError("league_market_time_or_model_cutoff_conflict")
    if not assess_full_real_market(snapshot)["passed"]:
        raise ValueError("league_market_real_three_markets_required")
    if (snapshot.get("identity_verified") is not True
            or snapshot.get("league_code") != league or snapshot.get("match_date") != day
            or str(snapshot.get("match_id")) != fixture["provider_id"]
            or not parse_time(snapshot.get("captured_at")) <= parse_time(clock)):
        raise ValueError("league_market_snapshot_identity_or_capture_conflict")
    route, _, _ = old_resolve(base_dir, package["team_route"], league, as_of=clock)
    aliases = parse_team_alias_map(json.loads(load_input_object(repository, route["alias_object"])))
    ids = [route["team_ids"][normalize_team_name(league, fixture[side+"_team"], aliases)]["team_id"]
           for side in ("home", "away")]
    _, schedule, current = resolve_batch(repository, source, league=league,
                                        season=route["season"], as_of=clock)
    matches = [r for r in schedule if parse_time(r["kickoff"]) == kickoff
               and [r["teams"][s]["team_id"] for s in ("home", "away")] == ids
               and r["status"] == "scheduled"]
    if len(matches) != 1:
        raise ValueError("league_market_fotmob_target_status_or_time_conflict")
    facts = json.loads(load_input_object(repository, package["historical_facts"]))
    # Old seasons are immutable verified evidence; current-season facts are refreshed.
    facts = [r for r in facts if r["league"] == league and r["native_season"] != route["season"]]+current
    target = {"id": "fotmob:"+matches[0]["native_event_id"], "league": league,
              "season": route["season"], "date": day, "kickoff": kickoff.isoformat(),
              "home_id": ids[0], "away_id": ids[1]}
    return build_features(target, facts, snapshot, package["models"], package)


def prediction_result(base_dir, linked, identity, *, league, match_date, current_odds,
                      home_team, away_team, match_time, realtime, analysis_context):
    from domain.fotmob_runtime import refresh_history
    repository = RevisionRepository(base_dir)
    clock = datetime.now(BEIJING).isoformat()
    result = {"league": league, "home_team": home_team, "away_team": away_team,
              "league_code": league, "match_id": str((current_odds or {}).get("match_id", "")),
              "match_date": match_date, "match_time": match_time,
              "prediction_blocked": True, "blocked_reason": "candidate_live_acceptance_pending",
              "status": "blocked_shadow_prediction", "production_qualified": False,
              "current_odds": current_odds, "realtime": realtime,
              "prediction": {}, "probabilities": {}, "execution_selected": True}
    try:
        stage("candidate_route_check", league=league)
        package = resolve_route(base_dir, linked, league, clock)
        result.update(trained_model_name="fixed_league_market_143",
                      trained_model_status="candidate_selected",
                      trained_model_training_rows=len(package["models"]["training_ids"]["market"]))
        if not identity.get("passed"):
            raise ValueError("league_market_fixture_identity_blocked:"+str(identity))
        if not realtime.get("okooo", {}).get("refreshed"):
            raise ValueError("league_market_latest_snapshot_refresh_required")
        season = match_date.split("-")[0]
        stage("fotmob_history_start", league=league)
        source = refresh_history(base_dir, league, season)
        stage("fotmob_history_complete", league=league)
        clock = datetime.now(BEIJING).isoformat()
        calculated = calculate(base_dir, package, identity, source, current_odds, clock)
        inputs = {"route": linked, "identity": identity, "source": source,
                  "snapshot": current_odds, "as_of": clock}
        receipt = repository.append("league_market_inference_receipt",
            identity["fixture_id"], {"schema": SCHEMA, "inputs": inputs,
                "calculated": calculated, "production_qualified": False})
        repeated = calculate(base_dir, package, identity, source, current_odds, clock)
        if repeated != calculated:
            raise ValueError("league_market_frozen_receipt_recomputation_conflict")
        if datetime.now(BEIJING) >= parse_time(match_date+"T"+match_time):
            raise ValueError("league_market_freeze_after_kickoff")
        result.update(candidate_execution_status="complete", candidate_result=calculated,
                      candidate_receipt=reference(receipt), candidate_model_route=linked)
    except (ValueError, KeyError, TypeError, OSError, RequestException) as exc:
        result.update(candidate_execution_status="blocked", candidate_execution_error=str(exc),
                      blocked_reason="league_market_candidate_execution_blocked")
        failure = getattr(exc, "fotmob_refresh_failure", None)
        if isinstance(failure, dict):
            result["candidate_execution_failure"] = failure
        repository.append("league_market_execution_failure", league+":"+str(
            (current_odds or {}).get("match_id", "")), {
                "route": linked, "identity": identity, "as_of": clock,
                "error": str(exc), "realtime": realtime, "snapshot": current_odds,
                "source_failure": failure,
                "retry_performed": False, "production_qualified": False})
    return result
