"""新契约真实边界；全部盘口和资格记录为隔离测试夹具。"""
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import unittest
from unittest.mock import patch

from domain.prediction_evidence import BEIJING
from domain.market_chain import assess_market_chain
from domain.model_manifest import ManifestRegistry, validate_manifest, COMPONENTS
from domain.evaluation_modes import sample_eligibility, checkpoint_sample
from domain.market_settlement import settle_market, market_return_distribution
from domain.joint_distribution import derive_joint, project_outcomes


def qualified_fixture(clock):
    timestamp = clock.isoformat()
    policy = {"qualified": True, "policy_version": "test-only",
              "max_quote_age_seconds": 1800, "max_market_skew_seconds": 300}
    snapshot = {"captured_at": timestamp, "identity_verified": True}
    for name, prices, line in (("欧赔", {"home": 2.5, "draw": 3.1, "away": 2.7}, None),
                               ("亚值", {"home_water": 1.9, "away_water": 1.9}, 0),
                               ("大小球", {"over": 1.9, "under": 1.9}, 2.5)):
        row = {**prices, "bookmaker": "fixture-bookmaker", "market_id": name,
               "rules": "90_minutes", "source_snapshot_id": "test-raw",
               "raw_format": "decimal", "raw_value": dict(prices),
               "quote_at": timestamp, "available_at": timestamp, "verified": True,
               "line": line, "perspective": "home"}
        snapshot[name] = {"final": {**row, "handicap_value": line},
                          "initial": {**row, "source_kind": "source_opening"},
                          "latest_as_of": dict(row)}
    windows = {}
    for i, name in enumerate(("training", "fusion_oof", "calibration", "evaluation")):
        windows[name] = {"start": (clock - timedelta(days=20 - 3 * i)).isoformat(),
                         "end": (clock - timedelta(days=18 - 3 * i)).isoformat()}
    manifest = {"version": "fixture-v1", "league": "test_league", "input_schema": "fixture",
                "activated_at": (clock - timedelta(days=1)).isoformat(),
                "label_availability_cutoff": (clock - timedelta(days=5)).isoformat(),
                "windows": windows, "market_chain_policy": policy,
                "acceptance": {"passed": True, "mode": "LIVE_FROZEN", "evaluation_plan_id": "fixture-only"},
                "components": {name: {"version": "fixture", "sha256": "test-hash",
                                     "algorithm": "fixture", "path": name + ".bin"} for name in COMPONENTS}}
    return snapshot, policy, manifest


def isolate_acceptance_dependency(case):
    """仅供其他职责的隔离测试；不mock文件/窗口门，不用于验收验证器测试。"""
    return case.enterContext(patch("domain.model_acceptance.verify_acceptance", autospec=True,
                                  return_value={"passed": True, "errors": []}))


def write_fixture_artifacts(manifest, root):
    for name, component in manifest["components"].items():
        raw = name.encode()
        (Path(root) / component["path"]).write_bytes(raw)
        component["sha256"] = hashlib.sha256(raw).hexdigest()


