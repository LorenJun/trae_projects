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
from storage._jsonio import atomic_write_json, json_transaction
from domain.paired_asian import history_observations, SCHEMA as ASIAN_SCHEMA


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _cache_context(base, aliases):
    """Invalidate derived rows when their parser or identity rules change."""
    modules = ("scripts/refresh_paired_odds.py", "domain/paired_odds.py",
               "domain/paired_asian.py", "domain/market_quality.py",
               "domain/prediction_evidence.py", "domain/constants.py",
               "domain/odds.py", "domain/market_water.py", "runtime/evidence_clock.py")
    return _digest([aliases, [
        hashlib.sha256((base / module).read_bytes()).hexdigest()
        if (base / module).exists() else module for module in modules]])


def _load_cache(path, context):
    try:
        cache = json.loads(path.read_bytes())
        entries = cache["entries"]
        if (cache["context"] != context or not isinstance(entries, dict)
                or cache["digest"] != _digest(entries)):
            return {}
        for entry in entries.values():
            if (not isinstance(entry, dict) or not isinstance(entry["audit"], dict)
                    or any(not isinstance(k, str) or type(v) is not int or v < 0
                           for k, v in entry["audit"].items())
                    or not isinstance(entry["signature"], list)
                    or not isinstance(entry["result_digest"], str)
                    or entry["match_id"] is not None and not isinstance(entry["match_id"], str)):
                return {}
            row = entry["row"]
            if row is not None:
                from domain.paired_odds import validate_history
                validate_history({"rows": [row]})
        return entries
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def build(base_dir, *, incremental=False):
    """Full scan by default; refresh can reuse independently qualified file rows."""
    if incremental:
        cache_path = Path(base_dir) / ".okooo-scraper/runtime/paired_history_cache.json"
        with json_transaction(cache_path):
            return _build(base_dir, cache_path=cache_path)
    return _build(base_dir)


def _build(base_dir, *, cache_path=None):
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
    context = _cache_context(base, aliases) if cache_path else ""
    cached = _load_cache(cache_path, context) if cache_path else {}
    entries = {}
    io_stats = Counter(files_read=0, bytes_read=0, files_reused=0)
    candidates = defaultdict(list)
    for path in sorted((base / ".okooo-scraper/snapshots").rglob("*.json")):
        key = str(path)
        signature = None
        mid = None
        row = None
        before = audit.copy()
        try:
            stat = path.stat()
            signature = [stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino]
            prior = cached.get(key)
            if (prior and prior["signature"] == signature
                    and prior["result_digest"] == _digest(results.get(prior["match_id"], []))
                    and not prior["audit"].get("result_availability_conflict")):
                audit.update(prior["audit"])
                if prior["row"] is not None:
                    candidates[prior["match_id"]].append(prior["row"])
                entries[key] = prior
                io_stats["files_reused"] += 1
                continue
            text = path.read_bytes()
            io_stats["files_read"] += 1
            io_stats["bytes_read"] += len(text)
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
            row = {
                "match_id": mid, "league": league, "date": result["match_date"],
                "home": result["home_team"], "away": result["away_team"],
                "score": [home, away], "actual": "home" if home > away else "away" if home < away else "draw",
                "captured_at": captured.isoformat(), "kickoff_at": kickoff.isoformat(),
                "result_available_at": known.isoformat(), "three_markets": True,
                "quotes": company_quotes, "source_path": str(path),
                "asian_movement": history_observations(snapshot, [home, away]),
                "snapshot_sha256": hashlib.sha256(text).hexdigest()}
            candidates[mid].append(row)
        except (ValueError, TypeError, KeyError, OSError) as exc:
            audit[str(exc)] += 1
            if isinstance(exc, OSError):
                signature = None
        finally:
            if key not in entries and signature is not None:
                entries[key] = {"signature": signature, "match_id": mid, "row": row,
                                "result_digest": _digest(results.get(mid, [])),
                                "audit": dict(audit - before)}
    if cache_path:
        atomic_write_json(cache_path, {"context": context, "entries": entries,
                                       "digest": _digest(entries)})
    rows = [max(group, key=lambda r: (r["captured_at"], r["source_path"])) for group in candidates.values()]
    rows.sort(key=lambda r: (r["date"], r["league"], r["match_id"]))
    return {"schema": SCHEMA, "policy": POLICY, "generated_at": datetime.now(BEIJING).isoformat(),
            "status": "ready", "registry_sha256": hashlib.sha256(raw).hexdigest(),
            "rows": rows, "audit": dict(audit),
            "asian_movement_schema": ASIAN_SCHEMA,
            "asian_movement_matches": sum(bool(r["asian_movement"]["observations"]) for r in rows),
            "league_counts": dict(Counter(r["league"] for r in rows)),
            "scan": dict(io_stats) | {"mode": "incremental" if cache_path else "full"}}


def refresh(base_dir, *, full=False):
    with json_transaction(Path(base_dir) / DATA):
        value = build(base_dir, incremental=not full)
        atomic_write_json(Path(base_dir) / DATA, value)
    return {key: item for key, item in value.items() if key != "rows"} | {"matches": len(value["rows"])}
