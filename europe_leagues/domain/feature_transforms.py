"""固定原生历史统计变换；不执行制品中的代码，不授予相对强度资格。"""
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path

from domain.native_qualification import _record, _TransactionView, verify_native_identity, verify_native_leaf
from domain.prediction_evidence import BEIJING, parse_time
from storage.input_objects import load_input_object, store_input_object
from storage.revisions import digest

VERSION = "native_history_mean_v1"
# Each name fixes its side, input kind, statistic and unit.
SPECS = {
    "home_xg_for_mean": ("home", "xg_evidence", "for", "expected_goals_per_match"),
    "home_xg_against_mean": ("home", "xg_evidence", "against", "expected_goals_per_match"),
    "home_goals_for_mean": ("home", "result_evidence", "for", "goals_per_match"),
    "home_goals_against_mean": ("home", "result_evidence", "against", "goals_per_match"),
    "home_sample_count": ("home", "result_evidence", "count", "matches"),
    "away_xg_for_mean": ("away", "xg_evidence", "for", "expected_goals_per_match"),
    "away_xg_against_mean": ("away", "xg_evidence", "against", "expected_goals_per_match"),
    "away_goals_for_mean": ("away", "result_evidence", "for", "goals_per_match"),
    "away_goals_against_mean": ("away", "result_evidence", "against", "goals_per_match"),
    "away_sample_count": ("away", "result_evidence", "count", "matches"),
}
RATE_VERSION = "native_league_xg_rate_v1"
RATE_SPECS = {
    "home_attack": ("home", "xg_evidence", "for", "relative_rate"),
    "home_defense": ("home", "xg_evidence", "against", "relative_rate"),
    "away_attack": ("away", "xg_evidence", "for", "relative_rate"),
    "away_defense": ("away", "xg_evidence", "against", "relative_rate"),
}


def _native_team_side(target, historical, side, *, required):
    """用赛事双源 ID 匹配球队；展示语言不参与样本归属。"""
    from domain.native_qualification import _name_key

    def keys(checked, position):
        return {row["provider"]: (row["team_id"], _name_key(row["source_name"]))
                for row in checked["alias_binding"]["teams"][position]["sources"]}

    expected = keys(target, side)
    single_history = historical.get("qualification_mode") == "native_single_source_history_v1"
    if single_history:
        if "understat" not in expected:
            raise ValueError("feature_transform_provider_pair_mismatch")
        expected = {"understat": expected["understat"]}
    matched = []
    for position in ("home", "away"):
        actual = keys(historical, position)
        if target.get("qualification_mode") == "existing_target_team_ids_v1":
            actual = {provider: actual[provider] for provider in expected if provider in actual}
        if set(actual) != set(expected):
            raise ValueError("feature_transform_provider_pair_mismatch")
        # Each identity has already re-read its own native names. Both provider
        # IDs must agree; a changed display name is not an ID reassignment.
        same_ids = all(actual[provider][0] == expected[provider][0] for provider in expected)
        shared_identity = any(actual[provider][0] == expected[provider][0]
                              or actual[provider][1] == expected[provider][1] for provider in expected)
        if shared_identity:
            if not same_ids:
                raise ValueError("feature_transform_team_window_or_duplicate_invalid:native_team_identity_conflict"
                                 if required else "feature_population_target_team_identity_conflict")
            matched.append(position)
    if len(matched) > 1 or (required and not matched):
        raise ValueError("feature_transform_team_window_or_duplicate_invalid")
    return matched[0] if matched else None


def _native_events(checked):
    """事件去重仅使用实际存在的供应商，不构造第二来源。"""
    return {(provider, fact["native_event_id"]) for provider, fact in _native_sources(checked)}


def _native_sources(checked):
    return [(checked["provider"], checked["fact"])] + (
        [(checked["corroborating_provider"], checked["corroborating_fact"])]
        if checked.get("corroborating_fact") is not None else [])


def _target_binding(repository, request, fixture, *, before):
    """目标沿现有字段/原生球队ID绑定；独立目标原文补证不是前置条件。"""
    reference = request.get("target_identity")
    if reference:
        return verify_native_identity(repository, reference, fixture, before=before)
    ids = fixture.get("native_team_ids") or {}
    if (set(ids) != {"understat"} or not isinstance(ids["understat"], dict)
            or set(ids["understat"]) != {"home", "away"}
            or any(not isinstance(value, str) or not value.isdigit() for value in ids["understat"].values())
            or ids["understat"]["home"] == ids["understat"]["away"]):
        raise ValueError("feature_target_native_team_ids_missing")
    return {"bindings": [request["target_fixture"]],
            "alias_binding": {"teams": {
                side: {"sources": [{"provider": "understat", "team_id": ids["understat"][side],
                                   "source_name": fixture[side + "_team"]}]}
                for side in ("home", "away")}},
            "qualification_mode": "existing_target_team_ids_v1"}


