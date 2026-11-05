"""Research-only deferred direction arbitration; production ledger stays unchanged.

Candidates are compared before one authoritative direction is committed. This is
an untrained policy experiment, not prospective authorization or independent votes.
"""
from copy import deepcopy

from domain.adjustment_ledger import AdjustmentLedger, OUTCOME_KEYS


class CandidateArbitrationLedger(AdjustmentLedger):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.candidates = {}
        self.sealed = False
        self.arbitration = {}

    def apply(self, **kw):
        proposed = self._normalize(kw["candidate"])
        target = self._top(proposed)
        if self.sealed or target == self._top(self.current):
            return super().apply(**kw)
        eligible = (kw.get("allow_flip", True)
                    and kw.get("allowed_flip_target") in (None, target)
                    and kw["source_group"] not in self._applied_sources)
        if eligible:
            self.candidates[kw["source_group"]] = {
                **deepcopy(kw), "kind": "probability", "target": target,
            }
        result, entry = super().apply(**{**kw, "candidate": self.current})
        entry.update(candidate=self._rounded(proposed), top_candidate=target,
                     reason="candidate_deferred" if eligible else "candidate_not_authorized")
        return result, entry

    def arbitrate_decision(self, **kw):
        target = kw["candidate_top"]
        if self.sealed or target == self.decision_top:
            return super().arbitrate_decision(**kw)
        eligible = target in OUTCOME_KEYS and kw["source_group"] not in self._applied_sources
        if eligible:
            self.candidates[kw["source_group"]] = {
                **deepcopy(kw), "kind": "decision", "target": target,
            }
        result, entry = super().arbitrate_decision(
            **{**kw, "candidate_top": self.decision_top})
        entry.update(top_candidate=target,
                     reason="candidate_deferred" if eligible else "candidate_not_authorized")
        return result, entry

    def finalize_candidates(self, *, locked=False):
        if self.sealed:
            raise ValueError("candidate_arbitration_already_finalized")
        self.sealed = True
        compared, eligible = [], []
        baseline_margin = self.current[self.decision_top] - max(
            v for k, v in self.current.items() if k != self.decision_top)
        for source, item in sorted(self.candidates.items()):
            reason = "eligible"
            if locked:
                reason = "experience_gate_locked"
            elif source in self._applied_sources:
                reason = "duplicate_source"
            probe = AdjustmentLedger.from_snapshot(self.snapshot(exact=True))
            params = {k: v for k, v in item.items() if k not in ("kind", "target")}
            if item["kind"] == "decision":
                _, entry = probe.arbitrate_decision(**params)
                # A qualified final league rule has already checked proximity and
                # market support. Earlier generic decisions receive no such priority.
                priority = int(item["stage"] == "final_draw_proximity_decision")
                margin = self.current[item["target"]] - max(
                    v for k, v in self.current.items() if k != item["target"])
            else:
                _, entry = probe.apply(**params)
                priority = 0
                margin = probe.current[item["target"]] - max(
                    v for k, v in probe.current.items() if k != item["target"])
            if reason == "eligible" and not entry["accepted"]:
                reason = entry["reason"]
            if reason == "eligible" and not priority and margin <= baseline_margin:
                reason = "weaker_than_retained_direction"
            compared.append({
                "stage": item["stage"], "source_group": source,
                "target": item["target"], "kind": item["kind"],
                "independent": item.get("independent", True),
                "evidence": list(item.get("evidence") or []),
                "reason": reason, "margin": margin, "policy_priority": priority,
                "budget_probe": entry,
            })
            if reason == "eligible":
                eligible.append((priority, margin, source, item, params))
        chosen = max(eligible, key=lambda row: row[:3]) if eligible else None
        commitment = None
        if chosen:
            item, params = chosen[-2:]
            if item["kind"] == "decision":
                _, commitment = super().arbitrate_decision(**params)
            else:
                _, commitment = super().apply(**params)
        self.arbitration = {
            "evaluation_only": True, "locked": bool(locked),
            "policy": "qualified_final_rule_then_projected_margin_v1",
            "candidate_count": len(compared), "candidates": compared,
            "commitment": commitment, "final_decision": self.decision_top,
            "note": "Shared inputs are not independent votes; source deduplication is retained.",
        }
        return dict(self.current), self.decision_top, deepcopy(self.arbitration)
