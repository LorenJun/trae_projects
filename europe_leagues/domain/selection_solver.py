"""Enumerate the seven nonempty 1X2 sets under explicit cover constraints."""
from dataclasses import dataclass
from itertools import combinations
from typing import Tuple

LABELS = ("主胜", "平局", "客胜")


@dataclass(frozen=True)
class SelectionConstraints:
    minimum_count: int
    mandatory_labels: Tuple[str, ...]
    ranking: Tuple[str, ...]
    maximum_count: int = 3


def enumerate_selections(constraints: SelectionConstraints):
    """Return legal sets in canonical 3/1/0 order for policy and ticket allocation."""
    mandatory = set(constraints.mandatory_labels)
    ranking = tuple(dict.fromkeys((*constraints.ranking, *LABELS)))
    if (not mandatory.issubset(LABELS) or set(ranking) != set(LABELS)
            or not 1 <= constraints.minimum_count <= constraints.maximum_count <= 3):
        return {"status": "constraint_conflict", "selections": [],
                "reason": "invalid_selection_constraints", "feasible_count": 0}
    feasible = [
        set(candidate)
        for size in range(constraints.minimum_count, constraints.maximum_count + 1)
        for candidate in combinations(LABELS, size)
        if mandatory.issubset(candidate)
    ]
    if not feasible:
        return {"status": "constraint_conflict", "selections": [],
                "reason": "mandatory_covers_exceed_budget", "feasible_count": 0}
    return {"status": "complete", "candidates": [
        [label for label in LABELS if label in selected] for selected in feasible],
        "feasible_count": len(feasible)}


def solve_selection(constraints: SelectionConstraints):
    """Never relax a mandatory direction or increase the caller's budget."""
    enumerated = enumerate_selections(constraints)
    if enumerated["status"] != "complete":
        return enumerated
    ranking = tuple(dict.fromkeys((*constraints.ranking, *LABELS)))
    chosen = min(enumerated["candidates"], key=lambda selected: (
        len(selected), tuple(label not in selected for label in ranking)))
    return {"status": "complete",
            "selections": [label for label in ranking if label in chosen],
            "reason": "minimum_feasible_set_by_ranking",
            "feasible_count": enumerated["feasible_count"]}
