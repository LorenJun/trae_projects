"""按四项清单复核xG冲突的独立7m赛程；保留原字节，不自动拼盘或改历史队列。"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from collectors.aliasing import load_team_alias_map, normalize_team_name
from domain.source_capture import load_source_response
from result_manager import ResultManager
from storage.revisions import RevisionRepository
from update_five_leagues_schedule_times import LEAGUE_CONFIG, parse_js_array, parse_time_value


def audit(base_dir, bindings, sources, output):
    bindings = json.loads(Path(bindings).read_text())
    refs = {row["entity"]: row.get("reference") for row in json.loads(Path(sources).read_text())["rows"]}
    output = Path(output)
    repository, manager = RevisionRepository(base_dir), ResultManager(str(base_dir))
    aliases = load_team_alias_map(str(base_dir))
    sot = list(manager._iter_teams_rows())
    records, observations = [], {}
    for item in bindings["rows"]:
        conflicts = (item.get("identity_audit") or {}).get("conflicts") or []
        if not conflicts:
            continue
        league = item["league"]
        canonical = lambda name: normalize_team_name(league, name, aliases)
        url = LEAGUE_CONFIG[league]["source_url"].replace("index.shtml", "fixture.js")
        try:
            response = requests.get(url, timeout=30)
            captured = datetime.now(timezone.utc).isoformat()
            raw_path = output.parent / (league + "_source_conflicts_fixture.js")
            raw_path.write_bytes(response.content)
            observations[league] = {"url": url, "raw_file": str(raw_path),
                "raw_sha256": hashlib.sha256(response.content).hexdigest(),
                "first_seen_at": captured, "http_status": response.status_code}
            response.raise_for_status()
            names = ("Run_Arr", "Time_Arr", "Scores_Arr", "TeamA_Arr", "TeamB_Arr", "Stat_Arr")
            arrays = [parse_js_array(response.text, name) for name in names]
            if len({len(array) for array in arrays}) != 1:
                raise ValueError("source_array_layout_mismatch")
            source_rows = []
            for values in zip(*arrays):
                round_no, native_time, score, home, away, state = values
                day, clock = parse_time_value(native_time)
                source_rows.append({"date": day, "time": clock, "home": canonical(home),
                    "away": canonical(away), "score_text": score, "native_status": state,
                    "round": round_no})
            observations[league] = {"url": url, "raw_file": str(raw_path),
                "raw_sha256": hashlib.sha256(response.content).hexdigest(),
                "first_seen_at": captured, "records": len(source_rows)}
        except Exception as exc:
            source_rows = []
            observations[league] = {**observations.get(league, {}), "url": url,
                                    "error_type": type(exc).__name__}
        raw, _ = load_source_response(repository, refs[item["entity"]])
        understat = json.loads(raw)
        for conflict in conflicts:
            native = [row for row in understat.get("dates", [])
                      if str(row.get("id")) == str(conflict["source_id"])]
            candidates = [row for row in sot if row["league"] == league
                          and {canonical(row["home_team"]), canonical(row["away_team"])}
                          == {conflict["home"], conflict["away"]}]
            candidates = [{key: row.get(key) for key in
                ("match_date", "match_time", "home_team", "away_team", "score_text")} for row in candidates]
            independent = [row for row in source_rows
                          if {row["home"], row["away"]} == {conflict["home"], conflict["away"]}]
            records.append({"league": league, "source_id": conflict["source_id"],
                "source_conflict": conflict, "native_datetime": [row.get("datetime") for row in native],
                "sot_candidates": candidates, "independent_source_candidates": independent,
                "checks": {
                    "match_identity": "provider_ids_not_cross_proven_keep_separate",
                    "match_status": [row["native_status"] for row in independent],
                    "schedule_time": "candidate_times_recorded_no_automatic_historical_date_change",
                    "page_layout": "six_arrays_consistent" if source_rows else "source_fetch_or_layout_failed"},
                "action": "keep_quarantined_pending_provider_identity_and_time_resolution",
                "retry_count": 0, "model_or_sot_updated": False})
    report = {"checked_at": datetime.now(timezone.utc).isoformat(), "observations": observations,
              "records": records, "historical_queue_overwritten": False, "model_qualification_granted": False}
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return {"records": len(records), "leagues": list(observations)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.base_dir, args.bindings, args.sources, args.output), ensure_ascii=False))
