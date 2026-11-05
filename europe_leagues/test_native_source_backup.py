"""原生观察的原文闭包与隔离恢复；不改源事实或提升模型资格。"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from domain.native_source_facts import load_native_source_batch, record_native_source_facts
from storage.backup import backup_ledger, restore_ledger, verify_ledger
from storage.input_objects import store_input_object
from scripts.audit_native_source_facts import audit, recover
from storage.revisions import RevisionRepository
import test_native_source_facts as native_tests


class NativeSourceBackupTest(unittest.TestCase):
    def setUp(self):
        self.fixture = native_tests.NativeSourceFactsTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        self.repository = self.fixture.repository
        self.ref, self.body = self.fixture.batch({"dates": [self.fixture.row]})

    def test_complete_backup_restore_preserves_original_bytes_and_clocks(self):
        kinds = ("source_response", "input_object", "native_source_fact", "native_source_batch")
        original = [row for kind in kinds for row in self.repository.list_records(kind)]
        with TemporaryDirectory() as directory:
            scratch = Path(directory)
            backup = backup_ledger(self.root, scratch / "copy.sqlite3")
            result = restore_ledger(scratch / "copy.sqlite3", scratch / "restored")
            recovered = RevisionRepository(scratch / "restored")
            restored_rows = [row for kind in kinds for row in recovered.list_records(kind)]
            self.assertEqual(original, restored_rows)
            self.assertTrue(backup["native_preservation"]["preservation_only"])
            self.assertFalse(result["native_preservation"]["model_qualification_authorized"])
            self.assertFalse(result["sot_switched"])
            self.assertTrue(load_native_source_batch(recovered, self.ref)["source_rows_reverified"])

    def test_orphan_fact_is_rejected_before_backup(self):
        fact = deepcopy(self.fixture.fact(self.body))
        self.repository.append("native_source_fact", "orphan", {**fact, "native_event_id": "12"})
        with self.assertRaisesRegex(ValueError, "backup_native_orphan"):
            verify_ledger(self.repository.path)

    def test_missing_source_reference_is_rejected(self):
        body = {**self.body, "source_response": {"record_id": "absent", "payload_hash": "wrong"}}
        self.repository.append("native_source_batch", "invalid-source", body)
        with self.assertRaisesRegex(ValueError, "source_response_binding"):
            verify_ledger(self.repository.path)

    def test_transform_object_mismatch_is_rejected(self):
        self.repository.append("native_source_batch", "invalid-transform",
                               {**self.body, "transform_sha256": "0" * 64})
        with self.assertRaisesRegex(ValueError, "backup_native_source_transform"):
            verify_ledger(self.repository.path)

    def test_old_transform_bytes_are_preserved_without_execution_or_qualification(self):
        old_raw = "historical parser bytes; never execute\n"
        old_hash = hashlib.sha256(old_raw.encode()).hexdigest()
        with self.repository.transaction() as connection:
            obj = store_input_object(self.repository, old_raw, connection=connection)
        fact = self.fixture.fact(self.body)
        original = self.repository.get_record(self.body["references"][0]["record_id"])
        ref = self.repository.append("native_source_fact", original["entity"],
                                     {**fact, "transform_sha256": old_hash})
        batch = self.repository.get_record(self.ref["record_id"])
        self.repository.append("native_source_batch", batch["entity"], {
            **batch["payload"], "transform_sha256": old_hash, "transform_object": obj, "references": [ref]})
        verified = verify_ledger(self.repository.path)["native_preservation"]
        self.assertEqual(verified["current_transform_reparsed"], 1)
        self.assertEqual(verified["historical_transform_preserved"], 1)
        self.assertFalse(verified["model_qualification_authorized"])

    def test_real_audit_adapter_and_selected_recovery_use_original_references(self):
        source = self.body["source_response"]
        source_report = self.root / "source.json"
        source_report.write_text(json.dumps({"rows": [{"status": "CAPTURED", "provider": "understat",
            "entity": "EPL:2026", "reference": source}]}))
        audit_path = self.root / "audit.json"
        report = audit(self.root, source_report, audit_path)
        self.assertEqual(report["parsed_rows"], 1)
        self.assertFalse(report["source_clocks_rewritten"])
        recovery = recover(self.root, audit_path, self.root / "recovery.json")
        self.assertTrue(recovery["scratch_cleaned"])
        self.assertTrue(recovery["original_ids_hashes_times_preserved"])
        self.assertFalse(recovery["model_qualification_granted"])


if __name__ == "__main__":
    unittest.main()
