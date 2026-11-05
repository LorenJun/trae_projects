"""内容对象的真实落盘、跨运行恢复与完整性检查。"""
import base64
from copy import deepcopy
import gzip
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from domain.evidence_records import freeze_run_inputs
from storage.backup import backup_ledger, restore_ledger, verify_ledger
from storage.frozen_inputs import bind_snapshot, open as frozen_open, release_snapshot
from storage.input_objects import load_input_object, load_run_snapshot, store_input_object
from storage.revisions import RevisionConflict, RevisionRepository


class InputObjectsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(release_snapshot)
        self.root = Path(self.tmp.name) / "project"
        self.root.mkdir()
        self.records = RevisionRepository(self.root)
        self.path = self.root / "test_league/team.json"
        self.path.parent.mkdir()
        self.raw = '中文🌍\r\n{"p":0.25}\n'.encode("utf-8")
        self.path.write_bytes(self.raw)

    def freeze(self):
        return freeze_run_inputs(self.root, league="test_league", match_date="2030-01-01",
                                 current_odds={}, analysis_context={})

    def store(self, text):
        with self.records.transaction() as connection:
            return store_input_object(self.records, text, connection=connection)

    def test_two_runs_reuse_objects_and_restart_reads_original_bytes(self):
        first, second = self.freeze(), self.freeze()
        self.assertNotEqual(first["record_id"], second["record_id"])
        self.assertEqual(len(self.records.list_records("input_object")), 1)
        persisted = self.records.get(first["record_id"])
        self.assertNotIn("text", persisted["files"]["test_league/team.json"])
        self.path.write_text("replacement")
        reloaded = load_run_snapshot(RevisionRepository(self.root), first["record_id"])
        bind_snapshot(reloaded)
        with frozen_open(self.path, "rb") as stream:
            self.assertEqual(stream.read(), self.raw)
        self.assertEqual(reloaded["payload_hash"], first["payload_hash"])

    def test_changed_content_gets_new_object_and_old_run_remains_readable(self):
        first = self.freeze()
        self.path.write_text("new content")
        second = self.freeze()
        self.assertEqual(len(self.records.list_records("input_object")), 2)
        self.assertEqual(load_run_snapshot(self.records, first["record_id"])["snapshot"]
                         ["files"]["test_league/team.json"]["text"].encode(), self.raw)
        self.assertEqual(load_run_snapshot(self.records, second["record_id"])["snapshot"]
                         ["files"]["test_league/team.json"]["text"], "new content")

    def test_empty_object_roundtrip(self):
        self.assertEqual(load_input_object(self.records, self.store("")), "")

    def test_reference_identity_hash_and_size_mismatch_are_rejected(self):
        reference = self.store(self.raw.decode())
        for field, value in (("record_id", "missing"), ("payload_hash", "0" * 64),
                             ("raw_sha256", "0" * 64), ("raw_bytes", 1)):
            with self.subTest(field=field), self.assertRaises(RevisionConflict):
                load_input_object(self.records, {**reference, field: value})

    def test_corrupt_compression_and_content_rejected_even_with_valid_ledger_hash(self):
        raw_hash = hashlib.sha256(self.raw).hexdigest()
        for data in (base64.b64encode(b"not gzip").decode(),
                     base64.b64encode(gzip.compress(b"other")).decode(), "%%%"):
            payload = {"codec": "gzip_base64_v1", "raw_sha256": raw_hash,
                       "raw_bytes": len(self.raw), "data": data}
            ref = self.records.append("input_object", raw_hash, payload)
            with self.assertRaises(RevisionConflict):
                load_input_object(self.records, {**ref, "raw_sha256": raw_hash,
                                                "raw_bytes": len(self.raw)})

    def test_snapshot_entity_and_object_binding_are_verified(self):
        frozen = self.freeze()
        snapshot = self.records.get(frozen["record_id"])
        wrong = self.records.append("run_snapshot", "other-run", snapshot)
        with self.assertRaises(RevisionConflict):
            load_run_snapshot(self.records, wrong["record_id"])
        changed = deepcopy(snapshot)
        changed["files"]["test_league/team.json"]["sha256"] = "0" * 64
        wrong = self.records.append("run_snapshot", changed["run_id"], changed)
        with self.assertRaises(RevisionConflict):
            load_run_snapshot(self.records, wrong["record_id"])

    def test_legacy_snapshot_is_still_readable(self):
        snapshot = {"schema_version": 1, "run_id": "legacy", "run_as_of": "2026-01-01T00:00:00+08:00",
                    "files": {"team": {"text": self.raw.decode(), "sha256": hashlib.sha256(self.raw).hexdigest(),
                                       "source_path": str(self.path)}}}
        reference = self.records.append("run_snapshot", "legacy", snapshot)
        self.assertEqual(load_run_snapshot(self.records, reference["record_id"])["snapshot"], snapshot)

    def test_snapshot_transaction_failure_leaves_no_partial_objects(self):
        with patch.object(RevisionRepository, "append_in_transaction",
                          side_effect=RuntimeError("transaction unavailable")):
            with self.assertRaisesRegex(RuntimeError, "transaction unavailable"):
                self.freeze()
        self.assertEqual(self.records.list_records("input_object"), [])
        self.assertEqual(self.records.list_records("run_snapshot"), [])

    def test_backup_restore_contains_all_content_objects(self):
        first = self.freeze()
        self.path.write_text("next version")
        second = self.freeze()
        backup = self.root / "backup.sqlite3"
        backup_ledger(self.root, backup)
        recovered_root = self.root / "recovered"
        restore_ledger(backup, recovered_root)
        recovered = RevisionRepository(recovered_root)
        self.assertEqual(verify_ledger(recovered.path)["records"], 4)
        for reference in (first, second):
            self.assertEqual(load_run_snapshot(recovered, reference["record_id"]),
                             load_run_snapshot(self.records, reference["record_id"]))

    def test_backup_rejects_object_with_valid_payload_hash_but_wrong_raw_content(self):
        raw_hash = hashlib.sha256(self.raw).hexdigest()
        self.records.append("input_object", raw_hash, {
            "codec": "gzip_base64_v1", "raw_sha256": raw_hash, "raw_bytes": len(self.raw),
            "data": base64.b64encode(gzip.compress(b"wrong")).decode()})
        with self.assertRaises(ValueError):
            verify_ledger(self.records.path)


if __name__ == "__main__":
    unittest.main()
