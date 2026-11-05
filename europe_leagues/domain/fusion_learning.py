"""Fit and validate conditional fusion weights using frozen prior-date forecasts."""

import math

from domain.prediction_evidence import WINNERS, certified_evaluation_entries, probabilities

KEYS = ("home_win", "draw", "away_win")
FAMILIES = {
    "goal_distribution": ("poisson", "dixon_coles", "xg", "bayesian"),
    "ratings": ("elo", "glicko"),
    "handwritten_features": ("logistic_regression", "random_forest", "expert"),
}


def family_records(records, prior):
    """Group shared inputs; the Poisson-derived Bayesian vote belongs to goals."""
    groups = {family: tuple(n for n in names if prior.get(n, 0) > 0)
              for family, names in FAMILIES.items()}
    weights = {family: sum(prior[n] for n in names) for family, names in groups.items()
               if names}
    if set(prior) != {n for names in groups.values() for n in names}:
        raise ValueError("unknown_fusion_family_component")
    grouped = [{**r, "models": {
        family: [sum(prior[n] * r["models"][n][i] for n in groups[family])/mass
                 for i in range(3)] for family, mass in weights.items()}} for r in records]
    return grouped, weights, groups


def fit_family_weights(records, prior):
    """Learn only three outer masses, retaining within-family component ratios."""
    grouped, masses, groups = family_records(records, prior)
    fitted = fit_convex_weights(grouped, masses)
    return {n: fitted[family] * prior[n]/masses[family]
            for family in masses for n in groups[family]}


def mixture(weights, models):
    return [sum(weights[name] * models[name][i] for name in weights) for i in range(3)]


def fit_convex_weights(records, prior):
    """Regularized simplex fit; ensemble is expanded before fitting, never a feature."""
    if not records:
        return dict(prior)
    names = tuple(prior)
    weights = dict(prior)
    for step in range(160):
        gradient = {name: 0.0 for name in names}
        for record in records:
            p = mixture(weights, record["models"])
            actual = record["actual"]
            for name in names:
                feature = record["models"][name]
                gradient[name] += -feature[actual] / max(p[actual], 1e-12) + 0.4 * sum(
                    (p[i] - int(i == actual)) * feature[i] for i in range(3)
                )
        rate = 0.15 / math.sqrt(1.0 + step / 20.0)
        for name in names:
            g = gradient[name] / len(records) + 0.20 * (weights[name] - prior[name])
            weights[name] *= math.exp(max(-20.0, min(20.0, -rate * g)))
        total = sum(weights.values())
        weights = {name: value / total for name, value in weights.items()}
    # Fixed shrinkage protects sparse correlated forecasts; no sample-optimal sweep.
    return {name: 0.5 * prior[name] + 0.5 * weights[name] for name in names}


def paired_quality(rows):
    """Candidate-minus-baseline losses, clustered by date; direction must not regress."""
    if not rows:
        return {"sample_count": 0, "passed": False}
    daily = {}
    nll_delta = brier_delta = hits_delta = 0.0
    for day, before, after, actual in rows:
        dn = math.log(max(before[actual], 1e-12)) - math.log(max(after[actual], 1e-12))
        db = sum((after[i] - int(i == actual)) ** 2 -
                 (before[i] - int(i == actual)) ** 2 for i in range(3))
        dh = int(max(range(3), key=after.__getitem__) == actual) - int(
            max(range(3), key=before.__getitem__) == actual)
        nll_delta += dn
        brier_delta += db
        hits_delta += dh
        daily.setdefault(day, []).append(dn)
    n = len(rows)
    means = [sum(values) / len(values) for values in daily.values()]
    # Cluster sandwich standard error for the per-match mean (unequal day sizes).
    centred = [sum(values) - len(values) * nll_delta / n for values in daily.values()]
    se = math.sqrt(len(daily) / (len(daily) - 1) * sum(x*x for x in centred)) / n if len(daily) > 1 else math.inf
    upper = nll_delta / n + 1.96 * se
    return {
        "sample_count": n, "date_count": len(means),
        "nll_delta": nll_delta / n, "brier_delta": brier_delta / n,
        "top1_hits_delta": int(hits_delta), "nll_delta_95_upper": upper,
        "passed": len(daily) >= 5 and upper < 0 and brier_delta < 0 and hits_delta >= 0,
    }


def load_fusion_records(archive, league, cutoff, names):
    entries, excluded = certified_evaluation_entries(archive, before_date=cutoff)
    records = []
    for entry, version in entries:
        if entry.get("league") != league:
            continue
        raw_models = version.get("model_predictions")
        fusion = version.get("model_fusion_analysis")
        if not isinstance(raw_models, dict) or not isinstance(fusion, dict):
            continue
        models = {name: probabilities(raw_models.get(name)) for name in names}
        baseline = probabilities(fusion.get("stage1_model_only"))
        stage2 = fusion.get("stage2_market_fusion") or {}
        market = probabilities(stage2.get("market_probs")) if isinstance(stage2, dict) else None
        if baseline is None or market is None or any(value is None for value in models.values()):
            continue
        records.append({
            "date": entry["match_date"], "models": models,
            "baseline": baseline, "market": market,
            "actual": WINNERS.index(entry["actual_winner"]),
        })
    return sorted(records, key=lambda row: row["date"]), excluded


def validated_fusion_weights(archive, *, league, cutoff, base_weights):
    """Expanding day folds authorize a refit; current/same-day outcomes never enter."""
    prior = {name: weight for name, weight in base_weights.items() if name != "ensemble" and weight > 0}
    # Legacy ensemble is an average of eight base components. Flatten its prior mass.
    inner = [name for name in prior if name != "expert"]
    for name in inner:
        prior[name] += base_weights.get("ensemble", 0.0) / len(inner)
    total = sum(prior.values())
    prior = {name: value / total for name, value in prior.items()}
    records, exclusions = load_fusion_records(archive, league, cutoff, prior)
    diag = {
        "enabled": False, "reason": "insufficient_certified_fusion_pairs",
        "sample_count": len(records), "cutoff_exclusive": cutoff,
        "training_method": "three_family_regularized_convex_nll_brier_expanding_dates",
        "excluded_evidence": exclusions, "minimum_training_samples": 60,
        "minimum_validation_samples": 30, "ensemble_is_independent_feature": False,
        "families": {k: list(v) for k, v in FAMILIES.items()},
        "within_family_ratios_frozen": True,
    }
    if len(records) < 90:
        return None, diag
    rows, market_rows, folds = [], [], []
    for day in sorted({row["date"] for row in records}):
        train = [row for row in records if row["date"] < day]
        if len(train) < 60:
            continue
        weights = fit_family_weights(train, prior)
        validation = [row for row in records if row["date"] == day]
        for record in validation:
            p = mixture(weights, record["models"])
            rows.append((day, record["baseline"], p, record["actual"]))
            market_rows.append((day, record["market"], p, record["actual"]))
        folds.append({"date": day, "training_cutoff_exclusive": day,
                      "training_samples": len(train), "validation_samples": len(validation)})
    quality, market_quality = paired_quality(rows), paired_quality(market_rows)
    # Require stable improvement over both retained fusion and the same-time market.
    enabled = (len(rows) >= 30 and quality["passed"] and market_quality["passed"])
    diag.update(
        enabled=enabled, reason="certified_conditional_fusion_gain" if enabled else "no_verified_conditional_gain",
        fusion_baseline_validation=quality, market_baseline_validation=market_quality,
        expanding_folds=folds,
    )
    if not enabled:
        return None, diag
    weights = fit_family_weights(records, prior)
    return {**weights, "ensemble": 0.0}, diag
