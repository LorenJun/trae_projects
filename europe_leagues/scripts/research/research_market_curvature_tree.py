"""第157轮曲率加权分裂；沿用冻结几何特征和Newton叶更新。"""
import copy
import math

import numpy as np
from scipy.special import expit
from sklearn.tree import DecisionTreeRegressor

from scripts.research.research_market_geometry_tree import (
    CHECKPOINTS, draw_vector, vector, independent_vectors,
    full_checks as legacy_leaf_checks)
from scripts.research.research_market_hierarchy_tree import (
    initial, combine, scalar_sigmoid)

SPLIT_OBJECTIVE = "curvature_weighted_squared_error_on_newton_pseudoresponse"
SPECS = {f"market_curvature157_{design}_depth{depth}": {"design": design, "depth": depth}
         for design in ("compact", "expanded") for depth in (1, 2)}


def split_supervision(labels, probabilities, weights, head):
    assert head in (0, 1)
    assert len(labels) == len(probabilities) == len(weights)
    assert np.all(np.isfinite(probabilities)) and np.all((probabilities > 0) & (probabilities < 1))
    assert np.all(np.isfinite(weights)) and np.all(weights > 0)
    p = np.asarray(probabilities)
    y = np.asarray(labels) == (1 if head == 0 else 0)
    h = p*(1-p)
    pseudo = (y-p)/h
    supervision = np.asarray(weights)*(1 if head == 0 else np.asarray(labels) != 1)
    curve_weight = supervision*h
    assert np.all(np.isfinite(pseudo)) and np.all(np.isfinite(curve_weight))
    return pseudo, curve_weight, supervision


def full_fit(past, targets, spec, steps=80):
    assert isinstance(steps, int) and 0 <= steps <= 80
    reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
        ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])
    meta = {
        "training_ids": [r["id"] for r in past], "raw_training_rows": len(past),
        "learned": not reasons, "cold_start_reasons": reasons, "steps": [],
        "head_widths": [54, 58] if spec["design"] == "compact" else [118, 122],
        "draw_effective_rows": len(past),
        "conditional_effective_rows": sum(r["label"] != 1 for r in past),
        "split_objective": SPLIT_OBJECTIVE}
    if reasons:
        return [r["arms"]["market"] for r in targets], meta, {"trees": [], "checkpoints": []}
    xs = [np.asarray([constructor(r, spec["design"]) for r in past], dtype=np.float32)
          for constructor in (draw_vector, vector)]
    txs = [np.asarray([constructor(r, spec["design"]) for r in targets], dtype=np.float32)
           for constructor in (draw_vector, vector)]
    w = np.asarray([.25 if r["season"] == "2025" else 1. for r in past])
    labels = np.asarray([r["label"] for r in past])
    y = np.column_stack((labels == 1, labels == 0)).astype(float)
    z, tz = initial(past), initial(targets)
    trees = []
    points = [{"steps": 0, "probabilities": [r["arms"]["market"] for r in targets]}]
    for step in range(steps):
        p = expit(z)
        residuals = y-p
        u, tu = np.zeros_like(z), np.zeros_like(tz)
        records, fitted = [], []
        for head in range(2):
            pseudo, curve_weight, hw = split_supervision(labels, p[:, head], w, head)
            tree = DecisionTreeRegressor(
                max_depth=spec["depth"], min_samples_leaf=25, random_state=143,
                criterion="squared_error")
            tree.fit(xs[head], pseudo, sample_weight=curve_weight)
            ids, tids = tree.apply(xs[head]), tree.apply(txs[head])
            leaves = []
            for leaf_id in sorted(set(ids.tolist())):
                mask = ids == leaf_id
                effective_mask = mask & (hw > 0)
                ww, pp = hw[effective_mask], p[effective_mask, head]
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
    ps = combine(tz) if steps else [r["arms"]["market"] for r in targets]
    return ps, meta, {"trees": trees, "checkpoints": points}


