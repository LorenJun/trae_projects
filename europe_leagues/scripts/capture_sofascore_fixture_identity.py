#!/usr/bin/env python3
"""官网赛事原文与 Understat 双源身份闭环；只追加证据，不输出预测。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domain.native_qualification import (COMPETITIONS, record_native_identity, verify_native_identity,
                                         record_native_leaf, verify_native_leaf)
from domain.native_source_facts import parse_native_document, load_native_source_batch
from domain.prediction_evidence import BEIJING, parse_time
from domain.source_capture import (capture_sofascore_event_page, decode_source_document,
                                   load_source_response, capture_dongqiudi_team_page)
from storage.fixtures import FixtureRepository
from storage.revisions import RevisionRepository


def capture_history_case(base_dir, *, understat_reference, understat_event_id, source_url, event_id):
    """实际完赛原文追加为本次可用叶；不授予过去预测时点资格。"""
    repository = RevisionRepository(base_dir)
    raw, metadata = load_source_response(repository, understat_reference)
    facts, errors = parse_native_document(decode_source_document(raw, metadata), metadata)
    selected = [fact for fact in facts if fact["native_event_id"] == str(understat_event_id)]
    if metadata["provider"] != "understat" or errors or len(selected) != 1:
        raise ValueError("history_understat_identity_ambiguous")
    native = selected[0]
    if native["status"] != "finished":
        raise ValueError("history_source_not_finished")
    league = next(key for key, value in COMPETITIONS.items()
                  if value[0] == native["native_competition"])
    year = native["native_season"]
    fixture = {"fixture_id": f"{league}:understat:{understat_event_id}", "league": league,
        "season": year + "-" + str(int(year) + 1)[-2:],
        "home_team": native["teams"]["home"]["source_name"],
        "away_team": native["teams"]["away"]["source_name"],
        "kickoff": native["kickoff"], "status": "finished"}
    captured = capture_sofascore_event_page(base_dir, source_url, event_id)
    batch = load_native_source_batch(repository, captured["native_batch"])
    if batch["status"] != "PARSED" or batch["parsed_rows"] != 1:
        raise ValueError("history_sofascore_native_batch_invalid")
    leaves, identities = {}, {}
    for kind in ("xg_evidence", "result_evidence"):
        primary, secondary, primary_id, secondary_id = (
            (understat_reference, captured["source_response"], understat_event_id, event_id)
            if kind == "xg_evidence" else
            (captured["source_response"], understat_reference, event_id, understat_event_id))
        identity = record_native_identity(repository, fixture, source_response=primary,
            provider_id=primary_id, corroborating_source=secondary, corroborating_event_id=secondary_id)
        leaf = record_native_leaf(repository, identity, kind=kind)
        verify_native_leaf(repository, repository.get_record(leaf["record_id"]),
                           as_of=datetime.now(timezone.utc).isoformat())
        identities[kind], leaves[kind] = identity, leaf
    checked = verify_native_identity(repository, identities["xg_evidence"], fixture,
                                     before=datetime.now(timezone.utc).isoformat())
    report = {"schema": "historical_native_identity_case_v1", "fixture": fixture, **captured,
        "understat_source": understat_reference, "identities": identities, "leaves": leaves,
        "alias_binding": checked["alias_binding"], "cross_source_identity_verified": True,
        "available_from": datetime.now(timezone.utc).isoformat(),
        "historical_availability_granted": False, "prediction_created": False,
        "model_qualified": False}
    freeze = repository.append("historical_evidence_freeze", fixture["fixture_id"], report)
    return {**report, "freeze_reference": freeze}


def capture_case(base_dir, *, understat_reference, understat_event_id, source_url, event_id,
                 translation_team_ids=None):
    if translation_team_ids is not None and (
            not isinstance(translation_team_ids, dict) or set(translation_team_ids) != {"home", "away"}):
        raise ValueError("prematch_translation_team_ids_invalid")
    repository = RevisionRepository(base_dir)
    raw, metadata = load_source_response(repository, understat_reference)
    facts, errors = parse_native_document(decode_source_document(raw, metadata), metadata)
    selected = [fact for fact in facts if fact["native_event_id"] == str(understat_event_id)]
    if metadata["provider"] != "understat" or errors or len(selected) != 1:
        raise ValueError("prematch_understat_identity_ambiguous")
    native = selected[0]
    now = datetime.now(timezone.utc).isoformat()
    if native["status"] != "scheduled" or parse_time(now) >= parse_time(native["kickoff"]):
        raise ValueError("prematch_already_started_or_status_invalid")
    league = next(key for key, value in COMPETITIONS.items()
                  if value[0] == native["native_competition"])
    year = native["native_season"]
    fixture = {"fixture_id": f"{league}:understat:{understat_event_id}", "league": league,
        "season": year + "-" + str(int(year) + 1)[-2:],
        "home_team": native["teams"]["home"]["source_name"],
        "away_team": native["teams"]["away"]["source_name"],
        "kickoff": native["kickoff"], "status": "scheduled"}
    captured = capture_sofascore_event_page(base_dir, source_url, event_id)
    batch = load_native_source_batch(repository, captured["native_batch"])
    if batch["status"] != "PARSED" or batch["parsed_rows"] != 1:
        raise ValueError("prematch_sofascore_native_batch_invalid")
    translations = {}
    for side, team_id in (translation_team_ids or {}).items():
        translations[side] = capture_dongqiudi_team_page(base_dir, team_id)
        fixture[side + "_team"] = translations[side]["translation"]["chinese_name"]
    now = datetime.now(timezone.utc).isoformat()
    if parse_time(now) >= parse_time(fixture["kickoff"]):
        raise ValueError("prematch_started_during_capture")
    identity = record_native_identity(repository, fixture, source_response=understat_reference,
        provider_id=understat_event_id, corroborating_source=captured["source_response"],
        corroborating_event_id=event_id,
        translation_sources=({side: item["source_response"] for side, item in translations.items()}
                             if translations else None))
    checked = verify_native_identity(repository, identity, fixture,
                                     before=datetime.now(timezone.utc).isoformat())
    if checked["corroborating_fact"]["status"] != "notstarted":
        raise ValueError("prematch_sofascore_status_invalid")
    now = datetime.now(timezone.utc).isoformat()
    revision = FixtureRepository(base_dir).revise(fixture, provider="understat",
        provider_id=str(understat_event_id), evidence_id=identity["record_id"], now=now,
        key=identity["record_id"])
    _, sofa_metadata = load_source_response(repository, captured["source_response"])
    report = {"schema": "prematch_native_identity_case_v2", "fixture": fixture,
        "kickoff_beijing": parse_time(fixture["kickoff"]).astimezone(BEIJING).isoformat(),
        "identity_reference": identity, "fixture_reference": revision,
        "source_response": understat_reference, **captured,
        "source_hashes": {"understat": metadata["raw_sha256"],
                          "sofascore": sofa_metadata["raw_sha256"]},
        "source_observed_at": {"understat": metadata["first_seen_at"],
                              "sofascore": sofa_metadata["first_seen_at"]},
        "alias_binding": checked["alias_binding"], "bindings": checked["bindings"],
        "prematch_capture_verified": True, "cross_source_identity_verified": True,
        "source_published_at_proven": False, "historical_availability_granted": False,
        "chinese_alias_qualified": bool(translations), "translation_evidence": translations,
        "model_qualified": False,
        "api_403_resolved": False, "recovery": "official_ssr_event_document",
        "prediction_created": False, "recorded_at": datetime.now(timezone.utc).isoformat()}
    freeze = repository.append("prematch_evidence_freeze", fixture["fixture_id"], report)
    return {**report, "freeze_reference": freeze}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--understat-reference", type=Path, required=True,
                        help="包含 record_id 和 payload_hash 的已有网络响应引用 JSON")
    parser.add_argument("--understat-event-id", required=True)
    parser.add_argument("--url", required=True, help="官网赛事 URL，包含 #id:<event_id>")
    parser.add_argument("--event-id", required=True)
    parser.add_argument("--historical", action="store_true",
                        help="完赛双源核验并追加本次可用的赛果/xG证据；不倒签历史可用时间")
    parser.add_argument("--home-translation-team-id", help="懂球帝原生主队 ID；两队必须一起指定")
    parser.add_argument("--away-translation-team-id", help="懂球帝原生客队 ID")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if bool(args.home_translation_team_id) != bool(args.away_translation_team_id):
        parser.error("both translation team IDs are required")
    if args.historical and args.home_translation_team_id:
        parser.error("historical capture uses native source names")
    if args.output.exists():
        raise ValueError("prematch_output_already_exists")
    reference = json.loads(args.understat_reference.read_text())
    options = dict(base_dir=args.base_dir, understat_reference=reference,
        understat_event_id=args.understat_event_id, source_url=args.url, event_id=args.event_id)
    if args.historical:
        report = capture_history_case(**options)
    else:
        report = capture_case(**options, translation_team_ids=(
            {"home": args.home_translation_team_id, "away": args.away_translation_team_id}
            if args.home_translation_team_id else None))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
