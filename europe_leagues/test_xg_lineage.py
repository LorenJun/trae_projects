"""真实采集/SoT读取接口的隔离端到端证据核验，不mock引用验证器。"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from domain.evidence_dependencies import feature_dependency_gate
from domain.source_capture import capture_json_response
from domain.xg_lineage import load_xg_lineage, record_xg_lineage, verify_xg_lineage_row
from fetch_understat_team_xg import build_checked_team_xg
from storage.backup import backup_ledger, restore_ledger, verify_ledger
from storage.revisions import RevisionRepository
from test_v2_source_capture import response


class XgLineageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.league = "premier_league"
        self.folder = self.root / self.league
        self.folder.mkdir()
        self.fact = self.folder / "teams_2026-27.md"
        self.raw_fact = "|2026-09-01|20:00|阿森纳|1-0|阿斯顿维拉|MatchID: 123|\r\n"
        self.fact.write_bytes(self.raw_fact.encode())
        self.alias = self.root / "okooo_team_aliases.json"
        self.alias.write_text(json.dumps({self.league: {"阿森纳": ["ARS"]}}, ensure_ascii=False))
        self.native = {"id": "101", "isResult": True, "datetime": "2026-09-01 12:00:00",
                       "h": {"title": "Arsenal"}, "a": {"title": "Aston Villa"},
                       "goals": {"h": "1", "a": "0"}, "xG": {"h": "1.1", "a": ".2"}}
        data, ref = capture_json_response(
            response(json.dumps({"dates": [self.native]}).encode()),
            base_dir=self.root, provider="understat",
            source_url="https://understat.com/getLeagueData/EPL/2026", entity="EPL:2026")
        self.source = {**data, "_source_capture": ref}
        self.repository = RevisionRepository(self.root)

    def build(self):
        return build_checked_team_xg(self.league, self.source, base_dir=self.root, previous={})

    def test_real_score_alias_and_transform_bytes_bound_without_time_upgrade(self):
        table = self.build()
        body = load_xg_lineage(self.repository, table["lineage_reference"])
        evidence = self.repository.get(table["evidence_references"]["101"]["record_id"])
        self.assertEqual(len(body["rows"]), 1)
        self.assertEqual(len(body["transform_sources"]), 6)
        self.assertEqual(body["aliases"][self.league]["ARS"], "阿森纳")
        self.assertEqual(evidence["dependencies"][1], table["lineage_reference"])
        self.assertFalse(evidence["verified"])
        self.assertIsNone(body["native_score_available_at"])
        self.assertIsNone(body["native_alias_available_at"])
        self.assertFalse(feature_dependency_gate(
            self.repository, table["evidence_references"]["101"],
            as_of=datetime.now(timezone.utc).isoformat(), cutoff_date="2026-10-01")["passed"])
        self.assertEqual(self.fact.read_bytes(), self.raw_fact.encode())
        self.assertFalse((self.folder / "team_xg_understat.json").exists())

    def test_missing_alias_file_is_explicit_unqualified_branch(self):
        self.alias.unlink()
        body = load_xg_lineage(self.repository, self.build()["lineage_reference"])
        self.assertEqual(body["alias_input_mode"], "missing_file_empty_mapping")
        self.assertEqual(body["aliases"], {})
        self.assertIsNone(body["available_at"])

    def test_score_row_and_native_identity_tampering_rejected(self):
        table = self.build()
        body = load_xg_lineage(self.repository, table["lineage_reference"])
        row = {**body["rows"]["101"], "source_id": "101"}
        for changed in ({**row, "hg": 3}, {**row, "home": "B"}):
            with self.assertRaisesRegex(ValueError, "derived_row_mismatch"):
                verify_xg_lineage_row(self.repository, body, self.league, changed, self.native)
        with self.assertRaisesRegex(ValueError, "native_team_identity_mismatch"):
            verify_xg_lineage_row(self.repository, body, self.league, row,
                                 {**self.native, "h": {"title": "Aston Villa"}})

    def test_forged_alias_payload_rejected_by_loader_and_backup(self):
        table = self.build()
        record = self.repository.get_record(table["lineage_reference"]["record_id"])
        body = deepcopy(record["payload"])
        body["aliases"][self.league]["ARS"] = "伪造"
        forged = self.repository.append("xg_lineage", record["entity"], body)
        with self.assertRaisesRegex(ValueError, "alias_bytes_mismatch"):
            load_xg_lineage(self.repository, forged)
        with self.assertRaisesRegex(ValueError, "alias_bytes_mismatch"):
            verify_ledger(self.repository.path)

    def test_changed_actual_input_cannot_be_rebound(self):
        before = self.fact.read_bytes()
        observation = {"files": {str(self.fact): {
            "sha256": hashlib.sha256(before).hexdigest(), "byte_length": len(before)}}, "gaps": []}
        self.fact.write_text(self.raw_fact.replace("1-0", "2-0"))
        with self.assertRaisesRegex(ValueError, "actual_reads_incomplete"):
            record_xg_lineage(self.root, self.league, [], observation, {}, {})

    def test_backup_restore_reloads_original_lineage_after_source_file_changes(self):
        table = self.build()
        saved = backup_ledger(self.root, self.root / "backup.sqlite3")
        restore = restore_ledger(self.root / "backup.sqlite3", self.root / "recovered")
        self.fact.write_text("source changed after observation")
        target = RevisionRepository(self.root / "recovered")
        original = self.repository.get_record(table["lineage_reference"]["record_id"])
        self.assertEqual(target.get_record(original["record_id"]), original)
        body = load_xg_lineage(target, table["lineage_reference"])
        self.assertEqual(body["rows"]["101"]["hg"], 1)
        self.assertEqual(saved["records"], restore["records"])
        self.assertFalse(body["deployment_authorized"])


if __name__ == "__main__":
    unittest.main()
