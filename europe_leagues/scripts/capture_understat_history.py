#!/usr/bin/env python3
"""从已捕获 Understat 原文生成单源历史叶；无需访问第二站点。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domain.historical_native import record_historical_identity, SCHEMA
from domain.native_qualification import COMPETITIONS, _source_fact, record_native_leaf, verify_native_leaf
from storage.revisions import RevisionRepository


def capture_history_case(base_dir, *, understat_reference, understat_event_id):
    repository = RevisionRepository(base_dir)
    _, metadata, native = _source_fact(
        repository, understat_reference, understat_event_id, datetime.now(timezone.utc).isoformat())
    if metadata["provider"] != "understat" or native["status"] != "finished":
        raise ValueError("history_understat_finished_source_required")
    league = next(key for key, value in COMPETITIONS.items()
                  if value[0] == native["native_competition"])
    year = native["native_season"]
    fixture = {"fixture_id": f"{league}:understat:{understat_event_id}", "league": league,
               "season": year + "-" + str(int(year) + 1)[-2:],
               "home_team": native["teams"]["home"]["source_name"],
               "away_team": native["teams"]["away"]["source_name"],
               "kickoff": native["kickoff"], "status": "finished"}
    identity = record_historical_identity(repository, fixture,
        source_response=understat_reference, provider_id=understat_event_id)
    leaves = {}
    for kind in ("xg_evidence", "result_evidence"):
        leaf = record_native_leaf(repository, identity, kind=kind)
        verify_native_leaf(repository, repository.get_record(leaf["record_id"]),
                           as_of=datetime.now(timezone.utc).isoformat())
        leaves[kind] = leaf
    report = {"schema": SCHEMA, "fixture": fixture, "understat_source": understat_reference,
              "identity": identity, "leaves": leaves, "cross_source_identity_verified": False,
              "score_period": native["score_period"], "independent_90minute_score_verified": False,
              "historical_availability_granted": False, "prediction_created": False}
    freeze = repository.append("historical_evidence_freeze", fixture["fixture_id"], report)
    return {**report, "freeze_reference": freeze}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", default=str(ROOT))
    parser.add_argument("--understat-reference", required=True, help="来源引用 JSON 文件")
    parser.add_argument("--event-id", required=True)
    args = parser.parse_args()
    report = capture_history_case(args.base_dir,
        understat_reference=json.loads(Path(args.understat_reference).read_text()),
        understat_event_id=args.event_id)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
