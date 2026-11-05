"""158统一季权重曲率树；独立标量验收不调用固定旧季权重验收器。"""
import copy
import math

import numpy as np
from scipy.special import expit
from sklearn.tree import DecisionTreeRegressor

from scripts.research.research_market_curvature_tree import split_supervision, SPLIT_OBJECTIVE
from scripts.research.research_market_geometry_tree import (
    CHECKPOINTS, draw_vector, vector, independent_vectors)
from scripts.research.research_market_tree_core import traverse
from scripts.research.research_market_hierarchy_tree import (
    initial, combine, scalar_sigmoid, scalar_combine)
from scripts.research.research_market_season_cap_weights import (
    weights, independent_weights, WEIGHT_POLICY)

ALGORITHM = "season_cap158_curvature_squared_error"
SPECS = {f"market_season_cap158_{design}_depth{depth}": {"design": design, "depth": depth}
         for design in ("compact", "expanded") for depth in (1, 2)}


def full_fit(past, targets, spec, steps=80):
    assert isinstance(steps, int) and 0 <= steps <= 80
    w, weight_meta = weights(past)
    reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
        ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])
    meta = {
        "training_ids": [r["id"] for r in past], "raw_training_rows": len(past),
        "learned": not reasons, "cold_start_reasons": reasons, "steps": [],
        "head_widths": [54, 58] if spec["design"] == "compact" else [118, 122],
        "draw_effective_rows": len(past),
        "conditional_effective_rows": sum(r["label"] != 1 for r in past),
        "split_objective": SPLIT_OBJECTIVE, "algorithm": ALGORITHM,
        "training_weight_policy": weight_meta}
    if reasons:
        return [r["arms"]["market"] for r in targets], meta, {"trees": [], "checkpoints": []}
    xs = [np.asarray([f(r, spec["design"]) for r in past], dtype=np.float32)
          for f in (draw_vector, vector)]
    txs = [np.asarray([f(r, spec["design"]) for r in targets], dtype=np.float32)
           for f in (draw_vector, vector)]
    labels = np.asarray([r["label"] for r in past])
    y = np.column_stack((labels == 1, labels == 0)).astype(float)
    z, tz = initial(past), initial(targets)
    trees, points = [], [{"steps": 0, "probabilities": [r["arms"]["market"] for r in targets]}]
    for step in range(steps):
        p = expit(z)
        u, tu = np.zeros_like(z), np.zeros_like(tz)
        records, fitted = [], []
        for head in range(2):
            pseudo, cw, hw = split_supervision(labels, p[:, head], w, head)
            tree = DecisionTreeRegressor(
                max_depth=spec["depth"], min_samples_leaf=25, random_state=143,
                criterion="squared_error")
            tree.fit(xs[head], pseudo, sample_weight=cw)
            ids, tids = tree.apply(xs[head]), tree.apply(txs[head])
            leaves = []
            for leaf_id in sorted(set(ids.tolist())):
                mask = ids == leaf_id
                effective = mask & (hw > 0)
                gradient = float(np.sum(hw[effective]*(y[effective, head]-p[effective, head])))
                hessian = float(np.sum(hw[effective]*p[effective, head]*(1-p[effective, head])))
                delta = float(np.clip(gradient/(hessian+.3), -2., 2.))
                leaves.append({
                    "id": leaf_id, "n_all": int(mask.sum()),
                    "n_effective": int(effective.sum()), "weight": float(hw[effective].sum()),
                    "gradient": gradient, "hessian": hessian, "update": delta})
                u[mask, head], tu[tids == leaf_id, head] = delta, delta
            t = tree.tree_
            records.append({
                "left": t.children_left.tolist(), "right": t.children_right.tolist(),
                "feature": t.feature.tolist(), "threshold": t.threshold.tolist(),
                "tree_node_effective_n": t.n_node_samples.tolist(), "leaves": leaves,
                "split_node_curvature_weight": t.weighted_n_node_samples.tolist(),
                "split_node_pseudo_mean": t.value[:, 0, 0].tolist(),
                "split_node_pseudo_variance": t.impurity.tolist()})
            fitted.append(tree)
        z += .05*u
        tz += .05*tu
        q = np.asarray(combine(z))
        loss = float(np.average(-np.log(q[np.arange(len(labels)), labels]), weights=w))
        meta["steps"].append({"heads": records, "weighted_three_class_nll_after": loss})
        trees.append(fitted)
        if step+1 in CHECKPOINTS:
            points.append({"steps": step+1, "probabilities": combine(tz)})
    return (combine(tz) if steps else [r["arms"]["market"] for r in targets],
            meta, {"trees": trees, "checkpoints": points})


