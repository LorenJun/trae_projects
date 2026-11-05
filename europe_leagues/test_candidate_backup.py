"""候选备份须复读原文字节与类型化引用，恢复不授予生产资格。"""
from copy import deepcopy
from datetime import timedelta
import unittest

from storage.backup import backup_ledger, restore_ledger, verify_ledger
import test_candidate_evaluation as candidate_fixture

fixture_clock = candidate_fixture.fixture_clock


class CandidateBackupTest(unittest.TestCase):
    setUp = candidate_fixture.CandidateEvaluationTest.setUp
    register = candidate_fixture.CandidateEvaluationTest.register
    inputs = candidate_fixture.CandidateEvaluationTest.inputs
    freeze = candidate_fixture.CandidateEvaluationTest.freeze
    result = candidate_fixture.CandidateEvaluationTest.result

    def test_complete_candidate_backup_restores_without_local_artifacts(self):
        plan = self.register()
        frozen = self.freeze(plan, 0)
        self.assertEqual(frozen["status"], "FROZEN")
        backup = self.root / "candidate.sqlite3"
        saved = backup_ledger(self.root, backup)
        target = self.root / "recovered"
        restored = restore_ledger(backup, target)
        self.assertEqual(saved["records"], restored["records"])
        self.assertFalse(restored["sot_switched"])
        self.assertFalse((target / "model.json").exists())

    def test_orphan_plan_cannot_be_backed_up(self):
        plan = deepcopy(self.plan)
        plan["artifact_objects"] = {}
        with fixture_clock(self.start - timedelta(days=1)):
            self.repository.append("candidate_plan", plan["plan_id"], plan)
        with self.assertRaisesRegex(ValueError, "backup_candidate"):
            verify_ledger(self.repository.path)

    def test_attempt_missing_plan_cannot_be_backed_up(self):
        with fixture_clock(self.start):
            self.repository.append("candidate_attempt", "absent:fixture-0", {
                "schema": 1, "mode": "CANDIDATE_FROZEN", "scope": "internal",
                "plan": {"record_id": "absent", "payload_hash": "absent"},
                "fixture_id": "fixture-0", "status": "BLOCKED", "reasons": ["missing"],
                "input_object": {}, "run_as_of": self.start.isoformat()})
        with self.assertRaisesRegex(ValueError, "backup_candidate"):
            verify_ledger(self.repository.path)

    def test_receipt_missing_attempt_cannot_be_restored(self):
        with fixture_clock(self.start):
            self.repository.append("candidate_receipt", "absent:fixture-0", {
                "schema": 1, "mode": "CANDIDATE_FROZEN", "scope": "internal",
                "attempt": {"record_id": "absent", "payload_hash": "absent"},
                "input_object": {}, "saved_at": self.start.isoformat(),
                "observed_at": self.start.isoformat(), "production_delivery": False})
        target = self.root / "refused"
        with self.assertRaisesRegex(ValueError, "backup_candidate"):
            restore_ledger(self.repository.path, target)
        self.assertFalse((target / ".okooo-scraper/runtime/v2_records.sqlite3").exists())

    def test_acceptance_missing_queue_cannot_be_backed_up(self):
        plan = self.register()
        with fixture_clock(self.start + timedelta(days=2)):
            self.repository.append("candidate_acceptance", self.plan["plan_id"], {
                "schema": 1, "mode": "CANDIDATE_FROZEN", "scope": "internal",
                "plan": plan, "trial": 1, "samples": [], "label_cutoff": self.start.isoformat(),
                "recomputed": {"passed": True}, "production_delivery": False})
        with self.assertRaisesRegex(ValueError, "backup_candidate"):
            verify_ledger(self.repository.path)
