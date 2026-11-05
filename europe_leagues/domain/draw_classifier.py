"""Standalone, league-specific draw classifier. Research never enables live routing."""

from collections import Counter
from datetime import date
import math

from domain.draw_research import (GOALS, MOVEMENT, STATIC, XG, design,
                                  logit, sigmoid, vector)

VERSION = "league_binary_draw_v1"
MARKET_KEYS = ("market_draw_logit", *STATIC, "gap_squared", "line_squared",
               "gap_total_interaction")
JOINT_KEYS = (*MARKET_KEYS, *MOVEMENT, *GOALS, *XG,
              "goal_gap_total", "xg_gap_total")
ARMS = {"binary_market": MARKET_KEYS, "binary_joint": JOINT_KEYS}
THRESHOLDS = (.35, .40, .45, .50, .55, .60)


def enrich(values, market):
    """Interactions fixed before evaluation; missing history remains missing."""
    p = vector(market)
    out = dict(values, market_draw_logit=logit(p[1]))
    gap, total = out["market_gap"], out["total_line"]
    out.update(gap_squared=gap*gap, line_squared=total*total,
               gap_total_interaction=gap*total)
    for source in ("goal", "xg"):
        a, b = out.get(f"{source}_gap"), out.get(f"{source}_total")
        out[f"{source}_gap_total"] = a*b if a is not None and b is not None else None
    return out


def fit(rows, *, league, cutoff, arm="binary_joint", feature_keys=None, market_offset=False):
    """Unweighted Bernoulli likelihood with fixed ridge; whole cutoff day excluded."""
    boundary = date.fromisoformat(cutoff)
    keys = tuple(feature_keys) if feature_keys is not None else ARMS[arm]
    train = sorted((r for r in rows if r["league"] == league
                    and date.fromisoformat(r["date"]) < boundary),
                   key=lambda r: (r["date"], r["id"]))
    counts = Counter(int(r["y"] == 1) for r in train)
    if len(train) < 30 or min(counts[0], counts[1]) < 5:
        return None
    centers, scales = [], []
    for key in keys:
        values = [float(r["features"][key]) for r in train
                  if r["features"].get(key) is not None
                  and math.isfinite(float(r["features"][key]))]
        center = sum(values)/len(values) if values else 0.
        centers.append(center)
        scales.append(max(.05, math.sqrt(sum((v-center)**2 for v in values)/len(values)))
                      if values else 1.)
    xs = [design(r["features"], keys, centers, scales) for r in train]
    offsets = [logit(vector(r["market"])[1]) if market_offset else 0. for r in train]
    beta = [0. if market_offset else logit((counts[1]+1)/(len(train)+2)),
            *([0.]*(len(xs[0])-1))]
    for step in range(240):
        gradient = [0.]*len(beta)
        for r, x, offset in zip(train, xs, offsets):
            error = sigmoid(offset + sum(b*v for b, v in zip(beta, x))) - int(r["y"] == 1)
            for j, v in enumerate(x):
                gradient[j] += error*v
        rate = .20/math.sqrt(1+step/40)
        beta = [b-rate*(g/len(train)+(.15*b if j else 0.))
                for j, (b, g) in enumerate(zip(beta, gradient))]
    return {"version": VERSION, "arm": arm, "league": league,
            "cutoff_exclusive": cutoff, "training_max_date": max(r["date"] for r in train),
            "training_n": len(train), "training_draws": counts[1],
            "features": list(keys), "centers": centers, "scales": scales, "beta": beta,
            "ridge": .15, "class_weighting": False, "market_offset": market_offset}


def predict(values, artifact, *, league, cutoff, registered=False):
    date.fromisoformat(cutoff)
    if (artifact["version"] != VERSION or artifact["league"] != league
            or (artifact["cutoff_exclusive"] > cutoff if registered
                else artifact["cutoff_exclusive"] != cutoff)
            or artifact["training_max_date"] >= artifact["cutoff_exclusive"]):
        raise ValueError("binary draw model provenance mismatch")
    width = len(artifact["features"])
    if (len(artifact["centers"]) != width or len(artifact["scales"]) != width
            or len(artifact["beta"]) != 2 * width + 1
            or any(not math.isfinite(float(v)) for key in ("centers", "scales", "beta")
                   for v in artifact[key])
            or any(v <= 0 for v in artifact["scales"])):
        raise ValueError("binary draw model dimensions invalid")
    clean = {k: v if v is not None and math.isfinite(float(v)) else None
             for k, v in values.items()}
    x = design(clean, artifact["features"], artifact["centers"], artifact["scales"])
    offset = float(values["market_draw_logit"]) if artifact.get("market_offset") else 0.
    if not math.isfinite(offset):
        raise ValueError("invalid_market_logit_offset")
    return sigmoid(offset + sum(b*v for b, v in zip(artifact["beta"], x)))


