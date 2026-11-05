"""第153轮完整258目标训练与几何双头逐日独立复算。"""
import argparse
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_draw_models import numeric_sources
from scripts.research.research_market_prequential_models import POLICY as PARENT_POLICY
from scripts.research.research_market_geometry_core import (
    SPECS, CheckpointCache, fit_predict, independent_checks)
from scripts.research.research_market_geometry_tree import independent_vectors

FOLDER = WORK / "change_direction_round153_2026-11-01"
RECEIPT = WORK / "change_direction_round153_verification_2026-11-01.json"
FREEZE = WORK / "change_direction_round153_full_source_freeze_2026-11-01.json"
POLICY = {
    **copy.deepcopy(PARENT_POLICY), "round": 153, "specs": SPECS, "inherited_arms": 318,
    "head_widths": {"compact": [54, 58], "expanded": [118, 122]},
    "head_inputs": ["symmetric_process_geometry", "original_direction_vector"],
    "draw_omits_adjusted_state28": True,
    "geometry_exchange_scope": "summary_algebra_not_real_fixture_or_final_probability"}


def raw_sources():
    parent_path = WORK / "change_direction_round152_report_readback_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_REPORT_AND_FINAL_SOURCE_READBACK"
    assert parent["full_target_denominator"] == 258
    assert max(parent["candidate_best_hits"], parent["historical_best_hits"]) < 168
    model_path = WORK / "change_direction_round153_model_preflight_2026-11-01.json"
    tree_path = WORK / "change_direction_round153_tree_preflight_2026-11-01.json"
    eligibility_path = WORK / "change_direction_round153_eligibility_2026-11-01.json"
    pipeline_path = WORK / "change_direction_round153_pipeline_preflight_2026-11-01.json"
    preflight, tree, eligibility = (load(p) for p in (model_path, tree_path, eligibility_path))
    assert preflight["status"] == "PASS_GEOMETRY_PREQUENTIAL_MODEL_SYNTHETIC_ONLY"
    assert preflight["no_real_model_fit"] and len(preflight["checks"]) == 32
    assert preflight["target_pollution_controls"] == 32
    assert preflight["calibration_to_selection_isolation_controls"] == 12
    assert preflight["cache_mutation_controls"] == 8
    assert tree["status"] == "PASS_DUAL_HEAD_GEOMETRY_SYNTHETIC_AND_REAL_FIELDS_NO_REAL_FIT"
    assert tree["no_real_model_fit"] and tree["real_head_vector_checks"] == 5732
    assert eligibility["status"] == "PASS_GEOMETRY_IDENTITY_ELIGIBILITY_NO_FIT"
    assert eligibility["no_real_model_fit"] and eligibility["full_target_denominator"] == 258
    pipeline = load(pipeline_path)
    assert pipeline["status"] == "PASS_PIPELINE_STRUCTURE_AND_WAIT_ROUTING_NO_REAL_FIT"
    assert pipeline["no_real_model_fit"] and pipeline["policy"] == POLICY
    hashes = dict(parent["source_hashes"])
    for sources in (
        preflight["source_hashes"], tree["source_hashes"],
        eligibility["source_hashes"], pipeline["source_hashes"], numeric_sources()):
        for path, value in sources.items():
            assert path not in hashes or hashes[path] == value
            hashes[path] = value
    for path in (
        parent_path, model_path, tree_path, eligibility_path, pipeline_path, Path(__file__).resolve(),
        ROOT / "scripts/research/research_market_geometry_pipeline.py",
        ROOT / "scripts/research/verify_market_geometry_final_readback.py",
        ROOT / "scripts/research/continue_market_geometry_after_parent.py",
        WORK / "change_direction_round153_preregistration_2026-11-01.md",
        WORK / "change_direction_round153_pipeline_preflight_2026-11-01.md"):
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    return hashes


def freeze():
    assert not FREEZE.exists() and not FOLDER.exists()
    hashes = raw_sources()
    save(FREEZE, {
        "status": "PASS_FULL_SOURCE_FREEZE_BEFORE_REAL_FIT", "real_fit_started": False,
        "policy": POLICY, "source_hashes": hashes})
    print("SOURCE153_FROZEN", len(hashes), flush=True)


def sources():
    hashes = raw_sources()
    receipt = load(FREEZE)
    assert receipt["status"] == "PASS_FULL_SOURCE_FREEZE_BEFORE_REAL_FIT"
    assert receipt["policy"] == POLICY and receipt["source_hashes"] == hashes
    return {**hashes, str(FREEZE): digest(FREEZE)}


