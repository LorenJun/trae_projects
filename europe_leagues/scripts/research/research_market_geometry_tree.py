"""第153轮平局过程几何、原始方向条件树及独立标量复核。"""
import copy
import math
import numpy as np
from scipy.special import expit
from sklearn.tree import DecisionTreeRegressor
from scripts.research.research_market_tree_core import vector, traverse
from scripts.research.research_market_hierarchy_tree import (
    CHECKPOINTS, initial, combine, scalar_sigmoid, scalar_combine)

SPECS = {
    f"market_geometry153_{design}_depth{depth}": {"design": design, "depth": depth}
    for design in ("compact", "expanded") for depth in (1, 2)}


def draw_vector(row, design):
    v = row["change_features"]
    assert len(v) == 132 and design in ("compact", "expanded")
    h, a = v[60:84], v[84:108]
    assert v[108:132] == [x-y for x, y in zip(h, a)]
    e = [(v[60]+v[85])/2, (v[84]+v[61])/2,
         (v[64]+v[89])/2, (v[88]+v[65])/2,
         v[68]+v[92], v[69]+v[93]]
    result = [(x+y)/2 for x, y in zip(h, a)]
    result += [abs(x-y) for x, y in zip(h, a)]
    result += [e[0]+e[1], abs(e[0]-e[1]), e[2]+e[3], abs(e[2]-e[3]), e[4], e[5]]
    if design == "expanded":
        exposure = row["exposure_features"]
        assert len(exposure) == 64
        result += [abs(x) for x in exposure[:48]]+exposure[48:]
    assert len(result) == (54 if design == "compact" else 118)
    assert all(math.isfinite(x) for x in result)
    return result


def independent_vectors(row, design):
    v = row["change_features"]
    assert len(v) == 132 and all(
        v[108+j] == v[60+j]-v[84+j] for j in range(24))
    expected = [(v[60+j]+v[84+j])/2 for j in range(24)]
    expected += [abs(v[108+j]) for j in range(24)]
    xh, xa = (v[60]+v[85])/2, (v[84]+v[61])/2
    gh, ga = (v[64]+v[89])/2, (v[88]+v[65])/2
    expected += [xh+xa, abs(xh-xa), gh+ga, abs(gh-ga), v[68]+v[92], v[69]+v[93]]
    conditional = v[32:60]+v[108:132]+[
        xh, xa, gh, ga, v[68]+v[92], v[69]+v[93]]
    if design == "expanded":
        expected += [abs(row["exposure_features"][j]) for j in range(48)]
        expected += row["exposure_features"][48:64]
        conditional += row["exposure_features"]
    assert expected == draw_vector(row, design)
    assert conditional == vector(row, design)
    return expected, conditional


def full_fit(past, targets, spec, steps=80):
    assert isinstance(steps, int) and 0 <= steps <= 80
    reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
        ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])
    meta = {
        "training_ids": [r["id"] for r in past], "raw_training_rows": len(past),
        "learned": not reasons, "cold_start_reasons": reasons, "steps": [],
        "head_widths": [54, 58] if spec["design"] == "compact" else [118, 122],
        "draw_effective_rows": len(past),
        "conditional_effective_rows": sum(r["label"] != 1 for r in past)}
    if reasons:
        return [r["arms"]["market"] for r in targets], meta, {"trees": [], "checkpoints": []}
    xs = [np.asarray([constructor(r, spec["design"]) for r in past], dtype=np.float32)
          for constructor in (draw_vector, vector)]
    txs = [np.asarray([constructor(r, spec["design"]) for r in targets], dtype=np.float32)
           for constructor in (draw_vector, vector)]
    w = np.asarray([.25 if r["season"] == "2025" else 1. for r in past])
    labels = np.asarray([r["label"] for r in past])
    y = np.column_stack((labels == 1, labels == 0)).astype(float)
    hw = np.column_stack((w, w*(labels != 1)))
    z, tz = initial(past), initial(targets)
    trees = []
    points = [{"steps": 0, "probabilities": [r["arms"]["market"] for r in targets]}]
    for step in range(steps):
        p = expit(z)
        residuals = y-p
        u, tu = np.zeros_like(z), np.zeros_like(tz)
        records, fitted = [], []
        for head in range(2):
            tree = DecisionTreeRegressor(
                max_depth=spec["depth"], min_samples_leaf=25, random_state=143,
                criterion="squared_error")
            tree.fit(xs[head], residuals[:, head], sample_weight=hw[:, head])
            ids, tids = tree.apply(xs[head]), tree.apply(txs[head])
            leaves = []
            for leaf_id in sorted(set(ids.tolist())):
                mask = ids == leaf_id
                effective_mask = mask & (hw[:, head] > 0)
                ww, pp = hw[effective_mask, head], p[effective_mask, head]
                gradient = float(np.sum(ww*residuals[effective_mask, head]))
                hessian = float(np.sum(ww*pp*(1-pp)))
                delta = float(np.clip(gradient/(hessian+.3), -2., 2.))
                leaves.append({
                    "id": leaf_id, "n_all": int(mask.sum()),
                    "n_effective": int(np.count_nonzero(ww)),
                    "weight": float(ww.sum()), "gradient": gradient,
                    "hessian": hessian, "update": delta})
                u[mask, head] = delta
                tu[tids == leaf_id, head] = delta
            t = tree.tree_
            records.append({
                "left": t.children_left.tolist(), "right": t.children_right.tolist(),
                "feature": t.feature.tolist(), "threshold": t.threshold.tolist(),
                "tree_node_effective_n": t.n_node_samples.tolist(), "leaves": leaves})
            fitted.append(tree)
        z += .05*u
        tz += .05*tu
        q = np.asarray(combine(z))
        loss = float(np.average(-np.log(q[np.arange(len(labels)), labels]), weights=w))
        meta["steps"].append({"heads": records, "weighted_three_class_nll_after": loss})
        trees.append(fitted)
        if step+1 in CHECKPOINTS:
            points.append({"steps": step+1, "probabilities": combine(tz)})
    ps = combine(tz) if steps else [r["arms"]["market"] for r in targets]
    return ps, meta, {"trees": trees, "checkpoints": points}


