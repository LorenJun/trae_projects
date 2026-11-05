"""FotMob 官网原文适配；团队全场公布 xG 与射门图之和分账。"""
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
import math
import re

LEAGUES = {"premier_league": (47, "premier-league"),
           "la_liga": (87, "laliga"), "serie_a": (55, "serie-a"),
           "bundesliga": (54, "bundesliga"), "ligue_1": (53, "ligue-1")}
VERSION = "fotmob_published_team_xg_v1"


class NextData(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.nodes, self.active = [], False

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("id") == "__NEXT_DATA__":
            self.nodes.append([])
            self.active = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False

    def handle_data(self, data):
        if self.active:
            self.nodes[-1].append(data)


def page(raw):
    parser = NextData()
    parser.feed(raw.decode("utf-8"))
    if len(parser.nodes) != 1:
        raise ValueError("fotmob_native_script_ambiguous")
    def reject(value):
        raise ValueError("fotmob_nonfinite_json")
    return json.loads("".join(parser.nodes[0]), parse_constant=reject)["props"]["pageProps"]


def identifier(value):
    if type(value) not in (str, int) or not re.fullmatch(r"[1-9]\d*", str(value)):
        raise ValueError("fotmob_native_id_invalid")
    return str(value)


def number(value, integer=False):
    if isinstance(value, bool) or type(value) not in (int, float, str):
        raise ValueError("fotmob_native_number_invalid")
    n = float(value)
    if not math.isfinite(n) or n < 0 or (integer and not n.is_integer()):
        raise ValueError("fotmob_native_number_invalid")
    return int(n) if integer else n


def utc(value):
    d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if d.tzinfo is None or d.utcoffset().total_seconds() != 0:
        raise ValueError("fotmob_kickoff_timezone_invalid")
    return d.astimezone(timezone.utc).isoformat()


def league_url(league, season):
    if not re.fullmatch(r"\d{4}", str(season)):
        raise ValueError("fotmob_season_invalid")
    native, slug = LEAGUES[league]
    return f"https://www.fotmob.com/leagues/{native}/overview/{slug}?season={season}-{int(season)+1}"


def fixtures(raw, league, season):
    d = page(raw)
    if (d["details"]["id"] != LEAGUES[league][0]
            or d["details"]["selectedSeason"] != f"{season}/{int(season)+1}"):
        raise ValueError("fotmob_league_season_conflict")
    result, seen = [], set()
    for entry in d["fixtures"]["allMatches"]:
        event = identifier(entry["id"])
        if event in seen:
            raise ValueError("fotmob_fixture_duplicate")
        seen.add(event)
        teams = {side: {"team_id": identifier(entry[side]["id"]),
                        "source_name": entry[side]["name"]} for side in ("home", "away")}
        if teams["home"]["team_id"] == teams["away"]["team_id"]:
            raise ValueError("fotmob_team_ids_equal")
        status = entry["status"]
        # 官网未来及中止赛程省略 awarded；正常完赛记录不得省略该字段。
        if (status.get("finished") is False or status.get("cancelled") is True) and "awarded" not in status:
            status = {**status, "awarded": False}
        if any(type(status.get(key)) is not bool for key in ("finished", "cancelled", "awarded")):
            raise ValueError("fotmob_fixture_status_invalid")
        score = None
        if status["finished"] and not status["cancelled"] and not status["awarded"]:
            match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", status["scoreStr"])
            if not match:
                raise ValueError("fotmob_fixture_score_invalid")
            score = dict(zip(("home", "away"), map(int, match.groups())))
        kickoff = utc(status["utcTime"])
        correction = None
        # 2026-11-02 原文复核：该赛季列表多记一秒，比赛页两个UTC字段均为整分。
        # 仅纠正这一条已核实记录；其他时间差仍按精确匹配阻断。
        if (league == "premier_league" and str(season) == "2024" and event == "4506360"
                and kickoff == "2025-03-15T15:00:01+00:00"
                and [teams[s]["team_id"] for s in ("home", "away")] == ["8456", "10204"]
                and score == {"home": 2, "away": 2}):
            correction = {"original_kickoff": kickoff, "corrected_kickoff": "2025-03-15T15:00:00+00:00",
                          "reason": "verified_single_event_inventory_one_second_conflict",
                          "match_source_sha256": "05b7008b38a95a57189e0d4db64b3e6fbd50b79e93ec9d448de87f418961c376"}
            kickoff = correction["corrected_kickoff"]
        if not f"{season}-07-01" <= kickoff[:10] < f"{int(season)+1}-07-01":
            raise ValueError("fotmob_fixture_season_time_conflict")
        result.append({"provider": "fotmob", "native_event_id": event, "league": league,
                       "native_competition": str(LEAGUES[league][0]), "native_season": str(season),
                       "teams": teams, "kickoff": kickoff,
                       "status": ("cancelled" if status["cancelled"] else "awarded" if status["awarded"]
                                  else "finished" if status["finished"] else "scheduled"),
                       "score": score, "url": f"https://www.fotmob.com/match/{event}"})
        if correction:
            result[-1]["kickoff_correction"] = correction
    return result


def match(raw, expected):
    d = page(raw)
    general, header = d["general"], d["header"]
    if (identifier(general["matchId"]) != expected["native_event_id"]
            or str(general["leagueId"]) != expected["native_competition"]
            or utc(general["matchTimeUTCDate"]) != expected["kickoff"]
            or utc(header["status"]["utcTime"]) != expected["kickoff"]):
        raise ValueError("fotmob_match_identity_or_time_conflict")
    if (general.get("finished") is not True or header["status"].get("finished") is not True
            or header["status"].get("cancelled") is not False
            or header["status"].get("awarded") is not False):
        raise ValueError("fotmob_match_status_conflict")
    score = re.fullmatch(r"(\d+)\s*-\s*(\d+)", str(header["status"].get("scoreStr", "")))
    if (not score or len(header["teams"]) != 2
            or list(map(int, score.groups())) != [expected["score"][s] for s in ("home", "away")]):
        raise ValueError("fotmob_match_team_or_score_conflict")
    for index, side in enumerate(("home", "away")):
        if (identifier(general[side + "Team"]["id"]) != expected["teams"][side]["team_id"]
                or identifier(header["teams"][index]["id"]) != expected["teams"][side]["team_id"]
                or number(header["teams"][index]["score"], True) != expected["score"][side]):
            raise ValueError("fotmob_match_team_or_score_conflict")
    values = []
    for group in (d["content"].get("stats") or {}).get("Periods", {}).get("All", {}).get("stats", []):
        for row in group.get("stats", []):
            if row.get("key") == "expected_goals" and row.get("type") != "title":
                if len(row["stats"]) != 2:
                    raise ValueError("fotmob_xg_shape_invalid")
                values.append([number(v) for v in row["stats"]])
    if not values:
        raise ValueError("fotmob_published_xg_missing")
    if any(pair != values[0] for pair in values):
        raise ValueError("fotmob_published_xg_conflicting")
    shot_sums = {side: 0. for side in ("home", "away")}
    for shot in (d["content"].get("shotmap") or {}).get("shots", []):
        if shot.get("expectedGoals") is None:
            continue
        sides = [side for side in shot_sums
                 if identifier(shot["teamId"]) == expected["teams"][side]["team_id"]]
        if len(sides) != 1:
            raise ValueError("fotmob_shot_team_conflict")
        shot_sums[sides[0]] += number(shot["expectedGoals"])
    return {**expected, "xg": dict(zip(("home", "away"), values[0])),
            "score_period": "provider_unspecified", "xg_unit": "expected_goals",
            "parser_version": VERSION, "shot_xg_sum_diagnostic": shot_sums,
            "shot_sum_equivalence_claimed": False}
