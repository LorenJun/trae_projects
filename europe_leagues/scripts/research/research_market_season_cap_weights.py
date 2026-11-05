"""158统一季权重：仅依赖每次拟合的严格过去训练计数。"""
import math
import numpy as np

BUFFER = 25
WEIGHT_POLICY = "old_total_weight_cap_current_rows_plus25_when_current_present"


def weights(past):
    seasons = [r["season"] for r in past]
    assert all(s in ("2025", "2026") for s in seasons), "unsupported_training_season"
    old = seasons.count("2025")
    current = seasons.count("2026")
    old_weight = min(.25, (current+BUFFER)/old) if old and current else .25
    result = np.asarray([old_weight if s == "2025" else 1. for s in seasons])
    assert np.all(np.isfinite(result)) and np.all(result > 0)
    meta = {
        "policy": WEIGHT_POLICY, "buffer": BUFFER, "old_rows": old,
        "current_rows": current, "old_row_weight": old_weight,
        "old_total_weight": old*old_weight, "current_total_weight": float(current),
        "cap_active": bool(old and current and old_weight < .25)}
    return result, meta


def independent_weights(past):
    old = sum(r["season"] == "2025" for r in past)
    current = sum(r["season"] == "2026" for r in past)
    assert old+current == len(past), "unsupported_training_season"
    value = .25
    if old > 0 and current > 0 and old*.25 > current+25:
        value = (current+25)/old
    result = [value if r["season"] == "2025" else 1. for r in past]
    assert all(math.isfinite(w) and w > 0 for w in result)
    return result, {
        "policy": WEIGHT_POLICY, "buffer": 25, "old_rows": old, "current_rows": current,
        "old_row_weight": value, "old_total_weight": math.fsum(w for r, w in zip(past, result)
                                                               if r["season"] == "2025"),
        "current_total_weight": float(current),
        "cap_active": bool(old and current and value < .25)}
