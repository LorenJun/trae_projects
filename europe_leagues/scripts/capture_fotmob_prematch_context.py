"""Capture optional new prematch evidence; separate from formal prediction and scheduler."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from collectors.fotmob_prematch import (
    SCHEMA, AccessBlocked, Capture, load_observation, match_context, team_schedule)
from domain.fotmob_history import LEAGUES, fixtures, league_url
from domain.prediction_evidence import parse_time
from runtime.paths import current_season
from storage.revisions import digest


def run(output, leagues, per_league=1, horizon_hours=48):
    capture = Capture(output)
    result = {"schema": SCHEMA, "started_at": datetime.now(timezone.utc).isoformat(),
              "season": current_season(), "targets": [], "failures": [],
              "model_consumed": False, "probability_adjustment_applied": False,
              "production_qualified": False, "formal_prediction_generated": False,
              "sources": capture.sources}
    try:
        for league in leagues:
            try:
                data, source = capture.fetch(league_url(league, current_season().split("-")[0]))
                # Reuse the established native league parser on preserved received bytes.
                import gzip
                raw = gzip.decompress((capture.root / source["raw_file"]).read_bytes())
                rows = fixtures(raw, league, current_season().split("-")[0])
                now = datetime.now(timezone.utc)
                pending = sorted((r for r in rows if r["status"] == "scheduled"
                                  and now < parse_time(r["kickoff"]) <= now+timedelta(hours=horizon_hours)),
                                 key=lambda r: (r["kickoff"], r["native_event_id"]))[:per_league]
                if not pending:
                    result["failures"].append({"league": league, "reason": "no_upcoming_target_in_window"})
                for target in pending:
                    row = {"target": target, "league_source": source, "schedules": [],
                           "status": "partial", "errors": []}
                    result["targets"].append(row)
                    try:
                        data, match_source = capture.fetch(target["url"])
                        row["match_context"] = match_context(data, target, match_source)
                        for team in data["header"]["teams"]:
                            schedule_url = urljoin("https://www.fotmob.com", team["pageUrl"])
                            data_team, team_source = capture.fetch(schedule_url)
                            row["schedules"].append(team_schedule(
                                data_team, str(team["id"]), target, team_source))
                        row["as_of"] = datetime.now(timezone.utc).isoformat()
                        row["schedule_bundle"], row["cross_competition_load"] = load_observation(
                            row["schedules"], target, as_of=row["as_of"])
                        row["status"] = "context_captured" if row["cross_competition_load"]["available"] else "partial"
                    except AccessBlocked:
                        raise
                    except (ValueError, KeyError, TypeError) as exc:
                        row["errors"].append(str(exc))
                    print(json.dumps({"event": "context_observed", "league": league,
                                      "native_event_id": target["native_event_id"],
                                      "status": row["status"],
                                      "lineup_type": row.get("match_context", {}).get("lineup_type"),
                                      "load_available": row.get("cross_competition_load", {}).get("available", False),
                                      "errors": row["errors"]}), flush=True)
            except AccessBlocked:
                raise
            except (ValueError, KeyError, TypeError) as exc:
                result["failures"].append({"league": league, "reason": str(exc)})
    except AccessBlocked as exc:
        result["failures"].append({"reason": str(exc), "status": "access_blocked_batch_stopped"})
    finally:
        capture.session.close()
        result["frozen_at"] = datetime.now(timezone.utc).isoformat()
        result["payload_sha256"] = digest(result)
        (capture.root / "observations.json").write_text(
            json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="New, non-existing evidence directory")
    parser.add_argument("--leagues", nargs="+", choices=list(LEAGUES), default=list(LEAGUES))
    parser.add_argument("--per-league", type=int, default=1)
    parser.add_argument("--horizon-hours", type=int, default=48)
    args = parser.parse_args()
    if not 1 <= args.per_league <= 10 or not 1 <= args.horizon_hours <= 168:
        parser.error("per-league must be 1..10; horizon-hours must be 1..168")
    result = run(args.output, args.leagues, args.per_league, args.horizon_hours)
    print(json.dumps({"output": args.output, "targets": len(result["targets"]),
                      "failures": result["failures"], "production_qualified": False}, ensure_ascii=False))
