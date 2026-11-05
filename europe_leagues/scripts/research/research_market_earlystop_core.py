"""第145轮：仅用目标日前的历史验证段选择市场残差树训练轮数。"""
import copy
import math
import numpy as np
from scipy.special import softmax
from scripts.research.research_market_tree_core import (
    vector, fit_predict as full_fit, independent_checks as full_checks,
    scalar_softmax, traverse)

CHECKPOINTS = (0, 5, 10, 20, 40, 80)
SPECS = {f"market_earlystop145_{design}_depth{depth}":
    {"design": design, "depth": depth}
    for design in ("compact", "expanded") for depth in (1, 2)}
POLICY = {"round": 145, "specs": SPECS, "checkpoints": list(CHECKPOINTS),
    "validation_boundary": "sorted_unique_prior_days[3*len(days)//4]",
    "minimum_tuning_rows": 30, "minimum_validation_rows": 30,
    "required_tuning_classes": [0, 1, 2], "selection": "minimum_weighted_validation_nll",
    "tie_rule": "exact_equal_lower_steps", "full_history_refit": True,
    "steps_max": 80, "learning_rate": .05, "min_samples_leaf": 25,
    "seed": 143, "leaf_l2": .3, "leaf_clip": 2., "multiclass_factor": 2/3,
    "old_weight": .25, "offset": "log_actual_market", "input_dtype": "float32",
    "league_independent": True, "same_beijing_day_exclusive": True,
    "full_target_denominator": 258, "training_pool": 1433,
    "inherited_arms": 222, "new_arms": 12, "untouched_holdout": False,
    "production_activation": False, "independent_split_search": False,
    "round94_role": "fixed_target_fusion_only"}


