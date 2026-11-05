"""Leakage-safe calibration for three-way outcome probabilities."""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Tuple


OUTCOME_KEYS = ("home_win", "draw", "away_win")
ACTUAL_TO_KEY = {
    "home": "home_win",
    "draw": "draw",
    "away": "away_win",
    "home_win": "home_win",
    "away_win": "away_win",
}


def _normalize_probabilities(probabilities: Any) -> Optional[Dict[str, float]]:
    if not isinstance(probabilities, dict):
        return None
    aliases = {
        "home_win": ("home_win", "home"),
        "draw": ("draw",),
        "away_win": ("away_win", "away"),
    }
    values: Dict[str, float] = {}
    for key, candidates in aliases.items():
        value = next((probabilities.get(name) for name in candidates if name in probabilities), None)
        try:
            resolved = max(0.0, float(value))
        except (TypeError, ValueError):
            return None
        if not math.isfinite(resolved):
            return None
        values[key] = resolved
    total = sum(values.values())
    if total <= 0.0:
        return None
    return {key: value / total for key, value in values.items()}


def apply_temperature(probabilities: Any, temperature: float) -> Optional[Dict[str, float]]:
    normalized = _normalize_probabilities(probabilities)
    if normalized is None or not math.isfinite(temperature) or temperature <= 0.0:
        return None
    exponent = 1.0 / temperature
    powered = {key: max(value, 1e-15) ** exponent for key, value in normalized.items()}
    total = sum(powered.values())
    return {key: value / total for key, value in powered.items()}


def calibration_objective(records: Iterable[Dict[str, Any]], temperature: float) -> float:
    losses: List[float] = []
    for record in records:
        actual_key = ACTUAL_TO_KEY.get(str(record.get("actual") or "").strip())
        calibrated = apply_temperature(record.get("probabilities"), temperature)
        if actual_key is None or calibrated is None:
            continue
        nll = -math.log(max(calibrated[actual_key], 1e-15))
        brier = sum(
            (calibrated[key] - (1.0 if key == actual_key else 0.0)) ** 2
            for key in OUTCOME_KEYS
        )
        losses.append(nll + 0.20 * brier)
    if not losses:
        return math.inf
    return sum(losses) / len(losses) + 0.02 * math.log(temperature) ** 2


def fit_temperature(
    records: Iterable[Dict[str, Any]],
    *,
    lower: float = 0.55,
    upper: float = 1.25,
) -> Optional[float]:
    usable = [
        record
        for record in records
        if ACTUAL_TO_KEY.get(str(record.get("actual") or "").strip()) is not None
        and _normalize_probabilities(record.get("probabilities")) is not None
    ]
    if not usable:
        return None

    left = float(lower)
    right = float(upper)
    ratio = (math.sqrt(5.0) - 1.0) / 2.0
    x1 = right - ratio * (right - left)
    x2 = left + ratio * (right - left)
    f1 = calibration_objective(usable, x1)
    f2 = calibration_objective(usable, x2)
    for _ in range(48):
        if f1 <= f2:
            right, x2, f2 = x2, x1, f1
            x1 = right - ratio * (right - left)
            f1 = calibration_objective(usable, x1)
        else:
            left, x1, f1 = x1, x2, f2
            x2 = left + ratio * (right - left)
            f2 = calibration_objective(usable, x2)

    candidates = (lower, upper, (left + right) / 2.0)
    return float(min(candidates, key=lambda value: calibration_objective(usable, value)))


def apply_top1_confidence(
    probabilities: Any,
    target_confidence: float,
    *,
    margin: float = 0.001,
    upper: float = 0.85,
) -> Optional[Dict[str, float]]:
    """Change only Top1 confidence while preserving its direction and the other-side ratio."""
    normalized = _normalize_probabilities(probabilities)
    if normalized is None:
        return None
    try:
        requested = float(target_confidence)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(requested):
        return None

    top_key = max(OUTCOME_KEYS, key=lambda key: normalized[key])
    other_total = 1.0 - normalized[top_key]
    if other_total <= 1e-15:
        return dict(normalized)
    other_ratios = {
        key: normalized[key] / other_total
        for key in OUTCOME_KEYS
        if key != top_key
    }
    max_ratio = max(other_ratios.values())
    preserve_floor = (max_ratio + float(margin)) / (1.0 + max_ratio)
    resolved = min(float(upper), max(preserve_floor, requested))
    calibrated = {
        key: resolved if key == top_key else (1.0 - resolved) * other_ratios[key]
        for key in OUTCOME_KEYS
    }
    return _normalize_probabilities(calibrated)


