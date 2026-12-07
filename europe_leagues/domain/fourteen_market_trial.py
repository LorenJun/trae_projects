"""用户授权的14场盘口模型试运行；与正式模型资格和全局归档隔离。"""
from datetime import datetime, timedelta
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from domain.prediction_evidence import BEIJING, persistence_time_gate
from domain.market_quality import assess_full_real_market
from domain.lightweight_prediction import build_lightweight_prediction_result
from domain.okooo_native import _DOM
from okooo_live_snapshot import extract_current_odds
from runtime.okooo_access import OkoooAccessBlocked, assert_okooo_access_allowed
from runtime.prediction_progress import stage
from runtime.processes import run_owned


class TrialAccessVerificationRequired(ValueError):
    """An explicit verification response from a primary market."""


def _beijing_time(value):
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=BEIJING) if parsed.tzinfo is None else parsed.astimezone(BEIJING)


def compare_market_basis(previous, current):
    """检查聚合样本公司口径；显示名称相同也不宣称原生ID核验。"""
    markets = {}
    for market in ("欧赔", "亚值", "大小球"):
        groups = []
        for snapshot in (previous, current):
            rows = (snapshot.get(market) or {}).get("companies") or []
            groups.append(sorted({str(row["company"]) for row in rows
                                  if isinstance(row, dict) and row.get("company")}))
        before, after = groups
        status = ("unverified_company_set" if not before or not after else
                  "same_recorded_company_set" if before == after else "changed_recorded_company_set")
        markets[market] = {"status": status, "previous_companies": before,
                           "current_companies": after}
    return {"markets": markets,
            "changed_markets": [m for m, details in markets.items()
                                if details["status"] == "changed_recorded_company_set"],
            "notice": "仅核对记录的公司标签；集合变化或身份不明时，聚合概率差异不能全部归因于变盘。"}


def _native_display_name_matches(name, native_name, league, aliases):
    """已核验原生身份下的登记别名或至少两字的完整名称截断。"""
    from collectors.aliasing import normalize_team_name
    canonical = normalize_team_name(league, native_name, aliases)
    return (normalize_team_name(league, name, aliases) == canonical
            or len(name) >= 2 and (native_name.startswith(name) or canonical.startswith(name)))


def _bind_native_aliases(match, pending, *, base_dir):
    """仅在线采集补充本期同侧身份；已有冻结绑定不可被新响应替换。"""
    from collectors.aliasing import load_team_alias_map, normalize_team_name
    from domain.source_capture import capture_okooo_page, load_source_response, decode_source_document
    from storage.revisions import RevisionRepository
    from storage._jsonio import json_transaction, atomic_write_json
    repository = RevisionRepository(base_dir)
    aliases = load_team_alias_map(base_dir)
    league = match["league_name"]
    prepared = {}
    for side, name, team_url in sorted(set(pending)):
        canonical = normalize_team_name(league, match[side], aliases)
        if not _native_display_name_matches(name, canonical, league, aliases):
            raise ValueError("trial_team_alias_unverified:" + match[side])
        tid = re.fullmatch(r"/team/f([1-9]\d*)/", team_url)[1]
        records = repository.history("source_response", "okooo:team:" + tid)
        reference = ({key: records[-1][key] for key in ("record_id", "payload_hash")}
                     if records else capture_okooo_page(
                         base_dir, "https://m.okooo.com" + team_url)["source_response"])
        raw, metadata = load_source_response(repository, reference)
        if (metadata.get("verified") is not True or metadata.get("provider") != "okooo"
                or metadata.get("source_entity") != "team:" + tid
                or metadata.get("source_url") != "https://m.okooo.com" + team_url
                or metadata.get("http_status") != 200 or metadata.get("endpoint_verified") is not True
                or metadata.get("origin") != "network"
                or _beijing_time(metadata["first_seen_at"]) > datetime.now(BEIJING)
                or _beijing_time(metadata["first_seen_at"]) >= _beijing_time(
                    match["match_date"] + "T" + match["match_time"])):
            raise ValueError("trial_team_page_name_source_unverified")
        document = decode_source_document(raw, metadata)
        if (document.get("schema") != "okooo_native_team_translation_v1"
                or document.get("team_id") != tid
                or normalize_team_name(league, document["chinese_name"], aliases) != canonical
                or not _native_display_name_matches(name, document["chinese_name"], league, aliases)):
            raise ValueError("trial_team_alias_native_conflict:" + match[side])
        binding = {"side": side, "sfc_name": match[side], "market_header_name": name,
                   "team_id": tid, "source_response": reference, "team_document": document}
        if side in prepared and prepared[side]["team_id"] != tid:
            raise ValueError("trial_cross_market_team_name_conflict")
        prepared.setdefault(side, binding)
    path = Path(base_dir) / f"fourteen_{match['issue']}_collection.json"
    with json_transaction(path):
        collection = json.loads(path.read_text()) if path.exists() else {
            "issue": match["issue"], "matches": []}
        if collection.get("issue") != match["issue"]:
            raise ValueError("trial_alias_collection_issue_conflict")
        matches = collection.setdefault("matches", [])
        existing = [m for m in matches if m.get("match_id") == match["match_id"]]
        if len(existing) > 1:
            raise ValueError("trial_alias_collection_match_conflict")
        target = existing[0] if existing else dict(match)
        bindings = target.setdefault("issue_scoped_name_bindings", {})
        for side, binding in prepared.items():
            old = bindings.get(side) or target.get("issue_scoped_name_binding")
            if old and old != binding:
                raise ValueError("trial_team_binding_changed")
            bindings[side] = binding
        if not existing:
            matches.append(target)
        atomic_write_json(path, collection)


