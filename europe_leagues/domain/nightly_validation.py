"""Candidate night-by-night outcomes; saved choices only, never model training."""
from collections import Counter
from datetime import datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
import re

from domain.decision_record import canonical_bytes
from domain.freeze_scoring import resolve_result, result_qualification
from domain.league_trial_delivery import receipt
from domain.market_quality import assess_full_real_market
from domain.prediction_evidence import BEIJING, parse_time
from storage.revisions import RevisionRepository, digest

PROTOCOL = "candidate_fixture_prematch_v2"
KIND = "candidate_night_preregistration"
OUTPUT = Path(".okooo-scraper/runtime/nightly_rolling")
FIVE = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")


def window(night):
    # The reporting day groups daytime/early fixtures with the following overnight.
    # Actual prediction triggers always use each fixture's kickoff.
    start = datetime.fromisoformat(night).replace(hour=6, tzinfo=BEIJING)
    return start, start + timedelta(days=1)


def register(base_dir, night, matches, *, now=None, correction_reason=None, trial_versions=None):
    """Keep the first schedule denominator; later changes require an audited correction."""
    repository = RevisionRepository(base_dir)
    old = repository.history(KIND, night)
    if old and not correction_reason:
        return old[-1]
    start, end = window(night)
    clock = now or datetime.now(BEIJING)
    selected = []
    for match in sorted(matches, key=lambda m: m["kickoff"]):
        if match["league"] not in FIVE:
            continue
        plain = json.loads(canonical_bytes(match))
        if start <= match["kickoff"] < end:
            plain.update(
                planned_prematch_start=(match["kickoff"]-timedelta(minutes=60)).isoformat(),
                planned_prematch_end=(match["kickoff"]-timedelta(minutes=50)).isoformat())
            selected.append(plain)
    if selected and clock >= min(parse_time(m["kickoff"]) for m in selected):
        raise ValueError("fixture_preregistration_must_precede_first_kickoff")
    if len({m["match_id"] for m in selected}) != len(selected):
        raise ValueError("duplicate_night_schedule_member")
    body = {
        "protocol": PROTOCOL, "night": night, "registered_at": clock.isoformat(),
        "window": {"start": start.isoformat(), "end_exclusive": end.isoformat()},
        "selection": "last_valid_prematch_prediction_per_match_no_nightly_fallback",
        "schedule_status": "local_sot_preregistered_native_binding_pending_prediction",
        "matches": selected, "outside_window_early": [],
        "prediction_trigger": "each_fixture_kickoff_minus_60_to_50_minutes_with_prekickoff_recovery",
        "production_qualified": False, "accuracy_improvement_claimed": False,
    }
    if trial_versions is not None:
        body["trial_versions"] = trial_versions
    if old:
        if "trial_versions" in old[-1]["payload"]:
            body["trial_versions"] = old[-1]["payload"]["trial_versions"]
        body["supersedes"] = {k: old[-1][k] for k in ("record_id", "payload_hash")}
        body["correction_reason"] = correction_reason
        if digest({k: old[-1]["payload"].get(k) for k in ("protocol", "matches", "selection")}) == digest(
                {k: body[k] for k in ("protocol", "matches", "selection")}):
            return old[-1]
    ref = repository.append(KIND, night, body, idempotency_key=digest(body))
    return repository.get_record(ref["record_id"])


def current_versions(base_dir):
    """Pin references and executable shadow policy; never activate or retrain routes."""
    from domain.prematch_increment import policy_version, POLICY, MODULES
    repository = RevisionRepository(base_dir)
    leagues = {}
    for league in FIVE:
        rows = repository.history("league_trial_delivery_route", league)
        if rows:
            row = rows[-1]
            leagues[league] = {
                "authorization": {k: row[k] for k in ("record_id", "payload_hash")},
                "joint_policy_schema": (row["payload"].get("joint_projection_policy") or {}).get(
                    "schema", "legacy_absent"),
                "effective_at": row["payload"].get("effective_at")}
    return {"leagues": leagues, "shadow_policy_version": policy_version(),
            "shadow_policy": POLICY, "arms": list(MODULES),
            "comparison": "same_fixture_same_frozen_baseline_one_increment_per_arm",
            "production_qualified": False}


