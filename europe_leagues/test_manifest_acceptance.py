"""模型自报验收不能代替不可变独立验收；只在临时账本中复现。"""
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from domain.model_manifest import COMPONENTS, ManifestRegistry, validate_manifest
from domain.prediction_evidence import BEIJING
from storage.revisions import RevisionRepository
from test_v2_contracts import qualified_fixture
from domain.model_acceptance import EvaluationPlanRegistry, package_hash, verify_acceptance
from test_native_fixture_helpers import native_leaf


class ManifestAcceptanceTest(unittest.TestCase):
    def setUp(self):
        self.clock = datetime(2030, 1, 1, 18, tzinfo=BEIJING)
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        _, _, self.manifest = qualified_fixture(self.clock)
        for name in COMPONENTS:
            raw = name.encode()
            item = self.manifest["components"][name]
            (self.root / item["path"]).write_bytes(raw)
            item["sha256"] = hashlib.sha256(raw).hexdigest()
        self.registry = ManifestRegistry(self.root)

    def test_caller_boolean_and_unknown_plan_cannot_activate(self):
        gate = validate_manifest(self.manifest, league="test_league",
                                 as_of=self.clock, base_dir=self.root)
        self.assertFalse(gate["passed"], gate)
        with self.assertRaises(ValueError):
            self.registry.activate(self.manifest, now=self.clock.isoformat())
        self.assertEqual(self.registry.repository.list_records("model_activation"), [])

    def test_self_report_without_repository_cannot_qualify(self):
        gate = validate_manifest(self.manifest, league="test_league", as_of=self.clock)
        self.assertFalse(gate["passed"], gate)

    def test_admission_reports_missing_activation_and_independent_rejection(self):
        empty = self.registry.admission_status("test_league", as_of=self.clock)
        self.assertEqual(empty["reason"], "model_activation_missing")
        self.assertEqual(empty["activation_count"], 0)
        self.registry.repository.append("model_activation", "test_league", self.manifest)
        rejected = self.registry.admission_status("test_league", as_of=self.clock)
        self.assertEqual(rejected["reason"], "model_acceptance_rejected")
        self.assertFalse(rejected["passed"])
        self.assertTrue(rejected["errors"])

    def test_acceptance_missing_schema_or_clock_returns_structured_rejection(self):
        for manifest in (None, {}, {"acceptance": True}):
            self.assertEqual(verify_acceptance(manifest, base_dir=self.root)["errors"],
                             ["manifest_acceptance_missing"])
        gate = verify_acceptance(self.manifest, base_dir=self.root, as_of=None)
        self.assertEqual(gate["errors"], ["manifest_acceptance_clock_invalid"])

    def test_arbitrary_passed_record_is_not_independent_proof(self):
        repository = RevisionRepository(self.root)
        fake = repository.append("unrelated_record", "fixture-only", {
            "passed": True, "mode": "LIVE_FROZEN", "sample_count": 1000})
        manifest = deepcopy(self.manifest)
        manifest["acceptance"]["proof"] = fake
        gate = validate_manifest(manifest, league="test_league",
                                 as_of=self.clock, base_dir=self.root)
        self.assertFalse(gate["passed"], gate)

    def test_empty_self_authored_acceptance_cannot_activate(self):
        repository = RevisionRepository(self.root)
        fake = repository.append("model_acceptance", "fixture-only", {
            "passed": True, "mode": "LIVE_FROZEN", "samples": [],
            "league": "test_league", "evaluation_plan_id": "fixture-only"})
        manifest = deepcopy(self.manifest)
        manifest["acceptance"]["proof"] = fake
        with self.assertRaises(ValueError):
            self.registry.activate(manifest, now=self.clock.isoformat())

    def test_directly_appended_activation_is_revalidated_on_resolve(self):
        self.registry.repository.append("model_activation", "test_league", self.manifest)
        self.assertIsNone(self.registry.resolve("test_league", as_of=self.clock))

    def test_corrupt_component_cannot_be_resolved_from_activation_history(self):
        self.registry.repository.append("model_activation", "test_league", self.manifest)
        (self.root / "risk.bin").write_bytes(b"changed")
        self.assertIsNone(self.registry.resolve("test_league", as_of=self.clock))

    def candidate_binding(self):
        documents = {name: {"component": name} for name in COMPONENTS}
        for name, document in documents.items():
            item = self.manifest["components"][name]
            raw = json.dumps(document).encode()
            (self.root / item["path"]).write_bytes(raw)
            item["sha256"] = hashlib.sha256(raw).hexdigest()
        self.manifest.update(
            training_candidate={"record_id": "candidate", "payload_hash": "frozen"},
            training_candidate_artifact="trained.json")
        return documents, {"record": {"recorded_at": "2020-01-01T00:00:00+08:00",
                                      "payload": {"league": "test_league"}},
                           "deployment_authorized": False}

    def test_provenance_false_does_not_override_independently_accepted_bound_package(self):
        documents, candidate = self.candidate_binding()
        # Isolate the provenance check; independent evidence has its own
        # real-ledger protocol tests below. This is not an acceptance sample.
        with patch("domain.model_acceptance.verify_acceptance",
                   return_value={"passed": True, "errors": []}), \
                patch("domain.training_candidates.TrainingCandidateRegistry") as factory:
            factory.return_value.resolve.return_value = candidate
            factory.return_value.candidate_documents.return_value = {"documents": documents}
            gate = validate_manifest(self.manifest, league="test_league",
                                     as_of=self.clock, base_dir=self.root)
        self.assertTrue(gate["passed"], gate)

    def test_new_file_hash_cannot_hide_changed_registered_coefficients(self):
        documents, candidate = self.candidate_binding()
        item = self.manifest["components"]["model"]
        raw = b'{"component":"different_model"}'
        (self.root / item["path"]).write_bytes(raw)
        item["sha256"] = hashlib.sha256(raw).hexdigest()
        with patch("domain.model_acceptance.verify_acceptance",
                   return_value={"passed": True, "errors": []}), \
                patch("domain.training_candidates.TrainingCandidateRegistry") as factory:
            factory.return_value.resolve.return_value = candidate
            factory.return_value.candidate_documents.return_value = {"documents": documents}
            gate = validate_manifest(self.manifest, league="test_league",
                                     as_of=self.clock, base_dir=self.root)
        self.assertIn("manifest_candidate_component_mismatch:model", gate["errors"])

    def test_bound_research_package_still_requires_independent_acceptance(self):
        documents, candidate = self.candidate_binding()
        with patch("domain.training_candidates.TrainingCandidateRegistry") as factory:
            factory.return_value.resolve.return_value = candidate
            factory.return_value.candidate_documents.return_value = {"documents": documents}
            gate = validate_manifest(self.manifest, league="test_league",
                                     as_of=self.clock, base_dir=self.root)
        self.assertFalse(gate["passed"])
        self.assertIn("manifest_candidate_not_live_qualified", gate["errors"])

    def test_training_provenance_is_part_of_live_package_hash(self):
        self.candidate_binding()
        changed = deepcopy(self.manifest)
        changed["training_candidate"]["payload_hash"] = "different"
        self.assertNotEqual(package_hash(self.manifest), package_hash(changed))


