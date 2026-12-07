"""Observe immutable current quotes; process features never authorize model changes."""
from copy import deepcopy
from datetime import datetime, timezone
import math
from pathlib import Path
import re
from statistics import mean, pstdev

from domain.market_quality import assess_full_real_market
from domain.market_water import normalize_water_pair
from domain.odds import parse_handicap_value
from domain.prediction_evidence import BEIJING, parse_time
from storage.revisions import RevisionRepository, digest

SCHEMA = "prematch_market_process_v1"
MARKETS = ("欧赔", "亚值", "大小球")
LEAGUES = {"英超": "premier_league", "西甲": "la_liga", "意甲": "serie_a",
           "德甲": "bundesliga", "法甲": "ligue_1"}


def quote_panel(snapshot):
    """Only current company quotes; source initial prices are never time points."""
    panels, errors = {}, []
    for market in MARKETS:
        block = snapshot.get(market) or {}
        panel = {}
        for company in block.get("companies") or []:
            name = company.get("company") or company.get("bookmaker")
            final = company.get("final") or {}
            if not name or re.search(r"平均|average|consensus", str(name), re.I):
                continue
            try:
                if market == "欧赔":
                    prices = [float(final[k]) for k in ("home", "draw", "away")]
                    if not all(math.isfinite(v) and 1 < v < 100 for v in prices):
                        raise ValueError()
                    inv = [1 / v for v in prices]
                    if not .90 <= sum(inv) <= 1.30:
                        raise ValueError()
                    value = {"probabilities": [v / sum(inv) for v in inv], "prices": prices}
                else:
                    keys = ("home_water", "away_water") if market == "亚值" else ("over", "under")
                    pair = normalize_water_pair(final, keys, company.get("format") or
                                                block.get("format") or block.get("water_format"))
                    line = (parse_handicap_value(next((final[k] for k in
                            ("handicap_value", "handicap", "handicap_text", "line")
                            if final.get(k) not in (None, "")), None))
                            if market == "亚值" else float(final["line"]))
                    if (not pair["available"] or line is None or not math.isfinite(line)
                            or abs(line) > 20 or abs(line * 4 - round(line * 4)) > 1e-8
                            or (market == "大小球" and line <= 0)):
                        raise ValueError()
                    value = {"line": line, "probabilities": [pair[k + "_prob"] for k in keys],
                             "format_source": pair["format_source"]}
                if name in panel and panel[name] != value:
                    errors.append(market + ":duplicate_company_conflict")
                panel[name] = value
            except (KeyError, TypeError, ValueError):
                continue
        panels[market] = panel
        if not panel:
            errors.append(market + ":no_valid_current_company")
    return panels, list(dict.fromkeys(errors))


