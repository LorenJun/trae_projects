"""Freshness and confirmation gates for match-specific lineup adjustments."""

from datetime import datetime, timedelta

from domain.prediction_evidence import BEIJING, parse_time


def classify_okooo_release(lineup, *, identity_proof, match_id):
    """按澳客赛前一小时发布窗口分类；提前名单不升级，模型资格另行审计。"""
    result = dict(lineup)
    proof = identity_proof if isinstance(identity_proof, dict) else {}
    captured = parse_time(result.get("captured_at"))
    kickoff = parse_time(proof.get("kickoff_at"))
    result["confirmation_basis"] = "unverified"
    result["model_qualified"] = False
    if result.get("lineup_type") == "predicted":
        result["confirmation_basis"] = "provider_predicted"
        return result
    if (not captured or not kickoff or proof.get("status") != "scheduled"
            or str(proof.get("match_id") or "") != str(match_id)
            or str(result.get("match_id") or "") != str(match_id)):
        result.update(lineup_type="unverified", confirmed=False)
        return result
    players = [result.get(side + "_starting_xi") or [] for side in ("home", "away")]
    ids = [str(player.get("player_id") or "") for team in players for player in team]
    teams = result.get("source_teams") or []
    same_name = lambda a, b: "".join(str(a).split()).casefold() == "".join(str(b).split()).casefold()
    if (any(len(team) != 11 for team in players) or len(set(ids)) != 22
            or any(not value.isdigit() or int(value) < 1 for value in ids)
            or len(teams) != 2
            or not same_name(teams[0], proof.get("home_team"))
            or not same_name(teams[1], proof.get("away_team"))):
        result.update(lineup_type="unverified", confirmed=False,
                      confirmation_basis="incomplete_or_mismatched_xi")
        return result
    remaining = kickoff - captured
    result["kickoff_at"] = kickoff.isoformat()
    result["minutes_to_kickoff"] = remaining.total_seconds() / 60
    if timedelta(0) < remaining <= timedelta(hours=1):
        result.update(lineup_type="confirmed", confirmed=True,
                      confirmation_basis="okooo_T60_refresh_policy")
    else:
        result.update(lineup_type="unverified", confirmed=False,
                      confirmation_basis="early_comparison" if remaining > timedelta(hours=1)
                      else "postkickoff_capture")
    return result


def lineup_reference_time(match_date, as_of_time=None):
    """历史计算按比赛日零点截止，避免今天的阵容进入旧比赛。"""
    now = datetime.now(BEIJING)
    reference = parse_time(as_of_time) if as_of_time else now
    match_day = parse_time(str(match_date or "")[:10])
    if reference is None or match_day is None:
        return "invalid_lineup_reference"
    reference = min(reference, now)
    if match_day.date() < now.date():
        reference = min(reference, match_day)
    return reference.isoformat()


def assess_lineup(lineup, *, as_of_time=None, match_id="", max_age_hours=6):
    lineup = lineup if isinstance(lineup, dict) else {}
    kind = str(lineup.get("lineup_type") or "").lower()
    if lineup.get("confirmed") is True:
        kind = "confirmed"
    result = {"allowed": False, "lineup_type": kind or "unverified", "reason": "unverified_lineup"}
    if not (lineup.get("found") or lineup.get("available")):
        result["reason"] = "missing_lineup"
        return result
    if kind != "confirmed":
        result["reason"] = "predicted_lineup" if kind == "predicted" else "unverified_lineup"
        return result
    captured = parse_time(lineup.get("captured_at"))
    reference = parse_time(as_of_time) if as_of_time else datetime.now(BEIJING)
    if captured is None or reference is None:
        result["reason"] = "missing_or_invalid_lineup_time"
        return result
    age = reference - captured
    if age < timedelta(0) or age > timedelta(hours=max_age_hours):
        result["reason"] = "future_lineup" if age < timedelta(0) else "stale_lineup"
        return result
    actual_id = str(lineup.get("match_id") or "")
    if match_id and actual_id != str(match_id):
        result["reason"] = "lineup_match_mismatch"
        return result
    result.update(allowed=True, reason="confirmed_fresh", captured_at=captured.isoformat())
    return result
