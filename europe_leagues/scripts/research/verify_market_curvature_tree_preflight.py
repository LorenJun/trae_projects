"""第157轮合成分裂穷举与完整逐叶/曲率验收；无真实拟合。"""
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_curvature_tree import (
    SPECS, full_fit, full_checks, independent_vectors, split_supervision)


def sse(ids, pseudo, weights):
    total = math.fsum(weights[i] for i in ids)
    assert total > 0
    mean = math.fsum(weights[i]*pseudo[i] for i in ids)/total
    return math.fsum(weights[i]*(pseudo[i]-mean)**2 for i in ids)


def exhaustive_root(rows, spec, tree, head):
    vectors = [independent_vectors(r, spec["design"])[head] for r in rows]
    xs = [[float(np.float32(v)) for v in x] for x in vectors]
    probabilities = [r["arms"]["market"][1] if head == 0 else
                     r["arms"]["market"][0]/math.fsum(
                         (r["arms"]["market"][0], r["arms"]["market"][2])) for r in rows]
    weights = [(.25 if r["season"] == "2025" else 1.)*p*(1-p)
               if head == 0 or r["label"] != 1 else 0.
               for r, p in zip(rows, probabilities)]
    pseudo = [(int(r["label"] == (1 if head == 0 else 0))-p)/(p*(1-p))
              for r, p in zip(rows, probabilities)]
    ids = [i for i, w in enumerate(weights) if w > 0]
    candidates, best = 0, sse(ids, pseudo, weights)
    for feature in range(len(xs[0])):
        values = sorted({xs[i][feature] for i in ids})
        for a, b in zip(values, values[1:]):
            # sklearn treats float32 feature differences <=1e-7 as equal.
            if b-a <= 1e-7:
                continue
            threshold = (a+b)/2
            left = [i for i in ids if xs[i][feature] <= threshold]
            right = [i for i in ids if xs[i][feature] > threshold]
            if min(len(left), len(right)) < 25:
                continue
            best = min(best, sse(left, pseudo, weights)+sse(right, pseudo, weights))
            candidates += 1
    if tree["left"][0] >= 0:
        feature, threshold = tree["feature"][0], tree["threshold"][0]
        left = [i for i in ids if xs[i][feature] <= threshold]
        right = [i for i in ids if xs[i][feature] > threshold]
        actual = sse(left, pseudo, weights)+sse(right, pseudo, weights)
    else:
        actual = sse(ids, pseudo, weights)
    assert abs(actual-best) <= 1e-8*max(1., best)
    return {"candidate_splits": candidates, "chosen_sse": actual,
            "best_sse": best, "absolute_error": abs(actual-best)}


def execute():
    output = WORK/"change_direction_round157_tree_preflight_2026-11-01.json"
    assert not output.exists()
    parent_path = WORK/"change_direction_round156_model_preflight_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_SUPPORT_FULL_MODEL_SYNTHETIC_ONLY"
    hashes = dict(parent["source_hashes"])
    for path in (parent_path, Path(__file__).resolve(),
                 ROOT/"scripts/research/research_market_curvature_tree.py",
                 ROOT/"scripts/research/research_market_hierarchy_tree.py",
                 ROOT/"scripts/research/research_market_tree_core.py",
                 WORK/"change_direction_round157_preregistration_2026-11-01.md"):
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    rng = np.random.default_rng(15701)
    rows = []
    for i in range(144):
        v = rng.normal(size=132).tolist()
        v[108:132] = [v[60+j]-v[84+j] for j in range(24)]
        p = rng.dirichlet([3., 2., 3.]).tolist()
        rows.append({
            "id": f"fixture{i}", "date": f"2026-09-{1+i//6:02d}",
            "league": "fixture", "season": "2025" if i < 72 else "2026",
            "label": i % 3, "change_features": v,
            "exposure_features": rng.normal(size=64).tolist(), "arms": {"market": p}})
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"], "date": "2026-10-01"}
               for r in rows[:3]]
    constant = [{**r, "change_features": [0.]*132, "exposure_features": [1.]*64} for r in rows]
    checks, split_checks = [], []
    for name, spec in SPECS.items():
        for scenario, past in enumerate((rows, constant, [], rows[:12],
                                         [{**r, "label": 0} for r in rows])):
            ps, meta, extra = full_fit(past, targets, spec, steps=5)
            q = full_checks(past, targets, spec, ps, meta, extra, steps=5)
            assert meta["learned"] == (scenario < 2)
            checks.append({"name": name, "scenario": scenario, **q})
            if meta["learned"]:
                for head in (0, 1):
                    split_checks.append({
                        "name": name, "scenario": scenario, "head": head,
                        **exhaustive_root(past, spec, meta["steps"][0]["heads"][head], head)})
            if scenario == 1:
                assert all(len(t["left"]) == 1 for step in meta["steps"] for t in step["heads"])
            print("CURVATURE157_TREE_SCENARIO", name, scenario, flush=True)
    labels = np.asarray([0, 1, 2])
    for head in (0, 1):
        probabilities = np.asarray([.01, .5, .99])
        weights = np.asarray([.25, 1., 1.])
        pseudo, cw, hw = split_supervision(labels, probabilities, weights, head)
        for i, (label, p, w) in enumerate(zip(labels, probabilities, weights)):
            expected_w = w if head == 0 or label != 1 else 0.
            assert abs(pseudo[i]-(int(label == (1 if head == 0 else 0))-p)/(p*(1-p))) < 1e-12
            assert cw[i] == expected_w*p*(1-p) and hw[i] == expected_w
    negatives = 0
    for probabilities in (np.asarray([0., .5, .8]), np.asarray([.2, 1., .8]),
                          np.asarray([.2, np.nan, .8])):
        try:
            split_supervision(labels, probabilities, np.ones(3), 0)
        except AssertionError:
            negatives += 1
        else:
            raise AssertionError("invalid_curvature_not_rejected")
    assert len(checks) == 20 and len(split_checks) == 16 and negatives == 3
    assert sum(q["target_pollution_checks"] for q in checks) == 20
    assert sum(q["tree_fits"] for q in checks) == 80
    hashes_readback(hashes)
    save(output, {
        "status": "PASS_CURVATURE_TREE_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "checks": checks, "exhaustive_root_checks": split_checks,
        "invalid_probability_controls": negatives, "scalar_supervision_controls": 6,
        "source_hashes": hashes, "production_activation": False})
    print("CURVATURE157_TREE_PREFLIGHT_PASS", len(checks), len(split_checks),
          sum(q["candidate_splits"] for q in split_checks), len(hashes), flush=True)


if __name__ == "__main__":
    execute()