def top1_calibration_objective(records: Iterable[Dict[str, Any]], confidence: float) -> float:
    losses: List[float] = []
    for record in records:
        actual_key = ACTUAL_TO_KEY.get(str(record.get("actual") or "").strip())
        calibrated = apply_top1_confidence(record.get("top1_probabilities"), confidence)
        if actual_key is None or calibrated is None:
            continue
        nll = -math.log(max(calibrated[actual_key], 1e-15))
        brier = sum(
            (calibrated[key] - (1.0 if key == actual_key else 0.0)) ** 2
            for key in OUTCOME_KEYS
        )
        losses.append(nll + 0.20 * brier)
    return sum(losses) / len(losses) if losses else math.inf


def fit_top1_confidence(
    records: Iterable[Dict[str, Any]],
    *,
    lower: float = 0.34,
    upper: float = 0.85,
) -> Optional[float]:
    usable = [
        record
        for record in records
        if ACTUAL_TO_KEY.get(str(record.get("actual") or "").strip()) is not None
        and _normalize_probabilities(record.get("top1_probabilities")) is not None
    ]
    if not usable:
        return None

    left = float(lower)
    right = float(upper)
    ratio = (math.sqrt(5.0) - 1.0) / 2.0
    x1 = right - ratio * (right - left)
    x2 = left + ratio * (right - left)
    f1 = top1_calibration_objective(usable, x1)
    f2 = top1_calibration_objective(usable, x2)
    for _ in range(48):
        if f1 <= f2:
            right, x2, f2 = x2, x1, f1
            x1 = right - ratio * (right - left)
            f1 = top1_calibration_objective(usable, x1)
        else:
            left, x1, f1 = x1, x2, f2
            x2 = left + ratio * (right - left)
            f2 = top1_calibration_objective(usable, x2)
    candidates = (lower, upper, (left + right) / 2.0)
    return float(min(candidates, key=lambda value: top1_calibration_objective(usable, value)))


def _top1_bucket(probability: float) -> str:
    lower = min(0.8, max(0.3, math.floor(float(probability) * 10.0) / 10.0))
    return f"{lower:.1f}-{lower + 0.1:.1f}"


def _top1_regime(top_key: str, guard_reason: str) -> str:
    special_reasons = {
        "ligue1_strong_draw_guard",
        "ligue1_near_tie_away_to_draw",
        "ligue1_mature_home_reversal",
        "ligue1_home_reversal_shadow_x2",
    }
    reason = str(guard_reason or "").strip()
    if reason in special_reasons:
        return reason
    return f"ordinary_{top_key}"


def _top1_record_dimensions(record: Dict[str, Any]) -> Optional[Dict[str, str]]:
    probabilities = _normalize_probabilities(record.get("top1_probabilities"))
    if probabilities is None:
        return None
    top_key = max(OUTCOME_KEYS, key=lambda key: probabilities[key])
    return {
        "top_key": top_key,
        "bucket": _top1_bucket(probabilities[top_key]),
        "depth": str(record.get("handicap_depth_bucket") or "unknown").strip() or "unknown",
        "regime": _top1_regime(top_key, str(record.get("guard_reason") or "")),
    }


def _fit_top1_groups(
    records: List[Dict[str, Any]],
    key_builder,
) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for record in records:
        dimensions = _top1_record_dimensions(record)
        if dimensions is None:
            continue
        for key in key_builder(dimensions):
            grouped.setdefault(key, []).append(record)
    summaries: Dict[str, Dict[str, Any]] = {}
    for key, group in grouped.items():
        confidence = fit_top1_confidence(group)
        if confidence is not None:
            summaries[key] = {
                "confidence": round(float(confidence), 6),
                "sample_count": len(group),
            }
    return summaries


