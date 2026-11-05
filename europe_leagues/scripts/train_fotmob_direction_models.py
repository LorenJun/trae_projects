"""全量覆盖复核后重训 FotMob 独立方向候选，并原子切换五联赛历史来源。"""
import argparse
from collections import Counter
from datetime import datetime
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.direction_training import FEATURES, INPUT_SCHEMA, PRODUCER, SETTINGS, documents, fit, probabilities, vector
from domain.direction_runtime import (SCHEMA, history_rows, reference, registered_model, resolve_route,
                                      selected_route, source_facts, team_map)
from domain.fotmob_history import LEAGUES, VERSION
from domain.fotmob_runtime import import_coverage, migrate_team_map, resolve_batch
from domain.prediction_evidence import BEIJING, parse_time
from domain.training_candidates import TrainingCandidateRegistry
from scripts.capture_fotmob_history import audit, dump
from storage.input_objects import load_input_object
from storage.revisions import RevisionRepository, digest


def metrics(rows):
    return {"rows": len(rows), "hits": sum(max(range(3), key=lambda k: row["prob"][k]) == row["label"]
                                         for row in rows),
            "nll": sum(-math.log(max(1e-15, row["prob"][row["label"]])) for row in rows) / len(rows)
            if rows else None,
            "brier": sum(sum((p - int(k == row["label"])) ** 2 for k, p in enumerate(row["prob"]))
                         for row in rows) / len(rows) if rows else None}