def _league_rate(repository, request, fixture, *, before, start, cutoff, bindings):
    """Normalize only the entire captured source window, never claim league completeness."""
    from domain.evidence_records import evidence_eligible
    from domain.native_source_facts import parse_native_document
    from domain.native_qualification import COMPETITIONS
    from domain.source_capture import load_source_response
    source_ref = request.get("population_source")
    source = _record(repository, source_ref, "source_response", before)
    raw, metadata = load_source_response(repository, source_ref)
    _record(repository, metadata.get("body_object"), "input_object", source["recorded_at"])
    if (metadata.get("provider") != "understat" or metadata.get("origin") != "network"
            or metadata.get("verified") is not True
            or not evidence_eligible(metadata, as_of=before)):
        raise ValueError("feature_population_source_unavailable")
    facts, errors = parse_native_document(json.loads(raw), metadata)
    expected = {}
    for fact in facts:
        if (fact.get("native_competition") != COMPETITIONS[fixture["league"]][0]
                or fact.get("native_season") != fixture["season"][:4]):
            raise ValueError("feature_population_competition_or_season_invalid")
        day = parse_time(fact["kickoff"]).astimezone(BEIJING).date()
        if fact["status"] == "finished" and start <= day < cutoff:
            expected[fact["native_event_id"]] = fact
    dependencies = request.get("dependencies")
    if (errors or not expected or len(expected) > 1000
            or not isinstance(dependencies, list) or len(dependencies) != len(expected)):
        raise ValueError("feature_population_queue_incomplete")
    side, _, field, unit = RATE_SPECS[request["feature_name"]]
    target = _target_binding(repository, request, fixture, before=before)
    values, totals, days, seen, events, identities = [], [], [], set(), set(), set()
    canonical_ids = {}
    bindings = list(bindings) + [source_ref, metadata["body_object"]]
    for ref in dependencies:
        row = _record(repository, ref, "xg_evidence", before)
        native = verify_native_leaf(repository, row, as_of=before, cutoff_date=cutoff.isoformat())
        fact, payload = native["fact"], row["payload"]
        mapping = _record(repository, payload["source_identity"], "fixture_evidence", before)["payload"]
        native_id = fact["native_event_id"]
        historical = mapping["fixture"]
        identity = (historical["league"], historical["season"], historical["home_team"],
                    historical["away_team"],
                    parse_time(historical["kickoff"]).astimezone(timezone.utc).isoformat())
        event_keys = _native_events(native)
        if (mapping["provider"] != "understat" or native["source_response"] != source_ref
                or historical["league"] != fixture["league"]
                or historical["season"] != fixture["season"]
                or native_id not in expected or fact != expected[native_id]
                or native_id in seen or event_keys & events or identity in identities
                or row["entity"] == fixture["fixture_id"]):
            raise ValueError("feature_population_identity_or_duplicate_invalid")
        # Native names can vary for a stable ID after per-match qualification.
        # A normalized name still cannot bind different IDs in this population.
        from domain.native_qualification import _name_key
        for provider, event in _native_sources(native):
            for entry in event["teams"].values():
                name_key = (provider, _name_key(entry["source_name"]))
                if name_key in canonical_ids and canonical_ids[name_key] != entry["team_id"]:
                    raise ValueError("feature_population_team_identity_conflict")
                canonical_ids[name_key] = entry["team_id"]
        seen.add(native_id)
        events.update(event_keys)
        identities.add(identity)
        totals.extend(fact["xg"].values())
        days.append(payload["match_date"])
        historical_side = _native_team_side(target, native, side, required=False)
        if historical_side:
            selected = historical_side if field == "for" else (
                "away" if historical_side == "home" else "home")
            values.append(fact["xg"][selected])
        bindings += [ref] + native["bindings"]
    denominator = math.fsum(totals) / (2 * len(expected))
    if seen != set(expected) or not values or denominator <= 0 or not math.isfinite(denominator):
        raise ValueError("feature_population_denominator_or_team_missing")
    if target.get("fact"):
        for provider, event in _native_sources(target):
            for entry in event["teams"].values():
                key = (provider, _name_key(entry["source_name"]))
                if key in canonical_ids and canonical_ids[key] != entry["team_id"]:
                    raise ValueError("feature_population_target_team_identity_conflict")
    mean = math.fsum(values) / len(values)
    value = mean / denominator
    if not math.isfinite(value):
        raise ValueError("feature_population_rate_invalid")
    bindings = sorted({ref["record_id"]: ref for ref in bindings}.values(), key=lambda ref: ref["record_id"])
    return {"value": value, "unit": unit, "match_date": max(days),
            "sample_count": len(dependencies), "team_sample_count": len(values),
            "team_xg_per_match": mean, "league_xg_per_team_match": denominator,
            "queue_hash": digest(dependencies), "population_hash": digest(expected),
            "bindings": bindings, "population_scope": "complete_captured_understat_window",
            "exhaustive_league_history_proven": False}


