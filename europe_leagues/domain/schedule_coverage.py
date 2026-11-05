"""从正式ResultManager读取全赛程；历史认证与2.0交付资格分别报告。"""
from collections import Counter
from datetime import date
from pathlib import Path
import hashlib

from domain.evaluation_governance import verify_sample
from domain.prediction_evidence import parse_time
from storage.revisions import RevisionRepository

FIVE = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")


def full_schedule_coverage(base_dir, archive, *, before_date, as_of):
    from result_manager import ResultManager
    boundary = date.fromisoformat(before_date)
    manager = ResultManager(str(base_dir))
    records = RevisionRepository(base_dir)
    all_rows = [row for row in manager._iter_teams_rows() if row["league"] in FIVE]
    sources, counts, missing, identities = {}, {}, [], {}
    unique_rows, seen_identities, duplicates = [], set(), []
    for row in all_rows:
        identity = (row["league"], row["match_date"], row["home_team"], row["away_team"])
        if identity in seen_identities:
            duplicates.append(row["match_id"])
            continue
        seen_identities.add(identity)
        unique_rows.append(row)
    for league in FIVE:
        path = Path(manager._teams_md_path(league))
        sources[league] = {"path": str(path), "exists": path.is_file(),
                          "sha256": hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None,
                          "provider_freshness_verified": False}
        rows = [row for row in unique_rows if row["league"] == league]
        past = [row for row in rows if date.fromisoformat(row["match_date"]) < boundary]
        counts[league] = {"season_schedule": len(rows), "past_schedule": len(past),
                         "confirmed_score": 0, "missing_score": 0, "unpredicted": 0,
                         "blocked": 0, "legacy_descriptive_only": 0, "v2_eligible_records": 0,
                         "v2_unqualified_fixtures": 0, "qualification_reasons": {}}
        for row in past:
            identities[row["match_id"]] = row
    archive_rows = [row for row in archive.values() if isinstance(row, dict)]
    clock = parse_time(as_of)
    publications = [record for record in records.list_records("published_prediction")
                    if clock and parse_time(record["payload"].get("published_at"))
                    and parse_time(record["payload"]["published_at"]) <= clock]
    deliveries = records.list_records("delivery_event")
    status_records = records.list_records("fixture_status_evidence")
    for local_id, fixture in identities.items():
        identity = (fixture["league"], fixture["match_date"], fixture["home_team"], fixture["away_team"])
        item = counts[fixture["league"]]
        matching = [row for row in archive_rows if (
            row.get("league") or row.get("league_code"), row.get("match_date"),
            row.get("home_team"), row.get("away_team")) == identity]
        # 发布源逐版保留，不从比分挑最佳版，也不将旧认证提升成LIVE。
        published = []
        for revision in publications:
            source = revision["payload"].get("source") or {}
            if (source.get("league_code") or source.get("league"), source.get("match_date"),
                source.get("home_team"), source.get("away_team")) == identity:
                row = {**source, "publication_record_id": revision["record_id"],
                       "published_at": revision["payload"]["published_at"], "league": fixture["league"]}
                events = [event for event in deliveries if event["payload"].get("record_id") == revision["record_id"]
                          and event["payload"].get("status") == "DELIVERED"
                          and parse_time(event["payload"].get("at"))
                          and parse_time(event["payload"]["at"]) <= clock]
                if events:
                    event = min(events, key=lambda event: parse_time(event["payload"]["at"]))
                    row.update(delivery_event_id=event["record_id"], delivered_at=event["payload"]["at"])
                published.append(row)
        if not matching and not published:
            item["unpredicted"] += 1
        item["blocked"] += int(any(row.get("prediction_blocked") for row in matching))
        item["legacy_descriptive_only"] += int(any(
            row.get("prematch_prediction") and row.get("mode") not in ("LIVE_FROZEN", "ASOF_REPLAY")
            for row in matching))
        reason_counts = Counter()
        if not published:
            reason_counts["qualified_publication_missing"] += 1
        qualified = 0
        for row in published:
            verdict = verify_sample(row, records)
            if verdict["eligible"]:
                qualified += 1
            else:
                reason_counts.update(verdict["reasons"])
        item["v2_eligible_records"] += qualified
        item["v2_unqualified_fixtures"] += int(not qualified)
        item["qualification_reasons"] = dict(Counter(item["qualification_reasons"]) + reason_counts)
        actual = manager._parse_score_to_winner(fixture["score_text"])
        if actual in ("home", "draw", "away"):
            item["confirmed_score"] += 1
        else:
            item["missing_score"] += 1
            proofs = [record for record in status_records if record["entity"] == local_id
                      and record["payload"].get("verified") is True
                      and parse_time(record["payload"].get("available_at"))
                      and parse_time(record["payload"]["available_at"]) <= clock
                      and parse_time(record["recorded_at"]) <= clock
                      and (record["payload"].get("league"), record["payload"].get("match_date"),
                           record["payload"].get("home_team"), record["payload"].get("away_team")) == identity]
            proof = proofs[-1] if proofs else None
            interrupted = bool(proof and proof["payload"].get("provider_status") == 14)
            missing.append({"match_id": local_id, "external_match_id": fixture["external_match_id"],
                            "league": fixture["league"], "home_team": fixture["home_team"],
                            "away_team": fixture["away_team"], "match_date": fixture["match_date"],
                            "match_time": fixture["match_time"], "score_text": fixture["score_text"],
                            "status": "source_reports_interrupted" if interrupted else "verification_required",
                            "source_path": fixture["source_path"],
                            "reason": "provider_status_14_no_official_score" if interrupted else
                                      "local_schedule_score_unconfirmed",
                            "status_evidence_id": (proof or {}).get("record_id"),
                            "provider_status_note": ((proof or {}).get("payload") or {}).get("memo"),
                            "required_checks": ["match_identity", "match_status", "schedule_time", "page_layout"]})
    missing_sources = [league for league, source in sources.items() if not source["exists"]]
    return {"schema_version": 1, "before_date": before_date, "as_of": as_of,
            "denominator": "current_season_ResultManager_schedule_date_exclusive",
            "sources": sources, "leagues": counts, "missing_results": missing,
            "duplicate_schedule_rows": duplicates, "missing_schedule_sources": missing_sources,
            "status": "partial" if missing or missing_sources or duplicates else "complete_local",
            "checkpoint_metrics": [],
            "checkpoint_reason": "requires_registered_frozen_evaluation_plan_and_verified_delivery",
            "provider_freshness_verified": False, "deployment_authorized": False}
