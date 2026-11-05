"""五联赛真实本地三盘的研究调用审计；不刷新/发布，不授予LIVE资格。"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from collectors.aliasing import load_team_alias_map, normalize_team_name
from collectors.odds_snapshots import OddsSnapshotRepository
from domain.inference_consumption import FUSION_ARGUMENTS, resolve_inference_consumption
from domain.market_quality import assess_full_real_market
from domain.prediction_evidence import BEIJING
from domain.publication import public_prediction
from enhanced_prediction_workflow import EnhancedPredictor
from result_manager import ResultManager
from storage.backup import file_digest
from storage.revisions import RevisionRepository

FIVE = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")


def audit(base_dir, output):
    base = Path(base_dir).resolve()
    output = Path(output)
    manager, repository = ResultManager(str(base)), RevisionRepository(base)
    facts = list(manager._iter_teams_rows())
    aliases = load_team_alias_map(str(base))
    protected = list(base.glob("*/teams_*.md")) + list(base.glob("config/*.json"))
    protected.append(base / ".okooo-scraper/runtime/prediction_archive.json")
    before = {str(path): file_digest(path) for path in protected if path.is_file()}
    source = OddsSnapshotRepository(str(base))
    cutoff = datetime.now(BEIJING).date().isoformat()
    rows = []
    predictor = EnhancedPredictor(base_dir=str(base))
    for league in FIVE:
        selected, by_date = None, {}
        for fixture in sorted((row for row in facts if row["league"] == league
                               and row["match_date"] < cutoff), key=lambda row: (
                                   row["match_date"], row["match_time"]), reverse=True):
            day = fixture["match_date"]
            if day not in by_date:
                by_date[day] = source.get_matches_from_odds_snapshots(league, day)
            for candidate in by_date[day]:
                market = candidate["current_odds"]
                if (all(normalize_team_name(league, candidate[side + "_team"], aliases)
                        == normalize_team_name(league, fixture[side + "_team"], aliases)
                        for side in ("home", "away"))
                        and str(market.get("match_id") or "").isdigit()
                        and assess_full_real_market(market)["passed"]):
                    selected = fixture, market
                    break
            if selected:
                break
        if not selected:
            rows.append({"league": league, "status": "NO_IDENTITY_MATCHED_LOCAL_THREE_MARKETS"})
            continue
        fixture, market = selected
        provider_id = str(market["match_id"])
        print(json.dumps({"phase": "research_inference", "league": league,
                          "provider_match_id": provider_id, "match_date": fixture["match_date"]}),
              flush=True)
        result = predictor.predict_match(
            home_team=fixture["home_team"], away_team=fixture["away_team"], league_code=league,
            match_date=fixture["match_date"], match_time=fixture["match_time"],
            match_id=provider_id, current_odds=market, persist=False,
            force_refresh_odds=False)
        reference = result.get("inference_consumption")
        if not reference:
            rows.append({"league": league, "status": "CONSUMPTION_RECORD_MISSING",
                         "gate": result.get("inference_consumption_gate")})
            output.write_text(json.dumps({"status": "RUNNING", "rows": rows},
                                        ensure_ascii=False, indent=2) + "\n")
            print(json.dumps(rows[-1]), flush=True)
            continue
        resolved = resolve_inference_consumption(
            repository, reference, run_id=result["run_id"], snapshot_id=result["snapshot_id"])
        payload, calls = resolved["payload"], resolved["call_boundaries"]
        public = public_prediction(result)
        frozen_market = repository.get_record(result["snapshot_id"])["payload"]["market"]
        checks = {
            "all_fusion_arguments_saved": len(resolved["arguments"]) == len(FUSION_ARGUMENTS),
            "team_identity_matches": all(
                resolved["arguments"][side + "_team"] == fixture[side + "_team"]
                for side in ("home", "away")),
            "observation_complete": payload["observation_complete"],
            "qualification_remains_false": not resolved["production_qualified"],
            "consumed_market_matches_frozen_market": calls["core_arguments"]["current_odds"] == frozen_market,
            "provider_id_matches": calls["postprocess_arguments"]["match_id"] == provider_id,
            "public_blocked": public["prediction_blocked"],
            "public_probability_absent": "final_probabilities" not in public,
            "workflow_and_terminal_boundaries_saved": all(
                isinstance(calls.get(name), dict) for name in (
                    "workflow_arguments", "joint_arguments", "risk_arguments")),
            "terminal_scopes_observed": all(name in payload["scopes"] for name in (
                "workflow_frozen_context", "workflow_feature_snapshot",
                "joint_distribution", "workflow_governance", "risk_review")),
            "loaded_project_code_observed": bool(payload.get("loaded_transforms")),
            "loaded_project_code_matches_source": not payload.get("loaded_transform_gaps"),
        }
        passed = all(checks.values())
        rows.append({"league": league, "status": "PASS" if passed else "FAIL",
                     "home_team": fixture["home_team"], "away_team": fixture["away_team"],
                     "match_id": provider_id, "application_match_id": fixture["match_id"],
                     "match_date": fixture["match_date"],
                     "run_id": result["run_id"], "snapshot_id": result["snapshot_id"],
                     "reference": reference, "argument_count": len(resolved["arguments"]),
                     "consumed_file_count": len(payload["consumed_files"]),
                     "transform_file_count": len(resolved["transforms"]),
                     "loaded_transform_count": len(payload.get("loaded_transforms") or {}),
                     "loaded_transform_gaps": payload.get("loaded_transform_gaps"),
                     "scope": payload["scopes"], "remaining_gaps": payload["uncovered_scopes"],
                     "observation_errors": payload["errors"],
                     "upstream_qualification_gaps": payload.get("upstream_qualification_gaps"),
                     "checks": checks,
                     "recorded_at": repository.get_record(reference["record_id"])["recorded_at"],
                     "run_as_of": payload["run_as_of"], "native_available_at": payload["available_at"],
                     "production_qualified": resolved["production_qualified"],
                     "public_blocked": public["prediction_blocked"], "research_only": True})
        output.write_text(json.dumps({"status": "RUNNING", "rows": rows},
                                    ensure_ascii=False, indent=2) + "\n")
        print(json.dumps({key: rows[-1][key] for key in (
            "league", "status", "argument_count", "consumed_file_count", "transform_file_count",
            "observation_errors", "production_qualified")}), flush=True)
    unchanged = all(file_digest(path) == value for path, value in before.items())
    report = {"status": "PASS" if unchanged and len(rows) == 5
              and all(row["status"] == "PASS" for row in rows) else "FAIL",
              "rows": rows, "protected_hashes": before, "protected_inputs_unchanged": unchanged,
              "fresh_prediction_performed": False, "historical_live_qualification_granted": False,
              "prediction_published": False, "note": "真实本地历史盘口研究；不用于最新预测或模型收益验收。"}
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.base_dir, args.output)
    print(json.dumps({"status": report["status"], "protected_inputs_unchanged":
                      report["protected_inputs_unchanged"]}), flush=True)
    raise SystemExit(0 if report["status"] == "PASS" else 1)
