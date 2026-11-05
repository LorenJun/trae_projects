"""五联赛训练制品的正式入口路由；执行候选不等于授予发布资格。"""
from datetime import datetime
import hashlib
import json
from pathlib import Path

from domain.direction_training import FEATURES, INPUT_SCHEMA, PRODUCER, probabilities, vector
from domain.evidence_records import evidence_eligible, freeze_run_inputs
from domain.native_source_facts import parse_native_document
from domain.prediction_evidence import BEIJING, parse_time
from domain.source_capture import capture_json_response, decode_source_document, load_source_response
from domain.training_candidates import TrainingCandidateRegistry
from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionRepository, digest

LEAGUES = {"premier_league": "EPL", "la_liga": "La_liga", "serie_a": "Serie_A",
           "bundesliga": "Bundesliga", "ligue_1": "Ligue_1"}
SCHEMA = "direction_runtime_route_v1"


def reference(row):
    return {key: row[key] for key in ("record_id", "payload_hash")}


def source_facts(repository, linked, *, league, season, as_of):
    source_row = repository.get_record(linked.get("record_id"))
    if source_row and source_row["kind"] == "fotmob_history_batch":
        from domain.fotmob_runtime import resolve_batch
        return resolve_batch(repository, linked, league=league, season=season, as_of=as_of)[2]
    raw, metadata = load_source_response(repository, linked)
    row = repository.get_record(linked["record_id"])
    if (metadata["provider"] != "understat"
            or metadata["source_entity"] != LEAGUES[league] + ":" + season
            or metadata.get("origin") != "network"
            or not evidence_eligible(metadata, as_of=as_of)
            or parse_time(row["recorded_at"]) > parse_time(as_of)):
        raise ValueError("direction_history_source_unavailable")
    facts, errors = parse_native_document(decode_source_document(raw, metadata), metadata)
    if errors or not facts:
        raise ValueError("direction_history_source_invalid")
    return facts


def latest_source(repository, league, season, *, as_of):
    rows = repository.history("source_response", "understat:" + LEAGUES[league] + ":" + season)
    rows = [row for row in rows if parse_time(row["recorded_at"]) <= parse_time(as_of)]
    if not rows:
        raise ValueError("direction_history_source_missing")
    # A newer failure is not silently replaced by an older successful response.
    linked = reference(rows[-1])
    source_facts(repository, linked, league=league, season=season, as_of=as_of)
    return linked


def history_rows(facts, league):
    """只取原文完赛事实；北京日期与同日排除交给同一训练特征函数。"""
    return [{"id": fact.get("provider", "understat") + ":" + fact["native_event_id"], "league": league,
             "season": fact["native_season"],
             "date": parse_time(fact["kickoff"]).astimezone(BEIJING).date().isoformat(),
             "kickoff": fact["kickoff"],
             "home_id": fact["teams"]["home"]["team_id"],
             "away_id": fact["teams"]["away"]["team_id"],
             "goals": [fact["score"][side] for side in ("home", "away")],
             "xg": [fact["xg"][side] for side in ("home", "away")]}
            for fact in facts if fact["status"] == "finished"]


def team_map(document, facts):
    """通过已有source_id与主客侧取得数字ID；绝不从外文球队名猜ID。"""
    index = {fact["native_event_id"]: fact for fact in facts}
    result = {}
    for name, team in document["teams"].items():
        ids, dependencies = set(), []
        for match in team.get("matches", []):
            fact = index.get(str(match.get("source_id")))
            if not fact or fact["status"] != "finished" or match.get("h_a") not in ("h", "a"):
                continue
            side, other = ("home", "away") if match["h_a"] == "h" else ("away", "home")
            native_date = parse_time(fact["kickoff"]).astimezone(BEIJING).date().isoformat()
            if (match.get("date") != native_date
                    or match.get("scored") != fact["score"][side]
                    or match.get("missed") != fact["score"][other]
                    or abs(float(match["xg_for"]) - fact["xg"][side]) > 1e-8
                    or abs(float(match["xga"]) - fact["xg"][other]) > 1e-8):
                continue
            ids.add(fact["teams"][side]["team_id"])
            dependencies.append({"event_id": fact["native_event_id"], "side": side})
        if len(ids) != 1 or not dependencies:
            raise ValueError("direction_existing_team_id_binding_invalid:" + name)
        result[name] = {"team_id": ids.pop(), "dependencies": dependencies}
    if len({value["team_id"] for value in result.values()}) != len(result):
        raise ValueError("direction_existing_team_id_duplicate")
    return result