def register_upcoming(base_dir, matches, *, now=None, horizon_days=7):
    """Register complete near-term nights before selection; no empty-night or post-hoc writes."""
    clock = now or datetime.now(BEIJING)
    clock = clock.astimezone(BEIJING)
    repository = RevisionRepository(base_dir)
    nights = sorted({(m["kickoff"].astimezone(BEIJING)-timedelta(hours=6)).date().isoformat()
                     for m in matches if m["league"] in FIVE
                     and clock <= m["kickoff"] < clock+timedelta(days=horizon_days)})
    output, versions = [], None
    for night in nights:
        start, end = window(night)
        members = [m for m in matches if m["league"] in FIVE and start <= m["kickoff"] < end]
        old = repository.history(KIND, night)
        kicks = [m["kickoff"] for m in members]
        if old:
            kicks.extend(parse_time(m["kickoff"]) for m in old[-1]["payload"]["matches"])
        first = min(kicks)
        if clock >= first:
            output.append({"night": night, "status": "existing_locked" if old else
                           "missed_preregistration", "schedule_n": len(members)})
            continue
        if versions is None:
            versions = current_versions(base_dir)
        row = register(base_dir, night, members, now=clock, trial_versions=versions,
                       correction_reason="sot_schedule_changed_before_first_kickoff" if old else None)
        output.append({"night": night, "status": "registered", "schedule_n": len(members),
                       "reference": {k: row[k] for k in ("record_id", "payload_hash")}})
    return output


