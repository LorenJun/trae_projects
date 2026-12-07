"""Score admitted immutable decisions separately from prospective increment arms."""
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path

from domain.freeze_evaluation import evaluate_queue
from domain.prematch_freeze import FREEZE_DIR
from domain.prediction_evidence import BEIJING, parse_time
from domain.selection_decision import sha, verified
from storage.revisions import RevisionRepository

SCHEMA = "decision_freeze_scoring_v1"


def result_qualification(score_period):
    """Keep provider-final scores observable without treating them as proven 90-minute facts."""
    if score_period == "provider_unspecified":
        return {
            "score_period": score_period,
            "formal_result_write_eligible": False,
            "reason": "90minute_score_period_unproven",
        }
    if score_period == "normaltime":
        return {
            "score_period": score_period, "normal_time_proven": True,
            "formal_result_write_eligible": False,
            "reason": "sot_schedule_admission_required",
        }
    raise ValueError("unsupported_result_score_period")


def frozen_target(repository, record):
    """Native result keys come from frozen inference, never a team-name lookup."""
    provenance = record["input_binding"]["provenance"]
    target = provenance.get("target")
    linked = provenance.get("reference")
    if linked:
        from domain.league_trial_delivery import receipt
        row = receipt(repository, linked, "league_market_inference_receipt")
        payload = row["payload"]
        if (payload["calculated"]["target"] != target
                or payload["inputs"]["snapshot"] != record["snapshot"]
                or parse_time(payload["inputs"]["as_of"]) != parse_time(provenance["inference_as_of"])
                or parse_time(row["recorded_at"]) > parse_time(record["frozen_at"])):
            raise ValueError("frozen_native_input_conflict")
    if not isinstance(target, dict) or any(not target.get(k) for k in (
            "id", "league", "season", "date", "kickoff", "home_id", "away_id")):
        raise ValueError("native_result_binding_missing")
    kickoff = parse_time(record["kickoff"])
    if (parse_time(target["kickoff"]) != kickoff or target["league"] != record["match"]["league"]
            or target["date"] != kickoff.astimezone(BEIJING).date().isoformat()):
        raise ValueError("frozen_native_identity_conflict")
    return target


def score_decision(record, fact, target, *, as_of):
    """Score only saved probabilities and choices, with the provider's score period."""
    kickoff = parse_time(record["kickoff"])
    if (str(fact["native_event_id"]) != target["id"].split(":")[-1]
            or fact["league"] != target["league"]
            or str(fact["native_season"]) != str(target["season"]).split("-")[0]
            or parse_time(fact["kickoff"]) != kickoff
            or [str(fact["teams"][s]["team_id"]) for s in ("home", "away")] !=
               [str(target["home_id"]), str(target["away_id"])]
            or not parse_time(record["frozen_at"]) < kickoff < parse_time(as_of)):
        raise ValueError("result_identity_or_time_conflict")
    if fact["status"] != "finished":
        return None
    h, a = fact["score"]["home"], fact["score"]["away"]
    if any(type(v) is not int or v < 0 for v in (h, a)):
        raise ValueError("result_score_invalid")
    label = 0 if h > a else 1 if h == a else 2
    values = record["probabilities"]
    decision = record["decision"]
    if decision["result"].get(decision["probability_source"]) != values:
        raise ValueError("frozen_probability_projection_conflict")
    if isinstance(values, dict):
        keys = next((ks for ks in (("home_win", "draw", "away_win"), ("主胜", "平局", "客胜"))
                     if all(k in values for k in ks)), None)
        if keys is None:
            raise ValueError("frozen_probability_keys_invalid")
        values = [values[k] for k in keys]
    if (not isinstance(values, list) or len(values) != 3 or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
            or not 0 <= v <= 1 for v in values) or abs(sum(values)-1) > 1e-9):
        raise ValueError("frozen_probabilities_invalid")
    selection = verified(record["decision"]["result"])["policy"]
    ranking = sorted(range(3), key=lambda i: values[i], reverse=True)
    codes = selection["selection_codes"]
    score_period = fact.get("score_period", "provider_unspecified")
    return {"label": label, "score_period": score_period,
            "result_qualification": result_qualification(score_period),
            "metrics": {"nll": -math.log(max(values[label], 1e-15)),
                        "brier": sum((p-int(i == label))**2 for i, p in enumerate(values)),
                        "hit": int(ranking[0] == label), "top2": int(label in ranking[:2]),
                        "coverage": int(("3", "1", "0")[label] in codes), "cost": len(codes)}}