class MarketChainTest(unittest.TestCase):
    def setUp(self):
        self.clock = datetime(2030, 1, 1, 18, tzinfo=BEIJING)
        self.snapshot, self.policy, self.manifest = qualified_fixture(self.clock)

    def test_complete_chain_passes(self):
        gate = assess_market_chain(self.snapshot, as_of=self.clock, policy=self.policy)
        self.assertTrue(gate["passed"], gate)

    def test_each_required_metadata_gap_blocks(self):
        for market in ("欧赔", "亚值", "大小球"):
            for phase in ("initial", "latest_as_of"):
                for field in ("quote_at", "available_at", "bookmaker", "rules", "source_snapshot_id",
                              "raw_format", "raw_value"):
                    with self.subTest(market=market, phase=phase, field=field):
                        snapshot = deepcopy(self.snapshot)
                        snapshot[market][phase].pop(field)
                        self.assertFalse(assess_market_chain(snapshot, as_of=self.clock,
                                                             policy=self.policy)["passed"])

    def test_company_mismatch_and_fake_opening_block(self):
        for field, value in (("bookmaker", "other"), ("source_kind", "aggregated")):
            snapshot = deepcopy(self.snapshot)
            snapshot["欧赔"]["initial"][field] = value
            self.assertFalse(assess_market_chain(snapshot, as_of=self.clock, policy=self.policy)["passed"])

    def test_future_quote_and_stale_quote_block(self):
        for offset in (1, -1900):
            snapshot = deepcopy(self.snapshot)
            snapshot["大小球"]["latest_as_of"]["quote_at"] = (
                self.clock + timedelta(seconds=offset)).isoformat()
            self.assertFalse(assess_market_chain(snapshot, as_of=self.clock, policy=self.policy)["passed"])

    def test_async_chain_and_unqualified_threshold_block(self):
        snapshot = deepcopy(self.snapshot)
        snapshot["大小球"]["latest_as_of"]["quote_at"] = (self.clock - timedelta(minutes=6)).isoformat()
        snapshot["大小球"]["initial"]["quote_at"] = (self.clock - timedelta(hours=1)).isoformat()
        self.assertIn("markets:asynchronous",
                      assess_market_chain(snapshot, as_of=self.clock, policy=self.policy)["errors"])
        self.assertFalse(assess_market_chain(self.snapshot, as_of=self.clock, policy={})["passed"])


class ManifestTest(unittest.TestCase):
    def setUp(self):
        self.clock = datetime(2030, 1, 1, 18, tzinfo=BEIJING)
        _, _, self.manifest = qualified_fixture(self.clock)

    def test_future_wrong_league_and_window_overlap_rejected(self):
        for field, value in (("league", "other"), ("activated_at", (self.clock + timedelta(days=1)).isoformat())):
            manifest = {**self.manifest, field: value}
            self.assertFalse(validate_manifest(manifest, league="test_league", as_of=self.clock)["passed"])
        manifest = deepcopy(self.manifest)
        manifest["windows"]["evaluation"] = dict(manifest["windows"]["calibration"])
        self.assertFalse(validate_manifest(manifest, league="test_league", as_of=self.clock)["passed"])

    def test_missing_component_and_posthoc_qualification_rejected(self):
        manifest = deepcopy(self.manifest)
        manifest["components"].pop("similarity")
        self.assertFalse(validate_manifest(manifest, league="test_league", as_of=self.clock)["passed"])
        manifest = deepcopy(self.manifest)
        manifest["acceptance"]["mode"] = "POSTHOC_EXPLORATION"
        self.assertFalse(validate_manifest(manifest, league="test_league", as_of=self.clock)["passed"])

    def test_activation_restore_and_artifact_tamper(self):
        verifier = isolate_acceptance_dependency(self)
        with TemporaryDirectory() as directory:
            manifest = deepcopy(self.manifest)
            for name, component in manifest["components"].items():
                raw = name.encode()
                (Path(directory) / component["path"]).write_bytes(raw)
                component["sha256"] = hashlib.sha256(raw).hexdigest()
            registry = ManifestRegistry(directory)
            registry.activate(manifest, now=self.clock.isoformat())
            self.assertIsNone(registry.resolve("test_league", as_of=self.clock - timedelta(days=2)))
            second = deepcopy(manifest)
            second.update(version="fixture-v2", activated_at=self.clock.isoformat())
            registry.activate(second, now=self.clock.isoformat())
            registry.rollback("test_league", version="fixture-v1", now=(self.clock + timedelta(hours=1)).isoformat())
            self.assertEqual(registry.resolve("test_league", as_of=self.clock + timedelta(hours=2))["version"], "fixture-v1")
            (Path(directory) / "risk.bin").write_text("changed")
            self.assertFalse(validate_manifest(manifest, league="test_league", as_of=self.clock,
                                               base_dir=directory)["passed"])
            self.assertTrue(verifier.called)