def execute(verify=False):
    hashes = sources()
    features = load(WORK / "change_direction_round139_2026-11-01/features.json")
    inherited = load(WORK / "change_direction_round152_2026-11-01/predictions.json")
    fi = {r["id"]: r for r in features}
    assert len(features) == len(fi) == 1433 and len(inherited) == 258
    vector_checks = 0
    for row in features:
        for design in ("compact", "expanded"):
            independent_vectors(row, design)
            vector_checks += 2
    if verify:
        assert load(FOLDER / "model_source_hashes.json") == hashes
        assert load(FOLDER / "model_policy.json") == POLICY
        saved_rows = {r["id"]: r for r in load(FOLDER / "predictions.json")}
        saved_folds = load(FOLDER / "folds.json")
    else:
        assert not FOLDER.exists() and FOLDER.parent.is_dir()
        FOLDER.mkdir()
        for name, value in (
            ("features", features), ("model_source_hashes", hashes), ("model_policy", POLICY)):
            save(FOLDER / (name+".json"), value)
    cache = CheckpointCache(features, verify=verify)
    rows, folds, checks = [], [], {}
    for day, league in sorted({(r["date"], r["league"]) for r in inherited}):
        originals = [r for r in inherited if r["date"] == day and r["league"] == league]
        targets = [{**fi[r["id"]], "arms": r["arms"]} for r in originals]
        assert all(all(fi[r["id"]][key] == r[key] for key in
                       ("date", "league", "goals", "label", "home", "away")) for r in originals)
        past = [r for r in features if r["date"] < day and r["league"] == league]
        fold = {
            "date": day, "league": league, "target_ids": [r["id"] for r in targets],
            "training_ids": [r["id"] for r in past], "schemes": {}}
        results = {}
        for name, spec in SPECS.items():
            ps, meta, extra = fit_predict(past, targets, spec, cache)
            results[name] = ps
            fold["schemes"][name] = meta
            if verify:
                local = independent_checks(past, targets, spec, ps, meta, extra, poison=False)
                changed = copy.deepcopy(targets)
                for row in changed:
                    row.update(label=-999, goals=[999, 888], xg=[777, 666])
                pp, mm, _ = fit_predict(past, changed, spec, cache)
                assert pp == ps and mm == meta
                local["target_pollution_checks"] = 1
                for key, value in local.items():
                    checks[key] = (
                        max(checks.get(key, 0), value) if "max_" in key
                        else checks.get(key, 0)+value)
        if verify:
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        for j, original in enumerate(originals):
            row = copy.deepcopy(original)
            for name, ps in results.items():
                row["arms"][name] = ps[j]
                for baseline, suffix in (("market", "_market25"), ("round94_best", "_round94_25")):
                    row["arms"][name+suffix] = [
                        .25*ps[j][c]+.75*original["arms"][baseline][c] for c in range(3)]
            assert len(row["arms"]) == 330
            if verify:
                assert row == saved_rows[row["id"]]
            rows.append(row)
        print("MODEL153", day, league, len(rows), "oof_fits", cache.fit_calls,
              "verified" if verify else "trained", flush=True)
    records = cache.readback()
    assert len(folds) == 88 and len(rows) == len({r["id"] for r in rows}) == 258
    assert vector_checks == 5732
    summary = summarize(rows, list(rows[0]["arms"]))
    hashes_readback(hashes)
    if verify:
        assert len(saved_folds) == 88 and summary == load(FOLDER / "summary.json")
        assert records == load(FOLDER / "oof_cache.json")
        assert not RECEIPT.exists()
        save(RECEIPT, {
            "status": "PASS", "full_target_denominator": 258, "folds": 88, "refits": 352,
            "independent_vector_checks": vector_checks, **checks,
            "oof_unique_fit_calls": cache.fit_calls, "oof_checks": cache.checks,
            "oof_cache_reuses_including_target_controls": cache.reuses,
            "calibration_supervision_pollution_scope":
                POLICY["calibration_to_earlier_selection_pollution_scope"],
            "source_hashes": hashes})
    else:
        for name, value in (
            ("predictions", rows), ("summary", summary), ("folds", folds), ("oof_cache", records)):
            save(FOLDER / (name+".json"), value)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    freeze() if args.freeze else execute(args.verify)