def build_walk_forward_top1_calibration(
    history: Iterable[Dict[str, Any]],
    *,
    league: str,
    trained_until: str,
    global_min_samples: int = 24,
    league_min_samples: int = 10,
    shrinkage_strength: float = 30.0,
    evidence_strength: float = 5.0,
    max_adjustment: float = 0.25,
    high_confidence_upward_guard: float = 0.60,
) -> Optional[Dict[str, Any]]:
    records = [
        record
        for record in history
        if ACTUAL_TO_KEY.get(str(record.get("actual") or "").strip()) is not None
        and _normalize_probabilities(record.get("top1_probabilities")) is not None
    ]
    if len(records) < int(global_min_samples):
        return None
    league_records = [record for record in records if str(record.get("league") or "") == league]
    global_groups = _fit_top1_groups(
        records,
        lambda dim: (
            "all",
            f"bucket:{dim['bucket']}",
            f"direction:{dim['top_key']}|bucket:{dim['bucket']}",
            f"direction:{dim['top_key']}|bucket:{dim['bucket']}|depth:{dim['depth']}",
        ),
    )
    league_groups = _fit_top1_groups(
        league_records,
        lambda dim: (
            f"direction:{dim['top_key']}",
            f"direction:{dim['top_key']}|depth:{dim['depth']}",
            f"regime:{dim['regime']}",
        ),
    )
    return {
        "source": "walk_forward_top1_hierarchical",
        "league": str(league or ""),
        "trained_until": str(trained_until or ""),
        "global_sample_count": len(records),
        "league_sample_count": len(league_records),
        "global_min_samples": int(global_min_samples),
        "league_min_samples": int(league_min_samples),
        "shrinkage_strength": float(shrinkage_strength),
        "evidence_strength": float(evidence_strength),
        "max_adjustment": float(max_adjustment),
        "high_confidence_upward_guard": float(high_confidence_upward_guard),
        "global_groups": global_groups,
        "league_groups": league_groups,
    }