def outcome_probabilities(draw_probability, baseline):
    """Learn draw mass, retaining the existing conditional home/away split."""
    q = float(draw_probability)
    if not math.isfinite(q) or not 0 < q < 1:
        raise ValueError("invalid binary draw probability")
    p = vector(baseline)
    decisive = p[0]+p[2]
    if decisive <= 0:
        raise ValueError("no conditional decisive direction")
    return [p[0]*(1-q)/decisive, q, p[2]*(1-q)/decisive]


def choose_threshold(history, *, league, cutoff, arm):
    """Choose only using earlier out-of-fold forecasts, never in-sample fit scores."""
    date.fromisoformat(cutoff)
    prior = [r for r in history if r["league"] == league and r["date"] < cutoff]
    if len(prior) < 25 or sum(r["y"] == 1 for r in prior) < 5:
        return None, {"reason": "insufficient_prior_oof", "n": len(prior)}
    choices = []
    for threshold in THRESHOLDS:
        selected = [r for r in prior if r[f"{arm}_q"] >= threshold
                    and max(range(3), key=r[arm].__getitem__) == 1
                    and max(range(3), key=r["final"].__getitem__) != 1]
        hits = sum(r["y"] == 1 for r in selected)
        damages = sum(max(range(3), key=r["final"].__getitem__) == r["y"] for r in selected)
        precision = hits/len(selected) if selected else 0
        choices.append({"threshold": threshold, "picks": len(selected),
                        "rescued": hits, "damaged": damages,
                        "net_gain": hits-damages, "precision": precision})
    eligible = [c for c in choices if c["picks"] >= 5
                and c["precision"] >= .40 and c["net_gain"] >= 3]
    best = max(eligible, key=lambda c: (c["net_gain"], c["precision"], c["threshold"])) if eligible else None
    return (best["threshold"] if best else None,
            {"reason": "past_oof_gain" if best else "no_past_oof_gain", "n": len(prior),
             "max_date": max(r["date"] for r in prior), "choices": choices})


def route(baseline, candidate, threshold):
    """Research-only selective replacement; a risk threshold cannot force probability rank."""
    baseline, candidate = vector(baseline), vector(candidate)
    if (threshold is not None and candidate[1] >= threshold
            and max(range(3), key=candidate.__getitem__) == 1
            and max(range(3), key=baseline.__getitem__) != 1):
        return candidate
    return baseline


def walk(rows):
    predictions, folds = [], []
    for league in sorted({r["league"] for r in rows}):
        cohort = [r for r in rows if r["league"] == league]
        history = []
        for day in sorted({r["date"] for r in cohort}):
            artifacts = {arm: fit(cohort, league=league, cutoff=day, arm=arm) for arm in ARMS}
            if any(a is None for a in artifacts.values()):
                continue
            thresholds = {arm: choose_threshold(history, league=league, cutoff=day, arm=arm)
                          for arm in ARMS}
            batch = []
            for row in (r for r in cohort if r["date"] == day):
                r = dict(row)
                for arm, artifact in artifacts.items():
                    q = predict(r["features"], artifact, league=league, cutoff=day)
                    r[f"{arm}_q"] = q
                    r[arm] = outcome_probabilities(q, r["final"])
                    r[f"{arm}_fixed"] = route(r["final"], r[arm], .50)
                    threshold, audit = thresholds[arm]
                    r[f"{arm}_adaptive"] = route(r["final"], r[arm], threshold)
                    r[f"{arm}_threshold"] = threshold
                batch.append(r)
            # Same-day outcomes become available only after every forecast for the day.
            history.extend(batch)
            predictions.extend(batch)
            folds.append({"league": league, "date": day, "artifacts": artifacts,
                          "thresholds": {a: {"value": v, **diag}
                                         for a, (v, diag) in thresholds.items()}})
    return predictions, folds
