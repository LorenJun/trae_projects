"""Auditable arbitration for posterior 1X2 probability adjustments."""

from __future__ import annotations

from copy import deepcopy
import math
from typing import Any, Dict, Iterable, List, Optional, Tuple


OUTCOME_KEYS = ("home_win", "draw", "away_win")


class AdjustmentLedger:
    """Apply posterior stages with source deduplication and a global mass budget."""

    def __init__(self, baseline: Dict[str, Any], *, migration_budget: float = 0.10):
        self.baseline = self._normalize(baseline)
        self.current = dict(self.baseline)
        self.migration_budget = max(0.0, float(migration_budget))
        self.migration_used = 0.0
        self.entries: List[Dict[str, Any]] = []
        self._applied_sources: set[str] = set()
        self._flip_target: Optional[str] = None
        self.decision_top = self._top(self.baseline)
        self._decision_override = False

    @staticmethod
    def _normalize(probabilities: Dict[str, Any]) -> Dict[str, float]:
        values = {key: max(0.0, float((probabilities or {}).get(key) or 0.0)) for key in OUTCOME_KEYS}
        total = sum(values.values())
        if total <= 0:
            return {key: 0.0 for key in OUTCOME_KEYS}
        return {key: value / total for key, value in values.items()}

    @staticmethod
    def _top(probabilities: Dict[str, float]) -> str:
        return max(OUTCOME_KEYS, key=lambda key: float(probabilities.get(key) or 0.0))

    @staticmethod
    def _migration(before: Dict[str, float], after: Dict[str, float]) -> float:
        return sum(max(0.0, float(after[key]) - float(before[key])) for key in OUTCOME_KEYS)

    @staticmethod
    def _rounded(probabilities: Dict[str, float]) -> Dict[str, float]:
        return {key: round(float(probabilities.get(key) or 0.0), 6) for key in OUTCOME_KEYS}

    def apply(
        self,
        *,
        stage: str,
        candidate: Dict[str, Any],
        source_group: str,
        evidence: Optional[Iterable[str]] = None,
        independent: bool = True,
        allow_flip: bool = True,
        allowed_flip_target: Optional[str] = None,
    ) -> Tuple[Dict[str, float], Dict[str, Any]]:
        before = dict(self.current)
        proposed = self._normalize(candidate)
        source = str(source_group or stage).strip() or stage
        evidence_items = list(dict.fromkeys(str(item).strip() for item in (evidence or []) if str(item).strip()))
        attempted_migration = self._migration(before, proposed)
        before_top = self._top(before)
        before_decision = self.decision_top
        proposed_top = self._top(proposed)
        reason = "applied"
        accepted = attempted_migration > 1e-12

        if accepted and source in self._applied_sources:
            accepted = False
            reason = "duplicate_source"
        elif accepted and proposed_top != before_top:
            if not allow_flip:
                accepted = False
                reason = "flip_not_authorized"
            elif self._flip_target is not None and proposed_top != self._flip_target:
                accepted = False
                reason = "second_flip_blocked"

        applied = dict(before)
        previous_global_migration = self._migration(self.baseline, before)
        applied_migration = 0.0
        budget_limited = False
        if accepted:
            proposed_global_migration = self._migration(self.baseline, proposed)
            if proposed_global_migration > self.migration_budget + 1e-12:
                scale = self.migration_budget / proposed_global_migration if proposed_global_migration > 0 else 0.0
                applied = self._normalize({
                    key: self.baseline[key] + (proposed[key] - self.baseline[key]) * scale
                    for key in OUTCOME_KEYS
                })
                budget_limited = True
                reason = "applied_with_budget_cap"
            else:
                applied = proposed

        if accepted and self._top(applied) != before_top:
            if self._flip_target is not None and self._top(applied) != self._flip_target:
                accepted = False
                applied = before
                reason = "budget_projected_second_flip_blocked"
            elif (not allow_flip or (allowed_flip_target is not None
                                   and self._top(applied) != allowed_flip_target)):
                accepted = False
                applied = before
                reason = "budget_projected_flip_not_authorized"

        if accepted:
            new_global_migration = self._migration(self.baseline, applied)
            applied_migration = new_global_migration - previous_global_migration
            self.migration_used = new_global_migration
            self.current = applied
            self._applied_sources.add(source)
            applied_top = self._top(applied)
            if applied_top != before_top and self._flip_target is None:
                self._flip_target = applied_top
            if not self._decision_override:
                self.decision_top = applied_top

        entry = {
            "stage": str(stage),
            "source_group": source,
            "independent": bool(independent),
            "evidence": evidence_items,
            "accepted": bool(accepted),
            "reason": reason if attempted_migration > 1e-12 else "no_change",
            "before": self._rounded(before),
            "candidate": self._rounded(proposed),
            "after": self._rounded(self.current),
            "attempted_migration": round(attempted_migration, 6),
            "net_contribution": round(applied_migration, 6),
            "budget_limited": budget_limited,
            "top_before": before_decision,
            "top_candidate": proposed_top,
            "top_after": self.decision_top,
            "probability_top_before": before_top,
            "probability_top_after": self._top(self.current),
        }
        self.entries.append(entry)
        return dict(self.current), entry

    def arbitrate_decision(
        self,
        *,
        stage: str,
        candidate_top: str,
        source_group: str,
        evidence: Optional[Iterable[str]] = None,
        independent: bool = True,
    ) -> Tuple[str, Dict[str, Any]]:
        requested = str(candidate_top or "").strip()
        source = str(source_group or stage).strip() or stage
        evidence_items = list(dict.fromkeys(str(item).strip() for item in (evidence or []) if str(item).strip()))
        accepted = bool(requested and requested != self.decision_top)
        reason = "applied" if accepted else "no_change"
        # 方向与概率可以分别输出，但改判不能以零成本跨过概率预算。
        # 计算把该方向提升为数值首选所需的最小质量迁移，不伪造输出概率。
        decision_cost = 0.0
        if requested in OUTCOME_KEYS:
            anchor = self.current[requested]
            target = anchor
            rivals = sorted((v for k, v in self.current.items() if k != requested), reverse=True)
            active = []
            for value in rivals:
                if value <= target:
                    break
                active.append(value)
                target = (anchor + sum(active)) / (len(active) + 1)
            decision_cost = target - anchor
        if requested not in OUTCOME_KEYS:
            accepted = False
            reason = "invalid_outcome"
        elif accepted and source in self._applied_sources:
            accepted = False
            reason = "duplicate_source"
        elif accepted and self._flip_target is not None and requested != self._flip_target:
            accepted = False
            reason = "second_flip_blocked"
        elif accepted and decision_cost > max(0.0, self.migration_budget - self.migration_used) + 1e-12:
            accepted = False
            reason = "decision_migration_budget_exceeded"

        before_top = self.decision_top
        if accepted:
            self.decision_top = requested
            self._decision_override = True
            self._applied_sources.add(source)
            if self._flip_target is None:
                self._flip_target = requested
        entry = {
            "stage": str(stage),
            "source_group": source,
            "independent": bool(independent),
            "evidence": evidence_items,
            "accepted": bool(accepted),
            "reason": reason,
            "before": self._rounded(self.current),
            "candidate": self._rounded(self.current),
            "after": self._rounded(self.current),
            "attempted_migration": round(decision_cost, 6),
            "net_contribution": 0.0,
            "budget_limited": False,
            "top_before": before_top,
            "top_candidate": requested,
            "top_after": self.decision_top,
            "decision_only": True,
        }
        self.entries.append(entry)
        return self.decision_top, entry

    @classmethod
    def from_snapshot(cls, snapshot: Dict[str, Any]) -> "AdjustmentLedger":
        """Restore upstream arbitration; reject malformed or inconsistent evidence."""
        def distribution(raw):
            values = {key: float(raw[key]) for key in OUTCOME_KEYS}
            if any(not math.isfinite(v) or v < 0 for v in values.values()) \
                    or abs(sum(values.values()) - 1) > 3e-6:
                raise ValueError("invalid_ledger_distribution")
            return cls._normalize(values)

        baseline, current = distribution(snapshot["baseline"]), distribution(snapshot["final"])
        budget, used = float(snapshot["migration_budget"]), float(snapshot["migration_used"])
        if not all(math.isfinite(v) and v >= 0 for v in (budget, used)) \
                or used > budget + 3e-6 or abs(cls._migration(baseline, current) - used) > 3e-6:
            raise ValueError("invalid_ledger_budget")
        ledger = cls(baseline, migration_budget=budget)
        sources, flip, decision = set(), None, cls._top(baseline)
        previous = baseline
        entries = deepcopy(snapshot["entries"])
        for entry in entries:
            before, after = distribution(entry["before"]), distribution(entry["after"])
            if any(abs(before[k] - previous[k]) > 3e-6 for k in OUTCOME_KEYS):
                raise ValueError("broken_ledger_entry_chain")
            if entry["top_before"] != decision:
                raise ValueError("broken_ledger_decision_chain")
            if entry.get("decision_only") and any(abs(before[k] - after[k]) > 3e-6
                                                  for k in OUTCOME_KEYS):
                raise ValueError("decision_only_ledger_changed_mass")
            if entry["accepted"]:
                source = entry["source_group"]
                if not source or source in sources:
                    raise ValueError("duplicate_ledger_source")
                sources.add(source)
                next_decision = entry["top_after"]
                if next_decision not in OUTCOME_KEYS:
                    raise ValueError("invalid_ledger_decision")
                expected = (entry["top_candidate"] if entry.get("decision_only")
                            else decision if ledger._decision_override else cls._top(after))
                if next_decision != expected:
                    raise ValueError("inconsistent_ledger_decision")
                if entry.get("decision_only"):
                    ledger._decision_override = True
                elif cls._top(before) != cls._top(after):
                    if flip and flip != cls._top(after):
                        raise ValueError("invalid_ledger_second_flip")
                    flip = flip or cls._top(after)
                if entry["top_before"] != next_decision:
                    if flip and flip != next_decision:
                        raise ValueError("invalid_ledger_second_flip")
                    flip = flip or next_decision
                decision = next_decision
            else:
                if any(abs(before[k] - after[k]) > 3e-6 for k in OUTCOME_KEYS):
                    raise ValueError("rejected_ledger_entry_changed_mass")
                if entry["top_after"] != decision:
                    raise ValueError("rejected_ledger_decision_changed")
            previous = after
        if any(abs(previous[k] - current[k]) > 3e-6 for k in OUTCOME_KEYS) \
                or decision != snapshot["final_decision"] \
                or (flip or "") != snapshot["flip_target"] \
                or int(bool(flip)) != snapshot["flip_count"]:
            raise ValueError("inconsistent_ledger_state")
        ledger.current, ledger.migration_used = current, cls._migration(baseline, current)
        ledger.entries, ledger._applied_sources = entries, sources
        ledger._flip_target, ledger.decision_top = flip, decision
        return ledger

    def snapshot(self, *, exact: bool = False) -> Dict[str, Any]:
        pack = dict if exact else self._rounded
        return {
            "baseline": pack(self.baseline),
            "final": pack(self.current),
            "final_decision": self.decision_top,
            "migration_budget": round(self.migration_budget, 6),
            "migration_used": round(self.migration_used, 6),
            "remaining_budget": round(max(0.0, self.migration_budget - self.migration_used), 6),
            "flip_count": 1 if self._flip_target else 0,
            "flip_target": self._flip_target or "",
            "stages_applied": [entry["stage"] for entry in self.entries if entry["accepted"]],
            "entries": deepcopy(self.entries),
        }