def build_top1_calibration_from_archive(
    archive: Any,
    *,
    league: str,
    match_date: str,
) -> Optional[Dict[str, Any]]:
    """Build a cutoff-safe model from completed, previously archived predictions."""
    cutoff = str(match_date or "").strip()[:10]
    if not isinstance(archive, dict) or not cutoff:
        return None

    history: List[Dict[str, Any]] = []
    from domain.prediction_evidence import certified_evaluation_entries

    entries, _ = certified_evaluation_entries(archive, before_date=cutoff)
    for entry, version in entries:
        full_prediction = version
        record_date = str(
            entry.get("match_date") or full_prediction.get("match_date") or ""
        ).strip()[:10]
        actual = str(
            entry.get("actual_winner") or full_prediction.get("actual_winner") or ""
        ).strip()
        if not record_date or record_date >= cutoff or actual not in ACTUAL_TO_KEY:
            continue
        analysis_context = (
            full_prediction.get("analysis_context")
            if isinstance(full_prediction.get("analysis_context"), dict)
            else {}
        )
        market_context = (
            analysis_context.get("market_context")
            if isinstance(analysis_context.get("market_context"), dict)
            else {}
        )
        runtime = (
            full_prediction.get("realtime")
            if isinstance(full_prediction.get("realtime"), dict)
            else {}
        )
        context_applied = (
            runtime.get("context_applied")
            if isinstance(runtime.get("context_applied"), dict)
            else {}
        )
        top1_diagnostic = (
            version.get("top1_confidence_calibration")
            if isinstance(version.get("top1_confidence_calibration"), dict)
            else {}
        )
        outcome_diagnostic = (
            version.get("outcome_probability_calibration")
            if isinstance(version.get("outcome_probability_calibration"), dict)
            else {}
        )
        direction_guard = (
            version.get("league_final_direction_guard")
            if isinstance(version.get("league_final_direction_guard"), dict)
            else {}
        )
        execution = version.get("execution_provenance") or {}
        stages = execution.get("stages") if isinstance(execution, dict) else {}
        stages = stages if isinstance(stages, dict) else {}
        temperature_entry = outcome_diagnostic.get("adjustment_ledger") or {}
        probability_candidates = (
            ("top1_before", top1_diagnostic.get("before")),
            ("temperature_execution", (stages or {}).get("temperature_calibration")),
            ("temperature_ledger_after", temperature_entry.get("after")
             if isinstance(temperature_entry, dict) else None),
        )
        probability_source = ""
        probabilities = None
        for candidate_source, candidate in probability_candidates:
            if _normalize_probabilities(candidate) is not None:
                probability_source = candidate_source
                probabilities = candidate
                break
        if probabilities is None:
            continue
        history.append({
            "league": str(entry.get("league") or full_prediction.get("league_code") or ""),
            "match_date": record_date,
            "top1_probabilities": probabilities,
            "actual": actual,
            "guard_reason": str(
                top1_diagnostic.get("guard_reason")
                or direction_guard.get("reason")
                or ""
            ),
            "handicap_depth_bucket": str(
                top1_diagnostic.get("handicap_depth_bucket")
                or direction_guard.get("handicap_depth_bucket")
                or market_context.get("handicap_depth_bucket")
                or full_prediction.get("handicap_depth_bucket")
                or entry.get("handicap_depth_bucket")
                or ""
            ),
            "probability_source": probability_source,
        })

    if not history:
        return None
    trained_until = max(str(record["match_date"]) for record in history)
    model = build_walk_forward_top1_calibration(
        history,
        league=league,
        trained_until=trained_until,
    )
    if isinstance(model, dict):
        model["source"] = "prediction_archive_cutoff_top1_hierarchical"
        model["cutoff_date"] = cutoff
        model["evidence_scope"] = "frozen_verified_prematch_full_market"
        source_counts: Dict[str, int] = {}
        for record in history:
            source = str(record.get("probability_source") or "unknown")
            source_counts[source] = source_counts.get(source, 0) + 1
        model["probability_source_counts"] = source_counts
    return model


def _logit(value: float) -> float:
    bounded = min(1.0 - 1e-9, max(1e-9, float(value)))
    return math.log(bounded / (1.0 - bounded))


def _sigmoid(value: float) -> float:
    return 1.0 / (1.0 + math.exp(-float(value)))


