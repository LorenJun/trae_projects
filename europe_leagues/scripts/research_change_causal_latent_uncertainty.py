"""第134轮：只在父轮完整验收后复用其冻结拟合并积分目标概率。"""
import argparse
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_latent_uncertainty import POLICY as NUMERICAL, predict, bounded_probabilities
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research_change_group_information import prepare_inputs
from scripts.research_change_direction import summarize
from scripts.research.verify_uncertainty_synthetic import scalar_inverse, legendre_expectation

PARENTS = {
    "latent_uncertainty_priced_outcome_offset": "latent_conversion_priced_outcome_offset",
    "latent_uncertainty_residual_outcome_offset": "latent_conversion_residual_outcome_offset",
    "latent_uncertainty_residual_joint_offset": "latent_conversion_residual_joint_offset",
}
POLICY = {**NUMERICAL, "specs": list(PARENTS), "point_estimate_parents": PARENTS,
    "full_target_denominator": 258, "prior_model_fits_reused": 774,
    "new_model_refits": 0, "league_independent": True, "same_beijing_day_exclusive": True,
    "kernel_mass": .10, "feature_dimension": 71, "ranks": [2, 2, 4],
    "fixed_blends": [.25], "controls": "round133_all_102", "report_rows": 111,
    "untouched_holdout": False, "target_result_consumed_by_probability_function": False}


def sources(workspace):
    hashes = {}
    for n in (132, 133):
        path = workspace/f"change_direction_round{n}_final_audit_2026-11-01.json"
        receipt = load(path)
        assert receipt["status"] == "PASS_FINAL_READBACK" and receipt["full_target_denominator"] == 258
        hashes.update(receipt["source_hashes"])
        hashes[str(path)] = digest(path)
    refit_path = workspace/"change_direction_round134_refit_fields_2026-11-01.json"
    refit = load(refit_path)
    assert refit["status"] == "PASS_PARENT_REFIT_FIELDS_ONLY"
    assert refit["no_new_model_fit"] is True and refit["real_target_probabilities_generated"] is False
    assert refit["independent_projection_reconstructions"] == 264
    assert refit["independent_local_information_reconstructions"] == 774
    assert refit["full_parent_target_denominator"] == 258
    hashes.update(refit["source_hashes"])
    hashes[str(refit_path)] = digest(refit_path)
    for suffix, status in (("synthetic", "PASS_SYNTHETIC_ONLY"),
                           ("covariance_fields", "PASS_COVARIANCE_FIELDS_ONLY")):
        path = workspace/f"change_direction_round134_{suffix}_2026-11-01.json"
        receipt = load(path)
        assert receipt["status"] == status and receipt["no_real_model_fit"] is True
        hashes.update(receipt["source_hashes"])
        hashes[str(path)] = digest(path)
    extra = [Path(__file__).resolve(),
             ROOT/"scripts/research_change_latent_uncertainty_pipeline.py",
             ROOT/"scripts/research/build_uncertainty_verified_report.py",
             ROOT/"scripts/research/continue_uncertainty_validation.py",
             workspace/"change_direction_round134_preregistration_2026-11-01.md",
             workspace/"change_direction_round134_implementation_2026-11-01.md"]
    hashes.update({str(p): digest(p) for p in extra})
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    return hashes


