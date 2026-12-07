"""Offline raw-byte/context audit independent of the capture feature implementation."""
import argparse
from datetime import datetime, timedelta
import gzip
import hashlib
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def sha(body):
    return hashlib.sha256(body).hexdigest()


def instant(value):
    d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert d.tzinfo is not None
    return d


def canonical_hash(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False,
                          separators=(",", ":"), allow_nan=False).encode())


class NativeScript(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active, self.nodes = False, []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("id") == "__NEXT_DATA__":
            self.active = True
            self.nodes.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False

    def handle_data(self, text):
        if self.active:
            self.nodes[-1] += text


def native(root, source):
    p = root / source["raw_file"]
    body = gzip.decompress(p.read_bytes())
    assert sha(body) == source["sha256"] and len(body) == source["bytes"]
    parser = NativeScript()
    parser.feed(body.decode())
    assert len(parser.nodes) == 1
    return json.loads(parser.nodes[0])["props"]["pageProps"]


def audit(paths):
    summary, count, absences, seen = [], 0, 0, set()
    for filename in paths:
        filename = Path(filename)
        root, payload = filename.parent, json.loads(filename.read_text())
        claimed = payload.pop("payload_sha256")
        assert claimed == canonical_hash(payload)
        assert payload["production_qualified"] is False and payload["model_consumed"] is False
        frozen = instant(payload["frozen_at"])
        for source in payload["sources"]:
            count += 1
            body = gzip.decompress((root/source["raw_file"]).read_bytes())
            assert sha(body) == source["sha256"] and len(body) == source["bytes"]
            assert instant(source["requested_at"]) <= instant(source["captured_at"]) <= frozen
            if source["status"] == "native_same_host_redirect":
                assert source["http_status"] in (301, 302, 307, 308)
        for row in payload["targets"]:
            if row["status"] != "context_captured":
                continue
            target, context = row["target"], row["match_context"]
            event_id, kickoff = target["native_event_id"], instant(target["kickoff"])
            assert event_id not in seen
            seen.add(event_id)
            as_of = instant(row["as_of"])
            assert as_of < kickoff and frozen < kickoff
            data = native(root, context["source"])
            general = data["general"]
            assert str(general["matchId"]) == event_id
            assert str(general["leagueId"]) == target["native_competition"]
            assert general["started"] is False and general["finished"] is False
            assert instant(general["matchTimeUTCDate"]) == kickoff
            assert instant(data["header"]["status"]["utcTime"]) == kickoff
            status = data["header"]["status"]
            assert status["started"] is False and status["finished"] is False
            assert status["cancelled"] is False and status.get("awarded") is not True
            ids = [target["teams"][s]["team_id"] for s in ("home", "away")]
            assert [str(general[s+"Team"]["id"]) for s in ("home", "away")] == ids
            assert [str(t["id"]) for t in data["header"]["teams"]] == ids
            assert instant(context["captured_at"]) <= as_of
            lineup = data["content"]["lineup"]
            assert context["lineup_type"] == lineup["lineupType"]
            expected_confirmed = lineup["lineupType"] == "confirmed"
            starter_ids = []
            for side in ("home", "away"):
                raw_team, team = lineup[side+"Team"], context["teams"][side]
                assert str(raw_team["id"]) == team["team_id"]
                assert team["starter_ids"] == [str(p["id"]) for p in raw_team["starters"]]
                starter_ids.extend(team["starter_ids"])
                raw_absent = raw_team.get("unavailable")
                observations = team["unavailable_observations"]
                assert isinstance(raw_absent, list) == team["absences_available"]
                if isinstance(raw_absent, list):
                    assert len(raw_absent) == len(observations)
                    absences += len(observations)
                    for original, observed in zip(raw_absent, observations):
                        assert str(original["id"]) == observed["player_id"]
                        assert original.get("unavailability") == observed["provider_status"]
                        assert observed["definite_absence"] is None
            expected_confirmed &= len(starter_ids) == 22 and len(set(starter_ids)) == 22
            expected_confirmed &= 0 < (kickoff-instant(context["captured_at"])).total_seconds() <= 3600
            assert context["confirmed_xi_available"] == expected_confirmed
            day = kickoff.astimezone(ZoneInfo("Asia/Shanghai")).replace(
                hour=0, minute=0, second=0, microsecond=0)
            load, expected_events = row["cross_competition_load"], {}
            assert load["available"] and load["model_consumed"] is False
            for side, schedule in zip(("home", "away"), row["schedules"]):
                assert instant(schedule["source"]["captured_at"]) <= as_of
                data = native(root, schedule["source"])
                team_id = context["teams"][side]["team_id"]
                data = data.get("fallback", {}).get("team-"+team_id, data)
                assert str(data["details"]["id"]) == team_id
                block = data["fixtures"]
                raw_events = block["allFixtures"]["fixtures"]
                times = [instant(e["status"]["utcTime"]) for e in raw_events]
                assert min(times) <= day-timedelta(days=14) and max(times) >= day
                assert len(set(str(e["id"]) for e in raw_events)) == len(raw_events)
                previous = block.get("previousFixturesUrl")
                if previous:
                    before = int(parse_qs(urlparse(previous).query)["beforeTimestamp"][0])
                    assert before <= (day-timedelta(days=14)).timestamp()
                matched_target = [e for e in raw_events if str(e["id"]) == event_id]
                assert len(matched_target) == 1
                assert [str(matched_target[0][s]["id"]) for s in ("home", "away")] == ids
                assert instant(matched_target[0]["status"]["utcTime"]) == kickoff
                target_status = matched_target[0]["status"]
                assert target_status["started"] is False and target_status["finished"] is False
                assert target_status["cancelled"] is False and target_status.get("awarded") is not True
                played = []
                for e in raw_events:
                    assert team_id in [str(e[s]["id"]) for s in ("home", "away")]
                    when = instant(e["status"]["utcTime"])
                    if day-timedelta(days=14) <= when < day:
                        assert e["status"]["finished"] is True
                        assert e["status"]["cancelled"] is False and e["status"]["awarded"] is False
                        played.append((str(e["id"]), when))
                        expected_events[str(e["id"])] = {
                            "event_id": str(e["id"]), "kickoff": when.isoformat(),
                            "team_ids": [str(e[s]["id"]) for s in ("home", "away")],
                            "competition_id": str(e["tournament"]["leagueId"]),
                            "competition_name": e["tournament"].get("name"), "status": "finished"}
                expected = load["features"][side]
                assert expected["fixtures_14d"] == len(played)
                assert expected["fixtures_7d"] == sum(t >= day-timedelta(days=7) for _, t in played)
                assert expected["previous_event_ids"] == [i for i, _ in sorted(played, key=lambda v:v[1])]
                days = (kickoff-max(t for _, t in played)).total_seconds()/86400 if played else None
                assert (days is None and expected["days_since_previous_kickoff"] is None
                        or days is not None and math.isclose(days, expected["days_since_previous_kickoff"],
                                                             abs_tol=1e-12))
            assert {e["event_id"]:e for e in row["schedule_bundle"]["events"]} == expected_events
            summary.append({"league": target["league"], "native_event_id": event_id,
                            "teams": target["teams"], "kickoff": target["kickoff"],
                            "lineup_type": context["lineup_type"],
                            "confirmed_xi_available": context["confirmed_xi_available"],
                            "load": load["features"], "context_only": True,
                            "prediction_effect_eligible": False})
    return {"status": "PASS", "raw_responses_verified": count, "targets_verified": len(summary),
            "confirmed_xi_count": sum(r["confirmed_xi_available"] for r in summary),
            "unavailable_player_observations": absences, "paired_prediction_samples": 0,
            "production_qualified": False, "rows": summary}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = audit(args.inputs)
    result["input_sha256"] = {p: sha(Path(p).read_bytes()) for p in args.inputs}
    result["verified_at"] = datetime.now().astimezone().isoformat()
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    print(json.dumps({k:v for k,v in result.items() if k not in ("rows", "input_sha256")}))
