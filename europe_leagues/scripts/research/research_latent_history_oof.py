"""第135轮全1433场诚实潜变量OOF；冷启动保留并标资格。"""
import argparse
import copy
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest, FEATURE_FIELDS
from scripts.research_change_pressure_conversion_history import PressureConversionHistory
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_latent_conversion import SPECS, mass_fit, inputs
from scripts.research_change_shared_latent import auxiliary
from scripts.audit_change_secondary_market_sources import rebuild
from scripts.research.round132_independent_geometry import geometry, independent_inputs
from scripts.research.round133_independent_multiscale import scalar_kernel
from scripts.research.round130_independent_affine import radial_design, scalar_objective, bfgs, coefficients

NAMES = list(SPECS)
POLICY = {"round": 135, "priced_oof_denominator": 1433, "native_denominator": 3686,
    "full_target_denominator": 258, "candidate_names": NAMES,
    "minimum_prior_priced_rows": 60, "minimum_classes": [0, 1, 2],
    "same_beijing_day_exclusive": True, "league_independent": True,
    "cold_start": "market_probability_with_eligible_false",
    "reused_target_round": 132, "new_target_fits": 0,
    "reused_target_order": "frozen_parent_target_id_order",
    "untouched_holdout": False, "production_activation": False}


def sources(workspace):
    receipt_path = workspace/"change_direction_round132_final_audit_2026-11-01.json"
    receipt = load(receipt_path)
    assert receipt["status"] == "PASS_FINAL_READBACK"
    hashes = dict(receipt["source_hashes"])
    hashes[str(receipt_path)] = digest(receipt_path)
    for suffix in ("input_fields",):
        p = workspace/f"change_direction_round132_{suffix}_2026-11-01.json"
        hashes[str(p)] = digest(p)
    extra = [Path(__file__).resolve(), ROOT/"scripts/research/research_latent_gain_gate.py",
        ROOT/"scripts/research/research_latent_gain_pipeline.py",
        ROOT/"scripts/research/verify_latent_gain_synthetic.py",
        ROOT/"scripts/research/build_latent_gain_verified_report.py",
        workspace/"change_direction_round135_preregistration_2026-11-01.md",
        workspace/"change_direction_round135_recovery_2026-11-01.md",
        workspace/"change_direction_round135_failed_attempt01_2026-11-01/manifest.json",
        workspace/"change_direction_round135_input_2026-11-01.json",
        workspace/"change_direction_round135_synthetic_2026-11-01.json"]
    hashes.update({str(p): digest(p) for p in extra})
    preserved = load(workspace/"change_direction_round135_failed_attempt01_2026-11-01/manifest.json")
    for info in preserved["files"].values():
        assert digest(info["copy"]) == info["sha256"]
        hashes[info["copy"]] = info["sha256"]
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    return hashes


def assemble(workspace):
    parent = workspace/"change_direction_round132_2026-10-31"
    features = load(parent/"features.json")
    raw = {q["id"]: q for q in load(workspace/"change_direction_recovered_history_2026-10-31/raw.json")}
    priced, _ = prepare_inputs(workspace/"change_direction_recovered_history_2026-10-31",
        workspace/"change_direction_round39_2026-10-31", workspace/"change_direction_round22_2026-10-31")
    markets = {q["id"]: q for q in priced}
    secondary, receipt = rebuild(workspace)
    assert receipt == load(workspace/"change_direction_round131_market_fields_2026-11-01.json")
    assert len(features) == 3686 and len(raw) == 3908 and len(markets) == 1433
    fi = {}
    for q in features:
        r = raw[q["id"]]
        assert all(q[k] == r[k] for k in ("id", "date", "league", "home_id", "away_id", "label"))
        if q["id"] not in markets:
            continue
        assert all(q[k] == markets[q["id"]][k] for k in ("id", "date", "league", "label"))
        fi[q["id"]] = {**q, "training_auxiliary": auxiliary(r).tolist(),
            "market_probability": markets[q["id"]]["market_probability"],
            "secondary_market_context": secondary[q["id"]]}
    assert set(fi) == set(markets)
    parent_rows = {q["id"]: q for q in load(parent/"predictions.json")}
    folds = {(q["date"], q["league"]): q for q in load(parent/"folds.json")}
    assert len(parent_rows) == 258 and len(folds) == 88
    return fi, raw, markets, secondary, parent_rows, folds