class EvaluationPlanProtocolTest(unittest.TestCase):
    """计划/指标验证独立于样本资格验证；只使用带明确时钟的临时账本。"""
    def setUp(self):
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.clock = datetime(2030, 1, 1, 18, tzinfo=BEIJING)
        _, _, self.manifest = qualified_fixture(self.clock)
        self.manifest["league"] = "la_liga"
        self.records = RevisionRepository(self.root)
        self.plans = EvaluationPlanRegistry(self.root)
        self.plan = {
            "schema": 1, "plan_id": "isolated-protocol", "league": "la_liga",
            "mode": "LIVE_FROZEN", "package_hash": package_hash(self.manifest),
            "windows": deepcopy(self.manifest["windows"]), "fixture_ids": ["fixture-1"],
            "method": "expanding_walk_forward_same_day_exclusive",
            "stopping_rule": "complete_frozen_queue", "max_trials": 1,
            "min_samples": 1, "min_days": 1,
            "limits": {"top1_accuracy": 100, "nll": .5, "brier": .2},
        }

    def append_at(self, kind, entity, payload, at):
        with patch("storage.revisions.datetime", autospec=True) as clock:
            clock.now.return_value = at
            return self.records.append(kind, entity, payload)

    def bundle(self, *, p=None, label="home", proof_at=None):
        plan = self.plans.register(self.plan)
        start = datetime.fromisoformat(self.plan["windows"]["evaluation"]["start"])
        sample = {
            "fixture_id": "fixture-1", "league": "la_liga", "mode": "LIVE_FROZEN",
            "run_as_of": start.isoformat(), "kickoff": (start + timedelta(hours=2)).isoformat(),
            "model_manifest": deepcopy(self.manifest),
            "final_probabilities": p or {"home_win": .8, "draw": .1, "away_win": .1},
        }
        prediction = self.append_at("evaluation_sample", "fixture-1", sample, start)
        final = start + timedelta(hours=4)
        kickoff = start + timedelta(hours=2)
        year = kickoff.year if kickoff.month >= 7 else kickoff.year - 1
        result = native_leaf(self.records, {"fixture_id": "fixture-1", "league": "la_liga",
            "season": f"{year}-{(year + 1) % 100:02d}", "home_team": "A", "away_team": "B",
            "kickoff": kickoff.isoformat(), "status": "finished"}, at=final,
            home=int(label == "home"), away=int(label == "away"))
        cutoff = datetime.fromisoformat(self.manifest["label_availability_cutoff"])
        proof = self.append_at("model_acceptance", self.plan["plan_id"], {
            "plan": plan, "mode": "LIVE_FROZEN", "trial": 1,
            "passed": True, "metrics": {"top1_accuracy": 100},
            "samples": [{"prediction": prediction, "result": result}],
        }, proof_at or cutoff)
        manifest = deepcopy(self.manifest)
        manifest["acceptance"].update(proof=proof, evaluation_plan_id=self.plan["plan_id"])
        return manifest, proof

    def test_plan_is_idempotent_and_protocol_cannot_change(self):
        first = self.plans.register(self.plan)
        self.assertEqual(first, self.plans.register(self.plan))
        changed = deepcopy(self.plan)
        changed["limits"]["nll"] = .7
        with self.assertRaisesRegex(ValueError, "already_frozen"):
            self.plans.register(changed)
        self.assertEqual(len(self.records.history("evaluation_plan", self.plan["plan_id"])), 1)

    def test_same_day_windows_trial_expansion_and_empty_queue_are_rejected(self):
        changes = (
            {"max_trials": 2}, {"fixture_ids": []}, {"fixture_ids": ["same", "same"]},
            {"limits": {"top1_accuracy": 100, "nll": float("nan"), "brier": .2}},
            {"windows": {**self.plan["windows"],
                         "evaluation": deepcopy(self.plan["windows"]["calibration"])}},
        )
        for values in changes:
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.plans.register({**self.plan, **values})
        self.assertEqual(self.records.list_records("evaluation_plan"), [])

    def test_metrics_are_recomputed_from_bound_samples(self):
        manifest, _ = self.bundle()
        with patch("domain.evaluation_governance.verify_sample", autospec=True,
                   return_value={"eligible": True}) as sample_verifier:
            gate = verify_acceptance(manifest, base_dir=self.root, as_of=self.clock)
        self.assertTrue(gate["passed"], gate)
        self.assertEqual(gate["metrics"]["sample_count"], 1)
        self.assertEqual(gate["metrics"]["top1_accuracy"], 100)
        sample_verifier.assert_called_once()

    def test_claimed_perfect_metrics_cannot_hide_wrong_predictions(self):
        manifest, _ = self.bundle(label="away")
        with patch("domain.evaluation_governance.verify_sample", autospec=True,
                   return_value={"eligible": True}) as sample_verifier:
            gate = verify_acceptance(manifest, base_dir=self.root, as_of=self.clock)
        self.assertFalse(gate["passed"], gate)
        self.assertIn("manifest_acceptance_recomputed_metrics_failed", gate["errors"])
        sample_verifier.assert_called_once()

    def test_unqualified_sample_cannot_bootstrap_itself(self):
        manifest, _ = self.bundle()
        gate = verify_acceptance(manifest, base_dir=self.root, as_of=self.clock)
        self.assertFalse(gate["passed"], gate)
        self.assertIn("manifest_acceptance_sample_not_independently_qualified", gate["errors"])

    def test_mutated_package_and_second_trial_are_rejected(self):
        manifest, proof = self.bundle()
        changed = deepcopy(manifest)
        changed["parameters"] = {"draw_shift": .5}
        self.assertFalse(verify_acceptance(changed, base_dir=self.root, as_of=self.clock)["passed"])
        body = deepcopy(self.records.get(proof["record_id"]))
        body["trial"] = 2
        self.append_at("model_acceptance", self.plan["plan_id"], body,
                       datetime.fromisoformat(manifest["label_availability_cutoff"]))
        gate = verify_acceptance(manifest, base_dir=self.root, as_of=self.clock)
        self.assertIn("manifest_acceptance_trial_budget_exceeded", gate["errors"])

    def test_acceptance_cannot_precede_complete_evaluation_window(self):
        manifest, _ = self.bundle(
            proof_at=datetime.fromisoformat(self.plan["windows"]["evaluation"]["start"]))
        with patch("domain.evaluation_governance.verify_sample", autospec=True,
                   return_value={"eligible": True}):
            gate = verify_acceptance(manifest, base_dir=self.root, as_of=self.clock)
        self.assertIn("manifest_acceptance_clock_invalid", gate["errors"])
