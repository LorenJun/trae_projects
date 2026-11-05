"""Pure 1X2 de-vig methods for the R0 market prior; no I/O and no fitted state."""
import math
from typing import Callable, Dict, Sequence, List


def _inverse(odds: Sequence[float]) -> List[float]:
    if len(odds) < 2 or not all(math.isfinite(o) and o > 1 for o in odds):
        raise ValueError(f"invalid decimal odds: {odds}")
    return [1/o for o in odds]


def _bisect(f: Callable[[float], float], lo: float, hi: float) -> float:
    # f is monotone on [lo, hi] with a sign change; 200 halvings reach float precision.
    flo = f(lo)
    for _ in range(200):
        mid = (lo+hi)/2
        if (f(mid) > 0) == (flo > 0):
            lo, flo = mid, f(mid)
        else:
            hi = mid
    return (lo+hi)/2


def proportional(odds: Sequence[float]) -> List[float]:
    q = _inverse(odds)
    s = sum(q)
    return [v/s for v in q]


def power(odds: Sequence[float]) -> List[float]:
    """Solve sum(q_i ** k) = 1; longshots absorb more margin than favourites."""
    q = _inverse(odds)
    if abs(sum(q)-1) < 1e-15:
        return q
    lo, hi = (1.0, 50.0) if sum(q) > 1 else (1e-6, 1.0)
    k = _bisect(lambda k: sum(v**k for v in q)-1, lo, hi)
    p = [v**k for v in q]
    s = sum(p)
    return [v/s for v in p]


def shin(odds: Sequence[float]) -> List[float]:
    """Shin (1993) insider-share model, solved for z in [0, 1)."""
    q = _inverse(odds)
    s = sum(q)
    if s <= 1:
        return proportional(odds)

    def probs(z):
        return [(math.sqrt(z*z+4*(1-z)*v*v/s)-z)/(2*(1-z)) for v in q]

    z = _bisect(lambda z: sum(probs(z))-1, 0.0, 0.999)
    p = probs(z)
    t = sum(p)
    return [v/t for v in p]


METHODS: Dict[str, Callable[[Sequence[float]], List[float]]] = {
    "proportional": proportional, "power": power, "shin": shin}


def devig(odds: Sequence[float], method: str = "power") -> List[float]:
    if method not in METHODS:
        raise ValueError(f"unknown de-vig method: {method}")
    return METHODS[method](odds)