def registered_model(base_dir, linked, league):
    registry = TrainingCandidateRegistry(base_dir)
    resolved = registry.resolve(linked)
    if (resolved["record"]["payload"]["league"] != league
            or resolved["record"]["payload"]["producer"] not in
                (PRODUCER, "independent_league_market_score_training_v1")):
        raise ValueError("direction_registered_league_mismatch")
    schema = ("direction_market_score_window_v1" if resolved["record"]["payload"]["producer"] != PRODUCER
              else INPUT_SCHEMA)
    adapted = registry.candidate_documents(linked, artifact_name="trained.json", input_schema=schema)
    model = json.loads(resolved["documents"]["artifacts"]["trained.json"])["model"]
    rows = json.loads(resolved["documents"]["inputs"]["training_rows.json"])
    if (not rows or model["training_ids"] != [row["id"] for row in rows]
            or len(set(model["training_ids"])) != len(rows)
            or model["maximum_training_date"] != max(row["date"] for row in rows)
            or any(row["league"] != league or row["date"] >= model["label_cutoff_exclusive"]
                   for row in rows)):
        raise ValueError("direction_training_queue_invalid")
    return model, adapted["documents"]


def install_routes(base_dir, training_dir):
    """原子选择全部五联赛不可变制品；不写model_activation、不改认证记录。"""
    root, training = Path(base_dir), Path(training_dir)
    summary = json.loads((training / "summary.json").read_text())
    if set(summary["leagues"]) != set(LEAGUES):
        raise ValueError("direction_five_leagues_required")
    repository = RevisionRepository(root)
    clock = datetime.now(BEIJING).isoformat()
    prepared = {}
    from runtime.paths import current_season
    season = current_season().split("-")[0]
    aliases = (root / "okooo_team_aliases.json").read_text()
    for league, expected in summary["leagues"].items():
        model, _ = registered_model(root, expected["registry_reference"], league)
        if len(model["training_ids"]) != expected["rows"]:
            raise ValueError("direction_training_count_mismatch")
        source = latest_source(repository, league, season, as_of=clock)
        text = (root / league / "team_xg_understat.json").read_text()
        document = json.loads(text)
        if document["season"] != season:
            raise ValueError("direction_team_map_season_mismatch")
        mapping = team_map(document, source_facts(repository, source, league=league,
                                                season=season, as_of=clock))
        prepared[league] = (expected["registry_reference"], model, source, text, mapping)
    installed = {}
    with repository.transaction() as connection:
        alias_object = store_input_object(repository, aliases, connection=connection)
        for league, (linked, model, source, text, mapping) in prepared.items():
            body = {"schema": SCHEMA, "league": league, "season": season,
                    "input_schema": INPUT_SCHEMA, "training_candidate": linked,
                    "training_rows": len(model["training_ids"]),
                    "maximum_training_date": model["maximum_training_date"],
                    "label_cutoff_exclusive": model["label_cutoff_exclusive"],
                    "team_history_object": store_input_object(repository, text, connection=connection),
                    "alias_object": alias_object, "team_map_source": source, "team_ids": mapping,
                    "execution_selected": True, "production_qualified": False,
                    "effective_at": clock}
            row = repository.append_in_transaction(connection, "direction_model_route", league, body,
                                                   idempotency_key=digest(body))
            installed[league] = {"route": reference(row), "training_rows": body["training_rows"],
                                "mapped_teams": len(mapping), "execution_selected": True,
                                "production_qualified": False}
    return {"status": "CONNECTED_CANDIDATES", "total_training_rows": sum(
        item["training_rows"] for item in installed.values()), "leagues": installed,
        "production_activation": False}


def selected_route(base_dir, league):
    rows = RevisionRepository(base_dir).history("direction_model_route", league)
    return reference(rows[-1]) if rows else None


