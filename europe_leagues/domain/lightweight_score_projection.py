"""Uncalibrated market score shape, preserving the supplied 1X2 probabilities."""
import math

from domain.market_score_projection import LABELS, project_market_scores
from domain.totals_settlement import settle_totals

SCHEMA = "market_implied_unconditional_v1"
SCORE_SCHEMAS = (SCHEMA, "market_implied_shared_pace_v2", "market_implied_single_side_tail_v3")


def _components(pace_mixture, side_tail):
    if side_tail:
        # A mean-preserving one-sided intensity mixture is a challenger only.
        return [(1 - side_tail["strength"], 1., 1.),
                (side_tail["strength"] / 2, .6 if side_tail["side"] == "home" else 1.,
                 .6 if side_tail["side"] == "away" else 1.),
                (side_tail["strength"] / 2, 1.4 if side_tail["side"] == "home" else 1.,
                 1.4 if side_tail["side"] == "away" else 1.)]
    return ([(1., 1., 1.)] if not pace_mixture else
            [(1 - pace_mixture, 1., 1.), (pace_mixture / 2, .6, .6),
             (pace_mixture / 2, 1.4, 1.4)])


def project_lightweight_scores(probabilities, line, over_weight, *, league_code,
                               pace_mixture=0.0, side_tail=None):
    """Fit intensities to decisive 1X2 share and Asian OU price weight.

    OU weight is expected winning stake / expected settled stake, including
    quarter-line half stakes and excluding pushes. It is not P(goals > line).
    A nonzero pace_mixture is supplied only by verified prior-day trial learning.
    Its slow/fast components preserve the raw mean; both markets are refitted.
    """
    import numpy as np
    from scipy.optimize import brentq
    from scipy.stats import poisson, skellam

    p = [float(probabilities[key]) for key in ("home_win", "draw", "away_win")]
    line, over_weight = float(line), float(over_weight)
    if (any(not math.isfinite(v) or v <= 0 for v in p)
            or abs(math.fsum(p) - 1) > 1e-9):
        raise ValueError("score_invalid_1x2")
    if (not math.isfinite(line) or not 0 < line <= 8
            or abs(line * 4 - round(line * 4)) > 1e-6
            or not math.isfinite(over_weight) or not 0 < over_weight < 1):
        raise ValueError("score_invalid_totals_market")
    if not math.isfinite(pace_mixture) or not 0 <= pace_mixture <= .15:
        raise ValueError("score_invalid_pace_mixture")
    if side_tail and (side_tail.get("side") not in ("home", "away")
                      or not math.isfinite(side_tail.get("strength", float("nan")))
                      or not 0 < side_tail["strength"] <= .15 or pace_mixture):
        raise ValueError("score_invalid_side_tail")
    components = _components(pace_mixture, side_tail)
    goals = np.arange(51)
    h, a = np.meshgrid(goals, goals, indexing="ij")
    masks = (h > a, h == a, h < a)
    units = np.array([settle_totals(n, line, "over")["units"]
                      for n in range(101)])[h + a]
    win, loss = np.maximum(units, 0), np.maximum(-units, 0)
    desired = p[0] / (p[0] + p[2])

    def shape(total):
        def direction(share):
            home, away = total * share, total * (1 - share)
            hw = sum(weight * skellam.sf(0, home * hp, away * ap)
                     for weight, hp, ap in components)
            aw = sum(weight * skellam.cdf(-1, home * hp, away * ap)
                     for weight, hp, ap in components)
            return hw / (hw + aw) - desired
        share = brentq(direction, 1e-8, 1 - 1e-8, xtol=1e-12)
        home, away = total * share, total * (1 - share)
        matrix = sum(weight * np.outer(poisson.pmf(goals, home * hp),
                                       poisson.pmf(goals, away * ap))
                     for weight, hp, ap in components)
        raw_mass = float(matrix.sum())
        for target, mask in zip(p, masks):
            matrix[mask] *= target / matrix[mask].sum()
        winning = float((matrix * win).sum())
        losing = float((matrix * loss).sum())
        return home, away, winning / (winning + losing), matrix, raw_mass

    total = brentq(lambda value: shape(value)[2] - over_weight,
                   .05, 9.9, xtol=1e-10)
    home, away, fitted, matrix, raw_mass = shape(total)
    if abs(fitted - over_weight) > 1e-8:
        raise ValueError("score_totals_fit_failed")
    projection = project_market_scores(home, away, p)
    if pace_mixture or side_tail:
        # Keep the historical shared projector byte-for-byte unchanged. Only
        # the authorized lightweight trial owns this alternative score shape.
        groups = [sorted([(f"{int(hh)}-{int(aa)}", float(value))
                          for hh, aa, value in zip(h[mask], a[mask], matrix[mask])],
                         key=lambda cell: (-cell[1], cell[0])) for mask in masks]
        selected = max(range(3), key=p.__getitem__)
        marginals = [float(matrix[mask].sum()) for mask in masks]
        projection.update(
            method=("single_side_tail_with_fixed_1x2_marginals_v3" if side_tail else
                    "shared_pace_mixture_with_fixed_1x2_marginals_v2"),
            projected_marginals=marginals,
            maximum_marginal_error=max(abs(x - y) for x, y in zip(p, marginals)),
            raw_grid_mass=raw_mass,
            primary_direction=LABELS[selected], primary_scores=groups[selected][:3],
            cover_scores={LABELS[i]: groups[i][:2] for i in range(3) if i != selected},
            global_top3=sorted([cell for group in groups for cell in group],
                              key=lambda cell: (-cell[1], cell[0]))[:3])
    projection.update(
        schema=SCORE_SCHEMAS[2 if side_tail else bool(pace_mixture)],
        league_code=league_code,
        goal_intensities={"home": home, "away": away},
        calibrated=False, production_qualified=False,
        totals_fit={"line": line, "target_over_price_weight": over_weight,
                    "projected_over_stake_weight": fitted,
                    "settlement": "quarter_split_push_excluded"},
        display_policy="global_top3_and_separate_outcome_covers",
        pace_mixture=pace_mixture,
        total_goals={"expected": float((matrix * (h + a)).sum()),
                     "at_least_four": float(matrix[h + a >= 4].sum())},
    )
    if side_tail:
        projection["side_tail"] = dict(side_tail)
    return projection


