"""第144轮固定日期块分离的树结构与近期叶估计；不读取未来标签。"""
import copy
import math
import numpy as np
from scipy.special import softmax
from scripts.research.research_market_tree_core import (
    vector, fit_predict as full_fit, independent_checks as full_checks,
    traverse, scalar_softmax)

SPECS = {f"market_chronotree144_{method}_{design}_depth{depth}":
    {"method": method, "design": design, "depth": depth}
    for method in ("separated", "late_only") for design in ("compact", "expanded")
    for depth in (1, 2)}
POLICY = {"round": 144, "specs": SPECS, "steps": 80, "learning_rate": .05,
    "min_samples_leaf": 25, "seed": 143, "leaf_l2": .3, "leaf_clip": 2.,
    "minimum_estimation_leaf_rows": 10, "multiclass_factor": 2/3,
    "old_weight": .25, "separated_minimum_rows_per_segment": 60,
    "late_only_minimum_rows": 30, "required_segment_classes": [0, 1, 2],
    "date_boundary": "sorted_unique_prior_days[len(days)//2]",
    "same_day_cross_segment": False, "input_dtype": "float32",
    "offset": "log_actual_market", "league_independent": True,
    "same_beijing_day_exclusive": True, "full_target_denominator": 258,
    "training_pool": 1433, "inherited_arms": 198, "new_arms": 24,
    "untouched_holdout": False, "production_activation": False,
    "independent_split_search": False, "round94_role": "fixed_target_fusion_only"}


