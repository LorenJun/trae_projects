"""第146轮：严格历史验证联合选择轮数与连续概率收缩。"""
import copy
import math
import numpy as np
from scipy.optimize import brentq
from scripts.research.research_market_earlystop_core import partition, checkpoints
from scripts.research.research_market_tree_core import (
    fit_predict as full_fit, independent_checks as full_checks,
    scalar_softmax, traverse, vector)

SPECS = {f"market_shrink146_{design}_depth{depth}": {"design": design, "depth": depth}
         for design in ("compact", "expanded") for depth in (1, 2)}


def optimal_weight(validation, probabilities):
    p = np.asarray([r["arms"]["market"] for r in validation])
    q = np.asarray(probabilities)
    y = np.asarray([r["label"] for r in validation])
    w = np.asarray([.25 if r["season"] == "2025" else 1. for r in validation])
    a = p[np.arange(len(y)), y]
    d = q[np.arange(len(y)), y]-a
    def derivative(t):
        return float(np.sum(-w*d/(a+t*d))/w.sum())
    if np.all(d == 0) or derivative(0.) >= 0:
        chosen = 0.
    elif derivative(1.) <= 0:
        chosen = 1.
    else:
        low, high = 0., 1.
        for _ in range(60):
            middle = (low+high)/2
            if derivative(middle) > 0:
                high = middle
            else:
                low = middle
        chosen = (low+high)/2
    mix = (1-chosen)*p+chosen*q
    loss = float(np.average(-np.log(mix[np.arange(len(y)), y]), weights=w))
    return {"lambda": chosen, "weighted_nll": loss,
            "derivative_zero": derivative(0.), "derivative_one": derivative(1.)}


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
                     segment+"_classes": sorted({r["label"] for r in pool})})
    if reasons:
        return [r["arms"]["market"] for r in targets], meta, {}
    vp, tm, tt = full_fit(tuning, validation, spec)
    base = checkpoints(validation, {**tm, "design": spec["design"]}, tt)
    # Use exact market at zero steps; exp/log roundoff must not create a spurious direction.
    base[0]["probabilities"] = [r["arms"]["market"] for r in validation]
    records = [{**r, "shrink": optimal_weight(validation, r["probabilities"])} for r in base]
    selected = min(records, key=lambda r: (r["shrink"]["weighted_nll"],
                                          r["steps"], r["shrink"]["lambda"]))
    steps, shrink = selected["steps"], selected["shrink"]["lambda"]
    qp, fm, ft = full_fit(past, targets, spec, steps=steps)
    assert fm["learned"]
    ps = [((1-shrink)*np.asarray(r["arms"]["market"])+shrink*np.asarray(q)).tolist()
          for r, q in zip(targets, qp)]
    meta.update(tuning_fit=tm, full_fit=fm, validation_checkpoints=records,
                selected_steps=steps, selected_lambda=shrink)
    return ps, meta, {"tuning_trees": tt, "validation_final": vp,
                      "full_trees": ft, "unshrunk_targets": qp}


