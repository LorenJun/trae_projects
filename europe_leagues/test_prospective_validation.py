"""Version integrity, whole-day cohort isolation and archive round-trip contracts."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from domain.prospective_validation import (
    daily_validation, execution_manifest, execution_status, fingerprint, freeze_execution,
)
from result_manager_archive import _RMArchiveMixin


class ProspectiveValidationTest(unittest.TestCase):
    def test_daily_markdown_renders_same_native_observations_and_gaps_as_json(self):
        from scripts.build_evidence_daily_report import render
        report = daily_validation({}, before_date="2026-10-30")
        report.update(generated_at="2026-10-29T22:00:00+08:00",
                      current_version_hash="a" * 64, current_version_counts={},
                      operational_evidence={
                          "native_fact_record_counts": {"understat:fixture": 1752},
                          "native_fact_gap_counts": {"canonical_identity_unproven": 1752}})
        text = render(report)
        self.assertIn('"understat:fixture": 1752', text)
        self.assertIn('"canonical_identity_unproven": 1752', text)
        self.assertIn("原生观察不等价于跨源身份、90分钟赛果或模型资格", text)

    def version(self, day="2026-10-20", code="a"):
        manifest = {"schema": "prospective_v1", "code_hashes": {"run.py": code},
                    "config_hashes": {}, "loaded_run_hash": code,
                    "dependency_coverage": "prediction_dependencies_v2"}
        manifest["version_hash"] = fingerprint(manifest)
        p = {"home_win": .5, "draw": .3, "away_win": .2}
        audit = freeze_execution(manifest, {}, league="ligue_1", match_date=day,
                                 stages={"market_fused": p, "final": p}, inputs={"line": 2.5})
        audit["frozen_at"] = day + "T12:00:00"
        audit["payload_hash"] = fingerprint({k: v for k,v in audit.items() if k != "payload_hash"})
        return {"evidence_schema": 1, "generated_at": day+"T12:01:00",
                "recorded_at": day+"T12:02:00", "kickoff_at": day+"T22:00:00",
                "market_quality_gate": {"passed": True}, "final_probabilities": p,
                "execution_provenance": audit}

    def entry(self, match_id, day="2026-10-20", code="a"):
        return {"match_id": match_id, "league": "ligue_1", "match_date": day,
                "home_team": "h"+match_id, "away_team": "a"+match_id,
                "actual_winner": "home", "actual_score": "1-0",
                "prematch_prediction": self.version(day, code)}

    def test_old_certified_records_remain_descriptive_without_backfill(self):
        row = self.entry("one")
        row["prematch_prediction"].pop("execution_provenance")
        report = daily_validation({"one": row}, before_date="2026-10-21")
        self.assertEqual(report["certified_historical_counts"], {"ligue_1": 1})
        self.assertEqual(report["daily_cohorts"], [])
        self.assertNotIn("execution_provenance", row["prematch_prediction"])

    def test_same_day_does_not_train_itself_and_versions_do_not_mix(self):
        archive = {str(i): self.entry(str(i), day, code) for i, (day, code) in enumerate((
            ("2026-10-20", "a"), ("2026-10-20", "a"), ("2026-10-21", "a"),
            ("2026-10-21", "b"), ("2026-10-22", "a"),
        ))}
        report = daily_validation(archive, before_date="2026-10-22")
        rows = report["daily_cohorts"]
        self.assertEqual(sorted((r["samples"],r["prior_cohort_samples"]) for r in rows),
                         [(1,0), (1,2), (2,0)])
        self.assertFalse(report["deployment_authorized"])

    def test_tampered_payload_and_manifest_are_rejected(self):
        row = self.entry("one")
        version = deepcopy(row["prematch_prediction"])
        version["execution_provenance"]["stages"]["final"]["draw"] = .4
        self.assertEqual(execution_status(version, row), "execution_payload_mismatch")
        version = deepcopy(row["prematch_prediction"])
        audit = version["execution_provenance"]
        audit["manifest"]["code_hashes"]["run.py"] = "changed"
        audit["payload_hash"] = fingerprint({k:v for k,v in audit.items() if k != "payload_hash"})
        self.assertEqual(execution_status(version, row), "execution_version_mismatch")

    def test_changed_source_or_different_final_probability_is_not_accepted(self):
        row = self.entry("one")
        version = deepcopy(row["prematch_prediction"])
        version["final_probabilities"] = {"home_win": .6, "draw": .2, "away_win": .2}
        self.assertEqual(execution_status(version,row), "execution_final_mismatch")
        with tempfile.TemporaryDirectory() as dirname:
            path = Path(dirname) / "code.py"
            path.write_text("before")
            stamps = {str(path): (path.stat().st_mtime_ns, path.stat().st_size)}
            path.write_text("after!")
            audit = freeze_execution({}, stamps, league="ligue_1", match_date="2026-10-20",
                                     stages={}, inputs={})
            self.assertFalse(audit["source_stable"])

    def test_runtime_compaction_and_frozen_snapshot_keep_provenance(self):
        audit = self.version()["execution_provenance"]
        source = {"realtime": {"context_applied": {"execution_provenance": audit}},
                  "final_probabilities": self.version()["final_probabilities"]}
        compact = _RMArchiveMixin._compact_realtime_context(source["realtime"])
        self.assertEqual(compact["context_applied"]["execution_provenance"], audit)
        source["realtime"] = compact
        snapshot = _RMArchiveMixin._prediction_version_snapshot(source)
        self.assertEqual(snapshot["execution_provenance"], audit)

    def test_formal_calibration_never_trains_on_other_execution_versions(self):
        from domain.actuarial_calibration import build_calibration, SCHEMA
        current, older = self.entry("one"), self.entry("two", code="b")
        for row in (current, older):
            row["prematch_prediction"]["actuarial_inputs"] = {
                "schema": SCHEMA,
                "draw_probabilities": row["prematch_prediction"]["final_probabilities"],
            }
        code = current["prematch_prediction"]["execution_provenance"]["manifest"]["version_hash"]
        model = build_calibration({"a": current, "b": older}, league="ligue_1",
                                  match_date="2026-10-21", version_hash=code)
        self.assertEqual(model["draw"]["sample_count"], 1)
        self.assertEqual(model["execution_version_hash"], code)
        self.assertFalse(model["draw"]["passed"])

    def test_code_and_config_mutations_change_execution_version(self):
        with tempfile.TemporaryDirectory() as dirname:
            config = Path(dirname) / "config"
            config.mkdir()
            path = config / "policy.json"
            path.write_text('{"weight": 1}')
            a, _ = execution_manifest(dirname, type(self).version)
            path.write_text('{"weight": 2}')
            b, _ = execution_manifest(dirname, type(self).version)
            self.assertNotEqual(a["version_hash"], b["version_hash"])

    def test_collectors_and_external_registry_are_fingerprinted_and_frozen(self):
        import domain.prospective_validation as module
        with tempfile.TemporaryDirectory() as dirname:
            root = Path(dirname) / "europe_leagues"
            (root / "domain").mkdir(parents=True)
            (root / "collectors").mkdir()
            (root / "scripts").mkdir()
            collector = root / "collectors" / "aliasing.py"
            review = root / "scripts" / "build_recent_five_leagues_review.py"
            review.write_text("VERSION = 1")
            registry = root.parent / "agent_runtime_registry.py"
            collector.write_text("VERSION = 1")
            registry.write_text("VERSION = 1")
            with patch.object(module, "__file__", str(root / "domain" / "prospective_validation.py")):
                a, stamps = execution_manifest(root, type(self).version)
                self.assertIn("collectors/aliasing.py", a["code_hashes"])
                self.assertIn("workspace/agent_runtime_registry.py", a["code_hashes"])
                self.assertIn("scripts/build_recent_five_leagues_review.py", a["code_hashes"])
                collector.write_text("VERSION = 22")
                b, _ = execution_manifest(root, type(self).version)
                registry.write_text("VERSION = 333")
                c, _ = execution_manifest(root, type(self).version)
                review.write_text("VERSION = 4444")
                d, _ = execution_manifest(root, type(self).version)
            self.assertNotEqual(a["version_hash"], b["version_hash"])
            self.assertNotEqual(b["version_hash"], c["version_hash"])
            self.assertNotEqual(c["version_hash"], d["version_hash"])
            audit = freeze_execution(a, stamps, league="ligue_1", match_date="2026-10-20",
                                     stages={}, inputs={})
            self.assertFalse(audit["source_stable"])
            self.assertIn(str(collector.resolve()), audit["changed_files"])
            self.assertIn(str(registry.resolve()), audit["changed_files"])
            self.assertIn(str(review.resolve()), audit["changed_files"])

    def test_legacy_partial_manifest_is_descriptive_only(self):
        row = self.entry("old")
        audit = row["prematch_prediction"]["execution_provenance"]
        manifest = audit["manifest"]
        manifest.pop("dependency_coverage")
        manifest["version_hash"] = fingerprint({k: v for k, v in manifest.items()
                                                if k != "version_hash"})
        audit["payload_hash"] = fingerprint({k: v for k, v in audit.items() if k != "payload_hash"})
        self.assertEqual(execution_status(row["prematch_prediction"], row),
                         "incomplete_execution_dependencies")


if __name__ == "__main__":
    unittest.main()
