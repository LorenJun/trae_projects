"""Dated draw challengers. Research estimates never authorize live probability shifts."""

from collections import defaultdict
from datetime import date
import math
from statistics import median
from domain.odds import parse_handicap_value


STATIC = ("market_gap", "total_line", "handicap_depth", "low_balanced")
MOVEMENT = ("draw_probability_change", "balance_change", "handicap_retreat",
            "total_line_drop", "under_support_change", "asian_home_support_change")
GOALS = ("goal_total", "goal_gap", "goal_pace_change", "goal_balance_change",
         "recent_draw_rate", "rest_gap")
XG = ("xg_total", "xg_gap", "xg_pace_change", "xg_balance_change",
      "finishing_gap")
ARM_FEATURES = {
    "static": STATIC,
    "movement": STATIC + MOVEMENT,
    "goals": STATIC + GOALS,
    "xg": STATIC + XG,
    "joint": STATIC + MOVEMENT + GOALS + XG,
}


def vector(values):
    if not all(math.isfinite(v) and v >= 0 for v in values) or sum(values) <= 0:
        raise ValueError("invalid probability vector")
    return [v / sum(values) for v in values]


def euro(block):
    quotes = [float(block[k]) for k in ("home", "draw", "away")]
    if not all(math.isfinite(q) and q > 1 for q in quotes):
        raise ValueError("invalid euro odds")
    return vector([1 / q for q in quotes])


def two_way(block, a, b):
    qa, qb = float(block[a]), float(block[b])
    if min(qa, qb) <= 1 or not all(math.isfinite(v) for v in (qa, qb)):
        raise ValueError("decimal odds required")
    return (1 / qa) / (1 / qa + 1 / qb)


def market_features(snapshot):
    """Water changes only from paired companies at the same line and known format."""
    e, ah, ou = (snapshot[k] for k in ("欧赔", "亚值", "大小球"))
    p, p0 = euro(e["final"]), euro(e["initial"])
    line = float(ou["final"]["line"])
    handicap = parse_handicap_value(ah["final"].get("handicap_value"))
    if handicap is None:
        handicap = parse_handicap_value(ah["final"].get("handicap_text"))
    if handicap is None:
        raise ValueError("unparseable handicap")
    depth = abs(handicap)
    if not math.isfinite(line) or line < 0 or not math.isfinite(depth):
        raise ValueError("invalid market line")
    gap = abs(p[0] - p[2])
    features = {"market_gap": gap, "total_line": line, "handicap_depth": depth,
                "low_balanced": float(line <= 2.5 and gap <= .15),
                "draw_probability_change": p[1] - p0[1],
                "balance_change": abs(p0[0] - p0[2]) - gap}
    audit = {}
    for name, block, line_key, a, b, delta_key, support_key in (
        ("asian", ah, "handicap_value", "home_water", "away_water",
         "handicap_retreat", "asian_home_support_change"),
        ("totals", ou, "line", "under", "over", "total_line_drop", "under_support_change"),
    ):
        changes, waters, seen = [], [], set()
        for row in block.get("companies") or []:
            company = row.get("company")
            if not company or company in seen:
                continue
            seen.add(company)
            try:
                initial, final = row["initial"], row["final"]
                li, lf = float(initial[line_key]), float(final[line_key])
                if not all(math.isfinite(v) for v in (li, lf)):
                    continue
                changes.append(abs(li) - abs(lf) if name == "asian" else li - lf)
                if li == lf and initial.get("format") == final.get("format") == "decimal":
                    waters.append(two_way(final, a, b) - two_way(initial, a, b))
            except (KeyError, ValueError, TypeError):
                continue
        features[delta_key] = median(changes) if changes else None
        features[support_key] = median(waters) if waters else None
        audit[name] = {"paired_line_companies": len(changes), "same_line_water_companies": len(waters)}
    return p, features, audit


def prior_team(history, team, cutoff, *, fields=("gf", "ga"), window=5):
    date.fromisoformat(cutoff)
    rows = sorted((r for r in history.get(team, []) if r["date"] < cutoff),
                  key=lambda r: r["date"])
    if not rows:
        return None
    recent, older = rows[-window:], rows[-2*window:-window]
    a, b = fields
    def means(rs):
        return [sum(r[k] for r in rs) / len(rs) for k in (a, b)]
    current = means(recent)
    previous = means(older) if len(older) >= 3 else None
    return {"n": len(recent), "older_n": len(older), "mean": current, "previous": previous,
            "last_date": rows[-1]["date"],
            "draw_rate": sum(r["gf"] == r["ga"] for r in recent) / len(recent)}