def verify_pages(snapshot, match, *, base_dir, allow_alias_capture=False):
    """复读三盘主响应、MatchID、同侧球队、状态、时间与本次采集时点。"""
    from domain.source_capture import load_source_response, decode_source_document
    from storage.revisions import RevisionRepository
    evidence = []
    bindings = {}
    pending = []
    for market in ("欧赔", "亚值", "大小球"):
        doc = (snapshot.get(market) or {}).get("current_quote_document") or {}
        raw, dom = doc.get("body", ""), doc.get("observed_dom", "")
        if (doc.get("status") != 200 or doc.get("from_cache") is not False
                or hashlib.sha256(raw.encode()).hexdigest() != doc.get("raw_sha256")
                or hashlib.sha256(dom.encode()).hexdigest() != doc.get("observed_dom_sha256")
                or parse_qs(urlsplit(doc.get("observation_url", "")).query).get("MatchID")
                   != [match["match_id"]]):
            raise ValueError("trial_market_response_unverified:" + market)
        headers = _DOM(dom).root.nodes(cls="match-nav-content")
        if len(headers) != 1:
            raise ValueError("trial_match_header_unverified:" + market)
        h = headers[0]
        teams = [(a.text(), a.attrs.get("href", "")) for a in h.nodes(tag="a")]
        if len(teams) != 2:
            raise ValueError("trial_match_teams_unverified:" + market)
        dates = h.nodes(cls="date")
        text = dates[0].text() if len(dates) == 1 else ""
        seen = _beijing_time(doc["first_seen_at"])
        day = seen.date() if "今天" in text else (
            seen + timedelta(days=1)).date() if "明天" in text else None
        md = re.search(r"(?:(20\d{2})[-/])?(\d{1,2})[-/](\d{1,2})", text)
        if day is None and md:
            from okooo_fetch_sfc_issue import _resolve_full_date
            full_date = (f"{md[1]}-{int(md[2]):02d}-{int(md[3]):02d}" if md[1] else
                         _resolve_full_date(f"{md[2]}-{md[3]}", ref=seen.replace(tzinfo=None)))
            day = datetime.fromisoformat(full_date).date() if full_date else None
        tm = re.search(r"(\d{1,2}):(\d{2})", text)
        requested = datetime.fromisoformat(
            match["match_date"] + "T" + match["match_time"]).replace(tzinfo=BEIJING)
        actual = datetime.combine(day, datetime.min.time()).replace(
            hour=int(tm[1]), minute=int(tm[2]), tzinfo=BEIJING) if day and tm else None
        if (actual != requested or seen >= requested or seen > datetime.now(BEIJING)
                or re.findall(r"""var\s+matchStatusGlobal\s*=\s*["'](-?\d+)""", dom) != ["-1"]):
            raise ValueError("trial_match_time_or_status_conflict:" + market)
        for (name, team_url), side in zip(teams, ("home_team", "away_team")):
            if name.startswith(match[side]):
                continue
            # Non-prefix labels must already have a match-scoped native team binding.
            previous_path = Path(base_dir) / f"fourteen_{match['issue']}_collection.json"
            previous = json.loads(previous_path.read_text()) if previous_path.exists() else {}
            old = next((m for m in previous.get("matches", []) if
                        previous.get("issue") == match["issue"]
                        and m.get("match_id") == match["match_id"]), {})
            binding = ((old.get("issue_scoped_name_bindings") or {}).get(side)
                       or old.get("issue_scoped_name_binding") or {})
            tid = binding.get("team_id")
            if not binding and allow_alias_capture:
                pending.append((side, name, team_url))
                continue
            if (binding.get("side") != side or binding.get("sfc_name") != match[side]
                    or team_url != "/team/f" + str(tid) + "/"):
                raise ValueError("trial_team_alias_unverified:" + match[side])
            raw_team, metadata = load_source_response(
                RevisionRepository(base_dir), binding["source_response"])
            if (binding.get("team_document") or {}).get("schema") == "okooo_team_page_name_observation_v1":
                # Some native team pages still use a legacy JPEG logo without
                # a numeric team ID. This scoped name observation is bound to
                # the response URL and three same-side market links; it does
                # not grant native translation or production qualification.
                if (metadata.get("provider") != "okooo"
                        or metadata.get("source_url") != "https://m.okooo.com/team/f" + str(tid) + "/"
                        or metadata.get("source_entity") != "team:" + str(tid)
                        or metadata.get("http_status") != 200
                        or metadata.get("endpoint_verified") is not True
                        or metadata.get("origin") != "network"
                        or metadata.get("error") != "okooo_native_team_binding_invalid"):
                    raise ValueError("trial_team_page_name_source_unverified")
                panels = _DOM(raw_team.decode("utf-8")).root.nodes(cls="name-panel")
                left = panels[0].nodes(cls="panel-left") if len(panels) == 1 else []
                divs = left[0].nodes(tag="div", direct=True) if len(left) == 1 else []
                if (len(divs) < 2 or "title" not in divs[0].attrs.get("class", "").split()
                        or not re.search(r"[\u3400-\u9fff]", divs[0].text())
                        or not divs[1].text() or re.search(r"[\u3400-\u9fff]", divs[1].text())):
                    raise ValueError("trial_team_page_names_unverified")
                verified = {"schema": "okooo_team_page_name_observation_v1",
                            "team_id": str(tid), "chinese_name": divs[0].text(),
                            "english_name": divs[1].text(), "sport": "soccer"}
            else:
                if (metadata.get("verified") is not True
                        or metadata.get("provider") != "okooo"
                        or metadata.get("source_url") != "https://m.okooo.com/team/f" + str(tid) + "/"
                        or metadata.get("source_entity") != "team:" + str(tid)
                        or metadata.get("http_status") != 200
                        or metadata.get("endpoint_verified") is not True
                        or metadata.get("origin") != "network"):
                    raise ValueError("trial_team_page_name_source_unverified")
                verified = decode_source_document(raw_team, metadata)
            if verified != binding["team_document"]:
                raise ValueError("trial_team_binding_changed")
            if binding.get("market_header_name") != name:
                from collectors.aliasing import load_team_alias_map, normalize_team_name
                aliases = load_team_alias_map(base_dir)
                native_name = verified["chinese_name"]
                if (normalize_team_name(match["league_name"], match[side], aliases)
                        != normalize_team_name(match["league_name"], native_name, aliases)
                        or not _native_display_name_matches(
                            name, native_name, match["league_name"], aliases)):
                    raise ValueError("trial_team_alias_native_conflict:" + match[side])
            bindings[side] = binding
        evidence.append({"market": market, "source_url": doc["observation_url"],
                         "captured_at": seen.isoformat(), "raw_sha256": doc["raw_sha256"],
                         "teams": teams, "kickoff_at": actual.isoformat(), "status": "scheduled"})
    # Display abbreviations can differ across market pages. Every page has
    # already validated its names; compare the ordered native team links.
    links = [tuple(url for _, url in e["teams"]) for e in evidence]
    if any(not re.fullmatch(r"/team/f[1-9]\d*/", url or "")
           for pair in links for url in pair):
        raise ValueError("trial_match_team_links_unverified")
    if any(pair != links[0] for pair in links):
        raise ValueError("trial_cross_market_team_conflict")
    if links[0][0] == links[0][1]:
        raise ValueError("trial_duplicate_native_team")
    if pending:
        _bind_native_aliases(match, pending, base_dir=base_dir)
        return verify_pages(snapshot, match, base_dir=base_dir)
    return {"passed": True, "pages": evidence, "name_bindings": bindings}


