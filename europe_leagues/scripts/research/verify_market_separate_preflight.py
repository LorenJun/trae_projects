"""第154轮双分支凸选择、标量组合及合成时序污染验收；无真实拟合。"""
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
from scripts.research.research_market_separate_core import (
    SPECS, optimum, assemble, CheckpointCache, fit_predict, independent_checks)


def reject(call):
    try:
        call()
    except AssertionError:
        return 1
    raise AssertionError("negative_control_was_not_rejected")


def arithmetic():
    controls = []
    for head in (0, 1):
        for kind, base, candidate, expected in (
            ("interior", .2, .8, .5), ("zero_delta", .2, .2, 0.),
            ("zero_boundary", .6, .9, 0.), ("one_boundary", .1, .2, 1.)):
            def probability(value):
                return [(1-value)*.6, value, (1-value)*.4] if head == 0 else [
                    .7*value, .3, .7*(1-value)]
            rows = [{"id": str(i), "label": (1 if head == 0 else 0) if i < 3 else 2,
                     "arms": {"market": probability(base)}} for i in range(6)]
            pp = [probability(candidate) for _ in rows]
            if head == 1:
                rows.append({"id": "excluded_draw", "label": 1,
                             "arms": {"market": [.01, .98, .01]}})
                pp.append([.8, .1, .1])
            q = optimum(rows, pp, head)
            assert abs(q["lambda"]-expected) < 1e-12
            assert q["supervision_rows"] == 6
            # Independent exact binary likelihood at known optimum and a dense grid.
            p = base+expected*(candidate-base)
            nll = -(math.log(p)+math.log1p(-p))/2
            assert abs(q["binary_nll"]-nll) < 1e-12
            assert all(-(math.log(base+t*(candidate-base))+
                         math.log1p(-base-t*(candidate-base)))/2 >= nll-1e-12
                       for t in np.linspace(0, 1, 101))
            controls.append({"head": head, "kind": kind, **q})
    rows = [{"arms": {"market": [.52, .23, .25]}}]
    chosen = [{"steps": 0, "shrink": {"lambda": .8}},
              {"steps": 80, "shrink": {"lambda": 0.}}]
    assert assemble(rows, [[.1, .8, .1]], [[.8, .1, .1]], chosen) == [
        rows[0]["arms"]["market"]]
    for head in (0, 1):
        current = copy.deepcopy(chosen)
        current[head] = {"steps": 5, "shrink": {"lambda": .7}}
        ps = assemble(rows, [[.3, .5, .2]], [[.6, .2, .2]], current)
        original, result = rows[0]["arms"]["market"], ps[0]
        if head == 0:
            assert abs(result[0]/result[2]-original[0]/original[2]) < 1e-12
        else:
            assert result[1] == original[1]
    return controls


def execute():
    output = WORK / "change_direction_round154_model_preflight_2026-11-01.json"
    assert not output.exists()
    frozen_path = WORK / "change_direction_round153_full_source_freeze_2026-11-01.json"
    frozen = load(frozen_path)
    assert frozen["status"] == "PASS_FULL_SOURCE_FREEZE_BEFORE_REAL_FIT"
    hashes = dict(frozen["source_hashes"])
    for path in (
        frozen_path, Path(__file__).resolve(),
        ROOT / "scripts/research/research_market_separate_core.py",
        WORK / "change_direction_round154_preregistration_2026-11-01.md"):
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    scalar = arithmetic()
    rng = np.random.default_rng(15401)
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
    no_conditional = old+[{**r, "label": 1} for r in current]
    pools = [(past, True), (constant, True), (old+current[:18], True),
             ([], False), (old, False), (short, False),
             ([{**r, "label": 0} for r in past], False), (old[:12]+current[:18], False),
             (no_conditional, False)]
    checks, cache_checks = [], []
    negatives = same_day = future = prior_dependency = reused = mutation_controls = 0
    for name, spec in SPECS.items():
        for scenario, (pool, learned) in enumerate(pools):
            cache = CheckpointCache(pool, verify=True)
            ps, meta, extra = fit_predict(pool, targets, spec, cache)
            assert meta["learned"] == learned
            check = independent_checks(pool, targets, spec, ps, meta, extra)
            checks.append({"name": name, "scenario": scenario, **check})
            pp, mm, _ = fit_predict(pool, targets, spec, cache)
            assert pp == ps and mm == meta
            cache.assert_frozen()
            cache_checks.append({
                "fits": cache.fit_calls, "reuses": cache.reuses,
                "checks": cache.checks, "records": len(cache.readback())})
            if extra:
                assert cache.reuses == len(meta["current_history_days"])
                reused += 1
            print("SEPARATE154_SCENARIO", name, scenario, learned, flush=True)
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
    hashes_readback(hashes)
    assert len(checks) == 36 and negatives == 32 and len(scalar) == 8
    assert sum(q["target_pollution_checks"] for q in checks) == 36
    assert sum(q["calibration_to_selection_isolation_checks"] for q in checks) == 12
    assert same_day == future == prior_dependency == 4 and mutation_controls == 8 and reused == 20
    assert sum(q["binary_shrink_optimality_checks"] for q in checks) == 144
    assert sum(q["nll_factorization_checks"] for q in checks) == 12
    save(output, {
        "status": "PASS_SEPARATE_HEAD_SELECTION_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "arithmetic": scalar, "checks": checks, "cache_checks": cache_checks,
        "target_pollution_controls": 36, "calibration_to_selection_isolation_controls": 12,
        "cold_start_controls": 24, "identity_time_and_cache_conflict_controls": negatives,
        "same_day_and_future_label_controls": same_day,
        "future_cache_nonconsumption_controls": future,
        "legitimate_prior_label_dependency_controls": prior_dependency,
        "cache_mutation_controls": mutation_controls, "cache_reuse_controls": reused,
        "source_hashes": hashes, "production_activation": False})
    print("SEPARATE154_SYNTHETIC_PASS", len(checks), negatives, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
