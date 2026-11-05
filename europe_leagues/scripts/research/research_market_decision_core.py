"""第149轮三段历史选择；校准段只影响平局决策偏移。"""
import math
from scripts.research.research_market_hierarchy_tree import full_fit
from scripts.research.research_market_shrink_core import optimal_weight

SPECS = {f"market_decision149_{design}_depth{depth}": {"design": design, "depth": depth}
         for design in ("compact", "expanded") for depth in (1, 2)}
OFFSETS = tuple(i/10 for i in range(-4, 9))


def partition(past):
    ordered = sorted(past, key=lambda r: (r["date"], r["id"]))
    days = sorted({r["date"] for r in ordered})
    if not days:
        return [], [], [], (None, None)
    a, b = days[3*len(days)//5], days[4*len(days)//5]
    return ([r for r in ordered if r["date"] < a],
            [r for r in ordered if a <= r["date"] < b],
            [r for r in ordered if r["date"] >= b], (a, b))


def shift(p, offset):
    if offset == 0:
        return list(p)
    mass = p[1]*math.exp(offset)
    normalizer = 1-p[1]+mass
    return [p[0]/normalizer, mass/normalizer, p[2]/normalizer]


def shrink_rows(rows, ps, weight):
    if weight == 0:
        return [list(r["arms"]["market"]) for r in rows]
    return [[(1-weight)*a+weight*b for a, b in zip(r["arms"]["market"], p)]
            for r, p in zip(rows, ps)]


def choose_offset(rows, ps):
    assert len(rows) == len(ps) and rows
    weights = [.25 if r["season"] == "2025" else 1. for r in rows]
    total = math.fsum(weights)
    original = [max(range(3), key=lambda c: p[c]) for p in ps]
    records = []
    for offset in OFFSETS:
        qs = [shift(p, offset) for p in ps]
        choices = [max(range(3), key=lambda c: p[c]) for p in qs]
        nll = math.fsum(-w*math.log(p[r["label"]])
                       for w, p, r in zip(weights, qs, rows))/total
        accuracy = math.fsum(w*(c == r["label"])
                            for w, c, r in zip(weights, choices, rows))/total
        changed = math.fsum(w*(a != b) for w, a, b in zip(weights, choices, original))/total
        records.append({"offset": offset, "weighted_nll": nll,
                        "weighted_accuracy": accuracy, "weighted_changed": changed,
                        "objective": accuracy-.05*changed})
    zero = next(r for r in records if r["offset"] == 0)
    for record in records:
        record["eligible"] = record["weighted_nll"] <= zero["weighted_nll"]+.01
    chosen = min((r for r in records if r["eligible"]),
                 key=lambda r: (-r["objective"], abs(r["offset"]), r["offset"]))
    return chosen["offset"], records


def fit_predict(past, targets, spec):
    tuning, selection, calibration, boundaries = partition(past)
    reasons = (["tuning_fewer_than30_rows"] if len(tuning) < 30 else [])+(
        ["tuning_missing_class"] if {r["label"] for r in tuning} != {0, 1, 2} else [])+(
        ["selection_fewer_than30_rows"] if len(selection) < 30 else [])+(
        ["calibration_fewer_than30_rows"] if len(calibration) < 30 else [])
    meta = {"training_ids": [r["id"] for r in past], "boundaries": list(boundaries),
            "learned": not reasons, "cold_start_reasons": reasons,
            "selected_steps": 0, "selected_lambda": 0., "selected_offset": 0.,
            "selection_checkpoints": [], "offset_candidates": []}
    for name, rows in (("tuning", tuning), ("selection", selection), ("calibration", calibration)):
        meta[name+"_ids"] = [r["id"] for r in rows]
        meta[name+"_current_rows"] = sum(r["season"] == "2026" for r in rows)
    if reasons:
        return [list(r["arms"]["market"]) for r in targets], meta, {}
    # Predict both withheld segments with identical trees; neither enters fitting.
    _, tm, te = full_fit(tuning, selection+calibration, spec)
    records = []
    for point in te["checkpoints"]:
        selected_ps = point["probabilities"][:len(selection)]
        records.append({"steps": point["steps"],
                        "probabilities": selected_ps,
                        "shrink": optimal_weight(selection, selected_ps)})
    chosen = min(records, key=lambda r: (r["shrink"]["weighted_nll"],
                                        r["steps"], r["shrink"]["lambda"]))
    steps, weight = chosen["steps"], chosen["shrink"]["lambda"]
    cp = next(p["probabilities"][len(selection):] for p in te["checkpoints"] if p["steps"] == steps)
    cp = shrink_rows(calibration, cp, weight)
    offset, offset_records = choose_offset(calibration, cp)
    qp, fm, fe = full_fit(past, targets, spec, steps=steps)
    ps = [shift(p, offset) for p in shrink_rows(targets, qp, weight)]
    assert all(all(math.isfinite(v) and v > 0 for v in p)
               and abs(math.fsum(p)-1) < 1e-10 for p in ps)
    meta.update(selected_steps=steps, selected_lambda=weight, selected_offset=offset,
                selection_checkpoints=records, offset_candidates=offset_records,
                tuning_fit=tm, full_fit=fm)
    return ps, meta, {"tuning_extra": te, "full_extra": fe,
                      "calibration_probabilities": cp, "unshrunk_targets": qp}


def independent_checks(past, targets, spec, ps, meta, extra):
    import copy
    from scipy.optimize import brentq
    from scripts.research.research_market_hierarchy_tree import full_checks
    ordered = sorted(past, key=lambda r: (r["date"], r["id"]))
    dates = sorted({r["date"] for r in ordered})
    a = dates[3*len(dates)//5] if dates else None
    b = dates[4*len(dates)//5] if dates else None
    parts = ([r for r in ordered if a and r["date"] < a],
             [r for r in ordered if a and a <= r["date"] < b],
             [r for r in ordered if b and r["date"] >= b])
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["boundaries"] == [a, b]
    covered = []
    for name, rows in zip(("tuning", "selection", "calibration"), parts):
        assert meta[name+"_ids"] == [r["id"] for r in rows]
        assert meta[name+"_current_rows"] == sum(r["season"] == "2026" for r in rows)
        covered.extend(meta[name+"_ids"])
    assert covered == [r["id"] for r in ordered]
    assert all(not {r["date"] for r in parts[i]} & {r["date"] for r in parts[j]}
               for i in range(3) for j in range(i))
    tuning, selection, calibration = parts
    reasons = (["tuning_fewer_than30_rows"] if len(tuning) < 30 else [])+(
        ["tuning_missing_class"] if {r["label"] for r in tuning} != {0, 1, 2} else [])+(
        ["selection_fewer_than30_rows"] if len(selection) < 30 else [])+(
        ["calibration_fewer_than30_rows"] if len(calibration) < 30 else [])
    assert meta["learned"] == (not reasons) and meta["cold_start_reasons"] == reasons
    checks = {"partition_checks": 1, "target_pollution_checks": 0,
              "calibration_supervision_isolation_checks": 0, "shrink_optimality_checks": 0,
              "offset_candidate_checks": 0, "max_scalar_error": 0.}
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets] and not extra
        assert meta["selected_steps"] == meta["selected_lambda"] == meta["selected_offset"] == 0
    else:
        withheld = selection+calibration
        te = extra["tuning_extra"]
        tc = full_checks(tuning, withheld, spec, te["checkpoints"][-1]["probabilities"],
                         meta["tuning_fit"], te, poison=True)
        fc = full_checks(past, targets, spec, extra["unshrunk_targets"],
                         meta["full_fit"], extra["full_extra"], steps=meta["selected_steps"], poison=False)
        checks.update({"tuning_"+k: v for k, v in tc.items()})
        checks.update({"full_"+k: v for k, v in fc.items()})
        w = [.25 if r["season"] == "2025" else 1. for r in selection]
        for point, record in zip(te["checkpoints"], meta["selection_checkpoints"]):
            qp = point["probabilities"][:len(selection)]
            assert record["steps"] == point["steps"] and record["probabilities"] == qp
            market = [r["arms"]["market"][r["label"]] for r in selection]
            delta = [p[r["label"]]-v for r, p, v in zip(selection, qp, market)]
            def derivative(t):
                return math.fsum(-ww*d/(v+t*d) for ww, v, d in zip(w, market, delta))/math.fsum(w)
            if derivative(0) >= 0:
                weight = 0.
            elif derivative(1) <= 0:
                weight = 1.
            else:
                weight = brentq(derivative, 0, 1, xtol=1e-14)
            assert abs(weight-record["shrink"]["lambda"]) < 1e-10
            loss = math.fsum(-ww*math.log(v+record["shrink"]["lambda"]*d)
                             for ww, v, d in zip(w, market, delta))/math.fsum(w)
            assert abs(loss-record["shrink"]["weighted_nll"]) < 1e-10
            checks["shrink_optimality_checks"] += 1
        assert checks["shrink_optimality_checks"] == 6
        chosen = min(meta["selection_checkpoints"], key=lambda r: (
            r["shrink"]["weighted_nll"], r["steps"], r["shrink"]["lambda"]))
        assert (meta["selected_steps"], meta["selected_lambda"]) == (
            chosen["steps"], chosen["shrink"]["lambda"])
        raw_cp = next(p["probabilities"][len(selection):] for p in te["checkpoints"]
                      if p["steps"] == meta["selected_steps"])
        cp = shrink_rows(calibration, raw_cp, meta["selected_lambda"])
        assert cp == extra["calibration_probabilities"]
        def scalar_shift(p, offset):
            if offset == 0:
                return list(p)
            z = math.log(p[1])-math.log1p(-p[1])+offset
            d = 1/(1+math.exp(-z))
            return [(1-d)*p[0]/(1-p[1]), d, (1-d)*p[2]/(1-p[1])]
        weights = [.25 if r["season"] == "2025" else 1. for r in calibration]
        total = math.fsum(weights)
        scores = []
        original = [max(range(3), key=lambda c: p[c]) for p in cp]
        for record, offset in zip(meta["offset_candidates"], OFFSETS):
            assert record["offset"] == offset
            qp = [scalar_shift(p, offset) for p in cp]
            choices = [max(range(3), key=lambda c: p[c]) for p in qp]
            loss = math.fsum(-ww*math.log(p[r["label"]])
                             for ww, p, r in zip(weights, qp, calibration))/total
            acc = math.fsum(ww*(c == r["label"]) for ww, c, r in zip(weights, choices, calibration))/total
            changed = math.fsum(ww*(c != a) for ww, c, a in zip(weights, choices, original))/total
            assert abs(loss-record["weighted_nll"]) < 1e-10
            assert acc == record["weighted_accuracy"] and changed == record["weighted_changed"]
            scores.append((offset, acc-.05*changed, loss))
            checks["offset_candidate_checks"] += 1
        assert len(scores) == 13
        zero_loss = next(loss for offset, _, loss in scores if offset == 0)
        for record in meta["offset_candidates"]:
            assert record["eligible"] == (record["weighted_nll"] <=
                next(r["weighted_nll"] for r in meta["offset_candidates"] if r["offset"] == 0)+.01)
        # Compute the independent minimizer; tolerance only accommodates equivalent sigmoid arithmetic.
        eligible = [s for s in scores if s[2] <= zero_loss+.01]
        selected = min(eligible, key=lambda s: (-s[1], abs(s[0]), s[0]))
        assert selected[0] == meta["selected_offset"]
        base = shrink_rows(targets, extra["unshrunk_targets"], meta["selected_lambda"])
        for p, q in zip(base, ps):
            error = max(abs(x-y) for x, y in zip(scalar_shift(p, meta["selected_offset"]), q))
            assert error < 1e-10
            checks["max_scalar_error"] = max(checks["max_scalar_error"], error)
        polluted = copy.deepcopy(past)
        ids = set(meta["calibration_ids"])
        for r in polluted:
            if r["id"] in ids:
                r["label"] = (r["label"]+1) % 3
        _, changed_meta, _ = fit_predict(polluted, targets, spec)
        for key in ("tuning_fit", "selection_checkpoints", "selected_steps", "selected_lambda"):
            assert changed_meta[key] == meta[key]
        checks["calibration_supervision_isolation_checks"] = 1
    polluted_targets = copy.deepcopy(targets)
    for row in polluted_targets:
        row.update(label=-999, goals=[999, 888], xg=[777, 666], season="1900")
    pp, mm, _ = fit_predict(past, polluted_targets, spec)
    assert pp == ps and mm == meta
    checks["target_pollution_checks"] = 1
    return checks
