"""采集边界只映射供应商明确提供的报价字段；抓取时间不代替报价时间。"""
from copy import deepcopy
import hashlib
import math
import re
from urllib.parse import parse_qsl, urlsplit

from domain.prediction_evidence import parse_time


def _page_quote(cell, market, *, initial=False):
    """Only read the specified phase/market; a page initial has no quote timestamp."""
    from domain.odds import parse_handicap_value
    if market == "欧赔":
        keys = ("home", "draw", "away")
        kinds = ("sheng", "ping", "fu") if initial else ("xinsheng", "xinping", "xinfu")
        nodes = [[node for node in cell.nodes(tag="span") if node.attrs.get("type") == kind]
                 for kind in kinds]
    elif market == "亚值":
        keys = ("home_water", "line", "away_water")
        kinds = ("zhu", "chu", "ke") if initial else ("xinzhu", "xin", "xinke")
        nodes = [[node for node in cell.nodes() if node.attrs.get("type") == kind]
                 for kind in kinds]
    else:
        keys = ("over", "line", "under")
        phase = "chu" if initial else "xin"
        nodes = [cell.nodes(cls=kind) for kind in (
            f"sort-{phase}-daqiu", f"filter-{phase}", f"sort-{phase}-xiaoqiu")]
    if any(len(items) != 1 for items in nodes):
        return {}, "row_invalid"
    raw_values = [items[0].text() for items in nodes]
    try:
        # Native current pages can include a six-goal alternate company line.
        # Keep this capture extension local: frozen model-side historical parsers
        # retain their original dependency fingerprints and replay semantics.
        native_deep_lines = {"六球": -6.0, "受让六球": 6.0, "受六球": 6.0}
        values = [parse_handicap_value(native_deep_lines.get(value, value)) if market == "亚值" and key == "line"
                  else float(value) for key, value in zip(keys, raw_values)]
    except (TypeError, ValueError):
        return {}, "value_invalid"
    if any(value is None or not math.isfinite(value) for value in values):
        return {}, "value_invalid"
    if initial:
        for key, value in zip(keys, values):
            if key == "line":
                if (abs(value) > 20 or abs(value * 4 - round(value * 4)) > 1e-8
                        or (market == "大小球" and value <= 0)):
                    return {}, "value_invalid"
            elif value <= (1 if market == "欧赔" else 0):
                return {}, "value_invalid"
    return {"raw_value": raw_values, **dict(zip(keys, values))}, None


def decode_current_quotes(document, *, match_id, market):
    """复读同公司初/当前展示报价；不证明原生开盘时点、制式或结算合同。"""
    from domain.okooo_native import _DOM
    from okooo_mobile_access import OKOOO_CACHE_QUERY_KEYS
    body, dom = document.get("body"), document.get("observed_dom")
    if (not isinstance(body, str) or not isinstance(dom, str)
            or document.get("status") != 200 or document.get("from_cache") is not False
            or document.get("market") != market or document.get("verification_required")
            or document.get("access_blocked")
            or hashlib.sha256(body.encode()).hexdigest() != document.get("raw_sha256")
            or hashlib.sha256(dom.encode()).hexdigest() != document.get("observed_dom_sha256")
            or not parse_time(document.get("first_seen_at"))):
        raise ValueError("current_document_unverified")
    expected = {"欧赔": "odds", "亚值": "handicap", "大小球": "overunder"}[market]
    for key in ("url", "observation_url"):
        url = urlsplit(document.get(key) or "")
        query = parse_qsl(url.query, keep_blank_values=True)
        args = dict(query)
        if (url.scheme != "https" or url.netloc != "m.okooo.com" or url.fragment
                or len(query) != len(args) or args.get("MatchID") != str(match_id)
                or set(args) - ({"MatchID", "from"} | OKOOO_CACHE_QUERY_KEYS)
                or url.path != ("/match/odds.php" if market == "欧赔" else "/match/handicap.php")):
            raise ValueError("current_market_identity_invalid")
    root = _DOM(dom).root
    if re.search(r"请完成验证|滑动.*验证|访问受限", root.text()):
        raise ValueError("current_capture_blocked")
    rows, seen = [], set()
    for table in root.nodes(tag="table", cls="matchtable"):
        for tr in table.nodes(tag="tr"):
            cells = tr.nodes(tag="td", direct=True)
            if len(cells) < 3:
                continue
            link = re.search(r"window\.location='([^']+)'", tr.attrs.get("onclick", ""))
            pid = None
            if link:
                url = urlsplit(link[1])
                query = parse_qsl(url.query, keep_blank_values=True)
                args = dict(query)
                if args.get("Type", "").lower() != expected:
                    continue
                if (url.path != "/match/change.php" or url.scheme or url.netloc or url.fragment
                        or len(query) != len(args) or set(args) != {"mid", "pid", "Type"}
                        or args.get("mid") != str(match_id)
                        or not re.fullmatch(r"[1-9]\d*", args.get("pid", ""))):
                    raise ValueError("current_company_identity_invalid")
                pid = args["pid"]
                if pid == "24":
                    continue
            elif market != "大小球" or not cells[2].nodes(cls="sort-xin-daqiu"):
                continue
            label = cells[0].text()
            if re.search(r"平均|consensus|average", label, re.I):
                continue
            current, error = _page_quote(cells[2], market)
            if error:
                raise ValueError("current_market_" + error)
            initial, initial_error = _page_quote(cells[1], market, initial=True)
            identity = pid or label
            if not label or identity in seen:
                raise ValueError("current_company_ambiguous")
            seen.add(identity)
            missing = ["settlement_rules_unproven", "native_price_format_unproven"]
            if pid is None:
                missing.append("native_company_id_unproven")
            metadata = {"display_company": label, "provider_company_id": pid,
                        "bookmaker": "okooo:" + pid if pid else None,
                        "market_id": expected, "quote_at": None,
                        "captured_at": document["first_seen_at"],
                        "qualification_errors": missing}
            rows.append({**metadata, **current,
                         "initial": {**deepcopy(metadata), **initial,
                                     "source_kind": "page_display_initial"} if initial else {},
                         "initial_status": "parsed" if initial else "missing_or_invalid",
                         "initial_errors": ["initial_market_" + initial_error] if initial_error else []})
    if not rows:
        raise ValueError("current_market_rows_missing")
    return {"match_id": str(match_id), "market": market, "rows": rows,
            "raw_sha256": document["raw_sha256"],
            "observed_dom_sha256": document["observed_dom_sha256"]}


