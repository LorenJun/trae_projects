"""Native prematch context capture; no prediction, weights, or publication side effects."""
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
import time
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

import requests

from domain.fotmob_history import identifier, page, utc
from domain.prediction_evidence import BEIJING, parse_time
from domain.prematch_context import cross_competition_load

SCHEMA = "fotmob_prematch_context_capture_v1"


class AccessBlocked(ValueError):
    pass


class Capture:
    """Fresh requests only; preserve received bytes, time and failures without retry."""
    def __init__(self, output):
        self.root = Path(output)
        self.root.mkdir(parents=True, exist_ok=False)
        (self.root / "raw").mkdir()
        self.sources = []
        self.session = requests.Session()
        self.deadline = None

    def request_timeout(self, timeout=30):
        from runtime.prediction_progress import remaining_seconds
        remaining = remaining_seconds(timeout, reserve=60)
        if self.deadline is not None:
            remaining = min(remaining, self.deadline - time.monotonic())
        if remaining <= 0:
            raise ValueError("context_capture_budget_exhausted")
        return (min(5, remaining / 4), min(15, remaining / 2))

    def fetch(self, url, *, redirects_remaining=1, timeout=30):
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "www.fotmob.com":
            raise ValueError("context_source_host_invalid")
        started = datetime.now(timezone.utc).isoformat()
        try:
            response = self.session.get(url, timeout=self.request_timeout(timeout), allow_redirects=False)
        except requests.RequestException as exc:
            self.sources.append({"url": url, "requested_at": started,
                                 "captured_at": datetime.now(timezone.utc).isoformat(),
                                 "status": "transport_failed", "error": type(exc).__name__})
            raise ValueError("context_transport_failed") from exc
        body = response.content
        sha = hashlib.sha256(body).hexdigest()
        name = f"raw/{len(self.sources):03d}_{sha[:16]}.html.gz"
        (self.root / name).write_bytes(gzip.compress(body, mtime=0))
        source = {"url": url, "final_url": response.url, "requested_at": started,
                  "captured_at": datetime.now(timezone.utc).isoformat(),
                  "http_status": response.status_code, "raw_file": name,
                  "sha256": sha, "bytes": len(body), "status": "received",
                  "redirect_location": response.headers.get("Location")}
        self.sources.append(source)
        if response.status_code in (401, 403, 429):
            source["status"] = "access_blocked"
            raise AccessBlocked("fotmob_http_" + str(response.status_code))
        if response.status_code in (301, 302, 307, 308):
            destination = urljoin(url, source["redirect_location"] or "")
            if (redirects_remaining < 1 or destination == url
                    or urlparse(destination).hostname != "www.fotmob.com"
                    or urlparse(destination).scheme != "https"):
                source["status"] = "redirect_rejected"
                raise ValueError("context_redirect_invalid_or_limit")
            source["status"] = "native_same_host_redirect"
            data, final_source = self.fetch(destination, redirects_remaining=redirects_remaining-1, timeout=timeout)
            return data, {**final_source, "redirect_source": source}
        if response.status_code != 200:
            source["status"] = "http_failed"
            raise ValueError("fotmob_http_" + str(response.status_code))
        try:
            data = page(body)
        except (ValueError, KeyError, TypeError) as exc:
            source["status"] = "parse_failed"
            raise ValueError("context_native_page_parse_failed") from exc
        source["status"] = "parsed"
        return data, source


def match_context(data, target, source):
    """Check league/team/order/time/status; preserve predicted XI and absence uncertainty."""
    general, header = data["general"], data["header"]
    status = header["status"]
    kickoff = parse_time(target["kickoff"])
    captured = parse_time(source["captured_at"])
    event_id = target["native_event_id"]
    expected_ids = [target["teams"][side]["team_id"] for side in ("home", "away")]
    if (identifier(general["matchId"]) != event_id
            or identifier(general["leagueId"]) != target["native_competition"]
            or [identifier(general[side+"Team"]["id"]) for side in ("home", "away")] != expected_ids
            or [identifier(t["id"]) for t in header["teams"]] != expected_ids
            or utc(general["matchTimeUTCDate"]) != target["kickoff"]
            or utc(status["utcTime"]) != target["kickoff"]
            or general.get("started") is not False or general.get("finished") is not False
            or status.get("started") is not False or status.get("finished") is not False
            or status.get("cancelled") is not False or status.get("awarded") is True
            or not captured or not kickoff or captured >= kickoff):
        raise ValueError("prematch_match_identity_time_or_status_conflict")
    lineup = data.get("content", {}).get("lineup")
    result = {"identity_verified": True, "captured_at": source["captured_at"],
              "source": source, "lineup_type": None, "confirmed_xi_available": False,
              "lineup_reason": "missing_lineup", "teams": {}, "model_consumed": False}
    if not isinstance(lineup, dict):
        return result
    if identifier(lineup["matchId"]) != event_id:
        raise ValueError("prematch_lineup_event_conflict")
    kind = lineup.get("lineupType")
    result.update(lineup_type=kind, lineup_reason="provider_predicted" if kind == "predicted"
                  else "provider_confirmation_missing")
    all_ids = []
    for side, expected in zip(("home", "away"), expected_ids):
        team = lineup[side+"Team"]
        if identifier(team["id"]) != expected:
            raise ValueError("prematch_lineup_team_conflict")
        starters = team.get("starters")
        ids = [identifier(p["id"]) for p in starters] if isinstance(starters, list) else []
        if len(set(ids)) != len(ids):
            raise ValueError("prematch_lineup_duplicate_player")
        all_ids.extend(ids)
        absent = team.get("unavailable")
        result["teams"][side] = {
            "team_id": expected, "starter_ids": ids, "formation_observed": team.get("formation"),
            "absences_available": isinstance(absent, list),
            "absence_reason": "provider_list_observed_not_definite_absence" if isinstance(absent, list)
                              else "missing_provider_absence_list",
            "unavailable_observations": [
                {"player_id": identifier(p["id"]), "name": p.get("name"),
                 "provider_status": p.get("unavailability"),
                 "definite_absence": None}
                for p in absent] if isinstance(absent, list) else None}
    complete = (all(len(t["starter_ids"]) == 11 for t in result["teams"].values())
                and len(set(all_ids)) == 22)
    # Only explicit provider confirmation; no time-based promotion of predicted XI.
    remaining = (kickoff-captured).total_seconds()
    result["minutes_to_kickoff"] = remaining/60
    result["confirmed_xi_available"] = kind == "confirmed" and complete and 0 < remaining <= 3600
    if result["confirmed_xi_available"]:
        result["lineup_reason"] = "provider_confirmed_complete_xi"
    elif not complete:
        result["lineup_reason"] = "incomplete_xi"
    elif remaining > 3600:
        result["lineup_reason"] = "before_real_lineup_release_window"
    return result


