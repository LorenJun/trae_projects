"""第156轮完整模型的合成时序、缓存、惩罚与标量验收。"""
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
from scripts.research.research_market_support_model import (
    SPECS, CheckpointCache, fit_predict, independent_checks)
from scripts.research.research_market_support_core import optimum
from scripts.research.research_market_recent_core import optimum as unpenalized


def reject(call):
    try:
        call()
    except AssertionError:
        return 1
    raise AssertionError("negative_control_was_not_rejected")


def execute():
    output = WORK / "change_direction_round156_model_preflight_2026-11-01.json"
    assert not output.exists()
    arithmetic_path = WORK / "change_direction_round156_arithmetic_preflight_2026-11-01.json"
    arithmetic = load(arithmetic_path)
    assert arithmetic["status"] == "PASS_SUPPORT_PENALTY_ARITHMETIC_ONLY_NO_FIT"
    hashes = dict(arithmetic["source_hashes"])
    for path in (arithmetic_path, Path(__file__).resolve(),
                 ROOT / "scripts/research/research_market_support_model.py",
                 ROOT / "scripts/research/research_market_geometry_core.py",
                 ROOT / "scripts/research/research_market_geometry_tree.py",
                 ROOT / "scripts/research/research_market_decision_core.py"):
        hashes[str(path)] = digest(path)
    hashes_readback(hashes)
    rng = np.random.default_rng(15601)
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
    checks, caches, limits = [], [], []
    negatives = same_day = future = prior_dependency = mutation_controls = 0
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
            assert bool(extra) == (scenario in (0, 1, 2, 3, 6, 7))
            if extra:
                assert cache.reuses == len(meta["recent_history_days"])
            caches.append({"name": name, "scenario": scenario, "records": len(cache.readback()),
                           "fits": cache.fit_calls, "reuses": cache.reuses, "checks": cache.checks})
            print("SUPPORT156_SCENARIO", name, scenario, learned, flush=True)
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
    for h in (0, 1):
        def prob(p):
            return [(1-p)*.6, p, (1-p)*.4] if h == 0 else [.7*p, .3, .7*(1-p)]
        rows = [{"season": "2026", "label": (1 if h == 0 else 0) if i % 5 == 0 else 2,
                 "arms": {"market": prob(.1)}} for i in range(100000)]
        pp = [prob(.9)]*len(rows)
        q, baseline = optimum(rows, pp, h), unpenalized(rows, pp, h)
        assert q["rho"] == 1/100008
        assert abs(q["lambda"]-baseline["lambda"]) < 1e-5
        limits.append({"head": h, "rho": q["rho"], "penalized_lambda": q["lambda"],
                       "unpenalized_lambda": baseline["lambda"]})
        # Uniform weight scaling with rho fixed leaves normalized NLL and J unchanged.
        from scripts.research.verify_market_support_arithmetic import scalar
        small = [{**r, "season": "2025"} for r in rows[:10]]
        a, value, derivative, rho, _, _ = scalar(small, pp[:10], h)
        for scale in (.25, 1., 4.):
            weights = [scale*.25]*10
            import math
            p = .1+a*.8
            labels = [r["label"] == (1 if h == 0 else 0) for r in small]
            loss = math.fsum(-w*(math.log(p) if y else math.log1p(-p))
                             for w, y in zip(weights, labels))/math.fsum(weights)
            assert abs(value(a)[1]-loss-rho*a*a) < 1e-12
    assert len(checks) == 36 and negatives == 32 and mutation_controls == 8
    assert sum(q["target_pollution_checks"] for q in checks) == 36
    assert sum(q["calibration_to_selection_isolation_checks"] for q in checks) == 16
    assert sum(q["support_penalty_checks"] for q in checks) == 192
    assert same_day == future == prior_dependency == 4
    # The limit/uniform controls import this verifier: bind it into provenance.
    path = ROOT / "scripts/research/verify_market_support_arithmetic.py"
    assert hashes[str(path)] == digest(path)
    hashes_readback(hashes)
    save(output, {
        "status": "PASS_SUPPORT_FULL_MODEL_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "checks": checks, "cache_checks": caches, "rho_limit_controls": limits,
        "uniform_weight_scaling_controls": 6,
        "target_pollution_controls": 36, "calibration_to_selection_isolation_controls": 16,
        "cold_start_controls": 20, "identity_time_and_cache_conflict_controls": negatives,
        "same_day_and_future_label_controls": same_day,
        "future_cache_nonconsumption_controls": future,
        "legitimate_prior_label_dependency_controls": prior_dependency,
        "cache_mutation_controls": mutation_controls, "source_hashes": hashes,
        "production_activation": False})
    print("SUPPORT156_SYNTHETIC_PASS", len(checks), negatives, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
