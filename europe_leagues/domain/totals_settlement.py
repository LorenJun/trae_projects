"""大小球出手判定与亚洲盘拆注结算，供统计和复盘共用。"""

import math


def totals_pick(over_under):
    """返回已提交的方向与真实线；观望、缺失和无效概率均不补方向。"""
    if not isinstance(over_under, dict) or over_under.get("available") is False:
        return None
    if over_under.get("ou_neutral") or over_under.get("stakes_neutral"):
        return None
    if (over_under.get("conviction") or {}).get("commit") is False:
        return None
    try:
        line = float(over_under["line"])
        if not math.isfinite(line) or line < 0 or abs(line * 4 - round(line * 4)) > 1e-6:
            return None
        side = {"大": "大", "大球": "大", "over": "大",
                "小": "小", "小球": "小", "under": "小"}.get(over_under.get("side"))
        if side is None:
            over, under = float(over_under["over"]), float(over_under["under"])
            if not all(math.isfinite(p) and 0 <= p <= 1 for p in (over, under)):
                return None
            if abs(over + under - 1) > .01 or over == under:
                return None
            side = "大" if over > under else "小"
        return {"side": side, "line": line}
    except (KeyError, TypeError, ValueError):
        return None


def settle_totals(goals, line, side):
    """返回净赢输注份额（赔率为2时）；半赢/半输各为±0.5，走盘为0。"""
    line = float(line)
    if side not in {"大", "小", "over", "under", "大球", "小球"}:
        raise ValueError("invalid totals side")
    if not math.isfinite(line) or line < 0 or abs(line * 4 - round(line * 4)) > 1e-6:
        raise ValueError("unsupported totals line")
    if not isinstance(goals, int) or goals < 0:
        raise ValueError("invalid total goals")
    parts = [line - .25, line + .25] if round(line * 4) % 2 else [line]
    over = side in {"大", "over", "大球"}
    result = sum(0 if goals == part else 1 if (goals > part) == over else -1
                 for part in parts) / len(parts)
    return {"units": result, "label": {1: "win", .5: "half_win", 0: "push",
                                      -.5: "half_loss", -1: "loss"}[result]}