def coverage(base_dir, *, as_of=None):
    """Observed fixture coverage; unobserved markets remain unknown, never fabricated failures."""
    clock = as_of or datetime.now(BEIJING).isoformat()
    repository = RevisionRepository(base_dir)
    versions = current_versions(base_dir)
    latest = {r["entity"]: r for r in repository.list_records(KIND)}
    dag_inputs = {r["entity"]: r["payload"]["inputs"]
                  for r in repository.list_records("dag_run")
                  if parse_time(r["recorded_at"]) <= parse_time(clock)}
    outcomes = {}
    for r in repository.list_records("scheduler_outcome"):
        b, data = r["payload"], r["payload"].get("data") or {}
        if b.get("checkpoint") != "T-1h" or parse_time(r["recorded_at"]) > parse_time(clock):
            continue
        match = dag_inputs.get(r["entity"], b.get("match") or {})
        key = match.get("match_id") or (
            f"{data.get('league_code')}_{str(data.get('match_date', '')).replace('-', '')}_"
            f"{data.get('home_team')}_{data.get('away_team')}")
        outcomes.setdefault(key, []).append(r)
    rows, nights = {}, []
    for registration in latest.values():
        report = review(base_dir, registration, as_of=clock)
        nights.append({k: report[k] for k in ("night", "schedule_n", "prediction_n", "scored_n")})
        for item in report["rows"]:
            key = item["match_id"]
            attempts = outcomes.get(key, [])
            snapshots = [(r["payload"].get("data") or {}).get("market_snapshot") for r in attempts]
            snapshots = [s for s in snapshots if isinstance(s, dict)]
            valid = bool(item.get("candidate_trial_refs"))
            refs = item.get("candidate_trial_refs") or {}
            active = versions["leagues"].get(item["league"], {})
            current = (refs.get("authorization") == active.get("authorization")
                       and item.get("joint_policy_schema") == active.get("joint_policy_schema"))
            row = {k: item.get(k) for k in ("match_id", "league", "kickoff", "status")}
            row.update(attempted=bool(attempts) or valid, attempt_statuses=dict(Counter(
                r["payload"]["status"] for r in attempts)),
                attempt_reasons=dict(Counter(str(r["payload"].get("reason")) for r in attempts)),
                real_three_market="passed" if valid or any(
                    assess_full_real_market(s)["passed"] for s in snapshots) else
                    "failed" if snapshots else "unknown",
                identity_time_valid=valid, frozen_prediction=valid,
                baseline_model_consumed=valid,
                result_resolved=item["status"] == "scored",
                current_version_scored=item["status"] == "scored" and current and
                    item["match_date"] < parse_time(clock).astimezone(BEIJING).date().isoformat(),
                current_version_prediction=valid and current)
            previous = rows.get(key)
            if previous and previous != row:
                raise ValueError("coverage_duplicate_fixture_conflict")
            rows[key] = row
    leagues = {}
    for league in FIVE:
        group = [r for r in rows.values() if r["league"] == league]
        leagues[league] = {"schedule_n": len(group),
            **{field+"_n": sum(bool(r[field]) for r in group) for field in (
                "attempted", "identity_time_valid", "frozen_prediction", "baseline_model_consumed",
                "result_resolved", "current_version_prediction", "current_version_scored")},
            "real_three_market": dict(Counter(r["real_three_market"] for r in group)),
            "status_counts": dict(Counter(r["status"] for r in group))}
    shadow = {}
    for r in repository.list_records("prematch_increment_inference"):
        b = r["payload"]
        if parse_time(r["recorded_at"]) > parse_time(clock):
            continue
        league = b["target"]["league"]
        current = versions["leagues"].get(league, {})
        scope = "current" if (b.get("policy_version") == versions["shadow_policy_version"]
            and (b.get("baseline_refs") or {}).get("authorization") == current.get("authorization")) else "historical"
        for arm, candidate in b["candidates"].items():
            counts = shadow.setdefault(league+":"+scope+":"+arm, Counter())
            counts["frozen_n"] += 1
            counts["consumed_n"] += bool(candidate["model_consumed"])
            counts["adjusted_n"] += bool(candidate["probability_adjustment_applied"])
            if arm != "combined":
                counts["features_available_n"] += bool(candidate["features_available"])
                counts["missing_features_n"] += not candidate["features_available"]
                counts["coldstart_n"] += candidate["features_available"] and not candidate["model_consumed"]
                counts["reason:"+str(candidate["model"].get("reason", "trained"))] += 1
    from result_manager import ResultManager
    from daily_auto_predict import parse_kickoff
    schedules = {league: {"future_n": 0, "missing_time_n": 0, "missing_okooo_id_n": 0,
                          "since_authorization_kickoffs_n": 0, "next_fixture": None}
                 for league in FIVE}
    for m in ResultManager(str(base_dir))._iter_teams_rows():
        league = m.get("league")
        if league not in schedules:
            continue
        result = schedules[league]
        kick = parse_kickoff(m.get("match_date", ""), m.get("match_time", ""))
        if kick is None:
            if (m.get("score_text") or "").strip() in ("", "-"):
                result["missing_time_n"] += 1
            continue
        effective = versions["leagues"].get(league, {}).get("effective_at")
        if effective and parse_time(effective) <= kick < parse_time(clock):
            result["since_authorization_kickoffs_n"] += 1
        if kick > parse_time(clock) and (m.get("score_text") or "").strip() in ("", "-"):
            result["future_n"] += 1
            result["missing_okooo_id_n"] += not bool(m.get("external_match_id"))
            if result["next_fixture"] is None or kick < parse_time(result["next_fixture"]["kickoff"]):
                result["next_fixture"] = {"kickoff": kick.isoformat(), "home_team": m["home_team"],
                    "away_team": m["away_team"], "external_match_id": m.get("external_match_id")}
    return {"schema": "league_fixture_coverage_v1", "evaluated_at": clock,
            "denominator_scope": "preregistered_nights_only_historical_missing_registration_not_backfilled",
            "current_versions": versions, "leagues": leagues, "nights": nights,
            "schedule_source": schedules,
            "version_locks": [{"night": r["entity"],
                "registered_at": r["payload"]["registered_at"],
                "has_version_lock": "trial_versions" in r["payload"],
                "matches_current_versions": r["payload"].get("trial_versions") == versions}
                for r in latest.values()],
            "rows": list(rows.values()), "shadow_consumption": {k: dict(v) for k, v in shadow.items()},
            "production_qualified": False, "accuracy_improvement_claimed": False}


