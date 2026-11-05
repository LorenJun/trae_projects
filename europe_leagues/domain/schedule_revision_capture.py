"""7m校时投影保留来源并撤销旧映射；不会为7m虚构澳客MatchID。"""
from collections import defaultdict
from datetime import datetime
import re
from urllib.parse import urlparse

from domain.prediction_evidence import BEIJING, parse_time
from storage.fixtures import FixtureRepository
from storage.revisions import RevisionRepository, digest


def record_schedule_projection(base_dir, *, league, original, proposed, source_matches):
    from collectors.aliasing import load_team_alias_map, normalize_team_name
    aliases = load_team_alias_map(str(base_dir))
    records, fixtures = RevisionRepository(base_dir), FixtureRepository(base_dir)
    now = datetime.now(BEIJING).isoformat()
    pattern = re.compile(r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*(\d{2}:\d{2})\s*\|"
                         r"\s*([^|]+)\s*\|\s*([^|]*)\s*\|\s*([^|]+)\s*\|", re.M)

    def rows(text):
        output = defaultdict(list)
        for day, time, home, score, away in pattern.findall(text):
            home = normalize_team_name(league, home.strip(), aliases)
            away = normalize_team_name(league, away.strip(), aliases)
            output[(home, away)].append({"kickoff": parse_time(day + "T" + time),
                                        "score": score.strip()})
        return output

    old_rows, new_rows = rows(original), rows(proposed)
    source_index = defaultdict(list)
    for source in source_matches:
        key = tuple(normalize_team_name(league, team, aliases)
                    for team in (source.home_team, source.away_team))
        source_index[key].append(source)
    current = {}
    for mapping in records.list_records("provider_mapping"):
        if mapping["payload"]["provider"] == "okooo":
            resolved = fixtures.resolve("okooo", mapping["payload"]["provider_id"], as_of=now)
            if resolved:
                current[mapping["entity"]] = resolved
    removed, added = set(old_rows) - set(new_rows), set(new_rows) - set(old_rows)
    if removed or added:
        records.append("schedule_identity_change_failure", league, {
            "league": league, "removed_identities": [list(key) for key in sorted(removed)],
            "new_identities": [list(key) for key in sorted(added)],
            "verified": False, "reason": "identity_change_requires_source_proof",
            "original_hash": digest(original), "projection_hash": digest(proposed),
            "checks": ["match_identity", "match_status", "schedule_time", "page_layout"]})
    outcomes = []
    for identity, new in new_rows.items():
        old, sources = old_rows.get(identity, []), source_index.get(identity, [])
        if len(old) != 1 or len(new) != 1 or old[0]["kickoff"] == new[0]["kickoff"]:
            continue
        source = sources[0] if len(sources) == 1 else None
        proof = getattr(source, "provenance", None) or {}
        verified = (source is not None
                    and urlparse(proof.get("source_uri", "")).hostname == "data.7m.com.cn"
                    and proof.get("raw_hash") == digest(proof.get("raw_text"))
                    and parse_time(proof.get("captured_at")) is not None
                    and parse_time(proof["captured_at"]) <= parse_time(now)
                    and parse_time(source.date + "T" + source.time) == new[0]["kickoff"])
        raw = records.append("schedule_projection_evidence", league + ":" + ":".join(identity), {
            "provider": "7m", "league": league, "home_team": identity[0], "away_team": identity[1],
            "original_kickoff": old[0]["kickoff"].isoformat(),
            "new_kickoff": new[0]["kickoff"].isoformat(), "verified": verified,
            "event_time": now, "first_seen_at": now, "available_at": now if verified else None,
            "source": proof, "projection_hash": digest(proposed)})
        matches = []
        for mapping in current.values():
            history = records.history("fixture", mapping["fixture_id"])
            eligible = [row for row in history
                        if row["revision"] == mapping["fixture_revision"]
                        and parse_time(row["recorded_at"]) <= parse_time(now)
                        and parse_time(row["payload"].get("effective_at")) <= parse_time(now)]
            prior = eligible[-1]["payload"] if eligible else {}
            if ((prior.get("league"), prior.get("home_team"), prior.get("away_team"))
                    == (league, *identity) and parse_time(prior.get("kickoff")) == old[0]["kickoff"]):
                matches.append((mapping, prior))
        reason = "mapping_missing" if not matches else "mapping_ambiguous"
        revision = None
        if verified and len(matches) == 1:
            mapping, prior = matches[0]
            revised = {**prior, "kickoff": new[0]["kickoff"].isoformat(),
                       "status": "finished" if source.finished else "scheduled"}
            reference = records.append("fixture_evidence", mapping["provider"] + ":" + mapping["provider_id"], {
                "provider": mapping["provider"], "provider_id": mapping["provider_id"],
                "fixture": revised, "verified": True, "event_time": now,
                "first_seen_at": now, "available_at": now, "source_provider": "7m",
                "source_record_id": raw["record_id"], "prior_mapping_id": matches[0][0].get("evidence_id")})
            revision = fixtures.revise(revised, provider=mapping["provider"],
                                       provider_id=mapping["provider_id"], evidence_id=reference["record_id"],
                                       now=datetime.now(BEIJING).isoformat(), key=raw["record_id"])
            reason = "revised_and_dependents_revoked"
        elif not verified:
            reason = "source_time_or_identity_unverified"
        outcome = {"identity": list(identity), "reason": reason, "reference": raw, "revision": revision,
                   "checks": ["match_identity", "match_status", "schedule_time", "page_layout"]}
        records.append("schedule_projection_audit", raw["record_id"], outcome)
        outcomes.append(outcome)
    return outcomes
