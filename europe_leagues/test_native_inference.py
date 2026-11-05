"""原生数学包激活后独立执行、证据复读及篡改拒绝。仅隔离夹具。"""
from copy import deepcopy
from datetime import timedelta
import hashlib
import json
import unittest

from domain.evidence_records import freeze_run_inputs
from domain.inference_consumption import resolve_inference_consumption
from domain.model_manifest import ManifestRegistry
from domain.native_inference import (
    execute_native_inference, supports_native_manifest, resolve_native_model_features,
)
from domain.native_qualification import record_native_identity
from domain.candidate_evaluation import certify_candidate
from storage.fixtures import FixtureRepository
from storage.input_objects import load_input_object, store_input_object
import test_candidate_evaluation as candidate_fixtures
from test_candidate_evaluation import fixture_clock
from test_native_fixture_helpers import native_sources


class NativeInferenceTest(unittest.TestCase):
    def test_full_native_recompute_consumes_registered_model_and_rejects_output_tampering(self):
        self._native_recompute()

    def test_first_seen_mode_runs_native_model_without_native_opening_history(self):
        self._native_recompute(snapshot_mode=True)

    def test_native_consumption_reopens_temperature_calibration_artifact(self):
        self._native_recompute(temperature=.5)

    def _native_recompute(self, snapshot_mode=False, temperature=None):
        case = candidate_fixtures.CandidateEvaluationTest()
        if snapshot_mode:
            case.market_mode = "first_seen_snapshot_v1"
        case.setUp()
        self.addCleanup(case.doCleanups)
        if temperature is not None:
            case.documents["calibration"] = {"schema": "calibration_candidate_v1",
                                              "method": "temperature", "temperature": temperature}
            raw = json.dumps(case.documents["calibration"]).encode()
            (case.root / "calibration.json").write_bytes(raw)
            case.plan["components"]["calibration"]["sha256"] = hashlib.sha256(raw).hexdigest()
        plan = case.register()
        samples = [{"fixture_id": "fixture-" + str(index),
                    "attempt": case.freeze(plan, index)["record"], "result": case.result(index)}
                   for index in range(2)]
        cutoff = case.start + timedelta(days=2)
        with fixture_clock(cutoff):
            proof = certify_candidate(case.root, plan, samples, label_cutoff=cutoff.isoformat())
        manifest = {key: deepcopy(case.plan[key]) for key in
                    ("league", "input_schema", "components", "parameters", "windows", "market_chain_policy")}
        activated = cutoff + timedelta(hours=1)
        manifest.update(version="isolated-native", activated_at=activated.isoformat(),
            label_availability_cutoff=cutoff.isoformat(),
            acceptance={"passed": True, "mode": "CANDIDATE_FROZEN",
                        "evaluation_plan_id": case.plan["plan_id"], "proof": proof})
        with fixture_clock(activated):
            ManifestRegistry(case.root).activate(manifest, now=activated.isoformat())
        at = case.start + timedelta(days=3, seconds=-10)
        fixture = {"fixture_id": "fixture-3", "league": "la_liga", "season": "2034-35",
                   "home_team": "A", "away_team": "B", "status": "scheduled",
                   "kickoff": (case.start + timedelta(days=3, hours=2)).isoformat()}
        with fixture_clock(at):
            sofa, under, sofa_id, under_id = native_sources(case.repository, fixture, at=at,
                event_id=103, sofa_changes={"status": {"type": "notstarted"}},
                under_changes={"isResult": False})
            identity = record_native_identity(case.repository, fixture,
                source_response=sofa, provider_id=sofa_id,
                corroborating_source=under, corroborating_event_id=under_id)
            evidence = case.repository.append("fixture_evidence", "fixture-3", {
                "fixture": {key: value for key, value in fixture.items() if key != "fixture_id"},
                "verified": True, "provider": "okooo", "provider_id": "103",
                "event_time": at.isoformat(), "first_seen_at": at.isoformat(),
                "available_at": at.isoformat(), "native_identity": identity})
            target = FixtureRepository(case.root).revise(fixture, provider="okooo", provider_id="103",
                evidence_id=evidence["record_id"], now=at.isoformat(), key="fixture-3")
        case.fixtures["fixture-3"] = case.repository.get(target["record_id"])
        case.queue = [{}, {}, {}, {"fixture": target}]
        market_ref, features = case.inputs(3)
        market = case.repository.get_record(market_ref["record_id"])["payload"]["payload"]
        if snapshot_mode:
            self.assertEqual(market["market_capture_mode"], "first_seen_snapshot_v1")
            self.assertIsNone(market["欧赔"]["current"]["quote_at"])
            self.assertEqual(market["欧赔"]["initial"]["source_kind"], "source_first_seen")
        from okooo_live_snapshot import extract_current_odds
        market = extract_current_odds(market)
        when = case.start + timedelta(days=3)
        with fixture_clock(when):
            auto = resolve_native_model_features(case.root, manifest,
                {"fixture_id": "fixture-3", "fixture_record_id": target["record_id"]},
                as_of=when.isoformat())
            self.assertEqual(auto["home_xg_for_mean"]["record_id"], features["home_xg_for_mean"]["record_id"])
            with self.assertRaisesRegex(ValueError, "feature_contract_mismatch"):
                resolve_native_model_features(case.root, manifest, {}, as_of=when.isoformat(), supplied={})
            frozen = freeze_run_inputs(case.root, league="la_liga", match_date=when.date().isoformat(),
                current_odds=market, analysis_context={"model_manifest": manifest, "feature_evidence": features})
            reference, checked = execute_native_inference(case.root, frozen,
                fixture_id="fixture-3", fixture_reference=target, manifest=manifest,
                market_reference=market_ref, feature_references=features)
        self.assertTrue(checked["native_recomputed"], checked)
        if temperature is None:
            self.assertEqual(checked["calculated"]["candidate"], checked["calculated"]["market"])
        else:
            baseline = checked["calculated"]["market"]
            powered = [value ** (1 / temperature) for value in baseline]
            expected = [value / sum(powered) for value in powered]
            for actual, target_value in zip(checked["calculated"]["candidate"], expected):
                self.assertAlmostEqual(actual, target_value, places=14)
        self.assertFalse(checked["production_qualified"])
        self.assertIn("native_model_risk_internal_only", checked["qualification_errors"])
        row = case.repository.get_record(reference["record_id"])
        body = json.loads(load_input_object(case.repository, row["payload"]["input_object"]))
        body["calculated"]["candidate"] = [.99, .005, .005]
        with case.repository.transaction() as connection:
            content = store_input_object(case.repository, json.dumps(body), connection=connection)
            changed = case.repository.append_in_transaction(connection, "inference_consumption",
                frozen["run_id"], {**row["payload"], "input_object": content, "production_qualified": True})
        restored = resolve_inference_consumption(case.repository, changed,
            run_id=frozen["run_id"], snapshot_id=frozen["record_id"])
        self.assertFalse(restored["native_recomputed"])
        self.assertIn("consumption_native_numeric_mismatch", restored["native_errors"])

    def test_unknown_algorithm_never_dispatches_to_native_executor(self):
        self.assertFalse(supports_native_manifest(None))
        self.assertFalse(supports_native_manifest({"components": {"model": {"algorithm": "caller_function"}}}))


if __name__ == "__main__":
    unittest.main()
