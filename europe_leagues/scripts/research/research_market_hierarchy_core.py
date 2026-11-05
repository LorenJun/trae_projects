"""第148轮两级树历史联合选轮与收缩；全目标输出。"""
import copy
import math
from scipy.optimize import brentq
from scripts.research.research_market_earlystop_core import partition
from scripts.research.research_market_shrink_core import optimal_weight
from scripts.research.research_market_hierarchy_tree import full_fit, full_checks

SPECS = {f"market_hierarchy148_{design}_depth{depth}": {"design": design, "depth": depth}
         for design in ("compact", "expanded") for depth in (1, 2)}


def fit_predict(past, targets, spec):
    tuning, validation, boundary = partition(past)
    reasons = (["tuning_fewer_than30_rows"] if len(tuning) < 30 else [])+(
        ["tuning_missing_class"] if {r["label"] for r in tuning} != {0, 1, 2} else [])+(
        ["validation_fewer_than30_rows"] if len(validation) < 30 else [])
    meta = {"training_ids": [r["id"] for r in past], "raw_training_rows": len(past),
            "boundary": boundary, "learned": not reasons, "cold_start_reasons": reasons,
            "selected_steps": 0, "selected_lambda": 0., "validation_checkpoints": []}
    for segment, pool in (("tuning", tuning), ("validation", validation)):
        meta.update({segment+"_ids": [r["id"] for r in pool], segment+"_rows": len(pool),
                     segment+"_current_rows": sum(r["season"] == "2026" for r in pool),
                     segment+"_conditional_effective_rows": sum(r["label"] != 1 for r in pool),
                     segment+"_classes": sorted({r["label"] for r in pool})})
    if reasons:
        return [r["arms"]["market"] for r in targets], meta, {}
    vp, tm, tt = full_fit(tuning, validation, spec)
    records = [{**r, "shrink": optimal_weight(validation, r["probabilities"])}
               for r in tt["checkpoints"]]
    selected = min(records, key=lambda r: (r["shrink"]["weighted_nll"],
                                          r["steps"], r["shrink"]["lambda"]))
    steps, shrink = selected["steps"], selected["shrink"]["lambda"]
    qp, fm, ft = full_fit(past, targets, spec, steps=steps)
    assert fm["learned"]
    ps = [[(1-shrink)*a+shrink*b for a, b in zip(r["arms"]["market"], q)]
          for r, q in zip(targets, qp)] if shrink else [r["arms"]["market"] for r in targets]
    assert all(all(v > 0 and math.isfinite(v) for v in p) and abs(math.fsum(p)-1.) < 1e-10 for p in ps)
    meta.update(tuning_fit=tm, full_fit=fm, validation_checkpoints=records,
                selected_steps=steps, selected_lambda=shrink)
    return ps, meta, {"tuning_extra": tt, "validation_final": vp,
                      "full_extra": ft, "unshrunk_targets": qp}


