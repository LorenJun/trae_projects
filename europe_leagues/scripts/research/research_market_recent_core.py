"""第155轮最近20个历史比赛日OOF，混合季加权分支选轮。"""
import copy
import math

import numpy as np
from scipy.optimize import brentq

from scripts.research.research_market_current_core import identity
from scripts.research.research_market_prequential_core import fingerprint, numeric
from scripts.research.research_market_geometry_core import CheckpointCache
from scripts.research.research_market_geometry_tree import CHECKPOINTS, full_fit, full_checks
from scripts.research.research_market_separate_core import head_probability, supervision, assemble
from scripts.research.research_market_decision_core import choose_offset, OFFSETS

SPECS = {
    f"market_recent155_{design}_depth{depth}": {"design": design, "depth": depth}
    for design in ("compact", "expanded") for depth in (1, 2)}


def weight(row):
    assert row["season"] in ("2025", "2026")
    return .25 if row["season"] == "2025" else 1.


def partition(past):
    days = sorted({r["date"] for r in past})[-20:]
    selected = sorted((r for r in past if r["date"] in days), key=lambda r: (r["date"], r["id"]))
    boundary = days[3*len(days)//4] if len(days) >= 3 else None
    selection = [r for r in selected if boundary and r["date"] < boundary]
    calibration = [r for r in selected if boundary and r["date"] >= boundary]
    return selection, calibration, days, boundary


def optimum(rows, probabilities, head):
    assert rows and len(rows) == len(probabilities)
    keep = [i for i, r in enumerate(rows) if head == 0 or r["label"] != 1]
    assert keep, "no_conditional_supervision"
    base = np.asarray([head_probability(rows[i]["arms"]["market"], head) for i in keep])
    delta = np.asarray([head_probability(probabilities[i], head) for i in keep])-base
    y = np.asarray([rows[i]["label"] == (1 if head == 0 else 0) for i in keep])
    w = np.asarray([weight(rows[i]) for i in keep])

    def derivative(alpha):
        p = base+alpha*delta
        return float(np.sum(w*delta*(p-y)/(p*(1-p)))/w.sum())

    d0, d1 = derivative(0.), derivative(1.)
    alpha = 0. if d0 >= 0 else (
        1. if d1 <= 0 else float(brentq(derivative, 0, 1, xtol=1e-14)))
    p = base+alpha*delta
    loss = float(np.sum(w*-np.where(y, np.log(p), np.log1p(-p)))/w.sum())
    return {"lambda": alpha, "binary_nll": loss, "derivative_zero": d0,
            "derivative_one": d1, "supervision_rows": len(keep),
            "effective_weight": float(w.sum())}


def fit_predict(past, targets, spec, cache=None):
    season = identity(past, targets)
    assert len({r["id"] for r in past+targets}) == len(past+targets)
    selection, calibration, days, boundary = partition(past)
    reasons = (["recent_history_fewer_than3_days"] if len(days) < 3 else [])+(
        ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
        ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])+(
        ["selection_no_non_draw_supervision"] if not supervision(selection, 1) else [])
    meta = {
        "training_ids": [r["id"] for r in past], "target_season": season,
        "recent_history_days": days, "boundary": boundary,
        "selection_ids": [r["id"] for r in selection],
        "calibration_ids": [r["id"] for r in calibration],
        "selection_supervision_ids": [[r["id"] for r in supervision(selection, h)] for h in (0, 1)],
        "learned": False, "cold_start_reasons": reasons,
        "selected_steps": [0, 0], "selected_lambda": [0., 0.], "selected_offset": 0.,
        "selection_checkpoints": [[], []], "offset_candidates": [], "oof_days": []}
    if reasons:
        return [list(r["arms"]["market"]) for r in targets], meta, {}
    cache = cache if cache is not None else CheckpointCache(past)
    expected = [r for r in cache.pool if r["league"] == targets[0]["league"]
                and r["date"] < targets[0]["date"]]
    assert [numeric(r) for r in expected] == [numeric(r) for r in past], "oof_cache_history_conflict"
    records = []
    for day in days:
        seasons = {r["season"] for r in past if r["date"] == day}
        assert len(seasons) == 1, "oof_day_season_conflict"
        records.append(cache.get(targets[0]["league"], next(iter(seasons)), day, spec))
    meta["oof_days"] = [
        {"date": r["date"], "season": r["season"], "training_ids": r["training_ids"],
         "target_ids": r["target_ids"], "learned": r["fit"]["learned"],
         "cold_start_reasons": r["fit"]["cold_start_reasons"], "record_hash": fingerprint(r)}
        for r in records]
    invalid = [r["date"] for r in records if not r["fit"]["learned"]]
    if invalid:
        meta["cold_start_reasons"] = ["oof_history_fit_ineligible:"+d for d in invalid]
        return [list(r["arms"]["market"]) for r in targets], meta, {"oof_records": records}
    by_id = {key: {p["steps"]: p["probabilities"][j] for p in r["checkpoints"]}
             for r in records for j, key in enumerate(r["target_ids"])}
    points, chosen = [], []
    for head in (0, 1):
        local = []
        for steps in CHECKPOINTS:
            pp = [by_id[r["id"]][steps] for r in selection]
            local.append({"steps": steps, "probabilities": pp,
                          "shrink": optimum(selection, pp, head)})
        chosen.append(min(local, key=lambda r: (
            r["shrink"]["binary_nll"], r["steps"], r["shrink"]["lambda"])))
        points.append(local)
    steps = [q["steps"] for q in chosen]
    cp = assemble(calibration, [by_id[r["id"]][steps[0]] for r in calibration],
                  [by_id[r["id"]][steps[1]] for r in calibration], chosen)
    offset, candidates = choose_offset(calibration, cp)
    qp, fm, fe = full_fit(past, targets, spec, steps=max(steps))
    assert fm["learned"]
    full_points = {p["steps"]: p["probabilities"] for p in fe["checkpoints"]}
    ps = assemble(targets, full_points[steps[0]], full_points[steps[1]], chosen, offset)
    meta.update(learned=True, selected_steps=steps,
                selected_lambda=[q["shrink"]["lambda"] for q in chosen], selected_offset=offset,
                selection_checkpoints=points, offset_candidates=candidates, full_fit=fm)
    return ps, meta, {"oof_records": records, "full_extra": fe,
                      "unshrunk_targets": qp, "calibration_probabilities": cp}


