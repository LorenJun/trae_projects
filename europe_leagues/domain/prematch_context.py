"""Optional prematch observations. Missing evidence never means zero load or model use."""
from copy import deepcopy
from datetime import timedelta

from domain.lineup_quality import classify_okooo_release
from domain.prediction_evidence import BEIJING, parse_time

SCHEMA = "prematch_context_observation_v1"


def cross_competition_load(bundle, target, *, as_of):
    """Count covered prior fixtures using provider IDs, excluding the target Beijing day."""
    missing = {"available": False, "reason": "missing_cross_competition_schedule",
               "scope": "cross_competition", "features": None, "model_consumed": False}
    if not bundle:
        return missing
    clock, kickoff = parse_time(as_of), parse_time(target.get("kickoff"))
    captured = parse_time(bundle.get("captured_at"))
    if not clock or not kickoff or not captured or not captured <= clock < kickoff:
        return {**missing, "reason": "invalid_or_postkickoff_capture"}
    coverage = bundle.get("coverage") or {}
    day = kickoff.astimezone(BEIJING).replace(hour=0, minute=0, second=0, microsecond=0)
    start = parse_time(coverage.get("start"))
    end = parse_time(coverage.get("end"))
    ids = [str(target.get(side+"_id") or "") for side in ("home", "away")]
    competitions = coverage.get("competition_ids") or []
    if (not all(ids) or ids[0] == ids[1] or not target.get("team_id_namespace")
            or bundle.get("team_id_namespace") != target["team_id_namespace"]
            or set(map(str, coverage.get("team_ids") or [])) != set(ids)
            or coverage.get("all_competitions") is not True or not competitions
            or not start or not end or start > day-timedelta(days=14) or end < day
            or not bundle.get("source")):
        return {**missing, "reason": "incomplete_coverage_or_identity"}
    events = bundle.get("events")
    if not isinstance(events, list):
        return {**missing, "reason": "missing_events"}
    prior, seen = [], set()
    for event in events:
        mid, when = event.get("event_id"), parse_time(event.get("kickoff"))
        teams = list(map(str, event.get("team_ids") or []))
        if (not mid or str(mid) in seen or not when or len(teams) != 2
                or teams[0] == teams[1] or not set(teams).intersection(ids)
                or str(event.get("competition_id")) not in set(map(str, competitions))):
            return {**missing, "reason": "invalid_or_duplicate_schedule_event"}
        seen.add(str(mid))
        if day-timedelta(days=14) <= when < day:
            if event.get("status") not in ("finished", "completed"):
                return {**missing, "reason": "unresolved_prior_fixture_status"}
            prior.append((event, when, teams))
    features = {}
    for side, team in zip(("home", "away"), ids):
        played = [(e, when) for e, when, teams in prior if team in teams]
        last = max((when for _, when in played), default=None)
        features[side] = {
            "fixtures_7d": sum(when >= day-timedelta(days=7) for _, when in played),
            "fixtures_14d": len(played),
            "days_since_previous_kickoff": (kickoff-last).total_seconds()/86400 if last else None,
            "previous_event_ids": [str(e["event_id"]) for e, _ in sorted(played, key=lambda x: x[1])]}
    return {"available": True, "reason": "covered_prior_day_schedule", "scope": "cross_competition",
            "features": features, "captured_at": captured.isoformat(), "source": bundle["source"],
            "coverage": deepcopy(coverage), "same_day_excluded": True, "model_consumed": False}


def observe(snapshot, target, *, as_of):
    """Validate the optional snapshot fields and expose only evidence-backed features."""
    kickoff, clock = parse_time(target.get("kickoff")), parse_time(as_of)
    lineup = snapshot.get("lineup") or snapshot.get("阵容")
    observed = {"available": False, "reason": "missing_lineup", "model_consumed": False}
    if lineup:
        proof = {"kickoff_at": target.get("kickoff"), "status": "scheduled",
                 "match_id": snapshot.get("match_id"), "home_team": snapshot.get("home_team"),
                 "away_team": snapshot.get("away_team")}
        classified = classify_okooo_release(lineup, identity_proof=proof, match_id=snapshot.get("match_id"))
        captured = parse_time(classified.get("captured_at"))
        allowed = bool(classified.get("confirmed") and classified.get("lineup_type") == "confirmed"
                       and classified.get("confirmation_basis") == "okooo_T60_refresh_policy"
                       and clock and kickoff and captured
                       and captured <= clock < kickoff)
        observed = {"available": allowed, "reason": classified["confirmation_basis"] if allowed
                    else "unverified_or_outside_prematch_window", "model_consumed": False,
                    "captured_at": classified.get("captured_at"),
                    "features": {side+"_player_ids": [str(p["player_id"])
                                 for p in classified[side+"_starting_xi"]]
                                 for side in ("home", "away")} if allowed else None}
    return {"schema": SCHEMA, "lineup": observed,
            "cross_competition_load": cross_competition_load(
                snapshot.get("cross_competition_schedule"), target, as_of=as_of),
            "injury_features": None, "formation_features": None, "observation_only": True,
            "probability_adjustment_applied": False, "production_qualified": False}
