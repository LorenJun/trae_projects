"""Rebuild the selected direction algorithm using strictly earlier-day folds."""
import hashlib
import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path("/Users/bytedance/trae_projects/europe_leagues")
SOURCE = ROOT.parent / "direction_market_repair_2026-10-31/training"
OUT = ROOT.parent / "accuracy_recalculation_2026-11-01/direction_walkforward"
sys.path.insert(0, str(ROOT))

from domain.direction_training import FEATURES, SETTINGS, documents, fit, probabilities, vector
from domain.candidate_execution import calculate_candidate
from scripts.research_direction_away_diagnosis import ARMS, load_raw, train_model
from domain.research_walkforward import describe


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def write(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def run():
    OUT.mkdir()
    hashes = read(SOURCE / "source_hashes.json")
    for path, expected in hashes.items():
        assert sha(path) == expected, path
    for name in ("raw_rows.json", "training_rows.json", "market_cohort.json"):
        hashes[str(SOURCE / name)] = sha(SOURCE / name)
    for path in (Path(__file__), ROOT / "domain/direction_training.py",
                 ROOT / "domain/candidate_execution.py",
                 ROOT / "scripts/research_direction_away_diagnosis.py"):
        hashes[str(path)] = sha(path)

    old, current, _, _ = load_raw(ROOT.parent / "direction_season_transfer_2026-10-31")
    independently_rebuilt = {r["id"]: r for r in old + current}
    raw = read(SOURCE / "raw_rows.json")
    frozen = {r["id"]: r for r in read(SOURCE / "training_rows.json")}
    ready, cold, max_feature_error = [], [], 0.0
    for row in raw:
        value = vector(row, raw)
        if value is None:
            assert row["id"] not in frozen
            if row["season"] == "2026":
                cold.append({"id": row["id"], "league": row["league"],
                             "date": row["date"], "reason": "history_cold_start"})
            continue
        rebuilt = {**row, **value}
        original = frozen[row["id"]]
        independent = independently_rebuilt[row["id"]]
        for reference in (original, independent):
            error = max(abs(a-b) for a, b in zip(
                rebuilt["direction_features"], reference["direction_features"]))
            assert error < 1e-12, row["id"]
            max_feature_error = max(max_feature_error, error)
            for key in ("history_dependencies", "denominator_ids", "maximum_dependency_date"):
                assert rebuilt[key] == reference[key], (row["id"], key)
        assert value["maximum_dependency_date"] < row["date"]
        ready.append(rebuilt)
    assert len(ready) == len(frozen) == 1390
    market = {r["id"]: r for r in read(SOURCE / "market_cohort.json")}
    queries = [r for r in ready if r["season"] == "2026"]
    predictions, packages = [], []
    max_parameter_error = max_executor_error = 0.0
    for day in sorted({r["date"] for r in queries}):
        for league in sorted({r["league"] for r in queries}):
            targets = [r for r in queries if r["league"] == league and r["date"] == day]
            if not targets:
                continue
            train = [r for r in ready if r["league"] == league and r["date"] < day]
            model = fit(train, league=league, cutoff=day)
            independently_fitted = train_model(train, ARMS["stronger_ridge"])
            assert model["training_ids"] == independently_fitted["training_ids"]
            parameter_error = max(
                abs(a-b)
                for key in ("means", "scales", "coefficients")
                for left, right in zip(model[key], independently_fitted[key])
                for a, b in (zip(left, right) if isinstance(left, list) else [(left, right)])
            )
            assert parameter_error < 1e-12
            max_parameter_error = max(max_parameter_error, parameter_error)
            packages.append({"league": league, "date": day, "model": model})
            for row in targets:
                p = probabilities(model, row["direction_features"])
                snapshot = {"passed": True, "features": {
                    name: {"value": value}
                    for name, value in zip(FEATURES, row["direction_features"])}}
                executed = calculate_candidate(documents(model, input_schema="direction_history_window_v1"),
                                               [1/3, 1/3, 1/3], snapshot)["candidate"]
                error = max(abs(a-b) for a, b in zip(p, executed))
                assert error < 1e-12
                max_executor_error = max(max_executor_error, error)
                reference = market[row["id"]]
                assert all(row[k] == reference[k] for k in
                           ("league", "date", "home_id", "away_id", "goals"))
                binding = reference["market_binding"]
                predictions.append({
                    "id": row["id"], "league": league, "date": day, "label": row["label"],
                    "prob": executed, "market_passed": binding["passed"], "market_binding": binding,
                    "training_cutoff_exclusive": day,
                    "maximum_training_date": model["maximum_training_date"],
                    "maximum_feature_date": row["maximum_dependency_date"],
                })
        print(json.dumps({"day": day, "completed": len(predictions)}, ensure_ascii=False), flush=True)
    assert len(predictions) == len(queries) == 260
    qualified = [r for r in predictions if r["market_passed"]]
    for row in qualified:
        b = row["market_binding"]
        for path_key, hash_key in (("original_binding_source", "original_binding_source_sha256"),
                                   ("repaired_snapshot", "repaired_snapshot_sha256")):
            if b.get(path_key):
                assert sha(b[path_key]) == b[hash_key]
                hashes[b[path_key]] = b[hash_key]
    metrics = {
        "algorithm": "multinomial_softmax_l2_v1",
        "settings": SETTINGS,
        "mode": "POSTHOC_EXPANDING_WALK_FORWARD",
        "as_of_date": "2026-10-31",
        "date_range": [min(r["date"] for r in predictions), max(r["date"] for r in predictions)],
        "three_market": describe(qualified),
        "feature_only_diagnostic": describe(predictions),
        "by_league": {league: describe([r for r in qualified if r["league"] == league])
                      for league in sorted({r["league"] for r in predictions})},
        "current_finished_raw": sum(r["season"] == "2026" for r in raw),
        "cold_start_excluded": len(cold),
        "missing_market_excluded": len(predictions)-len(qualified),
        "production_qualified": False,
        "note": "当前已接线12特征算法按北京日前重新训练；历史研究，不是最终模型反测训练集或线上赛前冻结验收。",
    }
    for path, expected in hashes.items():
        assert sha(path) == expected, path
    write("metrics.json", metrics)
    write("predictions.json", predictions)
    write("packages.json", packages)
    write("exclusions.json", cold + [
        {"id": r["id"], "league": r["league"], "date": r["date"],
         "reason": "missing_or_unqualified_three_markets", "binding": r["market_binding"]}
        for r in predictions if not r["market_passed"]])
    write("source_hashes.json", hashes)
    write("verification.json", {
        "status": "PASS", "recomputed_feature_rows": len(ready),
        "independently_retrained_folds": len(packages),
        "maximum_feature_error": max_feature_error,
        "maximum_parameter_error": max_parameter_error,
        "maximum_executor_error": max_executor_error,
        "same_day_training_excluded": True, "time_leakage_violations": 0,
        "production_activation": False,
        "output_hashes": {p.name: sha(p) for p in OUT.glob("*.json")},
    })
    print(json.dumps(metrics, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True,
                        help="Choose a new directory to preserve previous evidence.")
    OUT = parser.parse_args().output.resolve()
    run()