def admission_status(base_dir, league, *, as_of):
    """重读实际来源、六组件和验收账本；接线状态不能充当上线资格。"""
    from domain.model_manifest import ManifestRegistry
    registry = ManifestRegistry(base_dir)
    activation = registry.admission_status(league, as_of=as_of)
    linked = selected_route(base_dir, league)
    errors = []
    status = {"league": league, "route": linked, "activation": activation,
              "production_qualified": False}
    try:
        route, model, documents = resolve_route(base_dir, linked or {}, league, as_of=as_of)
        status.update(training_candidate=route["training_candidate"],
                      training_rows=len(model["training_ids"]),
                      historical_source_provider=route.get("source_provider", "understat"),
                      execution_selected=True,
                      component_algorithms={name: item.get("method") or item.get("algorithm")
                                            for name, item in documents.items()})
        if not activation["passed"]:
            errors.append("direction_model_live_acceptance_pending")
            errors.extend(activation["errors"])
        else:
            manifest = registry.resolve(league, as_of=as_of)
            if (not manifest or manifest.get("training_candidate") != route["training_candidate"]
                    or manifest.get("training_candidate_artifact") != "trained.json"):
                errors.append("direction_model_activation_package_mismatch")
        if documents["risk"].get("method") == "internal_only":
            errors.append("direction_model_risk_internal_only")
        if not documents["model"].get("joint_distribution"):
            errors.append("direction_model_joint_distribution_not_supported")
        # This executor emits candidate receipts. A separately accepted legacy
        # package must not authorize this route's unqualified consumption.
        errors.append("direction_model_production_consumption_not_qualified")
    except (ValueError, TypeError, KeyError, OSError) as exc:
        errors.append(str(exc))
    status.update(passed=False, errors=list(dict.fromkeys(errors)))
    return status


def resolve_route(base_dir, linked, league, *, as_of):
    repository = RevisionRepository(base_dir)
    row = repository.get_record(linked.get("record_id"))
    body = (row or {}).get("payload") or {}
    if (not row or row["kind"] != "direction_model_route" or row["entity"] != league
            or row["payload_hash"] != linked.get("payload_hash") or body.get("schema") != SCHEMA
            or digest(body) != row["payload_hash"]
            or body.get("league") != league or body.get("input_schema") not in
                (INPUT_SCHEMA, "direction_market_score_window_v1")
            or body.get("execution_selected") is not True or body.get("production_qualified") is not False
            or body.get("source_provider", "understat") not in ("understat", "fotmob")
            or parse_time(row["recorded_at"]) > parse_time(as_of)
            or not parse_time(body.get("effective_at"))
            or parse_time(body["effective_at"]) > parse_time(as_of)):
        raise ValueError("direction_model_route_invalid")
    model, documents = registered_model(base_dir, body["training_candidate"], league)
    if documents["features"]["input_schema"] != body["input_schema"]:
        raise ValueError("direction_route_feature_schema_mismatch")
    candidate = repository.get_record(body["training_candidate"]["record_id"])
    if parse_time(candidate["recorded_at"]) > parse_time(as_of):
        raise ValueError("direction_training_artifact_not_available")
    if (body["training_rows"] != len(model["training_ids"])
            or body["maximum_training_date"] != model["maximum_training_date"]
            or body["label_cutoff_exclusive"] != model["label_cutoff_exclusive"]):
        raise ValueError("direction_model_route_training_mismatch")
    native = source_facts(repository, body["team_map_source"], league=league, season=body["season"],
                          as_of=as_of)
    if body.get("source_provider") == "fotmob":
        from domain.fotmob_runtime import migrate_team_map
        old = source_facts(repository, body["team_id_migration_old_source"], league=league,
                           season=body["season"], as_of=as_of)
        old_document = json.loads(load_input_object(repository, body["team_history_object"]))
        old_mapping = team_map(old_document, old)
        from collectors.aliasing import parse_team_alias_map
        aliases = parse_team_alias_map(json.loads(load_input_object(repository, body["alias_object"])))
        mapping = migrate_team_map(old_document, old, native, old_mapping, aliases, league)
        if any(not event.startswith("fotmob:") for event in model["training_ids"]):
            raise ValueError("direction_training_source_provider_mismatch")
    else:
        if any(event.startswith("fotmob:") for event in model["training_ids"]):
            raise ValueError("direction_training_source_provider_mismatch")
        mapping = team_map(json.loads(load_input_object(repository, body["team_history_object"])), native)
    if mapping != body["team_ids"]:
        raise ValueError("direction_model_route_id_map_mismatch")
    return body, model, documents


