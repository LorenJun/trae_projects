"""159真实完整队列训练与独立重拟合；前置验收不足时不启动。"""
import argparse
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_calibration_bound import (
    SPECS, POLICY, CheckpointCache, fit_predict, independent_checks)

FOLDER = WORK/"change_direction_round159_2026-11-01"
FREEZE = WORK/"change_direction_round159_full_source_freeze_2026-11-01.json"
RECEIPT = WORK/"change_direction_round159_verification_2026-11-01.json"
PARENT = WORK/"change_direction_round158_2026-11-01"


def raw_sources():
    parent_path = WORK/"change_direction_round158_report_readback_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_REPORT_AND_FINAL_SOURCE_READBACK"
    assert parent["full_target_denominator"] == 258
    assert max(parent["candidate_best_hits"], parent["historical_best_hits"]) < 168
    parent_state = WORK/"change_direction_round158_pipeline_2026-11-01.json"
    state = load(parent_state)
    assert state["status"] == "PASS" and state["stage"] == "complete"
    arithmetic_path = WORK/"change_direction_round159_arithmetic_preflight_2026-11-01.json"
    model_path = WORK/"change_direction_round159_model_preflight_2026-11-01.json"
    structural_path = WORK/"change_direction_round159_pipeline_preflight_2026-11-01.json"
    arithmetic, model, structural = (load(p) for p in (arithmetic_path, model_path, structural_path))
    assert arithmetic["status"] == "PASS_CALIBRATION_BOUND_ARITHMETIC_ONLY_NO_REAL_FIT"
    assert len(arithmetic["checks"]) == 300 and arithmetic["metadata_corruption_controls"] == 26
    assert arithmetic["invalid_input_controls"] == 7 and all(arithmetic["solution_counts"].values())
    assert model["status"] == "PASS_CALIBRATION_BOUND_MODEL_SYNTHETIC_ONLY"
    assert model["no_real_model_fit"] and len(model["checks"]) == 4
    assert all(q["target_pollution_checks"] == 1 and q["corrupt_upper_controls"] == 1
               for q in model["checks"])
    assert structural["status"] == "PASS_CALIBRATION_BOUND_PIPELINE_STRUCTURE_NO_REAL_FIT"
    assert structural["no_real_model_fit"] and structural["policy"] == POLICY
    hashes = dict(parent["source_hashes"])
    for receipt in (arithmetic, model, structural):
        for p, h in receipt["source_hashes"].items():
            assert p not in hashes or hashes[p] == h
            hashes[p] = h
    for path in (parent_path, parent_state, arithmetic_path, model_path, structural_path,
                 Path(__file__).resolve(), ROOT/"scripts/research/research_market_calibration_bound.py",
                 ROOT/"scripts/research/research_market_calibration_bound_pipeline.py",
                 WORK/"change_direction_round159_preregistration_2026-11-01.md"):
        h = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == h
        hashes[str(path)] = h
    hashes_readback(hashes)
    return hashes


def freeze():
    assert not FREEZE.exists() and not FOLDER.exists()
    hashes = raw_sources()
    save(FREEZE, dict(status="PASS_FULL_SOURCE_FREEZE_BEFORE_REAL_FIT",
                     real_fit_started=False, policy=POLICY, source_hashes=hashes))
    print("SOURCE159_FROZEN", len(hashes), flush=True)


def sources():
    hashes = raw_sources()
    receipt = load(FREEZE)
    assert receipt["status"] == "PASS_FULL_SOURCE_FREEZE_BEFORE_REAL_FIT"
    assert receipt["policy"] == POLICY and receipt["source_hashes"] == hashes
    return {**hashes, str(FREEZE): digest(FREEZE)}


def execute(verify=False):
    hashes = sources()
    pool, inherited = load(PARENT/"features.json"), load(PARENT/"predictions.json")
    fi = {r["id"]: r for r in pool}
    assert len(pool) == len(fi) == 1433 and len(inherited) == 258
    assert len({r["id"] for r in inherited}) == 258
    if verify:
        assert load(FOLDER/"model_policy.json") == POLICY
        assert load(FOLDER/"model_source_hashes.json") == hashes
        saved = load(FOLDER/"predictions.json")
        saved_folds = load(FOLDER/"folds.json")
    else:
        assert not FOLDER.exists() and FOLDER.parent.is_dir()
        FOLDER.mkdir()
        for name, value in (("features", pool), ("model_policy", POLICY), ("model_source_hashes", hashes)):
            save(FOLDER/(name+".json"), value)
    rows, folds, checks = [], [], {}
    cache = CheckpointCache(pool, verify=verify)
    for day, league in sorted({(r["date"], r["league"]) for r in inherited}):
        originals = [r for r in inherited if r["date"] == day and r["league"] == league]
        targets = [{**fi[r["id"]], "arms": r["arms"]} for r in originals]
        assert all(all(fi[r["id"]][k] == r[k] for k in
                       ("date", "league", "goals", "label", "home", "away")) for r in originals)
        past = [r for r in pool if r["date"] < day and r["league"] == league]
        fold = dict(date=day, league=league, target_ids=[r["id"] for r in targets],
                    training_ids=[r["id"] for r in past], schemes={})
        predictions = {}
        for name, spec in SPECS.items():
            ps, meta, extra = fit_predict(past, targets, spec, cache)
            predictions[name] = ps
            fold["schemes"][name] = meta
            if verify:
                local = independent_checks(past, targets, spec, ps, meta, extra)
                poisoned = copy.deepcopy(targets)
                for r in poisoned:
                    r.update(label=-999, goals=[999, 888], xg=[777, 666])
                pp, mm, _ = fit_predict(past, poisoned, spec, cache)
                assert pp == ps and mm == meta
                local["target_pollution_checks"] = 1
                for k, value in local.items():
                    checks[k] = (max(checks.get(k, 0), value) if "max_" in k
                                 else checks.get(k, 0)+value)
        if verify:
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        for j, original in enumerate(originals):
            row = copy.deepcopy(original)
            for name, ps in predictions.items():
                row["arms"][name] = ps[j]
                for base, suffix in (("market", "_market25"), ("round94_best", "_round94_25")):
                    row["arms"][name+suffix] = [
                        .25*ps[j][c]+.75*original["arms"][base][c] for c in range(3)]
            assert len(row["arms"]) == 402
            assert all(len(p) == 3 and all(math.isfinite(v) and v > 0 for v in p)
                       and abs(math.fsum(p)-1) < 1e-10 for p in row["arms"].values())
            rows.append(row)
        print("MODEL159", day, league, len(rows), "oof_fits", cache.fit_calls,
              "verified" if verify else "trained", flush=True)
    assert len(folds) == 88 and len(rows) == 258
    summary = summarize(rows, list(rows[0]["arms"]))
    records = cache.readback()
    hashes_readback(hashes)
    if verify:
        assert rows == saved and folds == saved_folds
        assert summary == load(FOLDER/"summary.json") and records == load(FOLDER/"oof_cache.json")
        assert checks["partition_checks"] == checks["target_pollution_checks"] == 352
        assert not RECEIPT.exists()
        save(RECEIPT, dict(status="PASS", full_target_denominator=258, folds=88, refits=352,
            **checks, oof_unique_fit_calls=cache.fit_calls, oof_checks=cache.checks,
            source_hashes=hashes, production_activation=False))
    else:
        for name, value in (("predictions", rows), ("summary", summary), ("folds", folds),
                            ("oof_cache", records)):
            save(FOLDER/(name+".json"), value)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    freeze() if args.freeze else execute(args.verify)
