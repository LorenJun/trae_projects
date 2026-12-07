"""Verified trial feedback; immutable evidence, prior-day gates and bounded priors."""
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import re

from domain.prediction_evidence import BEIJING, persistence_time_gate
from domain.totals_settlement import settle_totals
from storage.revisions import RevisionRepository, canonical, digest

KIND = "fourteen_trial_review_case"
POLICY = "prior_day_competition_trial_residual_v1"
CALIBRATION_POLICY = "prior_day_competition_home_pace_v2"
PERIOD = "90 minutes including stoppage time, excluding extra time"
VALIDATION_KIND = "fourteen_trial_review_validation"


def _time(value):
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=BEIJING) if parsed.tzinfo is None else parsed.astimezone(BEIJING)


def _reference(record):
    return {key: record[key] for key in ("record_id", "payload_hash")}


def review_validation_states(repository, as_of_time):
    """按真实事件时点投影源级状态；保留失效和恢复的不可变历史。"""
    clock = _time(as_of_time)
    events = repository.list_records("fourteen_trial_review_invalidation")
    events += repository.list_records(VALIDATION_KIND)
    events = [event for event in events if _time(event["recorded_at"]) <= clock]
    by_id = {event["record_id"]: event for event in events}
    def ancestors(event, visited=None):
        visited = set() if visited is None else visited
        parent = event["payload"].get("previous_state_reference") or {}
        if not parent:
            return set()
        previous = by_id.get(parent.get("record_id"))
        if (not previous or previous["record_id"] in visited | {event["record_id"]}
                or previous["payload_hash"] != parent.get("payload_hash")
                or previous["entity"] != event["entity"]
                or _time(previous["recorded_at"]) > _time(event["recorded_at"])
                or previous["payload"].get("source_reference") != event["payload"].get("source_reference")):
            raise ValueError("review_state_chain_invalid")
        return {previous["record_id"]} | ancestors(previous, visited | {event["record_id"]})
    states = {}
    groups = {}
    for event in events:
        source = event["payload"].get("source_reference")
        groups.setdefault((event["entity"], digest(source) if source else None), []).append(event)
    for key, records in groups.items():
        stamp = max(_time(record["recorded_at"]) for record in records)
        latest = [record for record in records if _time(record["recorded_at"]) == stamp]
        try:
            prior = set().union(*(ancestors(record) for record in latest))
            terminal = [record for record in latest if record["record_id"] not in prior]
            if len(terminal) != 1:
                raise ValueError("review_state_chain_ambiguous")
            states[key] = terminal[0]
        except ValueError:
            states[key] = {**latest[0], "kind": "fourteen_trial_review_invalidation"}
    return states


def review_is_invalid(repository, record, run, states):
    """源修订互相隔离；旧case只绑定其登记时已存在的源。"""
    case = record["payload"]
    if record["entity"] != case["match_id"]:
        return True
    source = case.get("source_reference")
    run_id = run["payload"]["run_id"]
    if not source:
        candidates = [r for r in repository.list_records("fourteen_trial_review_source")
                      if r["entity"] == run_id
                      and _time(r["recorded_at"]) <= _time(record["recorded_at"])
                      and _case_source_binding(repository, case, run, r)]
        source = _reference(candidates[0]) if len(candidates) == 1 else None
    if not source:
        return True
    bound = repository.get_record(source.get("record_id"))
    if (not bound or bound["kind"] != "fourteen_trial_review_source"
            or bound["entity"] != run_id or bound["payload_hash"] != source.get("payload_hash")
            or _time(bound["recorded_at"]) > _time(record["recorded_at"])
            or not _case_source_binding(repository, case, run, bound)):
        return True
    events = [states.get((run_id, None))]
    if source:
        events.append(states.get((run_id, digest(source))))
    else:
        events.extend(event for (entity, _), event in states.items() if entity == run_id)
    return any(event and event["kind"] == "fourteen_trial_review_invalidation"
               for event in events)


