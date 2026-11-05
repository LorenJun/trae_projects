"""第145轮合成资格、历史验证轮数选择、全量重拟合与独立核验。"""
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
from scripts.research.research_market_earlystop_core import SPECS, POLICY, fit_predict, independent_checks

FOLDER = WORK/"change_direction_round145_2026-11-01"
SYNTHETIC = WORK/"change_direction_round145_model_synthetic_2026-11-01.json"
RECEIPT = WORK/"change_direction_round145_verification_2026-11-01.json"


def synthetic():
    assert not SYNTHETIC.exists()
    rng = np.random.default_rng(145)
    past = [{"id": str(i), "date": f"2025-01-{1+i//6:02d}",
        "label": i % 3, "season": "2025", "change_features": rng.normal(size=132).tolist(),
        "exposure_features": rng.normal(size=64).tolist(),
        "arms": {"market": [.4, .3, .3]}} for i in range(180)]
    targets = [{**copy.deepcopy(r), "id": "target"+r["id"]} for r in past[:3]]
    constant = [{**r, "change_features": [0.]*132, "exposure_features": [1.]*64} for r in past]
    zero = copy.deepcopy(constant)
    for i, r in enumerate(zero):
        r["arms"] = {"market": [.99, .005, .005]}
        if i >= 132:
            r["label"] = 0
    checks, zero_checks = [], 0
    for name, spec in SPECS.items():
        for pool in (past, constant, zero):
            ps, meta, extra = fit_predict(pool, targets, spec)
            assert meta["learned"]
            check = independent_checks(pool, targets, spec, ps, meta, extra)
            if pool is zero:
                assert meta["selected_steps"] == 0
                np.testing.assert_allclose(ps, [r["arms"]["market"] for r in targets],
                    atol=5e-16, rtol=0)
                zero_checks += 1
            checks.append(check)
        for pool in ([], past[:48], [{**r, "label": 0} for r in past]):
            ps, meta, extra = fit_predict(pool, targets, spec)
            assert not meta["learned"]
            checks.append(independent_checks(pool, targets, spec, ps, meta, extra))
        print("SYNTHETIC145", name, flush=True)
    assert zero_checks == 4
    paths = [Path(__file__).resolve(), ROOT/"scripts/research/research_market_earlystop_core.py",
        ROOT/"scripts/research/research_market_earlystop_pipeline.py",
        WORK/"change_direction_round145_preregistration_2026-11-01.md"]
    parent = load(WORK/"change_direction_round143_model_synthetic_2026-11-01.json")
    assert parent["status"] == "PASS_SYNTHETIC_ONLY" and parent["float32_boundary_checks"] == 3
    hashes = {**parent["source_hashes"], **library_sources(),
        **{str(p): digest(p) for p in paths}}
    hashes_readback(hashes)
    save(SYNTHETIC, {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "checks": checks, "models": 4, "constant_controls": 4,
        "cold_start_controls": 12, "zero_selected_steps_controls": 4,
        "validation_structure_pollution_controls": 12,
        "float32_boundary_controls_inherited": 3, "source_hashes": hashes})
    print("MODEL145_SYNTHETIC_PASS", len(hashes), flush=True)


def sources():
    final = WORK/"change_direction_round144_final_audit_2026-11-01.json"
    r, m = load(final), load(SYNTHETIC)
    assert r["status"] == "PASS_FINAL_READBACK" and not r["goal_achieved"]
    assert m["status"] == "PASS_SYNTHETIC_ONLY" and m["no_real_model_fit"]
    hashes = {**r["source_hashes"], str(final): digest(final), **m["source_hashes"],
        str(SYNTHETIC): digest(SYNTHETIC)}
    readback = WORK/"change_direction_round144_report_readback_2026-11-01.json"
    receipt = load(readback)
    assert receipt["status"] == "PASS_REPORT_AND_FINAL_SOURCE_READBACK"
    assert receipt["historical_best_hits"] == r["historical_best_hits"]
    for path, value in receipt["source_hashes"].items():
        assert path not in hashes or hashes[path] == value
        hashes[path] = value
    hashes[str(readback)] = digest(readback)
    path = WORK/"change_direction_round144_2026-11-01/predictions.json"
    assert str(path) not in hashes or hashes[str(path)] == digest(path)
    hashes[str(path)] = digest(path)
    assert all(hashes[p] == value for p, value in library_sources().items())
    hashes_readback(hashes)
    return hashes


def execute(verify=False):
    hashes = sources()
    features = load(WORK/"change_direction_round139_2026-11-01/features.json")
    inherited = load(WORK/"change_direction_round144_2026-11-01/predictions.json")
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
                    checks[k] = max(checks.get(k, 0), value) if "max_" in k else checks.get(k, 0)+value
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
            assert len(row["arms"]) == 234
            if verify:
                assert row == saved_rows[row["id"]]
            rows.append(row)
        print("MODEL145", day, league, len(rows), "verified" if verify else "trained", flush=True)
    assert len(folds) == 88 and len(rows) == len({r["id"] for r in rows}) == 258
    summary = summarize(rows, list(rows[0]["arms"]))
    hashes_readback(hashes)
    if verify:
        assert len(saved_folds) == 88 and summary == load(FOLDER/"summary.json")
        assert not RECEIPT.exists()
        save(RECEIPT, {"status": "PASS", "full_target_denominator": 258, "folds": 88,
            "refits": 352, **checks, "source_hashes": hashes})
    else:
        for name, value in (("predictions", rows), ("summary", summary), ("folds", folds)):
            save(FOLDER/(name+".json"), value)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    synthetic() if args.synthetic else execute(args.verify)
