"""159：校准段只衰减选轮段已选的趋势修正，不扩大修正幅度。"""
import copy
import math

import numpy as np
from scipy.optimize import brentq

from scripts.research.research_market_season_cap_model import (
    CheckpointCache, fit_predict as parent_fit_predict, independent_checks as parent_checks)
from scripts.research.research_market_separate_core import assemble, head_probability
from scripts.research.research_market_decision_core import choose_offset, OFFSETS

POLICY = {
    "round": 159, "parent_round": 158,
    "stage": "calibration_bounded_binary_shrink_then_existing_offset",
    "alpha_bounds": "0_to_selection_alpha_each_head",
    "rho": "1/(current_calibration_head_supervision_rows+8)",
    "season_weights": {"2025": .25, "2026": 1.},
    "conditional_draw_supervision": 0,
    "empty_conditional_calibration": "zero_alpha_no_objective",
    "training_and_selection_unchanged": True,
    "buffer_and_penalty_searched": False,
    "calibration_reused_for_offset": True,
    "production_activation": False}
SPECS = {f"market_calibration_bound159_{design}_depth{depth}":
         {"design": design, "depth": depth}
         for design in ("compact", "expanded") for depth in (1, 2)}


def bounded_optimum(rows, probabilities, head, upper):
    assert head in (0, 1) and rows and len(rows) == len(probabilities)
    assert math.isfinite(upper) and 0 <= upper <= 1
    assert all(r["season"] in ("2025", "2026") and r["label"] in (0, 1, 2) for r in rows)
    assert all(len(p) == 3 and all(math.isfinite(v) and v > 0 for v in p)
               and abs(math.fsum(p)-1) < 1e-10
               for p in probabilities+[r["arms"]["market"] for r in rows])
    keep = [i for i, r in enumerate(rows) if head == 0 or r["label"] != 1]
    current = sum(rows[i]["season"] == "2026" for i in keep)
    rho = 1/(current+8)
    meta = dict(upper=upper, rho=rho, current_supervision_rows=current,
                supervision_rows=len(keep))
    if not keep:
        return dict(**meta, status="no_conditional_supervision", **{
            "lambda": 0., "binary_nll": None, "penalized_objective": None,
            "upper_penalized_objective": None, "market_binary_nll": None,
            "effective_weight": 0., "derivative_zero": None, "derivative_upper": None})
    a = np.asarray([head_probability(rows[i]["arms"]["market"], head) for i in keep])
    d = np.asarray([head_probability(probabilities[i], head) for i in keep])-a
    y = np.asarray([int(rows[i]["label"] == (1 if head == 0 else 0)) for i in keep])
    w = np.asarray([.25 if rows[i]["season"] == "2025" else 1. for i in keep])

    def loss(alpha):
        p = a+alpha*d
        assert np.all(np.isfinite(p)) and np.all((p > 0) & (p < 1))
        return float(np.sum(w*-np.where(y, np.log(p), np.log1p(-p)))/w.sum())

    def derivative(alpha):
        p = a+alpha*d
        return float(np.sum(w*d*(p-y)/(p*(1-p)))/w.sum())+2*rho*alpha

    d0, du = derivative(0.), derivative(upper)
    alpha = 0. if upper == 0 or d0 >= 0 else (
        upper if du <= 0 else float(brentq(derivative, 0., upper, xtol=1e-14)))
    nll = loss(alpha)
    result = dict(**meta, status="learned", **{
        "lambda": alpha, "binary_nll": nll, "penalized_objective": nll+rho*alpha*alpha,
        "upper_penalized_objective": loss(upper)+rho*upper*upper,
        "market_binary_nll": loss(0.), "effective_weight": float(w.sum()),
        "derivative_zero": d0, "derivative_upper": du})
    assert result["penalized_objective"] <= min(
        result["upper_penalized_objective"], result["market_binary_nll"])+1e-12
    return result


