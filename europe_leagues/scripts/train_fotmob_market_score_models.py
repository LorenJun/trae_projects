"""固定真实三盘+同比分候选：原文复核、同日隔离、同分母对照及原子接线。"""
import argparse
from collections import Counter
from datetime import datetime
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain import direction_training as baseline
from domain import direction_market_training as training
from domain.direction_runtime import LEAGUES, history_rows, reference, registered_model, resolve_route, selected_route
from domain.fotmob_runtime import resolve_batch
from domain.prediction_evidence import BEIJING, parse_time
from domain.training_candidates import TrainingCandidateRegistry
from storage.revisions import RevisionRepository, digest


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n")


def metrics(rows, arm):
    if not rows:
        return {"rows": 0}
    pred = [max(range(3), key=lambda k: r["arms"][arm][k]) for r in rows]
    labels = [r["label"] for r in rows]
    tp = sum(p == y == 1 for p, y in zip(pred, labels))
    positive = sum(y == 1 for y in labels)
    emitted = sum(p == 1 for p in pred)
    draw = [(r["arms"][arm][1], r["label"] == 1) for r in rows]
    yes, no = [p for p, y in draw if y], [p for p, y in draw if not y]
    return {"rows": len(rows), "hits": sum(p == y for p, y in zip(pred, labels)),
            "accuracy": sum(p == y for p, y in zip(pred, labels))/len(rows),
            "draw_hits": tp, "true_draws": positive, "predicted_draws": emitted,
            "draw_precision": tp/emitted if emitted else None,
            "draw_recall": tp/positive if positive else None,
            "draw_auc": sum((p > q)+.5*(p == q) for p in yes for q in no)/(len(yes)*len(no))
                        if yes and no else None,
            "nll": math.fsum(-math.log(r["arms"][arm][r["label"]]) for r in rows)/len(rows),
            "brier": math.fsum(sum((p-int(k == r["label"]))**2 for k, p in enumerate(r["arms"][arm]))
                               for r in rows)/len(rows)}