def partition(past):
    ordered = sorted(past, key=lambda r: (r["date"], r["id"]))
    days = sorted({r["date"] for r in ordered})
    boundary = days[len(days)//2] if days else None
    early = [r for r in ordered if r["date"] < boundary] if days else []
    late = [r for r in ordered if r["date"] >= boundary] if days else []
    return early, late, boundary


def fit_predict(past, targets, spec, steps=80):
    early, late, boundary = partition(past)
    reasons = []
    if spec["method"] == "separated":
        if len(past) < 30:
            reasons.append("fewer_than30_full_rows")
        for name, segment in (("early", early), ("late", late)):
            if len(segment) < 60:
                reasons.append(name+"_fewer_than60_rows")
            if {r["label"] for r in segment} != {0, 1, 2}:
                reasons.append(name+"_missing_class")
    else:
        if len(late) < 30:
            reasons.append("late_fewer_than30_rows")
        if {r["label"] for r in late} != {0, 1, 2}:
            reasons.append("late_missing_class")
    meta = {"training_ids": [r["id"] for r in past],
        "raw_training_rows": len(past), "learned": not reasons,
        "cold_start_reasons": reasons, "boundary": boundary,
        "early_ids": [r["id"] for r in early], "late_ids": [r["id"] for r in late],
        "early_rows": len(early), "late_rows": len(late),
        "early_classes": sorted({r["label"] for r in early}),
        "late_classes": sorted({r["label"] for r in late}),
        "early_current_rows": sum(r["season"] == "2026" for r in early),
        "late_current_rows": sum(r["season"] == "2026" for r in late),
        "estimation_steps": []}
    if reasons:
        return [r["arms"]["market"] for r in targets], meta, {}
    if spec["method"] == "late_only":
        ps, fitted, trees = full_fit(late, targets, spec, steps=steps)
        meta["late_fit"] = fitted
        return ps, meta, {"trees": trees}
    structural_ps, fitted, trees = full_fit(early, late+targets, spec, steps=steps)
    meta["early_fit"] = fitted
    x = np.asarray([vector(r, spec["design"]) for r in late+targets], dtype=np.float32)
    w = np.asarray([.25 if r["season"] == "2025" else 1. for r in late])
    y = np.asarray([r["label"] for r in late])
    z = np.log([r["arms"]["market"] for r in late+targets])
    n = len(late)
    for iteration, classes in enumerate(trees):
        p = softmax(z, axis=1)
        updates, records = np.zeros_like(z), []
        for c, tree in enumerate(classes):
            ids = tree.apply(x)
            leaves = []
            early_leaves = fitted["steps"][iteration]["classes"][c]["leaves"]
            for structural_leaf in early_leaves:
                leaf_id = structural_leaf["id"]
                mask = ids[:n] == leaf_id
                count = int(mask.sum())
                residual = float(np.sum(w[mask]*(np.eye(3)[y[mask], c]-p[:n][mask, c])))
                hessian = float(np.sum(w[mask]*p[:n][mask, c]*(1-p[:n][mask, c])))
                active = count >= 10
                delta = float(np.clip((2/3)*residual/(hessian+.3), -2, 2)) if active else 0.
                affected = [r["id"] for i, r in enumerate(targets) if ids[n+i] == leaf_id]
                leaves.append({"id": leaf_id, "n": count, "weight": float(w[mask].sum()),
                    "residual": residual, "hessian": hessian, "update": delta,
                    "active": active, "reason": None if active else "fewer_than10_estimation_rows",
                    "target_ids": affected})
                updates[ids == leaf_id, c] = delta
            records.append(leaves)
        updates -= updates.mean(axis=1, keepdims=True)
        z += .05*updates
        loss = float(np.average(-np.log(softmax(z[:n], axis=1)[np.arange(n), y]), weights=w))
        meta["estimation_steps"].append({"classes": records, "weighted_nll_after": loss})
    return softmax(z[n:], axis=1).tolist(), meta, {
        "trees": trees, "structural_predictions": structural_ps}


def independent_checks(past, targets, spec, ps, meta, extra, steps=80, poison=True):
    # Rebuild the date partition directly without using partition().
    days = sorted(set(r["date"] for r in past))
    boundary = days[len(days)//2] if days else None
    early = sorted([r for r in past if boundary and r["date"] < boundary],
        key=lambda r: (r["date"], r["id"]))
    late = sorted([r for r in past if boundary and r["date"] >= boundary],
        key=lambda r: (r["date"], r["id"]))
    assert meta["boundary"] == boundary
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["early_ids"] == [r["id"] for r in early]
    assert meta["late_ids"] == [r["id"] for r in late]
    assert not set(meta["early_ids"]) & set(meta["late_ids"])
    assert set(meta["early_ids"]+meta["late_ids"]) == set(meta["training_ids"])
    for name, segment in (("early", early), ("late", late)):
        assert meta[name+"_rows"] == len(segment)
        assert meta[name+"_classes"] == sorted({r["label"] for r in segment})
        assert meta[name+"_current_rows"] == sum(r["season"] == "2026" for r in segment)
    assert not set(r["date"] for r in early) & set(r["date"] for r in late)
    reasons = []
    if spec["method"] == "separated":
        if len(past) < 30:
            reasons.append("fewer_than30_full_rows")
        for name, segment in (("early", early), ("late", late)):
            if len(segment) < 60:
                reasons.append(name+"_fewer_than60_rows")
            if set(r["label"] for r in segment) != {0, 1, 2}:
                reasons.append(name+"_missing_class")
    else:
        if len(late) < 30:
            reasons.append("late_fewer_than30_rows")
        if set(r["label"] for r in late) != {0, 1, 2}:
            reasons.append("late_missing_class")
    assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
    result = {"partition_checks": 1, "target_pollution_checks": 0,
        "late_structure_pollution_checks": 0, "estimation_scalar_leaf_ids": 0,
        "estimation_leaf_statistics": 0, "estimation_weighted_nll_steps": 0,
        "estimation_centered_update_rows": 0, "sparse_estimation_leaves": 0,
        "max_estimation_statistic_error": 0., "max_estimation_probability_error": 0.}
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets] and not extra
    elif spec["method"] == "late_only":
        controls = full_checks(late, targets, spec, ps, meta["late_fit"],
            extra["trees"], steps=steps, poison=False)
        result.update({"core_"+k: v for k, v in controls.items()})
    else:
        controls = full_checks(early, late+targets, spec, extra["structural_predictions"],
            meta["early_fit"], extra["trees"], steps=steps, poison=False)
        result.update({"core_"+k: v for k, v in controls.items()})
        assert len(meta["estimation_steps"]) == steps
        xx = [[float(np.float32(a)) for a in vector(r, spec["design"])] for r in late+targets]
        w = [.25 if r["season"] == "2025" else 1. for r in late]
        z = [[math.log(a) for a in r["arms"]["market"]] for r in late+targets]
        n = len(late)
        for iteration, record in enumerate(meta["estimation_steps"]):
            probabilities = [scalar_softmax(a) for a in z]
            updates = [[0.]*3 for _ in z]
            for c, leaves in enumerate(record["classes"]):
                tree_record = meta["early_fit"]["steps"][iteration]["classes"][c]
                ids = [traverse(row, tree_record) for row in xx]
                assert ids == extra["trees"][iteration][c].apply(np.asarray(xx, dtype=np.float32)).tolist()
                result["estimation_scalar_leaf_ids"] += len(ids)
                assert {a["id"] for a in leaves} == {a["id"] for a in tree_record["leaves"]}
                for leaf in leaves:
                    selected = [i for i in range(n) if ids[i] == leaf["id"]]
                    residual = math.fsum(w[i]*(float(late[i]["label"] == c)-probabilities[i][c])
                        for i in selected)
                    hessian = math.fsum(w[i]*probabilities[i][c]*(1-probabilities[i][c])
                        for i in selected)
                    active = len(selected) >= 10
                    delta = max(-2., min(2., (2/3)*residual/(hessian+.3))) if active else 0.
                    assert leaf["n"] == len(selected) and leaf["active"] == active
                    assert leaf["reason"] == (None if active else "fewer_than10_estimation_rows")
                    assert leaf["target_ids"] == [
                        r["id"] for i, r in enumerate(targets) if ids[n+i] == leaf["id"]]
                    result["sparse_estimation_leaves"] += not active
                    for key, value in (("weight", math.fsum(w[i] for i in selected)),
                            ("residual", residual), ("hessian", hessian), ("update", delta)):
                        err = abs(leaf[key]-value)
                        assert err < 2e-9, (key, err)
                        result["max_estimation_statistic_error"] = max(
                            result["max_estimation_statistic_error"], err)
                        result["estimation_leaf_statistics"] += 1
                    for i, leaf_id in enumerate(ids):
                        if leaf_id == leaf["id"]:
                            updates[i][c] = delta
            for i, update in enumerate(updates):
                center = math.fsum(update)/3
                centered = [a-center for a in update]
                assert abs(math.fsum(centered)) < 1e-14
                z[i] = [a+.05*b for a, b in zip(z[i], centered)]
            result["estimation_centered_update_rows"] += len(z)
            loss = math.fsum(-w[i]*math.log(scalar_softmax(z[i])[late[i]["label"]])
                for i in range(n))/math.fsum(w)
            assert abs(loss-record["weighted_nll_after"]) < 1e-10
            result["estimation_weighted_nll_steps"] += 1
        final = [scalar_softmax(row) for row in z[n:]]
        err = float(np.max(np.abs(np.asarray(final)-ps)))
        assert err < 1e-10
        result["max_estimation_probability_error"] = err
    zeros, _, _ = fit_predict(past, targets, spec, steps=0)
    np.testing.assert_allclose(zeros, [r["arms"]["market"] for r in targets], atol=5e-16, rtol=0)
    result["zero_step_market_checks"] = len(targets)
    if poison:
        changed = copy.deepcopy(targets)
        for r in changed:
            r.update(label=-999, goals=[999, 888], xg=[777., 666.], season="1900",
                process_statistics=[[999.]*8]*2, shot_statistics=[[999.]*13]*2)
        pp, mm, _ = fit_predict(past, changed, spec, steps=steps)
        assert pp == ps and mm == meta
        result["target_pollution_checks"] = 1
        if not reasons and spec["method"] == "separated":
            changed_past = copy.deepcopy(past)
            late_ids = set(meta["late_ids"])
            for r in changed_past:
                if r["id"] in late_ids:
                    r.update(label=(r["label"]+1) % 3, goals=[888, 777], xg=[666., 555.])
            _, changed_meta, changed_extra = fit_predict(changed_past, targets, spec, steps=steps)
            assert changed_meta["early_fit"] == meta["early_fit"]
            assert changed_extra["structural_predictions"] == extra["structural_predictions"]
            result["late_structure_pollution_checks"] = 1
    return result