def calculate_runtime(base_dir, linked, identity, source, *, as_of, market=None):
    """复读冻结原文与登记参数；历史目标不能使用训练截止后的最终模型。"""
    repository = RevisionRepository(base_dir)
    league = identity["league"]
    route, model, documents = resolve_route(base_dir, linked, league, as_of=as_of)
    fixture_row = repository.get_record(identity.get("fixture_record_id"))
    fixture = (fixture_row or {}).get("payload") or {}
    kickoff, clock = parse_time(fixture.get("kickoff")), parse_time(as_of)
    if (not identity.get("passed") or not fixture_row or fixture_row["kind"] != "fixture"
            or fixture_row["entity"] != identity.get("fixture_id")
            or parse_time(fixture_row["recorded_at"]) > clock
            or fixture.get("league") != league
            or fixture.get("status") not in ("scheduled", "upcoming", "not_started")
            or not kickoff or not clock < kickoff):
        raise ValueError("direction_current_fixture_invalid")
    day = kickoff.astimezone(BEIJING).date().isoformat()
    season = fixture["season"].split("-")[0]
    if (season != route["season"] or day < model["label_cutoff_exclusive"]
            or day <= model["maximum_training_date"]):
        raise ValueError("direction_model_training_cutoff_conflict")
    from collectors.aliasing import normalize_team_name, parse_team_alias_map
    aliases = parse_team_alias_map(json.loads(load_input_object(repository, route["alias_object"])))
    ids = []
    provider = route.get("source_provider", "understat")
    explicit = (fixture.get("native_team_ids") or {}).get(provider) or {}
    for side in ("home", "away"):
        name = normalize_team_name(league, fixture[side + "_team"], aliases)
        bound = route["team_ids"].get(name)
        team_id = explicit.get(side) or (bound or {}).get("team_id")
        if not team_id or (bound and str(team_id) != bound["team_id"]):
            raise ValueError("direction_target_team_id_missing_or_conflicting:" + side)
        ids.append(str(team_id))
    if ids[0] == ids[1]:
        raise ValueError("direction_target_team_ids_equal")
    facts = source_facts(repository, source, league=league, season=season, as_of=as_of)
    if provider == "fotmob":
        from domain.fotmob_runtime import resolve_batch
        _, schedule, _ = resolve_batch(repository, source, league=league, season=season, as_of=as_of)
        matches = [row for row in schedule if parse_time(row["kickoff"]) == kickoff
                   and [row["teams"][side]["team_id"] for side in ("home", "away")] == ids
                   and row["status"] == "scheduled"]
        if len(matches) != 1:
            raise ValueError("direction_fotmob_current_fixture_conflict")
    history = history_rows(facts, league)
    target = {"league": league, "season": season, "date": day,
              "home_id": ids[0], "away_id": ids[1]}
    market_model = model["algorithm"] == "multinomial_market_offset_l2_v1"
    if market_model:
        from domain.direction_market_training import vector as market_vector
        features = market_vector(target, history, market)
        if (fixture.get("provider") != "okooo"
                or str(market.get("match_id")) != fixture.get("provider_id")
                or market.get("identity_verified") is not True
                or market.get("league_code") != league or market.get("match_date") != day
                or (market.get("home_team"), market.get("away_team")) !=
                    (fixture.get("home_team"), fixture.get("away_team"))):
            raise ValueError("direction_market_fixture_binding_conflict")
    else:
        features = vector(target, history)
    if features is None:
        raise ValueError("direction_native_history_cold_start")
    from domain.candidate_execution import calculate_candidate
    feature_snapshot = {"passed": True, "features": {
        name: {"value": value} for name, value in zip(model["features"], features["direction_features"])}}
    prior = features.get("market_prior", [1/3, 1/3, 1/3])
    calculated = calculate_candidate(documents, prior, feature_snapshot)["candidate"]
    independent = probabilities(model, features["direction_features"], prior)
    if max(abs(a-b) for a, b in zip(calculated, independent)) > 1e-12:
        raise ValueError("direction_runtime_probability_recomputation_failed")
    return {"target": target, "features": features, "probabilities": calculated,
            "training_rows": len(model["training_ids"]), "production_qualified": False}


