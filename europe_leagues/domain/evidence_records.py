"""逐修订双时间证据；未知的旧档时间保持未知，禁止用 mtime 补造。"""
from copy import deepcopy
from datetime import datetime, timezone
from uuid import uuid4
from pathlib import Path
import hashlib

from domain.prediction_evidence import BEIJING, parse_time
from storage.revisions import RevisionRepository, digest


def evidence_eligible(record, *, as_of, cutoff_date=None):
    clock = parse_time(as_of)
    available, observed, event = (parse_time(record.get(key)) for key in (
        "available_at", "first_seen_at", "event_time"))
    if not all((clock, available, observed, event)):
        return False
    published = parse_time(record.get("source_published_at"))
    if not event <= clock or not observed <= available <= clock or (published and published > available):
        return False
    # 历史样本的严格同日排他是双时间之外的额外条件。
    if cutoff_date:
        from datetime import date
        try:
            match_day = date.fromisoformat(str(record.get("match_date") or "")[:10])
            cutoff = date.fromisoformat(str(cutoff_date)[:10])
        except ValueError:
            return False
        if match_day >= cutoff:
            return False
    return bool(record.get("verified"))


def record_market_capture(base_dir, payload, *, raw_uri, mode="first_seen_snapshot_v1"):
    if mode not in ("source_opening", "first_seen_snapshot_v1"):
        raise ValueError("market_capture_mode_invalid")
    now = datetime.now(timezone.utc).isoformat()
    from domain.market_quality import assess_full_real_market
    repository = RevisionRepository(base_dir)
    # Freeze the first qualified observation even when model publication is blocked.
    from domain.market_capture import (attach_captured_chain, first_seen_reference,
                                       reconstruct_snapshot_capture)
    baseline_reference = (first_seen_reference(repository, payload, before=now)
                          if mode == "first_seen_snapshot_v1" else None)
    raw = repository.append("raw_market_capture", str(payload.get("match_id")), {
        "provider": "okooo", "first_seen_at": now, "raw_uri": str(raw_uri),
        "capture_mode": mode,
        "payload_hash": digest(payload), "payload": deepcopy(payload)})
    if mode == "first_seen_snapshot_v1":
        reconstructed = reconstruct_snapshot_capture(repository, repository.get_record(raw["record_id"]),
                                                      baseline_reference=baseline_reference)
        payload.clear()
        payload.update(reconstructed)
        chain = payload["market_chain_capture"]
    else:
        chain = attach_captured_chain(payload, raw_reference=raw, captured_at=now, mode=mode)
    quote_at = chain.get("latest_quote_at")
    from domain.market_chain import assess_current_market
    basic_gate = assess_current_market(payload, as_of=now)
    verified = (payload.get("identity_verified") is True
                and basic_gate["passed"])
    record = {
        "schema_version": 1, "provider": "okooo", "match_id": payload.get("match_id"),
        "match_date": payload.get("match_date"), "event_time": now,
        "contract_required": False, "contract_chain_verified": chain["passed"],
        "current_market_gate": basic_gate,
        "source_quote_at": quote_at, "capture_mode": mode,
        "source_published_at": payload.get("source_published_at"), "first_seen_at": now,
        "available_at": now if verified else None, "verified": verified,
        "payload_hash": digest(payload), "raw_uri": str(raw_uri), "source_timezone": "Asia/Shanghai",
        "payload": deepcopy(payload),
    }
    reference = repository.append("market_evidence", str(payload.get("match_id")), record)
    # Observations reuse the actual capture ledger, even if model qualification
    # blocks prediction. Their failure must not alter the market capture receipt.
    try:
        from domain.market_process import capture_observation
        process = capture_observation(base_dir, payload, capture_reference=reference)
        if process.get("status") == "unavailable":
            repository.append("market_process_observation_gap", str(payload.get("match_id")), process)
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("market process observation failed: %s", type(exc).__name__)
    return reference


