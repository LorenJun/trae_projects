"""缺失分支须重读整包资格，调用者布尔和未认证制品不能放行。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import unittest

from domain.feature_registry import FeatureRegistry, FeatureSpec
from storage.revisions import RevisionRepository


class MissingFeatureContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repository = RevisionRepository(self.root)
        self.registry = FeatureRegistry([
            FeatureSpec("xg", "goals", "v1", "understat", missing_branch_qualified=True),
            FeatureSpec("xg_missing", "mask", "v1", "missingness")])

    def snapshot(self, **kwargs):
        return self.registry.snapshot(
            {"xg": None, "xg_missing": 1}, {}, as_of="2099-01-01T12:00:00+08:00",
            cutoff_date="2099-01-01", provider_version="v1",
            repository=self.repository, fixture_id="fixture", base_dir=self.root, **kwargs)

    def test_callers_missing_branch_boolean_cannot_authorize_missing_value(self):
        result = self.snapshot()
        self.assertFalse(result["passed"])
        self.assertIn("xg:unqualified_missing_branch", result["errors"])
        self.assertIsNone(result["features"]["xg"]["missing_branch_binding"])

    def test_unregistered_manifest_and_explicit_mask_cannot_authorize_missing_value(self):
        result = self.snapshot(manifest={
            "league": "test_league", "input_schema": "v1",
            "acceptance": {"passed": True, "evaluation_plan_id": "invented"},
            "parameters": {"features": {"xg": {"missing_branch_qualified": True}}}})
        self.assertFalse(result["passed"])
        self.assertIsNone(result["features"]["xg"]["missing_branch_binding"])

    def test_immutable_but_unaccepted_feature_package_cannot_authorize_missing_value(self):
        contract = {"schema": "feature_contract_v1", "input_schema": "v1", "features": {
            "xg": {"unit": "goals", "transform_version": "v1", "source_family": "understat",
                   "missing_branch": {"strategy": "explicit_mask", "mask_feature": "xg_missing",
                                      "evaluation_plan_id": "invented"}},
            "xg_missing": {"unit": "mask", "transform_version": "v1", "source_family": "missingness"}}}
        path = self.root / "features.json"
        text = json.dumps(contract)
        path.write_text(text)
        manifest = {
            "league": "test_league", "version": "v1", "input_schema": "v1",
            "acceptance": {"passed": True, "mode": "LIVE_FROZEN", "evaluation_plan_id": "invented"},
            "components": {"features": {"path": "features.json", "version": "v1",
                                        "algorithm": "explicit_mask",
                                        "sha256": hashlib.sha256(text.encode()).hexdigest()}}}
        self.repository.append("model_activation", "test_league", manifest)
        result = self.snapshot(manifest=manifest)
        self.assertFalse(result["passed"])
        self.assertIn("xg:unqualified_missing_branch", result["errors"])
        self.assertIsNone(result["features"]["xg"]["missing_branch_binding"])


if __name__ == "__main__":
    unittest.main()