class CheckpointTest(unittest.TestCase):
    def setUp(self):
        self.clock = datetime(2030, 1, 1, 18, tzinfo=BEIJING)
        self.record = {"fixture_id": "fixture-1", "mode": "LIVE_FROZEN", "checkpoint": "T-1h",
                       "run_as_of": self.clock.isoformat(), "frozen_at": self.clock.isoformat(),
                       "published_at": self.clock.isoformat(), "delivered_at": self.clock.isoformat(),
                       "kickoff": (self.clock + timedelta(hours=2)).isoformat(),
                       "manifest_gate": {"passed": True}, "all_evidence_available_as_of": True,
                       "revision": 1}

    def test_legacy_missing_delivery_and_replay_separate(self):
        self.assertFalse(sample_eligibility({})["eligible"])
        undelivered = deepcopy(self.record)
        undelivered.pop("delivered_at")
        self.assertFalse(sample_eligibility(undelivered)["eligible"])
        undelivered["mode"] = "ASOF_REPLAY"
        self.assertTrue(sample_eligibility(undelivered)["eligible"])

    def test_checkpoint_selects_latest_available_not_best_result(self):
        later = {**self.record, "revision": 2, "run_as_of": (self.clock + timedelta(minutes=1)).isoformat(),
                 "frozen_at": (self.clock + timedelta(minutes=1)).isoformat(),
                 "published_at": (self.clock + timedelta(minutes=1)).isoformat(),
                 "delivered_at": (self.clock + timedelta(minutes=1)).isoformat()}
        picked = checkpoint_sample([self.record, later], fixture_id="fixture-1",
                                   mode="LIVE_FROZEN", checkpoint="T-1h", at=self.clock)
        self.assertEqual(picked["revision"], 1)
        later["revoked"] = True
        picked = checkpoint_sample([self.record, later], fixture_id="fixture-1",
                                   mode="LIVE_FROZEN", checkpoint="T-1h", at=self.clock + timedelta(minutes=2))
        self.assertEqual(picked["revision"], 1)


class SettlementTest(unittest.TestCase):
    def test_home_away_quarter_handicap_true_quote_profit(self):
        cases = [(1, 1, -.25, "home", "half_loss", -.5),
                 (1, 1, -.25, "away", "half_win", .6),
                 (2, 1, -.75, "home", "half_win", .6),
                 (2, 1, -1, "home", "push", 0),
                 (0, 1, 1.25, "home", "half_win", .6)]
        for home, away, line, side, label, profit in cases:
            with self.subTest(line=line, side=side):
                result = settle_market(home, away, market="AH", line=line, side=side, decimal_odds=2.2)
                self.assertEqual(result["label"], label)
                self.assertAlmostEqual(result["profit"], profit)

    def test_totals_fee_and_invalid_rules(self):
        result = settle_market(2, 1, market="OU", line=2.75, side="over", decimal_odds=1.8, fee=.1)
        self.assertAlmostEqual(result["profit"], .36)
        with self.assertRaises(ValueError):
            settle_market(1, 1, market="AH", line=.3, side="home", decimal_odds=2)

    def test_five_state_distribution_and_nonconserved_mass(self):
        result = market_return_distribution({"0-0": .5, "1-0": .5}, market="AH",
                                            line=-.25, side="home", decimal_odds=2.2)
        self.assertAlmostEqual(sum(result["states"].values()), 1)
        self.assertAlmostEqual(result["ev"], .35)
        with self.assertRaises(ValueError):
            market_return_distribution({"0-0": .9}, market="AH", line=0, side="home", decimal_odds=2)


class JointTest(unittest.TestCase):
    def test_bounded_projection_conserves_marginals_and_top_mass(self):
        q = {"1-0": .4, "0-0": .2, "0-1": .4}
        target = {"home_win": .3, "draw": .4, "away_win": .3}
        projected, diagnostics = project_outcomes(q, target, max_reweight=3)
        derived = derive_joint(projected, target_1x2=target, tail_mass=0)
        self.assertTrue(derived["passed"])
        self.assertEqual(derived["probability_top_scores"][0][0], "0-0")
        self.assertTrue(diagnostics["changes_totals"])

    def test_zero_support_extreme_projection_tail_and_mismatch_fail(self):
        with self.assertRaisesRegex(ValueError, "zero_support"):
            project_outcomes({"1-0": .5, "0-1": .5}, {"home_win": .3, "draw": .4, "away_win": .3},
                             max_reweight=3)
        with self.assertRaisesRegex(ValueError, "extreme_projection"):
            project_outcomes({"1-0": .49, "0-0": .02, "0-1": .49},
                             {"home_win": .3, "draw": .4, "away_win": .3}, max_reweight=3)
        self.assertFalse(derive_joint({"0-0": 1}, tail_mass=None)["passed"])
        self.assertFalse(derive_joint({"0-0": 1}, target_1x2={"home_win": 1}, tail_mass=0)["passed"])