def apply_walk_forward_top1_calibration(
    probabilities: Any,
    model: Any,
    *,
    league: str,
    guard_reason: str = "",
    handicap_depth_bucket: str = "",
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    normalized = _normalize_probabilities(probabilities) or {}
    diag: Dict[str, Any] = {
        "applied": False,
        "reason": "invalid_probabilities" if not normalized else "missing_model",
    }
    if not normalized:
        return normalized, diag

    top_key = max(OUTCOME_KEYS, key=lambda key: normalized[key])
    bucket = _top1_bucket(normalized[top_key])
    depth = str(handicap_depth_bucket or "unknown").strip() or "unknown"
    regime = _top1_regime(top_key, guard_reason)
    diag.update({
        "pipeline_stage": "after_temperature_and_final_direction_guard",
        "league": str(league or ""),
        "regime": regime,
        "guard_reason": str(guard_reason or ""),
        "handicap_depth_bucket": depth,
        "before": dict(normalized),
        "after": dict(normalized),
        "argmax_preserved": True,
    })
    if not isinstance(model, dict):
        return normalized, diag
    from storage.frozen_inputs import snapshot_state
    frozen = snapshot_state()
    if frozen is not None:
        from storage.revisions import digest
        expected = ((frozen.get("manifest") or {}).get("parameters") or {}).get(
            "top1_confidence_calibration")
        if expected is None or digest(expected) != digest(model):
            diag["reason"] = "unregistered_top1_calibration"
            return normalized, diag

    global_groups = model.get("global_groups") if isinstance(model.get("global_groups"), dict) else {}
    league_groups = model.get("league_groups") if isinstance(model.get("league_groups"), dict) else {}
    global_min = int(model.get("global_min_samples") or 12)
    league_min = int(model.get("league_min_samples") or 8)

    global_candidates = (
        f"direction:{top_key}|bucket:{bucket}|depth:{depth}",
        f"direction:{top_key}|bucket:{bucket}",
        f"bucket:{bucket}",
        "all",
    )
    global_key = next(
        (
            key for key in global_candidates
            if isinstance(global_groups.get(key), dict)
            and int(global_groups[key].get("sample_count") or 0) >= global_min
        ),
        "",
    )
    if not global_key:
        diag["reason"] = "insufficient_global_samples"
        return normalized, diag

    global_summary = global_groups[global_key]
    target = float(global_summary["confidence"])
    source = "walk_forward_global_top1"
    league_key = ""
    league_summary: Optional[Dict[str, Any]] = None
    for candidate in (
        f"regime:{regime}",
        f"direction:{top_key}|depth:{depth}",
        f"direction:{top_key}",
    ):
        summary = league_groups.get(candidate)
        if isinstance(summary, dict) and int(summary.get("sample_count") or 0) >= league_min:
            league_key = candidate
            league_summary = summary
            break
    if league_summary is not None:
        league_count = int(league_summary.get("sample_count") or 0)
        weight = league_count / (league_count + float(model.get("shrinkage_strength") or 20.0))
        target = _sigmoid(
            _logit(target)
            + weight * (_logit(float(league_summary["confidence"])) - _logit(target))
        )
        source = "walk_forward_league_regime_shrinkage"

    before_confidence = float(normalized[top_key])
    evidence_count = int((league_summary or global_summary).get("sample_count") or 0)
    evidence_strength = max(0.0, float(model.get("evidence_strength") or 5.0))
    evidence_weight = (
        evidence_count / (evidence_count + evidence_strength)
        if evidence_strength > 0.0
        else 1.0
    )
    evidence_target = before_confidence + evidence_weight * (target - before_confidence)
    max_adjustment = max(0.0, float(model.get("max_adjustment") or 0.25))
    bounded_target = min(
        before_confidence + max_adjustment,
        max(before_confidence - max_adjustment, evidence_target),
    )
    high_confidence_guard = float(model.get("high_confidence_upward_guard") or 0.60)
    upward_guard_applied = bool(
        before_confidence >= high_confidence_guard
        and bounded_target > before_confidence
    )
    if upward_guard_applied:
        bounded_target = before_confidence
    calibrated = apply_top1_confidence(normalized, bounded_target)
    if calibrated is None:
        diag["reason"] = "calibration_failed"
        return normalized, diag
    after_top = max(OUTCOME_KEYS, key=lambda key: calibrated[key])
    diag.update({
        "applied": True,
        "reason": "applied",
        "source": source,
        "pipeline_stage": "after_temperature_and_final_direction_guard",
        "league": str(league or ""),
        "regime": regime,
        "guard_reason": str(guard_reason or ""),
        "handicap_depth_bucket": depth,
        "global_group": global_key,
        "global_group_sample_count": int(global_summary.get("sample_count") or 0),
        "global_confidence": float(global_summary["confidence"]),
        "league_group": league_key,
        "league_group_sample_count": int((league_summary or {}).get("sample_count") or 0),
        "league_confidence": (
            float(league_summary["confidence"]) if league_summary is not None else None
        ),
        "raw_group_target_confidence": round(float(target), 6),
        "evidence_weight": round(float(evidence_weight), 6),
        "max_adjustment": round(float(max_adjustment), 6),
        "high_confidence_upward_guard": round(float(high_confidence_guard), 6),
        "upward_guard_applied": upward_guard_applied,
        "target_confidence": round(float(bounded_target), 6),
        "trained_until": str(model.get("trained_until") or ""),
        "before": dict(normalized),
        "after": dict(calibrated),
        "argmax_preserved": after_top == top_key,
    })
    return calibrated, diag


def build_walk_forward_calibration(
    history: Iterable[Dict[str, Any]],
    *,
    league: str,
    fallback_temperature: float,
    trained_until: str,
    shrinkage_strength: float = 40.0,
) -> Dict[str, Any]:
    records = list(history)
    league_records = [record for record in records if str(record.get("league") or "") == league]
    global_temperature = fit_temperature(records)
    league_temperature = fit_temperature(league_records)
    fallback = float(fallback_temperature)

    if global_temperature is None:
        return {
            "temperature": fallback,
            "source": "fixed_policy_fallback",
            "sample_count": 0,
            "global_sample_count": 0,
            "trained_until": "",
        }

    if league_temperature is None:
        temperature = global_temperature
        source = "walk_forward_global"
    elif len(league_records) < int(shrinkage_strength):
        weight = len(league_records) / (len(league_records) + float(shrinkage_strength))
        temperature = math.exp(
            weight * math.log(league_temperature)
            + (1.0 - weight) * math.log(global_temperature)
        )
        source = "walk_forward_league_global_shrinkage"
    else:
        temperature = league_temperature
        source = "walk_forward_league"

    return {
        "temperature": round(float(temperature), 6),
        "source": source,
        "sample_count": len(league_records),
        "global_sample_count": len(records),
        "trained_until": str(trained_until or ""),
        "league_temperature": round(float(league_temperature), 6) if league_temperature is not None else None,
        "global_temperature": round(float(global_temperature), 6),
        "shrinkage_strength": float(shrinkage_strength),
    }


class WalkForwardCalibrationState:
    """Commits outcomes only when advancing to a strictly later match date."""

    def __init__(self) -> None:
        self.history: List[Dict[str, Any]] = []
        self._pending: List[Dict[str, Any]] = []
        self._active_date = ""
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._top1_cache: Dict[str, Optional[Dict[str, Any]]] = {}

    def begin_date(self, match_date: str) -> None:
        resolved_date = str(match_date or "").strip()
        if not resolved_date:
            raise ValueError("match_date is required")
        if resolved_date == self._active_date:
            return
        if self._active_date and resolved_date < self._active_date:
            raise ValueError("walk-forward dates must be non-decreasing")
        self.history.extend(self._pending)
        self._pending = []
        self._cache = {}
        self._top1_cache = {}
        self._active_date = resolved_date

    def calibration_for(self, league: str, *, fallback_temperature: float) -> Optional[Dict[str, Any]]:
        if not self.history:
            return None
        if league not in self._cache:
            trained_until = max(str(record.get("match_date") or "") for record in self.history)
            self._cache[league] = build_walk_forward_calibration(
                self.history,
                league=league,
                fallback_temperature=fallback_temperature,
                trained_until=trained_until,
            )
        return dict(self._cache[league])

    def top1_calibration_for(self, league: str) -> Optional[Dict[str, Any]]:
        if not self.history:
            return None
        if league not in self._top1_cache:
            trained_until = max(str(record.get("match_date") or "") for record in self.history)
            self._top1_cache[league] = build_walk_forward_top1_calibration(
                self.history,
                league=league,
                trained_until=trained_until,
            )
        model = self._top1_cache[league]
        return dict(model) if isinstance(model, dict) else None

    def record(
        self,
        *,
        league: str,
        match_date: str,
        probabilities: Dict[str, Any],
        actual: str,
        top1_probabilities: Optional[Dict[str, Any]] = None,
        guard_reason: str = "",
        handicap_depth_bucket: str = "",
    ) -> None:
        if str(match_date or "").strip() != self._active_date:
            raise ValueError("record date must equal the active prediction date")
        self._pending.append({
            "league": str(league or ""),
            "match_date": self._active_date,
            "probabilities": dict(probabilities or {}),
            "top1_probabilities": dict(top1_probabilities or probabilities or {}),
            "actual": str(actual or ""),
            "guard_reason": str(guard_reason or ""),
            "handicap_depth_bucket": str(handicap_depth_bucket or ""),
        })