def validate_prediction(repository, data, observed_at, match):
    """Historical checks use immutable references, not today's authorization/code hashes."""
    if (data.get("candidate_delivery_status") != "complete"
            or data.get("candidate_execution_status") != "complete"
            or data.get("production_qualified") is not False):
        raise ValueError("not_completed_candidate_prediction")
    kickoff, observed = parse_time(match["kickoff"]), parse_time(observed_at)
    timestamp = parse_time(data["timestamp"])
    if not timestamp <= observed < kickoff:
        raise ValueError("prediction_not_frozen_before_kickoff")
    refs = data["candidate_trial_refs"]
    direction = receipt(repository, refs["direction"], "league_market_inference_receipt")
    score = receipt(repository, refs["score"], "league_score_inference_receipt")
    auth = receipt(repository, refs["authorization"], "league_trial_delivery_route")
    for row in (direction, score, auth):
        if parse_time(row["recorded_at"]) > observed:
            raise ValueError("receipt_recorded_after_prediction_freeze")
    target = direction["payload"]["calculated"]["target"]
    snapshot = direction["payload"]["inputs"]["snapshot"]
    if digest(snapshot) != digest(data["market_snapshot"]):
        raise ValueError("prediction_snapshot_receipt_conflict")
    expected = (match["league"], match["home_team"], match["away_team"], match["match_date"])
    actual = (data["league_code"], data["home_team"], data["away_team"], data["match_date"])
    native = (snapshot["league_code"], snapshot["home_team"],
              snapshot["away_team"], snapshot["match_date"])
    if (actual != expected or native != expected or target["league"] != match["league"]
            or target["date"] != match["match_date"]
            or parse_time(target["kickoff"]) != kickoff
            or parse_time(data["expires_at"]) != kickoff
            or str(snapshot["match_id"]) != str(data["match_id"])
            or (match.get("external_match_id")
                and str(match["external_match_id"]) != str(data["match_id"]))):
        raise ValueError("prediction_fixture_identity_conflict")
    if (snapshot.get("match_time") and parse_time(
            snapshot["match_date"] + "T" + snapshot["match_time"]) != kickoff):
        raise ValueError("snapshot_kickoff_conflict")
    if (parse_time(snapshot["captured_at"]) > timestamp
            or parse_time(direction["payload"]["inputs"]["as_of"]) != timestamp):
        raise ValueError("prediction_capture_time_conflict")
    if (score["payload"]["direction_receipt"] != refs["direction"]
            or auth["payload"]["league"] != match["league"]
            or auth["payload"].get("authorized") is not True):
        raise ValueError("candidate_reference_binding_conflict")
    if not assess_full_real_market(snapshot)["passed"]:
        raise ValueError("real_three_market_gate_failed")
    probabilities = data["final_probabilities"]
    values = [probabilities[k] for k in ("home_win", "draw", "away_win")]
    if (any(type(p) not in (int, float) or not math.isfinite(p) or not 0 <= p <= 1 for p in values)
            or abs(sum(values)-1) > 1e-6):
        raise ValueError("invalid_saved_probabilities")
    prediction = ("主胜", "平局", "客胜")[max(range(3), key=lambda i: values[i])]
    if data["prediction"] != prediction:
        raise ValueError("saved_direction_probability_conflict")
    scores = [item[0] for item in data["candidate_score_projection"]["global_top3"][:3]]
    if len(scores) != 3 or len(set(scores)) != 3 or any(
            not re.fullmatch(r"\d+-\d+", value) for value in scores):
        raise ValueError("saved_three_scores_missing_or_invalid")
    return {"target": target, "prediction": prediction, "scores": scores,
            "probabilities": probabilities, "candidate_trial_refs": refs,
            "joint_policy_schema": (auth["payload"].get("joint_projection_policy") or {}).get(
                "schema", "legacy_absent"),
            "generated_at": data["timestamp"], "frozen_at": observed_at}


