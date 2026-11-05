"""补采同源射门原文，核验身份并生成严格赛前的机会质量变化。"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from threading import local

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np

HEADERS = {"User-Agent": "Mozilla/5.0", "X-Requested-With": "XMLHttpRequest"}
NAMES = ["shots", "mean_xg", "big_chances", "openplay_xg", "setpiece_xg",
         "box_shots", "early_xg", "late_xg", "zero_goal_probability",
         "xg_variance", "headed_xg", "goal_minus_xg", "event_xg_available"]
DEFAULTS = np.array([10., .1, 1., 1., .2, 6., .4, .4, .35, .01, .2, 0., 0.])


def normalize(doc):
    # Some native records repeat whole player/shot rows with new row IDs.
    # Deduplicate exact consumed-field copies corroborated by duplicate players.
    rosters, shots, evidence = {}, {}, {}
    for key in ("h", "a"):
        players = {}
        raw_players = list(doc["rosters"][key].values())
        for p in raw_players:
            pid = str(p["player_id"])
            fields = ("player_id", "team_id", "h_a", "time", "goals",
                      "own_goals", "shots", "xG")
            semantic = {k: p[k] for k in fields}
            if pid in players:
                assert semantic == {k: players[pid][k] for k in fields}, \
                    "conflicting_duplicate_roster"
            else:
                players[pid] = p
        duplicate_players = len(raw_players)-len(players)
        raw_shots = doc["shots"][key]
        unique = {}
        if duplicate_players:
            for s in raw_shots:
                fingerprint = json.dumps({k: v for k, v in s.items() if k != "id"},
                                         sort_keys=True)
                unique.setdefault(fingerprint, s)
            shots[key] = list(unique.values())
        else:
            shots[key] = raw_shots
        rosters[key] = {p["id"]: p for p in players.values()}
        evidence[key] = {"duplicate_player_rows": duplicate_players,
                         "duplicate_shot_rows": len(raw_shots)-len(shots[key])}
    return {**doc, "shots": shots, "rosters": rosters}, evidence


def bind(row, doc):
    doc, _ = normalize(doc)
    native_id = row["id"].split(":")[-1]
    expected_time = datetime.fromisoformat(row["kickoff"]).replace(tzinfo=None)
    result = []
    all_ids = []
    for side, key in enumerate(("h", "a")):
        roster = list(doc["rosters"][key].values())
        assert roster and all(str(p["team_id"]) == row[("home_id", "away_id")[side]]
                              and p["h_a"] == key for p in roster), "roster_identity"
        shots = doc["shots"][key]
        own = doc["shots"][("a", "h")[side]]
        assert sum(s["result"] == "Goal" for s in shots)+sum(
            s["result"] == "OwnGoal" for s in own) == row["goals"][side], "shot_goal_count"
        for s in shots:
            assert str(s["match_id"]) == native_id and s["h_a"] == key, "shot_identity"
            assert str(s["season"]) == row["season"], "shot_season"
            assert datetime.fromisoformat(s["date"]) == expected_time, "shot_time"
            assert [int(s["h_goals"]), int(s["a_goals"])] == row["goals"], "shot_score"
            assert str(s["player_id"]) in {str(p["player_id"]) for p in roster}, "shot_player"
            all_ids.append(s["id"])
        # Own goals are not attempts in player shooting totals.
        shots = [s for s in shots if s["result"] != "OwnGoal"]
        x = np.array([float(s["xG"]) for s in shots])
        assert np.isfinite(x).all() and ((x >= 0) & (x <= 1)).all(), "shot_xg"
        # Event xG is additive. League team xG can aggregate rebound chains;
        # preserve that distinct native statistic instead of equating the two.
        assert abs(x.sum()-sum(float(p["xG"]) for p in roster)) < .0001, "shot_roster_xg_sum"
        assert sum(int(p["shots"]) for p in roster) == len(shots), "roster_shots"
        def total(predicate):
            return sum(float(s["xG"]) for s in shots if predicate(s))
        v = [len(shots), x.mean() if len(x) else 0, sum(x >= .2),
             total(lambda s: s["situation"] == "OpenPlay"),
             total(lambda s: s["situation"] not in ("OpenPlay", "Penalty")),
             sum(float(s["X"]) >= .83 and .21 <= float(s["Y"]) <= .79 for s in shots),
             total(lambda s: int(s["minute"]) < 30),
             total(lambda s: int(s["minute"]) >= 60),
             float(np.prod(1-x)), float(x.var()) if len(x) else 0,
             total(lambda s: s["shotType"] == "Head"),
             row["goals"][side]-float(x.sum())]
        available = not (row["xg"][side] > .0001 and x.sum() == 0)
        if not available:
            # Preserve source nulls; never turn missing event xG into no chances.
            for i in (1, 2, 3, 4, 6, 7, 8, 9, 10, 11):
                v[i] = None
        result.append([float(value) if value is not None else None for value in v]+[
            float(available)])
    assert len(all_ids) == len(set(all_ids)), "duplicate_shots"
    return result


def capture(raw_path, output):
    import requests
    raw_path, output = Path(raw_path).resolve(), Path(output).resolve()
    assert output.parent.is_dir()
    output.mkdir(exist_ok=True)
    raw = json.loads(raw_path.read_text())
    audit = {}
    audit_path = output/"capture_audit.json"
    if audit_path.exists():
        audit = json.loads(audit_path.read_text())["records"]
    connections = local()
    def fetch(row):
        mid = row["id"].split(":")[-1]
        path = output/(mid+".raw")
        url = "https://understat.com/getMatchData/"+mid
        record = {"id": row["id"], "url": url, "path": str(path),
                  "availability": "postmatch_refetch_research"}
        prior = audit.get(row["id"], {})
        record["prior_failures"] = prior.get("prior_failures", [])+(
            [{"error": prior["error"], "http_status": prior.get("http_status"),
              "resolution": "revalidated_after_event_aggregation_accounting_fix"}]
            if "error" in prior else [])
        try:
            if not path.exists():
                if not hasattr(connections, "session"):
                    connections.session = requests.Session()
                response = connections.session.get(url, headers=HEADERS, timeout=35)
                record["http_status"] = response.status_code
                if response.status_code in (401, 403, 429):
                    raise RuntimeError("access_block:"+str(response.status_code))
                response.raise_for_status()
                path.write_bytes(response.content)
                record["captured_at"] = datetime.now(timezone.utc).isoformat()
            doc = json.loads(path.read_bytes())
            record["statistics"] = bind(row, doc)
            doc, record["duplicate_normalization"] = normalize(doc)
            record["event_xg"] = [sum(float(s["xG"]) for s in doc["shots"][k]
                                      if s["result"] != "OwnGoal") for k in ("h", "a")]
            record["league_xg"] = row["xg"]
            record["xg_aggregation_delta"] = [
                record["event_xg"][s]-row["xg"][s] for s in (0, 1)]
            record["event_xg_contract"] = "additive_player_attempts_not_league_aggregate"
            record["event_xg_unavailable_sides"] = [
                s for s in (0, 1) if not record["statistics"][s][-1]]
            record["event_quality_status"] = (
                "partial" if record["event_xg_unavailable_sides"] else "complete")
            record["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            record["status"] = "complete"
            if row["id"] in audit:
                record["captured_at"] = audit[row["id"]].get("captured_at")
            if not record.get("captured_at"):
                record["captured_at"] = datetime.fromtimestamp(
                    path.stat().st_mtime, timezone.utc).isoformat()
                record["capture_time_basis"] = "raw_file_mtime_recovered"
        except Exception as e:
            record["status"] = "fetch_or_binding_failed"
            record["error"] = str(e)
        return record
    def save():
        audit_path.write_text(json.dumps({
            "source_sha256": hashlib.sha256(raw_path.read_bytes()).hexdigest(),
            "records": audit, "requested": len(raw),
            "complete": sum(r["status"] == "complete" for r in audit.values()),
            "failed": sum(r["status"] != "complete" for r in audit.values()),
            "event_quality_partial": sum(r.get("event_quality_status") == "partial"
                                         for r in audit.values()),
        }, ensure_ascii=False, indent=2)+"\n")
    # Small batches limit queued work if the source starts requiring verification.
    with ThreadPoolExecutor(max_workers=3) as pool:
        for start in range(0, len(raw), 30):
            futures = [pool.submit(fetch, r) for r in raw[start:start+30]]
            blocked = False
            for f in as_completed(futures):
                r = f.result()
                audit[r["id"]] = r
                blocked |= "access_block" in r.get("error", "")
            save()
            print(min(start+30, len(raw)), len(raw),
                  "complete", sum(r["status"] == "complete" for r in audit.values()),
                  "failed", sum(r["status"] != "complete" for r in audit.values()), flush=True)
            if blocked:
                raise RuntimeError("source_access_blocked_no_retry")
    assert len(audit) == len(raw) and all(r["status"] == "complete" for r in audit.values()), \
        "shot_capture_incomplete_keep_full_denominator"
    enriched = [{**r, "shot_statistics": audit[r["id"]]["statistics"]} for r in raw]
    (output/"enriched_raw.json").write_text(json.dumps(enriched, ensure_ascii=False, indent=2)+"\n")


def build_features(raw, existing):
    from collections import defaultdict
    from datetime import date
    history = defaultdict(list)
    for r in sorted(raw, key=lambda r: (r["date"], r["id"])):
        for side, team in enumerate((r["home_id"], r["away_id"])):
            history[r["league"], team].append((r, side))
    result = []
    for row in existing:
        gap = 2 if row["season"] == "2025" else 1
        parts, deps = [], set()
        for side, team in enumerate((row["home_id"], row["away_id"])):
            past = [(q, s) for q, s in history[row["league"], team]
                    if (date.fromisoformat(row["date"])-date.fromisoformat(q["date"])).days >= gap][-16:]
            assert past
            v = np.array([q["shot_statistics"][s]+q["shot_statistics"][1-s]
                          for q, s in past], dtype=float)
            counts = np.isfinite(v).sum(axis=0)
            baseline = np.divide(np.nansum(v, axis=0), counts,
                                 out=np.tile(DEFAULTS, 2).copy(), where=counts > 0)
            recent = (np.nansum(v[-3:], axis=0)+3*baseline)/(
                np.isfinite(v[-3:]).sum(axis=0)+3)
            venue = v[[s == side for _, s in past]]
            venue_level = (np.nansum(venue, axis=0)+3*baseline)/(
                np.isfinite(venue).sum(axis=0)+3)
            parts.append(np.r_[baseline, recent-baseline, venue_level-baseline])
            deps.update(q["id"] for q, _ in past)
        h, a = parts
        width = 2*len(NAMES)
        result.append({**row, "shot_features": np.r_[h-a, (h[:width]+a[:width])/2].tolist(),
                       "shot_dependency_ids": sorted(deps)})
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    capture(a.raw, a.output)
