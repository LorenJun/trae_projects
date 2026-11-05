"""统一真实小数赔率结算。亚盘线始终以主队视角表示。"""
import math

from domain.totals_settlement import settle_totals


def settle_market(home, away, *, market, side, line=None, decimal_odds, fee=0.0):
    if any(isinstance(value, bool) or not isinstance(value, int) or value < 0
           for value in (home, away)):
        raise ValueError("invalid_score")
    if not math.isfinite(decimal_odds) or decimal_odds <= 1 or not 0 <= fee < 1:
        raise ValueError("invalid_price_or_fee")
    if market == "1X2":
        if side not in ("home", "draw", "away"):
            raise ValueError("invalid_selection")
        actual = "home" if home > away else "away" if home < away else "draw"
        units = 1.0 if actual == side else -1.0
    elif market == "OU":
        units = settle_totals(home + away, line, side)["units"]
    elif market == "AH":
        if side not in ("home", "away"):
            raise ValueError("invalid_selection")
        value = float(line)
        if not math.isfinite(value) or abs(value * 4 - round(value * 4)) > 1e-8:
            raise ValueError("unsupported_handicap_line")
        parts = (value - .25, value + .25) if round(value * 4) % 2 else (value,)
        margins = [(home - away + part) * (1 if side == "home" else -1) for part in parts]
        units = sum(1 if margin > 0 else -1 if margin < 0 else 0 for margin in margins) / len(parts)
    else:
        raise ValueError("unsupported_market")
    # 半结算中另一半走盘；费用仅扣正收益。
    profit = units * (decimal_odds - 1) * (1 - fee) if units > 0 else units
    return {"label": {1: "win", .5: "half_win", 0: "push", -.5: "half_loss", -1: "loss"}[units],
            "units": units, "profit": profit, "decimal_odds": decimal_odds}


def market_return_distribution(q, **selection):
    states = {key: 0.0 for key in ("win", "half_win", "push", "half_loss", "loss")}
    ev, mass = 0.0, 0.0
    for score, probability in q.items():
        if not math.isfinite(probability) or probability < 0:
            raise ValueError("invalid_probability")
        home, away = (int(part) for part in score.split("-"))
        settled = settle_market(home, away, **selection)
        states[settled["label"]] += probability
        ev += probability * settled["profit"]
        mass += probability
    if abs(mass - 1) > 1e-8:
        raise ValueError("probability_mass_not_conserved")
    return {"states": states, "ev": ev, "simulation": True, "stake_fraction": 0.0}
