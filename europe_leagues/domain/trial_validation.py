"""Predeclared trial controls/challengers, frozen before outcomes are available."""
from copy import deepcopy

from domain.lightweight_score_projection import project_lightweight_scores

POLICY = "trial_prospective_controls_v1"
WEAK_PRICE_EDGE = .02  # risk tolerance tied to the existing maximum OU shift
TAIL_STRENGTH = .05   # shadow only; never promoted on an in-sample fit


def apply_totals_observation_gate(over_under):
    """Keep weights intact; a small price imbalance does not commit a direction."""
    if not over_under.get("available"):
        return
    edge = abs(over_under["over"] - .5)
    raw = (over_under.get("market_price_weights") or {}).get("over", over_under["over"])
    weak = edge <= WEAK_PRICE_EDGE + 1e-12 or abs(raw - .5) <= WEAK_PRICE_EDGE + 1e-12
    over_under["trial_observation_gate"] = {
        "policy": POLICY, "edge": edge, "minimum_price_edge": WEAK_PRICE_EDGE,
        "weak_edge": weak, "validated_threshold": False,
        "reason": "risk_tolerance_not_calibrated_win_probability",
        "production_qualified": False}
    if weak:
        over_under.update(ou_neutral=True, neutral_reason="unvalidated_weak_price_edge",
                          conviction={"commit": False, "reason": "weak_price_weight_observe"})


def freeze_validation_variants(market_p, market_over, current_p, current_projection, *,
                               league_code, line):
    """Store independent controls and shadow shapes in the same frozen decision."""
    variants = {
        "market": {"probabilities": dict(market_p),
                   "projection": project_lightweight_scores(
                       market_p, line, market_over, league_code=league_code)},
        "current": {"probabilities": dict(current_p),
                    "projection": deepcopy(current_projection)}}
    for side in ("home", "away"):
        variants["tail_" + side] = {
            "probabilities": dict(current_p),
            "projection": project_lightweight_scores(
                current_p, line, current_projection["totals_fit"]["target_over_price_weight"],
                league_code=league_code, side_tail={"side": side, "strength": TAIL_STRENGTH})}
    return {"policy": POLICY, "variants": variants, "tail_strength": TAIL_STRENGTH,
            "promotion": "shadow_only_future_frozen_outcomes",
            "production_qualified": False, "validated_improvement": False}