def execute(workspace, output, verify=False):
    hashes = sources(workspace)
    parent = workspace/"change_direction_round132_2026-10-31"
    control = workspace/"change_direction_round133_2026-10-31"
    original = load(control/"predictions.json")
    points = {q["id"]: q for q in load(parent/"predictions.json")}
    features = load(parent/"features.json")
    assert features == load(control/"features.json") and len(features) == 3686
    fi = {q["id"]: q for q in features}
    priced, _ = prepare_inputs(workspace/"change_direction_recovered_history_2026-10-31",
        workspace/"change_direction_round39_2026-10-31", workspace/"change_direction_round22_2026-10-31")
    markets = {q["id"]: q for q in priced}
    assert len(markets) == 1433
    assert len(original) == len(points) == len({q["id"] for q in original}) == 258
    assert len(original[0]["arms"]) == 102
    if verify:
        assert hashes == load(output/"source_hashes.json") and POLICY == load(output/"policy.json")
        stored = load(output/"posterior_records.json")
        actual_rows = load(output/"predictions.json")
        from scripts.research.round132_independent_geometry import geometry
        from scripts.research.round130_independent_affine import radial_design, scalar_objective
        from scripts.research.round133_independent_multiscale import scalar_kernel
        from scripts.audit_change_secondary_market_sources import rebuild
        raw = {q["id"]: q for q in load(workspace/"change_direction_recovered_history_2026-10-31/raw.json")}
        secondary, field_receipt = rebuild(workspace)
        assert field_receipt == load(workspace/"change_direction_round131_market_fields_2026-11-01.json")
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"source_hashes.json", hashes)
        save(output/"policy.json", POLICY)
    rows = copy.deepcopy(original)
    ri = {q["id"]: q for q in rows}
    folds, records, seen = [], [], {n: [] for n in PARENTS}
    errors, inverse_errors, margins = [], [], []
    inherited_identity_checks = pollution_checks = 0
    geometry_checks = hessian_checks = 0
    max_geometry_error = max_hessian_error = 0.
    for fold in load(parent/"folds.json"):
        day, league = fold["date"], fold["league"]
        train, targets = fold["priced_training_ids"], fold["target_ids"]
        assert train and targets and len(train) == len(set(train))
        assert not set(train) & set(targets)
        assert all(fi[k]["date"] < day and fi[k]["league"] == league for k in train)
        assert all(fi[k]["date"] == day and fi[k]["league"] == league for k in targets)
        assert fold["training_ids"] == [q["id"] for q in features
            if q["date"] < day and q["league"] == league]
        inherited_identity_checks += len(train)
        folds.append({k: copy.deepcopy(fold[k]) for k in
                      ("date", "league", "training_ids", "priced_training_ids", "target_ids")})
        for name, previous in PARENTS.items():
            projection = fold["projections"][previous]
            assert projection["training_ids"] == projection["supervision_ids"] == train
            assert projection["training_max_date"] < day
            assert not projection["auxiliary_training_ids"] or projection["auxiliary_training_ids"] == train
            assert projection["auxiliary_training_max_date"] is None or projection["auxiliary_training_max_date"] < day
            assert len(projection["target_affine_diagnostics"]) == len(targets)
            if verify:
                t, tt, wn, geometry_error = geometry([fi[k] for k in train],
                    [fi[k] for k in targets], raw, markets, secondary, projection)
                geometry_checks += 1
                max_geometry_error = max(max_geometry_error, geometry_error)
                labels = [raw[k]["label"] for k in train]
                logs = np.log([markets[k]["market_probability"] for k in train]).tolist()
            for j, (target, fit) in enumerate(zip(targets, projection["target_affine_diagnostics"])):
                assert len(fit["weights"]) == len(train) and fit["gradient_max"] <= 1.01e-10
                m = markets[target]["market_probability"]
                np.testing.assert_allclose(bounded_probabilities(fit["beta"][:2], m),
                    points[target]["arms"][previous], atol=1e-15, rtol=0)
                p, record = predict(fit, m)
                record.update(id=target, name=name, date=day, league=league,
                              reused_parent_projection=previous, probability=p)
                if verify:
                    _, scalar_weights, _ = scalar_kernel(t, tt[j], wn, .10)
                    np.testing.assert_allclose(scalar_weights, fit["weights"], atol=1e-12, rtol=0)
                    u = radial_design(t, tt[j])
                    value, gradient, hessian = scalar_objective(fit["beta"], u, logs, labels, fit["weights"])
                    assert abs(value-fit["objective"]) < 1e-12 and max(abs(gradient)) < 1.01e-10
                    hessian_error = float(np.max(abs(hessian-fit["hessian"])))
                    assert hessian_error < 1e-12
                    max_hessian_error = max(max_hessian_error, hessian_error)
                    hessian_checks += 1
                    inverse = scalar_inverse(fit["hessian"])
                    scalar_neff = 1/sum(float(v)**2 for v in fit["weights"])
                    full = np.asarray(inverse)/scalar_neff
                    error = float(np.max(abs(full-record["full_coefficient_covariance"])))
                    assert error < 1e-12
                    independent, tail = legendre_expectation(fit["beta"][:2], full[:2, :2], m)
                    pe = max(max(abs(a-b) for a, b in zip(independent, p)),
                             record["order128_vs256_probability_error"])
                    assert pe < 1e-10
                    errors.append(pe)
                    inverse_errors.append(error)
                    changed = {**fit, "label": -999, "goals": [999, 999],
                               "training_auxiliary": [999]*6, "future_results": [999]}
                    assert predict(changed, m) == (p, {k: v for k, v in record.items()
                        if k not in ("id", "name", "date", "league", "reused_parent_projection", "probability")})
                    pollution_checks += 1
                records.append(record)
                seen[name].append(target)
                ri[target]["arms"][name] = p
                for suffix, base in (("_market25", m), ("_round94_25", ri[target]["arms"]["round94_best"])):
                    ri[target]["arms"][name+suffix] = [.25*a+.75*b for a, b in zip(p, base)]
                for suffix in ("", "_market25", "_round94_25"):
                    ordered = sorted(ri[target]["arms"][name+suffix])
                    margins.append(ordered[-1]-ordered[-2])
        print("ROUND134_INTEGRATION", day, league, len(records),
              "independently_verified" if verify else "computed_from_reused_fit", flush=True)
    assert len(records) == 774 and len(folds) == 88
    assert all(len(ids) == len(set(ids)) == 258 and set(ids) == set(ri) for ids in seen.values())
    assert all(len(row["arms"]) == 111 for row in rows)
    names = list(rows[0]["arms"])
    summary = summarize(rows, names)
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    if verify:
        assert records == stored and rows == actual_rows and folds == load(output/"folds.json")
        assert summary == load(output/"summary.json")
        bound = 2*max(errors)
        assert geometry_checks == 264 and hessian_checks == 774
        assert min(margins) > bound, "blocked_independent_top1_margin"
        receipt = workspace/"change_direction_round134_verification_2026-10-31.json"
        assert not receipt.exists()
        save(receipt, {"status": "PASS", "full_target_denominator": 258,
            "full_raw_three_market_targets": 258, "reused_verified_parent_fits": 774,
            "new_model_refits": 0, "independent_full_information_inverses": 774,
            "independent_parent_projection_reconstructions": geometry_checks,
            "independent_parent_hessian_reconstructions": hessian_checks,
            "independent_parent_projection_error": max_geometry_error,
            "independent_parent_hessian_error": max_hessian_error,
            "independent_legendre_integrals": 774, "target_extra_field_pollution_checks": pollution_checks,
            "inherited_strict_prior_day_identity_checks": inherited_identity_checks,
            "independent_covariance_error": max(inverse_errors),
            "independent_probability_error": max(errors),
            "minimum_new_arm_top1_margin": min(margins), "independent_top1_error_bound": bound,
            "source_hashes": hashes, "production_activation": False})
        print("UNCERTAINTY_FULL_VERIFICATION_PASS", max(errors), flush=True)
    else:
        for name, obj in (("features", features), ("folds", folds), ("predictions", rows),
                          ("posterior_records", records), ("summary", summary)):
            save(output/(name+".json"), obj)
        print("UNCERTAINTY_FIXED_NEW_HITS", {n: summary["overall"][n]["hits"]
              for name in PARENTS for n in (name, name+"_market25", name+"_round94_25")}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    execute(ROOT.parent, args.output, args.verify)
