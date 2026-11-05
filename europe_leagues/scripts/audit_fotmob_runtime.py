"""独立复算全量特征及隔离生产入口；不将技术接线当作LIVE验收。"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.candidate_execution import calculate_candidate
from domain.direction_runtime import (admission_status, calculate_runtime, history_rows, reference,
                                      resolve_route, selected_route)
from domain.direction_training import FEATURES, fit, probabilities, vector
from domain.fotmob_runtime import resolve_batch
from domain.prediction_evidence import BEIJING, parse_time
from scripts.capture_fotmob_history import dump
from scripts.research_direction_season_transfer import direction_features
from storage.fixtures import FixtureRepository
from storage.revisions import RevisionRepository


def run(training_dir, *, base_dir=ROOT):
    training = Path(training_dir)
    raw = json.loads((training / "raw_rows.json").read_text())
    rows = json.loads((training / "training_rows.json").read_text())
    summary = json.loads((training / "summary.json").read_text())
    repository = RevisionRepository(base_dir)
    reconstructed = []
    for league, data in summary["leagues"].items():
        for season, linked in data["source_batches"].items():
            _, _, facts = resolve_batch(repository, linked, league=league, season=season,
                                         as_of=datetime.now(BEIJING).isoformat())
            reconstructed.extend(history_rows(facts, league))
    reconstructed.sort(key=lambda row: (row["league"], row["season"], row["date"], row["kickoff"], row["id"]))
    if reconstructed != raw:
        raise ValueError("fotmob_audit_training_raw_source_conflict")
    indexed = {row["id"]: row for row in rows}
    checked, maximum = 0, 0.
    for row in raw:
        if row["date"] >= summary["cutoff_exclusive"]:
            continue
        expected = direction_features(row, raw, raw)
        actual = vector(row, raw)
        if (actual is None) != (expected is None):
            raise ValueError("fotmob_audit_feature_eligibility_conflict")
        if actual is None:
            if row["id"] in indexed:
                raise ValueError("fotmob_audit_cold_start_count_conflict")
            continue
        saved = indexed[row["id"]]
        for key in ("history_dependencies", "denominator_ids", "maximum_dependency_date"):
            if actual[key] != expected[key] or actual[key] != saved[key]:
                raise ValueError("fotmob_audit_feature_dependency_conflict")
        error = max(abs(a - b) for a, b in zip(actual["direction_features"], expected["direction_features"]))
        if error > 1e-12 or actual["direction_features"] != saved["direction_features"]:
            raise ValueError("fotmob_audit_feature_values_conflict")
        if actual["maximum_dependency_date"] >= row["date"]:
            raise ValueError("fotmob_audit_same_day_dependency")
        maximum = max(maximum, error)
        checked += 1
    if checked != len(rows):
        raise ValueError("fotmob_audit_training_denominator_conflict")
    folds = json.loads((training / "walkforward_folds.json").read_text())
    predictions = json.loads((training / "walkforward_predictions.json").read_text())
    fold_keys = {(fold["league"], fold["date"]) for fold in folds}
    if len(fold_keys) != len(folds) or len({r["id"] for r in predictions}) != len(predictions):
        raise ValueError("fotmob_audit_fold_or_target_duplicate")
    for fold in folds:
        expected_ids = [r["id"] for r in rows if r["league"] == fold["league"] and r["date"] < fold["date"]]
        if fold["training_ids"] != expected_ids or fold["maximum_training_date"] >= fold["date"]:
            raise ValueError("fotmob_audit_fold_temporal_conflict")
        training_ids = set(expected_ids)
        model = fit([r for r in rows if r["id"] in training_ids], league=fold["league"], cutoff=fold["date"])
        saved_predictions = [r for r in predictions if (r["league"], r["date"]) == (fold["league"], fold["date"])]
        expected_targets = [r for r in rows if r["league"] == fold["league"]
                            and r["season"] == "2026" and r["date"] == fold["date"]]
        if {r["id"] for r in saved_predictions} != {r["id"] for r in expected_targets}:
            raise ValueError("fotmob_audit_fold_target_denominator_conflict")
        for saved in saved_predictions:
            row = indexed[saved["id"]]
            p = probabilities(model, row["direction_features"])
            if saved["label"] != row["label"] or max(abs(a-b) for a, b in zip(p, saved["prob"])) > 1e-12:
                raise ValueError("fotmob_audit_fold_probability_recomputation_conflict")
    report = {"status": "PASS", "independent_feature_rows": checked, "maximum_feature_error": maximum,
              "audited_walkforward_folds": len(folds), "audited_targets": len(predictions),
              "production_activation": False, "scope": "isolated_execution_not_live_acceptance", "leagues": {}}
    original = RevisionRepository(base_dir)
    with tempfile.TemporaryDirectory(prefix="fotmob-runtime-audit-") as temporary:
        root = Path(temporary)
        isolated = RevisionRepository(root)
        isolated.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(original.path) as source, sqlite3.connect(isolated.path) as destination:
            source.backup(destination)
        for league in summary["leagues"]:
            linked = selected_route(root, league)
            clock = datetime.now(BEIJING).isoformat()
            route, model, documents = resolve_route(root, linked, league, as_of=clock)
            refitted = fit([r for r in rows if r["league"] == league], league=league,
                           cutoff=summary["cutoff_exclusive"])
            if model != refitted:
                raise ValueError("fotmob_audit_final_model_refit_conflict")
            if route.get("source_provider") != "fotmob":
                raise ValueError("fotmob_audit_runtime_provider_not_selected")
            source_ref = route["team_map_source"]
            _, schedule, facts = resolve_batch(isolated, source_ref, league=league,
                                               season=route["season"], as_of=clock)
            names = {v["team_id"]: k for k, v in route["team_ids"].items()}
            target = next(row for row in schedule if row["status"] == "scheduled"
                and parse_time(row["kickoff"]) > parse_time(clock)
                and parse_time(row["kickoff"]).astimezone(BEIJING).date().isoformat() >= model["label_cutoff_exclusive"]
                and all(row["teams"][side]["team_id"] in names for side in ("home", "away")))
            fixture = {"league": league, "season": "2026-27", "status": "scheduled",
                       "home_team": names[target["teams"]["home"]["team_id"]],
                       "away_team": names[target["teams"]["away"]["team_id"]], "kickoff": target["kickoff"],
                       "native_team_ids": {"fotmob": {
                           side: target["teams"][side]["team_id"] for side in ("home", "away")}}}
            revised = FixtureRepository(root).revise(fixture, provider="okooo", provider_id="audit:" + league,
                                                     evidence_id=None, now=clock, key="audit:" + league)
            identity = {"passed": True, "league": league, "fixture_id": revised["fixture_id"],
                        "fixture_record_id": revised["record_id"]}
            actual = calculate_runtime(root, linked, identity, source_ref, as_of=datetime.now(BEIJING).isoformat())
            history = sorted(history_rows(facts, league), key=lambda r: (r["date"], r["kickoff"], r["id"]))
            expected = direction_features(actual["target"], history, history)
            error = max(abs(a - b) for a, b in zip(actual["features"]["direction_features"], expected["direction_features"]))
            recomputed = calculate_candidate(documents, [1/3, 1/3, 1/3], {"passed": True, "features": {
                name: {"value": value} for name, value in zip(FEATURES, expected["direction_features"])}})["candidate"]
            if error > 1e-12 or max(abs(a - b) for a, b in zip(recomputed, actual["probabilities"])) > 1e-12:
                raise ValueError("fotmob_audit_runtime_probability_conflict")
            status = admission_status(root, league, as_of=datetime.now(BEIJING).isoformat())
            if status["production_qualified"] or status["passed"]:
                raise ValueError("fotmob_audit_source_switch_granted_live_qualification")
            report["leagues"][league] = {"future_fixture": target["native_event_id"], "mapped_teams": len(names),
                "training_rows": len(model["training_ids"]), "source_provider": "fotmob",
                "candidate_executed": True, "maximum_feature_error": error, "probabilities": recomputed,
                "production_qualified": False}
            print(json.dumps({"event": "fotmob_runtime_audit", "league": league,
                              "status": "PASS", "future_fixture": target["native_event_id"]}), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training-dir", type=Path, required=True)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.training_dir, base_dir=args.base_dir)
    dump(args.output, result)
    print(json.dumps(result, ensure_ascii=False))
