"""Bounded market repair graph and opt-in risk pilot; inference stays downstream."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
from typing import TypedDict
from uuid import uuid4

from domain.market_quality import assess_full_real_market, market_access_requires_verification
from domain.prediction_evidence import parse_time
from storage.revisions import RevisionRepository, digest

SCHEMA = "national_risk_three_market_langgraph_pilot_v1"
POLICY = {"schema": SCHEMA, "max_attempts_per_missing_market": 1,
          "deadline_seconds": 120, "kickoff_reserve_seconds": 60,
          "production_qualified": False, "probability_shift": 0,
          "resume_latest_capture": False}
MARKET_POLICY = {**POLICY, "schema": "shared_market_repair_v1",
                 "default_live_enabled": True, "durable_budget": True,
                 "max_full_refresh_attempts": 2}


class PilotState(TypedDict, total=False):
    snapshot: dict
    attempts: dict
    gate: dict
    stop: str
    pending: str
    trace: list
    context: dict
    review: dict


def _graph():
    from langgraph.graph import StateGraph, START, END
    return StateGraph, START, END


def _deadline(kickoff, clock):
    limit = time.monotonic()+POLICY["deadline_seconds"]
    start = clock()
    target = parse_time(kickoff)
    def check():
        if target is None:
            raise ValueError("pilot_missing_kickoff")
        if clock() >= target-timedelta(seconds=POLICY["kickoff_reserve_seconds"]):
            raise ValueError("pilot_kickoff_deadline")
        if time.monotonic() >= limit:
            raise ValueError("pilot_elapsed_deadline")
    return check, start.isoformat()


def _recorder(base_dir, entity, phase):
    repository = RevisionRepository(base_dir)
    run_id = uuid4().hex
    sources = ["domain/prematch_pilot.py", "collectors/okooo_pilot.py"]
    if phase == "market":
        sources.extend(["storage/market_repair_budget.py", "okooo_save_snapshot.py",
                        "runtime/okooo_access.py"])
    code_hash = digest({name: (Path(__file__).parents[1]/name).read_text() for name in sources})
    def record(event):
        body = {"policy": MARKET_POLICY if phase == "market" else POLICY,
                "run_id": run_id, "phase": phase, "code_hash": code_hash,
                "observed_at": datetime.now(timezone.utc).isoformat(), **event}
        return repository.append("prematch_pilot_event", str(entity), body)
    return record


def run_market_pilot(base_dir, snapshot, realtime, *, kickoff, capture=None, clock=None,
                     budget=None, budget_id=None):
    """After mandatory fresh capture, retry only missing markets once apiece."""
    from collectors.okooo_pilot import capture_market
    from runtime.okooo_access import OkoooAccessBlocked, assert_okooo_access_allowed
    from storage.market_repair_budget import MarketRepairBudget, MarketRepairLimit
    capture = capture or capture_market
    clock = clock or (lambda: datetime.now(timezone.utc))
    budget = budget or MarketRepairBudget(base_dir, {
        "kickoff": kickoff, **{k: (snapshot or {}).get(k) for k in (
            "match_id", "home_team", "away_team", "match_date")}},
        run_id=budget_id, clock=clock)
    local_check, started = _deadline(kickoff, clock)
    def check():
        local_check()
        return budget.check()
    StateGraph, START, END = _graph()
    record = _recorder(base_dir, (snapshot or {}).get("match_id", "unknown"), "market")
    original = deepcopy(snapshot or {})

    def assess(state):
        gate = assess_full_real_market(state["snapshot"])
        stop = state.get("stop", "")
        try:
            check()
        except ValueError as exc:
            stop = str(exc)
        access = realtime.get("okooo") or {}
        shared = budget.state()
        if not stop and shared.get("inflight"):
            stop = "pilot_market_repair_in_progress"
        if not stop and (access.get("verification_required") or any(
                market_access_requires_verification(state["snapshot"].get(k))
                for k in ("欧赔", "亚值", "大小球", "凯利"))):
            stop = "pilot_market_access_verification_required"
        if not stop and not access.get("refreshed"):
            stop = "pilot_initial_refresh_failed"
        if not stop and state["snapshot"].get("identity_verified") is not True:
            stop = "pilot_missing_verified_identity"
        attempts = budget.state()["attempts"]
        pending = next((k for k in gate["missing_markets"]
                        if not attempts.get(k)), "")
        if not stop and not gate["passed"] and not pending:
            stop = "pilot_market_budget_exhausted"
        if stop and stop not in ("pilot_initial_refresh_failed", "pilot_market_repair_in_progress",
                                 "okooo_site_access_blocked"):
            budget.stop(stop)
        ref = record({"node": "assess", "gate": gate, "stop": stop, "pending": pending,
                      "attempts": state["attempts"], "started_at": started})
        return {"gate": gate, "stop": stop, "pending": pending, "attempts": attempts,
                "trace": state["trace"]+[ref]}

    def repair(state):
        market = state["pending"]
        attempts = state["attempts"]
        merged = deepcopy(state["snapshot"])
        event = {"node": "repair", "market": market}
        stop = ""
        claimed = False
        try:
            check()
            assert_okooo_access_allowed(base_dir)
            budget.start_repair()
            budget.claim(market)
            claimed = True
            attempts = budget.state()["attempts"]
            fresh, path = capture(base_dir, merged, market, check_deadline=check)
            check()
            if market_access_requires_verification(fresh.get(market)):
                raise ValueError("pilot_market_access_verification_required")
            if (str(fresh.get("match_id")) != str(original.get("match_id"))
                    or any(fresh.get(k) != original.get(k) for k in (
                        "home_team", "away_team", "match_date", "identity_proof"))
                    or fresh.get("identity_verified") is not True):
                raise ValueError("pilot_market_identity_conflict")
            captured = parse_time(fresh.get("captured_at"))
            if not captured or not parse_time(started) <= captured <= clock():
                raise ValueError("pilot_market_capture_time_conflict")
            # Keep successful markets unchanged, including their genuine times.
            merged[market] = deepcopy(fresh.get(market) or {})
            if market == "欧赔":
                merged["胜平负赔率"] = deepcopy(merged[market])
            sources = merged.setdefault("pilot_market_sources", {})
            sources[market] = {"snapshot_path": path, "captured_at": fresh["captured_at"],
                               "evidence_record": fresh.get("evidence_record")}
            event.update(snapshot_path=path, captured_at=fresh["captured_at"],
                         evidence_record=fresh.get("evidence_record"))
        except OkoooAccessBlocked as exc:
            stop = "okooo_site_access_blocked"
            event.update(error=stop, access_block=exc.state)
        except MarketRepairLimit as exc:
            stop = str(exc)
            event["error"] = stop
        except (ValueError, OSError, RuntimeError) as exc:
            event["error"] = str(exc)
            if any(k in str(exc) for k in ("verification", "deadline", "identity", "capture_time",
                                          "budget_exhausted", "access_blocked", "repair_in_progress")):
                stop = str(exc)
                if stop != "pilot_market_repair_in_progress":
                    budget.stop(stop)
        finally:
            if claimed:
                budget.finish(market)
        ref = record(event)
        return {"snapshot": merged, "attempts": attempts, "stop": stop,
                "trace": state["trace"]+[ref]}

    graph = StateGraph(PilotState)
    graph.add_node("assess", assess)
    graph.add_node("repair", repair)
    graph.add_edge(START, "assess")
    graph.add_conditional_edges("assess", lambda s: END if (
        s["stop"] or s["gate"]["passed"] or not s["pending"]) else "repair")
    graph.add_edge("repair", "assess")
    state = graph.compile().invoke(
        {"snapshot": original, "attempts": budget.state()["attempts"], "trace": [], "stop": ""},
        {"recursion_limit": 12})
    # A combined immutable raw receipt is needed by the original feature replay.
    # Documents retain their own acquisition times; assembly time is separate.
    if state["snapshot"].get("pilot_market_sources") and not state["stop"]:
        import json
        from domain.evidence_records import record_market_capture
        root = Path(base_dir)/".okooo-scraper/runtime/prematch_pilot"/uuid4().hex
        root.mkdir(parents=True, exist_ok=True)
        path = root/"assembled.json"
        assembled = state["snapshot"]
        assembled["pilot_assembled_at"] = clock().isoformat()
        assembled["evidence_record"] = record_market_capture(base_dir, assembled, raw_uri=path)
        path.write_text(json.dumps(assembled, ensure_ascii=False, indent=2), encoding="utf-8")
        assembled["snapshot_path"] = str(path)
        state["gate"] = assess_full_real_market(assembled)
        try:
            check()
        except ValueError as exc:
            state["stop"] = str(exc)
            budget.stop(state["stop"])
        state["trace"].append(record({"node": "assembled_gate", "gate": state["gate"],
                                     "evidence_record": assembled["evidence_record"],
                                     "snapshot_path": str(path), "stop": state["stop"]}))
    audit = {"policy": MARKET_POLICY, "status": state["stop"] or (
        "complete" if state["gate"]["passed"] else "missing_markets"),
        "gate": state["gate"], "attempts": state["attempts"], "event_references": state["trace"],
        "budget_id": budget.run_id, "budget": budget.state()}
    return state["snapshot"], audit


def run_risk_pilot(base_dir, direction, projection, *, collect=None, clock=None):
    """Capture once, validate preserved native bytes, expose unknowns and protections."""
    from domain.prematch_information import collect as collect_context
    from domain.prematch_increment import validate_sources
    from domain.international_return import validate, observe, risk
    from domain.market_process import quote_panel
    from domain.market_review import build_market_review_snapshot
    collect = collect or collect_context
    clock = clock or (lambda: datetime.now(timezone.utc))
    target = direction["calculated"]["target"]
    check, _ = _deadline(target["kickoff"], clock)
    StateGraph, START, END = _graph()
    record = _recorder(base_dir, target["id"], "national_risk")

    def acquire(state):
        try:
            check()
            context = collect(base_dir, direction)
            check()
            return {"context": context, "stop": ""}
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
            return {"context": {"status": "partial", "errors": [str(exc)]}, "stop": str(exc)}

    def verify(state):
        context = state["context"]
        now = clock()
        stop = state.get("stop", "")
        review = {"policy": POLICY, "status": "unknown", "workload": "unknown",
                  "callups": "unknown", "travel": "unknown", "arrival": "unknown",
                  "rotation_motivation": "unknown", "probability_adjustment_applied": False}
        try:
            check()
            if stop or context.get("status") == "access_blocked":
                raise ValueError(stop or "pilot_national_access_blocked")
            validate_sources(context.get("sources") or [], context.get("evidence_directory", ""),
                             cutoff=now)
            validate(context, target)
            observation = observe(context, target, as_of=now.isoformat())
            snapshot = direction["inputs"]["snapshot"]
            panel, panel_errors = quote_panel(snapshot)
            review.update(status="verified" if observation["available"] else "unknown",
                          workload=observation["reason"], observation=observation,
                          risk=risk(projection, observation),
                          company_counts={k: len(v) for k, v in panel.items()},
                          market_crosscheck={
                              "status": "available" if not panel_errors else "partial",
                              "errors": panel_errors,
                              "multi_company_verified": all(len(v) >= 2 for v in panel.values()),
                              "kelly_status": "available" if (snapshot.get("凯利") or {}).get("final") else "unknown",
                              "market_review_snapshot": build_market_review_snapshot({"market_snapshot": snapshot}),
                              "effect_claim": False})
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
            review["error"] = str(exc)
        review["capture_reference"] = context.get("capture_reference")
        ref = record({"node": "verify_national_risk", "review": review})
        return {"review": review, "trace": [ref]}

    graph = StateGraph(PilotState)
    graph.add_node("collect", acquire)
    graph.add_node("verify", verify)
    graph.add_edge(START, "collect")
    graph.add_edge("collect", "verify")
    graph.add_edge("verify", END)
    state = graph.compile().invoke({}, {"recursion_limit": 5})
    return state["context"], {**state["review"], "event_references": state["trace"]}
