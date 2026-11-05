"""真实执行根须覆盖消费者别名与默认值，避免磁盘一致而运行语义不同。"""
from pathlib import Path
from contextlib import contextmanager, ExitStack
from datetime import timezone
import unittest
from unittest.mock import patch

import domain.candidate_execution as execution


class CandidateImportBindingsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(execution.__file__).resolve().parents[1]

    def assert_drift_rejected(self, mutate):
        baseline = execution._loaded_execution_codes(self.root)
        with mutate:
            try:
                changed = execution._loaded_execution_codes(self.root)
            except ValueError as exc:
                self.assertIn("candidate_", str(exc))
            else:
                self.assertTrue(baseline != changed, "运行绑定变化未被执行根识别")
        self.assertEqual(baseline, execution._loaded_execution_codes(self.root))

    def test_imported_probability_function_rebinding_is_detected(self):
        self.assert_drift_rejected(patch.object(
            execution, "market_residual_probabilities", lambda *args, **kwargs: [1., 0., 0.]))

    def test_imported_feature_class_rebinding_is_detected(self):
        class ReplacementRegistry:
            pass
        self.assert_drift_rejected(patch.object(execution, "FeatureRegistry", ReplacementRegistry))

    def test_keyword_default_mutation_is_detected(self):
        self.assert_drift_rejected(patch.object(
            execution.reference_record, "__kwdefaults__", {"before": "2099-01-01T00:00:00+00:00"}))

    def test_function_default_mutation_is_detected(self):
        import domain.source_capture as capture
        self.assert_drift_rejected(patch.object(
            capture.capture_json_response, "__kwdefaults__",
            {**capture.capture_json_response.__kwdefaults__, "origin": "imported"}))

    def test_contextmanager_wrapper_code_mutation_is_detected(self):
        import domain.source_capture as capture
        def alternate(func):
            def wrapper(*args, **kwargs):
                return func(*args, **kwargs)
            return wrapper
        @contextmanager
        def mutate():
            original = capture.source_capture_scope.__code__
            capture.source_capture_scope.__code__ = alternate(lambda: None).__code__
            try:
                yield
            finally:
                capture.source_capture_scope.__code__ = original
        self.assert_drift_rejected(mutate())

    def test_wrapper_closure_cannot_point_to_another_function(self):
        import domain.source_capture as capture
        @contextmanager
        def mutate():
            cell = capture.source_capture_scope.__closure__[0]
            original = cell.cell_contents
            cell.cell_contents = lambda *args, **kwargs: None
            try:
                yield
            finally:
                cell.cell_contents = original
        self.assert_drift_rejected(mutate())

    def test_dataclass_generated_default_mutation_is_detected(self):
        from domain.feature_registry import FeatureSpec
        self.assert_drift_rejected(patch.object(FeatureSpec.__init__, "__defaults__", (True,)))

    def test_foreign_function_cannot_replace_declared_function_before_registration(self):
        with patch.object(execution, "reference_record", lambda *args, **kwargs: None):
            with self.assertRaisesRegex(ValueError, "candidate_"):
                execution._loaded_execution_codes(self.root)

    def test_deleted_declared_function_is_rejected(self):
        original = execution.reference_record
        del execution.reference_record
        try:
            with self.assertRaisesRegex(ValueError, "candidate_"):
                execution._loaded_execution_codes(self.root)
        finally:
            execution.reference_record = original

    def test_provider_and_consumer_function_replacement_is_rejected(self):
        import domain.feature_registry as provider
        replacement = lambda *args, **kwargs: [1., 0., 0.]
        with ExitStack() as stack:
            stack.enter_context(patch.object(provider, "market_residual_probabilities", replacement))
            stack.enter_context(patch.object(execution, "market_residual_probabilities", replacement))
            with self.assertRaisesRegex(ValueError, "candidate_"):
                execution._loaded_execution_codes(self.root)

    def test_provider_and_consumer_class_replacement_is_rejected(self):
        import domain.feature_registry as provider
        class Replacement:
            pass
        with ExitStack() as stack:
            stack.enter_context(patch.object(provider, "FeatureRegistry", Replacement))
            stack.enter_context(patch.object(execution, "FeatureRegistry", Replacement))
            with self.assertRaisesRegex(ValueError, "candidate_"):
                execution._loaded_execution_codes(self.root)

    def test_declared_class_method_cannot_be_replaced_with_foreign_function(self):
        from domain.feature_registry import FeatureRegistry
        with patch.object(FeatureRegistry, "snapshot", lambda *args, **kwargs: {"passed": True}):
            with self.assertRaisesRegex(ValueError, "candidate_"):
                execution._loaded_execution_codes(self.root)

    def test_local_beijing_constant_rebinding_is_detected(self):
        self.assert_drift_rejected(patch.object(execution, "BEIJING", timezone.utc))

    def test_timezone_provider_and_consumer_rebinding_is_detected(self):
        import domain.prediction_evidence as provider
        import domain.candidate_evaluation as consumer
        @contextmanager
        def mutate():
            with ExitStack() as stack:
                stack.enter_context(patch.object(provider, "BEIJING", timezone.utc))
                stack.enter_context(patch.object(consumer, "BEIJING", timezone.utc))
                stack.enter_context(patch.object(execution, "BEIJING", timezone.utc))
                yield
        self.assert_drift_rejected(mutate())

    def test_local_source_host_allowlist_mutation_is_detected(self):
        import domain.source_capture as capture
        changed = {**capture.PROVIDER_HOSTS, "sofascore": {"unverified.invalid"}}
        self.assert_drift_rejected(patch.object(capture, "PROVIDER_HOSTS", changed))

    def test_input_byte_limit_mutation_is_detected(self):
        import storage.input_objects as inputs
        self.assert_drift_rejected(patch.object(inputs, "MAX_INPUT_BYTES", 1))


if __name__ == "__main__":
    unittest.main()
