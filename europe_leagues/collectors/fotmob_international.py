"""Evidence-backed player international minutes; no inferred call-ups or travel."""
from datetime import timedelta
from time import monotonic
from urllib.parse import parse_qs, urlparse

from collectors.fotmob_prematch import AccessBlocked
from domain.fotmob_history import identifier
from domain.prediction_evidence import BEIJING, parse_time


def player_observation(data, player_id, club_id, target, source):
    data = data.get("data", data)
    clock, kickoff = parse_time(source.get("captured_at")), parse_time(target["kickoff"])
    if (not clock or not clock < kickoff or not source.get("sha256")
            or not source.get("raw_file") or source.get("status") != "parsed"
            or identifier(data["id"]) != str(player_id)
            or identifier(data["primaryTeam"]["teamId"]) != str(club_id)):
        raise ValueError("international_player_identity_or_time_conflict")
    day = kickoff.astimezone(BEIJING).replace(hour=0, minute=0, second=0, microsecond=0)
    start = day-timedelta(days=14)
    countries = [p["nationalTeamId"] for p in data.get("playerInformation", [])
                 if p.get("nationalTeamId") is not None]
    if len(set(countries)) != 1:
        raise ValueError("international_national_team_identity_missing")
    national = identifier(countries[0])
    if national == str(club_id):
        raise ValueError("international_club_national_identity_conflict")
    initial = data.get("initialMatchesPage") or {}
    rows = initial.get("matches")
    if not isinstance(rows, list) or not rows:
        raise ValueError("international_match_window_missing")
    times = [parse_time(r["matchDate"]["utcTime"]) for r in rows]
    previous = initial.get("previous")
    query = parse_qs(urlparse(previous or "").query, keep_blank_values=True)
    # Default unfiltered native page must bracket the whole observation window.
    if (any(t is None for t in times) or min(times) > start
            or (previous and (query.get("teamId") != [""] or query.get("leagueId") != [""]
                or not query.get("before") or float(query["before"][0]) > start.timestamp()))):
        raise ValueError("international_match_window_coverage_unproven")
    events, seen = [], set()
    for row, when in zip(rows, times):
        event = identifier(row["id"])
        if event in seen:
            raise ValueError("international_duplicate_player_event")
        seen.add(event)
        if not start <= when < day or event == str(target["id"]).split(":")[-1]:
            continue
        team, opponent = identifier(row["teamId"]), identifier(row["opponentTeamId"])
        if team == opponent:
            raise ValueError("international_event_identity_conflict")
        if team != national:
            continue
        minutes = row.get("minutesPlayed")
        if (type(minutes) not in (int, float) or not 0 <= minutes <= 130
                or row.get("playedInMatch") is not (minutes > 0)
                or type(row.get("homeScore")) is not int or type(row.get("awayScore")) is not int):
            raise ValueError("international_minutes_or_completion_unproven")
        events.append({"event_id": event, "kickoff": when.isoformat(), "minutes": minutes,
                       "national_team_id": national, "opponent_team_id": opponent,
                       "competition_id": identifier(row["leagueId"])})
    played = [e for e in events if e["minutes"] > 0]
    last = max((parse_time(e["kickoff"]) for e in played), default=None)
    return {"player_id": str(player_id), "club_id": str(club_id), "national_team_id": national,
            "available": True, "source": source, "events": events,
            "minutes_14d": sum(e["minutes"] for e in played),
            "appearances_14d": len(played), "last_national_kickoff": last.isoformat() if last else None,
            "hours_since_national_kickoff": (kickoff-last).total_seconds()/3600 if last else None,
            "coverage": {"start": start.isoformat(), "end": day.isoformat(),
                         "basis": "native_unfiltered_initial_page_bracket"},
            "arrival_time": None, "travel_hours": None}


def collect_players(capture, native, target, *, seconds=45):
    """Bound additional network work; missing players remain explicit, never zero."""
    deadline = monotonic()+seconds
    rows = {side: [] for side in ("home", "away")}
    errors = []
    for index in range(11):
        for side in ("home", "away"):
            team = (native.get("teams") or {}).get(side) or {}
            ids = team.get("starter_ids") or []
            if index >= len(ids):
                continue
            player = str(ids[index])
            if monotonic() >= deadline:
                errors.append({"side": side, "player_id": player, "reason": "capture_budget_exhausted"})
                continue
            try:
                data, source = capture.fetch("https://www.fotmob.com/players/"+player,
                    timeout=max(.1, min(5., deadline-monotonic())))
                rows[side].append(player_observation(data, player, team["team_id"], target, source))
            except AccessBlocked:
                raise
            except (ValueError, KeyError, TypeError, OSError) as exc:
                errors.append({"side": side, "player_id": player, "reason": str(exc)})
    return {"schema": "international_player_load_v1", "players": rows, "errors": errors,
            "confirmed_xi": native.get("confirmed_xi_available") is True,
            "scope": "observed_starting_players", "travel_evidence": "unknown"}
