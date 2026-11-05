"""158完整模型合成验收：逐日权重、选轮校准、独立缓存和污染控制。"""
import copy
from datetime import date, timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_season_cap_model import (
    SPECS, CheckpointCache, ParentCache, fit_predict, independent_checks)
from scripts.research.research_market_curvature_model import CheckpointCache as UncappedCache
from scripts.research.verify_market_curvature_model_preflight import reject


def execute():
    output = WORK/"change_direction_round158_model_preflight_2026-11-01.json"
    assert not output.exists()
    tree_path = WORK/"change_direction_round158_tree_preflight_2026-11-01.json"
    tree = load(tree_path)
    assert tree["status"] == "PASS_SEASON_CAP_TREE_SYNTHETIC_ONLY"
    assert len(tree["checks"]) == 36 and len(tree["exhaustive_root_checks"]) == 48
    assert len(tree["corrupt_metadata_controls"]) == 28
    hashes = dict(tree["source_hashes"])
    for path in (tree_path, Path(__file__).resolve(),
                 ROOT/"scripts/research/research_market_season_cap_model.py",
                 ROOT/"scripts/research/research_market_season_cap_selection.py",
                 ROOT/"scripts/research/verify_market_curvature_model_preflight.py"):
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    rng = np.random.default_rng(15802)
    old = []
    for i in range(360):
        v = rng.normal(size=132).tolist()
        v[108:132] = [v[60+j]-v[84+j] for j in range(24)]
        old.append({
            "id": "old"+str(i), "date": str(date(2026, 1, 1)+timedelta(days=i//6)),
            "league": "fixture", "label": i % 3, "season": "2025", "change_features": v,
            "exposure_features": rng.normal(size=64).tolist(),
            "arms": {"market": [.4, .3, .3]}})
    current = [{**copy.deepcopy(old[i]), "id": "current"+str(i), "season": "2026",
                "date": f"2026-09-{1+i//6:02d}"} for i in range(36)]
    past = old+current
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"], "date": "2026-10-01"}
               for r in current[:3]]
    constant = [{**r, "change_features": [0.]*132, "exposure_features": [1.]*64} for r in past]
    no_conditional = old[:120]+[{**r, "label": 1} for r in old[120:]]
    pools = [(past, True), (constant, True), (old, True), (old+current[:18], True),
             ([], False), (old[:12], False), ([{**r, "label": 0} for r in past], False),
             (old[:24]+current[:18], False), (no_conditional, False)]
    checks, caches = [], []
    negatives = mutations = wrong_cache = same_day = future = prior_dependency = 0
    weight_controls = corrupted_selection = 0
    for name, spec in SPECS.items():
        for scenario, (pool, learned) in enumerate(pools):
            cache = CheckpointCache(pool, verify=True)
            ps, meta, extra = fit_predict(pool, targets, spec, cache)
            assert meta["learned"] == learned
            checks.append({"name": name, "scenario": scenario,
                           **independent_checks(pool, targets, spec, ps, meta, extra)})
            pp, mm, _ = fit_predict(pool, targets, spec, cache)
            assert pp == ps and mm == meta
            cache.assert_frozen()
            assert bool(extra) == (scenario in (0, 1, 2, 3, 6, 7))
            if extra:
                assert cache.reuses == len(meta["recent_history_days"])
                for record in extra["oof_records"]:
                    wm = record["fit"]["training_weight_policy"]
                    expected_c = sum(r["season"] == "2026" and r["date"] < record["date"]
                                     for r in pool)
                    assert wm["current_rows"] == expected_c
                    weight_controls += 1
            if learned and scenario == 0:
                assert meta["full_fit"]["training_weight_policy"]["cap_active"]
                for kind in ("rho", "selected_steps", "offset", "oof_weight"):
                    changed, altered_extra = copy.deepcopy(meta), copy.deepcopy(extra)
                    if kind == "rho":
                        changed["selection_checkpoints"][0][0]["shrink"]["rho"] += .01
                    elif kind == "selected_steps":
                        changed["selected_steps"][0] = 79
                    elif kind == "offset":
                        changed["selected_offset"] = 99.
                    else:
                        altered_extra["oof_records"][0]["fit"]["training_weight_policy"]["buffer"] = 26
                    corrupted_selection += reject(lambda: independent_checks(
                        pool, targets, spec, ps, changed, altered_extra, poison=False))
            caches.append({"name": name, "scenario": scenario, "records": len(cache.readback()),
                           "fits": cache.fit_calls, "reuses": cache.reuses, "checks": cache.checks})
            print("SEASON_CAP158_MODEL_SCENARIO", name, scenario, learned, flush=True)
        malformed = [
            (past, [{**targets[0], "season": "2025"}, targets[1]]),
            (past, [{**targets[0], "league": "other"}, targets[1]]),
            (past, [{**targets[0], "date": "2026-10-02"}, targets[1]]),
            ([{**past[0], "date": "2026-10-01"}]+past[1:], targets),
            ([{**past[0], "league": "other"}]+past[1:], targets),
            (past+[past[0]], targets),
            (past+[{**old[-1], "id": "conflict", "date": "2026-09-01"}], targets)]
        for pool, ts in malformed:
            negatives += reject(lambda: fit_predict(pool, ts, spec))
        for cache_type in (ParentCache, UncappedCache):
            wrong_cache += reject(lambda: fit_predict(past, targets, spec, cache_type(past)))
        cache = CheckpointCache(past, verify=True)
        original = cache.get("fixture", "2026", "2026-09-03", spec)
        assert original["fit"]["training_weight_policy"]["current_rows"] == 12
        assert original["fit"]["training_weight_policy"]["old_row_weight"] == 37/360
        altered = copy.deepcopy(past)
        for r in altered:
            if r["date"] >= "2026-09-03":
                r["label"] = (r["label"]+1) % 3
        poisoned = CheckpointCache(altered).get("fixture", "2026", "2026-09-03", spec)
        assert original["fit"] == poisoned["fit"] and original["checkpoints"] == poisoned["checkpoints"]
        same_day += 1
        altered = copy.deepcopy(past)
        for r in altered:
            if r["date"] == "2026-09-02":
                r["label"] = (r["label"]+1) % 3
        changed = CheckpointCache(altered).get("fixture", "2026", "2026-09-03", spec)
        assert changed["fit"]["steps"] != original["fit"]["steps"]
        prior_dependency += 1
        later = [{**copy.deepcopy(r), "id": "future"+r["id"], "date": "2026-11-01"} for r in targets]
        larger = CheckpointCache(past+later)
        larger.get("fixture", "2026", "2026-11-01", spec)
        pp, mm, _ = fit_predict(past, targets, spec, larger)
        qp, qm, _ = fit_predict(past, targets, spec)
        assert pp == qp and mm == qm
        future += 1
        polluted = copy.deepcopy(past)
        polluted[0]["label"] = (polluted[0]["label"]+1) % 3
        negatives += reject(lambda: fit_predict(polluted, targets, spec, larger))
        entry = next(iter(cache.entries.values()))
        entry["record"]["fit"]["algorithm"] = "uncapped157"
        mutations += reject(cache.assert_frozen)
        another = CheckpointCache(past)
        another.pool[0]["label"] = 999
        mutations += reject(another.assert_frozen)
    assert len(checks) == 36 and negatives == 32 and mutations == 8 and wrong_cache == 8
    assert corrupted_selection == 16
    assert sum(q["target_pollution_checks"] for q in checks) == 36
    assert sum(q["calibration_to_selection_isolation_checks"] for q in checks) == 16
    assert sum(q["support_penalty_checks"] for q in checks) == 192
    assert same_day == future == prior_dependency == 4
    assert sum(q.get("full_curvature_node_checks", 0) for q in checks) > 0
    hashes_readback(hashes)
    save(output, {
        "status": "PASS_SEASON_CAP_FULL_MODEL_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "checks": checks, "cache_checks": caches, "target_pollution_controls": 36,
        "calibration_to_selection_isolation_controls": 16,
        "identity_time_and_cache_conflict_controls": negatives,
        "same_day_and_future_label_controls": same_day,
        "future_cache_nonconsumption_controls": future,
        "legitimate_prior_label_dependency_controls": prior_dependency,
        "cache_mutation_controls": mutations, "wrong_algorithm_cache_controls": wrong_cache,
        "oof_daily_weight_count_controls": weight_controls,
        "corrupt_selection_and_weight_controls": corrupted_selection,
        "source_hashes": hashes, "production_activation": False})
    print("SEASON_CAP158_MODEL_PREFLIGHT_PASS", len(checks), negatives, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
