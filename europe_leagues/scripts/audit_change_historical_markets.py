"""核验旧赛季三盘与已有原生赛事记录，仅生成赛后补抓研究材料。"""
import argparse
import ast
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.direction_market_cohort import reparse_asian
from domain.market_quality import assess_full_real_market
from scripts.research_change_market_residual import market_features
from scripts.research_native_walkforward import native_time, BEIJING

LEAGUES = {"premier_league": "英超", "la_liga": "西甲", "serie_a": "意甲",
           "bundesliga": "德甲", "ligue_1": "法甲"}
POLICY = {"scope": "postmatch_refetch_research", "production_activation": False,
          "independent_identity_claimed": False, "old_season": "2025",
          "clock_basis": "native_clock_with_exact_same_day_order_and_schedule_matchid",
          "score_usage": "consistency_check_after_unique_identity_not_matching_feature",
          "no_date_tolerance": True, "no_name_to_numeric_id_inference": True}


def run(source, output, schedule_dates=False):
    source, output = Path(source).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    hashes = {}
    if schedule_dates:
        for path in (Path(__file__), ROOT/"okooo_save_snapshot.py"):
            hashes[str(path.resolve())] = hashlib.sha256(path.read_bytes()).hexdigest()

    def load(path):
        path = Path(path).resolve()
        raw = path.read_bytes()
        hashes[str(path)] = hashlib.sha256(raw).hexdigest()
        return json.loads(raw)

    rows = load(source/"features.json")
    aliases = load(ROOT/"okooo_team_aliases.json")
    maps = defaultdict(dict)
    for filename, variable in (("sync_other_leagues_players_from_understat.py", "LEAGUES"),
                               ("enrich_premier_league_players_from_live_stats.py", "TEAM_EN_TO_CN")):
        path = ROOT/filename
        text = path.read_text()
        hashes[str(path.resolve())] = hashlib.sha256(path.read_bytes()).hexdigest()
        tree = ast.parse(text)
        for node in tree.body:
            targets = node.targets if isinstance(node, ast.Assign) else (
                [node.target] if isinstance(node, ast.AnnAssign) else [])
            if any(isinstance(t, ast.Name) and t.id == variable for t in targets):
                value = ast.literal_eval(node.value)
                if filename.startswith("sync_"):
                    for league, config in value.items():
                        maps[league].update(config["team_map"])
                else:
                    maps["premier_league"].update(value)

    def canonical(league, name):
        name = maps[league].get(name, name)
        groups = [c for c, names in aliases.get(league, {}).items() if name in [c]+names]
        if not groups and name in maps[league].values():
            return name
        return groups[0] if len(groups) == 1 else None

    native = defaultdict(list)
    for r in rows:
        if r["season"] == "2025":
            h, a = (canonical(r["league"], r[k]) for k in ("home", "away"))
            if h and a:
                native[r["league"], r["date"], h, a].append(r)
    schedules = defaultdict(list)
    for league in LEAGUES:
        for p in sorted((ROOT/".okooo-scraper/schedules"/league).glob("*.json")):
            d = load(p)
            for m in d.get("matches") or []:
                schedules[league, str(m.get("match_id"))].append((p, d, m))
    issues, good, duplicates = [], {}, set()
    for league, title in LEAGUES.items():
        for path in sorted((ROOT/".okooo-scraper/snapshots"/league).rglob("*.json")):
            s = load(path)
            day = str(s.get("match_date") or "")
            if not "2025-08-01" <= day <= "2026-06-01":
                continue
            mid = str(s.get("match_id") or "")
            entry = {"path": str(path.resolve()), "sha256": hashes[str(path.resolve())],
                     "league": league, "match_id": mid, "snapshot_date": day,
                     "captured_at": s.get("captured_at"), "reasons": []}
            h, a = (canonical(league, s.get(k)) for k in ("home_team", "away_team"))
            if schedule_dates:
                # Snapshot match_date was a caller argument, not a parsed page date.
                # Resolve by same-ID source schedule first; never search +/- one day.
                source_days = set()
                for _, d, m in schedules.get((league, mid), []):
                    mh, ma = (canonical(league, m.get(k)) for k in ("home_team", "away_team"))
                    raw = str(m.get("raw_text") or "")
                    ds = str(d.get("date") or "")
                    if (d.get("league_code") == league and d.get("league") == title
                            and ds in raw and (mh, ma) == (h, a) and h and a
                            and re.search(r"MatchID="+re.escape(mid)+r"(?:&|$)",
                                          m.get("history_url") or "")
                            and raw.find(m.get("home_team", "")) <
                                raw.find(m.get("away_team", ""))
                            and m.get("status") in ("已结束", "完", "finished")):
                        source_days.add(ds)
                if len(source_days) == 1:
                    day = next(iter(source_days))
                    entry["binding_date"] = day
                    entry["snapshot_argument_date_corrected"] = day != entry["snapshot_date"]
                else:
                    entry["reasons"].append("schedule_source_date_not_unique")
            candidates = native.get((league, day, h, a), [])
            if s.get("league") != title:
                entry["reasons"].append("league_conflict")
            if not h or not a:
                entry["reasons"].append("existing_alias_not_unique")
            if len(candidates) != 1:
                entry["reasons"].append("no_unique_exact_day_order_native_feature")
            repaired, corrections = reparse_asian(s)
            gate = assess_full_real_market(repaired)
            entry.update(gate=gate, asian_corrections=corrections)
            if not gate["passed"]:
                entry["reasons"].append("three_market_quality")
            if len(candidates) == 1:
                r = candidates[0]
                clock = native_time(r["kickoff"]).astimezone(BEIJING).strftime("%H:%M")
                entry.update(native_id=r["id"], native_team_ids=[r["home_id"], r["away_id"]],
                             native_date=r["date"], native_clock=clock)
                if s.get("match_time") and s["match_time"] != clock:
                    entry["reasons"].append("clock_conflict")
                evidence = []
                for p, d, m in schedules.get((league, mid), []):
                    raw = str(m.get("raw_text") or "")
                    mh, ma = (canonical(league, m.get(k)) for k in ("home_team", "away_team"))
                    # Score is checked only after unique day/order identity is established.
                    identity = (d.get("league_code") == league and d.get("league") == title
                                and d.get("date") == day and day in raw and (mh, ma) == (h, a)
                                and re.search(r"MatchID="+re.escape(mid)+r"(?:&|$)",
                                              m.get("history_url") or "")
                                and raw.find(m.get("home_team", "")) <
                                    raw.find(m.get("away_team", ""))
                                and m.get("status") in ("已结束", "完", "finished"))
                    score = [m.get("home_score"), m.get("away_score")]
                    score_ok = score == r["goals"]
                    time_ok = not m.get("kickoff_time") or m["kickoff_time"] == clock
                    evidence.append({"path": str(p.resolve()), "sha256": hashes[str(p.resolve())],
                                     "match": m, "identity": bool(identity),
                                     "score_consistent": score_ok, "time_consistent": time_ok})
                entry["schedule_evidence"] = evidence
                identities = [e for e in evidence if e["identity"]]
                if not identities:
                    entry["reasons"].append("schedule_same_id_day_order_missing")
                elif not all(e["score_consistent"] and e["time_consistent"] for e in identities):
                    entry["reasons"].append("schedule_score_or_clock_conflict")
            if entry["reasons"]:
                issues.append(entry)
                continue
            inverse = [1/repaired["欧赔"]["final"][k] for k in ("home", "draw", "away")]
            mp = [v/sum(inverse) for v in inverse]
            canonical_hash = hashlib.sha256(json.dumps(
                repaired, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            binding = {"snapshot_sha256": canonical_hash, "market_prob": mp}
            v, _ = market_features({"id": r["id"], "market_binding": binding},
                                  {canonical_hash: repaired}, {})
            document = {**r, "market_features": v, "arms": {"market": mp},
                        "market_evidence": entry,
                        "canonical_repaired_snapshot_sha256": canonical_hash}
            if r["id"] in good:
                # Never choose a convenient duplicate based on label or performance.
                duplicates.add(r["id"])
                issues.append({**entry, "reasons": ["multiple_valid_snapshots_for_native_match"]})
            else:
                good[r["id"]] = document
    for identity in duplicates:
        good.pop(identity, None)
    accepted = sorted(good.values(), key=lambda r: (r["date"], r["league"], r["id"]))
    policy = dict(POLICY)
    if schedule_dates:
        policy.update(clock_basis="same_matchid_raw_schedule_exact_native_beijing_day",
                      snapshot_date_origin="okooo_save_snapshot_args.date",
                      schedule_date_binding=True)
    summary = {"policy": policy, "accepted": len(accepted),
               "by_league": dict(Counter(r["league"] for r in accepted)),
               "corrected_snapshot_argument_dates": sum(
                   r["market_evidence"].get("snapshot_argument_date_corrected", False)
                   for r in accepted),
               "excluded_snapshot_rows": len(issues), "duplicate_native_ids": sorted(duplicates),
               "reasons": dict(Counter(reason for r in issues for reason in r["reasons"])),
               "old_feature_rows": sum(r["season"] == "2025" for r in rows)}
    output.mkdir()
    for name, data in (("features", accepted), ("issues", issues), ("summary", summary),
                       ("source_hashes", hashes)):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--schedule-date-binding", action="store_true")
    a = p.parse_args()
    run(a.source, a.output, a.schedule_date_binding)