def full_checks(past, targets, spec, ps, meta, extra, steps=80, poison=True):
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["raw_training_rows"] == meta["draw_effective_rows"] == len(past)
    assert meta["conditional_effective_rows"] == sum(r["label"] != 1 for r in past)
    assert meta["head_widths"] == (
        [54, 58] if spec["design"] == "compact" else [118, 122])
    reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
        ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])
    assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
    vectors = [independent_vectors(r, spec["design"]) for r in past+targets]
    result = {
        "tree_fits": 0, "leaf_newton_checks": 0, "zero_weight_semantic_checks": 0,
        "checkpoint_groups": 0, "target_pollution_checks": 0,
        "independent_head_vector_checks": len(vectors)*2,
        "max_probability_error": 0., "max_leaf_error": 0., "max_loss_error": 0.}
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets]
        assert not meta["steps"] and extra == {"trees": [], "checkpoints": []}
    else:
        assert len(meta["steps"]) == len(extra["trees"]) == steps
        xs = [[[float(np.float32(v)) for v in pair[head]] for pair in vectors]
              for head in range(2)]
        n = len(past)
        z, tz = initial(past).tolist(), initial(targets).tolist()
        w = [.25 if r["season"] == "2025" else 1. for r in past]
        groups = 0
        for step in range(steps+1):
            if step in CHECKPOINTS:
                expected = [scalar_combine(a) for a in tz] if step else [
                    r["arms"]["market"] for r in targets]
                record = extra["checkpoints"][groups]
                assert record["steps"] == step
                error = max(abs(a-b) for p, q in zip(expected, record["probabilities"])
                            for a, b in zip(p, q))
                assert error < 1e-10
                result["max_probability_error"] = max(result["max_probability_error"], error)
                groups += 1
            if step == steps:
                break
            updates, target_updates = [[0.]*2 for _ in past], [[0.]*2 for _ in targets]
            for head, tree in enumerate(meta["steps"][step]["heads"]):
                ids = [traverse(row, tree) for row in xs[head][:n]]
                tids = [traverse(row, tree) for row in xs[head][n:]]
                assert ids == extra["trees"][step][head].apply(
                    np.asarray(xs[head][:n], dtype=np.float32)).tolist()
                assert tids == extra["trees"][step][head].apply(
                    np.asarray(xs[head][n:], dtype=np.float32)).tolist()
                assert all(j < meta["head_widths"][head] for j in tree["feature"] if j >= 0)
                for leaf in tree["leaves"]:
                    indices = [i for i, v in enumerate(ids) if v == leaf["id"]]
                    effective = [i for i in indices if head == 0 or past[i]["label"] != 1]
                    assert leaf["n_all"] == len(indices) and leaf["n_effective"] == len(effective)
                    assert tree["tree_node_effective_n"][leaf["id"]] == len(effective)
                    if len(tree["left"]) > 1:
                        assert len(effective) >= 25
                    assert abs(leaf["weight"]-math.fsum(w[i] for i in effective)) < 1e-10
                    gradient = math.fsum(
                        w[i]*((past[i]["label"] == (1 if head == 0 else 0))
                              -scalar_sigmoid(z[i][head])) for i in effective)
                    hessian = math.fsum(
                        w[i]*scalar_sigmoid(z[i][head])*(1-scalar_sigmoid(z[i][head]))
                        for i in effective)
                    delta = max(-2., min(2., gradient/(hessian+.3)))
                    error = max(abs(delta-leaf["update"]), abs(gradient-leaf["gradient"]),
                                abs(hessian-leaf["hessian"]))
                    assert error < 1e-10
                    result["max_leaf_error"] = max(result["max_leaf_error"], error)
                    for i in indices:
                        updates[i][head] = delta
                    for i, v in enumerate(tids):
                        if v == leaf["id"]:
                            target_updates[i][head] = delta
                    result["leaf_newton_checks"] += 1
                    result["zero_weight_semantic_checks"] += head == 1
                result["tree_fits"] += 1
            z = [[a+.05*b for a, b in zip(row, u)] for row, u in zip(z, updates)]
            tz = [[a+.05*b for a, b in zip(row, u)] for row, u in zip(tz, target_updates)]
            loss = math.fsum(-w[i]*math.log(scalar_combine(row)[past[i]["label"]])
                             for i, row in enumerate(z))/math.fsum(w)
            error = abs(loss-meta["steps"][step]["weighted_three_class_nll_after"])
            assert error < 1e-10
            result["max_loss_error"] = max(result["max_loss_error"], error)
        expected = [scalar_combine(a) for a in tz] if steps else [
            r["arms"]["market"] for r in targets]
        error = max(abs(a-b) for p, q in zip(expected, ps) for a, b in zip(p, q))
        assert error < 1e-10
        result["max_probability_error"] = max(result["max_probability_error"], error)
        result["checkpoint_groups"] = groups
    if poison:
        changed = copy.deepcopy(targets)
        for r in changed:
            r.update(label=-999, goals=[999, 888], xg=[777., 666.], season="1900",
                     process_statistics=[[999.]*8]*2, shot_statistics=[[999.]*13]*2)
        pp, mm, _ = full_fit(past, changed, spec, steps)
        assert pp == ps and mm == meta
        result["target_pollution_checks"] = 1
    return result
