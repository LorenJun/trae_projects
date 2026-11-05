"""Read-only production coverage; native observations never grant feature qualification."""
from collections import Counter
from datetime import datetime, timezone
import json
import sqlite3

from domain.evidence_dependencies import feature_dependency_gate
from domain.evidence_records import evidence_eligible
from domain.feature_transforms import RATE_SPECS, RATE_VERSION
from domain.native_qualification import COMPETITIONS, IDENTITY_SCHEMAS, _TransactionView, verify_native_identity
from domain.model_manifest import validate_manifest
from domain.native_source_facts import parse_native_document
from domain.prediction_evidence import BEIJING, parse_time
from domain.source_capture import load_source_response, decode_source_document
from storage.revisions import RevisionRepository, digest
from runtime.paths import current_season


def production_feature_coverage(base_dir, *, as_of=None, season=None):
    clock = parse_time(as_of) if as_of is not None else datetime.now(timezone.utc)
    if clock is None:
        raise ValueError("feature_coverage_clock_invalid")
    cutoff = clock.astimezone(BEIJING).date().isoformat()
    season = season or current_season()
    leagues = {league: {
        "source_snapshots": [], "observed_native_fixtures": 0,
        "observed_finished_before_cutoff": 0, "qualified_xg_leaves": 0,
        "qualified_result_leaves": 0, "qualified_native_features": 0,
        "qualified_relative_rates": {name: 0 for name in RATE_SPECS},
        "rejected_feature_records": 0, "leaf_rejection_reasons": {},
        "feature_rejection_reasons": {}, "native_team_names": [],
        "qualified_cross_source_identities": 0, "qualified_chinese_identities": 0,
        "identity_rejection_reasons": {}, "identity_evidence": [],
        "production_ready": False,
        "remaining_requirements": [
            "qualified_target_fixture_and_cross_source_identity",
            "evidence_backed_canonical_names_or_aliases",
            "all_captured_window_xg_leaves_and_league_denominator",
            "confirmed_lineup_player_identity_and_availability",
            "injury_minutes_tactics_and_workload_source_receipts",
            "registered_feature_contract_and_independent_walk_forward_acceptance"],
    } for league in COMPETITIONS}
    report = {"as_of": clock.isoformat(), "cutoff_exclusive": cutoff, "leagues": leagues,
              "source_failures": [], "record_counts": {}, "ledger_writes": 0,
              "network_requests": 0, "qualification_granted": False,
              "coverage_scope": "recorded_source_observations_and_recomputed_feature_gates",
              "production_spec_version": RATE_VERSION, "season": season}
    path = RevisionRepository(base_dir).path
    if not path.is_file():
        report.update(status="NO_LEDGER", coverage_hash=digest(report))
        return report
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        connection.execute("BEGIN")
        view = _TransactionView(connection)
        counts = Counter(kind for kind, recorded_at in connection.execute(
            "SELECT kind,recorded_at FROM revisions")
            if parse_time(recorded_at) and parse_time(recorded_at) <= clock)
        sources = []
        for record_id, kind in connection.execute(
                "SELECT record_id,kind FROM revisions "
                "WHERE kind IN ('source_response','xg_evidence','result_evidence','feature_evidence') "
                "ORDER BY recorded_at,record_id").fetchall():
            row = view.get_record(record_id)
            recorded = parse_time(row["recorded_at"])
            if recorded is None or recorded > clock:
                continue
            body = row["payload"]
            ref = {"record_id": record_id, "payload_hash": row["payload_hash"]}
            if kind == "source_response":
                raw, metadata = load_source_response(view, ref)
                document, auxiliary = {}, False
                try:
                    document = decode_source_document(raw, metadata)
                    auxiliary = isinstance(document, dict) and document.get("schema") in {
                        "okooo_native_team_translation_v1", "okooo_native_match_header_v1",
                        "native_name_registry_v1"}
                    facts, errors = (([], []) if metadata["provider"] == "dongqiudi" or auxiliary else
                                     parse_native_document(document, metadata)
                                     if isinstance(document, dict) else
                                     ([], [{"reason": "native_document_schema_invalid"}]))
                except (ValueError, TypeError, KeyError, OverflowError):
                    facts, errors = [], [{"reason": "native_document_parse_failed"}]
                eligible = (metadata.get("origin") == "network" and metadata.get("verified") is True
                            and evidence_eligible(metadata, as_of=clock.isoformat()))
                source = {"reference": ref, "provider": metadata["provider"],
                          "source_entity": metadata["source_entity"],
                          "source_url": metadata["source_url"], "raw_sha256": metadata["raw_sha256"],
                          "http_status": metadata["http_status"],
                          "first_seen_at": metadata["first_seen_at"],
                          "available_at": metadata["available_at"], "parsed_rows": len(facts),
                          "source_observation_eligible": eligible, "parse_errors": errors,
                          "status": "OBSERVED_ONLY" if eligible and not errors and (
                              facts or metadata["provider"] == "dongqiudi" or auxiliary) else "UNAVAILABLE"}
                source["native_missing_fields"] = sorted({missing for fact in facts
                    for missing in fact.get("missing", [])} | set(document.get("missing", []) if isinstance(
                        document, dict) else []))
                sources.append((source, facts))
                if source["status"] == "UNAVAILABLE":
                    source["retry_automatically"] = False
                    source["failure_class"] = (
                        "access_forbidden" if metadata["http_status"] in (401, 403) else
                        "source_parse_or_capture_failure")
                    source["required_checks"] = {
                        "match_identity": "unverified_no_native_event_response",
                        "match_status": "unverified_no_native_event_response",
                        "schedule_time": "unverified_no_native_event_response",
                        "page_layout": "native_endpoint_returned_no_events"}
                    report["source_failures"].append(source)
            elif kind in ("xg_evidence", "result_evidence", "feature_evidence"):
                league = body.get("league")
                if league not in leagues:
                    continue
                item = leagues[league]
                feature_cutoff = ((body.get("parameters") or {}).get("cutoff_exclusive")
                                  if kind == "feature_evidence" else cutoff)
                gate = feature_dependency_gate(view, ref, as_of=clock.isoformat(),
                                               cutoff_date=feature_cutoff or cutoff)
                if not gate["passed"]:
                    field = "feature_rejection_reasons" if kind == "feature_evidence" else "leaf_rejection_reasons"
                    item[field] = dict(Counter(item[field]) + Counter(gate["errors"]))
                    item["rejected_feature_records"] += int(kind == "feature_evidence")
                elif kind == "feature_evidence":
                    item["qualified_native_features"] += 1
                    if body.get("transform_version") == RATE_VERSION and body.get("feature_name") in RATE_SPECS:
                        item["qualified_relative_rates"][body["feature_name"]] += 1
                else:
                    item["qualified_xg_leaves" if kind == "xg_evidence" else "qualified_result_leaves"] += 1
        report["record_counts"] = dict(counts)
        report["source_observations"] = [source for source, _ in sources]
        # Repeated snapshots do not inflate the observed fixture denominator.
        # The newest recorded snapshot remains visible even if it failed.
        for league, (competition, _) in COMPETITIONS.items():
            item = leagues[league]
            matching = [(source, facts) for source, facts in sources if source["provider"] == "understat"
                        and source["source_entity"] == competition + ":" + season[:4]]
            item["source_snapshots"] = [source for source, _ in matching]
            if matching:
                source, facts = matching[-1]
                item["latest_population_source"] = source
                item["observed_native_fixtures"] = len(facts)
                item["observed_finished_before_cutoff"] = sum(
                    fact["status"] == "finished"
                    and parse_time(fact["kickoff"]).astimezone(BEIJING).date().isoformat() < cutoff
                    for fact in facts)
                item["native_team_names"] = sorted({
                    team["source_name"] for fact in facts for team in fact["teams"].values()})
        identity_rows = connection.execute(
            "SELECT record_id FROM revisions WHERE kind='fixture_evidence'").fetchall()
        report["declared_cross_source_identities"] = sum(
            view.get_record(record_id)["payload"].get("schema") in IDENTITY_SCHEMAS
            and parse_time(view.get_record(record_id)["recorded_at"]) <= clock
            for (record_id,) in identity_rows)
        for (record_id,) in identity_rows:
            row = view.get_record(record_id)
            body = row["payload"]
            fixture = {**(body.get("fixture") or {}), "fixture_id": body.get("fixture_id")}
            league = fixture.get("league")
            if (body.get("schema") not in IDENTITY_SCHEMAS or league not in leagues
                    or parse_time(row["recorded_at"]) > clock or fixture.get("season") != season):
                continue
            ref = {"record_id": record_id, "payload_hash": row["payload_hash"]}
            try:
                checked = verify_native_identity(view, ref, fixture, before=clock.isoformat())
                item = leagues[league]
                item["qualified_cross_source_identities"] += 1
                chinese = checked["alias_binding"]["schema"] == "native_evidenced_translation_alias_v1"
                item["qualified_chinese_identities"] += int(chinese)
                item["identity_evidence"].append({
                    "reference": ref, "fixture_id": fixture["fixture_id"],
                    "providers": [checked["provider"], checked["corroborating_provider"]],
                    "chinese_alias_qualified": chinese,
                    "prematch_identity_observed": parse_time(row["recorded_at"]) <
                        parse_time(fixture["kickoff"]),
                    "model_qualified": False})
            except (ValueError, TypeError, KeyError):
                reasons = leagues[league]["identity_rejection_reasons"]
                reasons["native_identity_reverification_failed"] = reasons.get(
                    "native_identity_reverification_failed", 0) + 1
        for league, item in leagues.items():
            activations = []
            for (record_id,) in connection.execute(
                    "SELECT record_id FROM revisions WHERE kind='model_activation' AND entity=?",
                    (league,)).fetchall():
                row = view.get_record(record_id)
                if parse_time(row["recorded_at"]) <= clock:
                    activations.append(row)
            latest = max(activations, key=lambda row: row["revision"]) if activations else None
            model_gate = validate_manifest((latest or {}).get("payload"), league=league,
                as_of=clock.isoformat(), base_dir=base_dir, repository=view)
            item["admission_stages"] = {
                "cross_source_identity": {"passed": item["qualified_cross_source_identities"] > 0,
                                         "scope": "audited_records_not_all_target_fixtures"},
                "chinese_alias": {"passed": item["qualified_chinese_identities"] > 0,
                                  "scope": "audited_records_not_all_teams"},
                "relative_xg_features": {"passed": all(item["qualified_relative_rates"].values()),
                                        "scope": "coverage_only_not_target_feature_contract"},
                "model_activation": model_gate,
                "publication": {"passed": False, "reason": "target_prediction_admission_not_evaluated"},
            }
            # This aggregate audit does not have target market/lineup/prediction
            # inputs. Never promote a publication from coverage counters.
            item["production_ready"] = False
            item["identity_requirements_met_for"] = [
                proof["fixture_id"] for proof in item["identity_evidence"]
                if proof["chinese_alias_qualified"]]
            item["remaining_requirements"].extend(model_gate["errors"])
            item["remaining_requirements"].append("target_specific_market_feature_and_publication_gate")
        report["status"] = "READONLY_COVERAGE_AUDITED"
    finally:
        connection.close()
    report["coverage_hash"] = digest(report)
    return report
