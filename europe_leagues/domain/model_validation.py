"""Measured model and lightweight-stage evidence from frozen prematch records."""

from collections import Counter, defaultdict
from math import isfinite

from domain.prediction_evidence import WINNERS, certified_evaluation_entries, metrics, probabilities


def _paired_summary(records):
    before = metrics([(a, y) for day, a, b, y in records])
    after = metrics([(b, y) for day, a, b, y in records])
    return {
        "sample_count": len(records), "before": before, "after": after,
        "nll_delta": round(after.get("nll", 0) - before.get("nll", 0), 6),
        "brier_delta": round(after.get("brier", 0) - before.get("brier", 0), 6),
    }


def _stage_validation(records, minimum_sample=30):
    days = sorted({row[0] for row in records})
    result = {**_paired_summary(records), "enabled": False, "reason": "insufficient_certified_evidence"}
    if len(records) < minimum_sample or len(days) < 3:
        return result
    boundary = days[max(1, int(len(days) * 0.6))]
    train = _paired_summary([row for row in records if row[0] < boundary])
    holdout = _paired_summary([row for row in records if row[0] >= boundary])
    folds = []
    for day in days:
        prior = _paired_summary([row for row in records if row[0] < day])
        if prior["sample_count"] < 10:
            continue
        validation = _paired_summary([row for row in records if row[0] == day])
        folds.append({
            "match_date": day, "training_cutoff_exclusive": day,
            "prior_sample_count": prior["sample_count"],
            "prior": prior, "validation": validation,
        })
    enabled = len(folds) >= 2 and all(
        part["sample_count"] >= 10 and part["nll_delta"] < 0 and part["brier_delta"] < 0
        for part in (train, holdout)
    ) and all(
        fold["prior"]["nll_delta"] < 0 and fold["prior"]["brier_delta"] < 0
        and fold["validation"]["nll_delta"] < 0 and fold["validation"]["brier_delta"] < 0
        for fold in folds
    )
    return {
        **result, "train": train, "holdout": holdout, "enabled": enabled,
        "reason": "certified_expanding_daily_improvement" if enabled else "no_stable_baseline_improvement",
        "holdout_start": boundary, "expanding_daily_folds": folds,
        "validation_method": "expanding_prior_dates_frozen_pairs",
    }


def build_model_evaluation(archive, *, before_date):
    """Prior dates only; unverified/replayed predictions never train stage gates."""
    models = defaultdict(lambda: defaultdict(list))
    pairs = defaultdict(lambda: defaultdict(list))
    stages = defaultdict(lambda: defaultdict(list))
    entries, excluded = certified_evaluation_entries(archive, before_date=before_date)
    exclusions = Counter(excluded)
    certified_count = 0
    for entry, version in entries:
        certified_count += 1
        league = str(entry.get("league") or "")
        day = str(entry["match_date"])
        actual = WINNERS.index(entry["actual_winner"])
        fusion = version.get("model_fusion_analysis")
        fusion = fusion if isinstance(fusion, dict) else {}
        model_predictions = version.get("model_predictions")
        candidates = dict(model_predictions) if isinstance(model_predictions, dict) else {}
        stage2 = fusion.get("stage2_market_fusion")
        stage2 = stage2 if isinstance(stage2, dict) else {}
        candidates.update(
            model_only=fusion.get("stage1_model_only"),
            market=stage2.get("market_probs"),
            market_fused=fusion.get("final"), final=version.get("final_probabilities"),
        )
        snapshot = version.get("market_snapshot")
        euro_block = snapshot.get("欧赔") if isinstance(snapshot, dict) else None
        euro = euro_block.get("final") if isinstance(euro_block, dict) else None
        euro = euro if isinstance(euro, dict) else {}
        if probabilities(candidates["market"]) is None:
            try:
                raw = [1.0 / float(euro[key]) for key in ("home", "draw", "away")]
                if all(isfinite(float(euro[key])) and float(euro[key]) > 1 for key in ("home", "draw", "away")):
                    candidates["market"] = dict(zip(("home_win", "draw", "away_win"), (p / sum(raw) for p in raw)))
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                pass
        market = probabilities(candidates["market"])
        for name, value in candidates.items():
            parsed = probabilities(value)
            if parsed is not None:
                models[league][name].append((parsed, actual))
                if market is not None and name != "market":
                    pairs[league][name].append((day, market, parsed, actual))
        audit = version.get("lightweight_adjustment_audit")
        stage_entries = audit.get("entries") if isinstance(audit, dict) else None
        for stage in stage_entries if isinstance(stage_entries, list) else []:
            if not isinstance(stage, dict) or not stage.get("stage"):
                exclusions["invalid_stage"] += 1
                continue
            before, candidate = probabilities(stage.get("before")), probabilities(stage.get("candidate"))
            if before is not None and candidate is not None:
                stages[league][str(stage["stage"])].append((day, before, candidate, actual))
    by_league = {}
    for league in set(models) | set(stages):
        by_league[league] = {
            "models": {name: metrics(rows) for name, rows in models[league].items()},
            "paired_market_baseline": {name: _paired_summary(rows) for name, rows in pairs[league].items()},
            "model_validation": {name: _stage_validation(rows) for name, rows in pairs[league].items()},
            "lightweight_stages": {name: _stage_validation(rows) for name, rows in stages[league].items()},
        }
    return {
        "source": "frozen_verified_prematch_measured", "cutoff_exclusive": before_date,
        "certified_sample_count": certified_count, "excluded_evidence": dict(exclusions),
        "by_league": by_league, "weight_changes_applied": False,
        "note": "子模型实测仅供验证；调权仍需按比赛日隔离的独立验收。",
    }
