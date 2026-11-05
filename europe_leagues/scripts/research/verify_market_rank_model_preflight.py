"""第150轮三段排序模型合成资格；禁止提前真实拟合。"""
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_rank_core import SPECS, fit_predict, independent_checks


def execute():
    output = WORK/"change_direction_round150_model_preflight_2026-11-01.json"
    assert not output.exists()
    rng = np.random.default_rng(150)
    past = [{"id": str(i), "date": f"2025-01-{1+i//6:02d}", "label": i % 3,
             "season": "2025" if i < 40 else "2026",
             "change_features": rng.normal(size=132).tolist(),
             "exposure_features": rng.normal(size=64).tolist(),
             "arms": {"market": [.4, .3, .3]}} for i in range(180)]
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"]} for r in past[:3]]
    constant = [{**r, "change_features": [0.]*132, "exposure_features": [1.]*64} for r in past]
    checks = []
    for name, spec in SPECS.items():
        for pool in (past, constant, [], past[:48], [{**r, "label": 0} for r in past]):
            ps, meta, extra = fit_predict(pool, targets, spec)
            assert meta["learned"] == (pool is past or pool is constant)
            checks.append(independent_checks(pool, targets, spec, ps, meta, extra))
        print("CORE150_SYNTHETIC", name, flush=True)
    parent_path = WORK/"change_direction_round150_tree_preflight_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_RANK_TREE_SYNTHETIC_ONLY"
    hashes = dict(parent["source_hashes"])
    for path in (parent_path, Path(__file__).resolve(),
                 ROOT/"scripts/research/research_market_rank_core.py",
                 WORK/"change_direction_round150_preregistration_2026-11-01.md"):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    assert len(checks) == 20
    assert sum(q["target_pollution_checks"] for q in checks) == 20
    assert sum(q["calibration_supervision_isolation_checks"] for q in checks) == 8
    save(output, {"status": "PASS_RANK_MODEL_SYNTHETIC_ONLY", "no_real_model_fit": True,
                  "checks": checks, "target_pollution_controls": 20,
                  "calibration_supervision_isolation_controls": 8,
                  "cold_start_controls": 12, "source_hashes": hashes})
    print("CORE150_SYNTHETIC_PASS", len(checks), len(hashes), flush=True)


if __name__ == "__main__":
    execute()