def _atomic_write(path, text):
    """同目录替换，读者只会读到完整旧版或新版。"""
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def verify_trial_freeze_binding(run, decision, fixture):
    """全部消费者共用成员语义门；研究标签不豁免错绑身份。"""
    from storage.revisions import digest
    run_ref = {key: run[key] for key in ("record_id", "payload_hash")}
    payload = decision["payload"]
    result = payload["result"]
    identities = {"issue": "issue", "issue_slot": "slot", "match_id": "match_id",
                  "home_team": "home_team", "away_team": "away_team", "league_name": "league_name",
                  "match_date": "match_date", "match_time": "match_time"}
    if (run["kind"] != "fourteen_issue_trial_run"
            or run["entity"] != run["payload"]["run_id"]
            or decision["kind"] != "fourteen_issue_trial_decision"
            or decision["entity"] != f"{run['entity']}:{fixture['slot']}"
            or run["payload_hash"] != digest(run["payload"])
            or decision["payload_hash"] != digest(payload)
            or payload.get("run_reference") != run_ref
            or payload.get("fixture") != fixture
            or fixture not in run["payload"]["matches"]
            or fixture["issue"] != run["payload"]["issue"]
            or any(result.get(key) != fixture.get(outer) for key, outer in identities.items())):
        raise ValueError("trial_freeze_binding_invalid")


