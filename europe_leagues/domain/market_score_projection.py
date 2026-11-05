"""Candidate score projection with exact 1X2 marginals; not a trained score model."""
import math

LABELS = ("主胜", "平局", "客胜")


def outcome(home, away):
    return 0 if home > away else (1 if home == away else 2)


def project_market_scores(home_lambda, away_lambda, probabilities):
    """Preserve Poisson shape within each outcome and replace its total mass.

    Score probabilities are unconditional, never normalized over the top three.
    Primary scores belong to the selected 1X2 outcome; other outcomes are covers.
    """
    p = list(probabilities)
    if (len(p) != 3 or any(not math.isfinite(v) or v < 0 for v in p)
            or abs(math.fsum(p) - 1) > 1e-9):
        raise ValueError("Invalid 1X2 probabilities")
    if any(not math.isfinite(v) or not 0 < v <= 10
           for v in (home_lambda, away_lambda)):
        raise ValueError("Invalid goal intensities")
    # At lambda <= 10, this grid leaves less than 1e-12 mass outside it.
    limit = 50
    def pmf(lam):
        values = [math.exp(-lam)]
        for k in range(1, limit + 1):
            values.append(values[-1] * lam / k)
        return values
    hp, ap = pmf(home_lambda), pmf(away_lambda)
    groups = [[], [], []]
    for h, hv in enumerate(hp):
        for a, av in enumerate(ap):
            groups[outcome(h, a)].append((f"{h}-{a}", hv * av))
    masses = [math.fsum(v for _, v in group) for group in groups]
    scaled = [
        sorted([(score, value * p[i] / masses[i]) for score, value in group],
               key=lambda x: (-x[1], x[0]))
        for i, group in enumerate(groups)
    ]
    marginals = [math.fsum(v for _, v in group) for group in scaled]
    selected = max(range(3), key=p.__getitem__)
    return {
        "method": "poisson_with_fixed_1x2_marginals_v1",
        "qualification": "candidate_projection_not_validated_score_model",
        "score_order": "home-away",
        "probability_kind": "unconditional",
        "target_marginals": p,
        "projected_marginals": marginals,
        "maximum_marginal_error": max(abs(a-b) for a, b in zip(p, marginals)),
        "raw_grid_mass": math.fsum(masses),
        "primary_direction": LABELS[selected],
        "primary_scores": scaled[selected][:3],
        "cover_scores": {LABELS[i]: scaled[i][:2] for i in range(3) if i != selected},
        "global_top3": sorted([cell for group in scaled for cell in group],
                             key=lambda x: (-x[1], x[0]))[:3],
    }
