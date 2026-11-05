"""从已核验比赛原文重算1390特征样本，训练并登记五联赛固定方向候选包。"""
import argparse
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.candidate_execution import EXECUTOR, calculate_candidate, validate_documents
from domain.direction_training import FEATURES, INPUT_SCHEMA, PRODUCER, SETTINGS, fit, documents, vector
from domain.training_candidates import TrainingCandidateRegistry
from domain.direction_market_cohort import binding_for, frozen_bindings
from scripts.research_direction_away_diagnosis import load_raw
from scripts.research_draw_season_transfer import dump, load_old, sha
from scripts.research_native_walkforward import LEAGUES, queue
from storage.revisions import RevisionRepository


def run(source, output, cutoff, *, base_dir=ROOT, market_cohort=None):
    source, output = Path(source).resolve(), Path(output).resolve()
    date.fromisoformat(cutoff)
    if cutoff != "2026-10-31":
        raise ValueError("direction_frozen_cohort_cutoff_mismatch")
    if output.exists():
        raise ValueError("training_output_already_exists")
    ready_old, ready_current, _, source_hashes = load_raw(source)
    frozen_rows = ready_old+ready_current
    index = {row["id"]: row for row in frozen_rows}
    if len(index) != len(frozen_rows):
        raise ValueError("duplicate_training_id")
    # Parse original season records again; denominator windows include cold-start games.
    raw, paths = [], {}
    for code, league in LEAGUES.items():
        old, _, info = load_old(league)
        native_path = next(Path(p) for p in source_hashes if Path(p).stem == code
                           and Path(p).suffix == ".raw")
        current, _, _ = queue(json.loads(native_path.read_text()), league=league, cutoff=cutoff)
        raw.extend(old)
        raw.extend({**row, "season": "2026"} for row in current)
        paths[league] = [Path(p) for p in info["source_paths"]]+[native_path]
    prepared, max_feature_error = [], 0.
    for row in raw:
        calculated = vector(row, raw)
        if calculated is None:
            if row["id"] in index:
                raise ValueError("training_feature_coverage_mismatch")
            continue
        previous = index.get(row["id"])
        if previous is None:
            raise ValueError("unexpected_training_row")
        difference = max(abs(a-b) for a, b in zip(
            calculated["direction_features"], previous["direction_features"]))
        max_feature_error = max(max_feature_error, difference)
        if (difference > 1e-12 or calculated["history_dependencies"] != previous["history_dependencies"]
                or calculated["denominator_ids"] != previous["denominator_ids"]
                or calculated["maximum_dependency_date"] != previous["maximum_dependency_date"]):
            raise ValueError("training_feature_recomputation_mismatch:"+row["id"])
        prepared.append({**row, **calculated})
    if {r["id"] for r in prepared} != set(index):
        raise ValueError("training_queue_mismatch")
    output.mkdir(parents=True)
    dump(output/"raw_rows.json", raw)
    dump(output/"training_rows.json", prepared)
    dump(output/"policy.json", {"producer": PRODUCER, "input_schema": INPUT_SCHEMA,
        "features": FEATURES, "settings": SETTINGS, "cutoff": cutoff,
        "target_label_consumed_by_features": False, "stage_interactions": False,
        "cross_league_training": False, "old_team_ids": "isolated_local_season_name_keys",
        "historical_evidence": "POSTHOC_EXPLORATION", "production_activation": False})
    # Archive training inputs before registry writes. Never backdate their availability.
    frozen_sources = output/"sources"
    frozen_sources.mkdir()
    source_objects = {}
    for league, originals in paths.items():
        source_objects[league] = {}
        for i, path in enumerate(originals):
            raw_bytes = path.read_bytes()
            if hashlib.sha256(raw_bytes).hexdigest() != source_hashes[str(path)]:
                raise ValueError("training_source_changed:"+str(path))
            name = league+"_"+str(i)+path.suffix
            destination = frozen_sources/name
            destination.write_bytes(raw_bytes)
            source_objects[league][name] = raw_bytes
    report = {"status": "TRAINED_CANDIDATE", "total_rows": len(prepared),
              "season_counts": dict(Counter(r["season"] for r in prepared)),
              "maximum_feature_error": max_feature_error,
              "production_activation": False, "leagues": {}}
    trained = {}
    for league in LEAGUES.values():
        rows = [r for r in prepared if r["league"] == league]
        model = fit(rows, league=league, cutoff=cutoff)
        exported = documents(model, input_schema=INPUT_SCHEMA)
        validate_documents(exported, input_schema=INPUT_SCHEMA)
        destination = output/league
        destination.mkdir()
        artifact = {"status": "TRAINED_CANDIDATE", "league": league,
                    "evidence_mode": "POSTHOC_EXPLORATION",
                    "production_activation_authorized": False, "native_feature_qualified": False,
                    "model": model, "season_counts": dict(Counter(r["season"] for r in rows))}
        dump(destination/"trained.json", artifact)
        trained[league] = (rows, artifact)
        components = {}
        for name, body in exported.items():
            path = destination/(name+".json")
            dump(path, body)
            components[name] = {"path": str(path), "sha256": sha(path),
                                "version": PRODUCER, "algorithm": EXECUTOR}
        dump(destination/"components.json", components)
        print(json.dumps({"event": "league_trained", "league": league, "rows": len(rows),
                          "season_counts": artifact["season_counts"],
                          "effective_rows": model["effective_rows"],
                          "trace": model["trace"]}, ensure_ascii=False), flush=True)
    # Each historical fold uses its old parameters, not the freshly trained final model.
    historical = json.loads((source/"predictions.json").read_text())
    bindings = frozen_bindings(base_dir)
    repaired_index = {}
    if market_cohort:
        from scripts.verify_direction_market_cohort import verify
        verify(market_cohort, base_dir=base_dir)
        repaired = json.loads((Path(market_cohort)/"predictions.json").read_text())
        repaired_index = {r["id"]: r for r in repaired}
        if set(repaired_index) != {r["id"] for r in historical}:
            raise ValueError("training_repaired_cohort_queue_mismatch")
        dump(output/"market_cohort.json", repaired)
    packages = json.loads((source/"packages.json").read_text())
    package_index = {(p["league"], p["date"]): p["models"]["stronger_ridge"] for p in packages}
    fold_rows, maximum = [], 0.
    for row in historical:
        old_model = package_index[(row["league"], row["date"])]
        fold_model = {**old_model, "algorithm": "multinomial_softmax_l2_v1"}
        exported = documents(fold_model, input_schema=INPUT_SCHEMA)
        validate_documents(exported, input_schema=INPUT_SCHEMA)
        result = calculate_candidate(exported, [.4, .3, .3], {
            "passed": True, "features": {name: {"value": value} for name, value in
                                       zip(FEATURES, row["direction_features"])}})["candidate"]
        error = max(abs(a-b) for a, b in zip(result, row["probabilities"]["stronger_ridge"]))
        if error > 1e-12 or old_model["maximum_training_date"] >= row["date"]:
            raise ValueError("training_historical_executor_mismatch:"+row["id"])
        maximum = max(maximum, error)
        binding = binding_for(row, bindings)
        if repaired_index:
            repaired_row = repaired_index[row["id"]]
            if any(repaired_row[key] != row[key] for key in (
                    "league", "date", "kickoff", "home_id", "away_id", "goals", "probabilities")):
                raise ValueError("training_repaired_cohort_identity_changed")
            binding = repaired_row["market_binding"]
        fold_rows.append({"id": row["id"], "league": row["league"], "date": row["date"],
                          "label": row["label"], "prob": result, "market_passed": binding["passed"],
                          "market_binding": binding,
                          "common_comparison_market_passed": row["market_passed"]})
    dump(output/"historical_execution.json", fold_rows)
    dump(output/"historical_packages.json", packages)
    dump(output/"historical_predictions.json", historical)
    dump(output/"source_hashes.json", source_hashes)
    report["historical_executor"] = {"rows": len(fold_rows),
        "three_market_rows": sum(r["market_passed"] for r in fold_rows),
        "common_comparison_rows": sum(r["common_comparison_market_passed"] for r in fold_rows),
        "maximum_probability_error": maximum,
        "interpretation": "prior_day_fold_execution_not_final_model_training_accuracy"}
    # Resolve every bundle immediately after registration, including fixed executor adapter.
    registry = TrainingCandidateRegistry(base_dir)
    for league, (rows, artifact) in trained.items():
        inputs = {**source_objects[league],
                  "producer.py": (ROOT/"domain/direction_training.py").read_bytes(),
                  "entry.py": Path(__file__).read_bytes(),
                  "training_rows.json": json.dumps(rows, ensure_ascii=False, allow_nan=False).encode()}
        reference = registry.register_research(league=league, producer=PRODUCER,
            artifacts={"trained.json": (output/league/"trained.json").read_bytes()},
            inputs=inputs, metadata={"training_status": "TRAINED_CANDIDATE",
                "cutoff_exclusive": cutoff, "rows": len(rows), "settings": SETTINGS,
                "native_identity_scope": "2026_only_old_season_local_keys_isolated",
                "historical_fold_evidence_sha256": sha(output/"historical_execution.json")})
        adapted = registry.candidate_documents(reference, artifact_name="trained.json",
                                               input_schema=INPUT_SCHEMA)
        if adapted["documents"] != documents(artifact["model"], input_schema=INPUT_SCHEMA):
            raise ValueError("registered_training_adapter_mismatch")
        dump(output/league/"registration.json",
             {key: value for key, value in adapted.items() if key != "documents"})
        report["leagues"][league] = {"rows": len(rows), "season_counts": artifact["season_counts"],
            "effective_rows": artifact["model"]["effective_rows"],
            "maximum_training_date": artifact["model"]["maximum_training_date"],
            "registry_reference": adapted["source_reference"], "adapter_verified": True}
    report["activation_count"] = len(RevisionRepository(base_dir).list_records("model_activation"))
    report["qualification_remaining"] = [
        "12_feature_native_evidence_registration_and_independent_online_recomputation",
        "future_live_frozen_acceptance", "joint_score_distribution_and_production_risk_contract"]
    dump(output/"summary.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--as-of-date", required=True)
    parser.add_argument("--market-cohort", help="可选：独立验证通过的修复三盘队列目录")
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.output, args.as_of_date, market_cohort=args.market_cohort),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