def bind_current_quotes(block, *, match_id, market):
    """采集和不可变复读共用：禁止用解析后 verified 元数据代替原文证据。"""
    # Requalification cannot retain executable aliases from an older snapshot.
    # Even a malformed/blocked new document must invalidate these aliases.
    for key in ("first_seen", "current", "latest_as_of", "execution_company"):
        block.pop(key, None)
    block.pop("current_native_quotes", None)
    block["companies"] = []
    try:
        decoded = decode_current_quotes(block["current_quote_document"],
                                        match_id=match_id, market=market)
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        block.setdefault("source_final", deepcopy(block.get("final")))
        block.setdefault("source_initial", deepcopy(block.get("initial")))
        block.update(final={}, initial={}, blocked=True,
                     current_quote_validation_error=str(exc))
        raise
    if block.pop("current_quote_validation_error", None) is not None:
        block.pop("blocked", None)
    block["current_native_quotes"] = decoded
    block["companies"] = [
        {"company": row["bookmaker"] or row["display_company"],
         "initial": {**row["initial"], "verified": False} if row["initial"] else {},
         "final": {**{key: value for key, value in row.items() if key != "initial"},
                   "verified": False}}
        for row in decoded["rows"]]
    block["company_mode"] = "multi_company_consensus"
    return decoded


