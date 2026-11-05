"""复读冻结数据、独立旧公式重算全部特征/五联赛参数，并核对候选执行器和账本。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.candidate_execution import calculate_candidate, validate_documents
from domain.direction_training import FEATURES, INPUT_SCHEMA
from domain.training_candidates import TrainingCandidateRegistry
from scripts.research_direction_away_diagnosis import ARMS, predict, train_model
from scripts.research_direction_season_transfer import direction_features
from scripts.research_draw_season_transfer import dump, sha
from domain.research_walkforward import describe
from domain.direction_market_cohort import binding_for, frozen_bindings


def verify(output, *, base_dir=ROOT):
    output = Path(output)
    load = lambda path: json.loads((output/path).read_text())
    policy = load("policy.json")
    raw, rows = load("raw_rows.json"), load("training_rows.json")
    index = {row["id"]: row for row in rows}
    if len(index) != len(rows):
        raise ValueError("training_duplicate_rows")
    source_hashes = load("source_hashes.json")
    for original, expected in source_hashes.items():
        if sha(original) != expected:
            raise ValueError("training_original_source_changed:"+original)
    # The separate feature implementation predates this formal trainer.
    maximum_features, count = 0., 0
    for row in raw:
        recalculated = direction_features(row, raw, raw)
        if recalculated is None:
            if row["id"] in index:
                raise ValueError("training_cold_start_coverage_changed")
            continue
        target = index.get(row["id"])
        if target is None:
            raise ValueError("training_eligible_row_missing")
        error = max(abs(a-b) for a, b in zip(
            recalculated["direction_features"], target["direction_features"]))
        if (error > 1e-12 or target["date"] >= policy["cutoff"]
                or recalculated["history_dependencies"] != target["history_dependencies"]
                or recalculated["denominator_ids"] != target["denominator_ids"]
                or recalculated["maximum_dependency_date"] != target["maximum_dependency_date"]):
            raise ValueError("training_independent_feature_mismatch:"+row["id"])
        count += 1
        maximum_features = max(maximum_features, error)
    if count != len(rows):
        raise ValueError("training_recalculated_denominator_mismatch")
    report = {"status": "PASS", "independent_feature_rows": count,
              "maximum_feature_error": maximum_features, "leagues": {}, "production_activation": False}
    registry = TrainingCandidateRegistry(base_dir)
    for league, expected in load("summary.json")["leagues"].items():
        subset = [r for r in rows if r["league"] == league]
        original = train_model(subset, ARMS["stronger_ridge"])
        artifact = load(league+"/trained.json")
        model = artifact["model"]
        maximum = max(abs(a-b) for k in ("means", "scales") for a, b in zip(original[k], model[k]))
        maximum = max(maximum, max(abs(a-b) for arow, brow in
                      zip(original["coefficients"], model["coefficients"]) for a, b in zip(arow, brow)))
        if maximum > 1e-12 or original["training_ids"] != model["training_ids"]:
            raise ValueError("training_independent_fit_mismatch:"+league)
        adapted = registry.candidate_documents(expected["registry_reference"],
            artifact_name="trained.json", input_schema=INPUT_SCHEMA)
        components = load(league+"/components.json")
        for name, reference in components.items():
            path = Path(reference["path"])
            if sha(path) != reference["sha256"] or json.loads(path.read_text()) != adapted["documents"][name]:
                raise ValueError("training_export_changed:"+league+":"+name)
        registered_rows = json.loads(registry.resolve(expected["registry_reference"])
                                     ["documents"]["inputs"]["training_rows.json"])
        if registered_rows != subset:
            raise ValueError("training_registered_queue_mismatch")
        maximum_prob = 0.
        for row in subset:
            feature_snapshot = {"passed": True, "features": {
                name: {"value": value} for name, value in zip(FEATURES, row["direction_features"])}}
            actual = calculate_candidate(adapted["documents"], [.4, .3, .3], feature_snapshot)["candidate"]
            error = max(abs(a-b) for a, b in zip(actual, predict(original, row)))
            if error > 1e-12 or not math.isclose(sum(actual), 1., abs_tol=1e-12):
                raise ValueError("training_executor_probability_mismatch:"+row["id"])
            maximum_prob = max(maximum_prob, error)
        for trace in model["trace"]:
            if not all(math.isfinite(trace[k]) for k in
                       ("weighted_nll_before_step", "penalized_objective_before_step")):
                raise ValueError("training_trace_nonfinite")
        report["leagues"][league] = {"rows": len(subset), "max_parameter_error": maximum,
                                    "max_executor_probability_error": maximum_prob}
    # Check every fold's actual label queue against exclusive date and league.
    packages = load("historical_packages.json")
    raw_index = {r["id"]: r for r in rows}
    for package in packages:
        model = package["models"]["stronger_ridge"]
        for identity in model["training_ids"]:
            row = raw_index[identity]
            if row["league"] != package["league"] or row["date"] >= package["date"]:
                raise ValueError("training_historical_leakage:"+identity)
    historical = load("historical_execution.json")
    bindings = frozen_bindings(base_dir)
    repaired_index = {r["id"]: r for r in load("market_cohort.json")} if (
        output/"market_cohort.json").exists() else {}
    if len(historical) != len(load("historical_predictions.json")):
        raise ValueError("training_historical_queue_length_changed")
    for executed, original in zip(historical, load("historical_predictions.json")):
        if executed["id"] != original["id"]:
            raise ValueError("training_historical_queue_changed")
        expected_binding = binding_for(original, bindings)
        if repaired_index:
            expected_binding = repaired_index[original["id"]]["market_binding"]
            if expected_binding.get("repaired_snapshot"):
                if sha(expected_binding["repaired_snapshot"]) != expected_binding["repaired_snapshot_sha256"]:
                    raise ValueError("training_repaired_snapshot_changed")
        # Old immutable exports retain their common-comparison scope.
        if "market_binding" in executed and (
                executed["market_binding"] != expected_binding
                or executed["market_passed"] != expected_binding["passed"]
                or executed["common_comparison_market_passed"] != original["market_passed"]):
            raise ValueError("training_own_market_cohort_mismatch:"+executed["id"])
    report["historical_fold_count"] = len(packages)
    report["historical_three_markets"] = describe([r for r in historical if r["market_passed"]])
    report["historical_feature_only"] = describe(historical)
    report["historical_metrics_scope"] = "earlier_day_folds_not_final_model_fit"
    report["time_leakage_violations"] = 0
    report["verified_artifact_hashes"] = {
        str(path.relative_to(output)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in output.rglob("*.json") if path.name != "independent_verification.json"}
    dump(output/"independent_verification.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