def verify_trial_freeze_times(run, decision, fixture, *, now=None):
    """真实账本时点证明赛前冻结；正文时间不能替代独立入账证据。"""
    verify_trial_freeze_binding(run, decision, fixture)
    result = decision["payload"]["result"]
    generated = _beijing_time(run["payload"]["generated_at"])
    started = _beijing_time(run["recorded_at"])
    recorded = _beijing_time(decision["recorded_at"])
    predicted = _beijing_time(result["timestamp"])
    kickoff = _beijing_time(fixture["match_date"] + "T" + fixture["match_time"])
    captures = [_beijing_time((result["market_snapshot"])["captured_at"])]
    captures.extend(_beijing_time(page["captured_at"])
                    for page in result["source_page_checks"]["pages"])
    clock = now or datetime.now(BEIJING)
    if (len(captures) != 4 or not generated <= started <= predicted <= recorded < kickoff
            or recorded > clock or any(not generated.replace(microsecond=0) <= capture
                                      <= predicted for capture in captures)):
        raise ValueError("trial_freeze_not_prospective")
    return recorded


def verified_delivery_report(report, *, base_dir, now=None, scope_date=None):
    """本期授权试运行的独立交付复核；不调用或放宽正式发布资格门。"""
    from copy import deepcopy
    from storage.revisions import RevisionRepository, digest
    clock = now or datetime.now(BEIJING)
    clock = clock.replace(tzinfo=BEIJING) if clock.tzinfo is None else clock.astimezone(BEIJING)
    if (report.get("execution_policy") != "user_authorized_issue_market_trial_v1"
            or report.get("production_qualified") is not False
            or report.get("resume_requested") or report.get("match_count") != 14
            or report.get("pending_slots")):
        raise ValueError("trial_delivery_requires_complete_fresh_issue")
    if not scope_date and (report.get("state") != "complete"
            or report.get("success_count") != 14 or report.get("error_count")
            or report.get("blocked_count")):
        raise ValueError("trial_delivery_requires_complete_fresh_issue")
    items = report.get("predictions") or []
    if (len(items) != 14 or sorted(item["slot"] for item in items) != list(range(1, 15))
            or len({item["match_id"] for item in items}) != 14):
        raise ValueError("trial_delivery_slot_conflict")
    generated = _beijing_time(report["generated_at"])
    if generated > clock or clock - generated > timedelta(hours=1):
        raise ValueError("trial_delivery_refresh_expired")
    directory = Path(report["evidence_dir"]).resolve()
    expected = Path(base_dir).resolve() / ".okooo-scraper/snapshots/runtime_only/trial_runs" / report["issue"]
    if not directory.is_relative_to(expected) or directory.name != report["run_id"]:
        raise ValueError("trial_delivery_evidence_directory_invalid")
    repository = RevisionRepository(base_dir)
    run_ref = report.get("trial_run_reference") or {}
    run = repository.get_record(run_ref.get("record_id"))
    if (not run or run["kind"] != "fourteen_issue_trial_run"
            or run["payload_hash"] != run_ref.get("payload_hash")
            or run["payload"].get("run_id") != report["run_id"]
            or run["payload"].get("issue") != report["issue"]
            or run["payload"].get("generated_at") != report["generated_at"]):
        raise ValueError("trial_delivery_run_reference_invalid")
    fixture_keys = ("issue", "slot", "match_id", "league_name", "home_team",
                    "away_team", "match_date", "match_time")
    fixtures = {match["slot"]: match for match in run["payload"]["matches"]}
    if len(fixtures) != 14:
        raise ValueError("trial_delivery_fixture_membership_changed")
    for item in items:
        if any(item.get(key) != fixtures.get(item["slot"], {}).get(key) for key in fixture_keys):
            raise ValueError("trial_delivery_fixture_membership_changed")
    if scope_date:
        # An explicit Nations League night scope covers that entire competition
        # between Beijing noon and next noon; all issue identities remain checked.
        night_scope = scope_date.startswith("night:")
        if night_scope:
            start = _beijing_time(scope_date[6:] + "T12:00:00")
            end = start + timedelta(days=1)
            selected = [item for item in items if item["league_name"] == "欧国联"
                        and start <= _beijing_time(
                            item["match_date"] + "T" + item["match_time"]) < end]
        elif scope_date == "remaining":
            selected = [item for item in items if _beijing_time(
                item["match_date"] + "T" + item["match_time"]) > clock]
        else:
            datetime.strptime(scope_date, "%Y-%m-%d")
            selected = [item for item in items if item.get("match_date") == scope_date]
        selected_slots = {item["slot"] for item in selected}
        excluded = [item for item in items if item["slot"] not in selected_slots]
        if not selected or report.get("state") not in {"complete", "partial"}:
            raise ValueError("trial_delivery_scope_invalid")
        for item in excluded:
            if night_scope:
                # Outside the explicitly requested competition/time window.
                # Never infer selection from success/error status.
                continue
            kickoff = _beijing_time(item["match_date"] + "T" + item["match_time"])
            if (kickoff > clock or item.get("error") != "trial_match_already_started"
                    or (item.get("result") or {}).get("prediction_blocked") is not True):
                raise ValueError("trial_delivery_scope_excludes_nonstarted_fixture")
        expected_success = (sum(not item.get("error") for item in items)
                            if night_scope else len(selected))
        expected_blocked = (sum(bool((item.get("result") or {}).get("prediction_blocked"))
                                for item in items) if night_scope else len(excluded))
        expected_error = (sum(bool(item.get("error")) for item in items)
                          if night_scope else len(excluded))
        if (report.get("success_count") != expected_success
                or report.get("blocked_count") != expected_blocked
                or report.get("error_count") != expected_error):
            raise ValueError("trial_delivery_scope_counts_invalid")
        items = selected
    for item in items:
        result = item.get("result") or {}
        if (item.get("issue") != report["issue"] or item.get("error")
                or result.get("prediction_blocked") or result.get("production_qualified") is not False):
            raise ValueError("trial_delivery_member_invalid")
        if any(item.get(key) != fixtures.get(item["slot"], {}).get(key) for key in fixture_keys):
            raise ValueError("trial_delivery_fixture_membership_changed")
        result_keys = {"issue": "issue", "issue_slot": "slot", "match_id": "match_id",
                       "home_team": "home_team", "away_team": "away_team",
                       "league_name": "league_name", "match_date": "match_date", "match_time": "match_time"}
        if any(result.get(key) != item.get(outer) for key, outer in result_keys.items()):
            raise ValueError("trial_delivery_result_identity_conflict")
        decision_ref = item.get("decision_reference") or {}
        decision = repository.get_record(decision_ref.get("record_id"))
        if (not decision or decision["kind"] != "fourteen_issue_trial_decision"
                or decision["payload_hash"] != decision_ref.get("payload_hash")
                or decision["payload"].get("run_reference") != run_ref
                or decision["payload"].get("fixture") != fixtures[item["slot"]]
                or digest(decision["payload"].get("result")) != digest(result)):
            raise ValueError("trial_delivery_independent_freeze_changed")
        verify_trial_freeze_times(run, decision, fixtures[item["slot"]], now=clock)
        snapshot_path = Path(result["snapshot_path"]).resolve()
        receipt_path = directory / f"decision_{item['slot']}.json"
        if not snapshot_path.is_relative_to(directory):
            raise ValueError("trial_delivery_snapshot_outside_run")
        raw = snapshot_path.read_bytes()
        frozen = receipt_path.read_bytes()
        if (hashlib.sha256(raw).hexdigest() != result.get("snapshot_sha256")
                or hashlib.sha256(frozen).hexdigest() != item.get("decision_sha256")
                or digest(json.loads(frozen)) != digest(result)):
            raise ValueError("trial_delivery_frozen_decision_changed")
        snapshot = json.loads(raw)
        if (str(snapshot.get("match_id")) != item["match_id"]
                or _beijing_time(snapshot["captured_at"]) < generated.replace(microsecond=0)):
            raise ValueError("trial_delivery_snapshot_not_fresh")
        checks = verify_pages(snapshot, item, base_dir=base_dir)
        if any(_beijing_time(page["captured_at"]) < generated.replace(microsecond=0)
               or _beijing_time(page["captured_at"]) > _beijing_time(result["timestamp"])
               for page in checks["pages"]):
            raise ValueError("trial_delivery_source_page_not_fresh")
        if (digest(checks) != digest(result.get("source_page_checks"))
                or not assess_full_real_market(extract_current_odds(snapshot))["passed"]
                or not persistence_time_gate(result, now=clock)["passed"]):
            raise ValueError("trial_delivery_evidence_or_time_invalid")
    verified = deepcopy(report)
    if scope_date:
        verified["predictions"] = deepcopy(items)
        verified["delivery_scope"] = {
            "match_date": scope_date, "slots": [item["slot"] for item in items],
            "excluded_started_slots": [item["slot"] for item in excluded if
                _beijing_time(item["match_date"] + "T" + item["match_time"]) <= clock],
            "excluded_outside_scope_slots": [item["slot"] for item in excluded if
                _beijing_time(item["match_date"] + "T" + item["match_time"]) > clock],
            "source_state": report["state"],
        }
    return verified