def refresh_history(base_dir, league, season):
    """单次官方原文刷新；失败保留错误，不回退旧响应或绕过访问验证。"""
    linked = selected_route(base_dir, league)
    route_row = RevisionRepository(base_dir).get_record((linked or {}).get("record_id"))
    if ((route_row or {}).get("payload") or {}).get("source_provider") == "fotmob":
        from domain.fotmob_runtime import refresh_history as refresh_fotmob
        return refresh_fotmob(base_dir, league, season)
    import requests
    from fetch_understat_team_xg import HEADERS
    url = f"https://understat.com/getLeagueData/{LEAGUES[league]}/{season}"
    response = requests.get(url, headers=HEADERS, timeout=30)
    _, linked = capture_json_response(response, base_dir=base_dir, provider="understat",
        source_url=url, entity=LEAGUES[league] + ":" + season)
    return linked


def execution_fingerprint():
    directory = Path(__file__).parent
    return {name: hashlib.sha256((directory / name).read_bytes()).hexdigest()
            for name in ("direction_runtime.py", "direction_training.py",
                         "candidate_execution.py", "native_source_facts.py",
                         "fotmob_history.py", "fotmob_runtime.py", "direction_market_training.py",
                         "market_devig.py", "market_water.py", "market_quality.py", "odds.py")}


def resolve_direction_receipt(base_dir, linked):
    """独立复读不可变冻结输入与实际输出；代码漂移或改值均拒绝。"""
    repository = RevisionRepository(base_dir)
    row = repository.get_record(linked.get("record_id"))
    body = (row or {}).get("payload") or {}
    if (not row or row["kind"] != "direction_inference_receipt"
            or row["payload_hash"] != linked.get("payload_hash")
            or digest(body) != row["payload_hash"]
            or body.get("schema") != "direction_runtime_receipt_v1"
            or body.get("production_qualified") is not False
            or body.get("execution_fingerprint") != execution_fingerprint()):
        raise ValueError("direction_runtime_receipt_invalid")
    snapshot_row = repository.get_record(body["snapshot"]["record_id"])
    snapshot = (snapshot_row or {}).get("payload") or {}
    if (not snapshot_row or snapshot_row["kind"] != "run_snapshot"
            or snapshot_row["payload_hash"] != body["snapshot"]["payload_hash"]
            or digest(snapshot) != snapshot_row["payload_hash"]
            or row["entity"] != snapshot.get("run_id")
            or body["inputs"] != snapshot["analysis_context"].get("direction_runtime")
            or parse_time(row["recorded_at"]) < parse_time(snapshot["run_as_of"])):
        raise ValueError("direction_runtime_receipt_snapshot_invalid")
    inputs = body["inputs"]
    calculated = calculate_runtime(base_dir, inputs["route"], inputs["identity"],
                                   inputs["source"], as_of=snapshot["run_as_of"], market=snapshot["market"])
    if calculated != body["calculated"]:
        raise ValueError("direction_runtime_receipt_recomputation_failed")
    fixture = repository.get_record(inputs["identity"]["fixture_record_id"])["payload"]
    if parse_time(row["recorded_at"]) >= parse_time(fixture["kickoff"]):
        raise ValueError("direction_runtime_receipt_after_kickoff")
    return calculated