def full_checks(past, targets, spec, ps, meta, extra, steps=80, poison=True):
    """每个节点、叶、检查点及NLL独立标量重算，权重由单独计数实现生成。"""
    w, wm = independent_weights(past)
    assert wm["policy"] == WEIGHT_POLICY
    assert set(meta["training_weight_policy"]) == set(wm)
    for key, value in wm.items():
        saved = meta["training_weight_policy"][key]
        assert (abs(saved-value) < 1e-10 if isinstance(value, float) else saved == value)
    assert meta["algorithm"] == ALGORITHM and meta["split_objective"] == SPLIT_OBJECTIVE
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["raw_training_rows"] == meta["draw_effective_rows"] == len(past)
    assert meta["conditional_effective_rows"] == sum(r["label"] != 1 for r in past)
    assert meta["head_widths"] == ([54, 58] if spec["design"] == "compact" else [118, 122])
    reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
        ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])
    assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
    vectors = [independent_vectors(r, spec["design"]) for r in past+targets]
    result = dict(
        tree_fits=0, leaf_newton_checks=0, zero_weight_semantic_checks=0,
        checkpoint_groups=0, target_pollution_checks=0,
        independent_head_vector_checks=2*len(vectors), season_weight_checks=len(past),
        weight_policy_checks=1, curvature_supervision_checks=0, curvature_node_checks=0,
        curvature_split_nonincrease_checks=0, max_probability_error=0.,
        max_leaf_error=0., max_loss_error=0., max_curvature_node_error=0.)
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets]
        assert not meta["steps"] and extra == {"trees": [], "checkpoints": []}
    else:
        assert len(meta["steps"]) == len(extra["trees"]) == steps
        xs = [[[float(np.float32(v)) for v in pair[head]] for pair in vectors]
              for head in range(2)]
        n = len(past)
        z, tz = initial(past).tolist(), initial(targets).tolist()
        group = 0
        for step in range(steps+1):
            if step in CHECKPOINTS:
                expected = [scalar_combine(a) for a in tz] if step else [
                    r["arms"]["market"] for r in targets]
                point = extra["checkpoints"][group]
                assert point["steps"] == step and len(point["probabilities"]) == len(targets)
                error = max(abs(a-b) for p, q in zip(expected, point["probabilities"])
                            for a, b in zip(p, q))
                assert error < 1e-10
                result["max_probability_error"] = max(result["max_probability_error"], error)
                group += 1
            if step == steps:
                break
            updates, target_updates = [[0., 0.] for _ in past], [[0., 0.] for _ in targets]
            for head, tree in enumerate(meta["steps"][step]["heads"]):
                p = [scalar_sigmoid(row[head]) for row in z]
                y = [int(r["label"] == (1 if head == 0 else 0)) for r in past]
                hw = [ww if head == 0 or r["label"] != 1 else 0. for r, ww in zip(past, w)]
                cw = [ww*pp*(1-pp) for ww, pp in zip(hw, p)]
                pseudo = [(yy-pp)/(pp*(1-pp)) for yy, pp in zip(y, p)]
                result["curvature_supervision_checks"] += n
                assert all(hw[i] == cw[i] == 0 for i, r in enumerate(past)
                           if head == 1 and r["label"] == 1)
                ids = [traverse(x, tree) for x in xs[head][:n]]
                tids = [traverse(x, tree) for x in xs[head][n:]]
                actual_tree = extra["trees"][step][head]
                assert ids == actual_tree.apply(np.asarray(xs[head][:n], dtype=np.float32)).tolist()
                assert tids == actual_tree.apply(np.asarray(xs[head][n:], dtype=np.float32)).tolist()
                assert all(j < meta["head_widths"][head] for j in tree["feature"] if j >= 0)
                members, values = {0: list(range(n))}, {}
                for node in range(len(tree["left"])):
                    indices = members[node]
                    effective = [i for i in indices if hw[i] > 0]
                    total = math.fsum(cw[i] for i in effective)
                    assert total > 0 and tree["tree_node_effective_n"][node] == len(effective)
                    mean = math.fsum(cw[i]*pseudo[i] for i in effective)/total
                    variance = math.fsum(cw[i]*(pseudo[i]-mean)**2 for i in effective)/total
                    saved = (tree["split_node_curvature_weight"][node],
                             tree["split_node_pseudo_mean"][node],
                             tree["split_node_pseudo_variance"][node])
                    error = max(abs(a-b)/max(1., abs(a))
                                for a, b in zip((total, mean, variance), saved))
                    assert error < 1e-9
                    result["max_curvature_node_error"] = max(result["max_curvature_node_error"], error)
                    result["curvature_node_checks"] += 1
                    values[node] = total, variance
                    left, right = tree["left"][node], tree["right"][node]
                    if left >= 0:
                        feature, threshold = tree["feature"][node], tree["threshold"][node]
                        members[left] = [i for i in indices if xs[head][i][feature] <= threshold]
                        members[right] = [i for i in indices if xs[head][i][feature] > threshold]
                assert set(ids) == {q["id"] for q in tree["leaves"]}
                for leaf in tree["leaves"]:
                    indices = members[leaf["id"]]
                    effective = [i for i in indices if hw[i] > 0]
                    assert leaf["n_all"] == len(indices) and leaf["n_effective"] == len(effective)
                    if len(tree["left"]) > 1:
                        assert len(effective) >= 25
                    assert abs(leaf["weight"]-math.fsum(hw[i] for i in effective)) < 1e-10
                    gradient = math.fsum(hw[i]*(y[i]-p[i]) for i in effective)
                    hessian = math.fsum(cw[i] for i in effective)
                    delta = max(-2., min(2., gradient/(hessian+.3)))
                    error = max(abs(delta-leaf["update"]), abs(gradient-leaf["gradient"]),
                                abs(hessian-leaf["hessian"]))
                    assert error < 1e-10
                    result["max_leaf_error"] = max(result["max_leaf_error"], error)
                    for i in indices:
                        updates[i][head] = delta
                    for i, leaf_id in enumerate(tids):
                        if leaf_id == leaf["id"]:
                            target_updates[i][head] = delta
                    result["leaf_newton_checks"] += 1
                    result["zero_weight_semantic_checks"] += head == 1
                for node, (total, variance) in values.items():
                    left, right = tree["left"][node], tree["right"][node]
                    if left >= 0:
                        child = math.fsum(values[j][0]*values[j][1] for j in (left, right))
                        assert child <= total*variance+1e-9*max(1., total*variance)
                        result["curvature_split_nonincrease_checks"] += 1
                result["tree_fits"] += 1
            z = [[a+.05*b for a, b in zip(row, u)] for row, u in zip(z, updates)]
            tz = [[a+.05*b for a, b in zip(row, u)] for row, u in zip(tz, target_updates)]
            loss = math.fsum(-w[i]*math.log(scalar_combine(row)[past[i]["label"]])
                             for i, row in enumerate(z))/math.fsum(w)
            error = abs(loss-meta["steps"][step]["weighted_three_class_nll_after"])
            assert error < 1e-10
            result["max_loss_error"] = max(result["max_loss_error"], error)
        assert group == len(extra["checkpoints"])
        expected = [scalar_combine(a) for a in tz] if steps else [
            r["arms"]["market"] for r in targets]
        assert len(ps) == len(expected)
        error = max(abs(a-b) for p, q in zip(expected, ps) for a, b in zip(p, q))
        assert error < 1e-10
        result["max_probability_error"] = max(result["max_probability_error"], error)
        result["checkpoint_groups"] = group
    if poison:
        changed = copy.deepcopy(targets)
        for r in changed:
            r.update(label=-999, goals=[999, 888], xg=[777., 666.], season="1900",
                     process_statistics=[[999.]*8]*2, shot_statistics=[[999.]*13]*2)
        pp, mm, _ = full_fit(past, changed, spec, steps)
        assert pp == ps and mm == meta
        result["target_pollution_checks"] = 1
    return result
