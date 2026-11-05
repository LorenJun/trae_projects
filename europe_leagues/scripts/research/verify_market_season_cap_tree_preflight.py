"""158合成树逐节点验收及损坏控制；不拟合真实队列。"""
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
from scripts.research.research_market_season_cap_tree import (
    SPECS, full_fit, full_checks, independent_vectors)
from scripts.research.research_market_season_cap_weights import independent_weights
from scripts.research.verify_market_curvature_tree_preflight import sse


def exhaustive_root(rows, spec, tree, head):
    xs = [[float(np.float32(v)) for v in independent_vectors(r, spec["design"])[head]]
          for r in rows]
    sw, _ = independent_weights(rows)
    p = [r["arms"]["market"][1] if head == 0 else
         r["arms"]["market"][0]/math.fsum((r["arms"]["market"][0], r["arms"]["market"][2]))
         for r in rows]
    cw = [w*q*(1-q) if head == 0 or r["label"] != 1 else 0.
          for r, w, q in zip(rows, sw, p)]
    pseudo = [(int(r["label"] == (1 if head == 0 else 0))-q)/(q*(1-q))
              for r, q in zip(rows, p)]
    ids = [i for i, w in enumerate(cw) if w > 0]
    best, candidates = sse(ids, pseudo, cw), 0
    for feature in range(len(xs[0])):
        values = sorted({xs[i][feature] for i in ids})
        for a, b in zip(values, values[1:]):
            if b-a <= 1e-7:
                continue
            threshold = (a+b)/2
            left = [i for i in ids if xs[i][feature] <= threshold]
            right = [i for i in ids if xs[i][feature] > threshold]
            if min(len(left), len(right)) < 25:
                continue
            best = min(best, sse(left, pseudo, cw)+sse(right, pseudo, cw))
            candidates += 1
    if tree["left"][0] >= 0:
        f, t = tree["feature"][0], tree["threshold"][0]
        left = [i for i in ids if xs[i][f] <= t]
        right = [i for i in ids if xs[i][f] > t]
        actual = sse(left, pseudo, cw)+sse(right, pseudo, cw)
    else:
        actual = sse(ids, pseudo, cw)
    assert abs(actual-best) < 1e-8*max(1., best)
    return {"candidate_splits": candidates, "chosen_sse": actual, "best_sse": best,
            "absolute_error": abs(actual-best)}


def execute():
    output = WORK/"change_direction_round158_tree_preflight_2026-11-01.json"
    assert not output.exists()
    parent_path = WORK/"change_direction_round158_weight_preflight_2026-11-01.json"
    parent = load(parent_path)
    assert parent["no_real_model_fit"]
    hashes = dict(parent["source_hashes"])
    paths = [parent_path, Path(__file__).resolve(),
             ROOT/"scripts/research/research_market_season_cap_tree.py",
             ROOT/"scripts/research/verify_market_curvature_tree_preflight.py"]
    for path in paths:
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    rng = np.random.default_rng(15801)
    rows = []
    for i in range(180):
        v = rng.normal(size=132).tolist()
        v[108:132] = [v[60+j]-v[84+j] for j in range(24)]
        rows.append({"id": f"fixture{i}", "league": "fixture",
                     "date": f"2026-09-{1+i//6:02d}",
                     "season": "2025" if i < 168 else "2026", "label": i % 3,
                     "change_features": v, "exposure_features": rng.normal(size=64).tolist(),
                     "arms": {"market": rng.dirichlet([3., 2., 3.]).tolist()}})
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"], "date": "2026-10-01"}
               for r in rows[:3]]
    cases = {
        "cap_active": rows,
        "cap_boundary": [{**r, "season": "2025" if i < 164 else "2026"}
                         for i, r in enumerate(rows)],
        "cap_inactive": [{**r, "season": "2025" if i < 72 else "2026"}
                         for i, r in enumerate(rows)],
        "no_current": [{**r, "season": "2025"} for r in rows],
        "no_old": [{**r, "season": "2026"} for r in rows],
        "constant": [{**r, "change_features": [0.]*132, "exposure_features": [1.]*64}
                     for r in rows],
        "empty": [], "small": rows[:12], "missing_class": [{**r, "label": 0} for r in rows]}
    checks, roots, negative = [], [], []
    for name, spec in SPECS.items():
        for scenario, past in cases.items():
            ps, meta, extra = full_fit(past, targets, spec, steps=5)
            check = full_checks(past, targets, spec, ps, meta, extra, steps=5)
            checks.append({"name": name, "scenario": scenario, **check})
            assert meta["learned"] == (scenario not in ("empty", "small", "missing_class"))
            wm = meta["training_weight_policy"]
            assert wm["cap_active"] == (scenario in ("cap_active", "constant", "missing_class"))
            if scenario == "cap_boundary":
                assert wm["old_total_weight"] == wm["current_total_weight"]+25
            if meta["learned"]:
                for head in (0, 1):
                    roots.append({"name": name, "scenario": scenario, "head": head,
                                  **exhaustive_root(past, spec, meta["steps"][0]["heads"][head], head)})
            if scenario == "cap_active":
                for corruption in ("weight_policy", "gradient", "hessian", "update",
                                   "curvature", "pseudo_mean", "nll"):
                    changed = copy.deepcopy(meta)
                    tree = changed["steps"][0]["heads"][0]
                    if corruption == "weight_policy":
                        changed["training_weight_policy"]["old_row_weight"] = .25
                    elif corruption in ("gradient", "hessian", "update"):
                        tree["leaves"][0][corruption] += .01
                    elif corruption == "curvature":
                        tree["split_node_curvature_weight"][0] += .01
                    elif corruption == "pseudo_mean":
                        tree["split_node_pseudo_mean"][0] += .01
                    else:
                        changed["steps"][0]["weighted_three_class_nll_after"] += .01
                    try:
                        full_checks(past, targets, spec, ps, changed, extra, steps=5, poison=False)
                    except AssertionError:
                        negative.append({"name": name, "corruption": corruption})
                    else:
                        raise AssertionError("corrupt_tree_not_rejected")
            print("SEASON_CAP158_TREE_SCENARIO", name, scenario, flush=True)
    assert len(checks) == 36 and len(roots) == 48 and len(negative) == 28
    hashes_readback(hashes)
    save(output, {"status": "PASS_SEASON_CAP_TREE_SYNTHETIC_ONLY", "no_real_model_fit": True,
                  "checks": checks, "exhaustive_root_checks": roots,
                  "corrupt_metadata_controls": negative, "source_hashes": hashes,
                  "production_activation": False})
    print("SEASON_CAP158_TREE_PREFLIGHT_PASS", len(checks), len(roots), len(negative),
          sum(r["candidate_splits"] for r in roots), len(hashes), flush=True)


if __name__ == "__main__":
    execute()