def scalar_check(rows, probabilities, head, saved, upper):
    """标量二分复算；不调用求解函数、NumPy或Brent求根器。"""
    assert saved["upper"] == upper and math.isfinite(upper) and 0 <= upper <= 1
    keep = [(r, p) for r, p in zip(rows, probabilities) if head == 0 or r["label"] != 1]
    assert len(rows) == len(probabilities) and head in (0, 1)
    assert all(r["season"] in ("2025", "2026") and r["label"] in (0, 1, 2) for r in rows)
    assert all(len(p) == 3 and all(math.isfinite(v) and v > 0 for v in p)
               and abs(math.fsum(p)-1) < 1e-10
               for p in probabilities+[r["arms"]["market"] for r in rows])
    current = sum(r["season"] == "2026" for r, _ in keep)
    assert saved["rho"] == 1/(current+8)
    assert saved["current_supervision_rows"] == current and saved["supervision_rows"] == len(keep)
    if not keep:
        assert saved["status"] == "no_conditional_supervision"
        assert saved["lambda"] == saved["effective_weight"] == 0
        assert all(saved[k] is None for k in ("binary_nll", "penalized_objective",
            "upper_penalized_objective", "market_binary_nll", "derivative_zero", "derivative_upper"))
        return dict(alpha=0., max_error=0., supervision=0)
    assert saved["status"] == "learned"
    def hp(p):
        assert len(p) == 3 and all(math.isfinite(x) and x > 0 for x in p)
        return p[1] if head == 0 else p[0]/math.fsum((p[0], p[2]))
    values = [(hp(r["arms"]["market"]), hp(p)-hp(r["arms"]["market"]),
               int(r["label"] == (1 if head == 0 else 0)),
               .25 if r["season"] == "2025" else 1.) for r, p in keep]
    total = math.fsum(v[3] for v in values)
    rho = 1/(current+8)
    def derivative(alpha):
        return math.fsum(w*d*(a+alpha*d-y)/((a+alpha*d)*(1-a-alpha*d))
                         for a, d, y, w in values)/total+2*rho*alpha
    def loss(alpha):
        return math.fsum(w*(-math.log(a+alpha*d) if y else -math.log1p(-a-alpha*d))
                         for a, d, y, w in values)/total
    lo, hi = 0., upper
    if upper == 0 or derivative(0.) >= 0:
        alpha = 0.
    elif derivative(upper) <= 0:
        alpha = upper
    else:
        for _ in range(100):
            middle = (lo+hi)/2
            if derivative(middle) > 0:
                hi = middle
            else:
                lo = middle
        alpha = (lo+hi)/2
    assert 0 <= saved["lambda"] <= upper
    expected = {
        "lambda": alpha, "binary_nll": loss(alpha),
        "penalized_objective": loss(alpha)+rho*alpha*alpha,
        "upper_penalized_objective": loss(upper)+rho*upper*upper,
        "market_binary_nll": loss(0.), "effective_weight": total,
        "derivative_zero": derivative(0.), "derivative_upper": derivative(upper)}
    error = max(abs(saved[k]-v) for k, v in expected.items())
    assert error < 1e-10
    assert saved["penalized_objective"] <= min(
        saved["upper_penalized_objective"], saved["market_binary_nll"])+1e-12
    return dict(alpha=alpha, max_error=error, supervision=len(keep))


def scalar_compose(row, raw_heads, steps, alphas, offset=0.):
    market = row["arms"]["market"]
    if all(s == 0 or a == 0 for s, a in zip(steps, alphas)):
        p = list(market)
    else:
        base = [market[1], market[0]/math.fsum((market[0], market[2]))]
        raw = [raw_heads[0][1], raw_heads[1][0]/math.fsum((raw_heads[1][0], raw_heads[1][2]))]
        d, h = [a if step == 0 or alpha == 0 else a+alpha*(b-a)
                for a, b, step, alpha in zip(base, raw, steps, alphas)]
        p = [(1-d)*h, d, (1-d)*(1-h)]
    if offset == 0:
        return p
    d = 1/(1+math.exp(-(math.log(p[1])-math.log1p(-p[1])+offset)))
    return [(1-d)*p[0]/(1-p[1]), d, (1-d)*p[2]/(1-p[1])]


def fit_predict(past, targets, spec, cache=None):
    assert cache is None or isinstance(cache, CheckpointCache)
    parent_ps, original, extra = parent_fit_predict(past, targets, spec, cache)
    meta = copy.deepcopy(original)
    meta["calibration_bound_policy"] = POLICY
    meta["selection_lambda"] = list(original["selected_lambda"])
    meta["calibration_shrink"] = []
    if not original["learned"]:
        return parent_ps, meta, {"parent_probabilities": parent_ps, "parent_meta": original,
                                "parent_extra": extra}
    lookup = {r["id"]: r for r in past}
    calibration = [lookup[k] for k in original["calibration_ids"]]
    assert all(r["date"] < targets[0]["date"] and r["league"] == targets[0]["league"]
               for r in calibration)
    points = {key: {p["steps"]: p["probabilities"][j] for p in record["checkpoints"]}
              for record in extra["oof_records"] for j, key in enumerate(record["target_ids"])}
    choices, raw = [], []
    for head, steps in enumerate(original["selected_steps"]):
        pp = [points[r["id"]][steps] for r in calibration]
        shrink = bounded_optimum(calibration, pp, head, original["selected_lambda"][head])
        choices.append(dict(steps=steps, shrink=shrink))
        raw.append(pp)
    cp = assemble(calibration, raw[0], raw[1], choices)
    offset, candidates = choose_offset(calibration, cp)
    full = {p["steps"]: p["probabilities"] for p in extra["full_extra"]["checkpoints"]}
    ps = assemble(targets, full[original["selected_steps"][0]],
                  full[original["selected_steps"][1]], choices, offset)
    meta.update(selected_lambda=[q["shrink"]["lambda"] for q in choices],
                selected_offset=offset, offset_candidates=candidates,
                calibration_shrink=[q["shrink"] for q in choices])
    return ps, meta, dict(parent_probabilities=parent_ps, parent_meta=original,
                         parent_extra=extra, calibration_raw=raw, calibration_probabilities=cp)


