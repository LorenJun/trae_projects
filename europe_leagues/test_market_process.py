"""Isolated fixtures validate process evidence; never used as statistical samples."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from unittest.mock import patch

from domain.evidence_records import record_market_capture
from domain.market_process import (observation, observe_process, quote_panel, process_features,
                                   freeze_process, capture_observation)
from storage.revisions import RevisionRepository, digest


def fixture(captured="2099-11-07T20:00:00+08:00"):
    def market(final):
        return {"found": True, "parsed": True, "final": deepcopy(final),
                "companies": [{"company": name, "final": deepcopy(final)} for name in ("A", "B")]}
    return {"captured_at": captured, "match_id": "123", "league_code": "serie_a",
            "match_date": "2099-11-07", "match_time": "22:00",
            "identity_verified": True, "home_team": "Home", "away_team": "Away",
            "欧赔": market({"home": 2., "draw": 3.5, "away": 4.}),
            "亚值": market({"handicap_value": -.25, "home_water": 1.9, "away_water": 1.9,
                           "format": "decimal"}),
            "大小球": market({"line": 2.5, "over": 1.9, "under": 1.9, "format": "decimal"})}


def target():
    return {"id": "okooo:123", "league": "serie_a", "kickoff": "2099-11-07T22:00:00+08:00",
            "market_snapshot": {"match_id": "123", "home_team": "Home", "away_team": "Away"}}


def record(source, registered="2099-11-07T20:01:00+08:00"):
    body = {"provider": "okooo", "first_seen_at": registered, "payload": source,
            "payload_hash": digest(source)}
    return {"kind": "raw_market_capture", "entity": "123", "payload": body,
            "payload_hash": digest(body), "record_id": "fixture", "recorded_at": registered}


class MarketProcessTest(unittest.TestCase):
    cutoff = "2099-11-07T21:00:00+08:00"

    def test_observation_rejects_capture_or_registration_at_kickoff(self):
        for capture, registered, cutoff in (
                ("2099-11-07T22:00:00+08:00", "2099-11-07T22:00:00+08:00",
                 "2099-11-07T22:00:00+08:00"),
                ("2099-11-07T20:00:00+08:00", "2099-11-07T22:00:00+08:00", self.cutoff),
                ("2099-11-07T21:01:00+08:00", "2099-11-07T21:02:00+08:00", self.cutoff)):
            result = observation(record(fixture(capture), registered), target(), as_of=cutoff)
            self.assertFalse(result["passed"])
            self.assertIn("capture_registration_or_cutoff_invalid", result["errors"])

    def test_observation_binds_raw_hash_and_team_order(self):
        original = record(fixture())
        prior = deepcopy(original)
        self.assertTrue(observation(original, target(), as_of=self.cutoff)["passed"])
        self.assertEqual(original, prior)
        original["payload"]["payload"]["home_team"] = "Away"
        result = observation(original, target(), as_of=self.cutoff)
        self.assertIn("raw_record_integrity_conflict", result["errors"])
        self.assertIn("team_order_or_name_conflict", result["errors"])

    def test_observation_uses_actual_market_completion_after_capture_start(self):
        source = fixture()
        for market, time in (("欧赔", "20:00:20"), ("亚值", "20:01:00"), ("大小球", "20:02:00")):
            source[market]["current_quote_document"] = {
                "first_seen_at": "2099-11-07T" + time + "+08:00"}
        completed = observation(record(source, "2099-11-07T20:03:00+08:00"),
                                target(), as_of=self.cutoff)
        self.assertTrue(completed["passed"])
        self.assertEqual(completed["captured_at"], "2099-11-07T20:02:00+08:00")
        self.assertEqual(completed["source_header_captured_at"], source["captured_at"])
        too_early = observation(record(source, "2099-11-07T20:03:00+08:00"),
                                target(), as_of="2099-11-07T20:01:30+08:00")
        self.assertFalse(too_early["passed"])
        source["大小球"]["current_quote_document"]["first_seen_at"] = "invalid"
        self.assertIn("大小球:market_capture_time_invalid",
                      observation(record(source), target(), as_of=self.cutoff)["errors"])

    def test_observation_requires_three_markets_and_explicit_kickoff(self):
        for edit, reason in (
                (lambda s: s.pop("大小球"), "missing_real_market:大小球"),
                (lambda s: s.update(match_time=""), "kickoff_missing_or_conflicting"),
                (lambda s: s.update(match_date="2099-11-08"), "match_date_conflict"),
                (lambda s: s.update(league_code="la_liga"), "league_conflict"),
                (lambda s: s.update(status="postponed"), "capture_status_conflict")):
            source = fixture()
            edit(source)
            result = observation(record(source), target(), as_of=self.cutoff)
            self.assertFalse(result["passed"])
            self.assertIn(reason, result["errors"])

    def test_quote_panel_does_not_treat_initial_as_an_observation(self):
        source = fixture()
        source["欧赔"]["companies"][0]["initial"] = {"home": 1.01, "draw": 99, "away": 99}
        panel, errors = quote_panel(source)
        self.assertFalse(errors)
        self.assertEqual(panel["欧赔"]["A"]["prices"], [2., 3.5, 4.])
        self.assertFalse(process_features([])["available"])
        point = observation(record(source), target(), as_of=self.cutoff)
        self.assertIsNone(process_features([point])["features"]["velocity_pp_per_hour"])

    def test_quote_panel_duplicate_company_conflict_rejected(self):
        source = fixture()
        changed = deepcopy(source["欧赔"]["companies"][0])
        changed["final"]["home"] = 2.1
        source["欧赔"]["companies"].append(changed)
        self.assertIn("欧赔:duplicate_company_conflict",
                      observation(record(source), target(), as_of=self.cutoff)["errors"])

    def test_process_features_fixed_company_velocity_and_three_point_drawdown(self):
        points = []
        for minute, price in ((0, 2.), (20, 1.9), (40, 2.1)):
            time = f"2099-11-07T20:{minute:02d}:00+08:00"
            source = fixture(time)
            for company in source["欧赔"]["companies"]:
                company["final"]["home"] = price
            points.append(observation(record(source, time), target(), as_of=self.cutoff))
        two = process_features(points[:2])
        self.assertTrue(two["available"])
        self.assertGreater(two["features"]["velocity_pp_per_hour"][0], 0)
        self.assertIsNone(two["features"]["home_max_drawdown_pp"])
        three = process_features(points)
        self.assertGreater(three["features"]["home_max_drawdown_pp"], 0)
        self.assertIsNone(three["features"]["cross_market_lead_seconds"])
        self.assertAlmostEqual(sum(three["features"]["velocity_pp_per_hour"]), 0.)
        self.assertEqual(three["features"]["company_dispersion_min_pp"], 0.)

    def test_process_features_rejects_company_change_and_duplicate_times(self):
        point = observation(record(fixture()), target(), as_of=self.cutoff)
        second = deepcopy(point)
        second["captured_at"] = "2099-11-07T20:20:00+08:00"
        second["panels"]["欧赔"] = {"C": second["panels"]["欧赔"]["A"]}
        self.assertFalse(process_features([point, second])["available"])
        self.assertEqual(process_features([point, point])["reason"],
                         "duplicate_or_invalid_observation_time")

    def test_observe_process_deduplicates_and_rejects_same_time_conflict(self):
        now = datetime.now(timezone.utc)
        kickoff = now + timedelta(hours=3)
        actual_target = target()
        actual_target["kickoff"] = kickoff.isoformat()
        with tempfile.TemporaryDirectory() as root:
            repository = RevisionRepository(root)
            for price in (2., 2.1):
                captured = (now - timedelta(minutes=20)).isoformat()
                source = fixture(captured)
                source.update(kickoff=kickoff.isoformat(), match_date=kickoff.astimezone(
                    timezone(timedelta(hours=8))).date().isoformat())
                for company in source["欧赔"]["companies"]:
                    company["final"]["home"] = price
                body = record(source, captured)["payload"]
                repository.append("raw_market_capture", "123", body)
            result = observe_process(repository, actual_target,
                                     as_of=(now + timedelta(minutes=1)).isoformat())
            self.assertEqual(result["reason"], "same_time_quote_conflict")
            self.assertFalse(result["available"])
            self.assertFalse(result["model_consumed"])

    def test_freeze_rejects_invalid_or_finished_target_without_writing(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(ValueError, "process_freeze_target_invalid"):
                freeze_process(root, {})
            ended = target()
            ended["kickoff"] = "2000-01-01T00:00:00+08:00"
            with self.assertRaisesRegex(ValueError, "pre_kickoff"):
                freeze_process(root, ended)
            self.assertFalse(RevisionRepository(root).path.exists())

    def test_capture_observation_missing_kickoff_preserves_missing(self):
        source = fixture()
        source["match_time"] = ""
        with tempfile.TemporaryDirectory() as root:
            result = capture_observation(root, source, capture_reference={"record_id": "capture"})
            self.assertEqual(result["status"], "unavailable")
            self.assertFalse(RevisionRepository(root).path.exists())

    def test_record_market_capture_automatically_freezes_two_real_clock_observations(self):
        now = datetime.now(timezone.utc)
        kickoff = now + timedelta(hours=3)
        with tempfile.TemporaryDirectory() as root:
            repository = RevisionRepository(root)
            for minutes in (20, 10):
                source = fixture((now - timedelta(minutes=minutes)).isoformat())
                source.update(kickoff=kickoff.isoformat(), match_date=kickoff.astimezone(
                    timezone(timedelta(hours=8))).date().isoformat())
                ref = record_market_capture(root, source, raw_uri="isolated-test", mode="source_opening")
                self.assertEqual(repository.get_record(ref["record_id"])["kind"], "market_evidence")
            observations = repository.history("market_process_observation", "123")
            self.assertEqual(len(observations), 2)
            self.assertFalse(observations[0]["payload"]["available"])
            final = observations[-1]["payload"]
            self.assertTrue(final["available"])
            self.assertFalse(final["model_consumed"])
            self.assertFalse(final["production_qualified"])
            self.assertEqual(final["input_sha256"],
                             digest({k: v for k, v in final.items() if k != "input_sha256"}))

    def test_record_market_capture_observation_failure_is_isolated(self):
        with tempfile.TemporaryDirectory() as root:
            with patch("domain.market_process.capture_observation", autospec=True,
                       side_effect=RuntimeError("isolated failure")) as companion:
                with self.assertLogs("domain.evidence_records", level="WARNING"):
                    ref = record_market_capture(root, fixture(), raw_uri="isolated-test",
                                                mode="source_opening")
                companion.assert_called_once()
            self.assertEqual(RevisionRepository(root).get_record(ref["record_id"])["kind"],
                             "market_evidence")