def check_delivery_deadlines(report, *, now=None):
    """网络调用前最后复核；留30秒准备余量，避免渲染/落盘跨过开球。"""
    clock = now or datetime.now(BEIJING)
    generated = _beijing_time(report["generated_at"])
    if generated > clock or clock - generated > timedelta(hours=1):
        raise ValueError("trial_delivery_refresh_expired")
    for item in report["predictions"]:
        result = item["result"]
        kickoff = _beijing_time(result["match_date"] + "T" + result["match_time"])
        if not persistence_time_gate(result, now=clock)["passed"] or kickoff <= clock + timedelta(seconds=30):
            raise ValueError("trial_delivery_deadline_reached")


def analyze_authorized_issue(*, base_dir, issue, output_path="", write_output=True, resume=False):
    """默认重新采集；仅显式resume允许复用经复核的赛前冻结结果。"""
    out = (Path(output_path) if output_path else
           Path(base_dir).parent / f"fourteen_{issue}_prediction.md").resolve()
    if not write_output:
        return _analyze_authorized_issue(base_dir=base_dir, issue=issue,
                                        output_path=str(out), write_output=False, resume=resume)
    out.parent.mkdir(parents=True, exist_ok=True)
    # 保留锁文件inode，不能在解锁后删除而使等待者与新进程锁住不同文件。
    with out.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("trial_output_in_use:" + str(out)) from exc
        return _analyze_authorized_issue(base_dir=base_dir, issue=issue,
                                        output_path=str(out), write_output=True, resume=resume)


