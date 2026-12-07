"""Isolated synthetic evidence tests; these are not prediction-effect validation."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from collectors.fotmob_international import collect_players, player_observation
from collectors.fotmob_prematch import AccessBlocked, match_context, team_schedule
from domain import international_return as duty
from domain import prematch_increment as inc
from domain.selection_decision import seal, verified
from domain.selection_policy import build_selection_policy
from feishu_prediction_layout import new_information_lines
from storage.revisions import RevisionRepository
from test_prematch_increment import inputs


def player_data(player, club, kickoff):
    day = inc.parse_time(kickoff).astimezone(inc.BEIJING).replace(
        hour=0, minute=0, second=0, microsecond=0)
    rows = []
    for index, days, minutes, team in ((1, 3, 90, 999), (2, 5, 90, 999), (3, 20, 90, int(club))):
        rows.append({"id": 10000+index, "teamId": team, "opponentTeamId": 888,
            "matchDate": {"utcTime": (day-timedelta(days=days)).isoformat()},
            "minutesPlayed": minutes, "playedInMatch": True, "homeScore": 1, "awayScore": 0,
            "leagueId": 9806})
    return {"data": {"id": int(player), "primaryTeam": {"teamId": int(club)},
        "internationalDuty": None, "playerInformation": [{"nationalTeamId": 999}],
        "initialMatchesPage": {"matches": rows, "previous":
            "https://pub.fotmob.com/prod/db/api/player/"+str(player)+"/matches?before="+
            str(int((day-timedelta(days=20)).timestamp()))+"&teamId=&leagueId="}}}


def evidence(root):
    p, d = inputs()
    now = datetime.now(timezone.utc)
    kickoff = now+timedelta(minutes=55)
    for obj in (p["market_snapshot"], d["calculated"]["target"]):
        obj["kickoff"] = kickoff.isoformat()
    d["calculated"]["target"]["date"] = kickoff.astimezone(inc.BEIJING).date().isoformat()
    p["market_snapshot"]["match_date"] = d["calculated"]["target"]["date"]
    p["market_snapshot"]["亚值"]["final"]["handicap_value"] = -1.25
    p["market_snapshot"]["欧赔"]["final"].update(home=1.5, draw=4.5, away=6.)
    for company in p["market_snapshot"]["欧赔"]["companies"]:
        company["final"].update(home=1.5, draw=4.5, away=6.)
    p["selection_policy"] = build_selection_policy(p)
    d["inputs"]["snapshot"] = deepcopy(p["market_snapshot"])
    seal(p, scope="candidate_observation")
    target = d["calculated"]["target"]
    captured = (now-timedelta(seconds=5)).isoformat()
    sources = []
    def save(data):
        raw = ('<script id="__NEXT_DATA__">'+json.dumps({"props": {"pageProps": data}})+'</script>').encode()
        name = str(len(sources))+".gz"
        Path(root, name).write_bytes(gzip.compress(raw))
        source = {"url": "https://www.fotmob.com/isolated", "captured_at": captured,
                  "status": "parsed", "sha256": hashlib.sha256(raw).hexdigest(), "raw_file": name}
        sources.append(source)
        return source
    native_target = {"native_event_id": "456", "native_competition": "55", "kickoff": kickoff.isoformat(),
                     "teams": {s: {"team_id": target[s+"_id"]} for s in ("home", "away")}}
    status = {"utcTime": kickoff.isoformat(), "started": False, "finished": False,
              "cancelled": False, "awarded": False}
    lineups = {s+"Team": {"id": int(target[s+"_id"]), "starters":
                [{"id": n} for n in range(100 if s == "home" else 200, 111 if s == "home" else 211)],
                "formation": "4-3-3", "unavailable": []} for s in ("home", "away")}
    match = {"general": {"matchId": 456, "leagueId": 55, "homeTeam": {"id": 10},
              "awayTeam": {"id": 20}, "matchTimeUTCDate": kickoff.isoformat(),
              "started": False, "finished": False},
             "header": {"status": status, "teams": [{"id": 10}, {"id": 20}]},
             "content": {"lineup": {"matchId": 456, "lineupType": "confirmed", **lineups}}}
    native = match_context(match, native_target, save(match))
    schedules = []
    day = kickoff.astimezone(inc.BEIJING).replace(hour=0, minute=0, second=0, microsecond=0)
    for side in ("home", "away"):
        team = target[side+"_id"]
        rows = []
        for index, days in ((1, 20), (2, 7)):
            rows.append({"id": int(team)*100+index, "home": {"id": int(team)}, "away": {"id": 888},
                "status": {"utcTime": (day-timedelta(days=days)).astimezone(timezone.utc).isoformat(), "finished": True,
                           "cancelled": False, "awarded": False},
                "tournament": {"leagueId": 55}})
        rows.append({"id": 456, "home": {"id": 10}, "away": {"id": 20}, "status": status,
                     "tournament": {"leagueId": 55}})
        data = {"details": {"id": int(team)}, "fixtures":
                {"allFixtures": {"fixtures": rows}, "previousFixturesUrl": None}}
        schedules.append(team_schedule(data, team, native_target, save(data)))
    players = {s: [] for s in ("home", "away")}
    for side in ("home", "away"):
        for player in native["teams"][side]["starter_ids"]:
            data = player_data(player, target[side+"_id"], kickoff.isoformat())
            players[side].append(player_observation(data, player, target[side+"_id"], target, save(data)))
    context = {"sources": sources, "evidence_directory": root, "match_context": native,
               "schedules": schedules, "international_player_load": {"confirmed_xi": True, "players": players}}
    return p, d, context


class TestInternationalPlayerCapture(unittest.TestCase):
    def setUp(self):
        self.target = {"id": "fotmob:456", "kickoff": "2099-11-21T20:00:00+08:00"}
        self.source = {"captured_at": "2099-11-21T19:10:00+08:00", "raw_file": "source.gz",
                       "sha256": "isolated", "status": "parsed"}

    def test_player_observation_counts_real_minutes_with_null_duty_field(self):
        row = player_observation(player_data("100", "10", self.target["kickoff"]),
                                 "100", "10", self.target, self.source)
        self.assertEqual((row["minutes_14d"], row["appearances_14d"]), (180, 2))
        self.assertIsNone(row["arrival_time"])
        self.assertIsNone(row["travel_hours"])

    def test_player_observation_excludes_target_day_future_and_target_id(self):
        data = player_data("100", "10", self.target["kickoff"])
        for event, when in ((456, "2099-11-18T01:00:00+08:00"),
                            (123, "2099-11-21T01:00:00+08:00"),
                            (124, "2099-11-22T01:00:00+08:00")):
            row = deepcopy(data["data"]["initialMatchesPage"]["matches"][0])
            row.update(id=event, matchDate={"utcTime": when})
            data["data"]["initialMatchesPage"]["matches"].insert(0, row)
        result = player_observation(data, "100", "10", self.target, self.source)
        self.assertEqual(result["minutes_14d"], 180)

    def test_player_observation_rejects_identity_time_coverage_minutes_and_duplicates(self):
        for fault in ("player", "club", "national", "time", "coverage", "minutes", "duplicate"):
            data, source = player_data("100", "10", self.target["kickoff"]), deepcopy(self.source)
            if fault == "player":
                data["data"]["id"] = 999
            elif fault == "club":
                data["data"]["primaryTeam"]["teamId"] = 999
            elif fault == "national":
                data["data"]["playerInformation"] = []
            elif fault == "time":
                source["captured_at"] = self.target["kickoff"]
            elif fault == "coverage":
                data["data"]["initialMatchesPage"]["previous"] = (
                    "https://pub.fotmob.com/matches?before=9999999999&teamId=10&leagueId=")
            elif fault == "minutes":
                data["data"]["initialMatchesPage"]["matches"][0]["minutesPlayed"] = None
            else:
                data["data"]["initialMatchesPage"]["matches"].append(
                    deepcopy(data["data"]["initialMatchesPage"]["matches"][0]))
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                player_observation(data, "100", "10", self.target, source)

    def test_collect_players_budget_preserves_unknown_and_uses_no_network(self):
        capture = Mock(spec=["fetch"])
        native = {"teams": {s: {"team_id": "10", "starter_ids": ["100"]} for s in ("home", "away")}}
        result = collect_players(capture, native, self.target, seconds=0)
        self.assertEqual(result["players"], {"home": [], "away": []})
        self.assertEqual(len(result["errors"]), 2)
        capture.fetch.assert_not_called()

    def test_collect_players_access_block_does_not_retry(self):
        capture = Mock(spec=["fetch"])
        capture.fetch.side_effect = AccessBlocked("fotmob_http_403")
        native = {"teams": {"home": {"team_id": "10", "starter_ids": ["100"]}}}
        with self.assertRaises(AccessBlocked):
            collect_players(capture, native, self.target)
        capture.fetch.assert_called_once()


class TestInternationalReturnIntegration(unittest.TestCase):
    def test_observe_and_freeze_reparse_evidence_and_seal_shared_guard(self):
        with TemporaryDirectory() as root:
            p, d, context = evidence(root)
            baseline = deepcopy(p["final_probabilities"])
            ref = inc.freeze(root, p, d, context)
            body = RevisionRepository(root).get(ref["record_id"])
            group = body["features"]["groups"]["international_return_load"]
            self.assertTrue(group["available"])
            self.assertEqual(len(group["values"]), 6)
            self.assertTrue(body["international_return_risk"]["deep_handicap"])
            self.assertFalse(body["candidates"]["international_return_load"]["model_consumed"])
            self.assertEqual(body["baseline"], baseline)
            self.assertEqual(p["selection_policy"]["selection_codes"], ["3"])
            inc.attach(root, p)
            self.assertEqual(p["selection_policy"]["selection_codes"], ["3", "1"])
            self.assertEqual(p["final_probabilities"], baseline)
            first = deepcopy(p)
            inc.attach(root, p)
            self.assertEqual(p, first)
            lines = "\n".join(new_information_lines(p))
            self.assertIn("禁止单胆", lines)
            self.assertIn("深盘单独回避追穿", lines)
            seal(p, scope="candidate_observation")
            verified(p)
            p["selection_policy"]["international_return_risk"]["forbid_single"] = False
            with self.assertRaisesRegex(ValueError, "integrity"):
                verified(p)

    def test_freeze_rejects_derived_minutes_and_preserved_raw_corruption(self):
        for fault in ("aggregate", "raw", "source_time"):
            with TemporaryDirectory() as root:
                p, d, context = evidence(root)
                row = context["international_player_load"]["players"]["home"][0]
                if fault == "aggregate":
                    row["minutes_14d"] += 1
                elif fault == "raw":
                    Path(root, row["source"]["raw_file"]).write_bytes(gzip.compress(b"corrupted"))
                else:
                    row["source"]["captured_at"] = d["calculated"]["target"]["kickoff"]
                with self.subTest(fault=fault), self.assertRaises(ValueError):
                    inc.freeze(root, p, d, context)
                self.assertEqual(RevisionRepository(root).list_records("prematch_increment_inference"), [])

    def test_partial_load_only_uses_verified_lower_bound_and_predicted_never_triggers(self):
        with TemporaryDirectory() as root:
            p, d, context = evidence(root)
            context["international_player_load"]["players"]["home"] = (
                context["international_player_load"]["players"]["home"][:4])
            observation = duty.observe(context, d["calculated"]["target"], as_of=datetime.now(timezone.utc).isoformat())
            self.assertFalse(observation["available"])
            self.assertIsNone(observation["values"])
            self.assertTrue(duty.risk(p, observation)["triggered"])
            context["match_context"]["confirmed_xi_available"] = False
            context["international_player_load"]["confirmed_xi"] = False
            observation = duty.observe(context, d["calculated"]["target"], as_of=datetime.now(timezone.utc).isoformat())
            self.assertFalse(duty.risk(p, observation)["triggered"])

    def test_club_fixture_after_duty_breaks_first_return_even_if_player_rested(self):
        with TemporaryDirectory() as root:
            p, d, context = evidence(root)
            schedule = context["schedules"][0]
            schedule["events"].append({"event_id": "99999", "kickoff":
                (inc.parse_time(d["calculated"]["target"]["kickoff"])-timedelta(days=1)).isoformat(),
                "status": "finished"})
            observation = duty.observe(context, d["calculated"]["target"], as_of=datetime.now(timezone.utc).isoformat())
            self.assertEqual(observation["sides"]["home"]["heavy_first_return_players"], [])
            self.assertFalse(duty.risk(p, observation)["triggered"])

    def test_protect_preserves_mandatory_opposite_and_avoid_with_three_covers(self):
        with TemporaryDirectory() as root:
            p, d, context = evidence(root)
            observation = duty.observe(context, d["calculated"]["target"], as_of=datetime.now(timezone.utc).isoformat())
            original = deepcopy(p["selection_policy"])
            original["action"] = "avoid"
            original["selection_constraints"]["mandatory_labels"] = ["主胜", "客胜"]
            result = duty.protect(original, p["final_probabilities"], duty.risk(p, observation))
            self.assertEqual(result["action"], "avoid")
            self.assertEqual(set(result["selection_codes"]), {"3", "1", "0"})
            self.assertEqual(result["tail_audit"]["remaining_probability"], 0)
            self.assertEqual(original["selection_constraints"]["mandatory_labels"], ["主胜", "客胜"])

    def test_risk_distinguishes_away_giving_from_receiving_handicap(self):
        p, _ = inputs()
        p["final_probabilities"] = {"home_win": .15, "draw": .2, "away_win": .65}
        observation = {"confirmed_xi": True, "sides": {"away": {"heavy_first_return_players": ["1", "2", "3", "4"]}}}
        for line, expected in ((1.25, True), (-1.25, False), (.75, False)):
            p["market_snapshot"]["亚值"]["final"]["handicap_value"] = line
            self.assertEqual(duty.risk(p, observation)["deep_handicap"], expected)
        self.assertEqual(p["final_probabilities"]["away_win"], .65)

    def test_observe_missing_duplicate_and_postdecision_player_evidence_not_zero_load(self):
        with TemporaryDirectory() as root:
            p, d, context = evidence(root)
            now = datetime.now(timezone.utc).isoformat()
            self.assertIsNone(duty.observe({}, d["calculated"]["target"], as_of=now)["values"])
            row = context["international_player_load"]["players"]["home"][0]
            context["international_player_load"]["players"]["home"].append(deepcopy(row))
            self.assertEqual(duty.observe(context, d["calculated"]["target"], as_of=now)["reason"],
                             "player_load_binding_conflict")

    def test_report_old_nine_module_cohort_keeps_original_denominator(self):
        p, d = inputs()
        with TemporaryDirectory() as root:
            ref = inc.freeze(root, p, d, {})
            body = RevisionRepository(root).get(ref["record_id"])
            body["candidates"].pop("international_return_load")
            body["label"] = 0
            body["metrics"] = {"baseline": inc.metrics(body["baseline"], body["baseline_selection"], 0),
                **{k: inc.metrics(v["probabilities"], v["selection"], 0)
                   for k, v in body["candidates"].items()}}
            RevisionRepository(root).append("prematch_increment_scored", "legacy", body)
            cohort = next(iter(inc.report(root)["cohorts"].values()))
            self.assertNotIn("international_return_load", cohort)
            self.assertEqual(cohort["combined"]["paired_n"], 1)

    def test_prepare_calls_player_capture_before_freeze_in_actual_online_order(self):
        from domain.prematch_information import prepare
        p, d = inputs()
        with TemporaryDirectory() as root, patch("domain.league_trial_delivery.project", return_value=p), \
                patch("domain.league_trial_delivery.receipt", return_value={"payload": d}), \
                patch("domain.selection_decision.candidate", side_effect=lambda base, value: value), \
                patch("domain.prematch_information.collect", return_value={}) as collect:
            result = prepare(root, {"candidate_receipt": {"record_id": "isolated"}})
            collect.assert_called_once_with(root, d)
            self.assertIn("new_information_shadow_reference", result)
