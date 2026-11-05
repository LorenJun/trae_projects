"""Read-only, dated rating challenger from actual fixture history."""

from collections import defaultdict
from datetime import date
import math


def rebuild_dated_ratings(rows, *, league, cutoff, canonicalize=lambda name: name):
    """All teams start at 1500; no current strength or undated rating enters history."""
    from domain.note_parsing import parse_score_to_winner

    cutoff = date.fromisoformat(cutoff).isoformat()
    fixtures, conflicts = {}, set()
    for row in rows:
        day = str(row.get("match_date") or "")[:10]
        if row.get("league") != league or not day or day >= cutoff:
            continue
        try:
            date.fromisoformat(day)
            score = str(row.get("score_text") or row.get("actual_score") or "").replace(":", "-").strip()
            winner = parse_score_to_winner(score)
            h, a = map(int, score.split("-"))
        except (ValueError, TypeError):
            continue
        if winner not in {"home", "draw", "away"} or min(h, a) < 0:
            continue
        home, away = canonicalize(row.get("home_team")), canonicalize(row.get("away_team"))
        if not home or not away or home == away:
            continue
        key = (day, home, away)
        if key in fixtures and fixtures[key] != (h, a):
            conflicts.add(key)
        fixtures[key] = (h, a)
    ratings = {}
    days = defaultdict(list)
    for (day, home, away), score in fixtures.items():
        if (day, home, away) not in conflicts:
            days[day].append((home, away, score))
    for day in sorted(days):
        # Freeze each day's inputs, including rare multiple fixtures for one team.
        deltas, games = defaultdict(lambda: {"elo":0.0, "glicko":0.0}), defaultdict(int)
        for home, away, (h,a) in sorted(days[day]):
            for team in (home,away):
                ratings.setdefault(team, {"elo":1500.0, "glicko":1500.0, "games":0})
                games[team] += 1
            outcome = 1.0 if h>a else 0.0 if h<a else 0.5
            for name, k in (("elo",32),("glicko",24)):
                expected = 1/(1+10**((ratings[away][name]-ratings[home][name]-100)/400))
                shift = k*(outcome-expected)
                deltas[home][name] += shift
                deltas[away][name] -= shift
        for team, delta in deltas.items():
            for name in ("elo","glicko"):
                ratings[team][name] = round(ratings[team][name]+delta[name],2)
                assert math.isfinite(ratings[team][name])
            ratings[team]["games"] += games[team]
            ratings[team]["latest_history_date"] = day
            ratings[team]["history_cutoff_exclusive"] = cutoff
            ratings[team]["source"] = "dated_results_constant_seed"
    return ratings, {"fixtures":sum(len(v) for v in days.values()),
                     "conflicting_fixtures_excluded":len(conflicts), "cutoff_exclusive":cutoff}