def predictions(base_dir, registration, *, as_of):
    repository = RevisionRepository(base_dir)
    matches = {m["match_id"]: m for m in registration["matches"]}
    candidates, rejected = {}, []
    saved = []
    for row in repository.list_records("scheduler_outcome"):
        if row["payload"].get("checkpoint") != "T-1h":
            continue
        data = row["payload"].get("data")
        if not isinstance(data, dict):
            continue
        key = f"{data.get('league_code')}_{str(data.get('match_date', '')).replace('-', '')}_{data.get('home_team')}_{data.get('away_team')}"
        if key in matches:
            saved.append((key, row["payload"]["status"], data, row["recorded_at"],
                          {"kind": "scheduler_outcome", "record_id": row["record_id"],
                           "payload_hash": row["payload_hash"]}))
    # Also include CLI/manual results frozen by the existing prematch archive.
    root = Path(base_dir)/".okooo-scraper/runtime/prematch_freeze"
    for day in {m["match_date"] for m in matches.values()}:
        for path in sorted((root/day).glob("*.json")):
            record = json.loads(path.read_text())
            key = record.get("match", {}).get("match_id")
            if key not in matches:
                continue
            decision = record.get("decision")
            if not isinstance(decision, dict):
                rejected.append({"match_id": key, "source": str(path),
                                 "reason": "legacy_freeze_without_decision"})
                continue
            if hashlib.sha256(canonical_bytes(decision)).hexdigest() != record["decision_sha256"]:
                rejected.append({"match_id": key, "source": str(path), "reason": "decision_hash_mismatch"})
                continue
            saved.append((key, record["prediction_status"], decision["result"], record["frozen_at"],
                          {"kind": "prematch_freeze", "path": str(path),
                           "decision_sha256": record["decision_sha256"]}))
    for key, status, data, observed, source in saved:
        if parse_time(observed) > parse_time(as_of):
            continue
        try:
            if status != "ok":
                raise ValueError("prediction_outcome_not_ok:" + status)
            item = validate_prediction(repository, data, observed, matches[key])
            item.update(source=source, match_id=key)
            previous = candidates.get(key)
            if previous is None or (parse_time(item["generated_at"]), parse_time(observed), digest(source)) > (
                    parse_time(previous["generated_at"]), parse_time(previous["frozen_at"]),
                    digest(previous["source"])):
                candidates[key] = item
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            rejected.append({"match_id": key, "source": source, "reason": str(exc)})
    return candidates, rejected


def score_result(item, fact):
    target = item["target"]
    if (str(fact["native_event_id"]) != target["id"].split(":")[-1]
            or fact["league"] != target["league"]
            or str(fact["native_season"]) != str(target["season"]).split("-")[0]
            or parse_time(fact["kickoff"]) != parse_time(target["kickoff"])
            or [str(fact["teams"][s]["team_id"]) for s in ("home", "away")] !=
               [str(target["home_id"]), str(target["away_id"])]):
        raise ValueError("result_native_identity_conflict")
    if fact["status"] != "finished":
        return None
    h, a = fact["score"]["home"], fact["score"]["away"]
    if any(type(v) is not int or v < 0 for v in (h, a)):
        raise ValueError("invalid_finished_score")
    actual = f"{h}-{a}"
    label = "主胜" if h > a else "平局" if h == a else "客胜"
    return {"actual": actual, "direction_hits": int(item["prediction"] == label),
            "first_score_hits": int(item["scores"][0] == actual),
            "top3_score_hits": int(actual in item["scores"]),
            "draw_protection_hit": int(h == a and item["prediction"] != label and actual in item["scores"])}