def historical_features(goals, xgs, home, away, cutoff):
    features, audit, rates = {}, {}, {}
    for name, history, fields in (("goal", goals, ("gf", "ga")),
                                  ("xg", xgs, ("xf", "xa"))):
        h, a = (prior_team(history, team, cutoff, fields=fields) for team in (home, away))
        audit[name] = {"home": h, "away": a}
        keys = (GOALS if name == "goal" else XG)
        if h is None or a is None or min(h["n"], a["n"]) < 3:
            features.update({k: None for k in keys})
            rates[name] = None
            continue
        lh, la = (h["mean"][0] + a["mean"][1]) / 2, (a["mean"][0] + h["mean"][1]) / 2
        rates[name] = (max(.05, lh), max(.05, la))
        features[f"{name}_total"] = lh + la
        features[f"{name}_gap"] = abs(lh - la)
        features[f"{name}_pace_change"] = None
        features[f"{name}_balance_change"] = None
        if h["previous"] is not None and a["previous"] is not None:
            oldh, olda = ((h["previous"][0] + a["previous"][1]) / 2,
                          (a["previous"][0] + h["previous"][1]) / 2)
            features[f"{name}_pace_change"] = lh + la - oldh - olda
            features[f"{name}_balance_change"] = abs(oldh - olda) - abs(lh - la)
        if name == "goal":
            features["recent_draw_rate"] = (h["draw_rate"] + a["draw_rate"]) / 2
            features["rest_gap"] = abs((date.fromisoformat(h["last_date"]) -
                                        date.fromisoformat(a["last_date"])).days)
        else:
            gh, ga = audit["goal"]["home"], audit["goal"]["away"]
            features["finishing_gap"] = (
                abs((gh["mean"][0] - h["mean"][0]) - (ga["mean"][0] - a["mean"][0]))
                if gh is not None and ga is not None else None)
    return features, audit, rates


def history_from_fixtures(fixtures):
    history = defaultdict(list)
    for r in fixtures:
        for team, gf, ga, xf, xa in (
            (r["home"], r["hg"], r["ag"], r.get("xh"), r.get("xa")),
            (r["away"], r["ag"], r["hg"], r.get("xa"), r.get("xh")),
        ):
            row = {"date": r["date"], "gf": gf, "ga": ga}
            if xf is not None and xa is not None:
                row.update(xf=xf, xa=xa)
            history[team].append(row)
    return history


def sigmoid(x):
    return 1 / (1 + math.exp(-max(-30, min(30, x))))


def logit(p):
    p = max(1e-9, min(1-1e-9, p))
    return math.log(p / (1-p))


def design(features, keys, centers, scales):
    out = [1.0]
    for k, center, scale in zip(keys, centers, scales):
        v = features.get(k)
        out.extend((max(-4, min(4, (v-center)/scale)) if v is not None else 0.0,
                    float(v is None)))
    return out


def fit_offset(train, keys):
    """Fixed ridge/shrinkage; train-only scaling; no outcome-weighted resampling."""
    centers, scales = [], []
    for k in keys:
        values = [r["features"][k] for r in train if r["features"].get(k) is not None]
        center = sum(values)/len(values) if values else 0
        centers.append(center)
        scales.append(max(.05, math.sqrt(sum((v-center)**2 for v in values)/len(values)))
                      if values else 1)
    xs = [design(r["features"], keys, centers, scales) for r in train]
    offsets = [logit(r["market"][1]) for r in train]
    beta = [0.0] * len(xs[0])
    for step in range(160):
        grad = [0.0] * len(beta)
        for r, x, offset in zip(train, xs, offsets):
            error = sigmoid(offset + sum(b*v for b, v in zip(beta, x))) - int(r["y"] == 1)
            for i, v in enumerate(x):
                grad[i] += error*v
        rate = .25 / math.sqrt(1 + step/30)
        beta = [b-rate*(g/len(train)+.1*b) for b, g in zip(beta, grad)]
    return {"features": list(keys), "centers": centers, "scales": scales,
            "beta": [.5*b for b in beta], "training_n": len(train),
            "training_max_date": max(r["date"] for r in train)}


def apply_offset(row, fitted):
    x = design(row["features"], fitted["features"], fitted["centers"], fitted["scales"])
    p = row["market"]
    d = sigmoid(logit(p[1]) + sum(b*v for b, v in zip(fitted["beta"], x)))
    return [p[0]*(1-d)/(p[0]+p[2]), d, p[2]*(1-d)/(p[0]+p[2])]


def draw_observation(snapshot, *, league_code=None):
    """Production-safe feature observation: no learned rate, weight or forced pick."""
    try:
        p, features, audit = market_features(snapshot)
        signals = []
        if features["low_balanced"]:
            signals.append("低总球盘口且主客概率均衡")
        if features["draw_probability_change"] >= .01:
            signals.append("归一平局概率较初盘上升至少1个百分点")
        if (features["total_line_drop"] or 0) >= .25:
            signals.append("同公司总球盘口下调")
        if (features["handicap_retreat"] or 0) >= .25:
            signals.append("同公司让球深度收浅")
        return {"available": True, "league": league_code,
                "status": "observation_only", "applied": False,
                "market_probabilities": dict(zip(("home", "draw", "away"), p)),
                "features": features, "comparison_audit": audit, "signals": signals,
                "advice": ("存在防平观察条件；结合原概率与必保集合控制单选风险。"
                           if signals else "未出现预设防平观察条件；不能据此排除平局。"),
                "important_note": "条件尚未通过新赛前同版本验收，不提高平局概率或改判。"}
    except (KeyError, TypeError, ValueError, OverflowError):
        return {"available": False, "status": "missing_or_invalid_market", "applied": False}