def team_schedule(data, team_id, target, source):
    """Unwrap native fallback, audit unfiltered coverage and retain only prior-day events."""
    data = data.get("fallback", {}).get("team-"+team_id, data)
    if identifier(data["details"]["id"]) != team_id:
        raise ValueError("prematch_schedule_team_conflict")
    fixtures = data["fixtures"]
    rows = fixtures["allFixtures"]["fixtures"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("prematch_schedule_empty")
    day = parse_time(target["kickoff"]).astimezone(BEIJING).replace(
        hour=0, minute=0, second=0, microsecond=0)
    start = day - timedelta(days=14)
    events, seen, times, target_seen = [], set(), [], False
    for row in rows:
        event = identifier(row["id"])
        when = parse_time(utc(row["status"]["utcTime"]))
        ids = [identifier(row[side]["id"]) for side in ("home", "away")]
        if event in seen or team_id not in ids or ids[0] == ids[1]:
            raise ValueError("prematch_schedule_duplicate_or_team_conflict")
        seen.add(event)
        times.append(when)
        if event == target["native_event_id"]:
            expected = [target["teams"][side]["team_id"] for side in ("home", "away")]
            if ids != expected or when != parse_time(target["kickoff"]):
                raise ValueError("prematch_schedule_target_conflict")
            s = row["status"]
            if (s.get("started") is not False or s.get("finished") is not False
                    or s.get("cancelled") is not False or s.get("awarded") is True):
                raise ValueError("prematch_schedule_target_status_conflict")
            target_seen = True
        if start <= when < day:
            s = row["status"]
            state = ("finished" if s.get("finished") is True and s.get("cancelled") is False
                     and s.get("awarded") is False else "unresolved")
            events.append({"event_id": event, "kickoff": when.isoformat(), "team_ids": ids,
                           "competition_id": identifier(row["tournament"]["leagueId"]),
                           "competition_name": row["tournament"].get("name"), "status": state})
    # Native unfiltered listing must bracket the window; pagination cannot hide its start.
    previous = fixtures.get("previousFixturesUrl")
    before = (parse_qs(urlparse(previous or "").query).get("beforeTimestamp") or [None])[0]
    if (not target_seen or min(times) > start or max(times) < day
            or (previous and (before is None
                or datetime.fromtimestamp(int(before), timezone.utc) > start))):
        raise ValueError("prematch_schedule_window_coverage_unproven")
    return {"team_id": team_id, "source": source, "events": events,
            "coverage_basis": "native_unfiltered_allFixtures_window_bracket",
            "start": start.isoformat(), "end": day.isoformat(),
            "listed_events": len(rows), "previous_fixtures_url": previous}


def load_observation(schedules, target, *, as_of):
    """Pass real schedule data into the existing optional context domain interface."""
    combined = {}
    for schedule in schedules:
        for event in schedule["events"]:
            key = event["event_id"]
            if key in combined and combined[key] != event:
                raise ValueError("prematch_cross_team_event_conflict")
            combined[key] = event
    ids = [target["teams"][side]["team_id"] for side in ("home", "away")]
    competitions = sorted({e["competition_id"] for e in combined.values()})
    # No fixtures requires an explicit scope from the audited team page, not an empty guess.
    if not competitions:
        competitions = [target["native_competition"]]
    bundle = {"captured_at": max(s["source"]["captured_at"] for s in schedules),
              "source": [s["source"] for s in schedules], "team_id_namespace": "fotmob",
              "coverage": {"start": schedules[0]["start"], "end": schedules[0]["end"],
                           "team_ids": ids, "all_competitions": True,
                           "competition_ids": competitions,
                           "basis": "provider_native_unfiltered_listing_single_source"},
              "events": list(combined.values())}
    domain_target = {"kickoff": target["kickoff"], "home_id": ids[0], "away_id": ids[1],
                     "team_id_namespace": "fotmob"}
    return bundle, cross_competition_load(bundle, domain_target, as_of=as_of)