def resolve_result(repository, target, *, as_of):
    """Validate native raw results or the existing audited single-source history."""
    from domain.fotmob_runtime import resolve_batch, reference
    from domain.prematch_increment import validate_sources
    online = [r for r in repository.history("prematch_information_result", target["id"])
              if parse_time(r["recorded_at"]) <= parse_time(as_of)]
    if online:
        row = online[-1]
        evidence = row["payload"]
        if not all((evidence.get("source") or {}).get(k) for k in ("captured_at", "raw_file", "sha256")):
            raise ValueError("result_raw_source_missing")
        if not (parse_time(target["kickoff"]) < parse_time(evidence["source"]["captured_at"])
                <= parse_time(row["recorded_at"]) <= parse_time(as_of)):
            raise ValueError("result_source_time_conflict")
        validate_sources([evidence["source"]], evidence["evidence_directory"],
                         cutoff=parse_time(as_of))
        if evidence.get("result_parser"):
            import gzip
            from domain.fotmob_history import page, fixtures
            from domain.prematch_information import match_result, RESULT_PARSER
            if evidence["result_parser"] != RESULT_PARSER:
                raise ValueError("result_parser_version_unknown")
            validate_sources([evidence["inventory_source"]], evidence["evidence_directory"],
                             cutoff=parse_time(as_of))
            inventory_raw = gzip.decompress((Path(evidence["evidence_directory"])/
                evidence["inventory_source"]["raw_file"]).read_bytes())
            inventory = [f for f in fixtures(inventory_raw, target["league"],
                         str(target["season"]).split("-")[0])
                         if f["native_event_id"] == target["id"].split(":")[-1]]
            if inventory != [evidence["inventory_fact"]]:
                raise ValueError("result_inventory_raw_recomputation_conflict")
            raw = gzip.decompress((Path(evidence["evidence_directory"])/
                                   evidence["source"]["raw_file"]).read_bytes())
            parsed = match_result(page(raw), evidence["inventory_fact"])
            if parsed != evidence["fact"] or parsed["score_period"] != evidence["score_period"]:
                raise ValueError("result_period_raw_recomputation_conflict")
        elif evidence["fact"].get("score_period", "provider_unspecified") != "provider_unspecified":
            raise ValueError("result_period_raw_evidence_missing")
        return reference(row), evidence["fact"]
    season = str(target["season"]).split("-")[0]
    history = repository.history("fotmob_history_batch", target["league"]+":"+season)
    available = [r for r in history if parse_time(r["recorded_at"]) <= parse_time(as_of)]
    if not available:
        return None
    ref = reference(available[-1])
    _, _, facts = resolve_batch(repository, ref, league=target["league"], season=season, as_of=as_of)
    matches = [f for f in facts if str(f["native_event_id"]) == target["id"].split(":")[-1]]
    if len(matches) > 1:
        raise ValueError("duplicate_native_result")
    return (ref, matches[0]) if matches else None


