"""逐维消费必须证明数值来源；仅使用临时账本。"""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from domain.evidence_dependencies import feature_dependency_gate
from domain.feature_registry import FeatureRegistry, FeatureSpec
from domain.prediction_evidence import BEIJING
from storage.revisions import RevisionRepository
from test_native_fixture_helpers import native_leaf, native_clock, native_target


class FeatureTransformQualificationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repository = RevisionRepository(Path(self.tmp.name))
        self.at = datetime(2030, 1, 2, 11, tzinfo=BEIJING)
        self.history = native_leaf(self.repository, {
            "fixture_id": "history", "league": "la_liga", "season": "2029-30",
            "home_team": "A", "away_team": "B",
            "kickoff": "2030-01-01T18:00:00+08:00", "status": "finished"},
            at=datetime(2030, 1, 2, 10, tzinfo=BEIJING))

    def unproven(self, value):
        with native_clock(self.at):
            return self.repository.append("feature_evidence", "target:home_attack", {
                "feature_name": "home_attack", "source_family": "team_strength",
                "transform_version": "v2-observed", "provider_version": "schema-1",
                "fixture_id": "target", "league": "la_liga", "value": value,
                "verified": True, "match_date": "2030-01-01",
                "event_time": self.at.isoformat(), "first_seen_at": self.at.isoformat(),
                "available_at": self.at.isoformat(), "dependencies": [self.history]})

    def test_values_without_transform_receipt_are_missing(self):
        registry = FeatureRegistry([
            FeatureSpec("home_attack", "relative_rate", "v2-observed", "team_strength")])
        for value in (1.2, 987.0):
            with self.subTest(value=value):
                snapshot = registry.snapshot({"home_attack": value},
                    {"home_attack": self.unproven(value)}, as_of=self.at.isoformat(),
                    cutoff_date="2030-01-02", provider_version="schema-1",
                    repository=self.repository, fixture_id="target")
                self.assertFalse(snapshot["passed"])
                self.assertIsNone(snapshot["features"]["home_attack"]["value"])

    def test_shared_dependency_gate_requires_transform_receipt(self):
        gate = feature_dependency_gate(self.repository, self.unproven(987.0),
            as_of=self.at.isoformat(), cutoff_date="2030-01-02")
        self.assertFalse(gate["passed"])
        self.assertTrue(any("transform" in error for error in gate["errors"]))

    def target(self):
        if hasattr(self, "_target"):
            return self._target
        self._target = native_target(self.repository, {
            "fixture_id": "target", "league": "la_liga", "season": "2029-30",
            "home_team": "A", "away_team": "B",
            "kickoff": "2030-01-02T18:00:00+08:00", "status": "scheduled"}, at=self.at)
        return self._target

    def proven(self, *, feature_name="home_goals_for_mean", dependencies=None):
        from domain.feature_transforms import record_native_feature
        target, identity = self.target()
        with native_clock(self.at):
            return record_native_feature(self.repository, feature_name=feature_name,
                target_fixture=target, target_identity=identity,
                dependencies=dependencies or [self.history],
                window_start="2029-12-01", provider_version="schema-1")

    def transform_gate(self, reference):
        return feature_dependency_gate(self.repository, reference,
            as_of=self.at.isoformat(), cutoff_date="2030-01-02")

    def test_native_score_mean_recomputes_and_registry_accepts(self):
        reference = self.proven()
        gate = self.transform_gate(reference)
        self.assertTrue(gate["passed"], gate)
        registry = FeatureRegistry([FeatureSpec("home_goals_for_mean", "goals_per_match",
                                               "native_history_mean_v1", "native_team_history")])
        snapshot = registry.snapshot({"home_goals_for_mean": 1.0},
            {"home_goals_for_mean": reference}, as_of=self.at.isoformat(), cutoff_date="2030-01-02",
            provider_version="schema-1", repository=self.repository, fixture_id="target")
        self.assertTrue(snapshot["passed"], snapshot)

    def test_existing_target_team_ids_need_no_independent_target_proof(self):
        from storage.fixtures import FixtureRepository
        from domain.feature_transforms import record_native_feature
        fixture = {"fixture_id": "simple-target", "league": "la_liga", "season": "2029-30",
                   "home_team": "A", "away_team": "B",
                   "kickoff": "2030-01-02T18:00:00+08:00", "status": "scheduled",
                   "native_team_ids": {"understat": {"home": "21", "away": "22"}}}
        with native_clock(self.at):
            target = FixtureRepository(self.tmp.name).revise(
                fixture, provider="okooo", provider_id="1234", evidence_id=None,
                now=self.at.isoformat(), key="simple-target")
            reference = record_native_feature(self.repository, feature_name="home_goals_for_mean",
                target_fixture=target, target_identity=None, dependencies=[self.history],
                window_start="2029-12-01", provider_version="schema-1")
        gate = self.transform_gate(reference)
        self.assertTrue(gate["passed"], gate)
        self.assertIsNone(self.repository.get_record(target["record_id"])["payload"]["evidence_id"])
        self.assertEqual(self.repository.get_record(reference["record_id"])["payload"]["value"], 1.)
        from storage.backup import verify_ledger
        self.assertGreater(verify_ledger(self.repository.path)["native_preservation"]["feature_transforms"], 0)

    def test_changed_value_unit_receipt_and_clock_are_rejected(self):
        from copy import deepcopy
        reference = self.proven()
        for changes in ({"value": 987.0}, {"unit": "relative_rate"}, {"receipt": {}},
                        {"match_date": "2029-12-31"}, {"transform_version": "unknown"},
                        {"available_at": "2030-01-02T09:00:00+08:00"}):
            body = deepcopy(self.repository.get(reference["record_id"]))
            body.update(changes)
            with native_clock(self.at):
                other = self.repository.append("feature_evidence", "target:home_goals_for_mean", body)
            self.assertFalse(self.transform_gate(other)["passed"], changes)

    def test_wrong_registry_unit_is_missing(self):
        reference = self.proven()
        registry = FeatureRegistry([FeatureSpec("home_goals_for_mean", "relative_rate",
                                               "native_history_mean_v1", "native_team_history")])
        self.assertFalse(registry.snapshot({"home_goals_for_mean": 1.0},
            {"home_goals_for_mean": reference}, as_of=self.at.isoformat(), cutoff_date="2030-01-02",
            provider_version="schema-1", repository=self.repository, fixture_id="target")["passed"])

    def test_duplicate_and_wrong_team_inputs_rollback(self):
        for deps in ([self.history, self.history], [native_leaf(self.repository, {
            "fixture_id": "other", "league": "la_liga", "season": "2029-30",
            "home_team": "C", "away_team": "D", "kickoff": "2030-01-01T18:00:00+08:00",
            "status": "finished"}, at=self.at, event_id=901,
            sofa_changes={"homeTeam": {"id": 2001, "name": "C"},
                          "awayTeam": {"id": 2002, "name": "D"}},
            under_changes={"h": {"id": "31", "title": "C"},
                           "a": {"id": "32", "title": "D"}})]):
            before = self.repository.list_records("feature_evidence")
            with self.assertRaisesRegex(ValueError, "team_window_or_duplicate"):
                self.proven(dependencies=deps)
            self.assertEqual(self.repository.list_records("feature_evidence"), before)

    def test_same_day_input_rollback(self):
        same_day = native_leaf(self.repository, {
            "fixture_id": "same-day", "league": "la_liga", "season": "2029-30",
            "home_team": "A", "away_team": "B", "kickoff": "2030-01-02T08:00:00+08:00",
            "status": "finished"}, at=self.at, event_id=902)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.proven(dependencies=[same_day])
        self.assertEqual(self.repository.list_records("feature_evidence"), [])

    def test_changed_native_names_keep_sample_when_both_provider_ids_agree(self):
        history = native_leaf(self.repository, {
            "fixture_id": "renamed-team-history", "league": "la_liga", "season": "2029-30",
            "home_team": "Official A", "away_team": "Official B",
            "kickoff": "2030-01-01T18:00:00+08:00", "status": "finished"},
            at=self.at, event_id=910, home=3, away=2)
        ref = self.proven(dependencies=[history])
        self.assertEqual(self.repository.get(ref["record_id"])["value"], 3)
        self.assertTrue(self.transform_gate(ref)["passed"])

    def test_one_provider_id_change_cannot_be_laundered_by_same_names(self):
        history = native_leaf(self.repository, {
            "fixture_id": "conflicting-team-history", "league": "la_liga", "season": "2029-30",
            "home_team": "A", "away_team": "B",
            "kickoff": "2030-01-01T18:00:00+08:00", "status": "finished"},
            at=self.at, event_id=911,
            sofa_changes={"homeTeam": {"id": 9999, "name": "A"}})
        with self.assertRaisesRegex(ValueError, "native_team_identity_conflict"):
            self.proven(dependencies=[history])
        self.assertEqual(self.repository.list_records("feature_evidence"), [])

    def test_xg_against_and_count_are_derived(self):
        xg = native_leaf(self.repository, {
            "fixture_id": "xg-history", "league": "la_liga", "season": "2029-30",
            "home_team": "A", "away_team": "B", "kickoff": "2030-01-01T18:00:00+08:00",
            "status": "finished"}, at=self.at, kind="xg_evidence", event_id=903)
        for name, deps, expected in (("home_xg_against_mean", [xg], .7),
                                     ("away_sample_count", [self.history], 1)):
            ref = self.proven(feature_name=name, dependencies=deps)
            self.assertEqual(self.repository.get(ref["record_id"])["value"], expected)
            self.assertTrue(self.transform_gate(ref)["passed"])

    def test_source_code_object_and_target_binding_changes_are_rejected(self):
        from copy import deepcopy
        from storage.input_objects import store_input_object
        ref = self.proven()
        with native_clock(self.at):
            with self.repository.transaction() as connection:
                foreign = store_input_object(self.repository, "untrusted transform text", connection=connection)
            for changes in ({"transform_object": foreign, "transform_sha256": foreign["raw_sha256"]},
                            {"target_fixture": {"record_id": "missing", "payload_hash": "wrong"}},
                            {"target_identity": {"record_id": "missing", "payload_hash": "wrong"}}):
                body = deepcopy(self.repository.get(ref["record_id"]))
                body.update(changes)
                changed = self.repository.append("feature_evidence", "target:home_goals_for_mean", body)
                self.assertFalse(self.transform_gate(changed)["passed"], changes)

    def test_valid_shared_feature_is_rechecked_and_deduplicated(self):
        ref = self.proven()
        from copy import deepcopy
        body = deepcopy(self.repository.get(ref["record_id"]))
        with native_clock(self.at):
            second = self.repository.append("feature_evidence", "target:home_goals_for_mean",
                                             {**body, "event_time": "2030-01-02T10:59:59+08:00"})
        gates = [self.transform_gate(item) for item in (ref, second)]
        self.assertTrue(all(gate["passed"] for gate in gates), gates)
        closures = [{item["record_id"] for item in gate["bindings"]} for gate in gates]
        self.assertEqual(closures[0] - {ref["record_id"]}, closures[1] - {second["record_id"]})
        for gate in gates:
            self.assertEqual(len(gate["bindings"]), len({row["record_id"] for row in gate["bindings"]}))

    def test_backup_restore_preserves_receipt_without_granting_model_qualification(self):
        from storage.backup import backup_ledger, restore_ledger
        ref = self.proven()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            result = backup_ledger(self.repository.path.parents[2], root / "copy.sqlite3")
            restored = restore_ledger(root / "copy.sqlite3", root / "restored")
            repository = RevisionRepository(root / "restored")
            self.assertEqual(repository.get(ref["record_id"]), self.repository.get(ref["record_id"]))
            self.assertEqual(result["native_preservation"]["feature_transforms"], 1)
            self.assertFalse(restored["native_preservation"]["model_qualification_authorized"])

    def test_backup_rejects_missing_transform_object_and_receipt_binding(self):
        from copy import deepcopy
        from storage.backup import verify_ledger
        ref = self.proven()
        for field in ("transform_object", "target_fixture"):
            body = deepcopy(self.repository.get(ref["record_id"]))
            body[field] = {"record_id": "missing", "payload_hash": "wrong"}
            with native_clock(self.at):
                other = self.repository.append("feature_evidence", "target:home_goals_for_mean", body)
            with self.assertRaisesRegex(ValueError, "backup_native_typed_reference"):
                verify_ledger(self.repository.path)
            # Each independent broken ledger is recreated by setUp in normal use;
            # immutable rows are deliberately retained and must remain rejected.
            self.assertIsNotNone(other)

    def test_runtime_transform_replacement_is_rejected_and_restores(self):
        from unittest.mock import patch
        import domain.candidate_execution as execution
        import domain.feature_transforms as transforms
        root = Path(execution.__file__).resolve().parents[1]
        baseline = execution._loaded_execution_codes(root)
        with patch.object(transforms, "verify_feature_transform", lambda *args, **kwargs: {"bindings": []}):
            with self.assertRaisesRegex(ValueError, "candidate_"):
                execution._loaded_execution_codes(root)
        self.assertEqual(baseline, execution._loaded_execution_codes(root))

    def test_runtime_transform_spec_mutation_is_rejected_and_restores(self):
        import domain.candidate_execution as execution
        import domain.feature_transforms as transforms
        root = Path(execution.__file__).resolve().parents[1]
        baseline = execution._loaded_execution_codes(root)
        original = transforms.SPECS["home_xg_for_mean"]
        try:
            transforms.SPECS["home_xg_for_mean"] = (
                "away", "xg_evidence", "against", "expected_goals_per_match")
            with self.assertRaisesRegex(ValueError, "candidate_"):
                execution._loaded_execution_codes(root)
        finally:
            transforms.SPECS["home_xg_for_mean"] = original
        self.assertEqual(baseline, execution._loaded_execution_codes(root))

    def test_same_native_match_under_other_fixture_id_is_rejected(self):
        for event_id in (900, 990):
            ref = native_leaf(self.repository, {
                "fixture_id": "renamed-" + str(event_id), "league": "la_liga", "season": "2029-30",
                "home_team": "A", "away_team": "B", "kickoff": "2030-01-01T18:00:00+08:00",
                "status": "finished"}, at=self.at, event_id=event_id)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                self.proven(dependencies=[self.history, ref])
        self.assertEqual(self.repository.list_records("feature_evidence"), [])