def run(history_dir, bindings, snapshots, output, *, base_dir=ROOT, connect=False):
    history_dir, bindings, snapshots, output = map(Path, (history_dir, bindings, snapshots, output))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("market_score_output_must_be_new")
    source_paths = [history_dir/"raw_rows.json", history_dir/"summary.json", bindings, snapshots]
    hashes = {str(p.resolve()): hashlib.sha256(p.read_bytes()).hexdigest() for p in source_paths}
    raw = json.loads(source_paths[0].read_text())
    summary = json.loads(source_paths[1].read_text())
    if not summary.get("full_coverage", {}).get("full_coverage"):
        raise ValueError("market_score_history_coverage_unverified")
    repository, registry = RevisionRepository(base_dir), TrainingCandidateRegistry(base_dir)
    clock = datetime.now(BEIJING).isoformat()
    cutoff = parse_time(clock).astimezone(BEIJING).date().isoformat()
    reconstructed = []
    for league, entry in summary["leagues"].items():
        for season, linked in entry["source_batches"].items():
            facts = resolve_batch(repository, linked, league=league, season=season, as_of=clock)[2]
            reconstructed.extend(history_rows(facts, league))
    reconstructed.sort(key=lambda r: (r["league"], r["season"], r["date"], r["kickoff"], r["id"]))
    if raw != reconstructed:
        raise ValueError("market_score_history_raw_source_conflict")
    routes, ids = {}, {}
    for league in LEAGUES:
        linked = selected_route(base_dir, league)
        route, _, _ = resolve_route(base_dir, linked or {}, league, as_of=clock)
        if route.get("source_provider") != "fotmob":
            raise ValueError("market_score_fotmob_route_required")
        routes[league] = (linked, route)
        mapping = {}
        for team in route["team_ids"].values():
            for dependency in team["dependencies"]:
                old = dependency["old_team_id"]
                if old in mapping and mapping[old] != team["team_id"]:
                    raise ValueError("market_score_provider_team_id_conflict")
                mapping[old] = team["team_id"]
        ids[league] = mapping
    observed = json.loads(gzip.decompress(snapshots.read_bytes()))
    indexed = {}
    for job in observed["jobs"]:
        snapshot = job["repaired_snapshot"]
        key = hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        indexed[key] = snapshot
    identity = {}
    for row in raw:
        key = (row["league"], parse_time(row["kickoff"]), row["home_id"], row["away_id"])
        if key in identity:
            raise ValueError("market_score_duplicate_fixture")
        identity[key] = row
    prepared, exclusions, used = [], [], set()
    for old in json.loads(bindings.read_text()):
        evidence = old["market_binding"]
        league = old["league"]
        pair = [ids[league].get(str(old[k])) for k in ("home_id", "away_id")]
        row = identity.get((league, parse_time(old["kickoff"]), *pair))
        issue = {"old_id": old["id"], "league": league, "kickoff": old["kickoff"],
                 "home_id": pair[0], "away_id": pair[1], "match_id": evidence.get("match_id")}
        if row is None:
            candidates = [{k: r[k] for k in ("id", "kickoff", "date", "goals")}
                          for r in raw if r["league"] == league
                          and [r["home_id"], r["away_id"]] == pair and r["season"] == old["season"]]
            exclusions.append({**issue, "reason": "provider_identity_or_exact_kickoff_unbound",
                               "same_order_provider_candidates": candidates,
                               "status": "identity_time_verification_required"})
            continue
        if row["goals"] != old["goals"] or row["date"] != old["date"]:
            exclusions.append({**issue, "id": row["id"], "reason": "provider_status_score_or_date_conflict"})
            continue
        if not evidence.get("passed"):
            exclusions.append({**issue, "id": row["id"], "reason": "original_market_binding_failed"})
            continue
        snapshot = indexed.get(evidence.get("snapshot_sha256"))
        if snapshot is None:
            path = Path(evidence.get("repaired_snapshot") or evidence.get("retained_source_path") or "")
            if not path.is_file():
                exclusions.append({**issue, "id": row["id"], "reason": "original_snapshot_unavailable"})
                continue
            raw_bytes = path.read_bytes()
            sha = hashlib.sha256(raw_bytes).hexdigest()
            if sha != (evidence.get("repaired_snapshot_sha256") or evidence.get("raw_sha256")):
                raise ValueError("market_score_snapshot_hash_changed")
            hashes[str(path.resolve())] = sha
            snapshot = json.loads(raw_bytes)
        if str(snapshot.get("match_id")) != str(evidence["match_id"]) or snapshot.get("match_date") != row["date"]:
            exclusions.append({**issue, "id": row["id"], "reason": "snapshot_current_identity_conflict"})
            continue
        try:
            feature = training.vector(row, raw, snapshot)
        except ValueError as exc:
            exclusions.append({**issue, "id": row["id"], "reason": str(exc)})
            continue
        if feature is None or row["date"] >= cutoff:
            exclusions.append({**issue, "id": row["id"], "reason": "history_cold_start_or_same_day"})
            continue
        if row["id"] in used:
            raise ValueError("market_score_target_duplicate")
        used.add(row["id"])
        label = 0 if row["goals"][0] > row["goals"][1] else 2 if row["goals"][0] < row["goals"][1] else 1
        prepared.append({**row, **feature, "label": label, "market_snapshot": snapshot,
                         "market_binding": evidence,
                         "canonical_snapshot_sha256": hashlib.sha256(json.dumps(snapshot, sort_keys=True,
                                                    ensure_ascii=False).encode()).hexdigest()})
    all_targets = [r for r in raw if r["season"] == "2026" and r["date"] < cutoff
                   and baseline.vector(r, raw) is not None]
    missing = [{"id": r["id"], "league": r["league"], "kickoff": r["kickoff"],
                "reason": "real_market_not_bound_in_this_cohort"} for r in all_targets if r["id"] not in used]
    output.mkdir()
    policy = {"schema": training.INPUT_SCHEMA, "features": training.FEATURES, "settings": training.SETTINGS,
              "devig": "power", "minimum_market_rows": training.MINIMUM_ROWS,
              "cold_start": "real_market_prior", "target_same_beijing_day_excluded": True,
              "league_independent": True, "historical_market_mode": "posthoc_observed_research",
              "prematch_acceptance_claimed": False, "parameter_search": False,
              "source_hashes": hashes}
    dump(output/"registration.json", policy)
    dump(output/"training_rows.json", prepared)
    dump(output/"binding_exclusions.json", exclusions)
    dump(output/"unbound_targets.json", missing)
    predictions, folds, finals = [], [], {}
    original = []
    for row in raw:
        if row["date"] >= cutoff:
            continue
        feature = baseline.vector(row, raw)
        if feature:
            label = 0 if row["goals"][0] > row["goals"][1] else 2 if row["goals"][0] < row["goals"][1] else 1
            original.append({**row, **feature, "label": label})
    for league in LEAGUES:
        rows = [r for r in prepared if r["league"] == league]
        for day in sorted({r["date"] for r in rows}):
            past = [r for r in rows if r["date"] < day]
            old_past = [r for r in original if r["league"] == league and r["date"] < day]
            old_model = baseline.fit(old_past, league=league, cutoff=day)
            model = training.fit(past, league=league, cutoff=day) if len(past) >= training.MINIMUM_ROWS else None
            fold = {"league": league, "date": day, "training_ids": [r["id"] for r in past],
                    "baseline_training_ids": old_model["training_ids"],
                    "mode": "market_score_residual" if model else "market_prior_coldstart"}
            folds.append(fold)
            for row in rows:
                if row["date"] != day:
                    continue
                probability = training.probabilities(model, row["direction_features"], row["market_prior"]) if model else row["market_prior"]
                predictions.append({"id": row["id"], "league": league, "date": day, "label": row["label"],
                    "mode": fold["mode"], "arms": {"xg12": baseline.probabilities(old_model, row["direction_features"][:12]),
                    "market_power": row["market_prior"], "market_score": probability}})
        if len(rows) < training.MINIMUM_ROWS:
            raise ValueError("market_score_final_league_insufficient:"+league)
        final = training.fit(rows, league=league, cutoff=cutoff)
        artifact = {"status": "TRAINED_CANDIDATE", "league": league, "model": final,
                    "evidence_mode": "POSTHOC_EXPLORATION", "production_activation_authorized": False,
                    "native_feature_qualified": False}
        linked = registry.register_research(league=league, producer=training.PRODUCER,
            artifacts={"trained.json": json.dumps(artifact, allow_nan=False).encode()},
            inputs={"producer.py": (ROOT/"domain/direction_market_training.py").read_bytes(),
                    "history_features.py": (ROOT/"domain/direction_training.py").read_bytes(),
                    "entry.py": Path(__file__).read_bytes(),
                    "registration.json": (output/"registration.json").read_bytes(),
                    "training_rows.json": json.dumps(rows, ensure_ascii=False, allow_nan=False).encode()},
            metadata={"rows": len(rows), "same_day_excluded": True, "production_qualified": False})
        adapted = registry.candidate_documents(linked, artifact_name="trained.json", input_schema=training.INPUT_SCHEMA)
        if adapted["documents"] != training.documents(final, input_schema=training.INPUT_SCHEMA):
            raise ValueError("market_score_registered_documents_mismatch")
        finals[league] = {"rows": len(rows), "registry_reference": reference(linked),
                         "maximum_training_date": final["maximum_training_date"]}
        print(json.dumps({"event": "market_score_league_complete", "league": league, "rows": len(rows),
                         "metrics": metrics([p for p in predictions if p["league"] == league], "market_score")}), flush=True)
    report = {"status": "MARKET_SCORE_RESEARCH_CANDIDATES", "production_activation": False,
              "history_targets": len(all_targets), "three_market_intersection": len(prepared),
              "binding_exclusions": dict(Counter(r["reason"] for r in exclusions)),
              "unbound_targets": len(missing), "coldstart_market_prior_rows":
              sum(r["mode"] == "market_prior_coldstart" for r in predictions),
              "metrics": {arm: metrics(predictions, arm) for arm in ("xg12", "market_power", "market_score")},
              "leagues": finals}
    dump(output/"walkforward_predictions.json", predictions)
    dump(output/"walkforward_folds.json", folds)
    dump(output/"summary.json", report)
    if connect:
        candidate, old, market = [report["metrics"][arm] for arm in ("market_score", "xg12", "market_power")]
        if (candidate["hits"] <= max(old["hits"], market["hits"])
                or candidate["nll"] > min(old["nll"], market["nll"])
                or candidate["brier"] > min(old["brier"], market["brier"])):
            report["connection_blocked_reason"] = "historical_candidate_quality_not_improved"
            dump(output/"summary.json", report)
            return report
        prepared_routes = {}
        for league, result in finals.items():
            previous, route = routes[league]
            model, _ = registered_model(base_dir, result["registry_reference"], league)
            prepared_routes[league] = {**route, "input_schema": training.INPUT_SCHEMA,
                "training_candidate": result["registry_reference"], "training_rows": result["rows"],
                "maximum_training_date": model["maximum_training_date"], "label_cutoff_exclusive": cutoff,
                "migration_from_route": previous, "effective_at": datetime.now(BEIJING).isoformat()}
        before = len(repository.list_records("model_activation"))
        with repository.transaction() as connection:
            # Concurrent route changes must not be overwritten.
            for league, (previous, _) in routes.items():
                current = connection.execute("SELECT record_id FROM revisions WHERE kind=? AND entity=? ORDER BY revision DESC LIMIT 1",
                                             ("direction_model_route", league)).fetchone()
                if not current or current[0] != previous["record_id"]:
                    raise ValueError("market_score_route_concurrently_changed")
            installed = {league: reference(repository.append_in_transaction(connection, "direction_model_route",
                         league, body, idempotency_key=digest(body))) for league, body in prepared_routes.items()}
        for league, linked in installed.items():
            resolve_route(base_dir, linked, league, as_of=datetime.now(BEIJING).isoformat())
        if before != len(repository.list_records("model_activation")):
            raise ValueError("market_score_changed_activation")
        report["installed_routes"] = installed
        report["status"] = "MARKET_SCORE_SELECTED_CANDIDATES"
        dump(output/"summary.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history-dir", type=Path, required=True)
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--snapshots", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--connect", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.history_dir, args.bindings, args.snapshots, args.output,
                         connect=args.connect), ensure_ascii=False))
