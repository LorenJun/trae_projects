"""第151轮仅以本赛季连续日期选择轮数、收缩与平局偏移。"""
import copy
import math
from scipy.optimize import brentq
from scripts.research.research_market_hierarchy_tree import full_fit, full_checks
from scripts.research.research_market_decision_core import shift, shrink_rows, choose_offset, OFFSETS
from scripts.research.research_market_shrink_core import optimal_weight

SPECS = {f"market_current151_{design}_depth{depth}": {"design": design, "depth": depth}
         for design in ("compact", "expanded") for depth in (1, 2)}


def partition(past, season):
    ordered = sorted(past, key=lambda r: (r["date"], r["id"]))
    days = sorted({r["date"] for r in ordered if r["season"] == season})
    if len(days) < 3:
        return ordered, [], [], (None, None), days
    a, b = days[3*len(days)//5], days[4*len(days)//5]
    assert a < b
    tuning = [r for r in ordered if r["date"] < a]
    selection = [r for r in ordered if a <= r["date"] < b]
    calibration = [r for r in ordered if r["date"] >= b]
    assert all(r["season"] == season for r in selection+calibration), "history_season_time_conflict"
    return tuning, selection, calibration, (a, b), days


def identity(past, targets):
    assert targets
    seasons = {r["season"] for r in targets}
    days = {r["date"] for r in targets}
    leagues = {r["league"] for r in targets}
    assert len(seasons) == len(days) == len(leagues) == 1
    assert all(r["date"] < targets[0]["date"] and r["league"] == targets[0]["league"] for r in past)
    return targets[0]["season"]


def fit_predict(past, targets, spec):
    season = identity(past, targets)
    tuning, selection, calibration, boundaries, days = partition(past, season)
    reasons = (["current_history_fewer_than3_days"] if len(days) < 3 else [])+(
        ["tuning_fewer_than30_rows"] if len(tuning) < 30 else [])+(
        ["tuning_missing_class"] if {r["label"] for r in tuning} != {0, 1, 2} else [])+(
        ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
        ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])
    meta = {"training_ids": [r["id"] for r in past], "boundaries": list(boundaries),
            "target_season": season, "current_history_days": days,
            "learned": not reasons, "cold_start_reasons": reasons,
            "selected_steps": 0, "selected_lambda": 0., "selected_offset": 0.,
            "selection_checkpoints": [], "offset_candidates": []}
    for name, rows in (("tuning", tuning), ("selection", selection), ("calibration", calibration)):
        meta[name+"_ids"] = [r["id"] for r in rows]
        meta[name+"_current_rows"] = sum(r["season"] == season for r in rows)
    if reasons:
        return [list(r["arms"]["market"]) for r in targets], meta, {}
    _, tm, te = full_fit(tuning, selection+calibration, spec)
    records = []
    for point in te["checkpoints"]:
        probabilities = point["probabilities"][:len(selection)]
        records.append({"steps": point["steps"], "probabilities": probabilities,
                        "shrink": optimal_weight(selection, probabilities)})
    chosen = min(records, key=lambda r: (r["shrink"]["weighted_nll"], r["steps"], r["shrink"]["lambda"]))
    steps, weight = chosen["steps"], chosen["shrink"]["lambda"]
    cp = next(p["probabilities"][len(selection):] for p in te["checkpoints"] if p["steps"] == steps)
    cp = shrink_rows(calibration, cp, weight)
    offset, offset_records = choose_offset(calibration, cp)
    qp, fm, fe = full_fit(past, targets, spec, steps=steps)
    ps = [shift(p, offset) for p in shrink_rows(targets, qp, weight)]
    assert all(all(math.isfinite(v) and v > 0 for v in p) and abs(math.fsum(p)-1) < 1e-10 for p in ps)
    meta.update(selected_steps=steps, selected_lambda=weight, selected_offset=offset,
                selection_checkpoints=records, offset_candidates=offset_records, tuning_fit=tm, full_fit=fm)
    return ps, meta, {"tuning_extra": te, "full_extra": fe,
                      "calibration_probabilities": cp, "unshrunk_targets": qp}


