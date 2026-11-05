#!/usr/bin/env python3
"""冻结五联赛历史队列；历史采用 Understat 单源原文，绝不倒签或激活模型。"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import hashlib
import re
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domain.native_qualification import record_native_identity, record_native_leaf, verify_native_leaf
from domain.native_source_facts import parse_native_document, record_native_source_facts
from domain.prediction_evidence import parse_time
from domain.source_capture import capture_json_response, load_source_response, decode_source_document
from runtime.browser import resolve_chrome_path, is_standalone_browser
from storage.revisions import RevisionRepository
from storage.input_objects import store_input_object

LEAGUES = {"EPL": ("premier_league", "17"), "La_liga": ("la_liga", "8"),
           "Serie_A": ("serie_a", "23"), "Bundesliga": ("bundesliga", "35"),
           "Ligue_1": ("ligue_1", "34")}


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def capture(page, repository, url, entity, provider="sofascore", format="sofascore_official_json"):
    response = page.goto(url, wait_until="commit", timeout=20000)
    if response is None:
        raise ValueError("network_response_missing")

    class Response:
        content = response.body()
        status_code = response.status
        url = response.url

        def raise_for_status(self):
            if self.status_code != 200:
                raise ValueError("http_" + str(self.status_code))

    return capture_json_response(Response(), base_dir=repository.path.parents[2], provider=provider,
        source_url=url, entity=entity, document_format=format)


def build_targets(out, repository):
    path = out / "history_targets.json"
    if path.exists():
        return json.loads(path.read_text())
    refresh = json.loads((out / "understat_refresh.json").read_text())
    targets = []
    for report in refresh["reports"]:
        ref = report["source_response"]
        raw, metadata = load_source_response(repository, ref)
        facts, errors = parse_native_document(decode_source_document(raw, metadata), metadata)
        if errors:
            raise ValueError("understat_window_invalid")
        league, tournament = LEAGUES[report["league"]]
        for fact in facts:
            if fact["status"] == "finished":
                targets.append({"league": league, "tournament": tournament,
                                "understat_source": ref, **fact})
    if len(targets) != 404 or len({(t["league"], t["native_event_id"]) for t in targets}) != 404:
        raise ValueError("frozen_history_queue_changed")
    write(path, targets)
    return targets


def discover(page, repository, out, targets, limit):
    progress_path = out / "sofa_discovery.json"
    progress = json.loads(progress_path.read_text()) if progress_path.exists() else {}
    requests = sorted({(t["tournament"], day) for t in targets
        for day in (parse_time(t["kickoff"]).date().isoformat(),
                    (parse_time(t["kickoff"]) - timedelta(days=1)).date().isoformat())})
    done = 0
    for tournament, day in requests:
        key = tournament + ":" + day
        if key in progress and "source_response" in progress[key]:
            continue
        if key in progress and progress[key].get("source_reference"):
            raise ValueError("source_access_failure_requires_review")
        url = f"https://www.sofascore.com/api/v1/unique-tournament/{tournament}/scheduled-events/{day}"
        try:
            document, reference = capture(page, repository, url, "tournament:" + tournament + ":date:" + day)
            progress[key] = {"source_response": reference, "events": document["events"]}
        except Exception as exc:
            progress[key] = {"error": str(exc), "source_reference": getattr(exc, "source_reference", None)}
            write(progress_path, progress)
            raise
        write(progress_path, progress)
        done += 1
        print(json.dumps({"phase": "discovery", "key": key, "events": len(document["events"])},
                         ensure_ascii=False), flush=True)
        if done >= limit:
            break


def complete_events(page, repository, out, targets, limit):
    from scripts.capture_understat_history import capture_history_case
    path = out / "single_source_history_completion.json"
    progress = json.loads(path.read_text()) if path.exists() else {}
    done = 0
    for target in targets:
        key = target["league"] + ":" + target["native_event_id"]
        if key in progress:
            continue
        row = {"target": target,
               "status": "BLOCKED", "historical_availability_granted": False}
        try:
            row.update(capture_history_case(repository.path.parents[2],
                understat_reference=target["understat_source"],
                understat_event_id=target["native_event_id"]))
            row["status"] = "IDENTITY_AND_LEAVES_QUALIFIED"
        except Exception as exc:
            row["error"] = type(exc).__name__ + ":" + str(exc)
            row["failed_source_reference"] = getattr(exc, "source_reference", None)
            progress[key] = row
            write(path, progress)
            if row["failed_source_reference"]:
                raise
        progress[key] = row
        write(path, progress)
        print(json.dumps({"phase": "history", "key": key, "status": row["status"],
                          "error": row.get("error")}, ensure_ascii=False), flush=True)
        done += 1
        if done >= limit:
            break


def auxiliary_observation(raw, entity):
    """原生 DOM 观察，不授予身份、首发确认或特征资格。"""
    from domain.okooo_native import _DOM, _one, _team
    root = _DOM(raw.decode("utf-8")).root
    teams = _one(root.nodes(cls="match-nav-content")).nodes(tag="a")
    if len(teams) != 2:
        raise ValueError("native_auxiliary_teams_ambiguous")
    result = {"teams": dict(zip(("home", "away"), map(_team, teams))),
              "confirmed": False, "model_qualified": False,
              "missing": ["precise_kickoff_missing", "native_confirmation_missing",
                          "cross_provider_player_identity_missing"]}
    starters = root.nodes(cls="shoufa")
    result["starter_block_present"] = len(starters) == 1
    result["confirmation_state"] = "not_inferred_from_presence"
    result["starters"] = {"home": [], "away": []}
    if len(starters) == 1:
        for item in starters[0].nodes(cls="item", direct=True):
            if "itemtitle" in item.attrs.get("class", "").split():
                continue
            for side, cls in (("home", "list-l"), ("away", "list-r")):
                panel = _one(item.nodes(cls=cls))
                anchors = panel.nodes(tag="a", cls="jsPlayerJump")
                if len(anchors) != 1:
                    result["missing"].append(side + "_starter_player_id_missing")
                    continue
                anchor = anchors[0]
                match = re.fullmatch(r"/player/f([1-9]\d*)/", anchor.attrs.get("href", ""))
                if match is None:
                    raise ValueError("native_auxiliary_player_id_invalid")
                position = re.search(r"门将|后卫|中场|前锋", panel.text())
                result["starters"][side].append({"player_id": match[1],
                    "name": anchor.text(), "number": _one(panel.nodes(cls="num")).text(),
                    "position": position[0] if position else None,
                    "native_row": panel.text()})
    result["native_sections"] = {cls: [n.text() for n in root.nodes(cls=cls)]
                                for cls in ("shoufa", "jishu", "shangting")}
    result["raw_text"] = root.text()
    return result


def freeze_auxiliary(page, repository, out, key, url):
    """保存积分/首发主文档原字节；正文观察与模型资格分开。"""
    response = page.goto(url, wait_until="commit", timeout=20000)
    if response is None:
        raise ValueError("native_auxiliary_response_missing")
    raw = response.body()
    now = datetime.now(timezone.utc).isoformat()
    with repository.transaction() as connection:
        content = store_input_object(repository, raw.decode("utf-8"), connection=connection)
        ref = repository.append_in_transaction(connection, "native_auxiliary_capture",
            "okooo:" + key, {"source_url": url, "response_url": response.url,
            "http_status": response.status, "body_object": content,
            "raw_sha256": hashlib.sha256(raw).hexdigest(), "first_seen_at": now,
            "origin": "network", "model_qualified": False})
    (out / ("okooo_" + key + ".raw")).write_bytes(raw)
    if response.status != 200 or response.url != url:
        exc = ValueError("native_auxiliary_http_or_redirect_blocked")
        exc.source_reference = ref
        raise exc
    return raw, ref


def auxiliary_pages(page, repository, out, targets, limit):
    """独立采集已证实的积分/首发页面，不依赖赛程解析先成功。"""
    path = out / "auxiliary_pages.json"
    progress = json.loads(path.read_text()) if path.exists() else {}
    urls = [(prefix + "_" + code, "https://m.okooo.com/saishi/" + tournament + tail)
            for code, (_, tournament) in LEAGUES.items()
            for prefix, tail in (("schedule", "/"), ("standings", "/zuixin/"))]
    urls += [("prematch_form_1328563", "https://m.okooo.com/match/form.php?MatchID=1328563")]
    from domain.okooo_native import _DOM
    for key, url in urls:
        if key in progress:
            if "error" in progress[key]:
                raise ValueError("auxiliary_access_failure_requires_review")
            continue
        try:
            raw, ref = freeze_auxiliary(page, repository, out, key, url)
            root = _DOM(raw.decode("utf-8")).root
            tables = root.nodes(tag="table")
            item = {"source_response": ref, "model_qualified": False, "source_url": url,
                "round_links": sorted({n.attrs.get("href", "").strip() for n in root.nodes(cls="lunci")}),
                "tables": [{"text": t.text(), "rows": [
                    [c.text() for c in row.nodes() if c.tag in {"td", "th"}]
                    for row in t.nodes(tag="tr")]} for t in tables]}
            if key.startswith("prematch"):
                item["observation"] = auxiliary_observation(raw, "1328563")
            progress[key] = item
            write(path, progress)
            print(json.dumps({"phase": "auxiliary", "key": key, "tables": len(tables),
                              "http_status": 200}), flush=True)
        except Exception as exc:
            progress[key] = {"error": str(exc), "source_reference": getattr(exc, "source_reference", None)}
            write(path, progress)
            raise


def export_observations(out, repository, targets):
    """独立复读被冻结原文；研究分母与球员累积统计不自动升级为生产特征。"""
    from decimal import Decimal
    refresh = json.loads((out / "understat_refresh.json").read_text())
    populations, players, windows, future_queue = [], [], [], []
    for report in refresh["reports"]:
        ref = report["source_response"]
        raw, metadata = load_source_response(repository, ref)
        document = decode_source_document(raw, metadata)
        league = LEAGUES[report["league"]][0]
        rows = [t for t in targets if t["league"] == league]
        facts, errors = parse_native_document(document, metadata)
        if errors:
            raise ValueError("frozen_native_population_invalid")
        for fact in facts:
            if fact["status"] == "scheduled" and parse_time(fact["kickoff"]) > parse_time(metadata["first_seen_at"]):
                future_queue.append({"league": league, "understat_event_id": fact["native_event_id"],
                    "kickoff": fact["kickoff"], "teams": fact["teams"], "source_response": ref,
                    "first_seen_at": metadata["first_seen_at"], "production_qualified": False,
                    "capture_checkpoints": ["latest_market", "T-60m_confirmed_lineup", "postmatch_90minute_result"],
                    "identity_crosscheck_required": True})
        if not rows:
            raise ValueError("empty_league_population")
        xg_sum = sum((Decimal(str(t["xg"][s])) for t in rows for s in ("home", "away")), Decimal(0))
        capture_day = parse_time(metadata["first_seen_at"]).astimezone(ZoneInfo("Asia/Shanghai")).date()
        earlier = [t for t in rows if parse_time(t["kickoff"]).astimezone(
            ZoneInfo("Asia/Shanghai")).date() < capture_day]
        earlier_sum = sum((Decimal(str(t["xg"][s])) for t in earlier
                           for s in ("home", "away")), Decimal(0))
        populations.append({"league": league, "source_response": ref,
            "raw_sha256": hashlib.sha256(raw).hexdigest(), "first_seen_at": metadata["first_seen_at"],
            "scope": "complete_captured_understat_2026_27_finished_window",
            "finished_matches": len(rows), "team_appearances": 2 * len(rows),
            "event_ids": [t["native_event_id"] for t in rows],
            "xg_sum": str(xg_sum), "xg_per_team_match": str(xg_sum / (2 * len(rows))),
            "same_day_exclusive_cutoff_beijing": capture_day.isoformat(),
            "eligible_finished_before_capture_day": len(earlier),
            "excluded_same_day_or_later": len(rows) - len(earlier),
            "eligible_xg_sum": str(earlier_sum),
            "eligible_xg_per_team_match": str(earlier_sum / (2 * len(earlier))) if earlier else None,
            "model_qualified": False,
            "missing": ["independent_identity_for_each_match", "historical_online_availability"]})
        by_name = {}
        for team_id, team in document["teams"].items():
            if str(team["id"]) != str(team_id):
                raise ValueError("native_team_id_conflict")
            by_name.setdefault(team["title"], []).append(str(team_id))
            history = sorted((t for t in rows if any(
                t["teams"][s]["team_id"] == str(team_id) for s in ("home", "away"))),
                key=lambda t: (t["kickoff"], t["native_event_id"]))
            windows.append({"league": league, "understat_team_id": str(team_id),
                "source_name": team["title"], "finished_matches": len(history),
                "event_ids": [t["native_event_id"] for t in history],
                "first_kickoff": history[0]["kickoff"] if history else None,
                "last_kickoff": history[-1]["kickoff"] if history else None,
                "source_response": ref, "model_qualified": False})
        seen = set()
        for index, player in enumerate(document["players"]):
            key = str(player["id"])
            if key in seen:
                raise ValueError("duplicate_native_player")
            seen.add(key)
            # 转会累计行可能有逗号分隔球队；保留原字段，不能擅自拆分分钟归属。
            team_ids = by_name.get(player["team_title"], [])
            players.append({"league": league, "understat_player_id": key,
                "native_fields": player, "understat_team_ids": team_ids,
                "team_binding_status": "exact_native_title" if len(team_ids) == 1 else "needs_review",
                "source_response": ref, "json_pointer": "/players/" + str(index),
                "raw_sha256": hashlib.sha256(raw).hexdigest(),
                "first_seen_at": metadata["first_seen_at"], "model_qualified": False,
                "scope": "season_cumulative_not_match_lineup",
                "missing": ["match_level_minutes", "cross_provider_player_identity",
                            "confirmed_target_starters", "historical_online_availability"]})
    write(out / "league_denominators.json", populations)
    write(out / "player_observations.json", players)
    write(out / "team_history_windows.json", windows)
    write(out / "history_gap_matrix.json", [{"league": t["league"],
        "understat_event_id": t["native_event_id"], "kickoff": t["kickoff"], "teams": t["teams"],
        "source_response": t["understat_source"], "observed_result_and_xg": True,
        "production_qualified": False, "missing": [
            "independent_precise_kickoff_and_90minute_result", "dual_source_identity",
            "historical_online_feature_availability", "match_lineup_player_binding"]}
        for t in targets])
    write(out / "future_capture_queue.json", sorted(future_queue, key=lambda x: (x["kickoff"], x["league"])))
    write(out / "model_input_requirements.json", {
        "scope": "data_preparation_not_registered_evaluation_protocol",
        "per_league_independent": True,
        "method": "expanding_walk_forward_same_day_exclusive",
        "stages": {
            "training": ["qualified_native_feature_closure", "label_availability_cutoff",
                         "immutable_daily_input_queue", "trained_model_parameters_and_original_output"],
            "fusion_oof": ["out_of_fold_predictions", "no_same_day_training",
                           "frozen_fusion_inputs_and_fitted_weights"],
            "calibration": ["strictly_later_untouched_window", "fitted_probability_mapping",
                            "nll_brier_fit_objectives", "ligue_1_shrunk_residual_not_small_isotonic"],
            "evaluation": ["preregistered_future_fixture_queue_and_thresholds", "one_fixed_trial",
                           "frozen_market_baseline_and_candidate_pairs", "complete_queue_coverage",
                           "recomputed_top1_nll_brier", "risk_and_ou_and_score_validation"]},
        "not_ready": ["full_independent_historical_identity", "match_level_lineup_feature_proofs",
                      "historically_online_input_availability", "four_stage_recomputed_training_lineage"],
        "production_qualification_granted": False, "old_timestamps_backfilled": False})
    auxiliary_path = out / "auxiliary_pages.json"
    if auxiliary_path.exists():
        auxiliary = json.loads(auxiliary_path.read_text())
        crosschecks = []
        for code, (league, _) in LEAGUES.items():
            item = auxiliary.get("standings_" + code, {})
            if "source_response" not in item:
                continue
            raw, metadata = load_auxiliary_raw(repository, item["source_response"])
            from domain.okooo_native import _DOM, _team
            tables = _DOM(raw.decode("utf-8")).root.nodes(tag="table")
            if len(tables) != 1:
                raise ValueError("native_standings_table_ambiguous")
            team_rows = []
            for row in tables[0].nodes(tag="tr")[1:]:
                cells = [c.text() for c in row.nodes() if c.tag in {"td", "th"}]
                anchors = [a for a in row.nodes(tag="a")
                           if re.fullmatch(r"/team/f[1-9]\d*/", a.attrs.get("href", "").strip())]
                if len(cells) != 9 or len(anchors) != 1:
                    raise ValueError("native_standings_row_binding_invalid")
                fields = dict(zip(("rank", "source_name", "played", "wins", "draws",
                                   "losses", "goals_for", "goals_against", "points"), cells))
                fields.update(_team(anchors[0]))
                for key in ("rank", "played", "wins", "draws", "losses",
                            "goals_for", "goals_against", "points"):
                    fields[key] = int(fields[key])
                team_rows.append(fields)
            appearances = sum(r["played"] for r in team_rows)
            population = next(p for p in populations if p["league"] == league)
            crosschecks.append({"league": league, "source_response": item["source_response"],
                "raw_sha256": hashlib.sha256(raw).hexdigest(), "first_seen_at": metadata["first_seen_at"],
                "team_rows": team_rows, "team_appearances": appearances,
                "finished_matches": appearances // 2,
                "population_count_agrees": appearances == population["team_appearances"],
                "scope": "current_standings_count_only_not_per_event_identity",
                "model_qualified": False})
        write(out / "standings_crosscheck.json", crosschecks)
    summary = {"finished_matches": len(targets), "teams": len(windows),
        "player_rows": len(players), "future_capture_candidates": len(future_queue),
        "player_team_binding_needs_review":
            sum(p["team_binding_status"] != "exact_native_title" for p in players),
        "leagues": populations, "production_qualification_granted": False}
    write(out / "observation_export.json", summary)
    print(json.dumps({k: v for k, v in summary.items() if k != "leagues"}), flush=True)


def load_auxiliary_raw(repository, ref):
    from storage.input_objects import load_input_object
    record = repository.get_record(ref["record_id"])
    if (record["kind"] != "native_auxiliary_capture"
            or record["payload_hash"] != ref["payload_hash"]):
        raise ValueError("auxiliary_reference_conflict")
    metadata = record["payload"]
    raw = load_input_object(repository, metadata["body_object"]).encode("utf-8")
    if hashlib.sha256(raw).hexdigest() != metadata["raw_sha256"] or metadata["http_status"] != 200:
        raise ValueError("auxiliary_original_unverified")
    return raw, metadata


def okooo(page, repository, out, targets, limit):
    from domain.okooo_native import FORMAT
    path = out / "okooo_completion.json"
    progress = json.loads(path.read_text()) if path.exists() else {"schedules": {}, "auxiliary": {}}
    for code, (league, tournament) in LEAGUES.items():
        failed = None
        if code in progress["schedules"]:
            if "error" in progress["schedules"][code]:
                failed = progress["schedules"][code]
                # A verified 200 DOM-layout defect is recoverable after repair;
                # any access failure remains stopped. Preserve the original.
                transient = ("Timeout" in failed["error"] and not failed.get("source_reference")
                             and failed.get("retry_count", 0) < 1)
                if failed["error"] not in {"okooo_native_round_binding_invalid",
                                           "okooo_native_dom_ambiguous"} and not transient:
                    raise ValueError("okooo_schedule_failure_requires_review")
                if not transient:
                    _, original = load_source_response(repository, failed["source_reference"])
                    if original["http_status"] != 200:
                        raise ValueError("okooo_access_failure_requires_review")
                progress.setdefault("repaired_parse_failures", []).append(failed)
            else:
                continue
        try:
            document, ref = capture(page, repository,
                "https://m.okooo.com/saishi/" + tournament + "/", "schedule:" + tournament,
                provider="okooo", format=FORMAT)
            progress["schedules"][code] = {"source_response": ref, "document": document,
                "native_batch": record_native_source_facts(ROOT, ref)}
            write(path, progress)
        except Exception as exc:
            progress["schedules"][code] = {"error": str(exc),
                "source_reference": getattr(exc, "source_reference", None),
                "retry_count": (failed.get("retry_count", 0) + 1 if failed else 0)}
            write(path, progress)
            raise
    progress.setdefault("standings", {})
    for code, (_, tournament) in LEAGUES.items():
        if code in progress["standings"]:
            if "error" in progress["standings"][code]:
                raise ValueError("okooo_standings_failure_requires_review")
            continue
        try:
            raw, ref = freeze_auxiliary(page, repository, out, "standings_" + code,
                "https://m.okooo.com/saishi/" + tournament + "/zuixin/")
            from domain.okooo_native import _DOM
            root = _DOM(raw.decode("utf-8")).root
            tables = root.nodes(tag="table")
            progress["standings"][code] = {"source_response": ref, "model_qualified": False,
                "tables": [{"text": t.text(), "rows": [
                    [c.text() for c in row.nodes() if c.tag in {"td", "th"}]
                    for row in t.nodes(tag="tr")]} for t in tables]}
        except Exception as exc:
            progress["standings"][code] = {"error": str(exc),
                "source_reference": getattr(exc, "source_reference", None)}
            write(path, progress)
            raise
        write(path, progress)
    progress.setdefault("target_lineup", {})
    if "1328563" not in progress["target_lineup"]:
        raw, ref = freeze_auxiliary(page, repository, out, "prematch_form_1328563",
                                   "https://m.okooo.com/match/form.php?MatchID=1328563")
        observed = auxiliary_observation(raw, "1328563")
        progress["target_lineup"]["1328563"] = {"source_response": ref, "observation": observed,
            "kickoff_beijing": "2026-10-31T02:00:00+08:00",
            "expected_release_beijing": "2026-10-31T01:00:00+08:00", "model_qualified": False}
        write(path, progress)
    done = 0
    progress.setdefault("months", {})
    for code, (league, tournament) in LEAGUES.items():
        months = sorted({parse_time(t["kickoff"]).astimezone(
            ZoneInfo("Asia/Shanghai")).strftime("%Y-%m")
            for t in targets if t["league"] == league})
        for month in months:
            key = code + ":" + month
            if key in progress["months"]:
                if "error" in progress["months"][key]:
                    raise ValueError("okooo_month_failure_requires_review")
                continue
            url = "https://m.okooo.com/saishi/" + tournament + "-" + month + "/"
            try:
                document, ref = capture(page, repository, url, "schedule:" + tournament,
                                        provider="okooo", format=FORMAT)
                progress["months"][key] = {"source_response": ref, "document": document,
                    "native_batch": record_native_source_facts(ROOT, ref)}
                write(path, progress)
            except Exception as exc:
                progress["months"][key] = {"error": str(exc),
                    "source_reference": getattr(exc, "source_reference", None)}
                write(path, progress)
                raise
    # Capture every official finished fixture, retaining provider IDs and dates.
    unique = {}
    for key, item in progress["months"].items():
        for row in item["document"]["fixtures"]:
            if row["status"] == "finished":
                unique[row["id"]] = (key.split(":")[0], row)
    queue = list(unique.values())
    for code, fixture in queue:
        match_id = fixture["id"]
        if match_id in progress["auxiliary"]:
            continue
        url = "https://m.okooo.com/match/form.php?MatchID=" + match_id
        row = {"fixture": fixture, "league_code": code, "source_url": url,
               "status": "BLOCKED", "historical_availability_granted": False}
        try:
            response = page.goto(url, wait_until="commit", timeout=20000)
            if response is None:
                raise ValueError("native_auxiliary_response_missing")
            raw = response.body()
            now = datetime.now(timezone.utc).isoformat()
            with repository.transaction() as connection:
                content = store_input_object(repository, raw.decode("utf-8"), connection=connection)
                ref = repository.append_in_transaction(connection, "native_auxiliary_capture",
                    "okooo:form:" + match_id, {"source_url": url, "response_url": response.url,
                    "http_status": response.status, "body_object": content,
                    "raw_sha256": hashlib.sha256(raw).hexdigest(), "first_seen_at": now,
                    "origin": "network", "model_qualified": False, "confirmed": False})
            row["raw_reference"] = ref
            (out / ("okooo_form_" + match_id + ".raw")).write_bytes(raw)
            if response.status != 200 or response.url != url:
                raise ValueError("native_auxiliary_http_or_redirect_blocked")
            observed = auxiliary_observation(raw, match_id)
            if observed["teams"] != fixture["teams"]:
                raise ValueError("native_auxiliary_schedule_team_conflict")
            row.update(observation=observed, status="RAW_OBSERVED")
        except Exception as exc:
            row["error"] = type(exc).__name__ + ":" + str(exc)
            progress["auxiliary"][match_id] = row
            write(path, progress)
            raise
        progress["auxiliary"][match_id] = row
        write(path, progress)
        print(json.dumps({"phase": "okooo", "id": match_id, "status": row["status"],
            "starter_rows": {side: len(rows) for side, rows in observed["starters"].items()}},
            ensure_ascii=False), flush=True)
        done += 1
        if done >= limit:
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--phase", choices=("discover", "history", "okooo", "auxiliary", "export"), required=True)
    parser.add_argument("--limit", type=int, default=25)
    args = parser.parse_args()
    if not args.output.is_dir() or args.limit < 1:
        parser.error("existing output directory and positive limit required")
    repository = RevisionRepository(ROOT)
    targets = build_targets(args.output, repository)
    if args.phase == "export":
        export_observations(args.output, repository, targets)
        return
    if args.phase == "history":
        complete_events(None, repository, args.output, targets, args.limit)
        return
    chrome = resolve_chrome_path()
    if not is_standalone_browser(chrome):
        raise ValueError("project_standalone_chrome_required")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome, headless=False)
        try:
            if args.phase in {"okooo", "auxiliary"}:
                from okooo_mobile_access import random_mobile_profile, mobile_context_options, mobile_headers
                profile = random_mobile_profile()
                context = browser.new_context(**mobile_context_options(profile))
                context.set_extra_http_headers(mobile_headers(profile=profile))
                page = context.new_page()
                access_path = args.output / "browser_access_attempts.json"
                accesses = json.loads(access_path.read_text()) if access_path.exists() else []
                for attempt in range(2):
                    try:
                        landing = page.goto("https://m.okooo.com/", wait_until="commit", timeout=20000)
                        if landing is None or landing.status != 200:
                            raise ValueError("okooo_landing_access_blocked")
                        accesses.append({"phase": args.phase, "profile_id": profile.profile_id,
                            "attempt": attempt + 1, "http_status": landing.status,
                            "recorded_at": datetime.now(timezone.utc).isoformat()})
                        write(access_path, accesses)
                        break
                    except Exception as exc:
                        accesses.append({"phase": args.phase, "profile_id": profile.profile_id,
                            "attempt": attempt + 1, "error": str(exc),
                            "recorded_at": datetime.now(timezone.utc).isoformat()})
                        write(access_path, accesses)
                        if attempt or not any(token in str(exc) for token in
                                              ("net::ERR_CONNECTION_RESET", "Timeout")):
                            raise
            else:
                page = browser.new_page()
            operation = {"discover": discover,
                         "okooo": okooo, "auxiliary": auxiliary_pages}[args.phase]
            operation(page, repository, args.output, targets, args.limit)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