def review(base_dir, *, protocol_name, minimum_minutes, maximum_minutes,
           freeze_dir=None, refresh_results=False, as_of=None, persist=True):
    """Rebuild current denominators; corrections append revisions, never extra matches."""
    if not protocol_name or not math.isfinite(minimum_minutes) or not math.isfinite(maximum_minutes):
        raise ValueError("freeze_evaluation_protocol_invalid")
    evaluate_queue([], minimum_minutes=minimum_minutes, maximum_minutes=maximum_minutes)
    clock = as_of or datetime.now(timezone.utc).isoformat()
    repository = RevisionRepository(base_dir)
    root = Path(freeze_dir) if freeze_dir is not None else Path(base_dir)/FREEZE_DIR
    groups, rows, targets = {}, [], {}
    for path in sorted(root.rglob("*.json")):
        try:
            record = json.loads(path.read_text())
            # Preliminary admission protects all further nested accesses.
            admission = evaluate_queue([record], minimum_minutes=minimum_minutes,
                                       maximum_minutes=maximum_minutes)["records"][0]
            row = {**admission, "path": str(path), "status": "rejected"}
            rows.append(row)
            if not admission["eligible"]:
                continue
            decision = record["decision"]
            selection = verified(decision["result"])
            version = sha({"authorization": (decision.get("candidate_trial_refs") or {}).get("authorization"),
                           "model_version": decision["result"].get("model_version"),
                           "logic": decision["decision_code_sha256"],
                           "selection_logic": selection.get("logic_sha256"),
                           "disposition": decision["disposition"]})
            cohort = sha([record["match"]["league"], protocol_name,
                          [minimum_minutes, maximum_minutes], version])
            row.update(cohort=cohort, decision_model_version=version)
            groups.setdefault(cohort, []).append((record, row))
        except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
            if not rows or rows[-1].get("path") != str(path):
                rows.append({"path": str(path), "eligible": False, "errors": [], "status": "rejected"})
            rows[-1].update(eligible=False, errors=rows[-1]["errors"]+[str(exc)])
    for cohort, entries in groups.items():
        admitted = evaluate_queue([r for r, _ in entries], minimum_minutes=minimum_minutes,
                                  maximum_minutes=maximum_minutes)
        for (record, row), admission in zip(entries, admitted["records"]):
            row.update(admission)
            if not row["eligible"]:
                continue
            try:
                if parse_time(record["frozen_at"]) > parse_time(clock):
                    raise ValueError("freeze_not_yet_observed")
                target = frozen_target(repository, record)
                targets[row["path"]] = target
                row.update(status="waiting", target=target["id"])
            except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
                row.update(status="scoring_rejected", scoring_error=str(exc))
        native_counts = Counter(row.get("target") for _, row in entries if row["status"] == "waiting")
        for _, row in entries:
            if row["status"] == "waiting" and native_counts[row["target"]] > 1:
                row.update(status="rejected", eligible=False,
                           errors=row["errors"]+["duplicate_native_target_requires_preregistered_selection"])
                targets.pop(row["path"], None)
    refresh_error = None
    if refresh_results:
        from domain.prematch_information import capture_results
        try:
            capture_results(base_dir, [{"payload": {"target": t}} for t in targets.values()])
        except (ValueError, KeyError, TypeError, OSError) as exc:
            refresh_error = str(exc)
        finally:
            if as_of is None:
                clock = datetime.now(timezone.utc).isoformat()
    cohorts = {}
    for cohort, entries in groups.items():
        scored_metrics = []
        for record, row in entries:
            if row["status"] != "waiting" or parse_time(clock) <= parse_time(record["kickoff"]):
                continue
            try:
                target = targets[row["path"]]
                resolved = resolve_result(repository, target, as_of=clock)
                if resolved is None:
                    continue
                ref, fact = resolved
                score = score_decision(record, fact, target, as_of=clock)
                if score is None:
                    continue
                body = {"schema": SCHEMA, "protocol_name": protocol_name, "cohort": cohort,
                        "decision_model_version": row["decision_model_version"],
                        "target": target, "decision_sha256": record["decision_sha256"],
                        "freeze_sha256": sha(record), "result_reference": ref,
                        "result_fact": fact, **score, "production_qualified": False}
                if persist:
                    row["score_reference"] = repository.append(
                        "prematch_decision_scored", sha([cohort, target["id"]]), body)
                row.update(status="scored", **score)
            except (ValueError, KeyError, TypeError, AttributeError, OSError, EOFError) as exc:
                row.update(status="scoring_rejected", scoring_error=str(exc))
        for _, row in entries:
            if row["status"] == "scored":
                scored_metrics.append(row["metrics"])
        cohorts[cohort] = {"league": entries[0][0]["match"]["league"],
                          "decision_model_version": entries[0][1]["decision_model_version"],
                          "status_counts": dict(Counter(row["status"] for _, row in entries)),
                          "scored_n": len(scored_metrics),
                          "mean_metrics": {k: sum(m[k] for m in scored_metrics)/len(scored_metrics)
                                           for k in scored_metrics[0]} if scored_metrics else None}
    qualification_counts = Counter(
        r["result_qualification"]["reason"] for r in rows if r.get("result_qualification"))
    result = {"schema": SCHEMA, "evaluated_at": clock, "protocol_name": protocol_name,
              "window_minutes": [minimum_minutes, maximum_minutes], "total": len(rows),
              "eligible": sum(r["eligible"] for r in rows),
              "status_counts": dict(Counter(r["status"] for r in rows)),
              "scored_n": sum(r["status"] == "scored" for r in rows), "records": rows,
              "cohorts": cohorts, "refresh_error": refresh_error,
              "result_qualification_counts": dict(qualification_counts),
              "formal_result_write_eligible_n": sum(
                  bool((r.get("result_qualification") or {}).get("formal_result_write_eligible"))
                  for r in rows),
              "production_qualified": False, "accuracy_improvement_claimed": False}
    if persist:
        from storage._jsonio import atomic_write_json
        atomic_write_json(Path(base_dir)/".okooo-scraper/runtime/decision_freeze_validation"/
                          (sha([protocol_name, minimum_minutes, maximum_minutes])+".json"), result)
    return result