def run(coverage, output, *, base_dir=ROOT, connect=False, walkforward=True):
    base_dir, output = Path(base_dir), Path(output)
    verified = audit(coverage)
    if not verified["full_coverage"]:
        raise ValueError("fotmob_full_coverage_not_verified")
    if output.exists():
        raise ValueError("fotmob_training_output_exists")
    output.mkdir(parents=True)
    repository = RevisionRepository(base_dir)
    clock = datetime.now(BEIJING).isoformat()
    cutoff = parse_time(clock).astimezone(BEIJING).date().isoformat()
    seasons = ["2025", "2026"]
    source_refs, raw = {}, []
    for league in LEAGUES:
        source_refs[league] = {}
        for season in seasons:
            linked = import_coverage(base_dir, coverage, league, season)
            _, _, facts = resolve_batch(repository, linked, league=league, season=season, as_of=datetime.now(BEIJING).isoformat())
            source_refs[league][season] = linked
            raw.extend(history_rows(facts, league))
    if len({row["id"] for row in raw}) != len(raw):
        raise ValueError("fotmob_training_duplicate_event")
    raw.sort(key=lambda row: (row["league"], row["season"], row["date"], row["kickoff"], row["id"]))
    prepared, excluded = [], []
    for row in raw:
        if row["date"] >= cutoff:
            excluded.append({"id": row["id"], "reason": "same_day_or_future"})
            continue
        feature = vector(row, raw)
        if feature is None:
            excluded.append({"id": row["id"], "reason": "cold_start"})
            continue
        if feature["maximum_dependency_date"] >= row["date"]:
            raise ValueError("fotmob_training_temporal_leak")
        goals = row["goals"]
        label = 0 if goals[0] > goals[1] else 2 if goals[0] < goals[1] else 1
        prepared.append({**row, **feature, "label": label})
    dump(output / "raw_rows.json", raw)
    dump(output / "training_rows.json", prepared)
    dump(output / "excluded.json", excluded)
    report = {"status": "FOTMOB_TRAINED_CANDIDATES", "source_provider": "fotmob",
              "parser_version": VERSION, "cutoff_exclusive": cutoff,
              "full_coverage": verified, "training_seasons": seasons,
              "archival_only_seasons": ["2024"], "total_rows": len(prepared),
              "exclusions": dict(Counter(row["reason"] for row in excluded)),
              "evidence_mode": "POSTHOC_EXPLORATION", "production_activation": False,
              "live_qualification_unchanged": True, "leagues": {}}
    registry = TrainingCandidateRegistry(base_dir)
    for league in LEAGUES:
        rows = [r for r in prepared if r["league"] == league]
        model = fit(rows, league=league, cutoff=cutoff)
        target = output / league
        target.mkdir()
        artifact = {"status": "TRAINED_CANDIDATE", "league": league, "model": model,
                    "source_provider": "fotmob", "source_batches": source_refs[league],
                    "evidence_mode": "POSTHOC_EXPLORATION", "production_activation_authorized": False,
                    "native_feature_qualified": False,
                    "season_counts": dict(Counter(r["season"] for r in rows))}
        dump(target / "trained.json", artifact)
        linked = registry.register_research(league=league, producer=PRODUCER,
            artifacts={"trained.json": (target / "trained.json").read_bytes()},
            inputs={"producer.py": (ROOT / "domain/direction_training.py").read_bytes(),
                    "entry.py": Path(__file__).read_bytes(),
                    "fotmob_parser.py": (ROOT / "domain/fotmob_history.py").read_bytes(),
                    "source_batches.json": json.dumps(source_refs[league]).encode(),
                    "source_facts.json": json.dumps([r for r in raw if r["league"] == league],
                                                   ensure_ascii=False, allow_nan=False).encode(),
                    "training_rows.json": json.dumps(rows, ensure_ascii=False, allow_nan=False).encode()},
            metadata={"source_provider": "fotmob", "cutoff_exclusive": cutoff,
                      "rows": len(rows), "settings": SETTINGS,
                      "same_day_excluded": True, "provider_mixing": False})
        adapted = registry.candidate_documents(linked, artifact_name="trained.json", input_schema=INPUT_SCHEMA)
        if adapted["documents"] != documents(model, input_schema=INPUT_SCHEMA):
            raise ValueError("fotmob_registered_candidate_recomputation_mismatch")
        report["leagues"][league] = {"rows": len(rows), "registry_reference": reference(
            repository.get_record(linked["record_id"])), "source_batches": source_refs[league],
            "maximum_training_date": model["maximum_training_date"],
            "season_counts": artifact["season_counts"]}
        print(json.dumps({"event": "fotmob_league_trained", "league": league, "rows": len(rows)}), flush=True)
    predictions, folds = [], []
    if walkforward:
        for league in LEAGUES:
            targets = [r for r in prepared if r["league"] == league and r["season"] == "2026"]
            for day in sorted({r["date"] for r in targets}):
                train = [r for r in prepared if r["league"] == league and r["date"] < day]
                model = fit(train, league=league, cutoff=day)
                folds.append({"league": league, "date": day, "training_ids": model["training_ids"],
                              "maximum_training_date": model["maximum_training_date"]})
                for row in targets:
                    if row["date"] != day:
                        continue
                    predictions.append({"id": row["id"], "league": league, "date": day, "label": row["label"],
                                        "prob": probabilities(model, row["direction_features"])})
            print(json.dumps({"event": "fotmob_walkforward", "league": league,
                              **metrics([r for r in predictions if r["league"] == league])}), flush=True)
        if len(predictions) != len({r["id"] for r in predictions}):
            raise ValueError("fotmob_walkforward_target_duplicate")
    dump(output / "walkforward_predictions.json", predictions)
    dump(output / "walkforward_folds.json", folds)
    report["walkforward"] = {**metrics(predictions), "leagues": {
        league: metrics([r for r in predictions if r["league"] == league]) for league in LEAGUES},
        "true_three_market_denominator": None,
        "interpretation": "historical_features_only_diagnostic_not_live_or_odds_acceptance"}
    if connect:
        prepared_routes = {}
        clock = datetime.now(BEIJING).isoformat()
        from collectors.aliasing import parse_team_alias_map
        for league in LEAGUES:
            old_linked = selected_route(base_dir, league)
            old_route, _, _ = resolve_route(base_dir, old_linked or {}, league, as_of=clock)
            if old_route.get("source_provider", "understat") != "understat":
                raise ValueError("fotmob_migration_understat_route_required")
            old_facts = source_facts(repository, old_route["team_map_source"], league=league,
                                     season="2026", as_of=clock)
            old_document = json.loads(load_input_object(repository, old_route["team_history_object"]))
            old_mapping = team_map(old_document, old_facts)
            native = source_facts(repository, source_refs[league]["2026"], league=league, season="2026", as_of=clock)
            aliases = parse_team_alias_map(json.loads(load_input_object(repository, old_route["alias_object"])))
            mapping = migrate_team_map(old_document, old_facts, native, old_mapping, aliases, league)
            trained = report["leagues"][league]
            model, _ = registered_model(base_dir, trained["registry_reference"], league)
            prepared_routes[league] = {**old_route, "schema": SCHEMA, "source_provider": "fotmob",
                "training_candidate": trained["registry_reference"], "training_rows": trained["rows"],
                "maximum_training_date": model["maximum_training_date"], "label_cutoff_exclusive": cutoff,
                "team_map_source": source_refs[league]["2026"], "team_ids": mapping,
                "team_id_migration_old_source": old_route["team_map_source"],
                "migration_from_route": old_linked, "effective_at": clock,
                "production_qualified": False, "execution_selected": True}
        before = len(repository.list_records("model_activation"))
        # Validate every proposed mapping before selecting any league.
        with repository.transaction() as connection:
            installed = {league: reference(repository.append_in_transaction(connection, "direction_model_route",
                         league, body, idempotency_key=digest(body))) for league, body in prepared_routes.items()}
        for league, linked in installed.items():
            resolve_route(base_dir, linked, league, as_of=datetime.now(BEIJING).isoformat())
        if len(repository.list_records("model_activation")) != before:
            raise ValueError("fotmob_source_switch_changed_model_activation")
        report["installed_routes"] = installed
        report["status"] = "FOTMOB_SOURCE_SELECTED_CANDIDATES"
        report["mapped_teams"] = {league: len(body["team_ids"]) for league, body in prepared_routes.items()}
    dump(output / "summary.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--connect", action="store_true")
    parser.add_argument("--skip-walkforward", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.coverage_dir, args.output, base_dir=args.base_dir, connect=args.connect,
                         walkforward=not args.skip_walkforward), ensure_ascii=False))