def independent_checks(past, targets, spec, ps, meta, extra, poison=True):
    ordered = sorted(past, key=lambda r: (r["date"], r["id"]))
    days = sorted({r["date"] for r in ordered})
    boundary = days[3*len(days)//4] if days else None
    tuning = [r for r in ordered if boundary and r["date"] < boundary]
    validation = [r for r in ordered if boundary and r["date"] >= boundary]
    assert meta["boundary"] == boundary
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["raw_training_rows"] == len(past)
    assert meta["tuning_ids"] == [r["id"] for r in tuning]
    assert meta["validation_ids"] == [r["id"] for r in validation]
    reasons = (["tuning_fewer_than30_rows"] if len(tuning) < 30 else [])+(
        ["tuning_missing_class"] if {r["label"] for r in tuning} != {0, 1, 2} else [])+(
        ["validation_fewer_than30_rows"] if len(validation) < 30 else [])
    assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
    result = {"partition_checks": 1, "target_pollution_checks": 0, "selection_checks": 0,
              "shrink_optimality_checks": 0, "validation_checkpoint_groups": 0,
              "max_checkpoint_probability_error": 0., "max_checkpoint_nll_error": 0.,
              "max_weight_error": 0., "selected_steps_sum": 0}
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets]
        assert not extra and not meta["validation_checkpoints"]
        assert meta["selected_steps"] == meta["selected_lambda"] == 0
    else:
        check = full_checks(tuning, validation, spec, extra["validation_final"],
                            meta["tuning_fit"], extra["tuning_trees"], poison=True)
        result.update({"tuning_"+k: v for k, v in check.items()})
        check = full_checks(past, targets, spec, extra["unshrunk_targets"], meta["full_fit"],
                            extra["full_trees"], steps=meta["selected_steps"], poison=False)
        result.update({"full_"+k: v for k, v in check.items()})
        xx = [[float(np.float32(v)) for v in vector(r, spec["design"])] for r in validation]
        z = [[math.log(v) for v in r["arms"]["market"]] for r in validation]
        w = [.25 if r["season"] == "2025" else 1. for r in validation]
        groups = 0
        for step in range(81):
            if step in (0, 5, 10, 20, 40, 80):
                p = [r["arms"]["market"] for r in validation]
                q = [scalar_softmax(a) for a in z] if step else p
                record = meta["validation_checkpoints"][groups]
                assert record["steps"] == step
                pe = float(np.max(np.abs(np.asarray(q)-record["probabilities"])))
                assert pe < 1e-10
                a = [r["arms"]["market"][r["label"]] for r in validation]
                d = [b[r["label"]]-aa for b, aa, r in zip(q, a, validation)]
                def derivative(t):
                    return math.fsum(-ww*dd/(aa+t*dd) for ww, aa, dd in zip(w, a, d))/math.fsum(w)
                if all(v == 0 for v in d) or derivative(0.) >= 0:
                    weight = 0.
                elif derivative(1.) <= 0:
                    weight = 1.
                else:
                    weight = brentq(derivative, 0., 1., xtol=1e-14)
                actual = record["shrink"]["lambda"]
                error = abs(weight-actual)
                assert error < 1e-10
                loss = math.fsum(-ww*math.log(aa+actual*dd) for ww, aa, dd in zip(w, a, d))/math.fsum(w)
                le = abs(loss-record["shrink"]["weighted_nll"])
                assert le < 1e-10
                for endpoint, key in ((0., "derivative_zero"), (1., "derivative_one")):
                    assert abs(derivative(endpoint)-record["shrink"][key]) < 1e-10
                result["max_checkpoint_probability_error"] = max(result["max_checkpoint_probability_error"], pe)
                result["max_checkpoint_nll_error"] = max(result["max_checkpoint_nll_error"], le)
                result["max_weight_error"] = max(result["max_weight_error"], error)
                groups += 1
            if step == 80:
                break
            updates = [[0.]*3 for _ in validation]
            for c, tree in enumerate(meta["tuning_fit"]["steps"][step]["classes"]):
                deltas = {leaf["id"]: leaf["update"] for leaf in tree["leaves"]}
                for i, row in enumerate(xx):
                    updates[i][c] = deltas[traverse(row, tree)]
            for i, update in enumerate(updates):
                center = math.fsum(update)/3
                z[i] = [a+.05*(b-center) for a, b in zip(z[i], update)]
        selected = min(meta["validation_checkpoints"], key=lambda r: (
            r["shrink"]["weighted_nll"], r["steps"], r["shrink"]["lambda"]))
        assert meta["selected_steps"] == selected["steps"]
        assert meta["selected_lambda"] == selected["shrink"]["lambda"]
        for r, q, p in zip(targets, extra["unshrunk_targets"], ps):
            scalar = [(1-meta["selected_lambda"])*a+meta["selected_lambda"]*b
                      for a, b in zip(r["arms"]["market"], q)]
            assert scalar == p
        result.update(selection_checks=1, shrink_optimality_checks=groups,
                      validation_checkpoint_groups=groups, selected_steps_sum=meta["selected_steps"])
    if poison:
        changed = copy.deepcopy(targets)
        for r in changed:
            r.update(label=-999, goals=[999, 888], xg=[777., 666.], season="1900",
                     process_statistics=[[999.]*8]*2, shot_statistics=[[999.]*13]*2)
        pp, mm, _ = fit_predict(past, changed, spec)
        assert pp == ps and mm == meta
        result["target_pollution_checks"] = 1
    return result