def _case_source_binding(repository, case, run, source):
    """证明case、原冻结输入与已登记复盘的同一成员，不凭引用散列猜身份。"""
    try:
        review = source["payload"]["review"]
        decision = repository.get_record(case["decision_reference"]["record_id"])
        if not decision or decision["payload_hash"] != case["decision_reference"]["payload_hash"]:
            return False
        fixture, result = decision["payload"]["fixture"], decision["payload"]["result"]
        from domain.fourteen_market_trial import verify_trial_freeze_binding
        verify_trial_freeze_binding(run, decision, fixture)
        members = [row for row in review["matches"] if row["slot"] == fixture["slot"]]
        scores = [row for row in review["official_result_evidence"]["scores"]
                  if row["slot"] == fixture["slot"]]
        fit = result["score_projection"]["totals_fit"]
        probabilities = case["frozen_probabilities"]
        weight, line = case["frozen_over_target"], case["frozen_line"]
        score = case["actual_score"]
        if (len(score) != 2 or any(type(value) is not int or value < 0 for value in score)
                or set(probabilities) != {"home_win", "draw", "away_win"}
                or any(not math.isfinite(value) or value <= 0 for value in probabilities.values())
                or not math.isclose(sum(probabilities.values()), 1.0, rel_tol=0, abs_tol=1e-9)
                or not math.isfinite(weight) or not 0 < weight < 1):
            return False
        units = settle_totals(sum(score), line, "over")["units"]
        derived = {"draw_residual": float(score[0] == score[1]) - probabilities["draw"],
                   "over_residual": max(units, 0) - weight * abs(units),
                   "settled_stake": abs(units)}
        if any(not math.isfinite(case[key]) or not math.isclose(
                case[key], value, rel_tol=0, abs_tol=1e-12) for key, value in derived.items()):
            return False
        return (review["run_id"] == run["payload"]["run_id"]
                and review["issue"] == fixture["issue"] == run["payload"]["issue"]
                and decision["payload"]["run_reference"] == case["run_reference"]
                and len(members) == len(scores) == 1
                and case["match_id"] == members[0]["match_id"] == fixture["match_id"]
                and case["league_name"] == fixture["league_name"]
                and case["league_code"] == result["league_code"]
                and case["match_date"] == fixture["match_date"]
                and _time(case["kickoff_at"]) == _time(fixture["match_date"] + "T" + fixture["match_time"])
                and members[0]["actual_score"] == f"{case['actual_score'][0]}-{case['actual_score'][1]}"
                and case["actual_score"] == [scores[0]["home"], scores[0]["away"]]
                and case["source_response"] == members[0]["final_result_evidence"]["source_response"]
                and case["official_result_evidence"] == review["official_result_evidence"]
                and digest(case["frozen_probabilities"]) == digest(result["final_probabilities"])
                and case["frozen_line"] == fit["line"]
                and case["frozen_over_target"] == fit["target_over_price_weight"]
                and all(result["source_page_checks"]["pages"][0]["teams"][i][1]
                        == "/team/f" + case["teams"][side]["team_id"] + "/"
                        for i, side in enumerate(("home", "away"))))
    except (KeyError, TypeError, ValueError, IndexError):
        return False


def _append_validation_state(repository, connection, source, *, valid, reason=""):
    """同状态重查不追加；恢复后的再次失效产生新真实事件。"""
    states = review_validation_states(repository, datetime.now(BEIJING).isoformat())
    previous = states.get((source["entity"], digest(_reference(source))))
    kind = VALIDATION_KIND if valid else "fourteen_trial_review_invalidation"
    if previous and previous["kind"] == kind and previous["payload"].get("reason", "") == reason:
        return
    repository.append_in_transaction(connection, kind, source["entity"],
        {"source_reference": _reference(source), "reason": reason,
         "previous_state_reference": _reference(previous) if previous else None})


def bounded_prior_shift(probability, shift, *, minimum, maximum):
    """A protective interval can only reduce, never force or reverse a shift."""
    return (min(shift, max(0, maximum - probability)) if shift >= 0 else
            max(shift, -max(0, probability - minimum)))


