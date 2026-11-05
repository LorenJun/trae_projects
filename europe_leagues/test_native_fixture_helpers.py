"""仅临时账本使用的双供应商原文；实际捕获、事务与核验全部执行。"""
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import json
from unittest.mock import patch

from domain.native_qualification import COMPETITIONS, record_native_identity, record_native_leaf
from domain.source_capture import capture_json_response
from test_v2_source_capture import response


@contextmanager
def native_clock(at):
    with ExitStack() as stack:
        for name in ("storage.revisions", "domain.source_capture", "domain.native_qualification",
                     "domain.feature_transforms", "domain.historical_native",
                     "scripts.capture_understat_history"):
            fake = stack.enter_context(patch(name + ".datetime", wraps=datetime))
            fake.now.return_value = at
        yield


def native_sources(repository, fixture, *, at, home=1, away=0, event_id=900,
                   sofa_changes=None, under_changes=None):
    kickoff = datetime.fromisoformat(fixture["kickoff"]).astimezone(timezone.utc)
    competition, sofa_competition = COMPETITIONS[fixture["league"]]
    year = fixture["season"][:4]
    sofa = {"id": event_id, "status": {"type": "finished"},
            "startTimestamp": kickoff.timestamp(),
            "homeTeam": {"id": 1001, "name": fixture["home_team"]},
            "awayTeam": {"id": 1002, "name": fixture["away_team"]},
            "homeScore": {"normaltime": home}, "awayScore": {"normaltime": away},
            "tournament": {"uniqueTournament": {"id": int(sofa_competition)}},
            "season": {"id": 999, "name": year + "/" + str(int(year) + 1)}}
    under = {"id": str(event_id + 1000), "isResult": True,
             "datetime": kickoff.strftime("%Y-%m-%d %H:%M:%S"),
             "h": {"id": "21", "title": fixture["home_team"]},
             "a": {"id": "22", "title": fixture["away_team"]},
             "goals": {"h": str(home), "a": str(away)}, "xG": {"h": "1.2", "a": "0.7"}}
    sofa.update(sofa_changes or {})
    under.update(under_changes or {})
    with native_clock(at):
        url = "https://api.sofascore.com/api/v1/event/" + str(event_id)
        _, sofa_ref = capture_json_response(
            response(json.dumps({"event": sofa}).encode(), url=url),
            base_dir=repository.path.parents[2], provider="sofascore", source_url=url, entity=str(event_id))
        url = "https://understat.com/getLeagueData/" + competition + "/" + year
        _, under_ref = capture_json_response(
            response(json.dumps({"dates": [under]}).encode(), url=url),
            base_dir=repository.path.parents[2], provider="understat", source_url=url,
            entity=competition + ":" + year)
    return sofa_ref, under_ref, str(event_id), str(event_id + 1000)


def native_leaf(repository, fixture, *, at, kind="result_evidence", **options):
    sofa, under, sofa_id, under_id = native_sources(repository, fixture, at=at, **options)
    primary, secondary, event, other_event = (
        (sofa, under, sofa_id, under_id) if kind == "result_evidence"
        else (under, sofa, under_id, sofa_id))
    with native_clock(at):
        identity = record_native_identity(repository, fixture, source_response=primary,
            provider_id=event, corroborating_source=secondary, corroborating_event_id=other_event)
        return record_native_leaf(repository, identity, kind=kind)


def native_target(repository, fixture, *, at, event_id=800):
    """原生双源未开赛目标及实际fixture修订。"""
    from storage.fixtures import FixtureRepository
    sofa, under, sofa_id, under_id = native_sources(repository, fixture, at=at, event_id=event_id,
        sofa_changes={"status": {"type": "notstarted"}},
        under_changes={"isResult": False})
    with native_clock(at):
        identity = record_native_identity(repository, fixture, source_response=sofa,
            provider_id=sofa_id, corroborating_source=under, corroborating_event_id=under_id)
        reference = FixtureRepository(repository.path.parents[2]).revise(
            fixture, provider="sofascore", provider_id=sofa_id, evidence_id=identity["record_id"],
            now=at.isoformat(), key=fixture["fixture_id"])
    return reference, identity
