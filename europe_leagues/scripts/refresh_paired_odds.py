"""Build qualified paired-price history from native snapshots and completed registry."""
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

from domain.paired_odds import DATA, POLICY, SCHEMA, quotes, competition_key
from domain.prediction_evidence import BEIJING, parse_time
from domain.market_quality import assess_full_real_market
from storage._jsonio import atomic_write_json
from domain.paired_asian import history_observations, SCHEMA as ASIAN_SCHEMA


def build(base_dir):
    base = Path(base_dir)
    audit = Counter()
    registry_path = base / ".okooo-scraper/runtime/result_sync_registry.json"
    raw = registry_path.read_bytes()
    results = defaultdict(list)
    for result in json.loads(raw).values():
        if result.get("status") == "completed":
            league = competition_key(result.get("league_code"), result.get("league_name"))
            if league:
                results[str(result.get("external_match_id"))].append(result | {"league_code": league})
            else:
                audit["competition_identity_required"] += 1
    aliases = json.loads((base / "okooo_team_aliases.json").read_text())
    names = {league: {alias: name for name, variants in mapping.items() for alias in [name, *variants]}
             for league, mapping in aliases.items()}
    canonical = lambda league, name: names.get(league, {}).get(name, name)
    candidates = defaultdict(list)
    for path in sorted((base / ".okooo-scraper/snapshots").rglob("*.json")):
        try:
            text = path.read_bytes()
            snapshot = json.loads(text)
            if not isinstance(snapshot, dict) or "欧赔" not in snapshot:
                continue
            mid = str(snapshot.get("match_id"))
            records = results[mid]
            if not records:
                audit["no_completed_registry_result"] += 1
                continue
            identities = {(r["league_code"], r["match_date"], r["home_team"], r["away_team"],
                           r["actual_score"], r.get("kickoff_at")) for r in records}
            if len(identities) != 1:
                raise ValueError("conflicting_results")
            result = records[0]
            league = result["league_code"]
            if (snapshot.get("match_date") != result["match_date"]
                    or canonical(league, snapshot.get("home_team")) != canonical(league, result["home_team"])
                    or canonical(league, snapshot.get("away_team")) != canonical(league, result["away_team"])):
                raise ValueError("identity_mismatch")
            snapshot_league = competition_key(
                snapshot.get("league_code"), snapshot.get("league") or snapshot.get("league_name"))
            if snapshot_league != league:
                raise ValueError("league_mismatch")
            if result.get("kickoff_source") == "fallback_end_of_day":
                raise ValueError("unverified_fallback_kickoff")
            kickoff = parse_time(result.get("kickoff_at") or
                                 f'{result["match_date"]}T{result["match_time"]}')
            captured = parse_time(snapshot["captured_at"])
            known = parse_time(result["result_synced_at"])
            if captured >= kickoff:
                raise ValueError("at_or_after_kickoff")
            if known <= kickoff or known > datetime.now(BEIJING):
                raise ValueError("result_availability_conflict")
            if kickoff.astimezone(BEIJING).date().isoformat() != result["match_date"]:
                raise ValueError("kickoff_date_conflict")
            snapshot_time = str(snapshot.get("match_time") or "")
            if snapshot_time and snapshot_time != kickoff.astimezone(BEIJING).strftime("%H:%M"):
                raise ValueError("kickoff_time_conflict")
            if not assess_full_real_market(snapshot)["passed"]:
                raise ValueError("incomplete_real_three_markets")
            company_quotes = quotes(snapshot)
            if not company_quotes:
                raise ValueError("no_company_triplets")
            match = re.fullmatch(r"\s*(\d+)\s*[-:：]\s*(\d+)\s*", result["actual_score"])
            if not match:
                raise ValueError("invalid_score")
            home, away = int(match[1]), int(match[2])
            candidates[mid].append({
                "match_id": mid, "league": league, "date": result["match_date"],
                "home": result["home_team"], "away": result["away_team"],
                "score": [home, away], "actual": "home" if home > away else "away" if home < away else "draw",
                "captured_at": captured.isoformat(), "kickoff_at": kickoff.isoformat(),
                "result_available_at": known.isoformat(), "three_markets": True,
                "quotes": company_quotes, "source_path": str(path),
                "asian_movement": history_observations(snapshot, [home, away]),
                "snapshot_sha256": hashlib.sha256(text).hexdigest()})
        except (ValueError, TypeError, KeyError, OSError) as exc:
            audit[str(exc)] += 1
    rows = [max(group, key=lambda r: (r["captured_at"], r["source_path"])) for group in candidates.values()]
    rows.sort(key=lambda r: (r["date"], r["league"], r["match_id"]))
    return {"schema": SCHEMA, "policy": POLICY, "generated_at": datetime.now(BEIJING).isoformat(),
            "status": "ready", "registry_sha256": hashlib.sha256(raw).hexdigest(),
            "rows": rows, "audit": dict(audit),
            "asian_movement_schema": ASIAN_SCHEMA,
            "asian_movement_matches": sum(bool(r["asian_movement"]["observations"]) for r in rows),
            "league_counts": dict(Counter(r["league"] for r in rows))}


def refresh(base_dir):
    value = build(base_dir)
    atomic_write_json(Path(base_dir) / DATA, value)
    return {key: item for key, item in value.items() if key != "rows"} | {"matches": len(value["rows"])}