def _analyze_authorized_issue(*, base_dir, issue, output_path, write_output, resume):
    from domain.fourteen_issue_prediction import load_issue_matches, _resolve_mode, _render_issue_section
    root = Path(base_dir)
    stage("fourteen_fixtures_start", issue=issue, resume=resume)
    payload = load_issue_matches(base_dir=base_dir, issue=issue, source="sfc", force_refresh=True)
    issue = payload["issue"]
    out = Path(output_path) if output_path else root.parent / f"fourteen_{issue}_prediction.md"
    checkpoint = out.with_suffix(".json")
    run_id = datetime.now(BEIJING).strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:12]
    evidence_dir = root / ".okooo-scraper/snapshots/runtime_only/trial_runs" / issue / run_id
    report = {
        "issue": issue, "notice_url": payload["notice_url"], "source": "sfc",
        "source_access": payload.get("source_access", {}),
        "generated_at": datetime.now(BEIJING).isoformat(), "match_count": len(payload["matches"]),
        "success_count": 0, "blocked_count": 0, "error_count": 0, "predictions": [],
        "execution_policy": "user_authorized_issue_market_trial_v1",
        "model": "existing_lightweight_three_market_model",
        "production_qualified": False, "state": "running", "output_path": str(out),
        "run_id": run_id, "evidence_dir": str(evidence_dir), "resume_requested": resume,
        "warnings": ["本期用户授权盘口模型试运行，非已登记生产模型或历史准确率验收。"],
    }
    if write_output:
        from storage.revisions import RevisionRepository
        repository = RevisionRepository(base_dir)
        run = repository.append("fourteen_issue_trial_run", run_id, {
            "run_id": run_id, "issue": issue, "generated_at": report["generated_at"],
            "matches": payload["matches"], "execution_policy": report["execution_policy"]})
        report["trial_run_reference"] = {key: run[key] for key in ("record_id", "payload_hash")}
    baseline = {}
    if checkpoint.exists():
        try:
            baseline = json.loads(checkpoint.read_text())
        except (OSError, ValueError):
            if resume:
                raise ValueError("trial_resume_checkpoint_unreadable")
            report["warnings"].append("旧报告不可读，本次仍重新采集；不提供两版公司集合对比。")
    # 恢复中断批次只继续未完成场次；已冻结赛前结果保留其真实采集时点。
    if resume and checkpoint.exists():
        previous = baseline
        fixtures = {m["slot"]: m for m in payload["matches"]}
        if previous.get("issue") == issue and previous.get("execution_policy") == report["execution_policy"]:
            for item in previous.get("predictions", []):
                target = fixtures.get(item.get("slot"), {})
                same = all(item.get(k) == target.get(k) for k in (
                    "match_id", "home_team", "away_team", "match_date", "match_time", "league_name"))
                result = item.get("result") or {}
                if (same and not item.get("error") and not result.get("prediction_blocked")
                        and (result.get("source_page_checks") or {}).get("passed")):
                    try:
                        saved_path = Path(result["snapshot_path"])
                        raw = saved_path.read_bytes()
                        if hashlib.sha256(raw).hexdigest() != result.get("snapshot_sha256"):
                            raise ValueError("trial_resume_snapshot_changed")
                        snapshot = json.loads(raw)
                        checks = verify_pages(snapshot, target, base_dir=base_dir)
                        if (json.loads(json.dumps(checks)) != result["source_page_checks"]
                                or str(snapshot.get("match_id")) != target["match_id"]
                                or not assess_full_real_market(extract_current_odds(snapshot))["passed"]
                                or not (result.get("persistence_time_gate") or {}).get("passed")):
                            raise ValueError("trial_resume_evidence_unverified")
                    except (OSError, ValueError, KeyError, TypeError) as exc:
                        report["warnings"].append(f"第{item['slot']}场恢复证据失效，重新采集：{exc}")
                    else:
                        if not any(p["slot"] == item["slot"] for p in report["predictions"]):
                            # 旧冻结批次只纠正展示语义，保留方向、排序与采集时点。
                            from domain.lightweight_score_projection import SCORE_SCHEMAS
                            if result.get("score_probability_semantics") not in SCORE_SCHEMAS:
                                result["top_scores"] = [[score[0], None] for score in result.get("top_scores", [])]
                                result["score_probability_semantics"] = "heuristic_rank_only"
                            if (result.get("over_under") or {}).get("available"):
                                # Legacy defaults must not relabel frozen review-adjusted weights.
                                result["over_under"].setdefault("probability_semantics", "price_implied_weight")
                                result["over_under"].setdefault("calibrated", False)
                            report["predictions"].append(item)
            report["success_count"] = len(report["predictions"])
            report["resumed_from"] = previous.get("updated_at")
    elif resume:
        raise ValueError("trial_resume_checkpoint_missing")
    if write_output:
        evidence_dir.mkdir(parents=True, exist_ok=False)
        # 每次覆盖交付前保存上一版完整报告，不改动已冻结快照。
        for path in (checkpoint, out):
            if path.exists():
                shutil.copy2(path, evidence_dir / ("previous_" + path.name))
    done = {item["slot"] for item in report["predictions"]}

    def save():
        if not write_output:
            return
        report["updated_at"] = datetime.now(BEIJING).isoformat()
        report["predictions"].sort(key=lambda item: item["slot"])
        report["blocked_count"] = sum(bool((item.get("result") or {}).get("prediction_blocked"))
                                      for item in report["predictions"])
        completed = {item["slot"] for item in report["predictions"]}
        report["pending_slots"] = [m["slot"] for m in payload["matches"] if m["slot"] not in completed]
        out.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(checkpoint, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        text = "# 14场用户授权盘口模型试运行\n\n"
        text += "计算依据：现有三盘盘口模型；未登记联赛的概率修正保留观察，不强加无验证调权。"
        text += "本期单独交付，production_qualified=false，不计入正式模型准确率。\n\n"
        text += "新比分为未校准盘口联合分布全局前三，保护比分另列；旧冻结模板仍仅为参考排名。大小球百分比为盘口权重，非赢盘概率；胜平负为未校准验收的盘口模型估计。\n\n"
        text += f"批次状态：{report['state']}；未执行场次：{report['pending_slots']}。\n\n"
        text += "\n".join("- " + warning for warning in report["warnings"]) + "\n\n"
        text += _render_issue_section(report)
        _atomic_write(out, text + "\n")

    save()
    for match in payload["matches"]:
        if match["slot"] in done:
            continue
        mode = _resolve_mode(match["league_name"])
        capture_access = {}
        reason = None
        stop_for_access = False
        try:
            kickoff = datetime.fromisoformat(
                match["match_date"] + "T" + match["match_time"]).replace(tzinfo=BEIJING)
            if datetime.now(BEIJING) >= kickoff:
                raise ValueError("trial_match_already_started")
            assert_okooo_access_allowed(base_dir)
            capture_start = datetime.now(BEIJING)
            cmd = [
                sys.executable, "-B", str(root / "okooo_save_snapshot.py"),
                "--league", match["league_name"], "--team1", match["home_team"],
                "--team2", match["away_team"], "--match-id", match["match_id"],
                "--date", match["match_date"], "--time", match["match_time"],
                "--driver", "local-chrome", "--overwrite", "--no-odds-fresh-session",
                "--out-dir", str(evidence_dir),
                "--chrome-user-data-dir", str(root / ".okooo-scraper/chrome_profile"),
            ]
            timeout = min(600, (kickoff - datetime.now(BEIJING)).total_seconds())
            if timeout <= 0:
                raise ValueError("trial_match_already_started")
            stage("fourteen_capture_start", issue=issue, slot=match["slot"],
                  match_id=match["match_id"], timeout_seconds=round(timeout, 1))
            cp = run_owned(cmd, cwd=root, capture_output=True, text=True, timeout=timeout)
            if cp.returncode:
                # The collector can exit before producing a snapshot when the
                # observed response has already opened the site breaker.
                assert_okooo_access_allowed(base_dir)
                raise ValueError("trial_fetch_failed:" + cp.stderr[-4000:])
            output_lines = cp.stdout.strip().splitlines()
            if not output_lines:
                raise ValueError("trial_fetch_snapshot_missing")
            snapshot_path = Path(output_lines[-1])
            if not snapshot_path.resolve().is_relative_to(evidence_dir.resolve()):
                raise ValueError("trial_snapshot_outside_run")
            snapshot = json.loads(snapshot_path.read_text())
            capture_access = {
                "mobile_access": snapshot.get("mobile_access", {}),
                "markets": {
                    market: {
                        "mobile_profile": ((snapshot.get(market) or {}).get("current_quote_document") or {}).get(
                            "mobile_profile") or (snapshot.get(market) or {}).get("mobile_profile", {}),
                        "attempts": (snapshot.get(market) or {}).get("_attempts", []),
                    } for market in ("欧赔", "亚值", "大小球")
                },
            }
            markets = [snapshot.get(k) or {} for k in ("欧赔", "亚值", "大小球")]
            assert_okooo_access_allowed(base_dir)
            # Legacy extractor flags include local parse/network failures. Only
            # the underlying quote page's challenge can stop the whole issue.
            if any((m.get("current_quote_document") or {}).get("verification_required") is True
                   for m in markets):
                raise TrialAccessVerificationRequired("trial_access_verification_required")
            if any(m.get("blocked") or m.get("verification_required") for m in markets):
                raise ValueError("trial_match_market_blocked")
            if (str(snapshot.get("match_id")) != match["match_id"]
                    or _beijing_time(snapshot["captured_at"]) < capture_start.replace(microsecond=0)):
                raise ValueError("trial_fresh_snapshot_required")
            checks = verify_pages(snapshot, match, base_dir=base_dir, allow_alias_capture=True)
            if any(_beijing_time(page["captured_at"]) < capture_start.replace(microsecond=0)
                   or _beijing_time(page["captured_at"]) > datetime.now(BEIJING)
                   for page in checks["pages"]):
                raise ValueError("trial_source_page_not_fresh")
            odds = extract_current_odds(snapshot)
            quality = assess_full_real_market(odds)
            if not quality["passed"]:
                raise ValueError("trial_missing_real_markets:" + ",".join(quality["missing_markets"]))
            result = build_lightweight_prediction_result(
                snapshot=odds, league_name=match["league_name"], league_code=mode["league_code"],
                home_team=match["home_team"], away_team=match["away_team"],
                match_date=match["match_date"], match_time=match["match_time"],
                match_id=match["match_id"], base_dir=base_dir, defer_publication=True,
                issue_market_trial=True)
            temporal = persistence_time_gate(result)
            if result.get("prediction_blocked") or not temporal["passed"]:
                raise ValueError(result.get("blocked_reason") or temporal.get("reason"))
            result.update(
                issue=issue, issue_slot=match["slot"], issue_mode="market_trial",
                production_qualified=False, execution_policy=report["execution_policy"],
                source_page_checks=checks, persistence_time_gate=temporal,
                capture_access=capture_access,
                snapshot_path=str(snapshot_path),
                snapshot_sha256=hashlib.sha256(snapshot_path.read_bytes()).hexdigest(),
                retrieved_memory_explanation=result.get("retrieved_memory_explanation", "")
                    + " 用户授权14场盘口模型试运行，仅本期交付。",
            )
            if baseline.get("issue") == issue:
                prior = next((p for p in baseline.get("predictions", [])
                              if all(p.get(k) == match.get(k) for k in (
                                  "slot", "match_id", "home_team", "away_team",
                                  "match_date", "match_time", "league_name"))), {})
                prior_result = prior.get("result") or {}
                if prior_result.get("market_snapshot") and not prior_result.get("prediction_blocked"):
                    comparison = compare_market_basis(prior_result["market_snapshot"], odds)
                    result["market_comparison_basis"] = comparison
                    if comparison["changed_markets"]:
                        report["warnings"].append(
                            f"第{match['slot']}场公司集合变化：{'、'.join(comparison['changed_markets'])}；"
                            "聚合概率差异不能全部归因于变盘。")
            item = {**match, "mode": "market_trial", "result": result}
            if write_output:
                frozen = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
                _atomic_write(evidence_dir / f"decision_{match['slot']}.json", frozen)
                item["decision_sha256"] = hashlib.sha256(frozen.encode()).hexdigest()
                decision = repository.append("fourteen_issue_trial_decision", f"{run_id}:{match['slot']}",
                    {"run_reference": report["trial_run_reference"], "fixture": match, "result": result})
                item["decision_reference"] = {key: decision[key] for key in ("record_id", "payload_hash")}
            report["predictions"].append(item)
            report["success_count"] += 1
        except (OkoooAccessBlocked, TrialAccessVerificationRequired) as exc:
            reason = str(exc)
            stop_for_access = True
        except subprocess.TimeoutExpired as exc:
            reason = "trial_fetch_timeout"
            capture_access["timeout_seconds"] = exc.timeout
            capture_access["owned_cleanup"] = getattr(exc, "owned_cleanup", {})
        except Exception as exc:
            reason = str(exc) or type(exc).__name__
        if reason is not None:
            report["predictions"].append({**match, "mode": "market_trial", "error": reason,
                                          "capture_access": capture_access,
                                          "result": {"prediction_blocked": True, "blocked_reason": reason}})
            report["error_count"] += 1
            if stop_for_access:
                report["state"] = "access_verification_required"
        save()
        stage("fourteen_slot_finished", issue=issue, slot=match["slot"],
              match_id=match["match_id"], status="blocked" if reason is not None else "success",
              stopped_for_access=stop_for_access)
        if stop_for_access:
            break
    else:
        report["state"] = ("partial" if report["success_count"] else "failed") if report["error_count"] else "complete"
        from domain.football_pool import build_pool_portfolios
        report["pool_portfolios"] = build_pool_portfolios(report["predictions"])
        from domain.trial_pool import build_trial_renjiu_plans
        try:
            report["pool_portfolios"]["trial_renjiu"] = build_trial_renjiu_plans(
                report, base_dir=base_dir)
        except (ValueError, TypeError, KeyError) as exc:
            report["pool_portfolios"]["trial_renjiu"] = {
                "plans": [], "available": False, "reason": str(exc),
                "production_qualified": False}
        save()
    completed = {item["slot"] for item in report["predictions"]}
    report["pending_slots"] = [m["slot"] for m in payload["matches"] if m["slot"] not in completed]
    report["blocked_count"] = sum(bool((item.get("result") or {}).get("prediction_blocked"))
                                  for item in report["predictions"])
    return report