def observation(record, target, *, as_of):
    """Verify actual capture/registration, explicit fixture fields and three markets."""
    body = record.get("payload") or {}
    source = body.get("payload") or {}
    clock, kickoff = parse_time(as_of), parse_time(target.get("kickoff"))
    header, seen, registered = map(parse_time, (
        source.get("captured_at"), body.get("first_seen_at"), record.get("recorded_at")))
    market_times = {}
    errors = []
    for market in MARKETS:
        document = (source.get(market) or {}).get("current_quote_document") or {}
        stated = document.get("first_seen_at")
        market_times[market] = parse_time(stated) if stated else header
        if stated and not market_times[market]:
            errors.append(market + ":market_capture_time_invalid")
    # Some producer headers mark the start of a multi-page capture. The current
    # quotes only become available when the latest market page has been captured.
    captured = max([t for t in [header, *market_times.values()] if t], default=None)
    if (record.get("kind") != "raw_market_capture" or body.get("provider") != "okooo"
            or body.get("payload_hash") != digest(source)
            or record.get("payload_hash") != digest(body)):
        errors.append("raw_record_integrity_conflict")
    if not all((clock, kickoff, captured, seen, registered)) or not (
            captured <= seen <= registered <= clock < kickoff):
        errors.append("capture_registration_or_cutoff_invalid")
    expected = target.get("market_snapshot") or {}
    if (not expected.get("match_id") or str(record.get("entity")) != str(expected["match_id"])
            or str(source.get("match_id")) != str(expected["match_id"])):
        errors.append("match_id_conflict")
    league = source.get("league_code") or LEAGUES.get(source.get("league"))
    if league != target.get("league"):
        errors.append("league_conflict")
    if (not expected.get("home_team") or not expected.get("away_team")
            or any(source.get(k) != expected.get(k) for k in ("home_team", "away_team"))):
        errors.append("team_order_or_name_conflict")
    if kickoff:
        beijing = kickoff.astimezone(BEIJING)
        if source.get("match_date") != beijing.date().isoformat():
            errors.append("match_date_conflict")
        # The capture must actually state a kickoff. Never infer it from file mtime.
        stated = source.get("kickoff_at") or source.get("kickoff")
        text = str(source.get("match_time") or (source.get("schedule") or {}).get("text") or "")
        times = re.findall(r"(?<!\d)(\d{2}:\d{2})(?!\d)", text)
        if stated:
            if parse_time(stated) != kickoff:
                errors.append("kickoff_conflict")
        elif times != [beijing.strftime("%H:%M")]:
            errors.append("kickoff_missing_or_conflicting")
    if source.get("identity_verified") is not True:
        errors.append("capture_identity_unverified")
    status = str(source.get("status") or "") + str((source.get("schedule") or {}).get("text") or "")
    if re.search(r"延期|推迟|取消|中断|已结束|finished|postponed|cancelled", status, re.I):
        errors.append("capture_status_conflict")
    gate = assess_full_real_market(source)
    errors.extend("missing_real_market:" + k for k in gate["missing_markets"])
    panels, panel_errors = quote_panel(source)
    errors.extend(panel_errors)
    return {"passed": not errors, "errors": list(dict.fromkeys(errors)),
            "captured_at": captured.isoformat() if captured else None,
            "source_header_captured_at": source.get("captured_at"),
            "market_captured_at": {k: t.isoformat() if t else None for k, t in market_times.items()},
            "registered_at": record.get("recorded_at"),
            "record_id": record.get("record_id"), "payload_hash": record.get("payload_hash"),
            "panels": panels}


def process_features(points):
    """Fixed company panel; two points permit velocity, three permit drawdown."""
    empty = {"velocity_pp_per_hour": None, "home_max_drawdown_pp": None,
             "away_max_drawdown_pp": None, "company_dispersion_mean_pp": None,
             "company_dispersion_min_pp": None, "cross_market_lead_seconds": None}
    if len(points) < 2:
        return {"available": False, "reason": "fewer_than_two_observations", "features": empty}
    points = sorted(points, key=lambda p: parse_time(p["captured_at"]))
    clocks = [parse_time(p["captured_at"]) for p in points]
    if any(a >= b for a, b in zip(clocks, clocks[1:])):
        return {"available": False, "reason": "duplicate_or_invalid_observation_time", "features": empty}
    panels = {market: sorted(set.intersection(*(set(p["panels"][market]) for p in points)))
              for market in MARKETS}
    if not all(panels.values()):
        return {"available": False, "reason": "no_common_company_panel", "features": empty,
                "common_companies": panels}
    euro = [[mean(p["panels"]["欧赔"][name]["probabilities"][i]
                  for name in panels["欧赔"]) for i in range(3)] for p in points]
    hours = (clocks[-1] - clocks[0]).total_seconds() / 3600
    values = deepcopy(empty)
    values["velocity_pp_per_hour"] = [100 * (b - a) / hours for a, b in zip(euro[0], euro[-1])]
    if len(points) >= 3:
        for name, i in (("home", 0), ("away", 2)):
            values[name + "_max_drawdown_pp"] = 100 * max(
                max(row[i] for row in euro[:j + 1]) - euro[j][i] for j in range(len(euro)))
    if len(panels["欧赔"]) >= 2:
        dispersion = [100 * pstdev(p["panels"]["欧赔"][name]["probabilities"][0]
                                   for name in panels["欧赔"]) for p in points]
        values.update(company_dispersion_mean_pp=mean(dispersion),
                      company_dispersion_min_pp=min(dispersion))
    return {"available": True, "reason": "observed_current_quote_process", "features": values,
            "observation_count": len(points), "span_seconds": hours * 3600,
            "common_companies": panels, "market_probability_path": euro,
            "cross_market_lead_reason": "market_specific_change_times_not_proven",
            "water_format_sources": sorted({v.get("format_source") for p in points
                 for m in ("亚值", "大小球") for v in p["panels"][m].values()}),
            "probability_method": "proportional_devig_same_company_panel",
            "drawdown_requires_three_observations": True}