def metrics(rows):
    settled = [row for row in rows if row["status"] == "scored"]
    result = {"n": len(settled), **{key: sum(r[key] for r in settled) for key in (
        "direction_hits", "first_score_hits", "top3_score_hits", "draw_protection_hit")}}
    result.update({key.replace("_hits", "_hit_rate"): result[key]/len(settled) if settled else None
                   for key in ("direction_hits", "first_score_hits", "top3_score_hits")})
    return result


def miss_diagnostics(rows):
    """Describe frozen mistakes; no new cover rules or probability adjustments."""
    scored = [r for r in rows if r["status"] == "scored"]
    misses = [r for r in scored if not r["direction_hits"]]
    draw_misses = [r for r in misses if r["actual"].split("-")[0] == r["actual"].split("-")[1]]
    draws = [r for r in scored if r["actual"].split("-")[0] == r["actual"].split("-")[1]]
    predicted_draws = [r for r in scored if r["prediction"] == "平局"]
    return {"scored_n": len(scored), "missing_or_waiting_n": len(rows) - len(scored),
            "direction_miss_n": len(misses), "draw_miss_n": len(draw_misses),
            "actual_draw_n": len(draws), "predicted_draw_n": len(predicted_draws),
            "draw_recall": (len(draws) - len(draw_misses)) / len(draws) if draws else None,
            "false_draw_n": sum(not r["direction_hits"] for r in predicted_draws),
            "draw_miss_top3_covered_n": sum(r["top3_score_hits"] for r in draw_misses),
            "confusion": dict(Counter(r["prediction"] + "->" + (
                "主胜" if int(r["actual"].split("-")[0]) > int(r["actual"].split("-")[1]) else
                "平局" if r["actual"].split("-")[0] == r["actual"].split("-")[1] else "客胜")
                for r in scored)),
            "misses": [{k: r.get(k) for k in ("match_id", "kickoff", "prediction", "probabilities",
                                              "scores", "actual", "joint_policy_schema",
                                              "candidate_trial_refs")} for r in misses],
            "direction_adjustment_authorized": False}


def review(base_dir, registration_row, *, refresh_results=False, as_of=None):
    clock = as_of or datetime.now(BEIJING).isoformat()
    registration = registration_row["payload"]
    selected, rejected = predictions(base_dir, registration, as_of=clock)
    if refresh_results:
        from domain.prematch_information import capture_results
        capture_results(base_dir, [{"payload": {"target": r["target"]}} for r in selected.values()
                                  if parse_time(r["target"]["kickoff"]) < parse_time(clock)])
        # Capture receipts must be observed by the evaluation clock.
        if as_of is None:
            clock = datetime.now(BEIJING).isoformat()
    repository = RevisionRepository(base_dir)
    rows = []
    for match in registration["matches"]:
        row = {**match, "status": "waiting_prediction" if parse_time(clock) < parse_time(
            match["kickoff"]) else "missing_valid_prediction"}
        rows.append(row)
        item = selected.get(match["match_id"])
        if item is None:
            continue
        row.update(item, status="waiting_result")
        if parse_time(clock) <= parse_time(match["kickoff"]):
            row["status"] = "waiting_kickoff"
            continue
        try:
            resolved = resolve_result(repository, item["target"], as_of=clock)
            if resolved is None:
                continue
            ref, fact = resolved
            result = score_result(item, fact)
            if result is not None:
                score_period = fact.get("score_period", "provider_unspecified")
                row.update(result, status="scored", result_reference=ref,
                           result_fact=fact, score_period=score_period,
                           result_qualification=result_qualification(score_period))
        except (ValueError, KeyError, TypeError, OSError, EOFError) as exc:
            row.update(status="result_rejected", result_error=str(exc))
    n = len(registration["matches"])
    counts = Counter(r["status"] for r in rows)
    qualification_counts = Counter(
        r["result_qualification"]["reason"] for r in rows if r.get("result_qualification"))
    overall = metrics(rows)
    return {
        "protocol": registration["protocol"], "night": registration["night"], "evaluated_at": clock,
        "preregistration_reference": {k: registration_row[k] for k in ("record_id", "payload_hash")},
        "window": registration["window"], "selection": registration["selection"],
        "status": "complete" if n and counts["scored"] == n else
                  "waiting_matches" if parse_time(clock) < parse_time(registration["window"]["end_exclusive"])
                  else "incomplete",
        "schedule_n": n, "prediction_n": len(selected), "scored_n": overall["n"],
        "status_counts": dict(counts), "metrics": overall,
        "result_qualification_counts": dict(qualification_counts),
        "formal_result_write_eligible_n": sum(
            bool((r.get("result_qualification") or {}).get("formal_result_write_eligible"))
            for r in rows),
        "league_metrics": {league: metrics([r for r in rows if r["league"] == league]) for league in FIVE},
        "league_miss_diagnostics": {league: miss_diagnostics(
            [r for r in rows if r["league"] == league]) for league in FIVE},
        "rows": rows, "rejected_predictions": rejected,
        "outside_window_early": registration["outside_window_early"],
        "registration_correction": {k: registration[k] for k in ("supersedes", "correction_reason")
                                    if k in registration},
        "production_qualified": False, "accuracy_improvement_claimed": False,
        "score_period": "provider_unspecified",
    }


