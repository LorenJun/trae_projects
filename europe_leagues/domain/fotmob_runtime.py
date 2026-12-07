"""FotMob 独立历史账本；生产入口刷新赛程，已完赛原文由不可变对象复核。"""
from datetime import datetime, timezone
from collections import OrderedDict
from copy import deepcopy
from threading import RLock
import gzip
import hashlib
import json
from pathlib import Path

from domain.fotmob_history import VERSION, fixtures, league_url, match
from domain.prediction_evidence import parse_time
from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionRepository, digest

SCHEMA = "fotmob_history_batch_v1"
_parsed_matches = OrderedDict()
_parsed_matches_lock = RLock()


def verified_match(raw, expected):
    """Cache only pure parsing; callers still verify every object/capture/batch."""
    key = (parser_hash(), hashlib.sha256(raw).hexdigest(), digest(expected))
    with _parsed_matches_lock:
        if key not in _parsed_matches:
            _parsed_matches[key] = match(raw, expected)
            if len(_parsed_matches) > 512:
                _parsed_matches.popitem(last=False)
        _parsed_matches.move_to_end(key)
        return deepcopy(_parsed_matches[key])

# 仅用于已有赛事的名称对应；ID必须从同联赛、同时间、同主客和比分的赛事原文取得。
SOURCE_NAMES = {
    "AFC Bournemouth": "Bournemouth", "Brighton & Hove Albion": "Brighton",
    "Coventry City": "Coventry", "Hull City": "Hull", "Leeds United": "Leeds",
    "Tottenham Hotspur": "Tottenham", "Deportivo Alavés": "Alaves",
    "Atlético Madrid": "Atletico Madrid", "Málaga": "Malaga",
    "Deportivo A Coruña": "Deportivo La Coruna", "Parma": "Parma Calcio 1913",
    "1. FC Köln": "FC Cologne", "Bayern München": "Bayern Munich",
    "Borussia Mönchengladbach": "Borussia M.Gladbach", "RB Leipzig": "RasenBallsport Leipzig",
    "Paris Saint-Germain": "Paris Saint Germain",
}


def reference(row):
    return {key: row[key] for key in ("record_id", "payload_hash")}


def parser_hash():
    return hashlib.sha256((Path(__file__).parent / "fotmob_history.py").read_bytes()).hexdigest()


def inventory_url_matches(requested, final, league, season):
    """Only accept the verified same-site Serie A canonical slug change."""
    expected = league_url(league, season)
    return requested == expected and (
        final == expected or (
            league == "serie_a"
            and final == expected.replace("/overview/serie-a?", "/overview/serie?")
        )
    )


def record_batch(base_dir, league, season, inventory, documents, *, connection=None):
    repository = RevisionRepository(base_dir)
    rows = fixtures(inventory["raw"], league, season)
    expected = {row["native_event_id"]: row for row in rows if row["status"] == "finished"}
    if set(documents) != set(expected):
        raise ValueError("fotmob_history_full_current_coverage_required")
    now = datetime.now(timezone.utc).isoformat()
    for event, document in documents.items():
        fact = verified_match(document["raw"], expected[event])
        metadata = document["metadata"]
        if (metadata["http_status"] != 200 or metadata["url"] != expected[event]["url"]
                or metadata["final_url"] != expected[event]["url"]
                or metadata["sha256"] != hashlib.sha256(document["raw"]).hexdigest()
                or parse_time(metadata["captured_at"]) > parse_time(now)):
            raise ValueError("fotmob_document_capture_invalid")
        document["fact"] = fact
    source = inventory["metadata"]
    if (not inventory_url_matches(source["url"], source["final_url"], league, season)
            or source["http_status"] != 200 or source["sha256"] != hashlib.sha256(inventory["raw"]).hexdigest()
            or parse_time(source["captured_at"]) > parse_time(now)):
        raise ValueError("fotmob_inventory_capture_invalid")

    def save(conn):
        entries = {}
        for event, document in documents.items():
            entries[event] = {"source": document["metadata"],
                              "body_object": store_input_object(repository, document["raw"].decode("utf-8"),
                                                               connection=conn)}
        payload = {"schema": SCHEMA, "provider": "fotmob", "league": league, "season": season,
                   "parser_version": VERSION, "parser_sha256": parser_hash(),
                   "inventory_source": source, "inventory_object": store_input_object(
                       repository, inventory["raw"].decode("utf-8"), connection=conn),
                   "documents": entries, "finished_count": len(entries),
                   "available_at": now, "historical_availability_backdated": False,
                   "score_period": "provider_unspecified"}
        return reference(repository.append_in_transaction(conn, "fotmob_history_batch", league + ":" + season,
                                                         payload, idempotency_key=digest(payload)))
    if connection is not None:
        return save(connection)
    with repository.transaction() as conn:
        return save(conn)


