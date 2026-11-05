"""首包独立链的隔离全流程：原验证器全部实跑，时钟仅为测试夹具。"""
from contextlib import contextmanager, ExitStack
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from domain.candidate_execution import (
    CandidatePlanRegistry, EXECUTOR, MODE, calculate_candidate, execution_fingerprint,
    validate_documents,
)
from domain.candidate_evaluation import (
    CandidateEvaluator, certify_candidate, verify_candidate_queue, verify_candidate_sample,
)
from domain.evidence_records import record_market_capture
from domain.model_manifest import validate_manifest
from domain.source_capture import capture_json_response
from storage.fixtures import FixtureRepository
from storage.revisions import RevisionRepository
from test_v2_contracts import qualified_fixture
from test_v2_source_capture import response
from test_native_fixture_helpers import native_leaf, native_sources
from domain.native_qualification import record_native_identity
from domain.feature_transforms import record_native_feature


@contextmanager
def fixture_clock(at):
    with ExitStack() as stack:
        for name in ("storage.revisions", "domain.evidence_records", "domain.source_capture",
                     "domain.candidate_execution", "domain.candidate_evaluation",
                     "domain.native_qualification", "domain.feature_transforms"):
            fake = stack.enter_context(patch(name + ".datetime", wraps=datetime))
            fake.now.return_value = at
        yield


class CandidateEvaluationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repository = RevisionRepository(self.root)
        self.registry = CandidatePlanRegistry(self.root)
        self.start = getattr(self, "start", datetime(2035, 5, 1, 12, tzinfo=timezone.utc))
        contract = {"home_xg_for_mean": {"unit": "expected_goals_per_match",
            "transform_version": "native_history_mean_v1", "source_family": "native_team_history"}}
        self.documents = {
            "model": {"schema": "model_candidate_v1", "features": ["home_xg_for_mean"],
                      "coefficients": [[0.], [0.], [0.]], "intercept": [0., 0., 0.]},
            "features": {"schema": "features_candidate_v1", "input_schema": "fixture",
                         "features": contract},
            "fusion": {"schema": "fusion_candidate_v1",
                       "market_offset": "normalized_inverse_decimal", "scale": .3},
            "calibration": {"schema": "calibration_candidate_v1", "method": "identity"},
            "similarity": {"schema": "similarity_candidate_v1", "method": "disabled"},
            "risk": {"schema": "risk_candidate_v1", "method": "internal_only", "stake_fraction": 0},
        }
        components = {}
        for name, document in self.documents.items():
            raw = json.dumps(document).encode()
            (self.root / (name + ".json")).write_bytes(raw)
            components[name] = {"path": name + ".json", "sha256": hashlib.sha256(raw).hexdigest(),
                                "version": "test-only", "algorithm": EXECUTOR}
        _, policy, _ = qualified_fixture(self.start)
        if getattr(self, "market_mode", None) == "first_seen_snapshot_v1":
            policy.update(mode="first_seen_snapshot_v1", policy_version="test-snapshot-only",
                          max_capture_age_seconds=1800)
            policy.pop("max_quote_age_seconds")
        self.queue = []
        self.fixtures = {}
        with fixture_clock(self.start - timedelta(days=2)):
            for index in range(2):
                at = self.start + timedelta(days=index)
                fixture_id = "fixture-" + str(index)
                fixture = {"fixture_id": fixture_id, "league": "la_liga", "season": "2034-35",
                           "home_team": "A", "away_team": "B",
                           "kickoff": (at + timedelta(hours=2)).isoformat(), "status": "scheduled"}
                evidence_time = (self.start - timedelta(days=2)).isoformat()
                sofa, under, sofa_id, under_id = native_sources(self.repository, fixture,
                    at=self.start - timedelta(days=2), event_id=100 + index,
                    sofa_changes={"status": {"type": "notstarted"}}, under_changes={"isResult": False})
                native_identity = record_native_identity(self.repository, fixture,
                    source_response=sofa, provider_id=sofa_id,
                    corroborating_source=under, corroborating_event_id=under_id)
                proof = self.repository.append("fixture_evidence", fixture_id, {
                    "fixture": {key: value for key, value in fixture.items() if key != "fixture_id"},
                    "verified": True, "provider": "okooo", "provider_id": str(100 + index),
                    "event_time": evidence_time, "first_seen_at": evidence_time,
                    "available_at": evidence_time, "native_identity": native_identity})
                ref = FixtureRepository(self.root).revise(fixture, provider="okooo",
                    provider_id=str(100 + index), evidence_id=proof["record_id"],
                    now=evidence_time, key=fixture_id)
                self.fixtures[fixture_id] = self.repository.get(ref["record_id"])
                self.queue.append({"fixture_id": fixture_id, "fixture": ref,
                                   "checkpoint_at": at.isoformat(),
                                   "deadline": (at + timedelta(minutes=5)).isoformat()})
        windows = {}
        for index, name in enumerate(("training", "fusion_oof", "calibration")):
            windows[name] = {"start": (self.start - timedelta(days=20 - 4 * index)).isoformat(),
                             "end": (self.start - timedelta(days=18 - 4 * index)).isoformat()}
        windows["evaluation"] = {"start": self.start.isoformat(),
                                 "end": (self.start + timedelta(days=1, hours=8)).isoformat()}
        self.plan = {
            "schema": 1, "plan_id": "isolated-first-package", "league": "la_liga",
            "mode": MODE, "executor": EXECUTOR, "input_schema": "fixture",
            "method": "expanding_walk_forward_same_day_exclusive", "max_trials": 1,
            "stopping_rule": "complete_frozen_queue", "baseline": "market", "champion": None,
            "components": components, "parameters": {}, "windows": windows,
            "execution_fingerprint": execution_fingerprint(), "queue": self.queue,
            "market_chain_policy": policy, "min_samples": 2, "min_days": 2, "min_block_days": 1,
            "interval_method": "contiguous_matchday_blocks_range_v1",
            "limits": {"top1_accuracy_min": 0, "nll_max": 10, "brier_max": 2,
                       "top1_delta_min": 0, "nll_delta_max": 0, "brier_delta_max": 0,
                       "draw_fp_delta_max": 0, "draw_fn_delta_max": 0,
                       "upset_fp_delta_max": 0, "upset_fn_delta_max": 0},
        }

    def register(self):
        with fixture_clock(self.start - timedelta(days=1)):
            return self.registry.register(self.plan)

    def test_temperature_consumed_by_frozen_receipt_and_independent_recalculation(self):
        self.documents["calibration"] = {"schema": "calibration_candidate_v1",
                                         "method": "temperature", "temperature": 2.}
        raw = json.dumps(self.documents["calibration"]).encode()
        (self.root / "calibration.json").write_bytes(raw)
        self.plan["components"]["calibration"]["sha256"] = hashlib.sha256(raw).hexdigest()
        ref = self.register()
        frozen = self.freeze(ref, 0)
        self.assertEqual(frozen["status"], "FROZEN", frozen)
        # The normal verifier reopens artifacts and inputs; expected values are
        # computed independently rather than accepting receipt probabilities.
        checked = verify_candidate_sample(self.root, ref, frozen["record"], as_of=self.start)
        self.assertTrue(checked["eligible"], checked)
        baseline = checked["calculated"]["market"]
        expected = [value ** .5 for value in baseline]
        expected = [value / sum(expected) for value in expected]
        for actual, target in zip(checked["calculated"]["candidate"], expected):
            self.assertAlmostEqual(actual, target, places=14)

    def test_standardized_prior_fusion_and_temperature_preserve_original_math(self):
        docs = deepcopy(self.documents)
        docs["model"].update(algorithm="multinomial_softmax_l2_v1",
                             means=[1.], scales=[2.], coefficients=[[1.], [-1.], [.5]],
                             intercept=[.2, -.1, .3])
        docs["fusion"] = {"schema": "fusion_candidate_v1",
                          "method": "empirical_league_prior_not_market",
                          "weight": .6, "prior": [.5, .3, .2]}
        docs["calibration"] = {"schema": "calibration_candidate_v1",
                               "method": "temperature", "temperature": 1.7}
        validate_documents(docs, input_schema="fixture")
        logits = [1.2, -1.1, .8]
        exp = [math.exp(value - max(logits)) for value in logits]
        probabilities = [value / sum(exp) for value in exp]
        fused = [.6 * value + .4 * prior for value, prior in zip(probabilities, [.5, .3, .2])]
        powered = [value ** (1 / 1.7) for value in fused]
        expected = [value / sum(powered) for value in powered]
        snapshot = {"passed": True, "features": {"home_xg_for_mean": {"value": 3.}}}
        actual = calculate_candidate(docs, [.2, .3, .5], snapshot)["candidate"]
        for value, target in zip(actual, expected):
            self.assertAlmostEqual(value, target, places=14)
        self.assertEqual(actual, calculate_candidate(docs, [.7, .2, .1], snapshot)["candidate"])
        for target, key, bad in (("calibration", "temperature", 0),
                                 ("calibration", "temperature", float("nan")),
                                 ("fusion", "weight", True), ("model", "scales", [0])):
            invalid = deepcopy(docs)
            invalid[target][key] = bad
            with self.subTest(target=target, key=key), self.assertRaises(ValueError):
                validate_documents(invalid, input_schema="fixture")

    def test_research_adapter_preserves_bytes_and_never_grants_activation(self):
        from domain.training_candidates import TrainingCandidateRegistry
        names = ["home_xg_for_mean", "home_xg_against_mean",
                 "away_xg_for_mean", "away_xg_against_mean"]
        artifact = {"status": "RESEARCH_READY", "league": "la_liga",
                    "evidence_mode": "POSTHOC_EXPLORATION", "production_activation_authorized": False,
                    "native_feature_qualified": False, "fusion_weight": .6,
                    "calibration_temperature": 1.7, "calibration_method": "league_temperature_nll_plus_brier",
                    "model": {"algorithm": "multinomial_softmax_l2_v1",
                              "means": [1.] * 4, "scales": [2.] * 4,
                              "coefficients": [[.2, 1., 0., 0., 0.],
                                               [-.1, -1., 0., 0., 0.], [.3, .5, 0., 0., 0.]],
                              "prior": [.5, .3, .2]}}
        raw = (json.dumps(artifact, indent=4) + "\n").encode()
        registry = TrainingCandidateRegistry(self.root)
        reference = registry.register_research(league="la_liga",
            producer="observed_native_four_stage_research_raw_utc_v3",
            artifacts={"model.json": raw}, inputs={"producer.py": ("FEATURES = " + repr(names)).encode()},
            metadata={})
        exported = registry.candidate_documents(reference, artifact_name="model.json", input_schema="fixture")
        self.assertFalse(exported["deployment_authorized"])
        self.assertEqual(exported["source_artifact"]["raw_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(exported["documents"]["model"]["intercept"], [.2, -.1, .3])
        self.assertEqual(exported["documents"]["fusion"]["prior"], [.5, .3, .2])
        self.assertEqual(registry.resolve(reference)["documents"]["artifacts"]["model.json"], raw)
        wrong = registry.register_research(league="la_liga",
            producer="observed_native_four_stage_research_raw_utc_v3",
            artifacts={"model.json": raw}, inputs={"producer.py": ("FEATURES = " + repr(names[::-1])).encode()},
            metadata={})
        with self.assertRaisesRegex(ValueError, "feature_order_invalid"):
            registry.candidate_documents(wrong, artifact_name="model.json", input_schema="fixture")
        self.assertEqual(self.repository.list_records("model_activation"), [])
        self.assertEqual(self.repository.list_records("candidate_plan"), [])

    def inputs(self, index, *, unverified=False, market_date=None, feature_date="2035-04-20"):
        at = self.start + timedelta(days=index, seconds=-10)
        fixture_id = "fixture-" + str(index)
        with fixture_clock(at):
            market, _, _ = qualified_fixture(at)
            market.update(match_id=str(100 + index), home_team="A", away_team="B",
                          league_code="la_liga",
                          match_date=market_date or at.date().isoformat())
            for name in ("欧赔", "亚值", "大小球"):
                if self.plan["market_chain_policy"].get("mode") == "first_seen_snapshot_v1":
                    market[name]["initial"] = {}
                    market[name]["final"].pop("quote_at")
                market[name]["company_mode"] = "single_company"
                market[name]["companies"] = [{"initial": deepcopy(market[name]["initial"]),
                                             "final": deepcopy(market[name]["final"])}]
            market_ref = record_market_capture(self.root, market, raw_uri="isolated-fixture",
                mode=self.plan["market_chain_policy"].get("mode", "source_opening"))
            when = at.isoformat()
            history = native_leaf(self.repository, {
                "fixture_id": "prior-match-" + str(index), "league": "la_liga",
                "season": "2034-35", "home_team": "A", "away_team": "B",
                # 被测日期属于父特征；上游原生赛果必须已完赛才能入账。
                "kickoff": min(feature_date, at.date().isoformat()) + "T08:00:00+00:00",
                "status": "finished"}, at=at, kind="xg_evidence")
            target = self.queue[index]["fixture"]
            proof = self.repository.get(self.fixtures[fixture_id]["evidence_id"])
            feature = record_native_feature(self.repository, feature_name="home_xg_for_mean",
                target_fixture=target,
                target_identity=proof["native_identity"],
                dependencies=[history], window_start="2034-08-01", provider_version="fixture")
            if unverified or feature_date >= at.date().isoformat():
                body = self.repository.get(feature["record_id"])
                body.update(verified=not unverified, match_date=feature_date)
                feature = self.repository.append("feature_evidence", fixture_id + ":home_xg_for_mean", body)
        return market_ref, {"home_xg_for_mean": feature}

    def freeze(self, plan_ref, index, **options):
        market, features = self.inputs(index, **options)
        with fixture_clock(self.start + timedelta(days=index)):
            return CandidateEvaluator(self.root).freeze(plan_ref, fixture_id="fixture-" + str(index),
                                                       market_ref=market, feature_refs=features)

    def result(self, index, *, reversed_teams=False, unproven=False):
        fixture = self.fixtures["fixture-" + str(index)]
        at = self.start + timedelta(days=index, hours=4)
        if not reversed_teams and not unproven:
            return native_leaf(self.repository, fixture, at=at, event_id=900 + index)
        event = {"id": 900 + index, "status": {"type": "finished"},
                 "startTimestamp": parse_fixture_time(fixture["kickoff"]).timestamp(),
                 "homeTeam": {"id": 1002 if reversed_teams else 1001},
                 "awayTeam": {"id": 1001 if reversed_teams else 1002},
                 "homeScore": {"normaltime": 1}, "awayScore": {"normaltime": 0}}
        with fixture_clock(at):
            url = "https://api.sofascore.com/api/v1/event/" + str(900 + index)
            _, source = capture_json_response(response(json.dumps({"event": event}).encode(), url=url),
                base_dir=self.root, provider="sofascore",
                source_url=url, entity=str(900 + index))
            when = at.isoformat()
            identity = self.repository.append("fixture_evidence", "sofascore:" + str(900 + index), {
                "fixture_id": fixture["fixture_id"], "provider": "sofascore",
                "provider_id": str(900 + index),
                "native_home_team_id": 1001, "native_away_team_id": 1002,
                "fixture": {key: fixture[key] for key in
                            ("league", "season", "home_team", "away_team", "kickoff", "status")},
                "source_response": source, "verified": True, "event_time": when,
                "first_seen_at": when, "available_at": when})
            return self.repository.append("result_evidence", fixture["fixture_id"], {
                "league": "la_liga", "home_team": "A", "away_team": "B",
                "match_date": parse_fixture_time(fixture["kickoff"]).astimezone(
                    timezone(timedelta(hours=8))).date().isoformat(),
                "actual_winner": "home", "actual_score": "1-0", "verified": True,
                "event_time": when, "first_seen_at": when, "available_at": when,
                "source_response": source, "source_identity": identity})

    def test_plan_idempotent_frozen_and_unknown_root_rejected(self):
        ref = self.register()
        self.assertEqual(ref, self.register())
        self.plan["limits"]["nll_max"] = 11
        with self.assertRaisesRegex(ValueError, "already_frozen"):
            self.register()
        self.plan["executor"] = "user.python.execute"
        with self.assertRaisesRegex(ValueError, "schema_invalid"):
            self.register()

    def test_same_day_windows_duplicate_queue_and_poststart_plan_rejected(self):
        original = deepcopy(self.plan)
        for changes in ({"max_trials": 2}, {"queue": [self.queue[0], self.queue[0]]},
                        {"windows": {**original["windows"], "fusion_oof": original["windows"]["training"]}}):
            self.plan = {**original, **changes}
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.register()
        self.plan = original
        with fixture_clock(self.start), self.assertRaisesRegex(ValueError, "not_preregistered"):
            self.registry.register(self.plan)

    def test_artifact_bytes_and_execution_fingerprint_drift_rejected(self):
        ref = self.register()
        (self.root / "model.json").write_text("changed")
        # Frozen original bytes remain available; current activation hashes must fail.
        _, documents = self.registry.resolve(ref, before=self.start)
        self.assertEqual(documents["model"], self.documents["model"])
        with self.assertRaisesRegex(ValueError, "hash_mismatch"):
            self.register()
        forged = deepcopy(self.repository.get(ref["record_id"]))
        forged["execution_fingerprint"]["executor"] = "unknown"
        fake = self.repository.append("candidate_plan", "forged", forged)
        with self.assertRaisesRegex(ValueError, "root_or_history"):
            self.registry.resolve(fake, before=self.start)

    def test_named_math_recomputes_market_offset(self):
        docs = deepcopy(self.documents)
        docs["model"]["intercept"] = [0., 1., 0.]
        snapshot = {"passed": True, "features": {"home_xg_for_mean": {"value": 1.2}}}
        result = calculate_candidate(docs, [.5, .3, .2], snapshot)
        self.assertGreater(result["candidate"][1], .3)
        self.assertAlmostEqual(sum(result["candidate"]), 1.)

    def test_changed_artifact_file_blocks_new_freeze(self):
        ref = self.register()
        (self.root / "model.json").write_text("changed after preregistration")
        frozen = self.freeze(ref, 0)
        self.assertEqual(frozen["status"], "BLOCKED", frozen)
        self.assertEqual(self.repository.list_records("candidate_receipt"), [])

    def test_reversed_native_result_teams_cannot_certify(self):
        ref = self.register()
        samples = []
        for index in range(2):
            frozen = self.freeze(ref, index)
            samples.append({"fixture_id": "fixture-" + str(index), "attempt": frozen["record"],
                            "result": self.result(index, reversed_teams=index == 1)})
        cutoff = self.start + timedelta(days=2)
        gate = verify_candidate_queue(self.root, ref, samples, as_of=cutoff, label_cutoff=cutoff)
        self.assertFalse(gate["passed"], gate)

    def test_actual_freeze_receipt_recalculation_and_trial_budget(self):
        ref = self.register()
        frozen = self.freeze(ref, 0)
        self.assertEqual(frozen["status"], "FROZEN", frozen)
        self.assertNotIn("candidate", frozen)
        checked = verify_candidate_sample(self.root, ref, frozen["record"], as_of=self.start)
        self.assertTrue(checked["eligible"], checked)
        self.assertEqual(checked["calculated"]["candidate"], checked["calculated"]["market"])
        with self.assertRaisesRegex(ValueError, "trial_already_consumed"):
            self.freeze(ref, 0)
        self.assertEqual(self.repository.list_records("model_activation"), [])
        self.assertEqual(self.repository.list_records("published_prediction"), [])

    def test_missing_feature_blocks_and_cannot_enter_production(self):
        ref = self.register()
        frozen = self.freeze(ref, 0, unverified=True)
        self.assertEqual(frozen["status"], "BLOCKED", frozen)
        self.assertEqual(self.repository.list_records("candidate_receipt"), [])
        self.assertFalse(verify_candidate_sample(
            self.root, ref, frozen["record"], as_of=self.start)["eligible"])

    def test_queue_empty_future_window_and_self_report_cannot_certify(self):
        ref = self.register()
        cutoff = self.start + timedelta(days=2)
        for at, samples in ((self.start, []), (cutoff, [])):
            gate = verify_candidate_queue(self.root, ref, samples, as_of=at, label_cutoff=cutoff)
            self.assertFalse(gate["passed"], gate)
        with fixture_clock(cutoff), self.assertRaises(ValueError):
            certify_candidate(self.root, ref, [], label_cutoff=cutoff.isoformat())
        self.assertEqual(self.repository.list_records("candidate_acceptance"), [])

    def test_full_native_queue_can_qualify_without_activation_cycle(self):
        ref = self.register()
        samples = []
        for index in range(2):
            frozen = self.freeze(ref, index)
            self.assertEqual(frozen["status"], "FROZEN", frozen)
            samples.append({"fixture_id": "fixture-" + str(index),
                            "attempt": frozen["record"], "result": self.result(index)})
        cutoff = self.start + timedelta(days=2)
        with fixture_clock(cutoff):
            proof = certify_candidate(self.root, ref, samples, label_cutoff=cutoff.isoformat())
        manifest = {key: deepcopy(self.plan[key]) for key in
                    ("league", "input_schema", "components", "parameters", "windows", "market_chain_policy")}
        manifest.update(version="test-only", activated_at=(cutoff + timedelta(hours=1)).isoformat(),
            label_availability_cutoff=cutoff.isoformat(),
            acceptance={"passed": True, "mode": MODE, "evaluation_plan_id": self.plan["plan_id"], "proof": proof})
        gate = validate_manifest(manifest, league="la_liga", as_of=cutoff + timedelta(hours=2),
                                 base_dir=self.root)
        self.assertTrue(gate["passed"], gate)
        self.assertEqual(self.repository.list_records("model_activation"), [])
        changed = deepcopy(manifest)
        changed["parameters"] = {"draw_boost": .3}
        self.assertFalse(validate_manifest(changed, league="la_liga",
            as_of=cutoff + timedelta(hours=2), base_dir=self.root)["passed"])


def parse_fixture_time(value):
    return datetime.fromisoformat(value)
