"""Audit new completed cohort files as filesystem events arrive; never restart workers."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import select
import sys
import time

ROOT = Path("/Users/bytedance/trae_projects/europe_leagues")
BASE = Path("/tmp/draw_optimization_full_20261029")
sys.path.insert(0, "/tmp")
from summarize_draw_optimization_20261029 import measure, changes, dated_audit, compact
from domain.adjustment_ledger import AdjustmentLedger

STATE = BASE/"incremental_audit.json"
state = json.loads(STATE.read_text()) if STATE.exists() else {"cohorts": {}}
plan = json.loads((BASE/"plan.json").read_text())
deadline = time.monotonic() + 45
baseline = {}
for league in plan["leagues"]:
    with gzip.open(BASE/"baseline"/f"latest_{league}.json.gz", "rt") as stream:
        baseline[league] = compact(json.load(stream)["matches"])


def inspect():
    for arm in plan["arms"]:
        for league in plan["leagues"]:
            key = arm+"/"+league
            path = BASE/arm/f"latest_{league}.json.gz"
            if key in state["cohorts"] or not path.exists():
                continue
            try:
                raw = path.read_bytes()
                data = json.loads(gzip.decompress(raw))
            except (EOFError, OSError, json.JSONDecodeError):
                continue
            assert not data["failures"] and all(data["checks"].values())
            assert data["source_hashes"] == plan["source_hashes"]
            rows = data["matches"]
            assert {r["record"]["match_id"] for r in rows} == {
                r["record"]["match_id"] for r in baseline[league]}
            for row in rows:
                if not row["record"]["after_gate"]["passed"]:
                    continue
                a = row["arms"]["after"]
                ctx = a["context_audit"]
                assert a["formal"]["prediction"] == a["core"]["main_prediction"]
                assert not a["formal"]["persisted"]["enabled"]
                ledger = AdjustmentLedger.from_snapshot(ctx["adjustment_ledger"])
                assert ledger.migration_used <= ledger.migration_budget+3e-6
                assert ctx["adjustment_ledger"]["flip_count"] <= 1
                for name in ("conditional_outcome", "attack_defense_evidence", "historical_ratings"):
                    dated_audit(ctx.get(name), row["record"]["date"])
                if arm.startswith("without_model_"):
                    assert arm.removeprefix("without_model_") not in ctx["fusion_component_audit"]["active_components"]
                if arm.startswith("without_source_"):
                    assert not any(
                        e["accepted"] and e["source_group"] == arm.removeprefix("without_source_")
                        for e in ctx["adjustment_ledger"]["entries"])
            current = measure(rows)
            prior = measure(baseline[league])
            modified = changes(baseline[league], rows)
            result = {
                "file_sha256": hashlib.sha256(raw).hexdigest(),
                "audit_passed": True, "metrics": current,
                "net_hits": current["hits"]-prior["hits"],
                "draw_hits_delta": current["draw_hits"]-prior["draw_hits"],
                "draw_false_positives_delta": current["draw_false_positives"]-prior["draw_false_positives"],
                "nll_delta": current["nll"]-prior["nll"],
                "changes": len(modified),
                "rescued": sum(r["correct_after"] and not r["correct_before"] for r in modified),
                "harmed": sum(r["correct_before"] and not r["correct_after"] for r in modified),
            }
            state["cohorts"][key] = result
            print("AUDITED", key, json.dumps({
                k: result[k] for k in ("net_hits", "draw_hits_delta", "draw_false_positives_delta",
                                      "nll_delta", "changes", "rescued", "harmed")}), flush=True)
            STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2))


queue = select.kqueue()
try:
    fds = [os.open(BASE/arm, os.O_RDONLY) for arm in plan["arms"]]
    try:
        events = [select.kevent(fd, filter=select.KQ_FILTER_VNODE,
                               flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                               fflags=select.KQ_NOTE_WRITE) for fd in fds]
        queue.control(events, 0, 0)
        inspect()
        while time.monotonic() < deadline and len(state["cohorts"]) < len(plan["arms"])*len(plan["leagues"]):
            received = queue.control(None, len(fds), max(0, deadline-time.monotonic()))
            if received:
                inspect()
    finally:
        for fd in fds:
            os.close(fd)
finally:
    queue.close()
print("AUDITED_COHORTS", len(state["cohorts"]), "/", len(plan["arms"])*len(plan["leagues"]), flush=True)
