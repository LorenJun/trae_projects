"""真实文件和隔离账本验证；全部赛事/资格为夹具，不写生产预测。"""
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from domain.evidence_dependencies import dependency_audit, candidate_evidence_audit
from domain.feature_registry import record_strength_features
from domain.market_capture import attach_captured_chain
from domain.market_chain import assess_market_chain
from domain.prediction_evidence import BEIJING
from domain.risk_support import similarity_support
from domain.schedule_revision_capture import record_schedule_projection
from domain.uncertainty import paired_validation_intervals, time_block_interval
from okooo_live_snapshot import extract_current_odds
from storage.archive import archive_report_scope, PredictionArchiveStore
from storage.fixtures import FixtureRepository
from storage.revisions import digest, RevisionRepository
from test_v2_contracts import qualified_fixture


class CaptureStatisticsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.clock = datetime.now(BEIJING)
        self.records = RevisionRepository(self.root)

    def test_report_fixed_version_and_stale_writer_merge(self):
        store = PredictionArchiveStore(self.root)
        store.save({"a": {"winner": "home"}})
        first, second = store.load(), store.load()
        with archive_report_scope():
            frozen = store.load()
            self.assertFalse(hasattr(frozen, "baseline"))
            second["b"] = {"winner": "draw"}
            with self.assertRaisesRegex(RuntimeError, "read_only"):
                store.save(second)
            with patch("storage.archive.read_snapshot", side_effect=AssertionError("unexpected_copy")):
                self.assertIs(store.load(), frozen)
        first["a"]["winner"] = "away"
        store.save(first)
        second["b"] = {"winner": "draw"}
        store.save(second)
        self.assertEqual(store.load(), {"a": {"winner": "away"}, "b": {"winner": "draw"}})

    def test_report_scope_resets_after_exception(self):
        store = PredictionArchiveStore(self.root)
        store.save({"a": {}})
        with self.assertRaises(ValueError):
            with archive_report_scope():
                store.load()
                raise ValueError("report_failed")
        value = store.load()
        self.assertTrue(hasattr(value, "baseline"))
        value["b"] = {}
        store.save(value)

    def source_payload(self):
        snapshot, policy, _ = qualified_fixture(self.clock)
        for market in ("欧赔", "亚值", "大小球"):
            block = snapshot[market]
            block["company_mode"] = "single_company"
            block["companies"] = [{"initial": block["initial"], "final": block["latest_as_of"]}]
        return snapshot, policy

    def test_market_native_metadata_survives_extraction(self):
        snapshot, policy = self.source_payload()
        result = attach_captured_chain(snapshot, raw_reference={"record_id": "raw"},
                                       captured_at=self.clock.isoformat())
        self.assertTrue(result["passed"], result)
        extracted = extract_current_odds(snapshot)
        gate = assess_market_chain(extracted, as_of=self.clock, policy=policy)
        self.assertTrue(gate["passed"], gate)
        self.assertEqual(extracted["大小球"]["latest_as_of"]["source_snapshot_id"], "raw")

    def test_capture_does_not_use_capture_clock_as_native_quote(self):
        snapshot, _ = self.source_payload()
        snapshot["欧赔"]["companies"][0]["final"].pop("quote_at")
        result = attach_captured_chain(snapshot, raw_reference={"record_id": "raw"},
                                       captured_at=self.clock.isoformat())
        self.assertFalse(result["passed"])
        self.assertIn("欧赔.latest_as_of:native_quote_time_unverified", result["errors"])

    def test_consensus_cannot_become_executable_company(self):
        snapshot, _ = self.source_payload()
        snapshot["欧赔"]["company_mode"] = "multi_company_consensus"
        snapshot["欧赔"]["companies"][0]["initial"]["bookmaker"] = "99家平均"
        snapshot["欧赔"]["companies"][0]["final"]["bookmaker"] = "99家平均"
        self.assertFalse(attach_captured_chain(
            snapshot, raw_reference={"record_id": "raw"}, captured_at=self.clock.isoformat())["passed"])

    def test_time_blocks_keep_same_day_dependence_and_are_deterministic(self):
        rows = [{"match_date": "2030-01-01", "value": 0}] * 100 + [
            {"match_date": "2030-01-02", "value": 1}] * 100
        first = time_block_interval(rows)
        self.assertEqual(first, time_block_interval(list(reversed(rows))))
        self.assertEqual(first["block_count"], 2)
        self.assertEqual((first["lower"], first["upper"]), (0, 1))
        self.assertFalse(time_block_interval(rows[:100])["available"])

    def test_weighted_interval_and_nonfinite_rejection(self):
        rows = [{"match_date": "2030-01-01", "value": 0, "weight": 1},
                {"match_date": "2030-01-02", "value": 1, "weight": 9}]
        self.assertAlmostEqual(time_block_interval(rows)["estimate"], .9)
        with self.assertRaisesRegex(ValueError, "sample_invalid"):
            time_block_interval([{**rows[0], "value": float("nan")}])

    def sample(self, **changes):
        item = {"league": "test", "rules": "90_minutes", "phase": "T-1h", "weight": 1,
                "outcome": 1, "match_date": "2020-01-01", "verified": True,
                "event_time": "2020-01-01T00:00:00+08:00",
                "first_seen_at": "2020-01-01T00:00:00+08:00",
                "available_at": "2020-01-02T00:00:00+08:00",
                "baseline": {"home_win": .6, "draw": .2, "away_win": .2},
                "candidate": {"home_win": .2, "draw": .6, "away_win": .2}, "actual": "home"}
        item.update(changes)
        return item

    def test_paired_validation_reports_harmed_wins_and_excludes_same_day(self):
        rows = [self.sample(), self.sample(match_date="2020-01-02"),
                self.sample(match_date="2020-01-03")]
        report = paired_validation_intervals(rows, league="test", cutoff_date="2020-01-03",
                                             as_of=self.clock, repetitions=200)
        self.assertEqual(report["paired_count"], 2)
        self.assertEqual(report["intervals"]["correct_win_loss_harmed"]["estimate"], 1)
        self.assertEqual(report["intervals"]["draw_fp_delta"]["estimate"], 1)
        self.assertFalse(report["deployment_authorized"])

    def test_similarity_requires_ess_labels_and_distinct_time_blocks(self):
        policy = {"qualified": True, "minimum_n": 2, "minimum_ess": 2, "minimum_blocks": 2}
        query = dict(league="test", rules="90_minutes", phase="T-1h", cutoff_date="2020-01-03",
                     as_of=self.clock, policy=policy)
        self.assertFalse(similarity_support([self.sample(), self.sample()], **query)[
            "probability_adjustment_authorized"])
        support = similarity_support([self.sample(), self.sample(match_date="2020-01-02")], **query)
        self.assertTrue(support["probability_adjustment_authorized"])
        self.assertEqual(support["ess"], 2)

    def test_dependency_shared_upstream_and_cycles(self):
        graph = {"market": {"evidence_ids": ["quote"]},
                 "lambda": {"depends_on": ["market"]},
                 "poisson": {"depends_on": ["lambda"]},
                 "bayesian": {"depends_on": ["poisson"]}}
        report = dependency_audit(graph)
        pair = next(pair for pair in report["pairs"] if {pair["left"], pair["right"]} == {"poisson", "bayesian"})
        self.assertEqual(pair["shared_evidence_count"], 1)
        self.assertFalse(pair["independent_proven"])
        with self.assertRaisesRegex(ValueError, "cycle"):
            dependency_audit({"a": {"depends_on": ["b"]}, "b": {"depends_on": ["a"]}})

    def test_candidate_audit_preserves_rejection_without_authorizing_new_policy(self):
        report = candidate_evidence_audit(
            [{"stage": "draw", "source_group": "market", "evidence": ["raw"], "reason": "second_flip_blocked"}],
            baseline={"home_win": .6, "draw": .2, "away_win": .2}, manifest=None, evidence_bindings={})
        candidate = report["candidates"][0]
        self.assertEqual(candidate["retained_reason"], "second_flip_blocked")
        self.assertFalse(candidate["qualified_for_new_arbitration"])

    def test_strength_capture_unknown_upstream_stays_unqualified(self):
        reference = record_strength_features(
            self.root, {"home": {"attack": 1.2, "defense": 1}, "away": {"attack": 1, "defense": 1}},
            fixture_id="test-fixture", cutoff_date="2030-01-01", provider_version="test")
        self.assertEqual(len(reference), 4)
        payload = self.records.get(reference["home_attack"]["record_id"])
        self.assertEqual(payload["value"], 1.2)
        self.assertFalse(payload["verified"])
        self.assertIsNone(payload["available_at"])

    def test_schedule_change_keeps_fixture_id_and_cancels_run(self):
        fixtures = FixtureRepository(self.root)
        original = {"league": "la_liga", "season": "2026-27", "home_team": "A", "away_team": "B",
                    "kickoff": "2030-01-01T20:00:00+08:00", "status": "scheduled"}
        proof = self.records.append("fixture_evidence", "okooo:123", {
            "fixture": original, "verified": True, "available_at": self.clock.isoformat()})
        first = fixtures.revise(original, provider="okooo", provider_id="123",
                                evidence_id=proof["record_id"], now=datetime.now(BEIJING).isoformat(), key="first")
        from storage.run_dag import RunDAG
        dag = RunDAG(self.root)
        dag.create(run_id="run", as_of=self.clock.isoformat(), deadline="2030-01-01T20:00:00+08:00",
                   inputs={"fixture_id": first["fixture_id"]}, nodes={"predict": []})
        raw = "7m raw fixture data"
        source = SimpleNamespace(home_team="A", away_team="B", date="2030-01-02", time="20:00",
                                 finished=False, provenance={"source_uri": "https://data.7m.com.cn/fixture.js",
                                 "raw_text": raw, "raw_hash": digest(raw), "captured_at": self.clock.isoformat()})
        outcome = record_schedule_projection(
            self.root, league="la_liga", original="| 2030-01-01 | 20:00 | A | - | B | |\n",
            proposed="| 2030-01-02 | 20:00 | A | - | B | |\n", source_matches=[source])
        self.assertEqual(outcome[0]["reason"], "revised_and_dependents_revoked")
        self.assertEqual(outcome[0]["revision"]["fixture_id"], first["fixture_id"])
        self.assertEqual(dag.execute("run", "predict", lambda *_a, **_k: {})["status"], "CANCELLED")

    def test_schedule_without_native_source_retains_unknown_mapping(self):
        source = SimpleNamespace(home_team="A", away_team="B", date="2030-01-02",
                                 time="20:00", finished=False, provenance=None)
        outcome = record_schedule_projection(
            self.root, league="la_liga", original="| 2030-01-01 | 20:00 | A | - | B | |\n",
            proposed="| 2030-01-02 | 20:00 | A | - | B | |\n", source_matches=[source])
        self.assertEqual(outcome[0]["reason"], "source_time_or_identity_unverified")
        self.assertEqual(self.records.list_records("provider_mapping"), [])