def record_schedule_capture(base_dir, payload, *, raw_uri):
    """只在采集边界登记新观察；缓存重读不得回填旧first_seen或自动拼接不同ID。"""
    import re
    from urllib.parse import urlparse
    from collectors.aliasing import load_team_alias_map, normalize_team_name
    from runtime.paths import current_season
    from storage.fixtures import FixtureRepository

    records = RevisionRepository(base_dir)
    now = datetime.now(BEIJING).isoformat()
    league = str(payload.get("league_code") or "")
    match_date = str(payload.get("date") or "")
    source = str(payload.get("source_url") or "")
    clicked = (payload.get("date_click") or {}).get("clicked") is True
    valid = (clicked and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", match_date))
             and urlparse(source).hostname in ("m.okooo.com", "www.okooo.com")
             and bool(league) and isinstance(payload.get("matches"), list))
    raw = records.append("schedule_evidence", league + ":" + match_date, {
        "schema_version": 1, "provider": "okooo", "event_time": now,
        "first_seen_at": now, "source_published_at": None, "available_at": now if valid else None,
        "verified": valid, "source_timezone": "Asia/Shanghai", "raw_uri": str(raw_uri),
        "payload_hash": digest(payload), "payload": deepcopy(payload),
    })
    if not valid:
        return {"passed": False, "raw_record": raw, "mappings": [],
                "errors": [{"reason": "schedule_capture_unverified"}]}
    aliases = load_team_alias_map(str(base_dir))
    fixtures, mappings, errors = FixtureRepository(base_dir), [], []
    counts = {}
    for row in payload["matches"]:
        if isinstance(row, dict):
            provider_id = str(row.get("match_id") or "")
            counts[provider_id] = counts.get(provider_id, 0) + 1
    for row in payload["matches"]:
        if not isinstance(row, dict):
            errors.append({"reason": "schedule_row_schema_invalid"})
            continue
        provider_id = str(row.get("match_id") or "")
        home = normalize_team_name(league, str(row.get("home_team") or ""), aliases)
        away = normalize_team_name(league, str(row.get("away_team") or ""), aliases)
        time_text = str(row.get("kickoff_time") or "")
        kickoff = parse_time(match_date + "T" + time_text)
        status_text = str(row.get("status") or "")
        raw_text = str(row.get("raw_text") or "")
        if (not provider_id.isdigit() or counts[provider_id] != 1 or not home or not away
                or home == away or not kickoff
                or status_text not in ("待进行", "未开始", "已结束")
                or any(word in raw_text for word in ("延期", "推迟", "取消", "中断", "待定"))):
            errors.append({"provider_id": provider_id, "reason": "schedule_identity_time_or_status_unverified"})
            continue
        fixture = {"league": league, "season": current_season(), "home_team": home,
                   "away_team": away, "kickoff": kickoff.isoformat(),
                   "status": "finished" if status_text == "已结束" else "scheduled"}
        proof = records.append("fixture_evidence", "okooo:" + provider_id, {
            "verified": True, "provider": "okooo", "provider_id": provider_id,
            "fixture": fixture, "event_time": now, "first_seen_at": now, "available_at": now,
            "source_published_at": None, "source_timezone": "Asia/Shanghai",
            "raw_record_id": raw["record_id"], "raw_hash": raw["payload_hash"],
        })
        # 入账以后再取时钟，避免把新证据用于入账前的as_of。
        recorded_now = datetime.now(BEIJING).isoformat()
        prior = fixtures.resolve("okooo", provider_id, as_of=recorded_now)
        if prior:
            old = records.history("fixture", prior["fixture_id"])[-1]["payload"]
            names_match = all(fixtures.team_names_match(league, old.get(key), fixture.get(key))
                              for key in ("home_team", "away_team"))
            if (not names_match or any(old.get(key) != fixture.get(key)
                                       for key in ("league", "season"))):
                errors.append({"provider_id": provider_id, "reason": "provider_identity_change_requires_manual_proof"})
                continue
            if all(old.get(key) == fixture.get(key) for key in fixture
                   if key not in ("home_team", "away_team")):
                mappings.append(prior)
                continue
        mappings.append(fixtures.revise(
            fixture, provider="okooo", provider_id=provider_id, evidence_id=proof["record_id"],
            now=recorded_now, key=raw["record_id"] + ":" + provider_id))
    if errors:
        records.append("schedule_capture_failure", raw["record_id"], {
            "raw_record_id": raw["record_id"], "errors": errors, "at": datetime.now(BEIJING).isoformat(),
            "required_checks": ["match_identity", "match_status", "schedule_time", "page_layout"],
        })
    return {"passed": not errors, "raw_record": raw, "mappings": mappings, "errors": errors}