def independent_checks(past, targets, spec, ps, meta, extra, poison=True):
    season = identity(past, targets)
    dates = sorted({r["date"] for r in past})[-20:]
    boundary = dates[3*len(dates)//4] if len(dates) >= 3 else None
    selected = sorted((r for r in past if r["date"] in dates), key=lambda r: (r["date"], r["id"]))
    selection = [r for r in selected if boundary and r["date"] < boundary]
    calibration = [r for r in selected if boundary and r["date"] >= boundary]
    supervised = [[r for r in selection if h == 0 or r["label"] != 1] for h in (0, 1)]
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["target_season"] == season and meta["recent_history_days"] == dates
    assert meta["boundary"] == boundary
    assert meta["selection_ids"] == [r["id"] for r in selection]
    assert meta["calibration_ids"] == [r["id"] for r in calibration]
    assert meta["selection_supervision_ids"] == [[r["id"] for r in rows] for rows in supervised]
    assert not {r["date"] for r in selection} & {r["date"] for r in calibration}
    result = {"partition_checks": 1, "oof_day_identity_checks": 0,
              "binary_shrink_optimality_checks": 0, "offset_candidate_checks": 0,
              "nll_factorization_checks": 0, "target_pollution_checks": 0,
              "calibration_to_selection_isolation_checks": 0, "max_scalar_error": 0.}
    reasons = (["recent_history_fewer_than3_days"] if len(dates) < 3 else [])+(
        ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
        ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])+(
        ["selection_no_non_draw_supervision"] if not supervised[1] else [])
    if not reasons:
        assert len(extra["oof_records"]) == len(meta["oof_days"]) == len(dates)
        invalid = []
        for day, record, receipt in zip(dates, extra["oof_records"], meta["oof_days"]):
            train = [r for r in past if r["date"] < day]
            daily = [r for r in selected if r["date"] == day]
            assert len({r["season"] for r in daily}) == 1
            daily_season = daily[0]["season"]
            assert record["date"] == day < targets[0]["date"]
            assert record["league"] == targets[0]["league"] and record["season"] == daily_season
            assert record["spec"] == spec
            assert record["training_ids"] == record["fit"]["training_ids"] == [r["id"] for r in train]
            assert record["target_ids"] == [r["id"] for r in daily]
            assert record["input_hash"] == fingerprint([numeric(r) for r in train+daily])
            assert receipt == {
                "date": day, "season": daily_season, "training_ids": record["training_ids"],
                "target_ids": record["target_ids"], "learned": record["fit"]["learned"],
                "cold_start_reasons": record["fit"]["cold_start_reasons"], "record_hash": fingerprint(record)}
            rr = (["fewer_than30_rows"] if len(train) < 30 else [])+(
                ["missing_class"] if {r["label"] for r in train} != {0, 1, 2} else [])
            assert record["fit"]["cold_start_reasons"] == rr and record["fit"]["learned"] == (not rr)
            if rr:
                invalid.append(day)
            else:
                assert [p["steps"] for p in record["checkpoints"]] == list(CHECKPOINTS)
            result["oof_day_identity_checks"] += 1
        reasons = ["oof_history_fit_ineligible:"+day for day in invalid]
    assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets]
        assert meta["selected_steps"] == [0, 0] and meta["selected_lambda"] == [0., 0.]
        assert meta["selected_offset"] == 0 and meta["selection_checkpoints"] == [[], []]
    else:
        by_id = {key: {p["steps"]: p["probabilities"][j] for p in r["checkpoints"]}
                 for r in extra["oof_records"] for j, key in enumerate(r["target_ids"])}
        assert set(by_id) == {r["id"] for r in selected}
        def hp(p, h):
            return p[1] if h == 0 else p[0]/math.fsum((p[0], p[2]))
        def sw(r):
            assert r["season"] in ("2025", "2026")
            return .25 if r["season"] == "2025" else 1.
        chosen = []
        for head in (0, 1):
            assert len(meta["selection_checkpoints"][head]) == 6
            current = supervised[head]
            base = [hp(r["arms"]["market"], head) for r in current]
            y = [int(r["label"] == (1 if head == 0 else 0)) for r in current]
            w = [sw(r) for r in current]
            total = math.fsum(w)
            for steps, record in zip(CHECKPOINTS, meta["selection_checkpoints"][head]):
                assert record["steps"] == steps
                assert record["probabilities"] == [by_id[r["id"]][steps] for r in selection]
                delta = [hp(by_id[r["id"]][steps], head)-a for r, a in zip(current, base)]
                def derivative(alpha):
                    return math.fsum(ww*d*((a+alpha*d)-b)/((a+alpha*d)*(1-a-alpha*d))
                                     for ww, a, d, b in zip(w, base, delta, y))/total
                alpha = 0. if derivative(0) >= 0 else (
                    1. if derivative(1) <= 0 else brentq(derivative, 0, 1, xtol=1e-14))
                q = record["shrink"]
                error = abs(alpha-q["lambda"])
                assert error < 1e-10
                result["max_scalar_error"] = max(result["max_scalar_error"], error)
                loss = math.fsum(
                    -ww*(math.log(a+q["lambda"]*d) if b else math.log1p(-a-q["lambda"]*d))
                    for ww, a, d, b in zip(w, base, delta, y))/total
                assert abs(loss-q["binary_nll"]) < 1e-10
                assert q["supervision_rows"] == len(current) and q["effective_weight"] == total
                assert abs(derivative(0)-q["derivative_zero"]) < 1e-10
                assert abs(derivative(1)-q["derivative_one"]) < 1e-10
                result["binary_shrink_optimality_checks"] += 1
            chosen.append(min(meta["selection_checkpoints"][head], key=lambda r: (
                r["shrink"]["binary_nll"], r["steps"], r["shrink"]["lambda"])))
        assert meta["selected_steps"] == [q["steps"] for q in chosen]
        assert meta["selected_lambda"] == [q["shrink"]["lambda"] for q in chosen]
        def compose(row, points, offset=0.):
            market = row["arms"]["market"]
            if all(c["steps"] == 0 or c["shrink"]["lambda"] == 0 for c in chosen):
                raw = list(market)
            else:
                heads = []
                for h, choice in enumerate(chosen):
                    a, alpha = hp(market, h), choice["shrink"]["lambda"]
                    heads.append(a if choice["steps"] == 0 or alpha == 0 else
                                 (1-alpha)*a+alpha*hp(points[choice["steps"]], h))
                d, h = heads
                raw = [(1-d)*h, d, (1-d)*(1-h)]
            if offset == 0:
                return raw
            d = 1/(1+math.exp(-(math.log(raw[1])-math.log1p(-raw[1])+offset)))
            return [(1-d)*raw[0]/(1-raw[1]), d, (1-d)*raw[2]/(1-raw[1])]
        cp = [compose(r, by_id[r["id"]]) for r in calibration]
        assert max(abs(a-b) for p, q in zip(cp, extra["calibration_probabilities"])
                   for a, b in zip(p, q)) < 1e-10
        original = [max(range(3), key=lambda c: p[c]) for p in cp]
        scores, total = [], math.fsum(sw(r) for r in calibration)
        assert len(meta["offset_candidates"]) == len(OFFSETS)
        for offset, record in zip(OFFSETS, meta["offset_candidates"]):
            pp = [compose(r, by_id[r["id"]], offset) for r in calibration]
            choices = [max(range(3), key=lambda c: p[c]) for p in pp]
            loss = math.fsum(-sw(r)*math.log(p[r["label"]]) for r, p in zip(calibration, pp))/total
            acc = math.fsum(sw(r)*(c == r["label"]) for r, c in zip(calibration, choices))/total
            changed = math.fsum(sw(r)*(a != b) for r, a, b in zip(calibration, choices, original))/total
            assert record["offset"] == offset and abs(record["weighted_nll"]-loss) < 1e-10
            assert record["weighted_accuracy"] == acc and record["weighted_changed"] == changed
            assert record["objective"] == acc-.05*changed
            scores.append((offset, acc-.05*changed, record["weighted_nll"]))
            result["offset_candidate_checks"] += 1
        zero = next(s[2] for s in scores if s[0] == 0)
        assert min((s for s in scores if s[2] <= zero+.01),
                   key=lambda s: (-s[1], abs(s[0]), s[0]))[0] == meta["selected_offset"]
        assert all(r["eligible"] == (r["weighted_nll"] <= zero+.01) for r in meta["offset_candidates"])
        checks = full_checks(past, targets, spec, extra["unshrunk_targets"], meta["full_fit"],
                             extra["full_extra"], steps=max(meta["selected_steps"]), poison=False)
        result.update({"full_"+key: value for key, value in checks.items()})
        points = {p["steps"]: p["probabilities"] for p in extra["full_extra"]["checkpoints"]}
        for j, (row, p) in enumerate(zip(targets, ps)):
            error = max(abs(a-b) for a, b in zip(
                compose(row, {s: q[j] for s, q in points.items()}, meta["selected_offset"]), p))
            assert error < 1e-10
            result["max_scalar_error"] = max(result["max_scalar_error"], error)
        pp = [compose(r, by_id[r["id"]]) for r in selection]
        loss = math.fsum(-sw(r)*math.log(p[r["label"]]) for r, p in zip(selection, pp))/math.fsum(
            sw(r) for r in selection)
        conditional_mass = math.fsum(sw(r) for r in supervised[1])/math.fsum(sw(r) for r in selection)
        assert abs(loss-chosen[0]["shrink"]["binary_nll"]-
                   conditional_mass*chosen[1]["shrink"]["binary_nll"]) < 1e-10
        result["nll_factorization_checks"] = 1
        if poison:
            altered = copy.deepcopy(past)
            ids = set(meta["calibration_ids"])
            for row in altered:
                if row["id"] in ids:
                    row["label"] = (row["label"]+1) % 3
            _, mm, ee = fit_predict(altered, targets, spec)
            for key in ("selection_checkpoints", "selected_steps", "selected_lambda"):
                assert mm[key] == meta[key]
            assert [r for r in extra["oof_records"] if r["date"] < boundary] == [
                r for r in ee["oof_records"] if r["date"] < boundary]
            result["calibration_to_selection_isolation_checks"] = 1
    if poison:
        changed = copy.deepcopy(targets)
        for row in changed:
            row.update(label=-999, goals=[999, 888], xg=[777, 666])
        pp, mm, _ = fit_predict(past, changed, spec)
        assert pp == ps and mm == meta
        result["target_pollution_checks"] = 1
    return result