def partition(past):
    ordered = sorted(past, key=lambda r: (r["date"], r["id"]))
    days = sorted({r["date"] for r in ordered})
    boundary = days[3*len(days)//4] if days else None
    tuning = [r for r in ordered if r["date"] < boundary] if days else []
    validation = [r for r in ordered if r["date"] >= boundary] if days else []
    return tuning, validation, boundary


def checkpoints(validation, fitted, trees):
    x = np.asarray([vector(r, fitted["design"]) for r in validation], dtype=np.float32)
    z = np.log([r["arms"]["market"] for r in validation])
    w = np.asarray([.25 if r["season"] == "2025" else 1. for r in validation])
    y = np.asarray([r["label"] for r in validation])
    records = []
    for step in range(81):
        if step in CHECKPOINTS:
            p = softmax(z, axis=1)
            loss = float(np.average(-np.log(p[np.arange(len(y)), y]), weights=w))
            records.append({"steps": step, "weighted_nll": loss, "probabilities": p.tolist()})
        if step == 80:
            break
        u = np.zeros_like(z)
        for c, tree in enumerate(trees[step]):
            ids = tree.apply(x)
            for leaf in fitted["steps"][step]["classes"][c]["leaves"]:
                u[ids == leaf["id"], c] = leaf["update"]
        u -= u.mean(axis=1, keepdims=True)
        z += .05*u
    return records


def fit_predict(past, targets, spec):
    tuning, validation, boundary = partition(past)
    reasons = []
    if len(tuning) < 30:
        reasons.append("tuning_fewer_than30_rows")
    if {r["label"] for r in tuning} != {0, 1, 2}:
        reasons.append("tuning_missing_class")
    if len(validation) < 30:
        reasons.append("validation_fewer_than30_rows")
    meta = {"training_ids": [r["id"] for r in past], "raw_training_rows": len(past),
        "boundary": boundary, "learned": not reasons, "cold_start_reasons": reasons,
        "selected_steps": 0, "validation_checkpoints": []}
    for segment, pool in (("tuning", tuning), ("validation", validation)):
        meta.update({segment+"_ids": [r["id"] for r in pool],
            segment+"_rows": len(pool), segment+"_classes": sorted({r["label"] for r in pool}),
            segment+"_current_rows": sum(r["season"] == "2026" for r in pool)})
    if reasons:
        return [r["arms"]["market"] for r in targets], meta, {}
    vp, tm, tt = full_fit(tuning, validation, spec)
    meta["tuning_fit"] = tm
    records = checkpoints(validation, {**tm, "design": spec["design"]}, tt)
    assert records[-1]["probabilities"] == vp
    meta["validation_checkpoints"] = records
    selected = min(records, key=lambda r: (r["weighted_nll"], r["steps"]))["steps"]
    ps, fm, ft = full_fit(past, targets, spec, steps=selected)
    assert fm["learned"]
    meta.update(selected_steps=selected, full_fit=fm)
    return ps, meta, {"tuning_trees": tt, "full_trees": ft, "validation_final": vp}


def independent_checks(past, targets, spec, ps, meta, extra, poison=True):
    ordered = sorted(past, key=lambda r: (r["date"], r["id"]))
    days = sorted(set(r["date"] for r in ordered))
    boundary = days[(len(days)*3)//4] if days else None
    tuning = [r for r in ordered if boundary and r["date"] < boundary]
    validation = [r for r in ordered if boundary and r["date"] >= boundary]
    assert meta["boundary"] == boundary
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["raw_training_rows"] == len(past)
    assert not set(r["date"] for r in tuning) & set(r["date"] for r in validation)
    assert set(r["id"] for r in tuning+validation) == set(meta["training_ids"])
    for segment, pool in (("tuning", tuning), ("validation", validation)):
        assert meta[segment+"_ids"] == [r["id"] for r in pool]
        assert meta[segment+"_rows"] == len(pool)
        assert meta[segment+"_classes"] == sorted({r["label"] for r in pool})
        assert meta[segment+"_current_rows"] == sum(r["season"] == "2026" for r in pool)
    reasons = []
    if len(tuning) < 30:
        reasons.append("tuning_fewer_than30_rows")
    if set(r["label"] for r in tuning) != {0, 1, 2}:
        reasons.append("tuning_missing_class")
    if len(validation) < 30:
        reasons.append("validation_fewer_than30_rows")
    assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
    result = {"partition_checks": 1, "target_pollution_checks": 0,
        "validation_structure_pollution_checks": 0, "validation_checkpoint_groups": 0,
        "selection_checks": 0, "selected_steps_sum": 0,
        "max_checkpoint_probability_error": 0., "max_checkpoint_nll_error": 0.}
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets]
        assert meta["selected_steps"] == 0 and not extra and not meta["validation_checkpoints"]
    else:
        checks = full_checks(tuning, validation, spec, extra["validation_final"],
            meta["tuning_fit"], extra["tuning_trees"], poison=True)
        result.update({"tuning_"+k: v for k, v in checks.items()})
        result["validation_structure_pollution_checks"] = checks["target_pollution_checks"]
        checks = full_checks(past, targets, spec, ps, meta["full_fit"],
            extra["full_trees"], steps=meta["selected_steps"], poison=False)
        result.update({"full_"+k: v for k, v in checks.items()})
        xx = [[float(np.float32(a)) for a in vector(r, spec["design"])] for r in validation]
        z = [[math.log(a) for a in r["arms"]["market"]] for r in validation]
        w = [.25 if r["season"] == "2025" else 1. for r in validation]
        expected = []
        for step in range(81):
            if step in (0, 5, 10, 20, 40, 80):
                p = [scalar_softmax(a) for a in z]
                loss = math.fsum(-w[i]*math.log(p[i][r["label"]])
                    for i, r in enumerate(validation))/math.fsum(w)
                record = meta["validation_checkpoints"][len(expected)]
                assert record["steps"] == step
                pe = float(np.max(np.abs(np.asarray(p)-record["probabilities"])))
                le = abs(loss-record["weighted_nll"])
                assert pe < 1e-10 and le < 1e-10
                result["max_checkpoint_probability_error"] = max(
                    result["max_checkpoint_probability_error"], pe)
                result["max_checkpoint_nll_error"] = max(result["max_checkpoint_nll_error"], le)
                result["validation_checkpoint_groups"] += 1
                expected.append((loss, step))
            if step == 80:
                break
            updates = [[0.]*3 for _ in validation]
            for c, record in enumerate(meta["tuning_fit"]["steps"][step]["classes"]):
                deltas = {leaf["id"]: leaf["update"] for leaf in record["leaves"]}
                for i, row in enumerate(xx):
                    updates[i][c] = deltas[traverse(row, record)]
            for i, update in enumerate(updates):
                mean = math.fsum(update)/3
                z[i] = [a+.05*(b-mean) for a, b in zip(z[i], update)]
        chosen = min(expected)[1]
        assert meta["selected_steps"] == chosen
        assert len(meta["full_fit"]["steps"]) == len(extra["full_trees"]) == chosen
        result["selection_checks"] = 1
        result["selected_steps_sum"] = chosen
    if poison:
        changed = copy.deepcopy(targets)
        for r in changed:
            r.update(label=-999, goals=[999, 888], xg=[777., 666.], season="1900",
                process_statistics=[[999.]*8]*2, shot_statistics=[[999.]*13]*2,
                future_results=[999])
        pp, mm, _ = fit_predict(past, changed, spec)
        assert pp == ps and mm == meta
        result["target_pollution_checks"] = 1
    return result