def independent_checks(past, targets, spec, ps, meta, extra):
    assert targets and len({r["season"] for r in targets}) == 1
    season = targets[0]["season"]
    assert len({r["date"] for r in targets}) == len({r["league"] for r in targets}) == 1
    assert all(r["date"] < targets[0]["date"] and r["league"] == targets[0]["league"] for r in past)
    ordered = sorted(past, key=lambda r: (r["date"], r["id"]))
    dates = sorted({r["date"] for r in ordered if r["season"] == season})
    if len(dates) >= 3:
        a, b = dates[3*len(dates)//5], dates[4*len(dates)//5]
        parts = ([r for r in ordered if r["date"] < a],
                 [r for r in ordered if a <= r["date"] < b],
                 [r for r in ordered if r["date"] >= b])
    else:
        a = b = None
        parts = (ordered, [], [])
    assert meta["target_season"] == season and meta["current_history_days"] == dates
    assert meta["training_ids"] == [r["id"] for r in past] and meta["boundaries"] == [a, b]
    for name, rows in zip(("tuning", "selection", "calibration"), parts):
        assert meta[name+"_ids"] == [r["id"] for r in rows]
        assert meta[name+"_current_rows"] == sum(r["season"] == season for r in rows)
    assert [r["id"] for rows in parts for r in rows] == [r["id"] for r in ordered]
    assert all(not {r["date"] for r in parts[i]} & {r["date"] for r in parts[j]}
               for i in range(3) for j in range(i))
    assert all(r["season"] == season for r in parts[1]+parts[2])
    assert all(max(r["date"] for r in parts[i]) < min(r["date"] for r in parts[j])
               for i in range(3) for j in range(i+1, 3) if parts[i] and parts[j])
    tuning, selection, calibration = parts
    reasons = (["current_history_fewer_than3_days"] if len(dates) < 3 else [])+(
        ["tuning_fewer_than30_rows"] if len(tuning) < 30 else [])+(
        ["tuning_missing_class"] if {r["label"] for r in tuning} != {0, 1, 2} else [])+(
        ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
        ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])
    assert meta["learned"] == (not reasons) and meta["cold_start_reasons"] == reasons
    checks = {"partition_checks": 1, "input_identity_checks": 1, "current_season_segment_checks": 2,
              "target_pollution_checks": 0, "calibration_supervision_isolation_checks": 0,
              "selection_supervision_isolation_checks": 0,
              "shrink_optimality_checks": 0, "offset_candidate_checks": 0, "max_scalar_error": 0.}
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets] and not extra
        assert meta["selected_steps"] == meta["selected_lambda"] == meta["selected_offset"] == 0
    else:
        te = extra["tuning_extra"]
        tc = full_checks(tuning, selection+calibration, spec, te["checkpoints"][-1]["probabilities"],
                         meta["tuning_fit"], te, poison=True)
        fc = full_checks(past, targets, spec, extra["unshrunk_targets"],
                         meta["full_fit"], extra["full_extra"], steps=meta["selected_steps"], poison=False)
        checks.update({"tuning_"+k: v for k, v in tc.items()})
        checks.update({"full_"+k: v for k, v in fc.items()})
        assert len(meta["selection_checkpoints"]) == len(te["checkpoints"]) == 6
        for point, record in zip(te["checkpoints"], meta["selection_checkpoints"]):
            qp = point["probabilities"][:len(selection)]
            assert record["steps"] == point["steps"] and record["probabilities"] == qp
            market = [r["arms"]["market"][r["label"]] for r in selection]
            delta = [p[r["label"]]-v for r, p, v in zip(selection, qp, market)]
            def derivative(t):
                return math.fsum(-d/(v+t*d) for v, d in zip(market, delta))/len(selection)
            weight = 0. if derivative(0) >= 0 else (
                1. if derivative(1) <= 0 else brentq(derivative, 0, 1, xtol=1e-14))
            assert abs(weight-record["shrink"]["lambda"]) < 1e-10
            loss = math.fsum(-math.log(v+record["shrink"]["lambda"]*d)
                             for v, d in zip(market, delta))/len(selection)
            assert abs(loss-record["shrink"]["weighted_nll"]) < 1e-10
            checks["shrink_optimality_checks"] += 1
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
        original = [max(range(3), key=lambda c: p[c]) for p in cp]
        scores = []
        assert len(meta["offset_candidates"]) == len(OFFSETS) == 13
        for record, offset in zip(meta["offset_candidates"], OFFSETS):
            assert record["offset"] == offset
            qp = [scalar_shift(p, offset) for p in cp]
            choices = [max(range(3), key=lambda c: p[c]) for p in qp]
            loss = math.fsum(-math.log(p[r["label"]]) for p, r in zip(qp, calibration))/len(calibration)
            acc = sum(c == r["label"] for c, r in zip(choices, calibration))/len(calibration)
            changed = sum(c != a for c, a in zip(choices, original))/len(calibration)
            assert abs(loss-record["weighted_nll"]) < 1e-10
            assert acc == record["weighted_accuracy"] and changed == record["weighted_changed"]
            assert record["objective"] == acc-.05*changed
            scores.append((offset, acc-.05*changed, loss))
            checks["offset_candidate_checks"] += 1
        zero_loss = next(loss for offset, _, loss in scores if offset == 0)
        assert all(r["eligible"] == (r["weighted_nll"] <=
            next(q["weighted_nll"] for q in meta["offset_candidates"] if q["offset"] == 0)+.01)
            for r in meta["offset_candidates"])
        selected = min((s for s in scores if s[2] <= zero_loss+.01), key=lambda s: (-s[1], abs(s[0]), s[0]))
        assert selected[0] == meta["selected_offset"]
        for p, q in zip(shrink_rows(targets, extra["unshrunk_targets"], meta["selected_lambda"]), ps):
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
        polluted = copy.deepcopy(past)
        ids = set(meta["selection_ids"])
        for r in polluted:
            if r["id"] in ids:
                r["label"] = (r["label"]+1) % 3
        _, changed_meta, changed_extra = fit_predict(polluted, targets, spec)
        assert changed_meta["tuning_fit"] == meta["tuning_fit"]
        assert changed_extra["tuning_extra"]["checkpoints"] == te["checkpoints"]
        checks["selection_supervision_isolation_checks"] = 1
    polluted_targets = copy.deepcopy(targets)
    for row in polluted_targets:
        row.update(label=-999, goals=[999, 888], xg=[777, 666])
    pp, mm, _ = fit_predict(past, polluted_targets, spec)
    assert pp == ps and mm == meta
    checks["target_pollution_checks"] = 1
    return checks
