"""仅复核父轮774份已核验信息矩阵；不生成真实目标概率。"""
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_latent_uncertainty import covariance
from scripts.research.verify_uncertainty_synthetic import scalar_inverse


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def execute(workspace):
    output = workspace/"change_direction_round134_covariance_fields_2026-11-01.json"
    assert not output.exists() and output.parent.is_dir()
    final_path = workspace/"change_direction_round132_final_audit_2026-11-01.json"
    final = json.loads(final_path.read_text())
    assert final["status"] == "PASS_FINAL_READBACK" and final["full_target_denominator"] == 258
    synthetic_path = workspace/"change_direction_round134_synthetic_2026-11-01.json"
    synthetic = json.loads(synthetic_path.read_text())
    assert synthetic["status"] == "PASS_SYNTHETIC_ONLY" and synthetic["no_real_model_fit"]
    hashes = {**final["source_hashes"], **synthetic["source_hashes"]}
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    folds_path = workspace/"change_direction_round132_2026-10-31/folds.json"
    folds = json.loads(folds_path.read_text())
    assert len(folds) == 88
    seen, errors, gaps, neffs, deviations = {}, [], [], [], []
    for fold in folds:
        ids = fold["target_ids"]
        for name, projection in fold["projections"].items():
            assert projection["training_max_date"] < fold["date"]
            assert projection["training_ids"] == projection["supervision_ids"] == fold["priced_training_ids"]
            fits = projection["target_affine_diagnostics"]
            assert len(ids) == len(fits)
            for target, fit in zip(ids, fits):
                assert len(fit["weights"]) == len(fold["priced_training_ids"])
                assert fit["gradient_max"] <= 1.01e-10
                assert len(fit["beta"]) == 2*(projection["rank"]+1)
                mean, marginal, evidence = covariance(fit)
                neff = 1/math.fsum(float(w)**2 for w in fit["weights"])
                assert abs(neff-fit["smoothed_effective_samples"]) < 1e-10
                inverse = scalar_inverse(fit["hessian"])
                full = [[q/neff for q in row] for row in inverse]
                error = float(np.max(abs(np.asarray(full)-evidence["full_coefficient_covariance"])))
                assert error < 1e-12
                np.testing.assert_allclose(mean, fit["beta"][:2], atol=0, rtol=0)
                conditional = np.linalg.inv(np.asarray(fit["hessian"])[:2, :2])/neff
                gaps.append(float(np.max(abs(conditional-marginal))))
                errors.append(error)
                neffs.append(neff)
                deviations.append(evidence["max_intercept_standard_deviation"])
                seen.setdefault(name, []).append(target)
    assert len(seen) == 3 and all(len(v) == len(set(v)) == 258 for v in seen.values())
    assert len(errors) == 774
    for p in (Path(__file__).resolve(), final_path, synthetic_path, folds_path):
        hashes[str(p)] = digest(p)
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    result = {"status": "PASS_COVARIANCE_FIELDS_ONLY", "no_real_model_fit": True,
        "real_target_probabilities_generated": False, "full_parent_target_denominator": 258,
        "parent_folds_checked": 88, "full_information_matrices_checked": len(errors),
        "independent_full_inverse_max_error": max(errors),
        "local_neff_range": [min(neffs), max(neffs)],
        "intercept_standard_deviation_range": [min(deviations), max(deviations)],
        "marginal_conditional_gap_range": [min(gaps), max(gaps)],
        "source_hashes": hashes, "production_activation": False}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    assert json.loads(output.read_text()) == result
    print("UNCERTAINTY_COVARIANCE_FIELDS_PASS", len(errors), max(errors), flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
