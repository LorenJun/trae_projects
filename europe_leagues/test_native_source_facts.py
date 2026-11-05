"""原生事实逐行复读、时间边界及资格分账，全部使用隔离账本。"""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from domain.evidence_records import evidence_eligible
from domain.native_source_facts import (
    load_native_source_batch, parse_native_document, record_native_source_facts,
)
from domain.operational_evidence import operational_report
from domain.source_capture import capture_json_response
from storage.revisions import RevisionRepository
import test_v2_source_capture as capture_tests


class NativeSourceFactsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repository = RevisionRepository(self.root)
        self.row = {"id": "11", "isResult": True, "datetime": "2020-01-01 12:00:00",
                    "h": {"id": "10", "title": "A"}, "a": {"id": "20", "title": "B"},
                    "goals": {"h": "1", "a": "1"}, "xG": {"h": "1.4", "a": "0.8"}}
        self.event = {"id": 11, "startTimestamp": 1577880000,
                      "status": {"type": "finished"},
                      "homeTeam": {"id": 10, "name": "A"}, "awayTeam": {"id": 20, "name": "B"},
                      "homeScore": {"normaltime": 1, "current": 5},
                      "awayScore": {"normaltime": 1, "current": 4}}

    def capture(self, document, *, provider="understat", path="/getLeagueData/EPL/2026",
                entity="EPL:2026", origin="network"):
        url = "https://" + ("understat.com" if provider == "understat" else "api.sofascore.com") + path
        _, ref = capture_json_response(capture_tests.response(
            json.dumps(document).encode(), url=url), base_dir=self.root, provider=provider,
            source_url=url, entity=entity, origin=origin)
        return ref

    def batch(self, document, **kwargs):
        source = self.capture(document, **kwargs)
        ref = record_native_source_facts(self.root, source)
        return ref, load_native_source_batch(self.repository, ref)

    def fact(self, body):
        return self.repository.get_record(body["references"][0]["record_id"])["payload"]

    def test_understat_utc_and_native_ids_are_preserved_without_90minute_qualification(self):
        _, body = self.batch({"dates": [self.row]})
        fact = self.fact(body)
        self.assertEqual(fact["kickoff"], "2020-01-01T12:00:00+00:00")
        self.assertEqual(fact["teams"]["home"]["team_id"], "10")
        self.assertEqual(fact["xg"], {"home": 1.4, "away": .8})
        self.assertEqual(fact["score_period"], "provider_unspecified")
        self.assertFalse(fact["model_qualified"])
        self.assertFalse(evidence_eligible(fact, as_of=datetime.now(timezone.utc).isoformat()))

    def test_repeated_batch_is_idempotent_and_does_not_retime_old_source(self):
        source = self.capture({"dates": [self.row]})
        old = deepcopy(self.repository.get_record(source["record_id"]))
        first = record_native_source_facts(self.root, source)
        second = record_native_source_facts(self.root, source)
        self.assertEqual(first, second)
        self.assertEqual(old, self.repository.get_record(source["record_id"]))
        self.assertEqual(len(self.repository.list_records("native_source_fact")), 1)

    def test_imported_document_never_obtains_native_online_availability(self):
        _, body = self.batch({"dates": [self.row]}, origin="imported")
        self.assertFalse(body["source_document_observed"])
        self.assertIsNone(self.fact(body)["available_at"])

    def test_duplicate_ids_are_all_rejected_while_other_rows_remain(self):
        other = {**self.row, "id": "12"}
        _, body = self.batch({"dates": [self.row, deepcopy(self.row), other]})
        self.assertEqual(body["status"], "PARTIAL")
        self.assertEqual(body["parsed_rows"], 1)
        self.assertEqual(len(body["errors"]), 2)
        self.assertEqual(self.fact(body)["native_event_id"], "12")

    def test_invalid_xg_team_and_timezone_are_not_silently_coerced(self):
        for change in ({"xG": {"h": True, "a": "1"}},
                       {"h": {"id": "20", "title": "A"}},
                       {"datetime": "2020-01-01T12:00:00+08:00"},
                       {"goals": {"h": "1.2", "a": "0"}}):
            with self.subTest(change=change):
                _, body = self.batch({"dates": [{**self.row, **change}]})
                self.assertEqual(body["status"], "BLOCKED")
                self.assertEqual(body["parsed_rows"], 0)

    def test_sofascore_normaltime_is_used_instead_of_current(self):
        _, body = self.batch({"event": self.event}, provider="sofascore",
                             path="/api/v1/event/11", entity="11")
        fact = self.fact(body)
        self.assertEqual(fact["score"], {"home": 1, "away": 1})
        self.assertEqual(fact["score_period"], "normaltime")
        self.assertFalse(fact["model_qualified"])

    def test_current_score_cannot_substitute_for_missing_normaltime(self):
        event = deepcopy(self.event)
        del event["homeScore"]["normaltime"]
        _, body = self.batch({"event": event}, provider="sofascore",
                             path="/api/v1/event/11", entity="11")
        self.assertIsNone(self.fact(body)["score"])
        self.assertIn("90minute_score_missing", self.fact(body)["missing"])

    def test_event_endpoint_and_document_id_must_agree(self):
        _, body = self.batch({"event": self.event}, provider="sofascore",
                             path="/api/v1/event/12", entity="12")
        self.assertEqual(body["parsed_rows"], 0)
        self.assertEqual(body["status"], "BLOCKED")

    def test_lineup_roles_confirmation_and_missing_identity_are_explicit(self):
        lineup = {"home": {"players": [{"player": {"id": 1}, "substitute": False},
                                      {"player": {"id": 2}}]},
                  "away": {"team": {"id": 20}, "players": [{"player": {"id": 3}, "substitute": True}]}}
        _, body = self.batch(lineup, provider="sofascore",
                             path="/api/v1/event/11/lineups", entity="event:11:lineups")
        fact = self.fact(body)
        self.assertEqual([row["role"] for row in fact["teams"]["home"]["players"]], ["starter", "unknown"])
        self.assertEqual(fact["teams"]["away"]["players"][0]["role"], "substitute")
        self.assertIn("lineup_confirmation_missing", fact["missing"])
        self.assertIn("home_native_team_id_missing", fact["missing"])
        self.assertFalse(fact["model_qualified"])

    def test_duplicate_lineup_player_is_rejected_across_sides(self):
        lineup = {side: {"players": [{"player": {"id": 1}, "substitute": False}]}
                  for side in ("home", "away")}
        _, body = self.batch(lineup, provider="sofascore",
                             path="/api/v1/event/11/lineups", entity="event:11:lineups")
        self.assertEqual(body["parsed_rows"], 0)
        self.assertEqual(body["status"], "BLOCKED")

    def test_derived_fact_forgery_is_rejected_by_raw_reparse(self):
        _, body = self.batch({"dates": [self.row]})
        fact = self.fact(body)
        forged = self.repository.append("native_source_fact", "forged", {**fact, "score": {"home": 9, "away": 0}})
        batch = self.repository.append("native_source_batch", "forged", {**body, "references": [forged]})
        with self.assertRaisesRegex(ValueError, "native_(fact_binding|batch_source_rows_mismatch)"):
            load_native_source_batch(self.repository, batch)

    def test_report_counts_are_observations_and_never_model_qualification(self):
        self.batch({"dates": [self.row]})
        report = operational_report(self.repository)
        self.assertEqual(report["native_fact_record_counts"], {"understat:fixture": 1})
        self.assertFalse(report["native_fact_observation_is_canonical_or_model_qualification"])
        self.assertEqual(report["native_fact_gap_counts"]["canonical_identity_unproven"], 1)

    def test_team_events_endpoint_is_bound_to_native_entity(self):
        metadata = {"provider": "sofascore", "source_url":
                    "https://api.sofascore.com/api/v1/team/10/events/last/0",
                    "source_entity": "team:10:events:last:0"}
        rows, errors = parse_native_document({"events": [self.event]}, metadata)
        self.assertEqual(len(rows), 1)
        self.assertEqual(errors, [])
        rows, errors = parse_native_document({"events": [self.event]},
                                             {**metadata, "source_entity": "team:20:events:last:0"})
        self.assertEqual(rows, [])
        self.assertTrue(errors)
        wrong = {**self.event, "homeTeam": {"id": 99}, "awayTeam": {"id": 98}}
        rows, errors = parse_native_document({"events": [wrong]}, metadata)
        self.assertEqual(rows, [])
        self.assertTrue(errors)


if __name__ == "__main__":
    unittest.main()
