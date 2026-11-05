"""第155轮混合季凸选择、逐日缓存与监督隔离合成验收。"""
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
from scripts.research.research_market_recent_core import (
    SPECS, optimum, CheckpointCache, fit_predict, independent_checks)


def reject(call):
    try:
        call()
    except AssertionError:
        return 1
    raise AssertionError("negative_control_was_not_rejected")


def arithmetic():
    controls = []
    for head in (0, 1):
        def probability(value):
            return [(1-value)*.6, value, (1-value)*.4] if head == 0 else [
                .7*value, .3, .7*(1-value)]
        for kind, base, candidate, expected in (
            ("weighted_interior", .1, .9, .125),
            ("zero_delta", .2, .2, 0.), ("zero_boundary", .3, .9, 0.),
            ("one_boundary", .05, .1, 1.)):
            rows = [{"id": str(i), "season": "2025" if i < 3 else "2026",
                     "label": (1 if head == 0 else 0) if i < 3 else 2,
                     "arms": {"market": probability(base)}} for i in range(6)]
            pp = [probability(candidate) for _ in rows]
            if head == 1:
                rows.append({"id": "excluded", "season": "2026", "label": 1,
                             "arms": {"market": [.01, .98, .01]}})
                pp.append([.8, .1, .1])
            q = optimum(rows, pp, head)
            assert abs(q["lambda"]-expected) < 1e-12
            assert q["supervision_rows"] == 6 and q["effective_weight"] == 3.75
            p = base+expected*(candidate-base)
            import math
            loss = -.2*math.log(p)-.8*math.log1p(-p)
            assert abs(q["binary_nll"]-loss) < 1e-12
            controls.append({"head": head, "kind": kind, **q})
        same = [{"season": "2025", "label": (1 if head == 0 else 0) if i < 3 else 2,
                 "arms": {"market": probability(.2)}} for i in range(6)]
        pp = [probability(.8) for _ in same]
        a = optimum(same, pp, head)
        b = optimum([{**r, "season": "2026"} for r in same], pp, head)
        assert all(abs(a[key]-b[key]) < 1e-12 for key in (
            "lambda", "binary_nll", "derivative_zero", "derivative_one"))
        assert a["effective_weight"]*4 == b["effective_weight"]
        controls.append({"head": head, "kind": "uniform_weight_scaling_invariance", **a})
        assert reject(lambda: optimum([{**same[0], "season": "2030"}], pp[:1], head)) == 1
    return controls


def execute():
    output = WORK / "change_direction_round155_model_preflight_2026-11-01.json"
    assert not output.exists()
    eligibility_path = WORK / "change_direction_round155_eligibility_2026-11-01.json"
    eligibility = load(eligibility_path)
    assert eligibility["status"] == "PASS_RECENT_HISTORY_IDENTITY_ELIGIBILITY_NO_FIT"
    hashes = dict(eligibility["source_hashes"])
    for path in (eligibility_path, Path(__file__).resolve(),
                 ROOT / "scripts/research/research_market_recent_core.py"):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    scalar = arithmetic()
    rng = np.random.default_rng(15501)
    old = []
    for i in range(240):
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
    checks, cache_checks = [], []
    negatives = same_day = future = prior_dependency = reused = mutation_controls = 0
    for name, spec in SPECS.items():
        for scenario, (pool, learned) in enumerate(pools):
            cache = CheckpointCache(pool, verify=True)
            ps, meta, extra = fit_predict(pool, targets, spec, cache)
            assert meta["learned"] == learned
            q = independent_checks(pool, targets, spec, ps, meta, extra)
            checks.append({"name": name, "scenario": scenario, **q})
            pp, mm, _ = fit_predict(pool, targets, spec, cache)
            assert pp == ps and mm == meta
            cache.assert_frozen()
            cache_checks.append({"name": name, "scenario": scenario,
                                 "learned": meta["learned"], "has_oof_records": bool(extra),
                                 "fits": cache.fit_calls, "reuses": cache.reuses,
                                 "checks": cache.checks, "records": len(cache.readback())})
            assert bool(extra) == (scenario in (0, 1, 2, 3, 6, 7))
            if extra:
                assert cache.reuses == len(meta["recent_history_days"])
                reused += 1
            print("RECENT155_SCENARIO", name, scenario, learned, flush=True)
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
        cache = CheckpointCache(past, verify=True)
        original = cache.get("fixture", "2026", "2026-09-03", spec)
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
        entry["record"]["checkpoints"][0]["probabilities"][0][0] += .01
        mutation_controls += reject(cache.assert_frozen)
        another = CheckpointCache(past)
        another.pool[0]["label"] = 999
        mutation_controls += reject(another.assert_frozen)
    assert len(checks) == 36 and negatives == 32 and len(scalar) == 10
    assert sum(q["target_pollution_checks"] for q in checks) == 36
    assert sum(q["calibration_to_selection_isolation_checks"] for q in checks) == 16
    assert sum(q["binary_shrink_optimality_checks"] for q in checks) == 192
    assert same_day == future == prior_dependency == 4 and mutation_controls == 8
    assert reused == sum(q["has_oof_records"] for q in cache_checks) == 24
    hashes_readback(hashes)
    save(output, {
        "status": "PASS_RECENT_MIXED_SEASON_SELECTION_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "arithmetic": scalar, "checks": checks, "cache_checks": cache_checks,
        "target_pollution_controls": 36, "calibration_to_selection_isolation_controls": 16,
        "cold_start_controls": 20, "identity_time_and_cache_conflict_controls": negatives,
        "same_day_and_future_label_controls": same_day,
        "future_cache_nonconsumption_controls": future,
        "legitimate_prior_label_dependency_controls": prior_dependency,
        "cache_mutation_controls": mutation_controls, "cache_reuse_controls": reused,
        "source_hashes": hashes, "production_activation": False})
    print("RECENT155_SYNTHETIC_PASS", len(checks), negatives, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
