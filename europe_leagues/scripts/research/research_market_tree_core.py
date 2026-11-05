"""第143轮市场起点浅层多类树；独立标量路径与逐叶Newton核验。"""
import copy
import math
from pathlib import Path
import sklearn
import numpy as np
from scipy.special import softmax
from sklearn.tree import DecisionTreeRegressor
from scripts.research.research_market_exposure_models import vector
from scripts.research_change_causal_pressure_conversion import digest

SPECS = {f"market_tree143_{design}_depth{depth}": {"design": design, "depth": depth}
    for design in ("compact", "expanded") for depth in (1, 2)}
POLICY = {"round": 143, "specs": SPECS, "steps": 80, "learning_rate": .05,
    "min_samples_leaf": 25, "seed": 143, "leaf_l2": .3, "leaf_clip": 2.,
    "multiclass_factor": 2/3, "old_weight": .25, "minimum_training_rows": 30,
    "required_classes": [0, 1, 2], "input_dtype": "float32",
    "offset": "log_actual_market", "league_independent": True,
    "same_beijing_day_exclusive": True, "full_target_denominator": 258,
    "training_pool": 1433, "inherited_arms": 186, "new_arms": 12,
    "untouched_holdout": False, "production_activation": False,
    "independent_split_search": False, "round94_role": "fixed_target_fusion_only"}


def library_sources():
    base = Path(sklearn.__file__).parent
    paths = [base/"__init__.py", base/"base.py", base/"_config.py"]
    for folder in ("tree", "utils"):
        paths += [p for p in (base/folder).rglob("*") if p.suffix in (".py", ".so")]
    return {str(p): digest(p) for p in sorted(set(paths))}


def fit_predict(past, targets, spec, steps=80):
    reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
        ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])
    meta = {"training_ids": [r["id"] for r in past], "raw_training_rows": len(past),
        "learned": not reasons, "cold_start_reasons": reasons,
        "width": 58 if spec["design"] == "compact" else 122, "steps": []}
    if reasons:
        return [r["arms"]["market"] for r in targets], meta, []
    x = np.asarray([vector(r, spec["design"]) for r in past], dtype=np.float32)
    tx = np.asarray([vector(r, spec["design"]) for r in targets], dtype=np.float32)
    w = np.asarray([.25 if r["season"] == "2025" else 1. for r in past])
    y = np.asarray([r["label"] for r in past])
    z = np.log([r["arms"]["market"] for r in past])
    tz = np.log([r["arms"]["market"] for r in targets])
    trees = []
    for _ in range(steps):
        p = softmax(z, axis=1)
        g = np.eye(3)[y]-p
        u, tu, records, fitted = np.zeros_like(z), np.zeros_like(tz), [], []
        for c in range(3):
            tree = DecisionTreeRegressor(max_depth=spec["depth"], min_samples_leaf=25,
                random_state=143, criterion="squared_error")
            tree.fit(x, g[:, c], sample_weight=w)
            ids, tids = tree.apply(x), tree.apply(tx)
            leaves = []
            for leaf_id in sorted(set(ids.tolist())):
                mask = ids == leaf_id
                residual = float(np.sum(w[mask]*g[mask, c]))
                hessian = float(np.sum(w[mask]*p[mask, c]*(1-p[mask, c])))
                delta = float(np.clip((2/3)*residual/(hessian+.3), -2, 2))
                leaves.append({"id": leaf_id, "n": int(mask.sum()),
                    "weight": float(w[mask].sum()), "residual": residual,
                    "hessian": hessian, "update": delta})
                u[mask, c] = delta
                tu[tids == leaf_id, c] = delta
            t = tree.tree_
            records.append({"left": t.children_left.tolist(), "right": t.children_right.tolist(),
                "feature": t.feature.tolist(), "threshold": t.threshold.tolist(),
                "leaves": leaves})
            fitted.append(tree)
        u -= u.mean(axis=1, keepdims=True)
        tu -= tu.mean(axis=1, keepdims=True)
        z += .05*u
        tz += .05*tu
        loss = float(np.average(-np.log(softmax(z, axis=1)[np.arange(len(y)), y]), weights=w))
        meta["steps"].append({"classes": records, "weighted_nll_after": loss})
        trees.append(fitted)
    return softmax(tz, axis=1).tolist(), meta, trees


def traverse(row, record):
    node = 0
    while record["left"][node] != -1:
        node = record["left"][node] if float(row[record["feature"][node]]) <= (
            record["threshold"][node]) else record["right"][node]
    return node


def scalar_softmax(z):
    ex = [math.exp(float(v)-max(z)) for v in z]
    den = math.fsum(ex)
    return [a/den for a in ex]


