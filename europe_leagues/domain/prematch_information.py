"""Online companion; rendering never performs collection or statistical inference."""
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import json
import time
from pathlib import Path
from uuid import uuid4
from urllib.parse import urljoin

from collectors.fotmob_prematch import Capture, AccessBlocked, match_context, team_schedule, load_observation
from domain.fotmob_history import fixtures, league_url
from domain.fotmob_runtime import resolve_batch
from domain.prediction_evidence import parse_time
from storage.revisions import RevisionRepository, digest
from storage.input_objects import load_input_object

RESULT_PARSER = "fotmob_match_result_period_v1"


def match_result(data, expected):
    """Bind a finished match page to inventory; FT alone is insufficient period evidence."""
    from domain.fotmob_history import identifier, number, utc
    general, header = data["general"], data["header"]
    status = header["status"]
    ids = [expected["teams"][s]["team_id"] for s in ("home", "away")]
    if (identifier(general["matchId"]) != expected["native_event_id"]
            or str(general["leagueId"]) != expected["native_competition"]
            or utc(general["matchTimeUTCDate"]) != expected["kickoff"]
            or utc(status["utcTime"]) != expected["kickoff"]
            or [identifier(general[s+"Team"]["id"]) for s in ("home", "away")] != ids
            or [identifier(t["id"]) for t in header["teams"]] != ids
            or general.get("finished") is not True or status.get("finished") is not True
            or status.get("cancelled") is not False or status.get("awarded") is not False
            or expected["status"] != "finished"):
        raise ValueError("result_match_identity_time_or_status_conflict")
    scores = [number(t["score"], True) for t in header["teams"]]
    if (scores != [expected["score"][s] for s in ("home", "away")]
            or status.get("scoreStr", "").replace(" ", "") != f"{scores[0]}-{scores[1]}"):
        raise ValueError("result_match_score_conflict")
    halves, reason = status.get("halfs") or {}, status.get("reason") or {}
    normal = (reason.get("short") == "FT" and reason.get("shortKey") == "fulltime_short"
              and isinstance(halves.get("secondHalfEnded"), str)
              and bool(halves["secondHalfEnded"])
              and halves["secondHalfEnded"] == halves.get("gameEnded")
              and all(k in halves and halves[k] == "" for k in (
                  "firstExtraHalfStarted", "secondExtraHalfStarted"))
              and "whoLostOnPenalties" in status and status["whoLostOnPenalties"] is None)
    return {**deepcopy(expected), "score_period": "normaltime" if normal else "provider_unspecified",
            "score_period_evidence": {"reason": deepcopy(reason), "halfs": deepcopy(halves),
                                      "whoLostOnPenalties": status.get("whoLostOnPenalties")},
            "result_parser": RESULT_PARSER}


def reuse_result_pages(base_dir, targets, *, as_of):
    """Reuse audited postmatch raw pages, preserving their real acquisition timestamps."""
    from domain.fotmob_history import page
    from domain.fotmob_runtime import reference
    repository = RevisionRepository(base_dir)
    if not targets:
        return []
    league, season = targets[0]["league"], str(targets[0]["season"]).split("-")[0]
    batches = repository.history("fotmob_history_batch", league+":"+season)
    if not batches:
        return list(targets)
    available = [b for b in batches if parse_time(b["recorded_at"]) < parse_time(as_of)]
    if not available:
        return list(targets)
    batch, schedule, _ = resolve_batch(repository, reference(available[-1]),
                                      league=league, season=season, as_of=as_of)
    facts = {f["native_event_id"]: f for f in schedule}
    pending = []
    root = Path(base_dir)/".okooo-scraper/runtime/prematch_information_results"/uuid4().hex
    for target in targets:
        try:
            event = target["id"].split(":")[-1]
            fact = facts.get(event)
            entry = batch["documents"].get(event)
            if (not fact or fact["status"] != "finished" or not entry
                    or parse_time(fact["kickoff"]) != parse_time(target["kickoff"])
                    or [fact["teams"][s]["team_id"] for s in ("home", "away")] !=
                        [target["home_id"], target["away_id"]]
                    or not parse_time(target["kickoff"]) <
                        parse_time(entry["source"]["captured_at"]) < parse_time(as_of)):
                pending.append(target)
                continue
            raw = load_input_object(repository, entry["body_object"]).encode("utf-8")
            parsed = match_result(page(raw), fact)
            if parsed["score_period"] != "normaltime":
                pending.append(target)
                continue
            from domain.freeze_scoring import resolve_result
            previous = repository.history("prematch_information_result", target["id"])
            if previous:
                try:
                    current = resolve_result(repository, target, as_of=as_of)
                    if (current and current[1].get("score_period") == "normaltime"
                            and (current[1]["score"] == parsed["score"]
                                 or parse_time(previous[-1]["payload"]["source"]["captured_at"])
                                    >= parse_time(entry["source"]["captured_at"]))):
                        continue
                except (ValueError, KeyError, TypeError, OSError, EOFError):
                    pass
            root.mkdir(parents=True, exist_ok=True)
            inventory = load_input_object(repository, batch["inventory_object"]).encode("utf-8")
            (root/"inventory.gz").write_bytes(gzip.compress(inventory, mtime=0))
            (root/(event+".gz")).write_bytes(gzip.compress(raw, mtime=0))
            repository.append("prematch_information_result", target["id"], {
                "fact": parsed, "source": {**entry["source"], "raw_file": event+".gz"},
                "inventory_source": {**batch["inventory_source"], "raw_file": "inventory.gz"},
                "inventory_fact": fact, "evidence_directory": str(root),
                "result_parser": RESULT_PARSER, "score_period": parsed["score_period"],
                "evidence_reused": True, "source_batch": reference(available[-1])})
        except (ValueError, KeyError, TypeError, OSError) as exc:
            pending.append(target)
            repository.append("prematch_information_result_failure", target["id"], {
                "error": str(exc), "stage": "reuse_result_pages", "observed_at": as_of})
    return pending


