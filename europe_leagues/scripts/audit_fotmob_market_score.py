"""独立重算三盘、同比分、日期折、指标和隔离冻结候选执行。"""
import argparse
from copy import deepcopy
from datetime import datetime
import hashlib
import gzip
import json
import math
from pathlib import Path
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain import direction_training as baseline
from domain import direction_market_training as training
from domain.candidate_execution import calculate_candidate
from domain.direction_runtime import (calculate_runtime, execution_fingerprint, history_rows, reference,
    registered_model, resolve_direction_receipt, resolve_route, selected_route)
from domain.evidence_records import freeze_run_inputs
from domain.fotmob_runtime import resolve_batch
from domain.market_devig import power
from domain.prediction_evidence import BEIJING, parse_time
from collectors.aliasing import normalize_team_name, parse_team_alias_map
from scripts.research_direction_season_transfer import direction_features
from scripts.train_fotmob_market_score_models import dump
from storage.fixtures import FixtureRepository
from storage.revisions import RevisionRepository, digest
from storage.input_objects import load_input_object


def independent_score(gap, total):
    home = total/(1+math.exp(-gap))
    away = total-home
    diagonal = [math.exp(-total)*home**k*away**k/math.factorial(k)**2 for k in range(80)]
    return diagonal[:3]+[math.fsum(diagonal[3:]), math.fsum(diagonal), total*abs(gap)]


