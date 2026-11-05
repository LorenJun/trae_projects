"""Identity-checked, Beijing-dated xG records; conflicting fixtures are quarantined."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import math

BEIJING = timezone(timedelta(hours=8))


def prior_xg_rows(matches, cutoff, *, repository=None, as_of=None, team=None):
    """日期外研究读取；冻结推理额外逐场核验不可变值、身份和依赖。"""
    from datetime import date
    from storage.frozen_inputs import snapshot_state
    state = snapshot_state()
    if state and repository is None:
        from storage.revisions import RevisionRepository
        base_dir = state.get("base_dir")
        repository = RevisionRepository(base_dir) if base_dir else None
        as_of = state.get("run_as_of")
    strict = state is not None or repository is not None or as_of is not None
    before = date.fromisoformat(str(cutoff)[:10])
    output = []
    for row in matches or []:
        try:
            if not isinstance(row, dict) or date.fromisoformat(row["date"]) >= before:
                continue
            values = (row.get("xg_for"), row.get("xga"))
            if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v)
                   or v < 0 for v in values):
                continue
            if strict:
                from domain.evidence_dependencies import feature_dependency_gate
                reference = row.get("evidence_reference")
                if not repository or not isinstance(reference, dict):
                    continue
                item = repository.get_record(reference.get("record_id"))
                payload = (item or {}).get("payload") or {}
                side = "home" if row.get("h_a") == "h" else "away" if row.get("h_a") == "a" else None
                other = "away" if side == "home" else "home"
                if (not item or item["kind"] != "xg_evidence" or not side or not team
                        or payload.get(side + "_team") != team
                        or payload.get(other + "_team") != row.get("opponent")
                        or payload.get("match_date") != row["date"]
                        or payload.get("source_id") != str(row.get("source_id"))
                        or payload.get(side + "_xg") != values[0]
                        or payload.get(other + "_xg") != values[1]
                        or not feature_dependency_gate(repository, reference, as_of=as_of,
                                                        cutoff_date=cutoff)["passed"]):
                    continue
            output.append(row)
        except (KeyError, TypeError, ValueError, OSError, OverflowError):
            continue
    return sorted(output, key=lambda row: (row["date"], str(row.get("source_id") or "")))


def crosscheck_fixtures(raw, fixtures, mapping, canonical=lambda x: x):
    from storage.revisions import digest
    indexed, sot_conflicts = {}, set()
    for fact in fixtures:
        key = (fact["date"], canonical(fact["home"]), canonical(fact["away"]))
        previous = indexed.get(key)
        if previous and any(previous.get(field) != fact.get(field)
                            for field in ("hg", "ag", "external_match_id", "match_time")):
            sot_conflicts.add(key)
        indexed.setdefault(key, fact)
    native_ids, native_fixtures = defaultdict(set), defaultdict(set)
    for row in raw.get("dates") or []:
        if not isinstance(row, dict) or not row.get("isResult"):
            continue
        source_id = str(row.get("id") or "")
        native_ids[source_id].add(digest(row))
        try:
            stamp = datetime.fromisoformat(row["datetime"])
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            key = (stamp.astimezone(BEIJING).date().isoformat(),
                   canonical(mapping[row["h"]["title"]]), canonical(mapping[row["a"]["title"]]))
            native_fixtures[key].add(source_id)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    accepted, conflicts, counts, seen = [], [], Counter(), set()
    for row in raw.get("dates") or []:
        if not isinstance(row, dict) or not row.get("isResult"):
            continue
        try:
            timestamp = datetime.fromisoformat(row["datetime"])
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            day = timestamp.astimezone(BEIJING).date().isoformat()
            home, away = (canonical(mapping[row[s]["title"]]) for s in ("h", "a"))
            hg, ag = (int(row["goals"][s]) for s in ("h", "a"))
            xh, xa = (float(row["xG"][s]) for s in ("h", "a"))
            if min(hg, ag, xh, xa) < 0 or not all(math.isfinite(x) for x in (xh, xa)):
                raise ValueError("invalid score/xG")
            key = (day, home, away)
            fact = indexed.get(key)
            source_id = str(row.get("id") or "")
            reason = ("source_id_conflict" if not source_id or len(native_ids[source_id]) > 1 else
                      "source_fixture_conflict" if len(native_fixtures[key]) > 1 else
                      "sot_identity_conflict" if key in sot_conflicts else
                      "no_exact_sot_identity" if fact is None else
                      "score_conflict" if (hg, ag) != (fact["hg"], fact["ag"]) else "")
            if reason:
                counts[reason] += 1
                conflicts.append({"source_id": row["id"], "date": day, "home": home,
                                  "away": away, "hg": hg, "ag": ag, "reason": reason})
                continue
            if key in seen:
                counts["duplicate"] += 1
                continue
            seen.add(key)
            accepted.append({**fact, "home": home, "away": away, "xh": xh, "xa": xa,
                             "source_id": str(row["id"]), "source_datetime": row["datetime"]})
        except (KeyError, TypeError, ValueError, OverflowError):
            counts["invalid_or_unmapped"] += 1
    return accepted, {"accepted": len(accepted), "excluded": dict(counts), "conflicts": conflicts}


def team_table(fixtures, previous=None):
    """Retain old seasons independently; active team means contain only matched current data."""
    history = defaultdict(list)
    for r in fixtures:
        for team, opponent, gf, ga, xf, xa, venue in (
            (r["home"], r["away"], r["hg"], r["ag"], r["xh"], r["xa"], "h"),
            (r["away"], r["home"], r["ag"], r["hg"], r["xa"], r["xh"], "a"),
        ):
            history[team].append({"date": r["date"], "opponent": opponent, "h_a": venue,
                                  "scored": gf, "missed": ga, "xg_for": xf, "xga": xa,
                                  "source_id": r["source_id"], "identity_verified": True,
                                  "evidence_reference": r.get("evidence_reference")})
    teams = {}
    for team, rows in history.items():
        rows.sort(key=lambda r: (r["date"], r["source_id"]))
        teams[team] = {"n": len(rows), "matches": rows,
                       "season_xg_for_avg": sum(r["xg_for"] for r in rows) / len(rows),
                       "season_xga_avg": sum(r["xga"] for r in rows) / len(rows)}
    seasons = dict((previous or {}).get("historical_seasons") or {})
    if previous and previous.get("season") and previous.get("season") != "2026":
        seasons[str(previous["season"])] = previous.get("teams") or {}
    return {"season": "2026", "teams": teams, "historical_seasons": seasons,
            "date_timezone": "Asia/Shanghai", "schema": "identity_checked_xg_v1"}


def matchup_xg(payload, home, away, cutoff, minimum=3):
    """Independent attack/xGA means from prior dates; no lambda-derived xG fallback."""
    from datetime import date
    date.fromisoformat(cutoff)
    means = {}
    for team in (home, away):
        rows = prior_xg_rows(((payload or {}).get("teams", {}).get(team) or {}).get("matches"),
                            cutoff, team=team)
        rows = sorted(rows, key=lambda r: r["date"], reverse=True)[:6]
        if len(rows) < minimum:
            return None, {"available": False, "reason": "insufficient_dated_xg",
                          "cutoff_exclusive": cutoff}
        means[team] = (sum(r["xg_for"] for r in rows)/len(rows),
                       sum(r["xga"] for r in rows)/len(rows))
    h, a = means[home], means[away]
    return ((h[0]+a[1])/2, (a[0]+h[1])/2), {
        "available": True, "source": "prior_date_understat_xg_xga",
        "cutoff_exclusive": cutoff, "team_means": means,
    }