def independent_checks(past, targets, spec, ps, meta, extra):
    original = extra["parent_meta"]
    result = parent_checks(past, targets, spec, extra["parent_probabilities"], original,
                           extra["parent_extra"], poison=False)
    assert meta["calibration_bound_policy"] == POLICY
    assert meta["selection_lambda"] == original["selected_lambda"]
    for k in ("training_ids", "selection_ids", "calibration_ids", "selection_supervision_ids",
              "selection_checkpoints", "selected_steps", "oof_days", "learned", "cold_start_reasons"):
        assert meta[k] == original[k]
    if not meta["learned"]:
        assert ps == extra["parent_probabilities"] and not meta["calibration_shrink"]
        result["calibration_bound_checks"] = 0
        return result
    assert meta["full_fit"] == original["full_fit"]
    lookup = {r["id"]: r for r in past}
    calibration = [lookup[k] for k in meta["calibration_ids"]]
    assert all(r["date"] < targets[0]["date"] for r in calibration)
    assert len(meta["calibration_shrink"]) == 2
    by_id = {key: {p["steps"]: p["probabilities"][j] for p in record["checkpoints"]}
             for record in extra["parent_extra"]["oof_records"]
             for j, key in enumerate(record["target_ids"])}
    for head in (0, 1):
        assert extra["calibration_raw"][head] == [
            by_id[r["id"]][meta["selected_steps"][head]] for r in calibration]
        scalar_check(calibration, extra["calibration_raw"][head], head,
                     meta["calibration_shrink"][head], meta["selection_lambda"][head])
        assert meta["selected_lambda"][head] == meta["calibration_shrink"][head]["lambda"]
    cp = [scalar_compose(r, [p[i] for p in extra["calibration_raw"]],
                         meta["selected_steps"], meta["selected_lambda"])
          for i, r in enumerate(calibration)]
    assert max(abs(a-b) for p, q in zip(cp, extra["calibration_probabilities"])
               for a, b in zip(p, q)) < 1e-10
    weights = [.25 if r["season"] == "2025" else 1. for r in calibration]
    total = math.fsum(weights)
    top = lambda p: max(range(3), key=lambda c: p[c])
    original_top = [top(p) for p in cp]
    assert len(meta["offset_candidates"]) == len(OFFSETS)
    for offset, saved in zip(OFFSETS, meta["offset_candidates"]):
        pp = [scalar_compose(r, [p[i] for p in extra["calibration_raw"]],
                             meta["selected_steps"], meta["selected_lambda"], offset)
              for i, r in enumerate(calibration)]
        actual_top = [top(p) for p in pp]
        nll = math.fsum(-w*math.log(p[r["label"]])
                       for w, p, r in zip(weights, pp, calibration))/total
        accuracy = math.fsum(w*(c == r["label"])
                            for w, c, r in zip(weights, actual_top, calibration))/total
        changed = math.fsum(w*(a != b)
                           for w, a, b in zip(weights, actual_top, original_top))/total
        assert saved["offset"] == offset
        assert abs(saved["weighted_nll"]-nll) < 1e-10
        assert saved["weighted_accuracy"] == accuracy and saved["weighted_changed"] == changed
        assert saved["objective"] == accuracy-.05*changed
    candidates = meta["offset_candidates"]
    zero = next(r for r in candidates if r["offset"] == 0)
    assert all(r["eligible"] == (r["weighted_nll"] <= zero["weighted_nll"]+.01) for r in candidates)
    offset = min((r for r in candidates if r["eligible"]),
                 key=lambda r: (-r["objective"], abs(r["offset"]), r["offset"]))["offset"]
    assert offset == meta["selected_offset"]
    full = {p["steps"]: p["probabilities"] for p in extra["parent_extra"]["full_extra"]["checkpoints"]}
    calculated = [scalar_compose(r, [full[s][i] for s in meta["selected_steps"]],
                                 meta["selected_steps"], meta["selected_lambda"], offset)
                  for i, r in enumerate(targets)]
    assert max(abs(a-b) for p, q in zip(calculated, ps) for a, b in zip(p, q)) < 1e-10
    result["calibration_bound_checks"] = 2
    result["calibration_bound_offset_checks"] = len(OFFSETS)
    return result