def resolve_batch(repository, linked, *, league, season, as_of):
    row = repository.get_record(linked.get("record_id"))
    body = (row or {}).get("payload") or {}
    if (not parse_time(as_of) or not parse_time(body.get("available_at"))
            or not row or row["kind"] != "fotmob_history_batch" or row["entity"] != league + ":" + season
            or row["payload_hash"] != linked.get("payload_hash") or digest(body) != row["payload_hash"]
            or body.get("schema") != SCHEMA or body.get("provider") != "fotmob"
            or body.get("league") != league or body.get("season") != season
            or body.get("parser_sha256") != parser_hash() or body.get("parser_version") != VERSION
            or body.get("historical_availability_backdated") is not False
            or parse_time(row["recorded_at"]) > parse_time(as_of)
            or parse_time(body.get("available_at")) > parse_time(as_of)):
        raise ValueError("fotmob_history_batch_invalid_or_unavailable")
    raw = load_input_object(repository, body["inventory_object"]).encode("utf-8")
    if hashlib.sha256(raw).hexdigest() != body["inventory_source"]["sha256"]:
        raise ValueError("fotmob_inventory_object_hash_conflict")
    source = body["inventory_source"]
    captured = parse_time(source.get("captured_at"))
    if (not inventory_url_matches(source.get("url"), source.get("final_url"), league, season)
            or source.get("http_status") != 200 or captured is None
            or captured > parse_time(body["available_at"])):
        raise ValueError("fotmob_inventory_capture_invalid")
    rows = fixtures(raw, league, season)
    expected = {r["native_event_id"]: r for r in rows if r["status"] == "finished"}
    if set(expected) != set(body["documents"]) or len(expected) != body["finished_count"]:
        raise ValueError("fotmob_history_batch_denominator_conflict")
    facts = []
    for event, entry in body["documents"].items():
        raw = load_input_object(repository, entry["body_object"]).encode("utf-8")
        metadata = entry["source"]
        if (hashlib.sha256(raw).hexdigest() != metadata["sha256"]
                or metadata["http_status"] != 200 or metadata["url"] != expected[event]["url"]
                or metadata["final_url"] != metadata["url"]
                or parse_time(metadata["captured_at"]) > parse_time(body["available_at"])):
            raise ValueError("fotmob_match_object_hash_or_capture_conflict")
        facts.append(verified_match(raw, expected[event]))
    return body, rows, facts


def import_coverage(base_dir, coverage_dir, league, season, *, connection=None):
    coverage = Path(coverage_dir)
    queue = json.loads((coverage / "queue.json").read_text())
    results = json.loads((coverage / "results.json").read_text())
    item = next(r for r in queue["leagues"] if (r["league"], r["season"]) == (league, season))
    source = item["source"]
    inventory = {"raw": gzip.decompress((coverage / source["raw_file"]).read_bytes()), "metadata": source}
    documents = {}
    for row in item["fixtures"]:
        if row["status"] != "finished":
            continue
        result = results.get(row["native_event_id"], {})
        if result.get("status") != "complete":
            raise ValueError("fotmob_import_incomplete:" + row["native_event_id"])
        source = result["source"]
        documents[row["native_event_id"]] = {
            "raw": gzip.decompress((coverage / source["raw_file"]).read_bytes()), "metadata": source}
    return record_batch(base_dir, league, season, inventory, documents, connection=connection)