def input_audit(workspace):
    fi, raw, markets, secondary, parents, parent_folds = assemble(workspace)
    np.testing.assert_allclose(inputs(list(fi.values())),
        independent_inputs(list(fi.values()), markets, secondary), atol=1e-14, rtol=0)
    counts, target_ready = [], 0
    for day, league in sorted({(q["date"], q["league"]) for q in fi.values()}):
        past = [q for q in fi.values() if q["date"] < day and q["league"] == league]
        targets = [q for q in fi.values() if q["date"] == day and q["league"] == league]
        ready = len(past) >= 60 and {q["label"] for q in past} == {0, 1, 2}
        parent_ids = {q["id"] for q in parents.values() if q["date"] == day and q["league"] == league}
        if parent_ids:
            assert {q["id"] for q in targets} == parent_ids
            assert [q["id"] for q in past] == parent_folds[day, league]["priced_training_ids"]
        target_ready += sum(q["id"] in parents and ready for q in targets)
        counts.append({"date": day, "league": league, "prior_priced": len(past),
            "targets": len(targets), "eligible": ready})
    assert target_ready == 258
    parent_path = workspace/"change_direction_round132_final_audit_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_FINAL_READBACK"
    for p, sha in parent["source_hashes"].items():
        assert digest(p) == sha, p
    hashes = {**parent["source_hashes"], str(parent_path): digest(parent_path),
        str(Path(__file__).resolve()): digest(Path(__file__).resolve())}
    path = workspace/"change_direction_round135_input_2026-11-01.json"
    assert not path.exists()
    save(path, {"status": "PASS_INPUT_ONLY", "no_real_model_fit": True,
        "priced_oof_denominator": 1433, "full_target_denominator": 258,
        "eligible_rows": sum(q["targets"] for q in counts if q["eligible"]),
        "cold_rows": sum(q["targets"] for q in counts if not q["eligible"]),
        "folds": counts, "source_hashes": hashes})
    print("INPUT_135_PASS", len(counts), sum(q["targets"] for q in counts if q["eligible"]), flush=True)


def verify_record(training, targets, name, record, probabilities, raw, markets, secondary, new):
    t, tt, wn, error = geometry(training, targets, raw, markets, secondary, record)
    labels = [raw[q["id"]]["label"] for q in training]
    logs = np.log([markets[q["id"]]["market_probability"] for q in training]).tolist()
    max_error = 0.
    for j, target in enumerate(targets):
        _, v, kernel = scalar_kernel(t, tt[j], wn, .10)
        saved_kernel = record["target_kernel_diagnostics"][j]
        for k, value in kernel.items():
            if isinstance(value, str):
                assert saved_kernel[k] == value
            else:
                np.testing.assert_allclose(saved_kernel[k], value, atol=1e-10, rtol=0)
        fit = record["target_affine_diagnostics"][j]
        np.testing.assert_allclose(v, fit["weights"], atol=1e-12, rtol=0)
        u = radial_design(t, tt[j])
        value, grad, hessian = scalar_objective(fit["beta"], u, logs, labels, v)
        assert abs(value-fit["objective"]) < 1e-12 and max(abs(grad)) <= 1.01e-10
        np.testing.assert_allclose(hessian, fit["hessian"], atol=1e-12, rtol=0)
        np.testing.assert_allclose(grad, fit["gradient"], atol=1e-12, rtol=0)
        beta = fit["beta"]
        if new:
            fitted = bfgs(u, logs, labels, v)
            assert fitted.success and np.max(abs(fitted.x-beta)) < 2e-8
            beta = fitted.x
        theta = coefficients(beta)[0]
        z = [math.log(m)+.6*math.tanh(a/.6)
             for m, a in zip(target["market_probability"], theta)]
        ex = [math.exp(a-max(z)) for a in z]
        p = [a/math.fsum(ex) for a in ex]
        pe = max(abs(a-b) for a, b in zip(p, probabilities[j]))
        assert pe < (1e-8 if new else 1e-12)
        max_error = max(max_error, pe)
    return error, max_error


