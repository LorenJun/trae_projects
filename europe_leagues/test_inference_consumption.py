"""真实快照/内容对象的调用绑定、恢复与拒绝越界。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import ast
import math
import sys
import warnings

from domain.evidence_records import freeze_run_inputs
from domain.inference_consumption import (
    FUSION_ARGUMENTS, record_inference_consumption, resolve_inference_consumption,
    observe_workflow_consumption,
)
from domain.feature_registry import market_residual_probabilities
from domain.publication import validate_for_publication
from storage.backup import backup_ledger, restore_ledger
from storage.revisions import RevisionConflict, RevisionRepository


class InferenceConsumptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "project"
        self.root.mkdir()
        self.path = self.root / "test_league/team.json"
        self.path.parent.mkdir()
        self.path.write_bytes('{"球队":"A"}\r\n'.encode())
        self.repository = RevisionRepository(self.root)
        self.frozen = freeze_run_inputs(self.root, league="test_league", match_date="2030-01-01",
                                       current_odds={}, analysis_context={})
        file = self.frozen["snapshot"]["files"]["test_league/team.json"]
        self.arguments = {name: None for name in FUSION_ARGUMENTS}
        self.arguments.update(home_team="A", away_team="B", home_xg=1.25, expected_goals=(1.2, .8))
        self.observation = {
            "snapshot_id": self.frozen["record_id"], "fusion_calls": [self.arguments],
            "file_inputs": {str(self.path.resolve()): {"sha256": file["sha256"]}},
            "code": {"transform.py": "def f():\r\n    return 1\n"},
            "scopes": ["fusion"], "uncovered_scopes": ["native_dependencies"],
            "core_arguments": {"home_team": "A"}, "postprocess_arguments": {"match_id": "123"}}

    def record(self, observation=None):
        return record_inference_consumption(self.repository, self.frozen,
                                            observation or self.observation, fixture_id=None)

    def resolve(self, reference, repository=None):
        return resolve_inference_consumption(repository or self.repository, reference,
            run_id=self.frozen["run_id"], snapshot_id=self.frozen["record_id"])

    def test_actual_arguments_and_original_bytes_restore_after_source_changes(self):
        reference = self.record()
        self.path.write_text("replacement")
        result = self.resolve(reference)
        self.assertEqual(result["arguments"]["home_xg"], 1.25)
        self.assertEqual(result["arguments"]["expected_goals"], [1.2, .8])
        self.assertEqual(result["transforms"]["transform.py"], self.observation["code"]["transform.py"])
        self.assertTrue(result["payload"]["observation_complete"])
        self.assertFalse(result["production_qualified"])
        self.assertIsNone(result["payload"]["available_at"])
        backup_ledger(self.root, Path(self.tmp.name) / "backup.sqlite3")
        target = Path(self.tmp.name) / "restored"
        restore_ledger(Path(self.tmp.name) / "backup.sqlite3", target)
        self.assertEqual(result, self.resolve(reference, RevisionRepository(target)))

    def test_reference_hash_and_wrong_run_are_rejected(self):
        reference = self.record()
        with self.assertRaises(RevisionConflict):
            self.resolve({**reference, "payload_hash": "invalid"})
        with self.assertRaises(RevisionConflict):
            resolve_inference_consumption(self.repository, reference, run_id="other",
                                          snapshot_id=self.frozen["record_id"])

    def test_missing_fusion_arguments_remain_incomplete(self):
        observation = deepcopy(self.observation)
        del observation["fusion_calls"][0]["home_xg"]
        reference = self.record(observation)
        self.assertFalse(self.repository.get_record(reference["record_id"])["payload"]["observation_complete"])
        with self.assertRaises(RevisionConflict):
            self.resolve(reference)

    def test_changed_observed_fingerprint_never_counts_as_complete(self):
        observation = deepcopy(self.observation)
        observation["file_inputs"][str(self.path.resolve())]["sha256"] = "0" * 64
        reference = self.record(observation)
        self.assertFalse(self.resolve(reference)["payload"]["observation_complete"])

    def test_caller_gate_boolean_cannot_promote_derived_observation(self):
        result = {"inference_consumption": self.record(),
                  "inference_consumption_gate": {"passed": True}}
        validate_for_publication(result, require_identity=False)
        self.assertTrue(result["prediction_blocked"])
        self.assertFalse(result["publication_gate"]["passed"])

    def test_workflow_observes_executed_code_and_preserves_existing_profiler(self):
        events = []
        previous = sys.getprofile()
        def profiler(frame, event, arg):
            if event == "call" and frame.f_code.co_name == "market_residual_probabilities":
                events.append(frame.f_code.co_filename)
        sys.setprofile(profiler)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                with observe_workflow_consumption() as observation:
                    actual = market_residual_probabilities([.4, .3, .3], [0, 0, 0], scale=1)
            self.assertIs(sys.getprofile(), profiler)
            self.assertEqual(len(events), 1)
            self.assertAlmostEqual(actual[0], .4)
            self.assertTrue(any(entry["qualname"] == "market_residual_probabilities"
                                for entry in observation["loaded_transforms"].values()))
            self.assertEqual(observation["loaded_transform_gaps"], [])
            self.assertEqual(observation["code_drift"], [])
        finally:
            sys.setprofile(previous)

    def test_loaded_function_changed_in_memory_has_explicit_source_mismatch(self):
        path = Path(market_residual_probabilities.__code__.co_filename)
        tree = ast.parse(path.read_text())
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                        and node.name == "market_residual_probabilities")
        # 模拟进程仍加载与磁盘原文不同的实现，真实项目文件保持原样。
        compare = next(node for node in ast.walk(function) if isinstance(node, ast.Compare)
                       and isinstance(node.left, ast.Name) and node.left.id == "scale")
        compare.comparators[0].value = -1
        namespace = {"math": math}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), namespace)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            with observe_workflow_consumption() as observation:
                namespace["market_residual_probabilities"]([.4, .3, .3], [0, 0, 0], scale=1)
        self.assertTrue(any(gap.startswith("loaded_transform_source_mismatch:")
                            for gap in observation["loaded_transform_gaps"]))
        reference = self.record({**self.observation,
                                 "loaded_transforms": observation["loaded_transforms"],
                                 "loaded_transform_gaps": observation["loaded_transform_gaps"]})
        restored = self.resolve(reference)
        self.assertFalse(restored["payload"]["observation_complete"])
        self.assertEqual(restored["payload"]["loaded_transforms"],
                         observation["loaded_transforms"])
        self.assertFalse(restored["production_qualified"])

    def test_terminal_arguments_are_immutable_and_run_bound(self):
        observation = deepcopy(self.observation)
        observation.update(workflow_arguments={"match_id": "123"},
                           joint_arguments={"home_lambda": 1.2},
                           risk_arguments={"prediction_blocked": True})
        reference = self.record(observation)
        observation["joint_arguments"]["home_lambda"] = 99
        boundary = self.resolve(reference)["call_boundaries"]
        self.assertEqual(boundary["joint_arguments"]["home_lambda"], 1.2)
        self.assertEqual(boundary["workflow_arguments"]["match_id"], "123")
        self.assertTrue(boundary["risk_arguments"]["prediction_blocked"])

    def test_risk_integer_goal_buckets_and_string_keys_roundtrip_without_collision(self):
        observation = deepcopy(self.observation)
        observation["risk_arguments"] = {
            "joint_candidate": {"totals": {0: .1, 1: .2, "1": .3, 2: .4}},
            "feature_snapshot": {"features": {"xg": {"missing_branch_binding": None}}},
            "metadata": {"_observed_mapping_v1": "ordinary user metadata"}}
        reference = self.record(observation)
        restored = self.resolve(reference)["call_boundaries"]["risk_arguments"]
        self.assertEqual(restored, observation["risk_arguments"])
        self.assertEqual(restored["joint_candidate"]["totals"][1], .2)
        self.assertEqual(restored["joint_candidate"]["totals"]["1"], .3)
        self.assertTrue(self.resolve(reference)["payload"]["observation_complete"])

    def test_nested_credentials_are_rejected_before_any_consumption_append(self):
        observation = deepcopy(self.observation)
        observation["risk_arguments"] = {"joint_candidate": {1: {"authorization": "test-only"}}}
        before = len(self.repository.history("inference_consumption", self.frozen["run_id"]))
        with self.assertRaisesRegex(ValueError, "consumption_sensitive_or_invalid_key"):
            self.record(observation)
        self.assertEqual(len(self.repository.history("inference_consumption", self.frozen["run_id"])), before)


if __name__ == "__main__":
    unittest.main()