def decode_quote_history(document, *, match_id, market):
    """独立复读固定变化表。没有年份/制式/开盘口径时只提供诊断证据。"""
    from domain.okooo_native import _DOM
    body = document.get("body")
    if (not isinstance(body, str) or document.get("status") != 200
            or document.get("from_cache") is not False
            or hashlib.sha256(body.encode("utf-8")).hexdigest() != document.get("raw_sha256")):
        raise ValueError("quote_native_response_invalid")
    url = urlsplit(document.get("url") or "")
    query = parse_qsl(url.query, keep_blank_values=True)
    if len(dict(query)) != len(query):
        raise ValueError("quote_native_query_ambiguous")
    args = dict(query)
    expected = {"欧赔": "odds", "亚值": "handicap", "大小球": "overunder"}.get(market)
    if (url.scheme != "https" or url.netloc != "m.okooo.com"
            or url.path != "/match/change.php" or url.fragment
            or args.get("mid") != str(match_id) or args.get("Type", "").lower() != expected
            or not re.fullmatch(r"[1-9]\d*", args.get("pid", "")) or args["pid"] == "24"):
        raise ValueError("quote_native_market_identity_invalid")
    root = _DOM(body).root
    selected = root.nodes(tag="a", cls="selected")
    tables = root.nodes(tag="table", cls="changeTable")
    if (len(selected) != 1 or selected[0].attrs.get("pid") != args["pid"]
            or len(tables) != 1):
        raise ValueError("quote_native_company_or_table_ambiguous")
    rows = []
    for tr in tables[0].nodes(tag="tr"):
        cells = tr.nodes(tag="td", direct=True)
        if len(cells) != 2:
            raise ValueError("quote_native_row_invalid")
        values = [span.text() for span in cells[0].nodes(tag="span")]
        if (len(values) != 3 or not values or not cells[1].attrs.get("time")
                or "jsChangeContent" not in cells[1].attrs.get("class", "").split()):
            raise ValueError("quote_native_row_invalid")
        rows.append({"raw_value": values, "native_time": cells[1].attrs["time"],
                     "display_time": cells[1].text()})
    if not rows:
        raise ValueError("quote_native_rows_missing")
    return {"provider_company_id": args["pid"], "display_company": selected[0].text(),
            "match_id": str(match_id), "market": market, "rows": rows,
            "first_seen_at": document.get("first_seen_at"),
            "raw_sha256": document["raw_sha256"],
            "qualification_errors": ["native_quote_year_unproven", "opening_history_completeness_unproven",
                                     "settlement_rules_unproven", "native_price_format_unproven"]}


def _candidate_errors(chosen, name, clock, *, snapshot_mode=False):
    errors = []
    rows = {}
    phases = (("latest_as_of", "final"),) if snapshot_mode else (
        ("initial", "initial"), ("latest_as_of", "final"))
    for phase, source_phase in phases:
        row = deepcopy(chosen.get(source_phase) or {})
        if not isinstance(row, dict):
            errors.append(name + "." + phase + ":source_row_invalid")
            continue
        quote = parse_time(row.get("quote_at"))
        for key in ("bookmaker", "market_id", "rules", "raw_format", "raw_value"):
            if not row.get(key):
                errors.append(name + "." + phase + ":" + key + "_missing")
            elif key != "raw_value" and not isinstance(row[key], str):
                errors.append(name + "." + phase + ":" + key + "_invalid")
        if re.search(r"平均|consensus|average", str(row.get("bookmaker") or ""), re.I):
            errors.append(name + "." + phase + ":aggregate_not_executable")
        if not clock or (quote > clock if quote else not snapshot_mode):
            errors.append(name + "." + phase + ":native_quote_time_unverified")
        if snapshot_mode and row.get("quote_at") and not quote:
            errors.append(name + "." + phase + ":native_quote_time_invalid")
        if phase == "initial" and row.get("source_kind") != "source_opening":
            errors.append(name + ":opening_unproven")
        if row.get("verified") is not True:
            errors.append(name + "." + phase + ":source_row_unverified")
        rows[phase] = row
    if len(rows) == 2:
        for key in ("bookmaker", "market_id", "rules"):
            if rows["initial"].get(key) != rows["latest_as_of"].get(key):
                errors.append(name + ":" + key + "_chain_mismatch")
        first, last = (parse_time(rows[phase].get("quote_at")) for phase in ("initial", "latest_as_of"))
        if first and last and first > last:
            errors.append(name + ":opening_after_latest")
    return errors, rows