def calibrate_home_and_pace(selected, probabilities, *, enabled):
    """Small prospective candidate corrections; never qualify on fit likelihood."""
    from domain.lightweight_score_projection import (
        project_lightweight_scores, projected_score_probability)
    n = len(selected)
    home_shift, mixture = 0.0, 0.0
    scores = {}
    # Three distinct events is a minimal stability guard, not production proof.
    if n >= 3:
        residual = sum(float(r["payload"]["actual_score"][0] >
                             r["payload"]["actual_score"][1]) -
                       r["payload"]["frozen_probabilities"]["home_win"] for r in selected)
        home_shift = max(-.005, min(.005, residual / (n + 80)))
        for nominal in (0.0, .075, .15):
            strength = nominal * n / (n + 40)
            likelihood = 0.0
            for record in selected:
                case = record["payload"]
                try:
                    projection = project_lightweight_scores(
                        case["frozen_probabilities"], case["frozen_line"],
                        case["frozen_over_target"], league_code=case["league_code"],
                        pace_mixture=strength)
                    probability = projected_score_probability(projection, case["actual_score"])
                    likelihood += math.log(max(probability, 1e-300))
                except (ValueError, TypeError, KeyError, ArithmeticError):
                    # Incomplete score evidence must not partially fit a model.
                    return {"policy": CALIBRATION_POLICY, "requested_home_shift": 0.0,
                            "pace_mixture": 0.0, "reason": "score_evidence_unfittable",
                            "production_qualified": False}
            scores[strength] = likelihood
        best = max(scores, key=lambda strength: (scores[strength], -strength))
        if scores[best] > scores[0.0] + 1e-9:
            mixture = best
    home_shift = bounded_prior_shift(
        probabilities["home_win"], home_shift, minimum=.02, maximum=.98)
    home_shift = (min(home_shift, max(0, probabilities["away_win"] - .02))
                  if home_shift > 0 else home_shift)
    return {"policy": CALIBRATION_POLICY, "eligible_count": n,
            "requested_home_shift": home_shift, "home_cap": .005,
            "shared_wdl_cap": .005, "home_prior_strength": 80,
            "pace_mixture": mixture if enabled else 0.0,
            "requested_pace_mixture": mixture, "pace_cap": .15,
            "pace_prior_strength": 40, "minimum_events": 3,
            "in_sample_log_likelihood": scores,
            "reason": "bounded_prospective_candidate" if n >= 3 else "insufficient_events",
            "production_qualified": False, "validated_improvement": False}