def render(report):
    lines = [f"# 五大联赛下一晚滚动验证：{report['night']}", "",
             f"赛程归属日：{report['window']['start']} 至 {report['window']['end_exclusive']}（右界不含）。"
             "此范围只用于跨午夜汇总，临场触发取逐场实际开球时间，不设21:00门槛。",
             f"状态：{report['status']}；赛程 {report['schedule_n']} 场，"
             f"有效赛前预测 {report['prediction_n']} 场，已计分 {report['scored_n']} 场。",
             "", "每场按实际开球前60—50分钟重新抓取真实三盘并临场预测；"
             "选最后有效临场冻结版本，临场缺失单列，不用nightly提前批次补算临场命中率。"
             "三个比分保留同一版本顺序。防平比分命中不计胜平负首选命中。",
             "候选试运行单独统计；赛果为供应商未明确时段口径，不冒称独立90分钟证明。", "",
             "本地赛程先登记；预测时须用原生身份绑定核验。时间或身份冲突保留排除证据，"
             "不因赛后新盘口或当前代码变化重算历史预测。",
             "", "|联赛|已计分|胜平负首选|第一比分|三比分覆盖|",
             "|---|---:|---:|---:|---:|"]
    for league, m in report["league_metrics"].items():
        lines.append(f"|{league}|{m['n']}|{m['direction_hits']}|{m['first_score_hits']}|{m['top3_score_hits']}|")
    lines += ["", "|北京开球|临场触发窗口|联赛|比赛|状态|首选|三个比分|赛果|",
              "|---|---|---|---|---|---|---|---|"]
    for row in report["rows"]:
        lines.append(f"|{row['kickoff']}|{row.get('planned_prematch_start', '')} 至 "
                     f"{row.get('planned_prematch_end', '')}|{row['league']}|{row['home_team']}—{row['away_team']}|"
                     f"{row['status']}|{row.get('prediction', '待冻结')}|"
                     f"{' / '.join(row.get('scores', [])) or '待冻结'}|{row.get('actual', '待赛果')}|")
    lines += ["", "既有任务：周日18:00夜间预测、每10分钟临场轮询；"
              "次日13:00复盘后刷新本报告并发送候选滚动统计卡。实际触发以日志和投递回执为准。",
              "未完赛、缺预测、缺赛果与拒绝记录均留在固定赛程分母；部分结算不能称全量完成。"]
    for row in report["outside_window_early"]:
        lines.append(f"- 窗口外早场：{row['kickoff']} {row['home_team']}—{row['away_team']}，照常预测，单列不计本夜。")
    lines += ["", f"排除预测版本：{len(report['rejected_predictions'])}；具体原因和不可变引用见同名JSON。",
              "不自动拟合或切模型，不依据单晚表现宣称准确率提升。", ""]
    return "\n".join(lines)