def attach_captured_chain(payload, *, raw_reference, captured_at,
                          mode="source_opening", baseline=None):
    errors, quote_times = [], []
    clock = parse_time(captured_at)
    snapshot_mode = mode == "first_seen_snapshot_v1"
    if mode not in ("source_opening", "first_seen_snapshot_v1"):
        raise ValueError("market_capture_mode_invalid")
    if snapshot_mode:
        payload["market_capture_mode"] = mode
        if baseline is not None:
            if any(payload.get(key) != baseline.get(key) for key in
                   ("match_id", "league_code", "match_date", "home_team", "away_team")):
                errors.append("snapshot:fixture_mismatch")
    for name in ("欧赔", "亚值", "大小球"):
        block = payload.get(name)
        if not isinstance(block, dict):
            errors.append(name + ":missing_market")
            continue
        if snapshot_mode:
            block.setdefault("source_initial", deepcopy(block.get("initial")))
            block.setdefault("source_companies", deepcopy(block.get("companies")))
            if block.get("blocked") or block.get("verification_required"):
                errors.append(name + ":current_capture_blocked")
            document = block.get("current_quote_document")
            if document is not None:
                try:
                    bind_current_quotes(block, match_id=payload.get("match_id"), market=name)
                    errors.extend(name + ":" + reason for row in block["current_native_quotes"]["rows"]
                                  for reason in row["qualification_errors"])
                except (ValueError, TypeError, AttributeError) as exc:
                    errors.append(name + ":" + str(exc))
        candidates = block.get("companies") or []
        if snapshot_mode and name == "亚值":
            from domain.market_quality import asian_source_conflicts
            # The source opening is diagnostic only; contradictions in the
            # current raw handicap row must survive the company projection.
            source_rows = [{**item, "initial": {}} for item in candidates if isinstance(item, dict)]
            if asian_source_conflicts({"companies": source_rows}):
                errors.append(name + ":current_source_line_conflict")
        if block.get("native_quote_document") is not None:
            try:
                block["native_quote_history"] = decode_quote_history(
                    block["native_quote_document"], match_id=payload.get("match_id"), market=name)
            except (ValueError, TypeError, AttributeError) as exc:
                block["native_quote_history"] = {"qualification_errors": [str(exc)]}
        # Consensus prices cannot be relabelled as an executable company quote.
        chosen = None
        if block.get("company_mode") == "single_company" and len(candidates) == 1:
            chosen = candidates[0]
        elif block.get("bookmaker") and block.get("company_mode") == "single_company":
            chosen = block
        elif block.get("company_mode") == "multi_company_consensus":
            # Deterministic choice among fully evidenced native company chains.
            # Keep the consensus object and prices for analysis, not consumption.
            qualified = [item for item in candidates if isinstance(item, dict)
                         and not _candidate_errors(item, name, clock,
                                                   snapshot_mode=snapshot_mode)[0]]
            if qualified:
                phase = "final" if snapshot_mode else "initial"
                keys = [(item[phase]["bookmaker"], item[phase]["market_id"])
                        for item in qualified]
                if len(set(keys)) != len(keys):
                    errors.append(name + ":executable_company_ambiguous")
                else:
                    chosen = min(qualified, key=lambda item: (
                        str(item[phase]["bookmaker"]), str(item[phase]["market_id"])))
                    if snapshot_mode and baseline:
                        prior = (baseline.get(name) or {}).get("first_seen") or {}
                        matching = [item for item in qualified if all(
                            item["final"].get(key) == prior.get(key)
                            for key in ("bookmaker", "market_id", "rules", "raw_format"))]
                        if len(matching) == 1:
                            chosen = matching[0]
        if not isinstance(chosen, dict):
            errors.append(name + ":executable_bookmaker_not_proven")
            if snapshot_mode:
                for item in candidates:
                    if isinstance(item, dict):
                        errors.extend(_candidate_errors(item, name, clock, snapshot_mode=True)[0])
            if not snapshot_mode:
                errors.extend(name + ":" + reason for reason in
                              (block.get("native_quote_history") or {}).get("qualification_errors", []))
            block["capture_chain_errors"] = [error for error in errors if error.startswith(name + ":")]
            continue
        failures, rows = _candidate_errors(chosen, name, clock, snapshot_mode=snapshot_mode)
        errors.extend(failures)
        for row in rows.values():
            row["available_at"] = captured_at
            row["source_snapshot_id"] = raw_reference["record_id"]
            if row.get("raw_format") in ("decimal", "hong_kong"):
                row["format"] = row["raw_format"]
            if snapshot_mode:
                document = block.get("current_quote_document")
                observed = (document.get("first_seen_at") if isinstance(document, dict) else None) or captured_at
                row.update(captured_at=observed, source_kind="captured_current",
                           source_quote_time_status="known" if row.get("quote_at") else "unknown")
                row.setdefault("quote_at", None)
                if name == "亚值" and "line" in row:
                    row["handicap_value"] = row["line"]
        if snapshot_mode:
            current = rows.get("latest_as_of") or {}
            prior = deepcopy((baseline.get(name) or {}).get("first_seen") or {}) if baseline else {}
            first = prior or {**deepcopy(current), "source_kind": "source_first_seen"}
            if baseline and not prior:
                errors.append(name + ":first_seen_missing")
            for key in ("bookmaker", "market_id", "rules", "raw_format"):
                if first.get(key) != current.get(key):
                    errors.append(name + ":" + key + "_snapshot_mismatch")
            before = parse_time(first.get("captured_at"))
            if not before or not clock or before > clock:
                errors.append(name + ":first_seen_time_invalid")
            rows["initial"] = first
            rows["first_seen"] = deepcopy(first)
            rows["current"] = deepcopy(current)
        market_errors = [error for error in errors if error.startswith(name + ":")
                         or error.startswith(name + ".")]
        block["capture_chain_errors"] = market_errors
        if not market_errors:
            # A single source row is used for consumption and chronology.
            if block.get("company_mode") == "multi_company_consensus":
                block.setdefault("consensus_prices", {
                    phase: deepcopy(block.get(phase)) for phase in ("initial", "final")})
            block["execution_company"] = rows["initial"]["bookmaker"]
            block.update(rows)
            block["final"] = deepcopy(rows["latest_as_of"])
            if snapshot_mode:
                block["company_mode"] = "single_company"
                block["companies"] = [{"company": block["execution_company"],
                                      "initial": deepcopy(rows["initial"]),
                                      "final": deepcopy(rows["latest_as_of"])}]
            quote_times.append(parse_time(rows["latest_as_of"].get("quote_at")))
    errors = list(dict.fromkeys(errors))
    result = {"passed": not errors, "errors": errors,
              "raw_record_id": raw_reference["record_id"],
              "latest_quote_at": max(quote_times).isoformat()
              if len(quote_times) == 3 and all(quote_times) else None,
              "captured_at": captured_at}
    if snapshot_mode:
        result.update(mode=mode, baseline_label="首次预测盘",
                      comparison_status="compared" if baseline else "first_observation",
                      observation_at=captured_at)
    payload["market_chain_capture"] = result
    if snapshot_mode and not errors:
        # Structural capture qualification is separate from a preregistered
        # inference freshness policy; validate values before freezing a baseline.
        from domain.market_chain import assess_market_chain
        gate = assess_market_chain(payload, as_of=captured_at, policy={
            "qualified": True, "policy_version": "capture_structure_v1", "mode": mode,
            "max_capture_age_seconds": 86400, "max_market_skew_seconds": 86400})
        result["errors"] = list(dict.fromkeys(gate["errors"]))
        result["passed"] = not result["errors"]
    return result


