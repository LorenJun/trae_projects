"""第146轮核心合成验收与来源冻结；不执行真实模型训练。"""
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize_scalar
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_shrink_core import (
    SPECS, optimal_weight, fit_predict, independent_checks)


def execute():
    output = WORK/"change_direction_round146_core_synthetic_2026-11-01.json"
    assert not output.exists()
    rng = np.random.default_rng(146)
    past = [{"id": str(i), "date": f"2025-01-{1+i//6:02d}", "label": i % 3,
             "season": "2025" if i < 40 else "2026",
             "change_features": rng.normal(size=132).tolist(),
             "exposure_features": rng.normal(size=64).tolist(),
             "arms": {"market": [.4, .3, .3]}} for i in range(180)]
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"]} for r in past[:3]]
    constant = [{**r, "change_features": [0.]*132, "exposure_features": [1.]*64} for r in past]
    zero = copy.deepcopy(constant)
    for i, row in enumerate(zero):
        row["arms"] = {"market": [.99, .005, .005]}
        if i >= 132:
            row["label"] = 0
    checks, zero_checks = [], 0
    for name, spec in SPECS.items():
        for pool in (past, constant, zero):
            ps, meta, extra = fit_predict(pool, targets, spec)
            assert meta["learned"]
            assert meta["tuning_current_rows"] > 0 and meta["validation_current_rows"] > 0
            if pool is zero:
                assert meta["selected_steps"] == meta["selected_lambda"] == 0
                assert ps == [r["arms"]["market"] for r in targets]
                zero_checks += 1
            checks.append(independent_checks(pool, targets, spec, ps, meta, extra))
        for pool in ([], past[:48], [{**r, "label": 0} for r in past]):
            ps, meta, extra = fit_predict(pool, targets, spec)
            assert not meta["learned"]
            checks.append(independent_checks(pool, targets, spec, ps, meta, extra))
        print("CORE146_SYNTHETIC", name, flush=True)
    optimization = []
    for i in range(64):
        p = rng.dirichlet([2., 2., 2.], size=90)
        q = rng.dirichlet([2., 2., 2.], size=90)
        y = rng.integers(0, 3, size=90)
        w = np.r_[np.full(30, .25), np.ones(60)]
        rows = [{"label": int(y[j]), "season": "2025" if j < 30 else "2026",
                 "arms": {"market": p[j].tolist()}} for j in range(90)]
        selected = optimal_weight(rows, q)
        a = p[np.arange(90), y]
        d = q[np.arange(90), y]-a
        def loss(t):
            return math.fsum(-float(ww)*math.log(float(aa)+t*float(dd))
                             for ww, aa, dd in zip(w, a, d))/math.fsum(w)
        independent = minimize_scalar(loss, bounds=(0., 1.), method="bounded",
                                      options={"xatol": 1e-12})
        expected = min(loss(0.), loss(1.), float(independent.fun))
        error = abs(loss(selected["lambda"])-expected)
        assert error < 1e-10
        optimization.append({"kind": "random_mixed_weight", "loss_error": error})
    controls = [
        ("zero_boundary", [.8, .1, .1], [.2, .4, .4], [0]*6, 0.),
        ("one_boundary", [.2, .4, .4], [.8, .1, .1], [0]*6, 1.),
        ("flat", [.4, .3, .3], [.4, .3, .3], [0, 1, 2]*2, 0.),
        ("interior", [.9, .05, .05], [.1, .85, .05], [0, 1]*3, .53125)]
    for kind, p, q, y, expected in controls:
        rows = [{"label": c, "season": "2026", "arms": {"market": p}} for c in y]
        result = optimal_weight(rows, [q for _ in y])
        assert abs(result["lambda"]-expected) < 1e-12
        optimization.append({"kind": kind, "lambda": result["lambda"], "expected": expected})
    parent_path = WORK/"change_direction_round145_model_synthetic_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_SYNTHETIC_ONLY"
    hashes = dict(parent["source_hashes"])
    for path in (parent_path, Path(__file__).resolve(),
                 ROOT/"scripts/research/research_market_shrink_core.py",
                 WORK/"change_direction_round146_preregistration_2026-11-01.md"):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    assert len(checks) == 24 and zero_checks == 4
    save(output, {"status": "PASS_CORE_SYNTHETIC_ONLY", "no_real_model_fit": True,
                  "scope": "core_and_preregistration_not_full_pipeline_freeze",
                  "models": 4, "checks": checks, "optimization_checks": optimization,
                  "target_pollution_controls": 24, "validation_pollution_controls": 12,
                  "mixed_season_learned_controls": 12, "zero_selected_controls": zero_checks,
                  "cold_start_controls": 12, "source_hashes": hashes})
    print("CORE146_SYNTHETIC_PASS", len(checks), len(optimization), len(hashes), flush=True)


if __name__ == "__main__":
    execute()
