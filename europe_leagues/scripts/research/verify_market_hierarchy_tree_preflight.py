"""第148轮两级树合成资格；不执行真实新模型训练。"""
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
from scripts.research.research_market_hierarchy_tree import (
    full_fit, full_checks, scalar_combine, scalar_sigmoid)


def execute():
    output = WORK/"change_direction_round148_tree_preflight_2026-11-01.json"
    assert not output.exists()
    rng = np.random.default_rng(148)
    past = [{"id": str(i), "date": f"2025-01-{1+i//6:02d}", "label": i % 3,
             "season": "2025" if i < 40 else "2026",
             "change_features": rng.normal(size=132).tolist(),
             "exposure_features": rng.normal(size=64).tolist(),
             "arms": {"market": rng.dirichlet([3., 2., 3.]).tolist()}} for i in range(180)]
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"]} for r in past[:3]]
    constant = [{**r, "change_features": [0.]*132, "exposure_features": [1.]*64} for r in past]
    checks, conditional_zero_checks = [], 0
    for design in ("compact", "expanded"):
        for depth in (1, 2):
            spec = {"design": design, "depth": depth}
            for pool, steps in ((past, 80), (constant, 80), (past, 0), (past[:36], 5),
                                ([], 80), (past[:24], 80), ([{**r, "label": 0} for r in past], 80)):
                ps, meta, extra = full_fit(pool, targets, spec, steps)
                checks.append(full_checks(pool, targets, spec, ps, meta, extra, steps))
            changed = copy.deepcopy(past)
            for row in changed:
                if row["label"] == 1:
                    row["change_features"] = [999.]*132
                    row["exposure_features"] = [-999.]*64
                    row["arms"]["market"] = [.05, .9, .05]
            _, a, _ = full_fit(past, targets, spec, steps=5)
            _, b, _ = full_fit(changed, targets, spec, steps=5)
            def effective_tree(record):
                tree = copy.deepcopy(record["heads"][1])
                # Zero-weight rows may traverse another leaf; n_all is diagnostic only.
                tree["leaves"] = [{k: v for k, v in leaf.items() if k != "n_all"}
                                  for leaf in tree["leaves"]]
                return tree
            assert all(effective_tree(x) == effective_tree(y) for x, y in zip(a["steps"], b["steps"]))
            conditional_zero_checks += 1
            print("TREE148_SYNTHETIC", design, depth, flush=True)
    loss_checks, max_loss_error = 0, 0.
    for _ in range(256):
        z = rng.normal(size=2).tolist()
        q = scalar_combine(z)
        d, h = [scalar_sigmoid(v) for v in z]
        for label in (0, 1, 2):
            draw_loss = -math.log(d if label == 1 else 1-d)
            conditional = 0. if label == 1 else -math.log(h if label == 0 else 1-h)
            error = abs(-math.log(q[label])-draw_loss-conditional)
            assert error < 1e-12
            max_loss_error = max(max_loss_error, error)
            loss_checks += 1
    parent_path = WORK/"change_direction_round147_model_preflight_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_MODEL_SYNTHETIC_ONLY"
    hashes = dict(parent["source_hashes"])
    for path in (parent_path, Path(__file__).resolve(),
                 ROOT/"scripts/research/research_market_hierarchy_tree.py",
                 WORK/"change_direction_round148_preregistration_2026-11-01.md",
                 WORK/"change_direction_round147_anchor_feasibility_2026-11-01.json"):
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    assert len(checks) == 28 and conditional_zero_checks == 4 and loss_checks == 768
    save(output, {"status": "PASS_HIERARCHY_TREE_SYNTHETIC_ONLY", "no_real_model_fit": True,
                  "scope": "two_head_tree_not_complete_selection_or_pipeline_freeze",
                  "checks": checks, "conditional_zero_weight_invariance_controls": conditional_zero_checks,
                  "three_class_loss_factorization_controls": loss_checks,
                  "max_loss_factorization_error": max_loss_error, "source_hashes": hashes})
    print("TREE148_SYNTHETIC_PASS", len(checks), conditional_zero_checks, loss_checks, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
