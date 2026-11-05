"""第144轮历史日期块分离模型的合成资格、全量训练和独立复核。"""
import argparse
import copy
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_tree_core import library_sources
from scripts.research.research_market_chronotree_core import SPECS, POLICY, fit_predict, independent_checks

FOLDER = WORK/"change_direction_round144_2026-11-01"
SYNTHETIC = WORK/"change_direction_round144_model_synthetic_2026-11-01.json"
RECEIPT = WORK/"change_direction_round144_verification_2026-11-01.json"


def synthetic():
    assert not SYNTHETIC.exists()
    rng = np.random.default_rng(144)
    past = [{"id": str(i), "date": f"2025-01-{1+i//6:02d}",
        "label": i % 3, "season": "2025", "change_features": rng.normal(size=132).tolist(),
        "exposure_features": rng.normal(size=64).tolist(),
        "arms": {"market": [.4, .3, .3]}} for i in range(180)]
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"]} for r in past[:3]]
    checks = []
    sparse_checks = 0
    for name, spec in SPECS.items():
        constant = [{**r, "change_features": [0.]*132, "exposure_features": [1.]*64} for r in past]
        pools = [past, constant]
        if spec["method"] == "separated":
            shifted = copy.deepcopy(past)
            for r in shifted[90:]:
                r.update(change_features=[1000.]*132, exposure_features=[1000.]*64)
            pools.append(shifted)
        for pool in pools:
            ps, meta, extra = fit_predict(pool, targets, spec)
            assert meta["learned"]
            result = independent_checks(pool, targets, spec, ps, meta, extra)
            if pool is not past and pool is not constant:
                assert result["sparse_estimation_leaves"] > 0
                sparse_checks += 1
            checks.append(result)
        for pool in ([], past[:48], [{**r, "label": 0} for r in past]):
            ps, meta, extra = fit_predict(pool, targets, spec)
            assert not meta["learned"]
            checks.append(independent_checks(pool, targets, spec, ps, meta, extra))
        print("SYNTHETIC144", name, flush=True)
    assert sparse_checks == 4
    paths = [Path(__file__).resolve(), ROOT/"scripts/research/research_market_chronotree_core.py",
        ROOT/"scripts/research/research_market_chronotree_pipeline.py",
        WORK/"change_direction_round144_preregistration_2026-11-01.md"]
    hashes = {**library_sources(), **{str(p): digest(p) for p in paths}}
    # The reused float32 implementation must already have passed its boundary controls.
    parent = load(WORK/"change_direction_round143_model_synthetic_2026-11-01.json")
    assert parent["status"] == "PASS_SYNTHETIC_ONLY" and parent["float32_boundary_checks"] == 3
    hashes.update(parent["source_hashes"])
    hashes_readback(hashes)
    save(SYNTHETIC, {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "checks": checks, "models": 8, "constant_controls": 8,
        "cold_start_controls": 24, "sparse_estimation_controls": 4,
        "float32_boundary_controls_inherited": 3, "source_hashes": hashes})
    print("MODEL144_SYNTHETIC_PASS", len(hashes), flush=True)


def sources():
    final = WORK/"change_direction_round143_final_audit_2026-11-01.json"
    r = load(final)
    assert r["status"] == "PASS_FINAL_READBACK" and not r["goal_achieved"]
    m = load(SYNTHETIC)
    assert m["status"] == "PASS_SYNTHETIC_ONLY" and m["no_real_model_fit"]
    hashes = {**r["source_hashes"], str(final): digest(final), **m["source_hashes"],
        str(SYNTHETIC): digest(SYNTHETIC)}
    for p in (WORK/"change_direction_round143_2026-11-01/predictions.json",
            ROOT/"scripts/research/research_market_chronotree_core.py",
            ROOT/"scripts/research/research_market_chronotree_models.py",
            ROOT/"scripts/research/research_market_chronotree_pipeline.py"):
        assert str(p) not in hashes or hashes[str(p)] == digest(p)
        hashes[str(p)] = digest(p)
    assert all(hashes[p] == value for p, value in library_sources().items())
    hashes_readback(hashes)
    return hashes


def execute(verify=False):
    hashes = sources()
    features = load(WORK/"change_direction_round139_2026-11-01/features.json")
    inherited = load(WORK/"change_direction_round143_2026-11-01/predictions.json")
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
                for k, value in independent_checks(past, targets, spec, ps, meta, extra).items():
                    maximum = k.startswith("max_") or k.startswith("core_max_")
                    checks[k] = max(checks.get(k, 0), value) if maximum else checks.get(k, 0)+value
        assert all(m["training_ids"] == fold["training_ids"] for m in fold["schemes"].values())
        if verify:
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        for j, original in enumerate(originals):
            row = copy.deepcopy(original)
            for name, ps in results.items():
                row["arms"][name] = ps[j]
                for baseline, suffix in (("market", "_market25"), ("round94_best", "_round94_25")):
                    row["arms"][name+suffix] = [.25*ps[j][k]+.75*original["arms"][baseline][k]
                        for k in range(3)]
            assert len(row["arms"]) == 222
            if verify:
                assert row == saved_rows[row["id"]]
            rows.append(row)
        print("MODEL144", day, league, len(rows), "verified" if verify else "trained", flush=True)
    assert len(folds) == 88 and len(rows) == len({r["id"] for r in rows}) == 258
    summary = summarize(rows, list(rows[0]["arms"]))
    hashes_readback(hashes)
    if verify:
        assert len(saved_folds) == 88 and summary == load(FOLDER/"summary.json")
        assert not RECEIPT.exists()
        save(RECEIPT, {"status": "PASS", "full_target_denominator": 258, "folds": 88,
            "refits": 704, "matching_design_training_partitions": 88,
            **checks, "source_hashes": hashes})
    else:
        for name, value in (("predictions", rows), ("summary", summary), ("folds", folds)):
            save(FOLDER/(name+".json"), value)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    synthetic() if args.synthetic else execute(args.verify)
