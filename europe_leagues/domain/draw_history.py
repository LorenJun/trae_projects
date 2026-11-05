"""Real current-season goals/xG for formal draw inference and dated reconstruction."""

from collections import Counter, defaultdict
from datetime import date, datetime, timezone
import json
from storage.frozen_inputs import read_text
import math
from pathlib import Path

from collectors.aliasing import load_team_alias_map, normalize_team_name
from domain.draw_research import GOALS, XG, historical_features
from domain.prospective_validation import fingerprint

VERSION = "current_season_draw_history_v1"
ADAPTIVE_PACE_VERSION = "league_early_season_pace_v1"
ADAPTIVE_PACE_LEAGUES = ("bundesliga", "ligue_1")


def team_pace(history, team, cutoff, *, fields):
    """Disjoint dated windows; shrink a short-window change toward no change."""
    date.fromisoformat(cutoff)
    rows = sorted((r for r in history.get(team, []) if r["date"] < cutoff),
                  key=lambda r: r["date"])
    if len(rows) < 4:
        return None, {"mode": "insufficient_history", "n": len(rows),
                      "minimum_matches": 4}
    mature = len(rows) >= 8
    window = 5 if mature else min(3, len(rows) // 2)
    recent, older = rows[-window:], rows[-2 * window:-window]
    mean = lambda rs: sum(sum(r[k] for k in fields) for r in rs) / len(rs)
    change = mean(recent) - mean(older)
    confidence = 1. if mature else min(len(recent), len(older)) / 5.
    return change, {
        "mode": "mature_five_match" if mature else "early_disjoint_short",
        "n": len(rows), "recent_n": len(recent), "older_n": len(older),
        "recent_dates": [r["date"] for r in recent],
        "older_dates": [r["date"] for r in older],
        "raw_change": change, "confidence": confidence,
    }


def adaptive_pace(goals, xgs, home, away, cutoff):
    """Versioned goal/xG pace; retain missingness when either side lacks four facts."""
    values, audit = {}, {"version": ADAPTIVE_PACE_VERSION, "sources": {}}
    for name, history, fields in (("goal", goals, ("gf", "ga")),
                                  ("xg", xgs, ("xf", "xa"))):
        h, ha = team_pace(history, home, cutoff, fields=fields)
        a, aa = team_pace(history, away, cutoff, fields=fields)
        confidence = min(ha.get("confidence", 0.), aa.get("confidence", 0.))
        raw = (h + a) / 2. if h is not None and a is not None else None
        values[f"{name}_pace_adaptive"] = raw * confidence if raw is not None else None
        audit["sources"][name] = {"home": ha, "away": aa, "raw_change": raw,
                                  "confidence": confidence, "available": raw is not None}
    audit["available"] = all(s["available"] for s in audit["sources"].values())
    return values, audit


def season_start(cutoff):
    day = date.fromisoformat(cutoff)
    return date(day.year if day.month >= 7 else day.year - 1, 7, 1).isoformat()


def real_history(fixtures, payload, *, cutoff, canonical=lambda x: x):
    """Cross-check each xG side with SoT; never use aggregates or prior seasons."""
    start = season_start(cutoff)
    facts, conflicts = {}, set()
    counts = Counter()
    for row in fixtures:
        try:
            day = date.fromisoformat(row["date"]).isoformat()
            if not start <= day < cutoff:
                continue
            home, away = canonical(row["home"]), canonical(row["away"])
            hg, ag = int(row["hg"]), int(row["ag"])
            if min(hg, ag) < 0 or home == away:
                raise ValueError("invalid_fixture")
            key = (day, home, away)
            value = (hg, ag)
            if key in facts and facts[key] != value:
                conflicts.add(key)
            facts[key] = value
        except (KeyError, TypeError, ValueError, OverflowError):
            counts["invalid_fixture"] += 1
    for key in conflicts:
        facts.pop(key, None)
    counts["conflicting_fixtures"] = len(conflicts)
    goals, xgs = defaultdict(list), defaultdict(list)
    for (day, home, away), (hg, ag) in facts.items():
        goals[home].append({"date": day, "gf": hg, "ga": ag})
        goals[away].append({"date": day, "gf": ag, "ga": hg})
    if (payload.get("schema") != "identity_checked_xg_v1"
            or str(payload.get("season")) != start[:4]
            or payload.get("date_timezone") != "Asia/Shanghai"
            or not payload.get("source_sha256")):
        counts["untrusted_xg_envelope"] += 1
        return goals, xgs, dict(counts)
    records, bad = {}, set()
    for team, info in payload.get("teams", {}).items():
        for row in info.get("matches") or []:
            try:
                day = date.fromisoformat(row["date"]).isoformat()
                if not start <= day < cutoff:
                    continue
                name, opponent = canonical(team), canonical(row["opponent"])
                if row["h_a"] not in ("h", "a") or row.get("identity_verified") is not True:
                    raise ValueError("unverified_xg_identity")
                home, away = (name, opponent) if row["h_a"] == "h" else (opponent, name)
                score = (row["scored"], row["missed"])
                expected = facts.get((day, home, away))
                if row["h_a"] == "a":
                    score = score[::-1]
                if expected is None or score != expected:
                    raise ValueError("xg_sot_conflict")
                xf, xa = float(row["xg_for"]), float(row["xga"])
                if min(xf, xa) < 0 or not all(math.isfinite(v) for v in (xf, xa)):
                    raise ValueError("invalid_xg")
                value = (xf, xa) if row["h_a"] == "h" else (xa, xf)
                key = (day, home, away)
                if not row.get("source_id"):
                    raise ValueError("missing_xg_source_id")
                record = (value, str(row["source_id"]))
                if key in records and records[key] != record:
                    bad.add(key)
                records[key] = record
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                counts[str(exc)] += 1
    for key in bad:
        records.pop(key, None)
    counts["conflicting_xg_duplicates"] = len(bad)
    for (day, home, away), ((xh, xa), source_id) in records.items():
        hg, ag = facts[(day, home, away)]
        xgs[home].append({"date": day, "gf": hg, "ga": ag, "xf": xh, "xa": xa,
                          "source_id": source_id})
        xgs[away].append({"date": day, "gf": ag, "ga": hg, "xf": xa, "xa": xh,
                          "source_id": source_id})
    counts.update(goal_fixtures=len(facts), xg_fixtures=len(records))
    return goals, xgs, dict(counts)


class DrawHistoryProvider:
    def __init__(self, base_dir):
        self.base = Path(base_dir)

    def features(self, *, league, home, away, cutoff):
        from result_manager import ResultManager
        aliases = load_team_alias_map(str(self.base))
        canonical = lambda name: normalize_team_name(league, name, aliases)
        manager = ResultManager(str(self.base))
        fixtures = []
        for row in manager._iter_teams_rows():
            if row["league"] != league or "进行中" in str(row.get("note") or ""):
                continue
            score = manager._parse_completed_score(row["score_text"])
            if score is not None:
                fixtures.append({"date": row["match_date"], "home": row["home_team"],
                                 "away": row["away_team"], "hg": score[0], "ag": score[1]})
        source = self.base/league/"team_xg_understat.json"
        try:
            payload = json.loads(read_text(source))
            retrieved = datetime.fromisoformat(payload["retrieved_at"])
            if retrieved.tzinfo is None or retrieved > datetime.now(timezone.utc):
                raise ValueError("invalid_xg_retrieval_time")
        except (OSError, KeyError, TypeError, ValueError):
            payload = {}
        goals, xgs, exclusions = real_history(fixtures, payload, cutoff=cutoff,
                                              canonical=canonical)
        values, history, _ = historical_features(
            goals, xgs, canonical(home), canonical(away), cutoff)
        pace_audit = None
        if league in ADAPTIVE_PACE_LEAGUES:
            pace_values, pace_audit = adaptive_pace(
                goals, xgs, canonical(home), canonical(away), cutoff)
            values.update(pace_values)
        available = {name: all(history[name][side] is not None
                               and history[name][side]["n"] >= 3 for side in ("home", "away"))
                     for name in ("goal", "xg")}
        audit = {"version": VERSION, "season_start": season_start(cutoff),
                 "cutoff_exclusive": cutoff, "history": history,
                 "availability": available, "exclusions": exclusions,
                 "source_sha256": payload.get("source_sha256"),
                 "retrieved_at": payload.get("retrieved_at"),
                 "provenance": "current_season_sot_and_identity_checked_understat",
                 "dated_history_sha256": fingerprint([dict(goals), dict(xgs)]),
                 "missing_features": [k for k in (*GOALS, *XG) if values.get(k) is None]}
        if pace_audit is not None:
            audit["adaptive_pace"] = pace_audit
            audit["profile_availability"] = {"adaptive_pace": pace_audit["available"]}
            audit["missing_features"].extend(
                k for k in ("goal_pace_adaptive", "xg_pace_adaptive") if values[k] is None)
        return values, audit