def direction_prediction_result(base_dir, linked, identity, *, league, match_date,
                                current_odds, home_team, away_team, match_time, realtime,
                                analysis_context):
    """正式predict-match入口执行候选；冻结后独立复读，发布继续守准入门。"""
    from domain.market_quality import enforce_full_real_market_gate
    result = {"home_team": home_team, "away_team": away_team, "league_code": league,
              "match_date": match_date, "match_time": match_time,
              "fixture_id": identity.get("fixture_id"), "fixture_identity_gate": identity,
              "market_snapshot": current_odds, "realtime": realtime,
              "_artifact_base_dir": str(base_dir), "mode": "LIVE_CANDIDATE",
              "prediction_blocked": True, "blocked_reason": "direction_model_not_accepted",
              "final_probabilities": {}, "predicted_scores": [], "persisted": {},
              "trained_model_id": linked["record_id"], "trained_model_status": "SELECTED",
              "trained_model_name": PRODUCER}
    enforce_full_real_market_gate(result, require_live_refresh=True,
        live_refresh_ok=(realtime.get("okooo") or {}).get("refreshed") is True)
    try:
        if not result["market_quality_gate"]["passed"]:
            raise ValueError(result["blocked_reason"])
        if not identity.get("passed"):
            raise ValueError(identity.get("reason") or "direction_fixture_binding_missing")
        clock = datetime.now(BEIJING).isoformat()
        from domain.market_chain import assess_current_market
        result["market_chain_gate"] = assess_current_market(current_odds, as_of=clock)
        if not result["market_chain_gate"]["passed"]:
            raise ValueError(",".join(result["market_chain_gate"]["errors"]))
        fixture = RevisionRepository(base_dir).get_record(identity.get("fixture_record_id"))
        payload = (fixture or {}).get("payload") or {}
        if (not fixture or payload.get("provider") != "okooo"
                or str(current_odds.get("match_id")) != payload.get("provider_id")
                or current_odds.get("identity_verified") is not True
                or current_odds.get("league_code") != league
                or current_odds.get("match_date") != match_date
                or (current_odds.get("home_team"), current_odds.get("away_team"))
                    != (payload.get("home_team"), payload.get("away_team"))
                or parse_time(payload.get("kickoff")) != parse_time(f"{match_date}T{match_time}")):
            raise ValueError("direction_market_fixture_binding_conflict")
        route, _, _ = resolve_route(base_dir, linked, league, as_of=clock)
        result["trained_model_name"] = ("independent_league_market_score_training_v1"
            if route["input_schema"] == "direction_market_score_window_v1" else PRODUCER)
        result["trained_model_training_rows"] = route["training_rows"]
        source = refresh_history(base_dir, league, route["season"])
        context = dict(analysis_context)
        context["direction_runtime"] = {"route": linked, "identity": {**identity, "league": league},
                                        "source": source}
        frozen = freeze_run_inputs(base_dir, league=league, match_date=match_date,
                                  current_odds=current_odds, analysis_context=context)
        result.update({key: frozen[key] for key in ("run_id", "run_as_of")})
        result["snapshot_id"] = frozen["record_id"]
        repository = RevisionRepository(base_dir)
        # Re-read the stored snapshot, rather than the caller's mutable dictionary.
        snapshot = repository.get_record(frozen["record_id"])["payload"]
        inputs = snapshot["analysis_context"]["direction_runtime"]
        if snapshot["market"] != current_odds or inputs != context["direction_runtime"]:
            raise ValueError("direction_runtime_frozen_input_mismatch")
        calculated = calculate_runtime(base_dir, inputs["route"], inputs["identity"],
                                       inputs["source"], as_of=snapshot["run_as_of"], market=snapshot["market"])
        receipt = repository.append("direction_inference_receipt", snapshot["run_id"], {
            "schema": "direction_runtime_receipt_v1", "snapshot": reference(frozen),
            "inputs": inputs, "calculated": calculated, "production_qualified": False,
            "execution_fingerprint": execution_fingerprint()},
            idempotency_key=snapshot["run_id"])
        resolve_direction_receipt(base_dir, reference(receipt))
        result["direction_inference_receipt"] = reference(receipt)
        result["trained_model_status"] = "EXECUTED_CANDIDATE"
        result["blocked_shadow_prediction"] = {
            "final_probabilities": dict(zip(("home_win", "draw", "away_win"), calculated["probabilities"])),
            "model": result["trained_model_name"], "production_qualified": False,
            "note": "真实训练制品已执行；滚动发布验收尚未通过。"}
        result["manifest_gate"] = admission_status(base_dir, league, as_of=clock)
    except Exception as exc:
        # The selected route fails closed, including network failures; never run legacy fusion.
        result["trained_model_status"] = "EXECUTION_BLOCKED"
        if result["market_quality_gate"]["passed"]:
            result["blocked_reason"] = "direction_model_execution_blocked"
        result["manifest_gate"] = {"passed": False, "errors": [str(exc)]}
    from domain.publication import validate_for_publication
    return validate_for_publication(result)
