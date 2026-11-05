"""排序树独立标量成对损失、逐叶路径与污染核验。"""
import copy
import math
import numpy as np
from scripts.research.research_market_tree_core import vector, traverse
from scripts.research.research_market_hierarchy_tree import initial, scalar_sigmoid, scalar_combine, CHECKPOINTS
from scripts.research.research_market_rank_tree import full_fit


def scalar_terms(z, labels, weights):
    positive = [i for i, y in enumerate(labels) if y == 1]
    negative = [i for i, y in enumerate(labels) if y != 1]
    wp, wn, total = math.fsum(weights[i] for i in positive), math.fsum(weights[i] for i in negative), math.fsum(weights)
    assert wp > 0 and wn > 0
    gradient, hessian = [0.]*len(z), [0.]*len(z)
    pairs = []
    for i in positive:
        probabilities = {j: scalar_sigmoid(z[j]-z[i]) for j in negative}
        gradient[i] = math.fsum(weights[j]*probabilities[j] for j in negative)/wn
        hessian[i] = math.fsum(weights[j]*probabilities[j]*(1-probabilities[j]) for j in negative)/wn
        for j in negative:
            delta = z[j]-z[i]
            softplus = max(0., delta)+math.log1p(math.exp(-abs(delta)))
            pairs.append(weights[i]*weights[j]*softplus)
    for j in negative:
        probabilities = {i: scalar_sigmoid(z[j]-z[i]) for i in positive}
        gradient[j] = -math.fsum(weights[i]*probabilities[i] for i in positive)/wp
        hessian[j] = math.fsum(weights[i]*probabilities[i]*(1-probabilities[i]) for i in positive)/wp
    balanced = [w*total/(2*(wp if labels[i] == 1 else wn)) for i, w in enumerate(weights)]
    assert abs(math.fsum(a*b for a, b in zip(gradient, balanced))) < 1e-10
    return gradient, hessian, balanced, math.fsum(pairs)/(wp*wn)


def full_checks(past, targets, spec, ps, meta, extra, steps=80, poison=True):
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["raw_training_rows"] == meta["draw_effective_rows"] == len(past)
    assert meta["conditional_effective_rows"] == sum(r["label"] != 1 for r in past)
    reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
        ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])
    assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
    result = {"tree_fits": 0, "leaf_newton_checks": 0, "zero_weight_semantic_checks": 0,
              "checkpoint_groups": 0, "target_pollution_checks": 0, "rank_term_checks": 0,
              "center_checks": 0, "max_probability_error": 0., "max_leaf_error": 0.,
              "max_rank_loss_error": 0., "max_loss_error": 0.}
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets]
        assert not meta["steps"] and extra == {"trees": [], "checkpoints": []}
    else:
        assert len(meta["steps"]) == len(extra["trees"]) == steps
        x = [[float(np.float32(v)) for v in vector(r, spec["design"])] for r in past]
        tx = [[float(np.float32(v)) for v in vector(r, spec["design"])] for r in targets]
        z, tz = initial(past).tolist(), initial(targets).tolist()
        w = [.25 if r["season"] == "2025" else 1. for r in past]
        labels = [r["label"] for r in past]
        groups = 0
        for step in range(steps+1):
            if step in CHECKPOINTS:
                expected = [scalar_combine(a) for a in tz] if step else [
                    r["arms"]["market"] for r in targets]
                record = extra["checkpoints"][groups]
                assert record["steps"] == step
                error = max(abs(a-b) for p, q in zip(expected, record["probabilities"]) for a, b in zip(p, q))
                assert error < 1e-10
                result["max_probability_error"] = max(result["max_probability_error"], error)
                groups += 1
            if step == steps:
                break
            g, h, balanced, rank_loss = scalar_terms([a[0] for a in z], labels, w)
            error = abs(rank_loss-meta["steps"][step]["rank_loss_before"])
            assert error < 1e-10
            result["max_rank_loss_error"] = max(result["max_rank_loss_error"], error)
            result["rank_term_checks"] += len(past)
            updates, target_updates = [[0.]*2 for _ in past], [[0.]*2 for _ in targets]
            for head, tree in enumerate(meta["steps"][step]["heads"]):
                ids, tids = [traverse(row, tree) for row in x], [traverse(row, tree) for row in tx]
                assert ids == extra["trees"][step][head].apply(np.asarray(x, dtype=np.float32)).tolist()
                assert tids == extra["trees"][step][head].apply(np.asarray(tx, dtype=np.float32)).tolist()
                for leaf in tree["leaves"]:
                    indices = [i for i, v in enumerate(ids) if v == leaf["id"]]
                    effective = [i for i in indices if head == 0 or labels[i] != 1]
                    ww = balanced if head == 0 else w
                    assert leaf["n_all"] == len(indices) and leaf["n_effective"] == len(effective)
                    assert tree["tree_node_effective_n"][leaf["id"]] == len(effective)
                    if len(tree["left"]) > 1:
                        assert len(effective) >= 25
                    gradient = math.fsum(ww[i]*(g[i] if head == 0 else
                        (labels[i] == 0)-scalar_sigmoid(z[i][1])) for i in effective)
                    hessian = math.fsum(ww[i]*(h[i] if head == 0 else
                        scalar_sigmoid(z[i][1])*(1-scalar_sigmoid(z[i][1]))) for i in effective)
                    delta = max(-2., min(2., gradient/(hessian+.3)))
                    error = max(abs(delta-leaf["update"]), abs(gradient-leaf["gradient"]),
                        abs(hessian-leaf["hessian"]), abs(math.fsum(ww[i] for i in effective)-leaf["weight"]))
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
            center = math.fsum(w[i]*u[0] for i, u in enumerate(updates))/math.fsum(w)
            assert abs(center-meta["steps"][step]["draw_update_center"]) < 1e-10
            for u in updates+target_updates:
                u[0] -= center
            assert abs(math.fsum(w[i]*u[0] for i, u in enumerate(updates))) < 1e-10
            result["center_checks"] += 1
            z = [[a+.05*b for a, b in zip(row, u)] for row, u in zip(z, updates)]
            tz = [[a+.05*b for a, b in zip(row, u)] for row, u in zip(tz, target_updates)]
            loss = math.fsum(-w[i]*math.log(scalar_combine(row)[labels[i]])
                             for i, row in enumerate(z))/math.fsum(w)
            error = abs(loss-meta["steps"][step]["weighted_three_class_nll_after"])
            assert error < 1e-10
            result["max_loss_error"] = max(result["max_loss_error"], error)
        expected = [scalar_combine(a) for a in tz] if steps else [r["arms"]["market"] for r in targets]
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