def ingest_review(base_dir, review_path=None, *, registered_review=None, source_reference=None):
    """Verify the entire batch before atomically registering distinct event cases.

    A reviewed official 90-minute transcription is retained as such, with its
    source and observation time. It is never promoted to a native raw response.
    Original prediction numbers are read from independent frozen decisions.
    """
    from domain.fourteen_market_trial import verified_delivery_report, verify_trial_freeze_times
    from domain.source_capture import load_source_response, decode_source_document

    root = Path(base_dir).resolve()
    raw = (Path(review_path).read_bytes() if registered_review is None
           else canonical(registered_review).encode())
    review = json.loads(raw)
    prediction_path = Path(review["frozen_prediction_path"])
    prediction_bytes = prediction_path.read_bytes()
    if hashlib.sha256(prediction_bytes).hexdigest() != review["frozen_prediction_sha256"]:
        raise ValueError("review_frozen_report_changed")
    report = json.loads(prediction_bytes)
    if (review.get("schema") != "fourteen_postmatch_review_v1"
            or report.get("run_id") != review.get("run_id")
            or report.get("issue") != review.get("issue")):
        raise ValueError("review_run_conflict")
    repository = RevisionRepository(root)
    decisions = [repository.get_record(item["decision_reference"]["record_id"])
                 for item in report["predictions"]]
    if any(not record for record in decisions):
        raise ValueError("review_independent_decision_missing")
    run = repository.get_record(report["trial_run_reference"]["record_id"])
    if not run or run["payload_hash"] != report["trial_run_reference"]["payload_hash"]:
        raise ValueError("review_independent_run_missing")
    for decision in decisions:
        verify_trial_freeze_times(run, decision, decision["payload"]["fixture"])
    # Historical verification uses actual independent freeze time, after proving
    # that it precedes kickoff. The body cannot supply a backdated audit clock.
    checked = verified_delivery_report(
        report, base_dir=root, now=max(_time(record["recorded_at"]) for record in decisions))
    items = checked["predictions"]
    official = review["official_result_evidence"]
    if (official.get("issue") != report["issue"] or official.get("period") != PERIOD
            or official.get("source_url") != "https://www.lottery.gov.cn/cz/index.html"
            or official.get("announcement_url") !=
               f"https://pdf.sporttery.cn/100/{report['issue']}/{report['issue']}.pdf"):
        raise ValueError("review_official_period_unverified")
    official_scores = {score["slot"]: (score["home"], score["away"])
                       for score in official["scores"]}
    reviewed = {item["slot"]: item for item in review["matches"]}
    if (len(reviewed) != 14 or len(official["scores"]) != 14
            or set(official_scores) != set(range(1, 15))
            or set(reviewed) != set(range(1, 15))):
        raise ValueError("review_membership_conflict")
    cases = []
    for item in items:
        result, row = item["result"], reviewed[item["slot"]]
        score = official_scores[item["slot"]]
        if (any(type(v) is not int or v < 0 for v in score)
                or row["match_id"] != item["match_id"]
                or row["actual_score"] != f"{score[0]}-{score[1]}"):
            raise ValueError("review_score_conflict")
        source = row["final_result_evidence"]["source_response"]
        body, metadata = load_source_response(repository, source)
        document = decode_source_document(body, metadata)
        if (metadata.get("provider") != "okooo" or metadata.get("http_status") != 200
                or metadata.get("origin") != "network"
                or metadata.get("endpoint_verified") is not True
                or metadata.get("source_entity") != "match:" + item["match_id"]
                or document.get("schema") != "okooo_native_match_header_v1"
                or document.get("id") != item["match_id"]
                or document.get("status") != "finished"):
            raise ValueError("review_native_result_unverified")
        native_score = re.match(r"^\s*(\d+)\s*-\s*(\d+)", document["display_time_or_score"])
        links = result["source_page_checks"]["pages"][0]["teams"]
        for index, side in enumerate(("home", "away")):
            if links[index][1] != "/team/f" + document["teams"][side]["team_id"] + "/":
                raise ValueError("review_native_team_conflict")
        if not native_score or tuple(map(int, native_score.groups())) != score:
            raise ValueError("review_native_score_conflict")
        kickoff = _time(item["match_date"] + "T" + item["match_time"])
        available = max(_time(metadata["available_at"]), _time(official["observed_at"]),
                        _time(review["generated_at"]))
        if (available > datetime.now(BEIJING)
                or _time(metadata["first_seen_at"]) <= kickoff
                or _time(official["observed_at"]) <= kickoff
                or not persistence_time_gate(result, now=_time(result["timestamp"]))["passed"]):
            raise ValueError("review_result_time_conflict")
        p = result["final_probabilities"]
        if (any(not math.isfinite(p[k]) or p[k] <= 0
                for k in ("home_win", "draw", "away_win"))
                or abs(sum(p.values()) - 1) > 1e-9):
            raise ValueError("review_invalid_frozen_probabilities")
        fit = result["score_projection"]["totals_fit"]
        weight, line = fit["target_over_price_weight"], fit["line"]
        units = settle_totals(sum(score), line, "over")["units"]
        cases.append({
            "policy": POLICY, "match_id": item["match_id"],
            "league_code": result["league_code"], "league_name": item["league_name"],
            "match_date": item["match_date"], "kickoff_at": kickoff.isoformat(),
            "teams": document["teams"], "actual_score": list(score),
            "available_at": available.isoformat(),
            "draw_residual": float(score[0] == score[1]) - p["draw"],
            # Winning/losing half stakes; pushes carry zero information.
            "over_residual": max(units, 0) - weight * abs(units),
            "settled_stake": abs(units), "frozen_line": line,
            "frozen_over_target": weight, "frozen_probabilities": p,
            "decision_reference": item["decision_reference"],
            "run_reference": report["trial_run_reference"], "source_response": source,
            "official_period": PERIOD, "official_result_evidence": official,
            "qualification": "verified_trial_feedback_not_formal_training",
            "production_qualified": False,
        })
    # One event contributes once across multiple issues/runs; conflicting scores
    # quarantine all versions in retrieval instead of double-counting a winner.
    with repository.transaction() as connection:
        registration = (repository.append_in_transaction(
            connection, "fourteen_trial_review_source", report["run_id"],
            {"review": review, "raw_sha256": hashlib.sha256(raw).hexdigest()},
            idempotency_key=hashlib.sha256(raw).hexdigest())
            if registered_review is None else None)
        source_binding = registration or source_reference
        if not source_binding:
            raise ValueError("review_registered_source_reference_missing")
        bound_source = _reference(source_binding)
        source = repository.get_record(bound_source["record_id"])
        # A newly appended source is not visible through the separate read
        # connection until commit; its verified payload is already in hand.
        if registration:
            source = {"entity": report["run_id"], **registration}
        elif (not source or source["kind"] != "fourteen_trial_review_source"
              or source["entity"] != report["run_id"]
              or source["payload_hash"] != bound_source["payload_hash"]
              or digest(source["payload"]["review"]) != digest(review)):
            raise ValueError("review_registered_source_reference_invalid")
        refs = []
        for case in cases:
            case["source_reference"] = bound_source
            refs.append(repository.append_in_transaction(
                connection, KIND, case["match_id"], case,
                idempotency_key=digest(case)))
        _append_validation_state(repository, connection, source, valid=True)
    return {"policy": POLICY, "verified_count": len(cases),
            "registration": registration, "case_references": refs,
            "production_qualified": False}