def _calculate(repository, request, *, before):
    name = request.get("feature_name")
    rate = name in RATE_SPECS
    specs = RATE_SPECS if rate else SPECS
    if (request.get("transform_version") != (RATE_VERSION if rate else VERSION) or name not in specs
            or request.get("source_family") != ("native_league_history" if rate else "native_team_history")
            or not isinstance(request.get("provider_version"), str)
            or not request["provider_version"]):
        raise ValueError("feature_transform_spec_unknown")
    side, kind, field, unit = specs[name]
    if request.get("unit") != unit:
        raise ValueError("feature_transform_unit_invalid")
    target = _record(repository, request.get("target_fixture"), "fixture", before)
    fixture = target["payload"]
    identity_ref = request.get("target_identity")
    identity = _target_binding(repository, request, fixture, before=target["recorded_at"])
    if identity.get("qualification_mode") == "native_single_source_history_v1":
        raise ValueError("feature_transform_target_identity_invalid")
    proof = repository.get_record(fixture.get("evidence_id"))
    if fixture.get("evidence_id") is not None and (not proof or proof["kind"] != "fixture_evidence"):
        raise ValueError("feature_transform_target_proof_missing")
    proof_refs = []
    if proof:
        proof_ref = {"record_id": proof["record_id"], "payload_hash": proof["payload_hash"]}
        _record(repository, proof_ref, "fixture_evidence", target["recorded_at"])
        proof_refs = [proof_ref]
    from domain.evidence_records import evidence_eligible
    if ((proof and (not evidence_eligible(proof["payload"], as_of=target["recorded_at"])
            or any(proof["payload"].get("fixture", {}).get(key) != fixture.get(key)
                   for key in ("league", "season", "home_team", "away_team", "kickoff", "status"))))
            or target["entity"] != fixture.get("fixture_id")
            or fixture.get("fixture_id") != request.get("fixture_id")
            or fixture.get("league") != request.get("league")
            or any({"notstarted": "scheduled"}.get(identity[key].get("status"), identity[key].get("status"))
                   != fixture.get("status")
                   for key in ("fact", "corroborating_fact") if identity.get(key))):
        raise ValueError("feature_transform_target_identity_invalid")
    params = request.get("parameters")
    if not isinstance(params, dict) or set(params) != {"window_start", "cutoff_exclusive"}:
        raise ValueError("feature_transform_parameters_invalid")
    start, cutoff = (date.fromisoformat(params[key]) for key in ("window_start", "cutoff_exclusive"))
    if (start >= cutoff or cutoff != parse_time(fixture["kickoff"]).astimezone(BEIJING).date()
            or (cutoff - start).days > 730):
        raise ValueError("feature_transform_window_invalid")
    if rate:
        return _league_rate(repository, request, fixture, before=before, start=start, cutoff=cutoff,
                            bindings=list(identity["bindings"]) + [request["target_fixture"]] + proof_refs)
    if request.get("population_source") is not None:
        raise ValueError("feature_transform_population_not_supported")
    dependencies = request.get("dependencies")
    if not isinstance(dependencies, list) or not 1 <= len(dependencies) <= 1000:
        raise ValueError("feature_transform_inputs_missing")
    values, days, seen, bindings = [], [], set(), list(identity["bindings"]) + [
        request["target_fixture"]] + proof_refs
    native_events, match_identities = set(), set()
    for reference in dependencies:
        row = _record(repository, reference, kind, before)
        native = verify_native_leaf(repository, row, as_of=before, cutoff_date=cutoff.isoformat())
        payload, fact = row["payload"], native["fact"]
        match_day = date.fromisoformat(payload["match_date"])
        historical = _record(repository, payload["source_identity"], "fixture_evidence", before)["payload"]
        native_keys = _native_events(native)
        identity_key = (historical["fixture"]["league"], historical["fixture"]["season"],
                        historical["fixture"]["home_team"], historical["fixture"]["away_team"],
                        parse_time(historical["fixture"]["kickoff"]).astimezone(timezone.utc).isoformat())
        if (payload["league"] != fixture["league"] or historical["fixture"]["season"] != fixture["season"]
                or not start <= match_day < cutoff
                or row["entity"] == target["entity"] or row["entity"] in seen
                or native_keys & native_events or identity_key in match_identities):
            raise ValueError("feature_transform_team_window_or_duplicate_invalid")
        seen.add(row["entity"])
        native_events.update(native_keys)
        match_identities.add(identity_key)
        historical_side = _native_team_side(identity, native, side, required=True)
        selected = historical_side if field == "for" else ("away" if historical_side == "home" else "home")
        value = 1 if field == "count" else fact["xg" if kind == "xg_evidence" else "score"][selected]
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError("feature_transform_input_value_invalid")
        values.append(value)
        days.append(payload["match_date"])
        bindings += [reference] + native["bindings"]
    bindings = sorted({ref["record_id"]: ref for ref in bindings}.values(), key=lambda ref: ref["record_id"])
    # The receipt proves the explicitly frozen sample queue, not an exhaustive
    # league denominator or complete recent-history population.
    return {"value": len(values) if field == "count" else math.fsum(values) / len(values),
            "unit": unit, "match_date": max(days), "sample_count": len(values),
            "queue_hash": digest(dependencies), "bindings": bindings,
            "population_scope": "explicit_frozen_native_sample_queue"}


