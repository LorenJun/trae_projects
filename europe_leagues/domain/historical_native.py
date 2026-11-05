"""Understat 单源完赛历史资格；不声称独立核验或明确90分钟比分。"""
from datetime import datetime, timedelta, timezone
import re

from domain.evidence_records import evidence_eligible
from domain.prediction_evidence import parse_time
from storage.revisions import digest

SCHEMA = "native_single_source_history_v1"


def verify_historical_identity(repository, reference, fixture, *, before):
    from domain.native_qualification import (
        COMPETITIONS, FIXTURE_FIELDS, _record, _source_fact, _evidenced_name_binding,
    )
    row = _record(repository, reference, "fixture_evidence", before)
    mapping = row["payload"]
    if (mapping.get("schema") != SCHEMA or mapping.get("verified") is not True
            or not evidence_eligible(mapping, as_of=before)
            or mapping.get("fixture_id") != fixture.get("fixture_id")
            or digest(mapping.get("fixture")) != digest({key: fixture[key] for key in FIXTURE_FIELDS})
            or any(mapping.get(key) is not None for key in (
                "corroborating_source", "corroborating_event_id", "corroborating_provider",
                "translation_sources", "team_sources", "name_sources"))):
        raise ValueError("native_history_identity_unqualified")
    source, metadata, fact = _source_fact(
        repository, mapping.get("source_response"), mapping.get("provider_id"), row["recorded_at"])
    season = re.fullmatch(r"(\d{4})-(\d{2})", fixture["season"])
    kickoff, available = parse_time(fixture["kickoff"]), parse_time(mapping.get("available_at"))
    if (metadata["provider"] != "understat" or mapping.get("provider") != "understat"
            or fixture["league"] not in COMPETITIONS or not season
            or int(season[2]) != (int(season[1]) + 1) % 100
            or fact.get("native_competition") != COMPETITIONS[fixture["league"]][0]
            or fact.get("native_season") != season[1]
            or fixture.get("status") != "finished" or fact.get("status") != "finished"
            or not kickoff or parse_time(fact.get("kickoff")) != kickoff
            or not available or available < kickoff + timedelta(minutes=90)
            or parse_time(source["recorded_at"]) > available
            or mapping.get("native_home_team_id") != fact["teams"]["home"]["team_id"]
            or mapping.get("native_away_team_id") != fact["teams"]["away"]["team_id"]
            or fact["teams"]["home"]["team_id"] == fact["teams"]["away"]["team_id"]):
        raise ValueError("native_history_source_identity_mismatch")
    aliases = _evidenced_name_binding(fixture, ((metadata, fact),))
    if mapping.get("alias_binding") != aliases:
        raise ValueError("native_mapping_alias_binding_mismatch")
    return {"fact": fact, "corroborating_fact": None,
            "bindings": [reference, mapping["source_response"], metadata["body_object"]],
            "source_response": mapping["source_response"], "corroborating_source": None,
            "identity": reference, "identity_recorded_at": row["recorded_at"],
            "provider": "understat", "corroborating_provider": None,
            "alias_binding": aliases, "qualification_mode": SCHEMA}


def record_historical_identity(repository, fixture, *, source_response, provider_id):
    """由已捕获原文建立历史身份，现在入账，不回填赛前可用时间。"""
    from domain.native_qualification import (
        FIXTURE_FIELDS, _source_fact, _evidenced_name_binding, _TransactionView,
    )
    now = datetime.now(timezone.utc).isoformat()
    _, metadata, fact = _source_fact(repository, source_response, provider_id, now)
    payload = {"schema": SCHEMA, "fixture_id": fixture["fixture_id"],
               "fixture": {key: fixture[key] for key in FIXTURE_FIELDS},
               "provider": metadata["provider"], "provider_id": str(provider_id),
               "source_response": source_response,
               "native_home_team_id": fact["teams"]["home"]["team_id"],
               "native_away_team_id": fact["teams"]["away"]["team_id"],
               "alias_binding": _evidenced_name_binding(fixture, ((metadata, fact),)),
               "event_time": now, "first_seen_at": now, "available_at": now, "verified": True}
    with repository.transaction() as connection:
        reference = repository.append_in_transaction(
            connection, "fixture_evidence", "understat:history:" + str(provider_id), payload)
        verify_historical_identity(_TransactionView(connection), reference, fixture,
                                   before=datetime.now(timezone.utc).isoformat())
    return reference
