"""Small dated feature challengers; no production routing or learned uplift."""

from datetime import date
import math

from domain.draw_research import euro, two_way
from domain.odds import parse_handicap_value
from domain.totals_settlement import settle_totals

VERSION = "dated_draw_information_v1"
ARMS = {
    "offset_only": (),
    "existing_compact": ("market_gap", "total_line", "handicap_depth"),
    "market_mechanism": ("implied_total", "handicap_depth",
                         "paired_draw_change", "euro_asian_direction_conflict"),
    "venue_residual": ("venue_gap", "venue_total_residual", "venue_balance_change"),
    "combined": ("implied_total", "handicap_depth", "paired_draw_change",
                 "euro_asian_direction_conflict", "venue_gap",
                 "venue_total_residual", "venue_balance_change"),
}


def stake_over(mean, line):
    """Poisson winning stake share; pushes and half settlements excluded correctly."""
    mass, win, loss = math.exp(-mean), 0., 0.
    for goals in range(80):
        units = settle_totals(goals, line, "over")["units"]
        win += mass * max(0., units)
        loss += mass * max(0., -units)
        mass *= mean / (goals + 1)
    return win / (win + loss)


def implied_total(block):
    """Invert de-vigged over stake share; a Poisson assumption, not observed xG."""
    if block.get("format") != "decimal":
        raise ValueError("unknown_totals_water_format")
    line = float(block["line"])
    if line <= 0 or line > 10:
        raise ValueError("unsupported_totals_line")
    target = two_way(block, "over", "under")
    lo, hi = .01, 20.
    if not stake_over(lo, line) <= target <= stake_over(hi, line):
        raise ValueError("totals_probability_outside_search_range")
    for _ in range(36):
        mid = (lo + hi) / 2
        if stake_over(mid, line) < target:
            lo = mid
        else:
            hi = mid
    mean = (lo + hi) / 2
    return mean, {"line": line, "over_stake_share": target,
                  "inversion_error": abs(stake_over(mean, line) - target),
                  "assumption": "independent_poisson_total_not_measured_xg"}


def venue_features(fixtures, home, away, cutoff, *, season_start=None):
    """Same-league home-at-home/away-at-away last five, two windows of at least three."""
    date.fromisoformat(cutoff)
    windows = {}
    for side, team in (("home", home), ("away", away)):
        prior = sorted((r for r in fixtures if r[side] == team and r["date"] < cutoff
                        and (season_start is None or r["date"] >= season_start)),
                       key=lambda r: (r["date"], r["home"], r["away"]))
        windows[side] = [prior[-5:], prior[-10:-5]]
    audit = {"cutoff_exclusive": cutoff, "season_start": season_start,
             "used_matches": windows, "available": False}
    def rates(index):
        h, a = windows["home"][index], windows["away"][index]
        if min(len(h), len(a)) < 3:
            return None
        return ((sum(r["hg"] for r in h)/len(h) + sum(r["hg"] for r in a)/len(a))/2,
                (sum(r["ag"] for r in a)/len(a) + sum(r["ag"] for r in h)/len(h))/2)
    current, previous = rates(0), rates(1)
    if current is None:
        return {"venue_total": None, "venue_gap": None, "venue_balance_change": None}, audit
    audit["available"] = True
    return {"venue_total": sum(current), "venue_gap": abs(current[0]-current[1]),
            "venue_balance_change": (abs(previous[0]-previous[1])-abs(current[0]-current[1])
                                     if previous else None)}, audit


def observe(snapshot, fixtures, home, away, cutoff, *, paired_draw_change=None,
            season_start=None):
    """All missing inputs remain missing; result is observation-only."""
    p = euro(snapshot["欧赔"]["final"])
    ah = snapshot["亚值"]["final"]
    handicap = parse_handicap_value(ah.get("handicap_value"))
    if handicap is None:
        handicap = parse_handicap_value(ah.get("handicap_text"))
    if handicap is None or not math.isfinite(handicap):
        raise ValueError("invalid_handicap")
    try:
        total, market_audit = implied_total(snapshot["大小球"]["final"])
    except (KeyError, TypeError, ValueError):
        total, market_audit = None, {"reason": "missing_or_invalid_totals_water"}
    venue, history_audit = venue_features(fixtures, home, away, cutoff,
                                        season_start=season_start)
    # Euro favoured team and Asian conceding team must agree; this is not a
    # subtraction of probabilities on different settlement events.
    conflict = float((p[0]-p[2])*handicap > 0) if handicap else 0.
    values = {**venue, "market_gap": abs(p[0]-p[2]),
              "total_line": float(snapshot["大小球"]["final"]["line"]),
              "handicap_depth": abs(handicap), "implied_total": total,
              "paired_draw_change": paired_draw_change,
              "euro_asian_direction_conflict": conflict,
              "venue_total_residual": (venue["venue_total"]-total
                                       if venue["venue_total"] is not None and total is not None else None)}
    return values, {"version": VERSION, "status": "research_observation_only",
                    "applied": False, "totals": market_audit, "history": history_audit,
                    "lineup": {"available": False, "reason": "no_certified_dated_lineup"}}