def migrate_team_map(old_document, old_facts, new_facts, old_mapping, aliases, league):
    """先核实同一完整赛事，再从原文主客侧迁移ID；从不比较两站xG。"""
    from collectors.aliasing import normalize_team_name
    def name(value):
        return normalize_team_name(league, SOURCE_NAMES.get(value, value), aliases)
    def key(fact):
        return (fact["kickoff"], tuple(name(fact["teams"][s]["source_name"]) for s in ("home", "away")),
                tuple(fact["score"][s] for s in ("home", "away")))
    index = {}
    for fact in new_facts:
        if key(fact) in index:
            raise ValueError("fotmob_migration_duplicate_fixture")
        index[key(fact)] = fact
    old_index = {fact["native_event_id"]: fact for fact in old_facts if fact["status"] == "finished"}
    mapping = {}
    for canonical, binding in old_mapping.items():
        ids, dependencies = set(), []
        for edge in binding["dependencies"]:
            old = old_index[edge["event_id"]]
            new = index.get(key(old))
            if new is None:
                continue
            side = edge["side"]
            if old["teams"][side]["team_id"] != binding["team_id"]:
                raise ValueError("fotmob_old_binding_conflict")
            ids.add(new["teams"][side]["team_id"])
            dependencies.append({"event_id": new["native_event_id"], "old_event_id": edge["event_id"],
                                 "old_team_id": binding["team_id"], "side": side,
                                 "kickoff": new["kickoff"], "score": new["score"]})
        if len(ids) != 1 or len(dependencies) < 2:
            raise ValueError("fotmob_multiple_fixture_id_binding_required:" + canonical)
        mapping[canonical] = {"team_id": ids.pop(), "dependencies": dependencies}
    if len({value["team_id"] for value in mapping.values()}) != len(mapping):
        raise ValueError("fotmob_migrated_team_id_duplicate")
    return mapping


def refresh_history(base_dir, league, season):
    """刷新官方完整赛程；复用已核验完赛原文，新增/变更赛事必须抓取新原文。"""
    import requests
    repository = RevisionRepository(base_dir)
    rows = repository.history("fotmob_history_batch", league + ":" + season)
    clock = datetime.now(timezone.utc).isoformat()
    previous, previous_fixtures, _ = resolve_batch(repository, reference(rows[-1]), league=league,
                                                   season=season, as_of=clock) if rows else ({}, [], [])
    prior = {r["native_event_id"]: r for r in previous_fixtures}

    def fetch(url, *, inventory=False):
        try:
            from runtime.prediction_progress import remaining_seconds, stage
            budget = remaining_seconds(30, reserve=10)
            stage("fotmob_fetch_start", inventory=inventory, league=league)
            # Several DNS addresses may be tried serially by urllib3.
            response = requests.get(url, timeout=(min(5, budget / 4), min(15, budget)))
            valid_url = (inventory_url_matches(url, response.url, league, season)
                         if inventory else response.url == url)
            if response.status_code != 200 or not valid_url:
                raise ValueError("fotmob_refresh_http_or_redirect_blocked:" + str(response.status_code))
            raw = response.content
            stage("fotmob_fetch_complete", inventory=inventory, league=league,
                  http_status=response.status_code, bytes=len(raw))
            return {"raw": raw, "metadata": {"url": url, "final_url": response.url,
                "http_status": response.status_code, "captured_at": datetime.now(timezone.utc).isoformat(),
                "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}}
        except Exception as exc:
            failure = {"provider": "fotmob", "url": url,
                       "error_type": type(exc).__name__, "refreshed": False,
                       "retryable": isinstance(exc, requests.exceptions.Timeout)}
            failure["status"] = "transient_error" if failure["retryable"] else "blocked"
            exc.fotmob_refresh_failure = failure
            stage("fotmob_fetch_failed", **failure)
            repository.append("fotmob_history_refresh_failure", league + ":" + season,
                {**failure, "error": str(exc),
                 "observed_at": datetime.now(timezone.utc).isoformat(),
                 "retry_performed": False})
            raise

    inventory = fetch(league_url(league, season), inventory=True)
    current = fixtures(inventory["raw"], league, season)
    documents = {}
    for fixture in current:
        if fixture["status"] != "finished":
            continue
        event = fixture["native_event_id"]
        if prior.get(event) == fixture and event in previous.get("documents", {}):
            entry = previous["documents"][event]
            documents[event] = {"raw": load_input_object(repository, entry["body_object"]).encode(),
                                "metadata": entry["source"]}
        else:
            documents[event] = fetch(fixture["url"])
    # 赛程抓取失败不会到此处，也不会生成“刷新成功”记录。
    return record_batch(base_dir, league, season, inventory, documents)
