"""独立特征复算、真实制品执行及隔离入口审计；不冒称在线冻结验收。"""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.direction_runtime import (
    LEAGUES, calculate_runtime, history_rows, latest_source, reference, registered_model,
    resolve_route, selected_route, source_facts,
)
from domain.direction_training import vector, probabilities
from domain.prediction_evidence import BEIJING, parse_time
from storage.fixtures import FixtureRepository
from storage.revisions import RevisionRepository
from scripts.research_direction_season_transfer import direction_features


def require_error(action, reason):
    try:
        action()
    except ValueError as exc:
        if reason not in str(exc):
            raise
        return str(exc)
    raise ValueError("audit_expected_block_missing:" + reason)


def audit(training_dir, base_dir=ROOT):
    training = Path(training_dir)
    raw = json.loads((training / "raw_rows.json").read_text())
    rows = json.loads((training / "training_rows.json").read_text())
    indexed = {row["id"]: row for row in rows}
    maximum, checked = 0., 0
    for target in raw:
        actual = vector(target, raw)
        expected = direction_features(target, raw, raw)
        if (actual is None) != (expected is None):
            raise ValueError("audit_feature_eligibility_mismatch")
        if actual is None:
            continue
        if any(actual[key] != expected[key] for key in
               ("history_dependencies", "denominator_ids", "maximum_dependency_date")):
            raise ValueError("audit_feature_dependency_mismatch")
        error = max(abs(a-b) for a, b in zip(actual["direction_features"], expected["direction_features"]))
        if error > 1e-12 or actual["direction_features"] != indexed[target["id"]]["direction_features"]:
            raise ValueError("audit_independent_features_mismatch")
        maximum = max(maximum, error)
        checked += 1
    if checked != len(rows):
        raise ValueError("audit_training_denominator_mismatch")
    report = {"status": "PASS", "independent_feature_rows": checked,
              "maximum_feature_error": maximum, "leagues": {}, "production_activation": False,
              "scope": "isolated_runtime_integration_not_live_acceptance"}
    clock = datetime.now(BEIJING).isoformat()
    original = RevisionRepository(base_dir)
    # Copy the immutable ledger into a disposable database. Controlled targets
    # and failure probes never enter the production fixture or prediction ledger.
    with tempfile.TemporaryDirectory(prefix="direction-runtime-audit-") as temporary:
        root = Path(temporary)
        isolated = RevisionRepository(root)
        isolated.path.parent.mkdir(parents=True)
        with sqlite3.connect(original.path) as source, sqlite3.connect(isolated.path) as destination:
            source.backup(destination)
        for league in LEAGUES:
            linked = selected_route(root, league)
            route, model, _ = resolve_route(root, linked, league, as_of=clock)
            source = latest_source(isolated, league, route["season"], as_of=clock)
            facts = source_facts(isolated, source, league=league, season=route["season"], as_of=clock)
            future = [fact for fact in facts if fact["status"] == "scheduled"
                      and parse_time(fact["kickoff"]) > parse_time(clock)]
            if not future:
                raise ValueError("audit_native_future_target_missing:" + league)
            names = {value["team_id"]: name for name, value in route["team_ids"].items()}
            target = next(fact for fact in future if all(
                fact["teams"][side]["team_id"] in names for side in ("home", "away")))
            fixture = {"league": league, "season": "2026-27", "status": "scheduled",
                       "home_team": names[target["teams"]["home"]["team_id"]],
                       "away_team": names[target["teams"]["away"]["team_id"]],
                       "kickoff": target["kickoff"]}
            fixtures = FixtureRepository(root)
            revised = fixtures.revise(fixture, provider="okooo", provider_id="audit:" + league,
                evidence_id=None, now=clock, key="audit-target:" + league)
            identity = {"passed": True, "league": league, "fixture_id": revised["fixture_id"],
                        "fixture_record_id": revised["record_id"]}
            calculation_clock = datetime.now(BEIJING).isoformat()
            actual = calculate_runtime(root, linked, identity, source, as_of=calculation_clock)
            independent = direction_features(actual["target"], history_rows(facts, league),
                                              history_rows(facts, league))
            if actual["features"] != {key: independent[key] for key in actual["features"]}:
                raise ValueError("audit_online_independent_feature_mismatch")
            error = max(abs(a-b) for a, b in zip(
                actual["probabilities"], probabilities(model, independent["direction_features"])))
            if error > 1e-12:
                raise ValueError("audit_online_probability_mismatch")
            changed = {**linked, "payload_hash": "invalid"}
            bad_hash = require_error(lambda: calculate_runtime(root, changed, identity, source,
                as_of=calculation_clock), "direction_model_route_invalid")
            before = (parse_time(route["effective_at"]) - timedelta(seconds=1)).isoformat()
            unavailable = require_error(lambda: resolve_route(root, linked, league, as_of=before),
                                         "direction_model_route_invalid")
            historical_fixture = {**fixture, "kickoff": model["maximum_training_date"] + "T23:00:00+08:00"}
            old = fixtures.revise(historical_fixture, provider="okooo", provider_id="audit:past:" + league,
                evidence_id=None, now=clock, key="audit-past:" + league)
            historical_identity = {**identity, "fixture_id": old["fixture_id"],
                                   "fixture_record_id": old["record_id"]}
            after_old_creation = datetime.now(BEIJING).isoformat()
            past_block = require_error(lambda: calculate_runtime(root, linked, historical_identity, source,
                as_of=after_old_creation), "direction_current_fixture_invalid")
            # A future target date earlier than the trained cutoff is also rejected.
            altered = deepcopy(route)
            altered["season"] = "2025"
            with patch("domain.direction_runtime.resolve_route",
                       return_value=(altered, model, registered_model(root, route["training_candidate"], league)[1])):
                cutoff = require_error(lambda: calculate_runtime(root, linked, identity, source,
                    as_of=calculation_clock), "direction_model_training_cutoff_conflict")
            # Exercise the actual EnhancedPredictor method and prove its early
            # route owns execution, before any legacy inference can run.
            from enhanced_prediction_workflow import EnhancedPredictor
            predictor = EnhancedPredictor.__new__(EnhancedPredictor)
            predictor.base_dir = str(root)
            predictor.live_refresh_service = Mock()
            day = parse_time(target["kickoff"]).astimezone(BEIJING).date().isoformat()
            predictor.live_refresh_service.prepare_prediction_inputs.return_value = {
                "match_date": day, "analysis_context": {}, "current_odds": {},
                "realtime": {}, "cache_params": {}}
            sentinel = {"audit": "selected_trained_route"}
            with patch("domain.direction_runtime.direction_prediction_result", return_value=sentinel) as routed:
                returned = predictor.predict_match(fixture["home_team"], fixture["away_team"], league,
                    match_date=day, match_time="23:00")
                if returned != sentinel or routed.call_args.args[1] != linked:
                    raise ValueError("audit_formal_predictor_route_mismatch")
            # The real routed result must block missing markets before any source request.
            from domain.direction_runtime import direction_prediction_result
            with patch("domain.direction_runtime.refresh_history") as refresh:
                blocked = direction_prediction_result(root, linked, identity, league=league, match_date=day,
                    current_odds={}, home_team=fixture["home_team"], away_team=fixture["away_team"],
                    match_time="23:00", realtime={}, analysis_context={})
                if (not blocked["prediction_blocked"] or refresh.called
                        or blocked.get("blocked_shadow_prediction")
                        or blocked.get("final_probabilities")):
                    raise ValueError("audit_missing_market_gate_failed")
            # Controlled market fields exercise plumbing only inside the
            # disposable ledger. They are never counted as real market evidence.
            market = {"match_id": "audit:" + league, "league_code": league, "match_date": day,
                      "home_team": fixture["home_team"], "away_team": fixture["away_team"],
                      "identity_verified": True, "captured_at": datetime.now(BEIJING).isoformat(),
                      "欧赔": {"final": {"home": 2.1, "draw": 3.2, "away": 3.5}},
                      "亚值": {"final": {"handicap_value": -.25, "home_water": .9, "away_water": .95}},
                      "大小球": {"final": {"line": 2.5, "over": .9, "under": .95}}}
            local_time = parse_time(target["kickoff"]).astimezone(BEIJING).strftime("%H:%M:%S")
            arguments = dict(league=league, match_date=day, home_team=fixture["home_team"],
                             away_team=fixture["away_team"], match_time=local_time,
                             realtime={"okooo": {"refreshed": True}}, analysis_context={})
            with patch("domain.direction_runtime.refresh_history", return_value=source):
                executed = direction_prediction_result(root, linked, identity, current_odds=market, **arguments)
                if (executed["trained_model_status"] != "EXECUTED_CANDIDATE"
                        or not executed.get("direction_inference_receipt")
                        or executed["blocked_reason"] != "direction_model_not_accepted"
                        or not executed["prediction_blocked"] or executed["final_probabilities"]):
                    raise ValueError("audit_full_runtime_receipt_failed:" + str(executed.get("manifest_gate")))
                from domain.publication import public_prediction
                public = public_prediction(executed)
                if (public["trained_model_status"] != "EXECUTED_CANDIDATE"
                        or "blocked_shadow_prediction" in public or "final_probabilities" in public):
                    raise ValueError("audit_public_projection_leaked_candidate")
                from domain.direction_runtime import resolve_direction_receipt
                original_receipt = isolated.get_record(
                    executed["direction_inference_receipt"]["record_id"])
                altered_receipt = deepcopy(original_receipt["payload"])
                altered_receipt["calculated"]["probabilities"][0] += .01
                bad_receipt = isolated.append("direction_inference_receipt", original_receipt["entity"],
                                             altered_receipt)
                require_error(lambda: resolve_direction_receipt(root, reference(bad_receipt)),
                              "direction_runtime_receipt_recomputation_failed")
                with patch("domain.direction_runtime.execution_fingerprint", return_value={}):
                    require_error(lambda: resolve_direction_receipt(root,
                        executed["direction_inference_receipt"]), "direction_runtime_receipt_invalid")
                stale = {**market, "captured_at": (parse_time(clock)-timedelta(days=2)).isoformat()}
                stale_result = direction_prediction_result(root, linked, identity, current_odds=stale, **arguments)
                if "market_capture_stale" not in stale_result["manifest_gate"]["errors"]:
                    raise ValueError("audit_stale_market_not_blocked")
                mismatch = {**market, "match_id": "audit:other-fixture"}
                mismatched = direction_prediction_result(root, linked, identity,
                                                         current_odds=mismatch, **arguments)
                if "direction_market_fixture_binding_conflict" not in mismatched["manifest_gate"]["errors"]:
                    raise ValueError("audit_market_identity_not_blocked")
            with patch("domain.direction_runtime.refresh_history") as refresh:
                unrefreshed = direction_prediction_result(root, linked, identity, current_odds=market,
                    **{**arguments, "realtime": {"okooo": {"refreshed": False}}})
                if refresh.called or unrefreshed["trained_model_status"] != "EXECUTION_BLOCKED":
                    raise ValueError("audit_unrefreshed_market_not_blocked")
            report["leagues"][league] = {
                "training_rows": len(model["training_ids"]), "mapped_teams": len(route["team_ids"]),
                "route": linked, "online_feature_count": len(actual["features"]["direction_features"]),
                "maximum_dependency_date": actual["features"]["maximum_dependency_date"],
                "target_date": actual["target"]["date"], "probability_error": error,
                "formal_predictor_route_verified": True, "missing_market_block_verified": True,
                "isolated_full_receipt_verified": True, "candidate_public_projection_verified": True,
                "receipt_numeric_tampering_and_code_drift_block_verified": True,
                "stale_and_mismatched_market_block_verified": True, "forced_refresh_gate_verified": True,
                "failure_probes": [bad_hash, unavailable, past_block, cutoff]}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = audit(args.training_dir)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