def independent_checks(past, targets, spec, ps, meta, trees, steps=80, poison=True):
    reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
        ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])
    assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["raw_training_rows"] == len(past)
    checks = {"tree_fits": 0, "scalar_leaf_ids": 0, "leaf_statistics": 0,
        "scalar_softmax_rows": 0, "weighted_nll_steps": 0, "centered_update_rows": 0,
        "target_pollution_checks": 0, "zero_step_market_checks": len(targets),
        "max_scalar_probability_error": 0., "max_leaf_statistic_error": 0.}
    for r in past+targets:
        v = r["change_features"]
        expected = v[32:60]+v[108:132]+[(v[60]+v[85])/2, (v[84]+v[61])/2,
            (v[64]+v[89])/2, (v[88]+v[65])/2, v[68]+v[92], v[69]+v[93]]
        if spec["design"] == "expanded":
            expected += r["exposure_features"]
        assert expected == vector(r, spec["design"])
    zp, _, _ = fit_predict(past, targets, spec, steps=0)
    np.testing.assert_allclose(zp, [r["arms"]["market"] for r in targets], atol=5e-16, rtol=0)
    if not reasons:
        assert len(meta["steps"]) == len(trees) == steps
        xx = [[float(np.float32(v)) for v in vector(r, spec["design"])] for r in past+targets]
        w = [.25 if r["season"] == "2025" else 1. for r in past]
        z = [[math.log(p) for p in r["arms"]["market"]] for r in past+targets]
        n = len(past)
        for iteration, record in enumerate(meta["steps"]):
            p = [scalar_softmax(a) for a in z]
            updates = [[0.]*3 for _ in z]
            checks["scalar_softmax_rows"] += len(z)
            for c, t in enumerate(record["classes"]):
                ids = [traverse(a, t) for a in xx]
                assert ids[:n] == trees[iteration][c].apply(np.asarray(xx[:n], dtype=np.float32)).tolist()
                assert ids[n:] == trees[iteration][c].apply(np.asarray(xx[n:], dtype=np.float32)).tolist()
                checks["scalar_leaf_ids"] += len(ids)
                checks["tree_fits"] += 1
                assert set(ids[:n]) == {a["id"] for a in t["leaves"]}
                for leaf in t["leaves"]:
                    selected = [i for i in range(n) if ids[i] == leaf["id"]]
                    residual = math.fsum(w[i]*(float(past[i]["label"] == c)-p[i][c]) for i in selected)
                    hessian = math.fsum(w[i]*p[i][c]*(1-p[i][c]) for i in selected)
                    delta = max(-2., min(2., (2/3)*residual/(hessian+.3)))
                    assert leaf["n"] == len(selected) and len(selected) >= 25
                    for key, value in (("weight", math.fsum(w[i] for i in selected)),
                            ("residual", residual), ("hessian", hessian), ("update", delta)):
                        err = abs(leaf[key]-value)
                        assert err < 2e-9, (key, err)
                        checks["max_leaf_statistic_error"] = max(checks["max_leaf_statistic_error"], err)
                        checks["leaf_statistics"] += 1
                    for i, identity in enumerate(ids):
                        if identity == leaf["id"]:
                            updates[i][c] = delta
            for i, update in enumerate(updates):
                mean = math.fsum(update)/3
                centered = [a-mean for a in update]
                assert abs(math.fsum(centered)) < 1e-14
                z[i] = [a+.05*b for a, b in zip(z[i], centered)]
            checks["centered_update_rows"] += len(z)
            q = [scalar_softmax(a) for a in z[:n]]
            loss = math.fsum(-w[i]*math.log(q[i][past[i]["label"]]) for i in range(n))/math.fsum(w)
            assert abs(loss-record["weighted_nll_after"]) < 1e-10
            checks["weighted_nll_steps"] += 1
        final = [scalar_softmax(a) for a in z[n:]]
        error = float(np.max(np.abs(np.asarray(final)-ps)))
        assert error < 1e-10
        checks["max_scalar_probability_error"] = error
    else:
        assert not trees and not meta["steps"] and ps == [r["arms"]["market"] for r in targets]
    if poison:
        changed = copy.deepcopy(targets)
        for r in changed:
            r.update(label=-999, goals=[999, 888], xg=[777., 666.], season="1900",
                process_statistics=[[999.]*8]*2, shot_statistics=[[999.]*13]*2,
                future_results=[999])
        pp, mm, _ = fit_predict(past, changed, spec, steps=steps)
        assert pp == ps and mm == meta
        checks["target_pollution_checks"] = 1
    return checks
