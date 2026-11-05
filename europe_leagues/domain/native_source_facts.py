"""固定逐源解析器；原生观察与跨源身份、模型资格分账。"""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from urllib.parse import urlsplit

from domain.evidence_records import evidence_eligible
from domain.prediction_evidence import parse_time
from domain.source_capture import load_source_response, decode_source_document
from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionRepository, digest

VERSION = "native_source_facts_v1"


def _identifier(value):
    if type(value) not in (int, str) or not re.fullmatch(r"[1-9]\d*", str(value)):
        raise ValueError("native_id_invalid")
    return str(value)


def _number(value, *, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("native_value_invalid")
    try:
        result = float(value)
    except (ValueError, OverflowError):
        raise ValueError("native_value_invalid") from None
    if not math.isfinite(result) or result < 0 or (integer and not result.is_integer()):
        raise ValueError("native_value_invalid")
    return int(result) if integer else result


def _understat(row, competition, season):
    event_id = _identifier(row["id"])
    teams = {side: {"team_id": _identifier(row[key]["id"]),
                    "source_name": row[key]["title"]}
             for side, key in (("home", "h"), ("away", "a"))}
    if (teams["home"]["team_id"] == teams["away"]["team_id"]
            or any(not isinstance(team["source_name"], str) or not team["source_name"].strip()
                   for team in teams.values())):
        raise ValueError("native_team_identity_invalid")
    # Understat's native league datetime contract is UTC, never Beijing.
    if not isinstance(row["datetime"], str):
        raise ValueError("native_kickoff_invalid")
    kickoff = datetime.fromisoformat(row["datetime"])
    if kickoff.tzinfo is None:
        kickoff = kickoff.replace(tzinfo=timezone.utc)
    elif kickoff.utcoffset().total_seconds() != 0:
        raise ValueError("native_understat_timezone_conflict")
    if type(row["isResult"]) is not bool:
        raise ValueError("native_status_invalid")
    finished = row["isResult"]
    score = ({side: _number(row["goals"][key], integer=True)
              for side, key in (("home", "h"), ("away", "a"))} if finished else None)
    xg = ({side: _number(row["xG"][key])
           for side, key in (("home", "h"), ("away", "a"))} if finished else None)
    return {"native_event_id": event_id, "fact_type": "fixture",
            "native_competition": competition, "native_season": season,
            "teams": teams, "kickoff": kickoff.isoformat(),
            "status": "finished" if finished else "scheduled",
            "score": score, "score_period": "provider_unspecified" if finished else None,
            "xg": xg, "xg_unit": "expected_goals" if xg is not None else None,
            "missing": ["canonical_identity_unproven", "90minute_score_period_unproven"]}


def _sofascore_event(event):
    event_id = _identifier(event["id"])
    teams = {side: {"team_id": _identifier(event[side + "Team"]["id"]),
                    "source_name": event[side + "Team"].get("name")}
             for side in ("home", "away")}
    if teams["home"]["team_id"] == teams["away"]["team_id"]:
        raise ValueError("native_team_identity_invalid")
    timestamp = event["startTimestamp"]
    if type(timestamp) not in (int, float) or not math.isfinite(timestamp):
        raise ValueError("native_kickoff_invalid")
    kickoff = datetime.fromtimestamp(timestamp, timezone.utc)
    status = event["status"]["type"]
    if status not in ("finished", "notstarted", "inprogress", "postponed", "canceled", "interrupted"):
        raise ValueError("native_status_invalid")
    score = None
    missing = ["canonical_identity_unproven"]
    if status == "finished":
        try:
            values = [event[side + "Score"]["normaltime"] for side in ("home", "away")]
            if any(type(value) is not int or value < 0 for value in values):
                raise ValueError("native_90minute_score_invalid")
            score = dict(zip(("home", "away"), values))
        except KeyError:
            missing.append("90minute_score_missing")
    competition = ((event.get("tournament") or {}).get("uniqueTournament") or {}).get("id")
    return {"native_event_id": event_id, "fact_type": "fixture", "teams": teams,
            "native_competition": str(competition) if type(competition) is int else None,
            "native_season": (event.get("season") or {}).get("id"),
            "kickoff": kickoff.isoformat(), "status": status, "score": score,
            "score_period": "normaltime" if score is not None else None,
            "xg": None, "missing": missing}


def _sofascore_lineups(document, event_id):
    teams, missing = {}, ["canonical_identity_unproven", "native_fixture_kickoff_binding_required"]
    if document.get("confirmed") is not True:
        missing.append("lineup_confirmation_missing")
    seen = set()
    for side in ("home", "away"):
        entry = document[side]
        players = []
        for row in entry["players"]:
            player_id = _identifier(row["player"]["id"])
            if player_id in seen:
                raise ValueError("native_lineup_duplicate_player")
            seen.add(player_id)
            substitute = row.get("substitute")
            players.append({"player_id": player_id, "source_name": row["player"].get("name"),
                            "role": ("substitute" if substitute is True else "starter"
                                     if substitute is False else "unknown")})
        raw_id = (entry.get("team") or {}).get("id")
        team_id = _identifier(raw_id) if raw_id is not None else None
        if team_id is None:
            missing.append(side + "_native_team_id_missing")
        if not players:
            missing.append(side + "_lineup_empty")
        if any(player["role"] == "unknown" for player in players):
            missing.append(side + "_player_role_missing")
        teams[side] = {"team_id": team_id, "formation": entry.get("formation"), "players": players}
    if teams["home"]["team_id"] and teams["home"]["team_id"] == teams["away"]["team_id"]:
        raise ValueError("native_team_identity_invalid")
    return {"native_event_id": event_id, "fact_type": "lineup", "teams": teams,
            "confirmed": document.get("confirmed") is True, "missing": sorted(set(missing))}


def parse_native_document(document, metadata):
    """Only named native endpoints; invalid rows remain explicit batch failures."""
    provider = metadata["provider"]
    path = urlsplit(metadata["source_url"]).path
    rows, errors = [], []
    if provider == "okooo":
        if document.get("schema") != "okooo_native_schedule_v1":
            return [], [{"reason": "native_auxiliary_document_not_fixture"}]
        entries = document["fixtures"]
        parser = lambda entry: {key: value for key, value in entry.items() if key != "id"}
        pointers = ["/fixtures/" + str(index) for index in range(len(entries))]
    elif provider == "understat":
        match = re.fullmatch(r"/getLeagueData/(EPL|La_liga|Serie_A|Bundesliga|Ligue_1)/(\d{4})", path)
        if not match or metadata["source_entity"] != ":".join(match.groups()):
            return [], [{"reason": "native_endpoint_identity_unqualified"}]
        entries = document.get("dates")
        if not isinstance(entries, list):
            return [], [{"reason": "native_dates_schema_invalid"}]
        parser = lambda entry: _understat(entry, *match.groups())
        pointers = ["/dates/" + str(index) for index in range(len(entries))]
    elif provider == "sofascore":
        page_match = re.fullmatch(r"/football/match/[a-z0-9-]+/[A-Za-z0-9]+/?", path)
        match = re.fullmatch(r"/api/v1/event/([1-9]\d*)(/lineups)?", path)
        if page_match and metadata.get("document_format") == "sofascore_next_data_html":
            event_id = metadata["source_entity"].removeprefix("event:")
            entries = [document["props"]["pageProps"]["event"]]
            parser = _sofascore_event
            pointers = ["/props/pageProps/event"]
        elif match:
            event_id, suffix = match.groups()
            if metadata["source_entity"] not in (event_id, "event:" + event_id + (":lineups" if suffix else "")):
                return [], [{"reason": "native_endpoint_identity_unqualified"}]
            entries = [document if suffix else document.get("event")]
            parser = (lambda entry: _sofascore_lineups(entry, event_id)) if suffix else _sofascore_event
            pointers = ["" if suffix else "/event"]
        else:
            match = re.fullmatch(r"/api/v1/team/([1-9]\d*)/events/(last|next)/(\d+)", path)
            if not match or metadata["source_entity"] != "team:" + ":events:".join(
                    (match[1], match[2] + ":" + match[3])):
                return [], [{"reason": "native_endpoint_unsupported"}]
            entries = document.get("events")
            if not isinstance(entries, list):
                return [], [{"reason": "native_events_schema_invalid"}]
            parser = _sofascore_event
            pointers = ["/events/" + str(index) for index in range(len(entries))]
    else:
        return [], [{"reason": "native_provider_unsupported"}]
    ids = Counter(str(entry.get("id")) for entry in entries if isinstance(entry, dict))
    for pointer, entry in zip(pointers, entries):
        try:
            if not isinstance(entry, dict):
                raise ValueError("native_row_schema_invalid")
            if entry.get("id") is not None and ids[str(entry["id"])] > 1:
                raise ValueError("native_event_id_duplicate")
            fact = parser(entry)
            if provider == "sofascore" and page_match and fact["native_event_id"] != event_id:
                raise ValueError("native_endpoint_event_id_mismatch")
            if provider == "sofascore" and "/event/" in path and fact["native_event_id"] != match[1]:
                raise ValueError("native_endpoint_event_id_mismatch")
            if provider == "sofascore" and "/team/" in path and match[1] not in (
                    fact["teams"]["home"]["team_id"], fact["teams"]["away"]["team_id"]):
                raise ValueError("native_endpoint_team_id_mismatch")
            rows.append({**fact, "json_pointer": pointer})
        except (ValueError, KeyError, TypeError, OverflowError, OSError):
            errors.append({"json_pointer": pointer, "reason": "native_row_identity_or_value_invalid"})
    return rows, errors


def record_native_source_facts(base_dir, source_reference):
    """Re-reading raw captures derives facts now, never backdates native availability."""
    repository = RevisionRepository(base_dir)
    entity = source_reference["record_id"] + ":" + VERSION
    prior = repository.history("native_source_batch", entity)
    if prior:
        ref = {key: prior[-1][key] for key in ("record_id", "revision", "payload_hash")}
        load_native_source_batch(repository, ref)
        return ref
    raw, source = load_source_response(repository, source_reference)
    rows, errors = parse_native_document(decode_source_document(raw, source), source)
    now = datetime.now(timezone.utc).isoformat()
    source_observed = source.get("origin") == "network" and evidence_eligible(source, as_of=now)
    transform_raw = Path(__file__).read_bytes()
    transform = hashlib.sha256(transform_raw).hexdigest()
    with repository.transaction() as connection:
        transform_object = store_input_object(repository, transform_raw.decode("utf-8"), connection=connection)
        refs = []
        for row in rows:
            payload = {**row, "schema": VERSION, "provider": source["provider"],
                       "source_response": source_reference, "transform_sha256": transform,
                       "event_time": row.get("kickoff") or now, "first_seen_at": now,
                       "available_at": now if source_observed else None, "verified": False,
                       "source_published_at": None, "source_document_observed": source_observed,
                       "qualification_scope": "native_observation_only", "model_qualified": False}
            refs.append(repository.append_in_transaction(connection, "native_source_fact",
                source["provider"] + ":" + row["native_event_id"] + ":" + row["fact_type"],
                payload, idempotency_key=entity + ":" + row["json_pointer"]))
        return repository.append_in_transaction(connection, "native_source_batch", entity, {
            "schema": VERSION, "source_response": source_reference, "references": refs,
            "errors": errors, "parsed_rows": len(rows), "transform_sha256": transform,
            "transform_object": transform_object,
            "first_seen_at": now, "source_document_observed": source_observed,
            "canonical_identity_qualified": False, "model_qualified": False,
            "status": "PARTIAL" if errors and rows else "BLOCKED" if errors else "PARSED",
        }, idempotency_key=entity)


def load_native_source_batch(repository, reference):
    """Reparse source bytes; self-declared flags or edited derived values never qualify."""
    item = repository.get_record(reference.get("record_id"))
    body = (item or {}).get("payload") or {}
    if (not item or item["kind"] != "native_source_batch"
            or item["payload_hash"] != reference.get("payload_hash") or body.get("schema") != VERSION
            or body.get("transform_sha256") != hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
            or body.get("canonical_identity_qualified") is not False or body.get("model_qualified") is not False):
        raise ValueError("native_batch_binding_invalid")
    transform_raw = load_input_object(repository, body["transform_object"]).encode("utf-8")
    if hashlib.sha256(transform_raw).hexdigest() != body["transform_sha256"]:
        raise ValueError("native_transform_object_invalid")
    raw, source = load_source_response(repository, body["source_response"])
    rows, errors = parse_native_document(decode_source_document(raw, source), source)
    status = "PARTIAL" if errors and rows else "BLOCKED" if errors else "PARSED"
    if (body.get("parsed_rows") != len(rows) or body.get("errors") != errors
            or body.get("status") != status
            or item["entity"] != body["source_response"]["record_id"] + ":" + VERSION
            or len(body.get("references", [])) != len(rows)):
        raise ValueError("native_batch_source_rows_mismatch")
    clock = parse_time(body.get("first_seen_at"))
    observed = source.get("origin") == "network" and evidence_eligible(source, as_of=body["first_seen_at"])
    source_item = repository.get_record(body["source_response"]["record_id"])
    if (not clock or clock < parse_time(source_item["recorded_at"])
            or body.get("source_document_observed") != observed):
        raise ValueError("native_batch_source_clock_invalid")
    for row, ref in zip(rows, body["references"]):
        fact = repository.get_record(ref.get("record_id"))
        payload = (fact or {}).get("payload") or {}
        expected = {**row, "schema": VERSION, "provider": source["provider"],
                    "source_response": body["source_response"], "transform_sha256": body["transform_sha256"],
                    "event_time": row.get("kickoff") or body["first_seen_at"],
                    "first_seen_at": body["first_seen_at"], "available_at": body["first_seen_at"] if observed else None,
                    "verified": False, "source_published_at": None, "source_document_observed": observed,
                    "qualification_scope": "native_observation_only", "model_qualified": False}
        if (not fact or fact["kind"] != "native_source_fact" or fact["payload_hash"] != ref.get("payload_hash")
                or fact["entity"] != source["provider"] + ":" + row["native_event_id"] + ":" + row["fact_type"]
                or payload != expected or parse_time(fact["recorded_at"]) > parse_time(item["recorded_at"])
                or parse_time(fact["recorded_at"]) < clock):
            raise ValueError("native_fact_binding_invalid")
    return {**body, "raw_sha256": source["raw_sha256"], "source_rows_reverified": True}