def collect(base_dir, direction):
    """Use the baseline's native IDs/time, fresh match page, audited unfiltered schedules."""
    target = direction["calculated"]["target"]
    root = Path(base_dir)/".okooo-scraper/runtime/prematch_information"/uuid4().hex
    capture = Capture(root)
    # Companion evidence may be partial; leave time for frozen verification and JSON.
    capture.deadline = time.monotonic() + 60
    result = {"target": deepcopy(target), "sources": capture.sources, "status": "partial",
              "errors": [], "evidence_directory": str(root),
              "model_consumed": False, "production_qualified": False}
    try:
        _, fixtures, _ = resolve_batch(RevisionRepository(base_dir), direction["inputs"]["source"],
            league=target["league"], season=str(target["season"]).split("-")[0],
            as_of=datetime.now(timezone.utc).isoformat())
        matches = [r for r in fixtures if r["native_event_id"] == target["id"].split(":")[-1]
                   and [r["teams"][s]["team_id"] for s in ("home", "away")] ==
                       [target["home_id"], target["away_id"]]
                   and parse_time(r["kickoff"]) == parse_time(target["kickoff"])]
        if len(matches) != 1:
            raise ValueError("native_context_target_identity_conflict")
        native = matches[0]
        data, source = capture.fetch(native["url"])
        result["match_context"] = match_context(data, native, source)
        schedules = []
        for team in data["header"]["teams"]:
            data_team, team_source = capture.fetch(urljoin("https://www.fotmob.com", team["pageUrl"]))
            schedules.append(team_schedule(data_team, str(team["id"]), native, team_source))
        result["schedules"] = schedules
        as_of = datetime.now(timezone.utc).isoformat()
        result["schedule_bundle"], result["cross_competition_load"] = load_observation(
            schedules, native, as_of=as_of)
        from collectors.fotmob_international import collect_players
        result["international_player_load"] = collect_players(
            capture, result["match_context"], target)
        # Changes require a real previous confirmed XI with the same native team ID.
        previous, previous_dates = {}, {}
        for row in RevisionRepository(base_dir).list_records("prematch_information_capture"):
            p = row["payload"]
            if p.get("target", {}).get("league") != target["league"] or p["target"]["date"] >= target["date"]:
                continue
            xi = p.get("match_context") or {}
            if (not xi.get("confirmed_xi_available") or not
                    parse_time(xi.get("captured_at")) <= parse_time(p.get("frozen_at"))
                    < parse_time(p["target"]["kickoff"])):
                continue
            for side in ("home", "away"):
                for team in (xi.get("teams") or {}).values():
                    if (team["team_id"] == target[side+"_id"]
                            and p["target"]["date"] > previous_dates.get(side, "")):
                        previous[side] = team["starter_ids"]
                        previous_dates[side] = p["target"]["date"]
        result["previous_confirmed_xi"] = previous
        from collectors.jingcai_sales import capture_sales
        result["jingcai_sales"] = capture_sales(base_dir,
            dict(direction["inputs"]["snapshot"], kickoff=target["kickoff"], league_code=target["league"]),
            capture)
        result["status"] = "captured"
    except (AccessBlocked, ValueError, KeyError, TypeError, OSError) as exc:
        result["errors"].append(str(exc))
        result["status"] = "access_blocked" if isinstance(exc, AccessBlocked) else "partial"
    finally:
        capture.session.close()
        result["frozen_at"] = datetime.now(timezone.utc).isoformat()
        (root/"observations.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    ref = RevisionRepository(base_dir).append("prematch_information_capture", target["id"], result)
    return {**result, "capture_reference": ref}


def capture_results(base_dir, inference_rows):
    """Append period evidence, including recovery of existing unspecified scores."""
    repository = RevisionRepository(base_dir)
    now = datetime.now(timezone.utc)
    groups = {}
    for row in inference_rows:
        target = row["payload"]["target"]
        # Allow match completion first; the real finished flag is still mandatory.
        previous = repository.history("prematch_information_result", target["id"])
        if (now-parse_time(target["kickoff"])).total_seconds() < 7200:
            continue
        if previous and (now-parse_time(previous[-1]["recorded_at"])).total_seconds() < (
                21600 if previous[-1]["payload"].get("score_period") == "normaltime" else 600):
            continue
        groups.setdefault((target["league"], str(target["season"]).split("-")[0]), []).append(target)
    for (league, season), targets in groups.items():
        try:
            targets = reuse_result_pages(base_dir, targets, as_of=now.isoformat())
        except (ValueError, KeyError, TypeError, OSError) as exc:
            repository.append("prematch_information_result_failure", league+":"+season,
                {"error": str(exc), "stage": "reuse_result_pages", "observed_at": now.isoformat()})
        if not targets:
            continue
        failures = [r for r in repository.history(
            "prematch_information_result_failure", league+":"+season)
            if r["payload"].get("stage") != "reuse_result_pages"]
        if failures:
            last = failures[-1]["payload"]
            observed_at = parse_time(last.get("observed_at"))
            if observed_at and (now-observed_at).total_seconds() < (
                    3600 if last.get("access_blocked") else 600):
                continue
        root = Path(base_dir)/".okooo-scraper/runtime/prematch_information_results"/uuid4().hex
        capture = Capture(root)
        capture.deadline = time.monotonic() + 180
        try:
            _, source = capture.fetch(league_url(league, season))
            raw = gzip.decompress((root/source["raw_file"]).read_bytes())
            observed = {f["native_event_id"]: f for f in fixtures(raw, league, season)}
            for target in targets:
                fact = observed.get(target["id"].split(":")[-1])
                if fact and fact["status"] == "finished" and (
                        parse_time(fact["kickoff"]) == parse_time(target["kickoff"]) and
                        [fact["teams"][s]["team_id"] for s in ("home", "away")] ==
                        [target["home_id"], target["away_id"]]):
                    try:
                        data, match_source = capture.fetch(fact["url"])
                        parsed = match_result(data, fact)
                        repository.append("prematch_information_result", target["id"],
                            {"fact": parsed, "source": match_source,
                             "inventory_source": source, "inventory_fact": fact,
                             "evidence_directory": str(root), "result_parser": RESULT_PARSER,
                             "score_period": parsed["score_period"]})
                    except AccessBlocked:
                        raise
                    except (ValueError, KeyError, TypeError, OSError) as exc:
                        repository.append("prematch_information_result_failure", target["id"],
                            {"error": str(exc), "sources": capture.sources,
                             "observed_at": datetime.now(timezone.utc).isoformat(),
                             "access_blocked": False})
        except (AccessBlocked, ValueError, KeyError, TypeError, OSError) as exc:
            repository.append("prematch_information_result_failure", league+":"+season,
                {"error": str(exc), "sources": capture.sources, "observed_at": now.isoformat(),
                 "access_blocked": isinstance(exc, AccessBlocked)})
            if isinstance(exc, AccessBlocked):
                break
        finally:
            capture.session.close()


def prepare(base_dir, result, *, pilot=False):
    """Called once by the online predictor, before public JSON. All arms are shadow only."""
    if not isinstance(result, dict):
        return result
    if "prematch_pilot_risk" in result:
        return result
    if not result.get("candidate_receipt") and not result.get("candidate_trial_refs"):
        return result
    from domain.league_trial_delivery import project, receipt
    from domain.selection_decision import candidate
    from domain.prematch_increment import freeze, baseline_key
    repository = RevisionRepository(base_dir)
    try:
        projection = project(base_dir, result)
        if projection is None:
            return result
        key = baseline_key(projection)
        if not pilot and repository.history("prematch_increment_inference", key):
            return result
        direction = receipt(repository, projection["candidate_trial_refs"]["direction"],
                            "league_market_inference_receipt")["payload"]
        if pilot:
            from domain.prematch_pilot import run_risk_pilot
            context, review = run_risk_pilot(base_dir, direction, projection)
            result["prematch_pilot_risk"] = review
            if review.get("error"):
                return result
            context["prematch_pilot_review"] = review
        else:
            context = collect(base_dir, direction)
        projection = candidate(base_dir, projection)
        ref = freeze(base_dir, projection, direction, context)
        result["new_information_shadow_reference"] = ref
    except (ValueError, KeyError, TypeError, OSError, ImportError) as exc:
        result["new_information_shadow_error"] = str(exc)
        repository.append("prematch_information_failure", str(result.get("match_id") or "unknown"),
                          {"error": str(exc), "observed_at": datetime.now(timezone.utc).isoformat(),
                           "production_qualified": False, "stage": "prepare"})
    return result