def observe_process(repository, target, *, as_of):
    """Read all immutable revisions; reject unusable records with explicit reasons."""
    mid = str((target.get("market_snapshot") or {}).get("match_id") or "")
    admitted, rejected = [], []
    for revision in repository.history("raw_market_capture", mid):
        record = {**revision, "kind": "raw_market_capture", "entity": mid}
        checked = observation(record, target, as_of=as_of)
        (admitted if checked["passed"] else rejected).append(checked)
    unique, conflict = {}, False
    for point in admitted:
        time = parse_time(point["captured_at"]).isoformat()
        if time in unique and unique[time]["panels"] != point["panels"]:
            conflict = True
        unique.setdefault(time, point)
    points = sorted(unique.values(), key=lambda p: parse_time(p["captured_at"]))
    result = process_features(points)
    if conflict:
        result.update(available=False, reason="same_time_quote_conflict",
                      features={k: None for k in result["features"]})
    result.update(schema=SCHEMA, as_of=as_of, target_sha256=digest(target),
                  target_id=target.get("id"), match_id=mid, league=target.get("league"),
                  kickoff=target.get("kickoff"), points=points, rejected=rejected,
                  model_consumed=False, probability_adjustment_applied=False,
                  production_qualified=False)
    result["input_sha256"] = digest(result)
    return result


def freeze_process(base_dir, target):
    """New observation receipt at the real clock; never backdate inference or activation."""
    identity = target.get("market_snapshot") or {}
    if (target.get("league") not in LEAGUES.values() or not target.get("id")
            or not all(identity.get(k) for k in ("match_id", "home_team", "away_team"))
            or identity["home_team"] == identity["away_team"]):
        raise ValueError("process_freeze_target_invalid")
    clock = datetime.now(timezone.utc).isoformat()
    repository = RevisionRepository(base_dir)
    result = observe_process(repository, target, as_of=clock)
    kickoff = parse_time(target.get("kickoff"))
    if not kickoff or parse_time(clock) >= kickoff:
        raise ValueError("process_freeze_requires_pre_kickoff_clock")
    frozen = datetime.now(timezone.utc).isoformat()
    if parse_time(frozen) >= kickoff:
        raise ValueError("process_freeze_requires_pre_kickoff_clock")
    result.update(frozen_at=frozen, target=deepcopy(target),
                  logic_sha256=digest(Path(__file__).read_text()),
                  status="observation_ready" if result["available"] else "insufficient_process_evidence")
    result["input_sha256"] = digest({k: v for k, v in result.items() if k != "input_sha256"})
    return repository.append("market_process_observation", str(result["match_id"]), result)


def capture_observation(base_dir, snapshot, *, capture_reference):
    """Collector companion: automatic observation only, with explicit missing evidence."""
    league = snapshot.get("league_code") or LEAGUES.get(snapshot.get("league"))
    mid = str(snapshot.get("match_id") or "")
    kickoff = parse_time(snapshot.get("kickoff_at") or snapshot.get("kickoff"))
    if not kickoff:
        text = str(snapshot.get("match_time") or (snapshot.get("schedule") or {}).get("text") or "")
        times = re.findall(r"(?<!\d)(\d{2}:\d{2})(?!\d)", text)
        if len(times) == 1:
            kickoff = parse_time(str(snapshot.get("match_date") or "") + "T" + times[0])
    if (league not in LEAGUES.values() or not mid or not kickoff
            or snapshot.get("identity_verified") is not True
            or not snapshot.get("home_team") or not snapshot.get("away_team")):
        return {"status": "unavailable", "reason": "capture_target_identity_or_kickoff_missing",
                "capture_reference": deepcopy(capture_reference)}
    if datetime.now(timezone.utc) >= kickoff:
        return {"status": "unavailable", "reason": "capture_at_or_after_kickoff",
                "capture_reference": deepcopy(capture_reference)}
    target = {"id": "okooo:" + mid, "league": league,
              "date": kickoff.astimezone(BEIJING).date().isoformat(),
              "kickoff": kickoff.isoformat(), "market_snapshot": {
                  k: snapshot.get(k) for k in ("match_id", "home_team", "away_team")}}
    return {"status": "frozen_observation", "reference": freeze_process(base_dir, target),
            "capture_reference": deepcopy(capture_reference), "model_consumed": False}
