"""官网结构、原文完整性、来源隔离与失败阻断的隔离回归。"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from domain.fotmob_history import fixtures, league_url, match
from domain.fotmob_runtime import migrate_team_map, record_batch, refresh_history, resolve_batch
from storage.revisions import RevisionRepository


def html(document):
    return ('<script id="__NEXT_DATA__" type="application/json">' +
            json.dumps({"props": {"pageProps": document}}) + '</script>').encode()


class FotmobHistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repository = RevisionRepository(self.root)
        self.entry = {"id": "123", "home": {"id": "10", "name": "A"},
                      "away": {"id": "20", "name": "B"},
                      "status": {"utcTime": "2026-08-01T19:00:00Z", "finished": True,
                                 "cancelled": False, "awarded": False, "scoreStr": "1 - 0"}}
        self.league = {"details": {"id": 47, "selectedSeason": "2026/2027"},
                       "fixtures": {"allMatches": [self.entry]}}
        self.document = {
            "general": {"matchId": "123", "leagueId": 47,
                        "matchTimeUTCDate": "2026-08-01T19:00:00.000Z", "finished": True,
                        "homeTeam": {"id": 10}, "awayTeam": {"id": 20}},
            "header": {"status": deepcopy(self.entry["status"]),
                       "teams": [{"id": 10, "score": 1}, {"id": 20, "score": 0}]},
            "content": {"stats": {"Periods": {"All": {"stats": [
                {"stats": [{"key": "expected_goals", "type": "text", "stats": ["1.50", "0.00"]}]}]}}},
                "shotmap": {"shots": [{"teamId": 10, "expectedGoals": .8}]}}}
        self.expected = fixtures(html(self.league), "premier_league", "2026")[0]

    def captured(self, raw, url):
        return {"raw": raw, "metadata": {"url": url, "final_url": url, "http_status": 200,
            "captured_at": datetime.now(timezone.utc).isoformat(), "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest()}}

    def batch(self):
        return record_batch(self.root, "premier_league", "2026",
                            self.captured(html(self.league), league_url("premier_league", "2026")),
                            {"123": self.captured(html(self.document), self.expected["url"])})

    def test_fixtures_duplicate_and_wrong_season_are_rejected(self):
        self.league["fixtures"]["allMatches"].append(deepcopy(self.entry))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            fixtures(html(self.league), "premier_league", "2026")
        with self.assertRaisesRegex(ValueError, "season_conflict"):
            fixtures(html(self.league), "premier_league", "2025")

    def test_fixtures_cancelled_finished_is_excluded_from_training(self):
        self.entry["status"]["cancelled"] = True
        self.entry["status"].pop("awarded")
        row = fixtures(html(self.league), "premier_league", "2026")[0]
        self.assertEqual(row["status"], "cancelled")
        self.assertIsNone(row["score"])

    def test_only_verified_inventory_second_conflict_is_corrected(self):
        self.league["details"]["selectedSeason"] = "2024/2025"
        self.entry.update(id="4506360", home={"id": "8456", "name": "Manchester City"},
                          away={"id": "10204", "name": "Brighton & Hove Albion"})
        self.entry["status"].update(utcTime="2025-03-15T15:00:01Z", scoreStr="2 - 2")
        row = fixtures(html(self.league), "premier_league", "2024")[0]
        self.assertEqual(row["kickoff"], "2025-03-15T15:00:00+00:00")
        self.assertEqual(row["kickoff_correction"]["original_kickoff"], "2025-03-15T15:00:01+00:00")
        self.entry["id"] = "4506361"
        other = fixtures(html(self.league), "premier_league", "2024")[0]
        self.assertEqual(other["kickoff"], "2025-03-15T15:00:01+00:00")
        self.assertNotIn("kickoff_correction", other)

    def test_match_uses_published_team_xg_even_when_shot_sum_differs(self):
        fact = match(html(self.document), self.expected)
        self.assertEqual(fact["xg"], {"home": 1.5, "away": 0.})
        self.assertEqual(fact["shot_xg_sum_diagnostic"]["home"], .8)
        self.assertFalse(fact["shot_sum_equivalence_claimed"])
        self.assertEqual(fact["score_period"], "provider_unspecified")

    def test_match_wrong_event_and_changed_kickoff_are_rejected(self):
        for field, value in (("matchId", "124"), ("matchTimeUTCDate", "2026-08-01T20:00:00Z")):
            with self.subTest(field=field):
                document = deepcopy(self.document)
                document["general"][field] = value
                with self.assertRaisesRegex(ValueError, "identity_or_time_conflict"):
                    match(html(document), self.expected)

    def test_match_reversed_sides_are_rejected(self):
        self.document["header"]["teams"].reverse()
        with self.assertRaisesRegex(ValueError, "team_or_score_conflict"):
            match(html(self.document), self.expected)

    def test_match_missing_xg_and_conflicting_duplicate_values_are_rejected(self):
        groups = self.document["content"]["stats"]["Periods"]["All"]["stats"]
        groups.append({"stats": [{"key": "expected_goals", "type": "text", "stats": [1.6, 0]}]})
        with self.assertRaisesRegex(ValueError, "xg_conflicting"):
            match(html(self.document), self.expected)
        groups.clear()
        with self.assertRaisesRegex(ValueError, "xg_missing"):
            match(html(self.document), self.expected)

    def test_record_and_resolve_preserve_raw_and_do_not_backdate_availability(self):
        linked = self.batch()
        body, rows, facts = resolve_batch(self.repository, linked, league="premier_league",
                                          season="2026", as_of=datetime.now(timezone.utc).isoformat())
        self.assertEqual(len(rows), 1)
        self.assertEqual(facts[0]["xg"]["home"], 1.5)
        self.assertFalse(body["historical_availability_backdated"])
        self.assertEqual(len(self.repository.list_records("model_activation")), 0)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            resolve_batch(self.repository, linked, league="premier_league", season="2026",
                          as_of="2026-08-02T00:00:00+00:00")

    def test_record_incomplete_coverage_and_tampered_raw_are_rejected(self):
        inventory = self.captured(html(self.league), league_url("premier_league", "2026"))
        with self.assertRaisesRegex(ValueError, "coverage"):
            record_batch(self.root, "premier_league", "2026", inventory, {})
        document = self.captured(html(self.document), self.expected["url"])
        document["metadata"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "capture_invalid"):
            record_batch(self.root, "premier_league", "2026", inventory, {"123": document})

    def test_resolve_wrong_league_and_reference_hash_are_rejected(self):
        linked = self.batch()
        for changes in ({"league": "serie_a"}, {"linked": {**linked, "payload_hash": "0" * 64}}):
            kwargs = {"linked": linked, "league": "premier_league", "season": "2026",
                      "as_of": datetime.now(timezone.utc).isoformat(), **changes}
            with self.assertRaisesRegex(ValueError, "invalid"):
                resolve_batch(self.repository, **kwargs)

    def test_migrate_ids_requires_multiple_matching_fixtures_and_does_not_compare_xg(self):
        new = match(html(self.document), self.expected)
        new2 = {**deepcopy(new), "native_event_id": "124", "kickoff": "2026-08-09T19:00:00+00:00"}
        old, old2 = deepcopy(new), deepcopy(new2)
        for event, fact in (("1", old), ("2", old2)):
            fact["native_event_id"] = event
            fact["teams"]["home"]["team_id"] = "90"
            fact["xg"]["home"] = 9.
        binding = {"甲": {"team_id": "90", "dependencies": [
            {"event_id": "1", "side": "home"}, {"event_id": "2", "side": "home"}]}}
        mapping = migrate_team_map({}, [old, old2], [new, new2], binding, {}, "premier_league")
        self.assertEqual(mapping["甲"]["team_id"], "10")
        self.assertEqual(len(mapping["甲"]["dependencies"]), 2)
        with self.assertRaisesRegex(ValueError, "multiple_fixture"):
            migrate_team_map({}, [old, old2], [new], binding, {}, "premier_league")

    def test_refresh_http_denial_does_not_fall_back_or_create_success_batch(self):
        self.batch()
        before = len(self.repository.list_records("fotmob_history_batch"))
        response = Mock(spec=["status_code", "url"])
        response.status_code, response.url = 403, league_url("premier_league", "2026")
        with patch("requests.get", return_value=response) as get:
            with self.assertRaisesRegex(ValueError, "blocked:403"):
                refresh_history(self.root, "premier_league", "2026")
            get.assert_called_once()
        self.assertEqual(before, len(self.repository.list_records("fotmob_history_batch")))