def full_checks(past, targets, spec, ps, meta, extra, steps=80, poison=True):
    # Frozen verifier independently recomputes every leaf, traversal and checkpoint.
    result = legacy_leaf_checks(past, targets, spec, ps, meta, extra, steps, poison=False)
    assert meta["split_objective"] == SPLIT_OBJECTIVE
    result.update(curvature_supervision_checks=0, curvature_node_checks=0,
                  curvature_split_nonincrease_checks=0, max_curvature_node_error=0.)
    if meta["learned"]:
        vectors = [independent_vectors(r, spec["design"]) for r in past]
        xs = [[[float(np.float32(v)) for v in pair[head]] for pair in vectors]
              for head in range(2)]
        z = initial(past).tolist()
        weights = [.25 if r["season"] == "2025" else 1. for r in past]
        for step in meta["steps"]:
            updates = [[0., 0.] for _ in past]
            for head, tree in enumerate(step["heads"]):
                probabilities = [scalar_sigmoid(row[head]) for row in z]
                pseudo = [(int(r["label"] == (1 if head == 0 else 0))-p)/(p*(1-p))
                          for r, p in zip(past, probabilities)]
                cw = [w*p*(1-p) if head == 0 or r["label"] != 1 else 0.
                      for r, p, w in zip(past, probabilities, weights)]
                pp, ww, hw = split_supervision(
                    np.asarray([r["label"] for r in past]), np.asarray(probabilities),
                    np.asarray(weights), head)
                assert max(abs(a-b) for a, b in zip(pseudo, pp)) < 1e-10
                assert max(abs(a-b) for a, b in zip(cw, ww)) < 1e-10
                assert all(w == 0 and h == 0 for r, w, h in zip(past, ww, hw)
                           if head == 1 and r["label"] == 1)
                result["curvature_supervision_checks"] += len(past)
                members = {0: list(range(len(past)))}
                leaves = {q["id"]: q for q in tree["leaves"]}
                node_values = {}
                for node in range(len(tree["left"])):
                    ids = members[node]
                    effective = [i for i in ids if cw[i] > 0]
                    total = math.fsum(cw[i] for i in effective)
                    assert total > 0
                    mean = math.fsum(cw[i]*pseudo[i] for i in effective)/total
                    variance = math.fsum(cw[i]*(pseudo[i]-mean)**2 for i in effective)/total
                    values = (total, mean, variance)
                    saved = (tree["split_node_curvature_weight"][node],
                             tree["split_node_pseudo_mean"][node],
                             tree["split_node_pseudo_variance"][node])
                    error = max(abs(a-b)/max(1., abs(a)) for a, b in zip(values, saved))
                    assert error < 1e-9
                    result["max_curvature_node_error"] = max(result["max_curvature_node_error"], error)
                    assert tree["tree_node_effective_n"][node] == len(effective)
                    node_values[node] = total, variance
                    result["curvature_node_checks"] += 1
                    left, right = tree["left"][node], tree["right"][node]
                    if left >= 0:
                        feature, threshold = tree["feature"][node], tree["threshold"][node]
                        members[left] = [i for i in ids if xs[head][i][feature] <= threshold]
                        members[right] = [i for i in ids if xs[head][i][feature] > threshold]
                    else:
                        for i in ids:
                            updates[i][head] = leaves[node]["update"]
                for node, (total, variance) in node_values.items():
                    left, right = tree["left"][node], tree["right"][node]
                    if left >= 0:
                        child_sse = math.fsum(node_values[j][0]*node_values[j][1] for j in (left, right))
                        assert child_sse <= total*variance+1e-9*max(1., total*variance)
                        result["curvature_split_nonincrease_checks"] += 1
            z = [[a+.05*b for a, b in zip(row, update)] for row, update in zip(z, updates)]
    if poison:
        changed = copy.deepcopy(targets)
        for r in changed:
            r.update(label=-999, goals=[999, 888], xg=[777., 666.], season="1900",
                     process_statistics=[[999.]*8]*2, shot_statistics=[[999.]*13]*2)
        pp, mm, _ = full_fit(past, changed, spec, steps)
        assert pp == ps and mm == meta
        result["target_pollution_checks"] = 1
    return result