def execute(workspace, verify=False):
    output = workspace/"change_direction_round135_latent_oof_2026-11-01"
    hashes = sources(workspace)
    fi, raw, markets, secondary, parent_rows, parent_folds = assemble(workspace)
    if verify:
        assert hashes == load(output/"source_hashes.json")
        assert POLICY == load(output/"policy.json")
        saved = {q["id"]: q for q in load(output/"oof.json")}
        saved_folds = load(output/"folds.json")
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
        save(output/"source_hashes.json", hashes)
    rows, folds = [], []
    newfits = reused = independent = pollution = future_pollution = 0
    max_geometry = max_probability = 0.
    for day, league in sorted({(q["date"], q["league"]) for q in fi.values()}):
        training = [q for q in fi.values() if q["date"] < day and q["league"] == league]
        targets = [q for q in fi.values() if q["date"] == day and q["league"] == league]
        if (day, league) in parent_folds:
            frozen_ids = parent_folds[day, league]["target_ids"]
            assert {q["id"] for q in targets} == set(frozen_ids)
            targets = [fi[k] for k in frozen_ids]
        ready = len(training) >= 60 and {q["label"] for q in training} == {0, 1, 2}
        ids = [q["id"] for q in targets]
        assert not {q["id"] for q in training} & set(ids)
        fold = {"date": day, "league": league, "training_ids": [q["id"] for q in training],
            "target_ids": ids, "eligible": ready, "projections": {}, "reused_target_ids": []}
        probabilities = {n: [q["market_probability"] for q in targets] for n in NAMES}
        if ready:
            old = [q for q in targets if q["id"] in parent_rows]
            new = [q for q in targets if q["id"] not in parent_rows]
            assert not old or set(ids) == {q["id"] for q in parent_rows.values()
                if q["date"] == day and q["league"] == league}, "mixed_parent_fold_requires_explicit_split"
            if verify:
                changed_raw = copy.deepcopy([q for q in raw.values() if q["league"] == league])
                for q in changed_raw:
                    if q["date"] >= day:
                        q.update(label=2, goals=[99, 88], xg=[77., 66.],
                            process_statistics=[[999.]*8]*2)
                changed_features = PressureConversionHistory(changed_raw).build(targets)
                for q, changed in zip(targets, changed_features):
                    assert all(q[k] == changed[k] for k in FEATURE_FIELDS)
                future_pollution += 1
            for name in NAMES:
                if old:
                    pf = parent_folds[day, league]
                    assert fold["training_ids"] == pf["priced_training_ids"] and ids == pf["target_ids"]
                    record = copy.deepcopy(pf["projections"][name])
                    ps = [parent_rows[q["id"]]["arms"][name] for q in targets]
                    reused += len(targets)
                    fold["reused_target_ids"] = ids
                else:
                    ps, record, _ = mass_fit(training, new, name)
                    newfits += len(new)
                probabilities[name] = ps
                fold["projections"][name] = record
                if verify:
                    ge, pe = verify_record(training, targets, name, record, ps, raw, markets, secondary, not old)
                    max_geometry, max_probability = max(max_geometry, ge), max(max_probability, pe)
                    independent += len(targets)
                    changed = copy.deepcopy(targets)
                    for q in changed:
                        q.update(label=-999, goals=[999, 888], xg=[777., 666.],
                            process_statistics=[[999.]*8]*2, training_auxiliary=[999.]*6)
                    assert mass_fit(training, changed, name)[0] == ps
                    pollution += 1
        else:
            assert not set(ids) & set(parent_rows)
        if verify:
            assert fold == saved_folds[len(folds)]
        folds.append(fold)
        for j, q in enumerate(targets):
            row = {**{k: q[k] for k in ("id", "date", "league", "season", "label", "goals")},
                "eligible": ready, "arms": {n: probabilities[n][j] for n in NAMES}}
            if q["id"] in parent_rows:
                assert all(row["arms"][n] == parent_rows[q["id"]]["arms"][n] for n in NAMES)
            if verify:
                assert row == saved[q["id"]]
            rows.append(row)
        print("OOF135", day, league, len(rows), newfits, reused, "verified" if verify else "generated", flush=True)
    assert len(rows) == len({q["id"] for q in rows}) == 1433 and reused == 774
    stats = {"priced_oof_denominator": 1433, "full_target_denominator": 258,
        "eligible_rows": sum(q["eligible"] for q in rows), "cold_rows": sum(not q["eligible"] for q in rows),
        "new_local_fits": newfits, "reused_verified_target_fits": reused, "complete_folds": len(folds)}
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    if verify:
        assert stats == load(output/"summary.json")
        path = workspace/"change_direction_round135_oof_verification_2026-11-01.json"
        assert not path.exists()
        save(path, {"status": "PASS", **stats, "independent_local_checks": independent,
            "independent_bfgs_fits": newfits, "target_result_pollution_folds": pollution,
            "whole_fold_future_history_pollution": future_pollution,
            "max_geometry_error": max_geometry, "max_probability_error": max_probability,
            "source_hashes": hashes, "production_activation": False})
    else:
        for n, obj in (("oof", rows), ("folds", folds), ("summary", stats)):
            save(output/(n+".json"), obj)
    print("OOF135_PASS", stats, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    p.add_argument("--input-only", action="store_true")
    a = p.parse_args()
    if a.input_only:
        input_audit(ROOT.parent)
    else:
        execute(ROOT.parent, a.verify)
