"""第147轮转换与混合资格；不拟合真实新模型、不计算新方案命中率。"""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_draw_anchor import anchor_draw, independent_anchor, mix_anchored
from scripts.research.research_market_shrink_core import optimal_weight


def execute():
    out = WORK/"change_direction_round147_anchor_preflight_2026-11-01.json"
    assert not out.exists()
    rng = np.random.default_rng(147)
    samples = [(p.tolist(), q.tolist()) for p, q in zip(
        rng.dirichlet([2., 2., 2.], size=256), rng.dirichlet([2., 2., 2.], size=256))]
    samples += [([.2, .3, .5], [.6, .3, .1]),
                ([.4, .3, .3], [1e-250, .2, .8]),
                ([.4, .3, .3], [.8, .2, 1e-250])]
    errors, mix_checks, permutation_checks = [], 0, 0
    for p, q in samples:
        actual, scalar = anchor_draw(p, q), independent_anchor(p, q)
        error = max(abs(a-b) for a, b in zip(actual, scalar))
        assert error < 1e-12
        assert actual[1] == p[1]
        assert all(a > 0 for a in actual) and abs(math.fsum(actual)-1.) < 1e-10
        errors.append(error)
        swapped = anchor_draw([p[2], p[1], p[0]], [q[2], q[1], q[0]])
        assert swapped == [actual[2], actual[1], actual[0]]
        permutation_checks += 1
        identity = anchor_draw(p, p)
        assert max(abs(a-b) for a, b in zip(p, identity)) < 5e-16
        for weight in (0., .25, .5, 1.):
            mix = mix_anchored(p, actual, weight)
            assert mix[1] == p[1]
            assert abs(math.fsum(mix)-1.) < 1e-10
            if weight == 0:
                assert mix == p
            if weight == 1:
                assert mix == actual
            mix_checks += 1
    legacy_path = WORK/"change_direction_round145_2026-11-01/predictions.json"
    rows = load(legacy_path)
    assert len(rows) == len({r["id"] for r in rows}) == 258
    real_controls = 0
    for row in rows:
        p = row["arms"]["market"]
        names = [n for n in row["arms"] if n.startswith("market_earlystop145_")
                 and not n.endswith(("_market25", "_round94_25"))]
        assert len(names) == 4
        for name in names:
            q = row["arms"][name]
            a = anchor_draw(p, q)
            b = independent_anchor(p, q)
            assert max(abs(v-u) for v, u in zip(a, b)) < 1e-12
            assert a[1] == p[1]
            for weight in (0., .25, .5, 1.):
                assert mix_anchored(p, a, weight)[1] == p[1]
            real_controls += 1
    # Draw-only validation is constant in lambda, so the tie must choose zero.
    validation = [{"label": 1, "season": "2025" if i < 30 else "2026",
                   "arms": {"market": samples[i][0]}} for i in range(90)]
    anchored = [anchor_draw(r["arms"]["market"], samples[i][1])
                for i, r in enumerate(validation)]
    weight = optimal_weight(validation, anchored)
    assert weight["lambda"] == 0 and weight["derivative_zero"] == weight["derivative_one"] == 0
    parent_path = WORK/"change_direction_round145_final_audit_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_FINAL_READBACK"
    hashes = dict(parent["source_hashes"])
    numeric_path = WORK/"change_direction_round146_numeric_dependencies_2026-11-01.json"
    numeric = load(numeric_path)
    for path, value in numeric["source_hashes"].items():
        assert path not in hashes or hashes[path] == value
        hashes[path] = value
    for path in (Path(__file__).resolve(), ROOT/"scripts/research/research_market_draw_anchor.py",
                 WORK/"change_direction_round147_preregistration_2026-11-01.md",
                 legacy_path, parent_path, numeric_path):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    save(out, {"status": "PASS_ANCHOR_ONLY_PREFLIGHT", "no_real_model_fit": True,
               "scope": "probability_transform_and_mixture_not_complete_model_pipeline_freeze",
               "synthetic_anchor_controls": len(samples), "permutation_controls": permutation_checks,
               "synthetic_mixture_controls": mix_checks, "legacy_probability_transform_controls": real_controls,
               "draw_only_validation_zero_lambda": True, "max_scalar_anchor_error": max(errors),
               "source_hashes": hashes, "production_activation": False})
    print("ANCHOR147_PREFLIGHT_PASS", len(samples), mix_checks, real_controls, max(errors), flush=True)


if __name__ == "__main__":
    execute()
