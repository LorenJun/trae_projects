"""第153轮合成OOF、缓存冻结与合法监督边界；不拟合真实数据。"""
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_geometry_core import (
    SPECS, CheckpointCache, fit_predict, independent_checks)


def reject(call):
    try:
        call()
    except AssertionError:
        return 1
    raise AssertionError("negative_control_was_not_rejected")


def execute():
    output = WORK / "change_direction_round153_model_preflight_2026-11-01.json"
    assert not output.exists()
    rng = np.random.default_rng(15301)
    old = []
    for i in range(90):
        v = rng.normal(size=132).tolist()
        v[108:132] = [v[60+j]-v[84+j] for j in range(24)]
        old.append({
            "id": "old"+str(i), "date": f"2026-01-{1+i//6:02d}", "league": "fixture",
            "label": i % 3, "season": "2025", "change_features": v,
            "exposure_features": rng.normal(size=64).tolist(),
            "arms": {"market": [.4, .3, .3]}})
    current = [{**copy.deepcopy(old[i]), "id": "current"+str(i), "season": "2026",
                "date": f"2026-09-{1+i//6:02d}"} for i in range(36)]
    past = old+current
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"], "date": "2026-10-01"}
               for r in current[:3]]
    constant = [{**r, "change_features": [0.]*132, "exposure_features": [1.]*64} for r in past]
    short = old+[{**r, "date": f"2026-09-{1+i//3:02d}"} for i, r in enumerate(current[:12])]
    pools = [(past, True), (constant, True), (old+current[:18], True),
             ([], False), (old, False), (short, False),
             ([{**r, "label": 0} for r in past], False), (old[:12]+current[:18], False)]
    checks, cache_checks = [], []
    negatives = same_day = future = prior_dependency = reused = mutation_controls = 0
    for name, spec in SPECS.items():
        for pool, learned in pools:
            cache = CheckpointCache(pool, verify=True)
            ps, meta, extra = fit_predict(pool, targets, spec, cache)
            assert meta["learned"] == learned
            checks.append(independent_checks(pool, targets, spec, ps, meta, extra))
            pp, mm, _ = fit_predict(pool, targets, spec, cache)
            assert pp == ps and mm == meta
            cache.assert_frozen()
            cache_checks.append({
                "fits": cache.fit_calls, "reuses": cache.reuses,
                "checks": cache.checks, "records": len(cache.readback())})
            if extra:
                assert cache.reuses == len(meta["current_history_days"])
                reused += 1
        malformed = [
            (past, [{**targets[0], "season": "2025"}, targets[1]]),
            (past, [{**targets[0], "league": "other"}, targets[1]]),
            (past, [{**targets[0], "date": "2026-10-02"}, targets[1]]),
            ([{**past[0], "date": "2026-10-01"}]+past[1:], targets),
            ([{**past[0], "league": "other"}]+past[1:], targets),
            (past+[{**old[0], "id": "conflict", "date": "2026-09-06"}], targets),
            (past+[past[0]], targets)]
        for pool, ts in malformed:
            negatives += reject(lambda: fit_predict(pool, ts, spec))
        cache = CheckpointCache(past, verify=True)
        original = cache.get("fixture", "2026", "2026-09-03", spec)
        altered = copy.deepcopy(past)
        for row in altered:
            if row["date"] >= "2026-09-03":
                row["label"] = (row["label"]+1) % 3
        poisoned = CheckpointCache(altered).get("fixture", "2026", "2026-09-03", spec)
        assert original["fit"] == poisoned["fit"]
        assert original["checkpoints"] == poisoned["checkpoints"]
        same_day += 1
        altered = copy.deepcopy(past)
        for row in altered:
            if row["date"] == "2026-09-02":
                row["label"] = (row["label"]+1) % 3
        changed = CheckpointCache(altered).get("fixture", "2026", "2026-09-03", spec)
        assert changed["fit"]["steps"] != original["fit"]["steps"]
        prior_dependency += 1
        later = [{**copy.deepcopy(r), "id": "future"+r["id"], "date": "2026-11-01"}
                 for r in targets]
        larger = CheckpointCache(past+later)
        larger.get("fixture", "2026", "2026-11-01", spec)
        pp, mm, _ = fit_predict(past, targets, spec, larger)
        qp, qm, _ = fit_predict(past, targets, spec)
        assert pp == qp and mm == qm
        future += 1
        polluted_pool = copy.deepcopy(past)
        polluted_pool[0]["label"] = (polluted_pool[0]["label"]+1) % 3
        negatives += reject(lambda: fit_predict(polluted_pool, targets, spec, larger))
        entry = next(iter(cache.entries.values()))
        entry["record"]["checkpoints"][0]["probabilities"][0][0] += .01
        mutation_controls += reject(cache.assert_frozen)
        another = CheckpointCache(past)
        another.pool[0]["label"] = 999
        mutation_controls += reject(another.assert_frozen)
        print("CORE153_SYNTHETIC", name, flush=True)
    parent_path = WORK / "change_direction_round153_tree_preflight_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_DUAL_HEAD_GEOMETRY_SYNTHETIC_AND_REAL_FIELDS_NO_REAL_FIT"
    assert parent["no_real_model_fit"]
    hashes = dict(parent["source_hashes"])
    for path in (
        parent_path, Path(__file__).resolve(),
        ROOT / "scripts/research/research_market_geometry_core.py",
        WORK / "change_direction_round153_preregistration_2026-11-01.md"):
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    assert len(checks) == 32 and negatives == 32
    assert sum(q["target_pollution_checks"] for q in checks) == 32
    assert sum(q["calibration_to_selection_isolation_checks"] for q in checks) == 12
    assert same_day == future == prior_dependency == 4 and mutation_controls == 8 and reused == 20
    save(output, {
        "status": "PASS_GEOMETRY_PREQUENTIAL_MODEL_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "checks": checks, "cache_checks": cache_checks,
        "target_pollution_controls": 32, "calibration_to_selection_isolation_controls": 12,
        "cold_start_controls": 20, "identity_time_and_cache_conflict_controls": negatives,
        "same_day_and_future_label_controls": same_day,
        "future_cache_nonconsumption_controls": future,
        "legitimate_prior_label_dependency_controls": prior_dependency,
        "cache_mutation_controls": mutation_controls, "cache_reuse_controls": reused,
        "source_hashes": hashes})
    print("CORE153_SYNTHETIC_PASS", len(checks), negatives, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