def freeze_run_inputs(base_dir, *, league, match_date, current_odds, analysis_context):
    root = Path(base_dir)
    clock = datetime.now(BEIJING).isoformat()
    files = {}
    # 显式预测输入范围，不把认证配置或通知凭据收入证据档。
    directories = [root / name for name in (
        league, "premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1",
        "data", "config", "runtime", ".okooo-scraper/runtime",
        ".okooo-scraper/snapshots", ".okooo-scraper/schedules", "rag", "RAG")]
    candidates = [path for directory in directories for path in directory.rglob("*")
                  if path.suffix.lower() in (".md", ".json", ".csv", ".txt")]
    candidates += [path for path in root.glob("*.json")]
    candidates += [root / ".okooo-scraper/runtime/prediction_archive.json", root.parent / "MEMORY.md"]
    for path in sorted(set(candidates)):
        if any(marker in path.name.lower() for marker in ("credential", "secret", "token", "password", ".env")):
            continue
        if not path.is_file():
            continue
        data = path.read_bytes()
        relative = str(path.relative_to(root)) if path.is_relative_to(root) else "workspace/MEMORY.md"
        files[relative] = {"sha256": hashlib.sha256(data).hexdigest(),
                           "text": data.decode("utf-8"), "source_path": str(path),
                           "available_at": None, "legacy_availability": "unknown"}
    run_id = str(uuid4())
    snapshot = {
        "schema_version": 2, "run_id": run_id, "run_as_of": clock,
        "league": league, "match_date": match_date,
        "market": deepcopy(current_odds), "analysis_context": deepcopy(analysis_context),
        "files": files, "mode": "POSTHOC_EXPLORATION" if match_date < clock[:10] else "LIVE_CANDIDATE",
        "note": "逐字节保存输入；旧档可用时间未知不提升为在线资格。",
    }
    from storage.input_objects import store_input_object
    repository = RevisionRepository(base_dir)
    stored_files = {}
    with repository.transaction() as connection:
        for relative, entry in files.items():
            object_reference = store_input_object(repository, entry["text"], connection=connection)
            stored_files[relative] = {key: value for key, value in entry.items() if key != "text"}
            stored_files[relative]["input_object"] = object_reference
        reference = repository.append_in_transaction(connection, "run_snapshot", run_id,
            {**snapshot, "files": stored_files}, idempotency_key=run_id)
    return {**reference, "run_id": run_id, "run_as_of": clock, "snapshot": snapshot,
            "base_dir": str(root.resolve())}


def verify_run_inputs(frozen):
    from storage.frozen_inputs import snapshot_state
    changed = []
    for relative, item in frozen["snapshot"]["files"].items():
        try:
            from storage.backup import file_digest
            current = file_digest(item["source_path"])
        except OSError:
            current = None
        if current != item["sha256"]:
            changed.append(relative)
    gaps = list((snapshot_state() or {}).get("gaps") or [])
    return {"passed": not changed and not gaps, "changed_inputs": changed, "unfrozen_reads": gaps,
            "snapshot_id": frozen["record_id"], "input_hash": frozen["payload_hash"]}
