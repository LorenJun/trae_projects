"""第151轮仅合成本季窗口模型资格与独立监督隔离。"""
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_current_core import SPECS, fit_predict, independent_checks


def execute():
    output = WORK/"change_direction_round151_model_preflight_2026-11-01.json"
    assert not output.exists()
    rng = np.random.default_rng(151)
    old = [{"id": "old"+str(i), "date": f"2026-01-{1+i//6:02d}", "league": "fixture",
            "label": i % 3, "season": "2025",
            "change_features": rng.normal(size=132).tolist(),
            "exposure_features": rng.normal(size=64).tolist(),
            "arms": {"market": [.4, .3, .3]}} for i in range(180)]
    current = [{**copy.deepcopy(old[i]), "id": "current"+str(i), "season": "2026",
                "date": f"2026-09-{1+i//6:02d}"} for i in range(60)]
    past = old+current
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"],
                "date": "2026-10-01"} for r in current[:3]]
    constant = [{**r, "change_features": [0.]*132, "exposure_features": [1.]*64} for r in past]
    short = old+[{**r, "date": f"2026-09-{1+i//4:02d}"} for i, r in enumerate(current[:12])]
    pools = [(past, True), (constant, True), (old+current[:18], True),
             ([], False), (old, False), (short, False),
             ([{**r, "label": 0} for r in past], False), (old[:12]+current[:18], False)]
    checks, negatives = [], 0
    for name, spec in SPECS.items():
        for pool, learned in pools:
            ps, meta, extra = fit_predict(pool, targets, spec)
            assert meta["learned"] == learned
            assert meta["selection_current_rows"] == len(meta["selection_ids"])
            assert meta["calibration_current_rows"] == len(meta["calibration_ids"])
            checks.append(independent_checks(pool, targets, spec, ps, meta, extra))
        # Legal identity fields must be coherent, and same-day history is excluded.
        malformed = [
            (past, [{**targets[0], "season": "2025"}, targets[1]]),
            (past, [{**targets[0], "league": "other"}, targets[1]]),
            (past, [{**targets[0], "date": "2026-10-02"}, targets[1]]),
            ([{**past[0], "date": "2026-10-01"}]+past[1:], targets),
            ([{**past[0], "league": "other"}]+past[1:], targets),
            (past+[{**old[0], "id": "conflict", "date": "2026-09-10"}], targets)]
        for pool, ts in malformed:
            try:
                fit_predict(pool, ts, spec)
            except AssertionError:
                negatives += 1
            else:
                raise AssertionError("identity_or_history_conflict_not_rejected")
        print("CORE151_SYNTHETIC", name, flush=True)
    parent_path = WORK/"change_direction_round150_model_preflight_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_RANK_MODEL_SYNTHETIC_ONLY"
    hashes = dict(parent["source_hashes"])
    for path in (parent_path, Path(__file__).resolve(),
                 ROOT/"scripts/research/research_market_current_core.py",
                 WORK/"change_direction_round151_preregistration_2026-11-01.md"):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    assert len(checks) == 32 and negatives == 24
    assert sum(q["target_pollution_checks"] for q in checks) == 32
    assert sum(q["selection_supervision_isolation_checks"] for q in checks) == 12
    assert sum(q["calibration_supervision_isolation_checks"] for q in checks) == 12
    save(output, {"status": "PASS_CURRENT_SEASON_MODEL_SYNTHETIC_ONLY",
                  "no_real_model_fit": True, "checks": checks,
                  "target_pollution_controls": 32, "selection_supervision_isolation_controls": 12,
                  "calibration_supervision_isolation_controls": 12, "cold_start_controls": 20,
                  "identity_and_time_conflict_controls": negatives, "source_hashes": hashes})
    print("CORE151_SYNTHETIC_PASS", len(checks), negatives, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
