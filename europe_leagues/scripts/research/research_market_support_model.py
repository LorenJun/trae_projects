"""第156轮完整模型；历史窗口不变，两个分支使用监督量惩罚选择。"""
import copy
import math

from scripts.research.research_market_current_core import identity
from scripts.research.research_market_prequential_core import fingerprint, numeric
from scripts.research.research_market_geometry_core import CheckpointCache
from scripts.research.research_market_geometry_tree import CHECKPOINTS, full_fit, full_checks
from scripts.research.research_market_recent_core import partition
from scripts.research.research_market_separate_core import supervision, assemble
from scripts.research.research_market_decision_core import choose_offset, OFFSETS
from scripts.research.research_market_support_core import optimum, choose

SPECS = {
    f"market_support156_{design}_depth{depth}": {"design": design, "depth": depth}
    for design in ("compact", "expanded") for depth in (1, 2)}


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
        chosen.append(choose(local))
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
    """不调用生产求根/选择/拼装：逐项标量复算并核对时序与底层树。"""
    season = identity(past, targets)
    days = sorted({r["date"] for r in past})[-20:]
    boundary = days[3*len(days)//4] if len(days) >= 3 else None
    recent = sorted((r for r in past if r["date"] in days), key=lambda r: (r["date"], r["id"]))
    selection = [r for r in recent if boundary and r["date"] < boundary]
    calibration = [r for r in recent if boundary and r["date"] >= boundary]
    supervised = [[r for r in selection if h == 0 or r["label"] != 1] for h in (0, 1)]
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["target_season"] == season and meta["recent_history_days"] == days
    assert meta["boundary"] == boundary
    assert meta["selection_ids"] == [r["id"] for r in selection]
    assert meta["calibration_ids"] == [r["id"] for r in calibration]
    assert meta["selection_supervision_ids"] == [[r["id"] for r in q] for q in supervised]
    assert not {r["date"] for r in selection} & {r["date"] for r in calibration}
    result = {"partition_checks": 1, "oof_day_identity_checks": 0,
              "binary_shrink_optimality_checks": 0, "support_penalty_checks": 0,
              "offset_candidate_checks": 0, "nll_factorization_checks": 0,
              "target_pollution_checks": 0, "calibration_to_selection_isolation_checks": 0,
              "max_scalar_error": 0.}
    reasons = (["recent_history_fewer_than3_days"] if len(days) < 3 else [])+(
        ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
        ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])+(
        ["selection_no_non_draw_supervision"] if not supervised[1] else [])
    if not reasons:
        assert len(extra["oof_records"]) == len(meta["oof_days"]) == len(days)
        invalid = []
        for day, record, receipt in zip(days, extra["oof_records"], meta["oof_days"]):
            train = [r for r in past if r["date"] < day]
            daily = [r for r in recent if r["date"] == day]
            assert len({r["season"] for r in daily}) == 1
            assert record["date"] == day < targets[0]["date"]
            assert record["league"] == targets[0]["league"] and record["season"] == daily[0]["season"]
            assert record["spec"] == spec
            assert record["training_ids"] == record["fit"]["training_ids"] == [r["id"] for r in train]
            assert record["target_ids"] == [r["id"] for r in daily]
            assert record["input_hash"] == fingerprint([numeric(r) for r in train+daily])
            assert receipt == {
                "date": day, "season": daily[0]["season"], "training_ids": record["training_ids"],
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
        reasons = ["oof_history_fit_ineligible:"+d for d in invalid]
    assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets]
        assert meta["selected_steps"] == [0, 0] and meta["selected_lambda"] == [0., 0.]
        assert meta["selected_offset"] == 0 and meta["selection_checkpoints"] == [[], []]
    else:
        by_id = {key: {p["steps"]: p["probabilities"][j] for p in r["checkpoints"]}
                 for r in extra["oof_records"] for j, key in enumerate(r["target_ids"])}
        def hp(p, h):
            return p[1] if h == 0 else p[0]/math.fsum((p[0], p[2]))
        def sw(r):
            assert r["season"] in ("2025", "2026")
            return .25 if r["season"] == "2025" else 1.
        chosen = []
        for h in (0, 1):
            rows = supervised[h]
            rho = 1/(sum(r["season"] == "2026" for r in rows)+8)
            weights = [sw(r) for r in rows]
            total = math.fsum(weights)
            base = [hp(r["arms"]["market"], h) for r in rows]
            labels = [r["label"] == (1 if h == 0 else 0) for r in rows]
            assert len(meta["selection_checkpoints"][h]) == 6
            for steps, record in zip(CHECKPOINTS, meta["selection_checkpoints"][h]):
                assert record["steps"] == steps
                assert record["probabilities"] == [by_id[r["id"]][steps] for r in selection]
                delta = [hp(by_id[r["id"]][steps], h)-a for r, a in zip(rows, base)]
                def derivative(alpha):
                    return math.fsum(w*d*(a+alpha*d-y)/((a+alpha*d)*(1-a-alpha*d))
                                     for w, d, a, y in zip(weights, delta, base, labels))/total+2*rho*alpha
                if derivative(0) >= 0:
                    alpha = 0.
                elif derivative(1) <= 0:
                    alpha = 1.
                else:
                    left, right = 0., 1.
                    for _ in range(80):
                        mid = (left+right)/2
                        if derivative(mid) < 0:
                            left = mid
                        else:
                            right = mid
                    alpha = (left+right)/2
                q = record["shrink"]
                error = abs(alpha-q["lambda"])
                assert error < 1e-10
                result["max_scalar_error"] = max(result["max_scalar_error"], error)
                loss = math.fsum(-w*(math.log(a+q["lambda"]*d) if y else
                                    math.log1p(-a-q["lambda"]*d))
                                 for w, a, d, y in zip(weights, base, delta, labels))/total
                assert abs(loss-q["binary_nll"]) < 1e-10
                assert abs(loss+rho*q["lambda"]**2-q["penalized_objective"]) < 1e-10
                assert q["rho"] == rho
                assert q["current_supervision_rows"] == sum(r["season"] == "2026" for r in rows)
                assert q["supervision_rows"] == len(rows) and q["effective_weight"] == total
                assert abs(derivative(0)-q["derivative_zero"]) < 1e-10
                assert abs(derivative(1)-q["derivative_one"]) < 1e-10
                if steps == 0:
                    assert q["lambda"] == 0
                result["binary_shrink_optimality_checks"] += 1
                result["support_penalty_checks"] += 1
            chosen.append(min(meta["selection_checkpoints"][h], key=lambda r: (
                r["shrink"]["penalized_objective"], r["steps"], r["shrink"]["lambda"])))
        assert meta["selected_steps"] == [q["steps"] for q in chosen]
        assert meta["selected_lambda"] == [q["shrink"]["lambda"] for q in chosen]
        def compose(row, points, offset=0.):
            market = row["arms"]["market"]
            if all(q["steps"] == 0 or q["shrink"]["lambda"] == 0 for q in chosen):
                raw = list(market)
            else:
                heads = []
                for h, q in enumerate(chosen):
                    a, alpha = hp(market, h), q["shrink"]["lambda"]
                    heads.append(a if q["steps"] == 0 or alpha == 0 else
                                 (1-alpha)*a+alpha*hp(points[q["steps"]], h))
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
        total = math.fsum(sw(r) for r in calibration)
        scores = []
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
        zero = next(q[2] for q in scores if q[0] == 0)
        assert min((q for q in scores if q[2] <= zero+.01),
                   key=lambda q: (-q[1], abs(q[0]), q[0]))[0] == meta["selected_offset"]
        assert all(q["eligible"] == (q["weighted_nll"] <= zero+.01) for q in meta["offset_candidates"])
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
        total = math.fsum(sw(r) for r in selection)
        loss = math.fsum(-sw(r)*math.log(p[r["label"]]) for r, p in zip(selection, pp))/total
        mass = math.fsum(sw(r) for r in supervised[1])/total
        assert abs(loss-chosen[0]["shrink"]["binary_nll"]-
                   mass*chosen[1]["shrink"]["binary_nll"]) < 1e-10
        result["nll_factorization_checks"] = 1
        if poison:
            altered = copy.deepcopy(past)
            for row in altered:
                if row["id"] in set(meta["calibration_ids"]):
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
