"""平局成对logistic排序树；固定截距并保留条件主客分支。"""
import math
import numpy as np
from scipy.special import expit
from sklearn.tree import DecisionTreeRegressor
from scripts.research.research_market_tree_core import vector
from scripts.research.research_market_hierarchy_tree import initial, combine, CHECKPOINTS


def rank_terms(z, labels, weights):
    z, labels, weights = np.asarray(z), np.asarray(labels), np.asarray(weights)
    positive, negative = np.flatnonzero(labels == 1), np.flatnonzero(labels != 1)
    assert len(positive) and len(negative) and np.all(weights > 0)
    wp, wn = weights[positive], weights[negative]
    matrix = z[negative][None, :]-z[positive][:, None]
    probabilities = expit(matrix)
    curvature = probabilities*(1-probabilities)
    gradient, hessian, balanced = np.zeros(len(z)), np.zeros(len(z)), weights.copy()
    gradient[positive] = probabilities@wn/wn.sum()
    gradient[negative] = -(wp@probabilities)/wp.sum()
    hessian[positive] = curvature@wn/wn.sum()
    hessian[negative] = (wp@curvature)/wp.sum()
    balanced[positive] *= weights.sum()/(2*wp.sum())
    balanced[negative] *= weights.sum()/(2*wn.sum())
    loss = float(np.sum(np.logaddexp(0., matrix)*wp[:, None]*wn[None, :])/(wp.sum()*wn.sum()))
    return gradient, hessian, balanced, loss


def full_fit(past, targets, spec, steps=80):
    reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
        ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])
    meta = {"training_ids": [r["id"] for r in past], "raw_training_rows": len(past),
            "learned": not reasons, "cold_start_reasons": reasons, "steps": [],
            "width": 58 if spec["design"] == "compact" else 122,
            "draw_effective_rows": len(past),
            "conditional_effective_rows": sum(r["label"] != 1 for r in past)}
    if reasons:
        return [r["arms"]["market"] for r in targets], meta, {"trees": [], "checkpoints": []}
    x = np.asarray([vector(r, spec["design"]) for r in past], dtype=np.float32)
    tx = np.asarray([vector(r, spec["design"]) for r in targets], dtype=np.float32)
    w = np.asarray([.25 if r["season"] == "2025" else 1. for r in past])
    labels = np.asarray([r["label"] for r in past])
    z, tz = initial(past), initial(targets)
    trees, points = [], [{"steps": 0, "probabilities": [r["arms"]["market"] for r in targets]}]
    for step in range(steps):
        g, h, balanced, rank_loss = rank_terms(z[:, 0], labels, w)
        p = expit(z[:, 1])
        residual = (labels == 0)-p
        gradients = np.column_stack((g, residual))
        hessians = np.column_stack((h, p*(1-p)))
        hw = np.column_stack((balanced, w*(labels != 1)))
        u, tu = np.zeros_like(z), np.zeros_like(tz)
        records, fitted = [], []
        for head in range(2):
            tree = DecisionTreeRegressor(max_depth=spec["depth"], min_samples_leaf=25,
                                         random_state=143, criterion="squared_error")
            tree.fit(x, gradients[:, head], sample_weight=hw[:, head])
            ids, tids = tree.apply(x), tree.apply(tx)
            leaves = []
            for leaf_id in sorted(set(ids.tolist())):
                mask = ids == leaf_id
                effective = mask & (hw[:, head] > 0)
                gradient = float(np.sum(hw[effective, head]*gradients[effective, head]))
                hessian = float(np.sum(hw[effective, head]*hessians[effective, head]))
                delta = float(np.clip(gradient/(hessian+.3), -2., 2.))
                leaves.append({"id": leaf_id, "n_all": int(mask.sum()),
                               "n_effective": int(effective.sum()),
                               "weight": float(hw[effective, head].sum()), "gradient": gradient,
                               "hessian": hessian, "update": delta})
                u[mask, head] = delta
                tu[tids == leaf_id, head] = delta
            t = tree.tree_
            records.append({"left": t.children_left.tolist(), "right": t.children_right.tolist(),
                            "feature": t.feature.tolist(), "threshold": t.threshold.tolist(),
                            "tree_node_effective_n": t.n_node_samples.tolist(), "leaves": leaves})
            fitted.append(tree)
        center = float(np.average(u[:, 0], weights=w))
        u[:, 0] -= center
        tu[:, 0] -= center
        assert abs(float(np.sum(w*u[:, 0]))) < 1e-10
        z += .05*u
        tz += .05*tu
        q = np.asarray(combine(z))
        loss = float(np.average(-np.log(q[np.arange(len(labels)), labels]), weights=w))
        meta["steps"].append({"heads": records, "draw_update_center": center,
                              "rank_loss_before": rank_loss, "weighted_three_class_nll_after": loss})
        trees.append(fitted)
        if step+1 in CHECKPOINTS:
            points.append({"steps": step+1, "probabilities": combine(tz)})
    ps = combine(tz) if steps else [r["arms"]["market"] for r in targets]
    assert all(all(v > 0 and math.isfinite(v) for v in p) and abs(math.fsum(p)-1) < 1e-10 for p in ps)
    return ps, meta, {"trees": trees, "checkpoints": points}
