"""第150轮仅合成排序树资格；不读取真实目标标签拟合。"""
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_rank_tree import rank_terms, full_fit
from scripts.research.verify_market_rank_tree import scalar_terms, full_checks


def execute():
    output = WORK/"change_direction_round150_tree_preflight_2026-11-01.json"
    assert not output.exists()
    rng = np.random.default_rng(150)
    derivatives, translations = 0, 0
    maximum = {"scalar": 0., "gradient": 0., "hessian": 0.}
    for case in range(12):
        z = rng.normal(size=6+case)
        labels = np.arange(len(z)) % 3
        weights = np.where(np.arange(len(z)) % 4 == 0, .25, 1.)
        g, h, balanced, loss = rank_terms(z, labels, weights)
        sg, sh, sw, sl = scalar_terms(z.tolist(), labels.tolist(), weights.tolist())
        error = max(np.max(np.abs(g-sg)), np.max(np.abs(h-sh)), np.max(np.abs(balanced-sw)), abs(loss-sl))
        assert error < 1e-12
        maximum["scalar"] = max(maximum["scalar"], float(error))
        total = weights.sum()
        for i in range(len(z)):
            delta = 1e-4
            plus, minus = z.copy(), z.copy()
            plus[i] += delta
            minus[i] -= delta
            lp, lm = rank_terms(plus, labels, weights)[3], rank_terms(minus, labels, weights)[3]
            gradient = (lp-lm)/(2*delta)
            hessian = (lp-2*loss+lm)/(delta*delta)
            ge = abs(gradient+2*balanced[i]*g[i]/total)
            he = abs(hessian-2*balanced[i]*h[i]/total)
            assert ge < 1e-8 and he < 2e-7
            maximum["gradient"] = max(maximum["gradient"], float(ge))
            maximum["hessian"] = max(maximum["hessian"], float(he))
            derivatives += 1
        for shift in (-700., 0., 700.):
            changed = rank_terms(z+shift, labels, weights)
            assert all(np.max(np.abs(np.asarray(a)-b)) < 1e-12
                       for a, b in zip(changed, (g, h, balanced, loss)))
            translations += 1
    past = [{"id": str(i), "label": i % 3, "season": "2025" if i < 40 else "2026",
             "change_features": rng.normal(size=132).tolist(),
             "exposure_features": rng.normal(size=64).tolist(),
             "arms": {"market": [.4, .3, .3]}} for i in range(90)]
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"]} for r in past[:3]]
    constant = [{**r, "change_features": [0.]*132, "exposure_features": [1.]*64} for r in past]
    checks = []
    for design in ("compact", "expanded"):
        for depth in (1, 2):
            spec = {"design": design, "depth": depth}
            for pool, steps in ((past, 20), (constant, 5), (past, 0), ([], 20),
                                (past[:24], 20), ([{**r, "label": 0} for r in past], 20)):
                ps, meta, extra = full_fit(pool, targets, spec, steps)
                checks.append(full_checks(pool, targets, spec, ps, meta, extra, steps))
                if pool is constant:
                    assert all(abs(p[1]-.3) < 1e-12 for p in ps)
            print("TREE150_SYNTHETIC", design, depth, flush=True)
    parent_path = WORK/"change_direction_round149_model_preflight_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_DECISION_MODEL_SYNTHETIC_ONLY"
    hashes = dict(parent["source_hashes"])
    for path in (parent_path, Path(__file__).resolve(),
                 ROOT/"scripts/research/research_market_rank_tree.py",
                 ROOT/"scripts/research/verify_market_rank_tree.py",
                 WORK/"change_direction_round150_preregistration_2026-11-01.md"):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    assert len(checks) == 24 and translations == 36 and derivatives == 138
    save(output, {"status": "PASS_RANK_TREE_SYNTHETIC_ONLY", "no_real_model_fit": True,
                  "model_checks": checks, "scalar_gradient_hessian_rows": derivatives,
                  "translation_invariance_checks": translations, "max_errors": maximum,
                  "target_pollution_controls": 24, "cold_start_controls": 12,
                  "source_hashes": hashes})
    print("TREE150_SYNTHETIC_PASS", len(checks), derivatives, translations, maximum, flush=True)


if __name__ == "__main__":
    execute()