def sync_registered_reviews(base_dir):
    """Daily independent revalidation of explicitly registered review sources."""
    records = RevisionRepository(base_dir).list_records("fourteen_trial_review_source")
    verified, failures = 0, []
    for record in records:
        run_id = record["entity"]
        try:
            result = ingest_review(base_dir, registered_review=record["payload"]["review"],
                                   source_reference=_reference(record))
            verified += result["verified_count"]
        except (ValueError, KeyError, TypeError, OSError) as exc:
            # Append invalidation so a previously admitted case cannot continue
            # affecting forecasts after its original evidence becomes invalid.
            repository = RevisionRepository(base_dir)
            with repository.transaction() as connection:
                _append_validation_state(repository, connection, record, valid=False, reason=str(exc))
            failures.append({"run_id": run_id, "reason": str(exc)})
    return {"policy": POLICY, "verified_count": verified, "failures": failures,
            "status": "failed" if failures else "ok", "production_qualified": False}


def evaluate(base_dir, probabilities, *, league_code, league_name, match_date,
             as_of_time, match_id="", enabled=False):
    """Read immutable content each call; no SQLite stat/cache freshness shortcut."""
    repository = RevisionRepository(base_dir)
    clock, target = _time(as_of_time), datetime.fromisoformat(match_date).date()
    groups = {}
    states = review_validation_states(repository, as_of_time)
    for record in repository.list_records(KIND):
        if _time(record["recorded_at"]) > clock or _time(record["payload"]["available_at"]) > clock:
            continue
        groups.setdefault(record["entity"], []).append(record)
    selected, rejected = [], {}
    for entity, records in groups.items():
        # Select the earliest still-verified source, never the best-fit forecast.
        candidates = []
        for candidate_record in records:
            candidate_case = candidate_record["payload"]
            candidate_run = repository.get_record(candidate_case["run_reference"]["record_id"])
            if (candidate_run and candidate_run["kind"] == "fourteen_issue_trial_run"
                    and candidate_run["payload_hash"] == candidate_case["run_reference"]["payload_hash"]
                    and not review_is_invalid(repository, candidate_record, candidate_run, states)):
                candidates.append((candidate_record, candidate_run))
        record, run = candidates[0] if candidates else (records[0], None)
        case = record["payload"]
        reason = ""
        if len({digest([r["payload"]["teams"], r["payload"]["actual_score"],
                        r["payload"]["kickoff_at"]]) for r in records}) != 1:
            reason = "conflicting_event_quarantined"
        elif not candidates:
            reason = "invalidated_review"
        elif entity == str(match_id):
            reason = "same_event"
        elif (case["league_code"] != league_code or case["league_name"] != league_name
              or league_code == "runtime_only"):
            reason = "different_competition"
        elif (datetime.fromisoformat(case["match_date"]).date() >= target
              or _time(case["available_at"]).date() >= target
              or _time(record["recorded_at"]).date() >= target
              or max(_time(case["available_at"]), _time(record["recorded_at"])) > clock):
            reason = "prior_day_or_asof_gate"
        if reason:
            rejected[reason] = rejected.get(reason, 0) + 1
        else:
            from domain.fourteen_market_trial import verify_trial_freeze_times
            decision = repository.get_record(case["decision_reference"]["record_id"])
            try:
                if not decision or decision["payload_hash"] != case["decision_reference"]["payload_hash"]:
                    raise ValueError("review_independent_decision_missing")
                verify_trial_freeze_times(run, decision, decision["payload"]["fixture"], now=clock)
            except (ValueError, KeyError, TypeError):
                rejected["invalid_forecast_freeze"] = rejected.get("invalid_forecast_freeze", 0) + 1
            else:
                selected.append(record)
    n = len(selected)
    draw = max(-.005, min(.005, sum(r["payload"]["draw_residual"]
                                   for r in selected) / (n + 80)))
    settled = sum(r["payload"]["settled_stake"] for r in selected)
    over = max(-.02, min(.02, sum(r["payload"]["over_residual"]
                                 for r in selected) / (settled + 40)))
    candidate = dict(probabilities)
    calibration = calibrate_home_and_pace(selected, candidate, enabled=enabled)
    if enabled and n:
        # Bounds may reduce a requested shift; they must never force a larger
        # correction when the existing market probability is outside them.
        draw = bounded_prior_shift(candidate["draw"], draw, minimum=.02, maximum=.6)
        decisive = candidate["home_win"] + candidate["away_win"]
        for key in ("home_win", "away_win"):
            candidate[key] -= draw * candidate[key] / decisive
        candidate["draw"] += draw
        shift = bounded_prior_shift(candidate["home_win"],
                                    calibration["requested_home_shift"],
                                    minimum=.02, maximum=.98)
        shift = min(shift, max(0, candidate["away_win"] - .02)) if shift > 0 else shift
        # One shared 0.5pp migration budget for draw and home calibration.
        proposed = dict(candidate)
        proposed["home_win"] += shift
        proposed["away_win"] -= shift
        distance = sum(abs(proposed[k] - probabilities[k]) for k in candidate) / 2
        scale = min(1.0, .005 / distance) if distance else 1.0
        candidate = {k: probabilities[k] + (proposed[k] - probabilities[k]) * scale
                     for k in candidate}
    actual_home = candidate["home_win"] - probabilities["home_win"]
    diagnostic = {
        "policy": CALIBRATION_POLICY, "eligible_count": n, "rejected": rejected,
        "cutoff_exclusive": match_date, "as_of_time": clock.isoformat(),
        "case_references": [_reference(r) for r in selected],
        "input_digest": digest([[_reference(r), r["payload"]] for r in selected]),
        "requested_draw_shift": draw, "requested_over_weight_shift": over,
        "draw_cap": .005, "over_weight_cap": .02,
        "draw_prior_strength": 80, "totals_prior_strength": 40,
        "calibration": calibration, "requested_home_shift": calibration["requested_home_shift"],
        "enabled": bool(enabled), "applied": bool(enabled and n and (
            draw or over or actual_home or calibration["pace_mixture"])),
        "reason": "bounded_trial_prior" if enabled and n else (
            "no_prior_day_competition_cases" if not n else "formal_observation_only"),
        "production_qualified": False,
        "strategy": ("主胜高估时补防客队不败；平局低估时补防平；"
                     "高比分尾部与大小球均分赛事收缩学习，未验证前禁止以此新增单胆"),
        "note": "候选反馈；未证明命中率改善，不采用变盘桶或推断疲劳因果",
    }
    return candidate, diagnostic
