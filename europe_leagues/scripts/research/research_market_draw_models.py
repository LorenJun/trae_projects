"""第147轮全量模型；独立冻结新策略与完整数值依赖。"""
import argparse
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy
import scipy
import sklearn
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_earlystop_core import POLICY as EARLY_POLICY
from scripts.research.research_market_draw_core import SPECS, fit_predict, independent_checks

FOLDER = WORK/"change_direction_round147_2026-11-01"
RECEIPT = WORK/"change_direction_round147_verification_2026-11-01.json"
FREEZE = WORK/"change_direction_round147_full_source_freeze_2026-11-01.json"
POLICY = {**EARLY_POLICY, "round": 147, "specs": SPECS, "inherited_arms": 246,
          "selection": "joint_minimum_weighted_validation_nll_steps_and_anchored_shrink",
          "lambda_bounds": [0., 1.], "lambda_solver": "endpoint_checks_then60_bisections",
          "tie_rule": "exact_equal_lower_steps_then_lower_lambda", "zero_step_exact_market": True,
          "draw_anchor": "market_draw_with_tree_conditional_home_away",
          "exact_draw_preserved_arms": "pure_and_market25_only",
          "numeric_dependencies_frozen_before_real_fit": True}


def numeric_sources():
    sources = {}
    for module in (numpy, scipy, sklearn):
        base = Path(module.__file__).resolve().parent
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.suffix in (".py", ".so", ".dylib"):
                sources[str(path)] = digest(path)
    assert sources
    return sources


def raw_sources():
    parent_path = WORK/"change_direction_round146_report_readback_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_REPORT_AND_FINAL_SOURCE_READBACK"
    assert parent["full_target_denominator"] == 258
    assert max(parent["historical_best_hits"], parent["candidate_best_hits"]) < 168
    numeric_path = WORK/"change_direction_round146_numeric_dependency_readback_2026-11-01.json"
    numeric = load(numeric_path)
    assert numeric["status"].startswith("PASS")
    capture_path = WORK/"change_direction_round146_numeric_dependencies_2026-11-01.json"
    capture = load(capture_path)
    assert capture["status"] == "PASS_SUPPLEMENTARY_NUMERIC_DEPENDENCY_CAPTURE"
    assert capture["captured_stage"] == "training"
    preflight_path = WORK/"change_direction_round147_model_preflight_2026-11-01.json"
    preflight = load(preflight_path)
    assert preflight["status"] == "PASS_MODEL_SYNTHETIC_ONLY" and preflight["no_real_model_fit"]
    assert len(preflight["checks"]) == 24 and len(preflight["optimization_checks"]) == 68
    hashes = dict(parent["source_hashes"])
    # Recheck the actual capture manifest directly. Its capture time is not backdated.
    for source in (capture, preflight):
        for path, value in source["source_hashes"].items():
            assert path not in hashes or hashes[path] == value
            hashes[path] = value
    for path, value in numeric_sources().items():
        assert path not in hashes or hashes[path] == value
        hashes[path] = value
    for path in (parent_path, numeric_path, capture_path, preflight_path, Path(__file__).resolve(),
                 ROOT/"scripts/research/research_market_draw_pipeline.py",
                 ROOT/"scripts/research/verify_market_draw_final_readback.py",
                 ROOT/"scripts/research/continue_market_draw_after_parent.py",
                 WORK/"change_direction_round147_preregistration_2026-11-01.md"):
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    return hashes


def freeze():
    assert not FREEZE.exists() and not FOLDER.exists()
    hashes = raw_sources()
    save(FREEZE, {"status": "PASS_FULL_SOURCE_FREEZE_BEFORE_REAL_FIT",
                  "real_fit_started": False, "policy": POLICY, "source_hashes": hashes})
    print("SOURCE147_FROZEN", len(hashes), flush=True)


def sources():
    hashes = raw_sources()
    receipt = load(FREEZE)
    assert receipt["status"] == "PASS_FULL_SOURCE_FREEZE_BEFORE_REAL_FIT"
    assert receipt["policy"] == POLICY and receipt["source_hashes"] == hashes
    return {**hashes, str(FREEZE): digest(FREEZE)}


def execute(verify=False):
    hashes = sources()
    features = load(WORK/"change_direction_round139_2026-11-01/features.json")
    inherited = load(WORK/"change_direction_round146_2026-11-01/predictions.json")
    fi = {r["id"]: r for r in features}
    assert len(fi) == len(features) == 1433 and len(inherited) == 258
    if verify:
        assert load(FOLDER/"model_source_hashes.json") == hashes
        assert load(FOLDER/"model_policy.json") == POLICY
        saved_rows = {r["id"]: r for r in load(FOLDER/"predictions.json")}
        saved_folds = load(FOLDER/"folds.json")
    else:
        assert not FOLDER.exists() and FOLDER.parent.is_dir()
        FOLDER.mkdir()
        for name, value in (("features", features), ("model_source_hashes", hashes),
                            ("model_policy", POLICY)):
            save(FOLDER/(name+".json"), value)
    rows, folds, checks = [], [], {}
    for day, league in sorted({(r["date"], r["league"]) for r in inherited}):
        originals = [r for r in inherited if r["date"] == day and r["league"] == league]
        targets = [{**fi[r["id"]], "arms": r["arms"]} for r in originals]
        assert all(all(fi[r["id"]][k] == r[k] for k in
                       ("date", "league", "goals", "label", "home", "away")) for r in originals)
        past = [r for r in features if r["date"] < day and r["league"] == league]
        fold = {"date": day, "league": league, "target_ids": [r["id"] for r in targets],
                "training_ids": [r["id"] for r in past], "schemes": {}}
        results = {}
        for name, spec in SPECS.items():
            ps, meta, extra = fit_predict(past, targets, spec)
            results[name] = ps
            fold["schemes"][name] = meta
            if verify:
                for key, value in independent_checks(past, targets, spec, ps, meta, extra).items():
                    checks[key] = max(checks.get(key, 0), value) if "max_" in key else checks.get(key, 0)+value
        if verify:
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        for j, original in enumerate(originals):
            row = copy.deepcopy(original)
            for name, ps in results.items():
                row["arms"][name] = ps[j]
                for baseline, suffix in (("market", "_market25"), ("round94_best", "_round94_25")):
                    fused = [.25*ps[j][c]+.75*original["arms"][baseline][c] for c in range(3)]
                    if baseline == "market":
                        fused[1] = original["arms"]["market"][1]
                    row["arms"][name+suffix] = fused
                assert row["arms"][name][1] == row["arms"][name+"_market25"][1] == row["arms"]["market"][1]
            assert len(row["arms"]) == 258
            if verify:
                assert row == saved_rows[row["id"]]
            rows.append(row)
        print("MODEL147", day, league, len(rows), "verified" if verify else "trained", flush=True)
    assert len(folds) == 88 and len(rows) == len({r["id"] for r in rows}) == 258
    summary = summarize(rows, list(rows[0]["arms"]))
    hashes_readback(hashes)
    if verify:
        assert len(saved_folds) == 88 and summary == load(FOLDER/"summary.json")
        assert checks["target_draw_identity_checks"] == 4*258
        assert not RECEIPT.exists()
        save(RECEIPT, {"status": "PASS", "full_target_denominator": 258, "folds": 88,
                       "refits": 352, **checks, "source_hashes": hashes})
    else:
        for name, value in (("predictions", rows), ("summary", summary), ("folds", folds)):
            save(FOLDER/(name+".json"), value)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    freeze() if args.freeze else execute(args.verify)
