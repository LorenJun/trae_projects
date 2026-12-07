"""Actual sales evidence only; numeric status codes and scheduled deadlines are not stops."""
from datetime import datetime, timezone, timedelta
import gzip
import hashlib

import requests

from domain.prediction_evidence import parse_time
from storage.revisions import RevisionRepository

URL = "https://webapi.sporttery.cn/gateway/jc/football/getMatchListV1.qry?clientCode=3001"


def records(value):
    if isinstance(value, dict):
        if any(k in value for k in ("homeTeamAbbName", "homeTeamName")):
            yield value
        else:
            for child in value.values():
                yield from records(child)
    elif isinstance(value, list):
        for child in value:
            yield from records(child)


def parse_sales(data, snapshot, source, *, normalize=lambda name: name):
    """Bind current fixture fields; only literal, explicit sales states are recognized."""
    expected = [normalize(snapshot[k]) for k in ("home_team", "away_team")]
    leagues = {"premier_league": "英超", "la_liga": "西甲", "serie_a": "意甲",
               "bundesliga": "德甲", "ligue_1": "法甲"}
    matches = []
    for row in records(data):
        names = [row.get(side+"TeamAbbName") or row.get(side+"TeamName") for side in ("home", "away")]
        kickoff = parse_time(str(row.get("matchDate", ""))+"T"+str(row.get("matchTime", "")))
        wanted = parse_time(snapshot.get("kickoff") or
            str(snapshot.get("match_date", ""))+"T"+str(snapshot.get("match_time") or
                (snapshot.get("schedule") or {}).get("time") or ""))
        if (row.get("leagueAbbName") == leagues.get(snapshot["league_code"]) and all(names)
                and [normalize(n) for n in names] == expected and kickoff and kickoff == wanted):
            matches.append(row)
    result = {"verified": False, "source": source, "captured_at": source["captured_at"],
              "match_id": str(snapshot["match_id"]), "reason": "official_sales_identity_unresolved"}
    if len(matches) != 1:
        return result
    row = matches[0]
    status = str(row.get("saleStatus") or row.get("sellStatus") or "").casefold()
    stopped = parse_time(row.get("actualStopTime") or row.get("saleStopTime"))
    # sellEndTime is retained as scheduled metadata, never asserted to be an actual stop.
    result.update(provider_match_id=row.get("matchId"), native_row=row,
                  scheduled_deadline=row.get("sellEndTime"), reason="official_sales_status_unresolved")
    if status in ("on_sale", "selling", "销售中", "在售") and not stopped:
        result.update(verified=True, status="on_sale", reason="explicit_current_on_sale")
    elif status in ("stopped", "closed", "停售", "停止销售") and stopped and (
            stopped <= parse_time(source["captured_at"])):
        result.update(verified=True, status="stopped", stopped_at=stopped.isoformat(),
                      reason="explicit_actual_stop")
    return result


def capture_sales(base_dir, snapshot, capture):
    """One source attempt, raw preservation, bounded global cooldown on source failure."""
    repository = RevisionRepository(base_dir)
    now = datetime.now(timezone.utc)
    failures = repository.history("jingcai_sales_source_failure", "sporttery")
    if failures:
        last = failures[-1]
        if now < parse_time(last["payload"]["retry_after"]):
            return {"verified": False, "reason": "official_sales_source_suspended",
                    "failure_reference": {k: last[k] for k in ("record_id", "payload_hash")},
                    "retry_after": last["payload"]["retry_after"]}
    source = {"url": URL, "requested_at": now.isoformat(), "status": "requested"}
    try:
        timeout = capture.request_timeout(30) if hasattr(capture, "request_timeout") else 30
    except (ValueError, OSError):
        return {"verified": False, "reason": "context_capture_budget_exhausted"}
    try:
        with requests.Session() as session:
            response = session.get(URL, timeout=timeout, allow_redirects=False)
        raw = response.content
        source.update(captured_at=datetime.now(timezone.utc).isoformat(),
            http_status=response.status_code, sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
        source["raw_file"] = f"raw/sales_{source['sha256'][:16]}.json.gz"
        (capture.root/source["raw_file"]).write_bytes(gzip.compress(raw, mtime=0))
        capture.sources.append(source)
        if response.status_code != 200:
            source["status"] = "source_blocked" if response.status_code in (401, 403, 429, 567) else "http_failed"
            raise ValueError("sporttery_http_"+str(response.status_code))
        data = response.json()
        source["status"] = "json_received"
        from collectors.aliasing import load_team_alias_map, normalize_team_name
        aliases = load_team_alias_map(base_dir)
        result = parse_sales(data, snapshot, source, normalize=lambda name:
            normalize_team_name(snapshot["league_code"], name, aliases) or name)
        result["evidence_directory"] = str(capture.root)
        return result
    except (requests.RequestException, ValueError, KeyError, TypeError, OSError) as exc:
        source.setdefault("captured_at", datetime.now(timezone.utc).isoformat())
        if source not in capture.sources:
            source["status"] = "transport_or_parse_failed"
            capture.sources.append(source)
        # Access/environment blocks are suspended for a day; do not rotate hosts or retry.
        retry_after = now+timedelta(days=1) if source.get("status") == "source_blocked" else now+timedelta(hours=1)
        ref = repository.append("jingcai_sales_source_failure", "sporttery",
            {"source": source, "error": str(exc), "retry_after": retry_after.isoformat(),
             "evidence_directory": str(capture.root)})
        return {"verified": False, "reason": "official_sales_source_unavailable",
                "source": source, "failure_reference": ref, "retry_after": retry_after.isoformat()}
