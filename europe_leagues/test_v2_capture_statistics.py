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

    def test_historical_refetch_checks_league_and_kickoff_fields(self):
        from scripts.refetch_accuracy_cohort import audit
        snapshot, _ = self.source_payload()
        snapshot.update(match_id="123", league_code="la_liga", match_date="2026-09-01",
                        match_time="20:00", home_team="A", away_team="B")
        path = self.root / "snapshot.json"
        path.write_text(json.dumps(snapshot))
        record = {"external_match_id": "123", "league": "la_liga", "date": "2026-09-01",
                  "match_time": "20:00", "home": "A", "away": "B"}
        self.assertTrue(audit(path, record)["request_metadata_matches"])
        self.assertEqual(audit(path, {**record, "league": "premier_league"})["status"], "identity_mismatch")
        self.assertEqual(audit(path, {**record, "match_time": "21:00"})["status"], "identity_mismatch")
        snapshot.pop("league_code")
        snapshot.update(league="西甲", match_time="")
        path.write_text(json.dumps(snapshot))
        historical = audit(path, record)
        self.assertTrue(historical["request_metadata_matches"])
        self.assertFalse(historical["captured_kickoff_time_available"])
        self.assertTrue(historical["historical_research_only"])
        self.assertFalse(historical["prematch_training_eligible"])

    def test_refetch_rechecks_overwritten_file_and_keeps_full_denominator(self):
        import gzip
        from scripts.refetch_accuracy_cohort import main
        snapshot, _ = self.source_payload()
        snapshot.update(match_id="123", league_code="la_liga", match_date="2026-09-01",
                        match_time="20:00", home_team="A", away_team="B")
        record = {"match_id": "target", "external_match_id": "123", "league": "la_liga",
                  "date": "2026-09-01", "match_time": "20:00", "home": "A", "away": "B",
                  "source": "absent.json"}
        inputs = self.root / "inputs.gz"
        with gzip.open(inputs, "wt") as stream:
            json.dump({"jobs": [{"record": record}, {"record": {**record, "match_id": "later",
                       "external_match_id": "124", "date": "2026-09-02"}}]}, stream)
        output = self.root / "refetch"
        directory = output / "raw/123"
        directory.mkdir(parents=True)
        raw = directory / "same.json"
        partial = deepcopy(snapshot)
        partial.pop("大小球")
        raw.write_text(json.dumps(partial))
        def capture(command, **options):
            self.assertIn("okooo_save_snapshot.py", command[2])
            self.assertTrue(options["capture_output"])
            fresh = {**snapshot, "captured_at": datetime.now(BEIJING).isoformat()}
            raw.write_text(json.dumps(fresh))
            return SimpleNamespace(returncode=0, stdout="", stderr="", owned_cleanup={"status": "complete"})
        with patch("sys.argv", ["refetch", "--inputs", str(inputs), "--output", str(output), "--limit", "1"]), \
             patch("scripts.refetch_accuracy_cohort.run_owned", side_effect=capture) as runner:
            main()
        runner.assert_called_once()
        manifest = json.loads((output / "fetch_manifest.json").read_text())
        self.assertEqual(manifest["target_count"], 2)
        self.assertEqual(manifest["counts"], {"complete": 1, "pending": 1})

    def test_refetch_access_block_without_snapshot_stops_batch(self):
        import gzip
        from scripts.refetch_accuracy_cohort import main
        record = {"match_id": "target", "external_match_id": "123", "league": "la_liga",
                  "date": "2026-09-01", "home": "A", "away": "B", "source": "absent.json"}
        inputs, output = self.root / "inputs.gz", self.root / "refetch"
        with gzip.open(inputs, "wt") as stream:
            json.dump({"jobs": [{"record": record}, {"record": {**record, "match_id": "later",
                       "external_match_id": "124", "date": "2026-09-02"}}]}, stream)
        blocked = SimpleNamespace(returncode=1, stdout="", stderr="verification_required",
                                  owned_cleanup={"status": "complete"})
        with patch("sys.argv", ["refetch", "--inputs", str(inputs), "--output", str(output)]), \
             patch("scripts.refetch_accuracy_cohort.run_owned", return_value=blocked) as runner:
            main()
        runner.assert_called_once()
        manifest = json.loads((output / "fetch_manifest.json").read_text())
        self.assertEqual(manifest["counts"], {"verification_required": 1, "pending": 1})
        self.assertEqual(manifest["stop_reason"], "human_verification_required")

    def test_accuracy_status_uses_manifest_counts_and_rejects_conflict(self):
        from runtime.latest_accuracy import source_status
        project = self.root / "project"
        (project / "runtime").mkdir(parents=True)
        pointer = {"status": "pending", "season": "2026-27", "reason": "waiting",
                   "fetch_manifest": "manifest.json"}
        (project / "runtime/latest_accuracy_source.json").write_text(json.dumps(pointer))
        manifest = {"target_count": 2, "matches": [{"status": "complete"}, {"status": "pending"}],
                    "counts": {"complete": 1, "pending": 1}, "updated_at": "2026-10-28T20:00:00",
                    "evaluation_mode": "postmatch_refetch_research"}
        path = self.root / "manifest.json"
        path.write_text(json.dumps(manifest))
        result = source_status(project)["historical_refetch"]
        self.assertEqual(result["counts"], manifest["counts"])
        self.assertFalse(result["current_v2_acceptance_evidence"])
        manifest["counts"]["pending"] = 2
        path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "denominator_conflict"):
            source_status(project)

    def test_draw_cover_is_separate_from_direction_hit(self):
        from domain.nightly_validation import miss_diagnostics
        rows = [{"status": "scored", "prediction": "主胜", "actual": "1-1",
                 "direction_hits": 0, "top3_score_hits": 1},
                {"status": "scored", "prediction": "平局", "actual": "2-0",
                 "direction_hits": 0, "top3_score_hits": 0}, {"status": "waiting_result"}]
        result = miss_diagnostics(rows)
        self.assertEqual(result["direction_miss_n"], 2)
        self.assertEqual(result["draw_miss_n"], 1)
        self.assertEqual(result["draw_miss_top3_covered_n"], 1)
        self.assertEqual(result["false_draw_n"], 1)
        self.assertEqual(result["draw_recall"], 0)
        self.assertEqual(result["missing_or_waiting_n"], 1)
        self.assertFalse(result["direction_adjustment_authorized"])

    def test_current_validation_separates_old_authorization_and_target_day(self):
        from scripts.research.research_current_prediction_chain import validation_status
        self.records.append("candidate_night_preregistration", "night", {})
        row = {"league": "la_liga", "match_id": "old", "match_date": "2020-01-01",
               "status": "scored", "prediction": "主胜", "actual": "1-1",
               "direction_hits": 0, "first_score_hits": 0, "top3_score_hits": 1,
               "draw_protection_hit": 1, "source": {"id": "old-freeze"},
               "joint_policy_schema": "legacy_absent",
               "candidate_trial_refs": {"authorization": {"record_id": "old"}}}
        today = {**row, "match_id": "current", "match_date": datetime.now(BEIJING).date().isoformat(),
                 "candidate_trial_refs": {"authorization": {"record_id": "new"}},
                 "joint_policy_schema": "current_joint_score_totals_v2"}
        frozen = {"night": "night", "schedule_n": 2, "prediction_n": 2, "scored_n": 2,
                  "status_counts": {"scored": 2}, "rows": [row, today]}
        health = {"leagues": {"la_liga": {"authorization": {"record_id": "new"},
                                         "delivery_ready": True}}}
        with patch("domain.nightly_validation.review", return_value=frozen), \
             patch("domain.nightly_validation.coverage", return_value={}), \
             patch("domain.prematch_increment.report", return_value={}), \
             patch("runtime.latest_accuracy.source_status", return_value={"status": "pending"}):
            result = validation_status(self.root, health, self.records)
        self.assertEqual(result["current_by_league"]["la_liga"]["scored_n"], 0)
        self.assertEqual(result["candidate_cohorts"]["la_liga:old:legacy_absent"]["metrics"]["n"], 1)
        self.assertFalse(result["candidate_cohorts"]["la_liga:old:legacy_absent"]["current_authorization"])
        self.assertEqual(result["exclusions"]["target_day_or_future"], 1)
