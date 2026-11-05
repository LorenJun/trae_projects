"""复读已有实际响应并核验xG赛事身份；不重抓、不写模型或事实投影。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from collectors.aliasing import load_team_alias_map, normalize_team_name
from domain.source_capture import load_source_response
from domain.xg_data import crosscheck_fixtures
from result_manager import ResultManager
from storage.revisions import RevisionRepository
from sync_other_leagues_players_from_understat import LEAGUES


def audit(base_dir, source_report, output):
    repository = RevisionRepository(base_dir)
    aliases = load_team_alias_map(str(base_dir))
    manager = ResultManager(str(base_dir))
    fixtures = {}
    for row in manager._iter_teams_rows():
        score = manager._parse_completed_score(row["score_text"])
        if score:
            fixtures.setdefault(row["league"], []).append({
                "date": row["match_date"], "home": row["home_team"], "away": row["away_team"],
                "hg": score[0], "ag": score[1]})
    source = json.loads(Path(source_report).read_text())
    rows = []
    for item in source["rows"]:
        if item["status"] == "CAPTURED":
            raw, capture = load_source_response(repository, item["reference"])
            league = next((key for key, cfg in LEAGUES.items()
                           if cfg["understat"].casefold() == item["entity"].split(":")[0].casefold()), None)
            checked = {"provider": item["provider"], "entity": item["entity"],
                       "raw_reloaded": True, "hash_matched": capture["raw_sha256"] == item["raw_sha256"],
                       "available_at": capture["available_at"], "model_qualified": False}
            if league:
                canonical = lambda name: normalize_team_name(league, name, aliases)
                accepted, identity = crosscheck_fixtures(json.loads(raw), fixtures.get(league, []),
                                                        LEAGUES[league]["team_map"], canonical)
                checked.update(league=league, identity_audit=identity, accepted_matches=len(accepted),
                               missing_immutable_dependencies=["sot_score_revision", "alias_mapping_revision",
                                   "feature_transform_and_model_manifest_qualification"])
            rows.append(checked)
        else:
            # 旧审计未携带失败引用时，只绑定本次观察窗口内同实体的真实失败行。
            candidates = repository.history("source_response", item["provider"] + ":" + item["entity"])
            candidates = [row for row in candidates
                          if row["payload"]["first_seen_at"] >= source["started_at"]
                          and row["payload"]["first_seen_at"] <= source["finished_at"]]
            if candidates:
                ref = candidates[-1]
                raw, capture = load_source_response(repository, ref)
                rows.append({"provider": item["provider"], "entity": item["entity"], "status": "FETCH_FAILED",
                    "reference": {key: ref[key] for key in ("record_id", "payload_hash")},
                    "http_status": capture["http_status"], "raw_bytes": len(raw),
                    "raw_sha256": capture["raw_sha256"], "verified": capture["verified"],
                    "capture_error": capture["error"], "first_seen_at": capture["first_seen_at"]})
    result = {"status": "PASS" if all(row.get("hash_matched", True) for row in rows) else "FAIL",
              "checked_at": datetime.now(timezone.utc).isoformat(), "rows": rows,
              "sot_or_model_projection_written": False, "historical_live_qualification_granted": False}
    Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--source-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.base_dir, args.source_report, args.output), ensure_ascii=False))