def verify_feature_transform(repository, row, *, as_of, cutoff_date=None):
    body = row["payload"]
    if row["kind"] != "feature_evidence" or body.get("schema") != "native_feature_evidence_v1":
        raise ValueError("feature_transform_receipt_missing")
    before = row["recorded_at"]
    if (not parse_time(before) or not parse_time(as_of) or parse_time(before) > parse_time(as_of)
            or row["entity"] != str(body.get("fixture_id")) + ":" + str(body.get("feature_name"))
            or not parse_time(body.get("available_at"))):
        raise ValueError("feature_transform_clock_or_entity_invalid")
    from domain.evidence_records import evidence_eligible
    if not evidence_eligible(body, as_of=as_of, cutoff_date=cutoff_date):
        raise ValueError("feature_transform_unavailable")
    code = _record(repository, body.get("transform_object"), "input_object", before)
    raw = load_input_object(repository, body["transform_object"]).encode("utf-8")
    current = Path(__file__).read_bytes()
    if raw != current or hashlib.sha256(raw).hexdigest() != body.get("transform_sha256"):
        raise ValueError("feature_transform_code_mismatch")
    input_clock = min(parse_time(before), parse_time(body["available_at"])).isoformat()
    computed = _calculate(repository, body, before=input_clock)
    if (body.get("receipt") != computed or type(body.get("value")) not in (int, float)
            or body["value"] != computed["value"] or body.get("match_date") != computed["match_date"]
            or (cutoff_date is not None and cutoff_date != body["parameters"]["cutoff_exclusive"])):
        raise ValueError("feature_transform_recomputed_value_or_cutoff_mismatch")
    return {**computed, "bindings": computed["bindings"] + [
        {"record_id": code["record_id"], "payload_hash": code["payload_hash"]}]}


def record_native_feature(repository, *, feature_name, target_fixture, target_identity,
                          dependencies, window_start, provider_version, population_source=None):
    """Derive both value and receipt in one transaction; no claimed-value argument."""
    rate = feature_name in RATE_SPECS
    specs = RATE_SPECS if rate else SPECS
    if feature_name not in specs:
        raise ValueError("feature_transform_spec_unknown")
    now = datetime.now(timezone.utc).isoformat()
    target = _record(repository, target_fixture, "fixture", now)["payload"]
    request = {"schema": "native_feature_evidence_v1", "feature_name": feature_name,
               "fixture_id": target["fixture_id"], "league": target["league"],
               "unit": specs[feature_name][3], "transform_version": RATE_VERSION if rate else VERSION,
               "source_family": "native_league_history" if rate else "native_team_history",
               "provider_version": provider_version,
               "target_fixture": target_fixture, "target_identity": target_identity,
               "dependencies": dependencies, "parameters": {
                   "window_start": window_start, "cutoff_exclusive":
                   parse_time(target["kickoff"]).astimezone(BEIJING).date().isoformat()},
               "verified": True, "event_time": now, "first_seen_at": now, "available_at": now}
    if population_source is not None:
        request["population_source"] = population_source
    with repository.transaction() as connection:
        view = _TransactionView(connection)
        computed = _calculate(view, request, before=now)
        code = store_input_object(repository, Path(__file__).read_text(), connection=connection)
        body = {**request, "value": computed["value"], "match_date": computed["match_date"],
                "receipt": computed, "transform_object": code, "transform_sha256": code["raw_sha256"]}
        ref = repository.append_in_transaction(connection, "feature_evidence",
            target["fixture_id"] + ":" + feature_name, body)
        verify_feature_transform(view, view.get_record(ref["record_id"]),
            as_of=datetime.now(timezone.utc).isoformat(),
            cutoff_date=request["parameters"]["cutoff_exclusive"])
    return ref
