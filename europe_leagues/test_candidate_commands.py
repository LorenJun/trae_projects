"""正式候选入口的控制面投影与崩溃恢复，不写生产结论。"""
from contextlib import contextmanager, ExitStack
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.cli import build_json_result, build_parser
from domain.candidate_commands import (
    candidate_command_response, execute_candidate_action, load_candidate_request,
)
from domain.candidate_evaluation import certify_candidate
from storage.backup import backup_ledger, restore_ledger
from storage.revisions import RevisionRepository
import test_candidate_evaluation as candidate_fixture


@contextmanager
def workflow_clock(at):
    with ExitStack() as stack:
        stack.enter_context(candidate_fixture.fixture_clock(at))
        for name in ("domain.candidate_workflow", "storage.run_dag"):
            clock = stack.enter_context(patch(name + ".datetime", wraps=datetime))
            clock.now.return_value = at
        yield


class CandidateCommandControlTest(unittest.TestCase):
    def test_status_is_readonly_and_does_not_create_ledger(self):
        with TemporaryDirectory() as temporary:
            data = execute_candidate_action(temporary, "status")
            self.assertEqual(sum(data["counts"].values()), 0)
            self.assertFalse(RevisionRepository(temporary).path.exists())
            self.assertEqual(build_parser().parse_args(
                ["candidate-evaluate", "--action", "status", "--json"]).action, "status")

    def test_fixed_projection_drops_accidental_internal_output_and_logs(self):
        data = {"status": "FROZEN", "mode": "CANDIDATE_FROZEN", "fixture_id": "A",
                "candidate": [.5, .3, .2], "calculated": {"final_probabilities": [.5, .3, .2]},
                "stake_fraction": .5, "record": {"record_id": "one", "payload_hash": "hash",
                                               "internal": {"market": [.5, .3, .2]}}}
        output = build_json_result("candidate-evaluate", data, "probabilities leaked", "private")
        self.assertNotIn("captured_stdout", output)
        self.assertNotIn("captured_stderr", output)
        self.assertEqual(output["data"]["status"], "FROZEN")
        self.assertEqual(output["data"]["stake_fraction"], 0)
        self.assertNotIn("candidate", output["data"])
        self.assertNotIn("calculated", output["data"])
        self.assertEqual(set(output["data"]["record"]), {"record_id", "payload_hash"})
        self.assertEqual(candidate_command_response({"status": "PUBLISHED"})["status"], "BLOCKED")

    def test_request_scope_nonfinite_and_control_fields_rejected(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "request.json"
            path.write_text('{"coefficient": NaN}')
            with self.assertRaisesRegex(ValueError, "nonfinite"):
                load_candidate_request(root, "request.json")
            with self.assertRaisesRegex(ValueError, "scope_invalid"):
                load_candidate_request(root, "../outside.json")
            with self.assertRaisesRegex(ValueError, "schema_invalid"):
                execute_candidate_action(root, "freeze", {"as_of": "2035-01-01"})
            with self.assertRaisesRegex(ValueError, "unexpected"):
                execute_candidate_action(root, "status", {})
            self.assertFalse(RevisionRepository(root).path.exists())


class CandidateWorkflowTest(unittest.TestCase):
    setUp = candidate_fixture.CandidateEvaluationTest.setUp
    register = candidate_fixture.CandidateEvaluationTest.register
    inputs = candidate_fixture.CandidateEvaluationTest.inputs
    freeze = candidate_fixture.CandidateEvaluationTest.freeze
    result = candidate_fixture.CandidateEvaluationTest.result

    def request(self, plan, index=0, **options):
        market, features = self.inputs(index, **options)
        return {"plan": plan, "fixture_id": "fixture-" + str(index),
                "market": market, "features": features}

    def test_dag_restart_reuses_one_attempt_and_rereads_receipt(self):
        plan = self.register()
        request = self.request(plan)
        with workflow_clock(self.start):
            first = execute_candidate_action(self.root, "run", request)
            second = execute_candidate_action(self.root, "run", request)
        self.assertEqual(first["status"], "FROZEN", first)
        self.assertEqual(second, first)
        self.assertEqual(len(self.repository.list_records("candidate_attempt")), 1)
        self.assertEqual(len(self.repository.list_records("candidate_receipt")), 1)
        self.assertEqual(len(self.repository.list_records("dag_event")), 4)
        self.assertEqual(self.repository.list_records("model_activation"), [])
        self.assertEqual(self.repository.list_records("published_prediction"), [])

    def test_blocked_checkpoint_is_retained_and_does_not_retry_trial(self):
        plan = self.register()
        request = self.request(plan, unverified=True)
        with workflow_clock(self.start):
            first = execute_candidate_action(self.root, "run", request)
            second = execute_candidate_action(self.root, "run", request)
        self.assertEqual(first["status"], "BLOCKED", first)
        self.assertEqual(second, first)
        self.assertEqual(len(self.repository.list_records("candidate_attempt")), 1)
        self.assertEqual(self.repository.list_records("candidate_receipt"), [])

    def test_crash_after_freeze_before_dag_reuses_original_trial(self):
        plan = self.register()
        request = self.request(plan)
        with workflow_clock(self.start):
            direct = execute_candidate_action(self.root, "freeze", request)
            resumed = execute_candidate_action(self.root, "run", request)
        self.assertEqual(direct["record"]["record_id"], resumed["record"]["record_id"])
        self.assertEqual(resumed["status"], "FROZEN")
        self.assertEqual(len(self.repository.list_records("candidate_attempt")), 1)

    def test_checkpoint_before_due_refuses_without_dag_or_attempt(self):
        plan = self.register()
        request = self.request(plan)
        with workflow_clock(self.start - timedelta(seconds=1)):
            with self.assertRaisesRegex(ValueError, "not_due"):
                execute_candidate_action(self.root, "run", request)
        self.assertEqual(self.repository.list_records("dag_run"), [])
        self.assertEqual(self.repository.list_records("candidate_attempt"), [])

    def test_full_acceptance_backup_restores_refs_but_no_execution_permission(self):
        plan = self.register()
        samples = []
        for index in range(2):
            frozen = self.freeze(plan, index)
            samples.append({"fixture_id": "fixture-" + str(index), "attempt": frozen["record"],
                            "result": self.result(index)})
        cutoff = self.start + timedelta(days=2)
        with candidate_fixture.fixture_clock(cutoff):
            proof = certify_candidate(self.root, plan, samples, label_cutoff=cutoff.isoformat())
        backup = self.root / "acceptance.sqlite3"
        saved = backup_ledger(self.root, backup)
        self.assertEqual(saved["candidate_preservation"]["records"], 6)
        recovered = self.root / "recovered"
        restored = restore_ledger(backup, recovered)
        self.assertFalse(restored["candidate_preservation"]["execution_authorized"])
        records = RevisionRepository(recovered)
        self.assertEqual(records.get(proof["record_id"]), self.repository.get(proof["record_id"]))
        self.assertEqual(records.list_records("model_activation"), [])
