"""隔离证据恢复不改变原观察或正式恢复资格。"""
from copy import deepcopy
from pathlib import Path
import sqlite3
import unittest

from domain.inference_consumption import record_inference_consumption
from storage.backup import backup_ledger, verify_ledger
from storage.quarantined_evidence import (
    backup_evidence_archive, quarantine_consumption, restore_evidence_archive,
    verify_evidence_archive,
)
from storage.revisions import RevisionRepository
import test_inference_consumption as consumption_fixtures


class TestQuarantinedEvidence(unittest.TestCase):
    def setUp(self):
        consumption_fixtures.InferenceConsumptionTests.setUp(self)
        complete = record_inference_consumption(
            self.repository, self.frozen, self.observation, fixture_id=None)
        self.complete = complete
        self.body = deepcopy(self.repository.get(complete["record_id"]))
        for entry in self.body["consumed_files"].values():
            entry["input_object"] = None
        self.legacy = self.repository.append(
            "inference_consumption", self.frozen["run_id"], self.body)

    def quarantine(self):
        return quarantine_consumption(self.root, self.legacy["record_id"])

    def test_isolated_restore_preserves_original_records_and_frozen_bytes(self):
        before = self.repository.history("inference_consumption", self.frozen["run_id"])
        with self.assertRaisesRegex(ValueError, "consumption_file_invalid"):
            verify_ledger(self.repository.path)
        self.quarantine()
        self.path.write_text("current file replaced after observation")
        backup = Path(self.tmp.name) / "archive.sqlite3"
        saved = backup_evidence_archive(self.root, backup)
        target = Path(self.tmp.name) / "recovered"
        restored = restore_evidence_archive(backup, target)
        self.assertEqual(saved["quarantined_records"], 1)
        self.assertEqual(saved["recovered_binding_count"], 1)
        self.assertEqual(saved["semantic_integrity"], "quarantined")
        self.assertFalse(restored["qualified_for_inference"])
        self.assertFalse(restored["sot_switched"])
        recovered = RevisionRepository(target)
        self.assertEqual(before, recovered.history("inference_consumption", self.frozen["run_id"]))
        self.assertEqual(before, self.repository.history("inference_consumption", self.frozen["run_id"]))
        self.assertTrue(recovered.get(self.legacy["record_id"])["observation_complete"])
        self.assertIsNone(next(iter(recovered.get(self.legacy["record_id"])["consumed_files"].values()))
                          ["input_object"])
        with self.assertRaisesRegex(ValueError, "consumption_file_invalid"):
            verify_ledger(recovered.path)
        with self.assertRaisesRegex(ValueError, "consumption_file_invalid"):
            backup_ledger(self.root, Path(self.tmp.name) / "formal.sqlite3")

    def test_repeated_quarantine_has_one_immutable_proof(self):
        first = self.quarantine()
        self.assertEqual(first, self.quarantine())
        self.assertEqual(len(self.repository.history(
            "consumption_quarantine", self.legacy["record_id"])), 1)

    def test_archive_without_registered_quarantine_leaves_no_copy(self):
        destination = Path(self.tmp.name) / "unproven.sqlite3"
        with self.assertRaisesRegex(ValueError, "consumption_file_invalid"):
            backup_evidence_archive(self.root, destination)
        self.assertFalse(destination.exists())

    def test_self_reported_quarantine_with_missing_binding_is_rejected(self):
        proof = self.quarantine()
        body = deepcopy(self.repository.get(proof["record_id"]))
        body["recovered_bindings"] = {}
        self.repository.append("consumption_quarantine", self.legacy["record_id"], body)
        with self.assertRaisesRegex(ValueError, "quarantine_proof_invalid"):
            verify_evidence_archive(self.repository.path)

    def test_original_hash_conflict_cannot_use_current_file_as_replacement(self):
        body = deepcopy(self.body)
        next(iter(body["consumed_files"].values()))["sha256"] = "0" * 64
        bad = self.repository.append("inference_consumption", self.frozen["run_id"], body)
        with self.assertRaisesRegex(ValueError, "frozen_hash_mismatch"):
            quarantine_consumption(self.root, bad["record_id"])

    def test_removed_frozen_object_is_not_replaced_by_existing_source_file(self):
        snapshot = self.repository.get(self.frozen["record_id"])
        ref = next(iter(snapshot["files"].values()))["input_object"]
        with sqlite3.connect(self.repository.path) as connection:
            connection.execute("DROP TRIGGER immutable_delete")
            connection.execute("DELETE FROM revisions WHERE record_id=?", (ref["record_id"],))
        with self.assertRaisesRegex(ValueError, "input_object_reference_invalid"):
            self.quarantine()
        self.assertEqual(self.repository.list_records("consumption_quarantine"), [])

    def test_promoted_original_cannot_obtain_preservation_quarantine(self):
        body = deepcopy(self.body)
        body["verified"] = True
        bad = self.repository.append("inference_consumption", self.frozen["run_id"], body)
        with self.assertRaisesRegex(ValueError, "identity_or_scope_invalid"):
            quarantine_consumption(self.root, bad["record_id"])

    def test_complete_record_does_not_receive_quarantine(self):
        with self.assertRaisesRegex(ValueError, "null_reference_gap_missing"):
            quarantine_consumption(self.root, self.complete["record_id"])

    def test_restore_refuses_existing_database_and_preserves_destination(self):
        self.quarantine()
        backup = Path(self.tmp.name) / "archive.sqlite3"
        backup_evidence_archive(self.root, backup)
        target = Path(self.tmp.name) / "existing"
        existing = RevisionRepository(target)
        original = existing.append("result", "existing", {"score": "1-0"})
        with self.assertRaises(FileExistsError):
            restore_evidence_archive(backup, target)
        self.assertEqual(existing.get(original["record_id"]), {"score": "1-0"})
        self.assertEqual(existing.list_records("consumption_quarantine"), [])


if __name__ == "__main__":
    unittest.main()
