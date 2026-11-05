#!/usr/bin/env python3
"""澳客赛程/赛事/球队主响应与 Understat 独立核验；只追加证据，不发布预测。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domain.native_qualification import (COMPETITIONS, record_native_identity,
    verify_native_identity, record_native_leaf)
from domain.native_source_facts import parse_native_document
from domain.prediction_evidence import parse_time
from domain.source_capture import (capture_okooo_page, capture_dongqiudi_team_page,
    load_source_response, decode_source_document, capture_wikidata_name_entity)
from storage.fixtures import FixtureRepository
from storage.revisions import RevisionRepository


def capture_case(base_dir, *, understat_reference, understat_event_id, schedule_url,
                 match_id, translation_team_ids=None, historical=False, name_entity_ids=None,
                 translation_sources=None, source_capturer=None):
    """逐响应网络采集；任一身份/时间冲突保留失败记录，绝不拼接或倒签。"""
    repository = RevisionRepository(base_dir)
    report = {"schema": "okooo_cross_source_capture_v1", "status": "BLOCKED",
        "understat_source": understat_reference, "understat_event_id": str(understat_event_id),
        "okooo_match_id": str(match_id), "schedule_url": schedule_url,
        "captures": {}, "prediction_created": False, "model_qualified": False,
        "historical_availability_granted": False,
        "identity_checks": {"match_identity": "pending", "match_status": "pending",
                            "schedule_time": "pending", "page_layout": "pending"}}
    try:
        collect = source_capturer or capture_okooo_page
        if translation_sources is not None and translation_team_ids is not None:
            raise ValueError("okooo_translation_inputs_conflict")
        raw, metadata = load_source_response(repository, understat_reference)
        facts, errors = parse_native_document(decode_source_document(raw, metadata), metadata)
        selected = [fact for fact in facts if fact["native_event_id"] == str(understat_event_id)]
        if metadata["provider"] != "understat" or errors or len(selected) != 1:
            raise ValueError("okooo_understat_identity_ambiguous")
        native = selected[0]
        league = next(key for key, value in COMPETITIONS.items()
                      if value[0] == native["native_competition"])
        year = native["native_season"]
        fixture = {"fixture_id": f"{league}:understat:{understat_event_id}", "league": league,
            "season": year + "-" + str(int(year) + 1)[-2:],
            "home_team": native["teams"]["home"]["source_name"],
            "away_team": native["teams"]["away"]["source_name"],
            "kickoff": native["kickoff"], "status": native["status"]}
        report["fixture"] = fixture
        if (historical and native["status"] != "finished") or (
                not historical and (native["status"] != "scheduled"
                    or parse_time(datetime.now(timezone.utc).isoformat()) >= parse_time(native["kickoff"]))):
            raise ValueError("okooo_capture_target_status_or_cutoff_invalid")
        schedule = collect(base_dir, schedule_url)
        report["captures"]["schedule"] = schedule
        report["identity_checks"]["page_layout"] = "schedule_fixed_native_dom_verified"
        selected = [fact for fact in schedule["document"]["fixtures"] if fact["id"] == str(match_id)]
        if len(selected) != 1:
            raise ValueError("okooo_match_id_missing_or_ambiguous_in_schedule")
        other = selected[0]
        report["okooo_fixture"] = other
        report["missing_fields"] = other["missing"]
        report["identity_checks"]["match_identity"] = "schedule_match_id_found_header_pending"
        report["identity_checks"]["match_status"] = "schedule:" + other["status"]
        report["identity_checks"]["schedule_time"] = (
            "precise_kickoff_missing" if not other["kickoff"] else
            "exact_utc_agreement" if parse_time(other["kickoff"]) == parse_time(native["kickoff"])
            else "cross_source_kickoff_conflict")
        header = collect(base_dir, "https://m.okooo.com/match/history.php?MatchID=" + str(match_id))
        report["captures"]["match"] = header
        if other["teams"] != header["document"]["teams"]:
            raise ValueError("okooo_schedule_header_team_conflict")
        report["identity_checks"]["match_identity"] = "native_match_and_team_ids_consistent"
        if other["status"] != header["document"]["status"] or other["status"] != native["status"]:
            raise ValueError("okooo_schedule_header_status_conflict")
        report["identity_checks"]["match_status"] = other["status"]
        report["identity_checks"]["page_layout"] = "fixed_native_dom_verified"
        report["missing_fields"] = other["missing"]
        if not other["kickoff"]:
            report["identity_checks"]["schedule_time"] = "precise_kickoff_missing"
            raise ValueError("native_mapping_precise_kickoff_missing")
        if parse_time(other["kickoff"]) != parse_time(native["kickoff"]):
            report["identity_checks"]["schedule_time"] = "cross_source_kickoff_conflict"
            raise ValueError("native_mapping_kickoff_conflict")
        report["identity_checks"]["schedule_time"] = "exact_utc_agreement"
        teams = {}
        for side in ("home", "away"):
            capture = collect(base_dir,
                "https://m.okooo.com/team/f" + other["teams"][side]["team_id"] + "/")
            report["captures"][side + "_team"] = capture
            teams[side] = capture["source_response"]
        translations = dict(translation_sources or {})
        if translation_sources is not None:
            if set(translations) != {"home", "away"}:
                raise ValueError("okooo_translation_references_invalid")
            for side, source in translations.items():
                raw, metadata = load_source_response(repository, source)
                document = decode_source_document(raw, metadata)
                if document.get("schema") != "dongqiudi_native_team_translation_v1":
                    raise ValueError("okooo_translation_document_invalid")
                fixture[side + "_team"] = document["chinese_name"]
            report["reused_translation_sources"] = translations
        if translation_team_ids is not None:
            if not isinstance(translation_team_ids, dict) or set(translation_team_ids) != {"home", "away"}:
                raise ValueError("okooo_translation_team_ids_invalid")
            for side, team_id in translation_team_ids.items():
                capture = capture_dongqiudi_team_page(base_dir, team_id)
                report["captures"][side + "_translation"] = capture
                translations[side] = capture["source_response"]
                fixture[side + "_team"] = capture["translation"]["chinese_name"]
        names = {}
        if name_entity_ids is not None:
            if (not isinstance(name_entity_ids, dict) or not name_entity_ids
                    or not set(name_entity_ids) <= {"home", "away"}):
                raise ValueError("okooo_name_entity_ids_invalid")
            for side, entity_id in name_entity_ids.items():
                capture = capture_wikidata_name_entity(base_dir, entity_id)
                report["captures"][side + "_name_registry"] = capture
                names[side] = capture["source_response"]
        options = {"team_sources": teams, "translation_sources": translations or None,
                   "name_sources": names or None}
        if not historical and datetime.now(timezone.utc) >= parse_time(fixture["kickoff"]):
            raise ValueError("okooo_capture_started_during_capture")
        identity = record_native_identity(repository, fixture,
            source_response=schedule["source_response"], provider_id=match_id,
            corroborating_source=understat_reference, corroborating_event_id=understat_event_id,
            **options)
        checked = verify_native_identity(repository, identity, fixture,
                                         before=datetime.now(timezone.utc).isoformat())
        report.update(identity_reference=identity, alias_binding=checked["alias_binding"],
                      bindings=checked["bindings"], cross_source_identity_verified=True)
        if historical:
            # Each leaf must independently prove normaltime; current mobile
            # finished rows lack precise time and cannot reach this path.
            report["result_leaf"] = record_native_leaf(repository, identity, kind="result_evidence")
            xg_identity = record_native_identity(repository, fixture,
                source_response=understat_reference, provider_id=understat_event_id,
                corroborating_source=schedule["source_response"], corroborating_event_id=match_id,
                **options)
            report["xg_leaf"] = record_native_leaf(repository, xg_identity, kind="xg_evidence")
        else:
            report["fixture_reference"] = FixtureRepository(base_dir).revise(
                fixture, provider="okooo", provider_id=str(match_id),
                evidence_id=identity["record_id"], now=datetime.now(timezone.utc).isoformat(),
                key=identity["record_id"])
            closure = {ref["record_id"]: ref for ref in checked["bindings"]}
            for capture in report["captures"].values():
                source = capture["source_response"]
                _, metadata = load_source_response(repository, source)
                for ref in (source, metadata["body_object"]):
                    closure[ref["record_id"]] = ref
            closure[report["fixture_reference"]["record_id"]] = report["fixture_reference"]
            report["freeze_bindings"] = list(closure.values())
            if any(parse_time(repository.get_record(ref["record_id"])["recorded_at"]) >=
                   parse_time(fixture["kickoff"]) for ref in report["freeze_bindings"]):
                raise ValueError("okooo_prematch_freeze_closure_cutoff_invalid")
            if datetime.now(timezone.utc) >= parse_time(fixture["kickoff"]):
                raise ValueError("okooo_capture_started_during_freeze")
            report["prematch_capture_verified"] = True
            report["freeze_reference"] = repository.append(
                "prematch_evidence_freeze", fixture["fixture_id"],
                {**report, "status": "IDENTITY_QUALIFIED"})
        report["status"] = "IDENTITY_QUALIFIED"
    except Exception as exc:
        report.update(error=type(exc).__name__ + ":" + str(exc),
                      failed_source_reference=getattr(exc, "source_reference", None),
                      retry_count=0, retry_automatically=False)
    report["recorded_at"] = datetime.now(timezone.utc).isoformat()
    ref = repository.append("native_capture_audit", "okooo:" + str(match_id), report)
    return {**report, "audit_reference": ref}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--understat-reference", type=Path, required=True)
    parser.add_argument("--understat-event-id", required=True)
    parser.add_argument("--schedule-url", required=True)
    parser.add_argument("--match-id", required=True)
    parser.add_argument("--historical", action="store_true")
    parser.add_argument("--home-translation-team-id")
    parser.add_argument("--away-translation-team-id")
    parser.add_argument("--translation-references", type=Path,
                        help="既有已入账的home/away原文引用；消费端重新核验，不倒签")
    parser.add_argument("--home-name-entity-id")
    parser.add_argument("--away-name-entity-id")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if bool(args.home_translation_team_id) != bool(args.away_translation_team_id):
        parser.error("both translation team IDs are required")
    if args.translation_references and args.home_translation_team_id:
        parser.error("translation references and new translation IDs are mutually exclusive")
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("output must be new with an existing parent directory")
    report = capture_case(args.base_dir,
        understat_reference=json.loads(args.understat_reference.read_text()),
        understat_event_id=args.understat_event_id, schedule_url=args.schedule_url,
        match_id=args.match_id, historical=args.historical, translation_team_ids=(
            {"home": args.home_translation_team_id, "away": args.away_translation_team_id}
            if args.home_translation_team_id else None),
        translation_sources=(json.loads(args.translation_references.read_text())
                             if args.translation_references else None),
        name_entity_ids=({side: value for side, value in (
            ("home", args.home_name_entity_id), ("away", args.away_name_entity_id)) if value} or None))
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"status": report["status"], "error": report.get("error"),
                      "audit_reference": report["audit_reference"]}, ensure_ascii=False))
    return 0 if report["status"] == "IDENTITY_QUALIFIED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
