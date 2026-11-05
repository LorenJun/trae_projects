"""League-specific score bucket projections."""

from __future__ import annotations

from typing import Any, Dict, Optional


CHAMPIONS_LEAGUE_CODE = "champions_league"
CHAMPIONS_LEAGUE_SCORE_BUCKET_SCHEME = "ucl_total_goals_v1"


def classify_total_goals_bucket(total_goals: int) -> str:
    """Map a completed score's total goals to the stable reporting bucket."""
    if total_goals <= 1:
        return "0-1"
    if total_goals <= 3:
        return "2-3"
    return "4+"


def _parse_total_bucket_key(raw_key: Any) -> Optional[int]:
    text = str(raw_key or "").strip()
    if text.endswith("+"):
        text = text[:-1]
    try:
        value = int(text)
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def build_score_bucket(league_code: str, total_goals: Any) -> Dict[str, Any]:
    """Aggregate the existing score distribution into UCL total-goal ranges."""
    if str(league_code or "").strip() != CHAMPIONS_LEAGUE_CODE:
        return {}
    source = total_goals if isinstance(total_goals, dict) else {}
    raw_buckets = source.get("buckets") if isinstance(source.get("buckets"), dict) else {}
    if not source.get("available") or not raw_buckets:
        return {
            "available": False,
            "scheme": CHAMPIONS_LEAGUE_SCORE_BUCKET_SCHEME,
            "reason": "missing_total_goals_distribution",
        }

    aggregated = {"0-1": 0.0, "2-3": 0.0, "4+": 0.0}
    for raw_key, raw_probability in raw_buckets.items():
        total = _parse_total_bucket_key(raw_key)
        if total is None:
            continue
        try:
            probability = max(0.0, float(raw_probability))
        except (TypeError, ValueError):
            continue
        aggregated[classify_total_goals_bucket(total)] += probability

    mass = sum(aggregated.values())
    if mass <= 0:
        return {
            "available": False,
            "scheme": CHAMPIONS_LEAGUE_SCORE_BUCKET_SCHEME,
            "reason": "empty_total_goals_distribution",
        }
    normalized = {key: value / mass for key, value in aggregated.items()}
    prediction, probability = max(normalized.items(), key=lambda item: item[1])
    return {
        "available": True,
        "scheme": CHAMPIONS_LEAGUE_SCORE_BUCKET_SCHEME,
        "metric": "total_goals_range",
        "prediction": prediction,
        "label": f"{prediction}球",
        "probability": round(probability, 6),
        "buckets": {key: round(value, 6) for key, value in normalized.items()},
        "source": "total_goals.buckets",
    }
