"""第149轮合成资格，三段监督隔离与独立概率核验。"""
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
from scripts.research.research_market_decision_core import SPECS, shift, choose_offset, fit_predict, independent_checks


def execute():
    output = WORK/"change_direction_round149_model_preflight_2026-11-01.json"
    assert not output.exists()
    rng = np.random.default_rng(149)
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
        print("CORE149_SYNTHETIC", name, flush=True)
    scalar_checks = 0
    for _ in range(128):
        p = rng.dirichlet([2., 2., 2.]).tolist()
        for offset in (-.4, 0., .8):
            q = shift(p, offset)
            assert all(v > 0 for v in q) and abs(math.fsum(q)-1) < 1e-12
            assert abs(q[0]/q[2]-p[0]/p[2]) < 1e-10
            if offset == 0:
                assert q == p
            else:
                assert abs(math.log(q[1]/(q[0]+q[2]))-
                           math.log(p[1]/(p[0]+p[2]))-offset) < 1e-12
            scalar_checks += 1
    rows = [{"label": i % 3, "season": "2026"} for i in range(90)]
    offset, records = choose_offset(rows, [[.4, .3, .3]]*90)
    assert offset == 0 and len(records) == 13
    assert all(not r["eligible"] or r["weighted_nll"] <=
               next(q["weighted_nll"] for q in records if q["offset"] == 0)+.01 for r in records)
    parent_path = WORK/"change_direction_round148_model_preflight_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_MODEL_SYNTHETIC_ONLY"
    hashes = dict(parent["source_hashes"])
    for path in (parent_path, Path(__file__).resolve(),
                 ROOT/"scripts/research/research_market_decision_core.py",
                 WORK/"change_direction_round149_preregistration_2026-11-01.md"):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    assert len(checks) == 20 and scalar_checks == 384
    save(output, {"status": "PASS_DECISION_MODEL_SYNTHETIC_ONLY", "no_real_model_fit": True,
                  "checks": checks, "independent_scalar_shift_checks": scalar_checks,
                  "target_pollution_controls": 20, "calibration_supervision_isolation_controls": 8,
                  "cold_start_controls": 12, "source_hashes": hashes})
    print("CORE149_SYNTHETIC_PASS", len(checks), scalar_checks, flush=True)


if __name__ == "__main__":
    execute()
