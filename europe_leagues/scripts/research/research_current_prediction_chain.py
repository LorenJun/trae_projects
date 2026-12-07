#!/usr/bin/env python3
"""Read current routes and receipt policy coverage; optionally replay a live result."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE))

from domain import league_trial_activation as activation
from domain import league_trial_delivery as trial
from domain import paired_odds_trial as overlay
from domain import totals_experience
from domain.prediction_evidence import parse_time
from storage.revisions import RevisionRepository
from domain.prediction_evidence import BEIJING


def validation_status(base_dir, health, repository):
    """Score saved candidate choices per authorization, with strict day separation."""
    from domain.nightly_validation import KIND, review, metrics, miss_diagnostics
    from domain.prematch_increment import report as shadow_report
    from runtime.latest_accuracy import source_status
    clock = datetime.now(BEIJING)
    latest = {r["entity"]: r for r in repository.list_records(KIND)}
    cohorts, seen, exclusions = defaultdict(list), {}, Counter()
    nights = []
    for registration in latest.values():
        report = review(base_dir, registration, as_of=clock.isoformat())
        nights.append({k: report[k] for k in ("night", "schedule_n", "prediction_n",
                                            "scored_n", "status_counts")})
        for row in report["rows"]:
            refs = row.get("candidate_trial_refs") or {}
            if not refs.get("authorization"):
                exclusions["missing_valid_prediction"] += 1
                continue
            if row["match_date"] >= clock.date().isoformat():
                exclusions["target_day_or_future"] += 1
                continue
            auth = refs["authorization"]["record_id"]
            key = (row["league"], auth, row["joint_policy_schema"])
            identity = (key, row["match_id"])
            if identity in seen:
                if seen[identity] != row.get("source"):
                    raise ValueError("validation_duplicate_fixture_source_conflict")
                exclusions["duplicate_registration_member"] += 1
                continue
            seen[identity] = row.get("source")
            cohorts[key].append(row)
    output = {}
    for (league, auth, schema), rows in cohorts.items():
        output[league + ":" + auth + ":" + schema] = {
            "league": league, "authorization_record_id": auth, "joint_policy_schema": schema,
            "metrics": metrics(rows), "miss_diagnostics": miss_diagnostics(rows),
            "days": sorted({r["match_date"] for r in rows}),
            "current_authorization": auth == (health["leagues"][league].get("authorization") or {}).get("record_id"),
            "production_qualified": False}
    current = {}
    for league, route in health["leagues"].items():
        auth = (route.get("authorization") or {}).get("record_id")
        schema = (route.get("joint_projection_policy") or {}).get("schema", "legacy_absent")
        cohort = output.get(league + ":" + str(auth) + ":" + schema)
        current[league] = {"authorization": route.get("authorization"),
            "joint_policy_schema": schema,
            "effective_at": route.get("effective_at"), "delivery_ready": route["delivery_ready"],
            "scored_n": cohort["metrics"]["n"] if cohort else 0,
            "status": "MONITORING" if cohort and cohort["metrics"]["n"] else "WAITING_REAL_PREMATCH_SAMPLES"}
    from domain.nightly_validation import coverage
    return {"evaluated_at": clock.isoformat(), "before_beijing_date": clock.date().isoformat(),
            "current_by_league": current, "candidate_cohorts": output,
            "fixed_nights": nights, "exclusions": dict(exclusions),
            "shadow_information": shadow_report(base_dir),
            "latest_accuracy_source": source_status(base_dir),
            "coverage": coverage(base_dir, as_of=clock.isoformat()),
            "production_qualified": False, "accuracy_improvement_claimed": False}


def inspect(base_dir=BASE, *, result=None, validation=False):
    """Keep original as-of and policy; never make historical inputs prospective."""
    health = activation.status(base_dir)
    repository = RevisionRepository(base_dir)
    counts = Counter()
    layers = Counter()
    joint_versions = Counter()
    for row in repository.list_records("paired_odds_inference_receipt"):
        body = row["payload"]
        rules = body.get("totals_experience_policy")
        layers["frozen_totals_policy" if rules else "legacy_without_totals_policy"] += 1
        if not rules:
            counts["totals_policy_absent"] += 1
        elif parse_time(body["as_of"]) < parse_time(rules["effective_at"]):
            counts["before_totals_policy_activation"] += 1
        else:
            counts["at_or_after_totals_policy_activation"] += 1
        layers["frozen_joint_policy" if body.get("joint_projection_policy")
               else "legacy_without_joint_policy"] += 1
        joint_versions[(body.get("joint_projection_policy") or {}).get("schema", "legacy_absent")] += 1
    paths = {path for item in health["leagues"].values()
             for path in (repository.get_record(item["authorization"]["record_id"])
                          ["payload"].get("dependencies", {}) if item.get("authorization") else {})}
    report = {
        "schema": "current_prediction_chain_inspection_v1",
        "mode": "read_only_current_routes_and_immutable_receipt_coverage",
        "candidate_delivery": health, "source_hashes": {p: trial.score.sha(p) for p in sorted(paths)},
        "current_joint_schema": overlay.JOINT_SCHEMA,
        "receipt_joint_versions": dict(joint_versions),
        "active_joint_versions": {
            league: (repository.get_record(item["authorization"]["record_id"])["payload"]
                     .get("joint_projection_policy") or {}).get("schema", "legacy_absent")
            for league, item in health["leagues"].items() if item.get("authorization")},
        "totals_experience_effective_at": totals_experience.policy()["effective_at"],
        "receipt_policy_coverage": dict(layers), "totals_time_coverage": dict(counts),
        "historical_accuracy_evaluated": False, "production_qualified": False,
        "historical_scope": "Frozen legacy controls keep original policies, as-of and hashes.",
    }
    if result is not None:
        # The live validator checks routes, source hashes, real markets and kickoff.
        projection = trial.project(base_dir, result)
        if projection is None:
            raise ValueError("current_candidate_result_required")
        report["live_projection"] = projection
    if validation:
        report["validation"] = validation_status(base_dir, health, repository)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", type=Path, help="Existing unexpired candidate JSON; no clock override")
    parser.add_argument("--validation", action="store_true", help="Versioned frozen scoring and current evidence gaps")
    parser.add_argument("--output", type=Path, help="Persist the read-only inspection result")
    args = parser.parse_args()
    result = inspect(result=json.loads(args.result.read_text()) if args.result else None,
                     validation=args.validation)
    if args.output:
        from storage._jsonio import atomic_write_json
        atomic_write_json(args.output, result)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