def verify(training_dir, history_dir, *, base_dir=ROOT):
    output, history = Path(training_dir), Path(history_dir)
    rows = json.loads((output/"training_rows.json").read_text())
    summary = json.loads((output/"summary.json").read_text())
    policy = json.loads((output/"registration.json").read_text())
    for path, sha in policy["source_hashes"].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != sha:
            raise ValueError("audit_market_score_source_changed")
    raw = json.loads((history/"raw_rows.json").read_text())
    snapshot_path = next(Path(p) for p in policy["source_hashes"] if p.endswith("audited_inputs.json.gz"))
    archived = json.loads(gzip.decompress(snapshot_path.read_bytes()))
    originals = {hashlib.sha256(json.dumps(j["repaired_snapshot"], sort_keys=True,
        ensure_ascii=False).encode()).hexdigest(): j["repaired_snapshot"] for j in archived["jobs"]}
    indexed = {r["id"]: r for r in rows}
    if len(indexed) != len(rows):
        raise ValueError("audit_market_score_duplicate_target")
    original, largest = [], 0.
    for target in raw:
        if target["date"] >= datetime.now(BEIJING).date().isoformat():
            continue
        feature = direction_features(target, raw, raw)
        if feature:
            label = 0 if target["goals"][0] > target["goals"][1] else 2 if target["goals"][0] < target["goals"][1] else 1
            original.append({**target, **feature, "label": label})
    for row in rows:
        binding = row["market_binding"]
        source_snapshot = originals.get(binding.get("snapshot_sha256"))
        if source_snapshot is None:
            source_path = Path(binding.get("repaired_snapshot") or binding.get("retained_source_path") or "")
            source_snapshot = json.loads(source_path.read_bytes())
        if source_snapshot != row["market_snapshot"]:
            raise ValueError("audit_market_score_snapshot_not_original")
        old = direction_features(row, raw, raw)
        independent = old["direction_features"]
        scores = independent_score(independent[0], independent[1])
        actual = training.vector(row, raw, row["market_snapshot"])
        error = max(abs(a-b) for a, b in zip(independent+scores,
            actual["direction_features"][:12]+actual["direction_features"][21:]))
        if error > 1e-12 or actual["direction_features"] != row["direction_features"]:
            raise ValueError("audit_market_score_feature_conflict")
        largest = max(largest, error)
        for key in ("history_dependencies", "denominator_ids", "maximum_dependency_date"):
            if old[key] != row[key] or row["maximum_dependency_date"] >= row["date"]:
                raise ValueError("audit_market_score_same_day_dependency")
        euro = row["market_snapshot"]["欧赔"]["final"]
        if power([float(euro[k]) for k in ("home", "draw", "away")]) != row["market_prior"]:
            raise ValueError("audit_market_score_prior_conflict")
    folds = json.loads((output/"walkforward_folds.json").read_text())
    predictions = json.loads((output/"walkforward_predictions.json").read_text())
    if set(indexed) != {p["id"] for p in predictions} or len(predictions) != len(rows):
        raise ValueError("audit_market_score_prediction_denominator")
    for fold in folds:
        past = [r for r in rows if r["league"] == fold["league"] and r["date"] < fold["date"]]
        old_past = [r for r in original if r["league"] == fold["league"] and r["date"] < fold["date"]]
        if fold["training_ids"] != [r["id"] for r in past] or fold["baseline_training_ids"] != [r["id"] for r in old_past]:
            raise ValueError("audit_market_score_fold_isolation")
        model = training.fit(past, league=fold["league"], cutoff=fold["date"]) if len(past) >= training.MINIMUM_ROWS else None
        old_model = baseline.fit(old_past, league=fold["league"], cutoff=fold["date"])
        selected = [p for p in predictions if (p["league"], p["date"]) == (fold["league"], fold["date"])]
        for saved in selected:
            row = indexed[saved["id"]]
            expected = {"market_power": row["market_prior"],
                        "xg12": baseline.probabilities(old_model, row["direction_features"][:12]),
                        "market_score": training.probabilities(model, row["direction_features"], row["market_prior"])
                                        if model else row["market_prior"]}
            if saved["label"] != row["label"] or any(max(abs(a-b) for a, b in zip(expected[k], saved["arms"][k])) > 1e-12 for k in expected):
                raise ValueError("audit_market_score_fold_probability")
    # Metrics independently calculated from emitted probabilities, never model traces.
    checked = {}
    for arm in ("xg12", "market_power", "market_score"):
        n = len(predictions)
        hits = sum(max(range(3), key=lambda k: p["arms"][arm][k]) == p["label"] for p in predictions)
        nll = math.fsum(-math.log(p["arms"][arm][p["label"]]) for p in predictions)/n
        brier = math.fsum(math.fsum((v-(k == p["label"]))**2 for k, v in enumerate(p["arms"][arm]))
                           for p in predictions)/n
        reported = summary["metrics"][arm]
        if hits != reported["hits"] or abs(nll-reported["nll"]) > 1e-12 or abs(brier-reported["brier"]) > 1e-12:
            raise ValueError("audit_market_score_metrics")
        checked[arm] = {"hits": hits, "nll": nll, "brier": brier}
    paired = {}
    for against in ("xg12", "market_power"):
        gained, lost = [], []
        for p in predictions:
            correct = lambda arm: max(range(3), key=lambda k: p["arms"][arm][k]) == p["label"]
            if correct("market_score") and not correct(against):
                gained.append(p["id"])
            if correct(against) and not correct("market_score"):
                lost.append(p["id"])
        paired[against] = {"gained": gained, "lost": lost, "net": len(gained)-len(lost)}
    original_repo = RevisionRepository(base_dir)
    for league in summary["leagues"]:
        route = original_repo.get_record(selected_route(base_dir, league)["record_id"])["payload"]
        aliases = parse_team_alias_map(json.loads(load_input_object(original_repo, route["alias_object"])))
        names = {team["team_id"]: name for name, team in route["team_ids"].items()}
        for row in rows:
            if row["league"] != league:
                continue
            if any(normalize_team_name(league, row["market_snapshot"].get(side+"_team", ""), aliases)
                   != names[row[side+"_id"]] for side in ("home", "away")):
                raise ValueError("audit_market_score_ordered_team_conflict")
    runtime = {}
    with tempfile.TemporaryDirectory(prefix="market-score-runtime-audit-") as temporary:
        root = Path(temporary)
        isolated = RevisionRepository(root)
        isolated.path.parent.mkdir(parents=True)
        with sqlite3.connect(original_repo.path) as src, sqlite3.connect(isolated.path) as dst:
            src.backup(dst)
        for league, entry in summary["leagues"].items():
            clock = datetime.now(BEIJING).isoformat()
            previous = selected_route(root, league)
            route, _, _ = resolve_route(root, previous, league, as_of=clock)
            model, documents = registered_model(root, entry["registry_reference"], league)
            refitted = training.fit([r for r in rows if r["league"] == league],
                                    league=league, cutoff=model["label_cutoff_exclusive"])
            if refitted != model:
                raise ValueError("audit_market_score_final_model_not_refitted")
            proposed = {**route, "input_schema": training.INPUT_SCHEMA,
                "training_candidate": entry["registry_reference"], "training_rows": entry["rows"],
                "maximum_training_date": model["maximum_training_date"],
                "label_cutoff_exclusive": model["label_cutoff_exclusive"],
                "effective_at": datetime.now(BEIJING).isoformat()}
            linked = reference(isolated.append("direction_model_route", league, proposed))
            _, schedule, _ = resolve_batch(isolated, route["team_map_source"], league=league,
                            season=route["season"], as_of=datetime.now(BEIJING).isoformat())
            names = {team["team_id"]: name for name, team in route["team_ids"].items()}
            target = next(r for r in schedule if r["status"] == "scheduled"
                          and parse_time(r["kickoff"]) > datetime.now(BEIJING)
                          and all(r["teams"][side]["team_id"] in names for side in ("home", "away")))
            fixture = {"league": league, "season": "2026-27", "status": "scheduled",
                       "home_team": names[target["teams"]["home"]["team_id"]],
                       "away_team": names[target["teams"]["away"]["team_id"]], "kickoff": target["kickoff"],
                       "native_team_ids": {"fotmob": {side: target["teams"][side]["team_id"] for side in ("home", "away")}}}
            revised = FixtureRepository(root).revise(fixture, provider="okooo", provider_id="audit:"+league,
                        evidence_id=None, now=datetime.now(BEIJING).isoformat(), key="market-score:"+league)
            identity = {"passed": True, "league": league, "fixture_id": revised["fixture_id"],
                        "fixture_record_id": revised["record_id"]}
            # Historical quotes are controlled integration inputs in the copied ledger,
            # never a claim about this future fixture's real odds or live qualification.
            market = deepcopy(next(r["market_snapshot"] for r in rows if r["league"] == league))
            market.update(match_id="audit:"+league, identity_verified=True, league_code=league,
                          match_date=parse_time(target["kickoff"]).astimezone(BEIJING).date().isoformat(),
                          home_team=fixture["home_team"], away_team=fixture["away_team"],
                          test_only_controlled_identity=True)
            context = {"direction_runtime": {"route": linked, "identity": identity, "source": route["team_map_source"]}}
            frozen = freeze_run_inputs(root, league=league, match_date=target["kickoff"][:10],
                                      current_odds=market, analysis_context=context)
            snapshot = isolated.get_record(frozen["record_id"])["payload"]
            actual = calculate_runtime(root, linked, identity, route["team_map_source"],
                                       as_of=snapshot["run_as_of"], market=snapshot["market"])
            independent = calculate_candidate(documents, actual["features"]["market_prior"],
                {"passed": True, "features": {n: {"value": v} for n, v in zip(training.FEATURES,
                                                      actual["features"]["direction_features"])}})["candidate"]
            if independent != actual["probabilities"]:
                raise ValueError("audit_market_score_runtime_probabilities")
            body = {"schema": "direction_runtime_receipt_v1", "snapshot": reference(frozen),
                    "inputs": context["direction_runtime"], "calculated": actual, "production_qualified": False,
                    "execution_fingerprint": execution_fingerprint()}
            receipt = isolated.append("direction_inference_receipt", snapshot["run_id"], body)
            if resolve_direction_receipt(root, reference(receipt)) != actual:
                raise ValueError("audit_market_score_receipt")
            missing = deepcopy(market)
            missing.pop("大小球")
            try:
                calculate_runtime(root, linked, identity, route["team_map_source"],
                                  as_of=datetime.now(BEIJING).isoformat(), market=missing)
            except ValueError as exc:
                if "three_markets_required" not in str(exc):
                    raise
            else:
                raise ValueError("audit_market_score_missing_market_not_blocked")
            wrong = deepcopy(market)
            wrong["away_team"] = "audit:wrong_team"
            try:
                calculate_runtime(root, linked, identity, route["team_map_source"],
                                  as_of=datetime.now(BEIJING).isoformat(), market=wrong)
            except ValueError as exc:
                if "market_fixture_binding_conflict" not in str(exc):
                    raise
            else:
                raise ValueError("audit_market_score_wrong_fixture_not_blocked")
            if selected_route(base_dir, league) != previous:
                raise ValueError("audit_market_score_production_route_changed")
            runtime[league] = {"isolated_freeze_receipt_passed": True, "missing_market_blocked": True,
                               "wrong_fixture_market_blocked": True,
                               "production_route_unchanged": True, "production_qualified": False}
            print(json.dumps({"event": "market_score_isolated_audit", "league": league, "status": "PASS"}), flush=True)
    result = {"status": "PASS", "independent_features": len(rows), "maximum_feature_error": largest,
              "folds_refitted": len(folds), "targets_recomputed": len(predictions),
              "independent_metrics": checked, "paired": paired, "isolated_runtime": runtime,
              "live_acceptance_claimed": False, "production_activation": False}
    dump(output/"verification.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training-dir", type=Path, required=True)
    parser.add_argument("--history-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.training_dir, args.history_dir), ensure_ascii=False))