def projected_score_probability(projection, score):
    """Recompute one unconditional cell, including outcome mass replacement."""
    from scipy.stats import poisson
    rates = projection["goal_intensities"]
    mixture = projection.get("pace_mixture", 0.0)
    components = _components(mixture, projection.get("side_tail"))
    home, away = score
    index = 0 if home > away else 1 if home == away else 2
    from scipy.stats import skellam
    def mass(hp, ap):
        h, a = rates["home"] * hp, rates["away"] * ap
        return (skellam.sf(0, h, a), skellam.pmf(0, h, a),
                skellam.cdf(-1, h, a))[index]
    raw = sum(weight * poisson.pmf(home, rates["home"] * hp)
              * poisson.pmf(away, rates["away"] * ap) for weight, hp, ap in components)
    return float(raw * projection["target_marginals"][index] /
                 sum(weight * mass(hp, ap) for weight, hp, ap in components))


def frozen_score_matrix(projection, probabilities):
    """Restore the frozen components without refitting either market."""
    import numpy as np
    from scipy.stats import poisson

    def conflict():
        raise ValueError("favorite_anomaly_market_grid_binding_conflict")

    schema = projection.get("schema")
    mixture = projection.get("pace_mixture", 0.0)
    tail = projection.get("side_tail")
    rates = projection.get("goal_intensities") or {}
    p = [probabilities[k] for k in ("home_win", "draw", "away_win")]
    if (schema not in SCORE_SCHEMAS
            or any(not math.isfinite(v) or v <= 0 for v in p)
            or abs(math.fsum(p) - 1) > 1e-9
            or not math.isfinite(mixture) or not 0 <= mixture <= .15
            or any(not math.isfinite(rates.get(k, float("nan")))
                   or not 0 < rates[k] <= 10 for k in ("home", "away"))
            or (schema == SCHEMA and (mixture or tail))
            or (schema == SCORE_SCHEMAS[1] and (not mixture or tail))
            or (schema == SCORE_SCHEMAS[2] and (mixture or not tail))
            or (tail and (tail.get("side") not in ("home", "away")
                         or not math.isfinite(tail.get("strength", float("nan")))
                         or not 0 < tail["strength"] <= .15))):
        conflict()
    for key in ("target_marginals", "projected_marginals"):
        values = projection.get(key) or []
        if (len(values) != 3 or any(not math.isfinite(v) or abs(v - target) > 1e-9
                                   for v, target in zip(values, p))):
            conflict()
    goals = np.arange(51)
    h, a = np.meshgrid(goals, goals, indexing="ij")
    matrix = sum(weight * np.outer(poisson.pmf(goals, rates["home"] * hp),
                                   poisson.pmf(goals, rates["away"] * ap))
                 for weight, hp, ap in _components(mixture, tail))
    masks = (h > a, h == a, h < a)
    for target, mask in zip(p, masks):
        mass = float(matrix[mask].sum())
        if not math.isfinite(mass) or mass <= 0:
            conflict()
        matrix[mask] *= target / mass
    groups = [sorted([(f"{int(hh)}-{int(aa)}", float(value))
                      for hh, aa, value in zip(h[mask], a[mask], matrix[mask])],
                     key=lambda cell: (-cell[1], cell[0])) for mask in masks]
    selected = max(range(3), key=p.__getitem__)
    expected = {
        "global_top3": sorted([cell for group in groups for cell in group],
                             key=lambda cell: (-cell[1], cell[0]))[:3],
        "primary_scores": groups[selected][:3],
    }
    def check_scores(actual, cells):
        if (not isinstance(actual, (list, tuple)) or len(actual) != len(cells)
                or any(len(left) != 2 or left[0] != right[0]
                       or not math.isfinite(left[1]) or abs(left[1] - right[1]) > 1e-9
                       for left, right in zip(actual, cells))):
            conflict()
    for key, cells in expected.items():
        check_scores(projection.get(key), cells)
    if projection.get("primary_direction") != LABELS[selected]:
        conflict()
    covers = projection.get("cover_scores") or {}
    if set(covers) != {LABELS[i] for i in range(3) if i != selected}:
        conflict()
    for i in range(3):
        if i != selected:
            check_scores(covers[LABELS[i]], groups[i][:2])
    totals = projection.get("total_goals") or {}
    for key, expected_value in (
            ("expected", float((matrix * (h + a)).sum())),
            ("at_least_four", float(matrix[h + a >= 4].sum()))):
        value = totals.get(key, float("nan"))
        if not math.isfinite(value) or abs(value - expected_value) > 1e-9:
            conflict()
    return matrix


def score_protection(projection, policy):
    """Highest unconditional score for each required outcome missing from top3."""
    codes = {"3": "主胜", "1": "平局", "0": "客胜"}
    present = set()
    for score, _ in projection["global_top3"]:
        h, a = map(int, score.split("-"))
        present.add(LABELS[0 if h > a else 1 if h == a else 2])
    candidates = {**projection["cover_scores"],
                  projection["primary_direction"]: projection["primary_scores"]}
    return {label: list(candidates[label][0])
            for code in policy.get("required_cover_codes", [])
            if (label := codes.get(str(code))) and label not in present}