class EvidenceReferenceTest(unittest.TestCase):
    def test_historical_evidence_requires_known_match_date(self):
        from domain.evidence_records import evidence_eligible
        evidence = {"event_time": "2029-01-01", "first_seen_at": "2029-01-02",
                    "available_at": "2029-01-02", "verified": True}
        self.assertFalse(evidence_eligible(evidence, as_of="2030-01-01", cutoff_date="2030-01-01"))
        evidence["match_date"] = "2029-01-01"
        self.assertTrue(evidence_eligible(evidence, as_of="2030-01-01", cutoff_date="2030-01-01"))

    def test_live_reference_binds_kind_entity_identity_distribution_and_delivery(self):
        verifier = isolate_acceptance_dependency(self)
        from domain.evaluation_governance import verify_sample
        from storage.revisions import RevisionRepository, digest
        clock = datetime(2030, 1, 1, 18, tzinfo=BEIJING)
        _, _, manifest = qualified_fixture(clock)
        with TemporaryDirectory() as directory:
            write_fixture_artifacts(manifest, directory)
            repository = RevisionRepository(directory)
            evidence = {"event_time": clock.isoformat(), "first_seen_at": clock.isoformat(),
                        "available_at": clock.isoformat(), "verified": True,
                        "match_date": "2030-01-01"}
            ref = repository.append("market_evidence", "match-1", evidence)
            source = {"fixture_id": "fixture-1", "run_id": "run-1", "prediction_id": "run-1",
                      "run_as_of": clock.isoformat(), "model_manifest": manifest,
                      "final_probabilities": {"home_win": .3, "draw": .4, "away_win": .3}}
            pub = repository.append("published_prediction", "run-1", {
                "source": source, "published_at": clock.isoformat()})
            event = repository.append("delivery_event", "outbox-1", {
                "record_id": pub["record_id"], "prediction_id": "run-1", "status": "DELIVERED",
                "at": clock.isoformat(), "receipt": {"confirmed": True, "receipt_id": "test-only"}})
            row = {**source, "league": "test_league", "mode": "LIVE_FROZEN", "checkpoint": "T-1h",
                   "frozen_at": clock.isoformat(), "published_at": clock.isoformat(),
                   "delivered_at": clock.isoformat(), "kickoff": (clock + timedelta(hours=2)).isoformat(),
                   "manifest_gate": {"passed": True}, "all_evidence_available_as_of": True,
                   "publication_record_id": pub["record_id"], "delivery_event_id": event["record_id"],
                   "evidence_ids": [ref["record_id"]], "evidence_bindings": {
                       ref["record_id"]: {"kind": "market_evidence", "entity": "match-1",
                                          "payload_hash": digest(evidence)}}}
            self.assertTrue(verify_sample(row, repository)["eligible"])
            for field, value in (("fixture_id", "other-fixture"), ("run_id", "other-run"),
                                 ("final_probabilities", {"home_win": .8, "draw": .1, "away_win": .1}),
                                 ("delivered_at", (clock + timedelta(minutes=1)).isoformat())):
                with self.subTest(field=field):
                    self.assertFalse(verify_sample({**row, field: value}, repository)["eligible"])
            forged = deepcopy(row)
            forged["evidence_bindings"][ref["record_id"]]["entity"] = "another-match"
            self.assertFalse(verify_sample(forged, repository)["eligible"])
            self.assertTrue(verifier.called)
            fake = repository.append("unrelated_record", "run-1", repository.get(pub["record_id"]))
            forged = {**row, "publication_record_id": fake["record_id"]}
            self.assertFalse(verify_sample(forged, repository)["eligible"])