def reconstruct_snapshot_capture(repository, raw, *, baseline_reference=None):
    """从不可变原始记录复读两次观察；不相信可改写的快照文件或对比结果。"""
    from storage.revisions import digest
    current = deepcopy(raw["payload"]["payload"])
    captured = raw["payload"]["first_seen_at"]
    baseline = None
    if baseline_reference:
        prior = repository.get_record(baseline_reference.get("record_id"))
        if (not prior or prior["kind"] != "raw_market_capture"
                or prior["entity"] != raw["entity"]
                or prior["payload_hash"] != baseline_reference.get("payload_hash")
                or not parse_time(prior["recorded_at"])
                or not parse_time(captured)
                or parse_time(prior["recorded_at"]) > parse_time(captured)
                or prior["payload"].get("capture_mode") != "first_seen_snapshot_v1"):
            raise ValueError("first_seen_raw_reference_invalid")
        baseline = reconstruct_snapshot_capture(repository, prior)
        if not baseline["market_chain_capture"]["passed"]:
            raise ValueError("first_seen_raw_unqualified")
    if (raw.get("kind") != "raw_market_capture"
            or raw["payload"].get("provider") != "okooo"
            or raw["payload"].get("capture_mode") != "first_seen_snapshot_v1"
            or raw["payload"].get("payload_hash") != digest(current)):
        raise ValueError("snapshot_raw_invalid")
    attach_captured_chain(current, raw_reference=raw, captured_at=captured,
                          mode="first_seen_snapshot_v1", baseline=baseline)
    current["market_chain_capture"]["baseline_reference"] = deepcopy(baseline_reference)
    return current


def first_seen_reference(repository, payload, *, before, exclude_record_id=None):
    """固定同场第一份合格原始观察；后续模型阻断或文件覆盖不改变基准。"""
    from domain.market_quality import assess_full_real_market
    clock = parse_time(before)
    for item in repository.history("raw_market_capture", str(payload.get("match_id"))):
        if (item["record_id"] == exclude_record_id
                or item["payload"].get("capture_mode") != "first_seen_snapshot_v1"
                or not clock or not parse_time(item["recorded_at"])
                or parse_time(item["recorded_at"]) > clock):
            continue
        prior = repository.get_record(item["record_id"])
        candidate = reconstruct_snapshot_capture(repository, prior)
        if (candidate["market_chain_capture"]["passed"]
                and candidate.get("identity_verified") is True
                and assess_full_real_market(candidate)["passed"]
                and all(candidate.get(key) == payload.get(key) for key in
                        ("league_code", "match_date", "home_team", "away_team"))):
            return {"record_id": item["record_id"], "payload_hash": item["payload_hash"]}
    return None
