"""独立复算父轮几何、局部权重及完整信息矩阵；不生成新概率。"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research_change_group_information import prepare_inputs
from scripts.research.round132_independent_geometry import geometry
from scripts.research.round133_independent_multiscale import scalar_kernel
from scripts.research.round130_independent_affine import radial_design, scalar_objective
from scripts.audit_change_secondary_market_sources import rebuild
from scripts.research_change_three_seasons import load, save


def execute(workspace):
    output = workspace/"change_direction_round134_refit_fields_2026-11-01.json"
    assert output.parent.is_dir() and not output.exists()
    final_path = workspace/"change_direction_round132_final_audit_2026-11-01.json"
    final = load(final_path)
    assert final["status"] == "PASS_FINAL_READBACK" and final["full_target_denominator"] == 258
    field_path = workspace/"change_direction_round134_covariance_fields_2026-11-01.json"
    fields = load(field_path)
    assert fields["status"] == "PASS_COVARIANCE_FIELDS_ONLY" and fields["full_information_matrices_checked"] == 774
    hashes = {**final["source_hashes"], **fields["source_hashes"]}
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    directory = workspace/"change_direction_round132_2026-10-31"
    raw = {q["id"]: q for q in load(workspace/"change_direction_recovered_history_2026-10-31/raw.json")}
    feature_rows = load(directory/"features.json")
    fi = {q["id"]: q for q in feature_rows}
    priced, _ = prepare_inputs(workspace/"change_direction_recovered_history_2026-10-31",
        workspace/"change_direction_round39_2026-10-31", workspace/"change_direction_round22_2026-10-31")
    markets = {q["id"]: q for q in priced}
    secondary, field_receipt = rebuild(workspace)
    assert field_receipt == load(workspace/"change_direction_round131_market_fields_2026-11-01.json")
    assert len(fi) == 3686 and len(markets) == len(secondary) == 1433
    seen, projections, fits, prior_checks = {}, 0, 0, 0
    errors = {k: 0. for k in ("projection", "weights", "objective", "gradient", "hessian")}
    folds = load(directory/"folds.json")
    assert len(folds) == 88
    for fold in folds:
        day, league = fold["date"], fold["league"]
        train, targets = fold["priced_training_ids"], fold["target_ids"]
        assert all(fi[k]["date"] < day and fi[k]["league"] == league for k in train)
        assert all(fi[k]["date"] == day and fi[k]["league"] == league for k in targets)
        assert fold["training_ids"] == [q["id"] for q in feature_rows
            if q["date"] < day and q["league"] == league]
        assert not set(train) & set(targets)
        prior_checks += len(train)
        logs = np.log([markets[k]["market_probability"] for k in train]).tolist()
        labels = [raw[k]["label"] for k in train]
        for name, record in fold["projections"].items():
            assert record["training_ids"] == record["supervision_ids"] == train
            assert record["training_max_date"] < day
            assert len(record["target_affine_diagnostics"]) == len(targets)
            t, tt, wn, error = geometry([fi[k] for k in train], [fi[k] for k in targets],
                                       raw, markets, secondary, record)
            errors["projection"] = max(errors["projection"], error)
            projections += 1
            for j, (target, saved) in enumerate(zip(targets, record["target_affine_diagnostics"])):
                _, v, kernel = scalar_kernel(t, tt[j], wn, .10)
                weight_error = float(np.max(abs(np.asarray(v)-saved["weights"])))
                assert weight_error < 1e-12
                u = radial_design(t, tt[j])
                value, gradient, hessian = scalar_objective(saved["beta"], u, logs, labels, v)
                objective_error = abs(value-saved["objective"])
                gradient_error = float(np.max(abs(gradient-saved["gradient"])))
                hessian_error = float(np.max(abs(hessian-saved["hessian"])))
                assert objective_error < 1e-12 and gradient_error < 1e-12 and hessian_error < 1e-12
                assert max(abs(gradient)) < 1.01e-10
                for key, e in (("weights", weight_error), ("objective", objective_error),
                               ("gradient", gradient_error), ("hessian", hessian_error)):
                    errors[key] = max(errors[key], e)
                seen.setdefault(name, []).append(target)
                fits += 1
        print("UNCERTAINTY_PARENT_REFIT_FIELDS", day, league, projections, fits, flush=True)
    assert projections == 264 and fits == 774 and len(seen) == 3
    assert all(len(ids) == len(set(ids)) == 258 for ids in seen.values())
    paths = [Path(__file__).resolve(), final_path, field_path, directory/"features.json", directory/"folds.json"]
    hashes.update({str(p): digest(p) for p in paths})
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    result = {"status": "PASS_PARENT_REFIT_FIELDS_ONLY", "no_new_model_fit": True,
        "real_target_probabilities_generated": False, "full_parent_target_denominator": 258,
        "parent_folds_checked": 88, "independent_projection_reconstructions": projections,
        "independent_local_information_reconstructions": fits,
        "strict_prior_day_same_league_checks": prior_checks, "max_errors": errors,
        "source_hashes": hashes, "production_activation": False}
    save(output, result)
    assert load(output) == result
    print("UNCERTAINTY_PARENT_REFIT_FIELDS_PASS", projections, fits, errors, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