def independent_checks(past, targets, spec, ps, meta, extra, poison=True):
    ordered = sorted(past, key=lambda r: (r["date"], r["id"]))
    days = sorted({r["date"] for r in ordered})
    boundary = days[3*len(days)//4] if days else None
    tuning = [r for r in ordered if boundary and r["date"] < boundary]
    validation = [r for r in ordered if boundary and r["date"] >= boundary]
    assert meta["boundary"] == boundary and meta["training_ids"] == [r["id"] for r in past]
    assert meta["raw_training_rows"] == len(past)
    for segment, pool in (("tuning", tuning), ("validation", validation)):
        assert meta[segment+"_ids"] == [r["id"] for r in pool]
        assert meta[segment+"_rows"] == len(pool)
        assert meta[segment+"_classes"] == sorted({r["label"] for r in pool})
        assert meta[segment+"_current_rows"] == sum(r["season"] == "2026" for r in pool)
        assert meta[segment+"_conditional_effective_rows"] == sum(r["label"] != 1 for r in pool)
    assert not {r["date"] for r in tuning} & {r["date"] for r in validation}
    reasons = (["tuning_fewer_than30_rows"] if len(tuning) < 30 else [])+(
        ["tuning_missing_class"] if {r["label"] for r in tuning} != {0, 1, 2} else [])+(
        ["validation_fewer_than30_rows"] if len(validation) < 30 else [])
    assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
    result = {"partition_checks": 1, "target_pollution_checks": 0, "selection_checks": 0,
              "shrink_optimality_checks": 0, "validation_checkpoint_groups": 0,
              "max_checkpoint_nll_error": 0., "max_weight_error": 0., "selected_steps_sum": 0}
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets]
        assert not extra and not meta["validation_checkpoints"]
        assert meta["selected_steps"] == meta["selected_lambda"] == 0
    else:
        check = full_checks(tuning, validation, spec, extra["validation_final"],
                            meta["tuning_fit"], extra["tuning_extra"], poison=True)
        result.update({"tuning_"+k: v for k, v in check.items()})
        check = full_checks(past, targets, spec, extra["unshrunk_targets"], meta["full_fit"],
                            extra["full_extra"], steps=meta["selected_steps"], poison=False)
        result.update({"full_"+k: v for k, v in check.items()})
        w = [.25 if r["season"] == "2025" else 1. for r in validation]
        for actual, verified in zip(meta["validation_checkpoints"], extra["tuning_extra"]["checkpoints"]):
            assert actual["steps"] == verified["steps"] and actual["probabilities"] == verified["probabilities"]
            a = [r["arms"]["market"][r["label"]] for r in validation]
            d = [p[r["label"]]-v for r, p, v in zip(validation, verified["probabilities"], a)]
            def derivative(t):
                return math.fsum(-ww*dd/(aa+t*dd) for ww, aa, dd in zip(w, a, d))/math.fsum(w)
            if all(v == 0 for v in d) or derivative(0.) >= 0:
                weight = 0.
            elif derivative(1.) <= 0:
                weight = 1.
            else:
                weight = brentq(derivative, 0., 1., xtol=1e-14)
            shrink = actual["shrink"]
            error = abs(weight-shrink["lambda"])
            assert error < 1e-10
            loss = math.fsum(-ww*math.log(aa+shrink["lambda"]*dd) for ww, aa, dd in zip(w, a, d))/math.fsum(w)
            le = abs(loss-shrink["weighted_nll"])
            assert le < 1e-10
            for t, key in ((0., "derivative_zero"), (1., "derivative_one")):
                assert abs(derivative(t)-shrink[key]) < 1e-10
            result["max_checkpoint_nll_error"] = max(result["max_checkpoint_nll_error"], le)
            result["max_weight_error"] = max(result["max_weight_error"], error)
            result["shrink_optimality_checks"] += 1
        assert len(meta["validation_checkpoints"]) == 6
        selected = min(meta["validation_checkpoints"], key=lambda r: (
            r["shrink"]["weighted_nll"], r["steps"], r["shrink"]["lambda"]))
        assert (meta["selected_steps"], meta["selected_lambda"]) == (
            selected["steps"], selected["shrink"]["lambda"])
        for r, q, p in zip(targets, extra["unshrunk_targets"], ps):
            scalar = [(1-meta["selected_lambda"])*a+meta["selected_lambda"]*b
                      for a, b in zip(r["arms"]["market"], q)] if meta["selected_lambda"] else r["arms"]["market"]
            assert scalar == p
        result.update(selection_checks=1, validation_checkpoint_groups=6,
                      selected_steps_sum=meta["selected_steps"])
    if poison:
        changed = copy.deepcopy(targets)
        for r in changed:
            r.update(label=-999, goals=[999, 888], xg=[777., 666.], season="1900",
                     process_statistics=[[999.]*8]*2, shot_statistics=[[999.]*13]*2)
        pp, mm, _ = fit_predict(past, changed, spec)
        assert pp == ps and mm == meta
        result["target_pollution_checks"] = 1
    return result
