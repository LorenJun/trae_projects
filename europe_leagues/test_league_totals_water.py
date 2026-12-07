"""比分路由外的大小球候选：时间隔离、公司配对与港水口径。"""
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.research.research_league_totals_water import implied_mean, predict, share, water_features
from domain.market_water import normalize_water_pair
from domain import league_trial_delivery as trial
from domain.prediction_evidence import BEIJING
from domain.publisher import Publisher
from storage.revisions import RevisionRepository


class TestLeagueTotalsWater(unittest.TestCase):
    def test_coldstart_still_rejects_future_model_and_other_league(self):
        model = {"league": "la_liga", "cutoff": "2026-11-03",
                 "maximum_training_date": "2026-11-02", "trained": False}
        row = {"league": "la_liga", "date": "2026-11-03", "base_mean": 2.5}
        self.assertEqual(predict(row, model), 2.5)
        for changes in ({"date": "2026-11-02"}, {"league": "serie_a"}):
            with self.assertRaisesRegex(ValueError, "cutoff_conflict"):
                predict(row | changes, model)

    def test_mean_cap_limits_extreme_water_without_mutating_inputs(self):
        model = {"league": "la_liga", "cutoff": "2026-11-03",
                 "maximum_training_date": "2026-11-02", "trained": True,
                 "names": ["same_line_water"], "mean": [0.], "scale": [.01],
                 "beta": [0., 10.], "shrink": 1.}
        row = {"league": "la_liga", "date": "2026-11-03",
               "base_mean": 2.5, "values": {"same_line_water": .2}}
        original = deepcopy(row)
        self.assertLessEqual(predict(row, model)/2.5, 1.161835)
        self.assertEqual(row, original)

    def test_format_switch_does_not_fabricate_water_move(self):
        market = {"companies": [{"company": "A",
            "initial": {"line": 2.75, "over": .9, "under": .95, "format": "hong_kong"},
            "final": {"line": 2.75, "over": 1.9, "under": 1.95, "format": "decimal"}}]}
        values, evidence = water_features(market, 2.75)
        self.assertEqual(values["same_line_water"], 0.)
        self.assertAlmostEqual(values["effective_mean_move"], 0.)
        self.assertEqual(evidence["same_line_companies"], 1)

    def test_changed_line_and_duplicate_company_never_become_same_line_water(self):
        row = {"company": "A", "initial": {"line": 2.5, "over": 1.9, "under": 1.9},
               "final": {"line": 2.75, "over": 1.9, "under": 1.9}}
        values, evidence = water_features({"companies": [row]}, 2.75)
        self.assertTrue(values["same_line_missing"])
        self.assertEqual(values["line_move"], .25)
        self.assertIsNone(evidence["paired"][0]["same_line_water"])
        with self.assertRaisesRegex(ValueError, "no_matched"):
            water_features({"companies": [row, deepcopy(row)]}, 2.75)

    def test_quarter_line_quote_inverts_split_stake_probability(self):
        prices = normalize_water_pair({"over": 1.8, "under": 2., "format": "decimal"})
        mean = implied_mean(2.25, prices)
        self.assertAlmostEqual(share(mean, 2.25), (1/1.8)/(1/1.8+1/2), places=9)


class TestTrialDelivery(unittest.TestCase):
    """Isolated receipts exercise real projection, publisher and scheduler boundaries."""
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.records = RevisionRepository(self.root)
        self.clock = datetime.now(BEIJING)
        self.league = "premier_league"
        self.route = {"record_id": "isolated-direction", "payload_hash": "isolated"}
        self.score_route = {"record_id": "isolated-score", "payload_hash": "isolated"}
        self.calculated = {"target": {"league": self.league, "date": self.clock.date().isoformat(),
            "kickoff": (self.clock + timedelta(hours=2)).isoformat()},
            "features": {"direction_features": [0., 2.7] + [0.] * 17 + [2.5]},
            "probabilities": [.4, .3, .3], "market_review_snapshot": {}}
        self.model = {"league": self.league, "model": {"league": self.league,
            "cutoff": self.clock.date().isoformat(), "maximum_training_date": None,
            "recipe": "baseline"}}
        self.snapshot = {"match_id": "isolated-test", "home_team": "A", "away_team": "B",
            "captured_at": (self.clock - timedelta(seconds=5)).isoformat(),
            "欧赔": {"final": {"home": 2.4, "draw": 3.2, "away": 3.2}},
            "亚值": {"final": {"handicap_value": -.25, "home_water": .9,
                              "away_water": .95, "format": "hong_kong"}},
            "大小球": {"final": {"line": 2.5, "over": 1.9, "under": 1.9, "format": "decimal"},
                "companies": [{"company": "A",
                "final": {"line": 2.5, "over": 1.9, "under": 1.9, "format": "decimal"}}]}}
        from domain.market_quality import assess_full_real_market
        self.assertTrue(assess_full_real_market(self.snapshot)["passed"])
        auth = self.records.append("league_trial_delivery_route", self.league, {
            "schema": trial.SCHEMA, "league": self.league, "direction_route": self.route,
            "score_route": self.score_route, "totals_route": None, "authorized": True,
            "production_qualified": False, "dependencies": {},
            "effective_at": (self.clock - timedelta(seconds=10)).isoformat()})
        direction = self.records.append("league_market_inference_receipt", "isolated-fixture", {
            "inputs": {"route": self.route, "identity": {}, "source": {},
                "snapshot": self.snapshot, "as_of": self.clock.isoformat()},
            "calculated": self.calculated})
        projection = trial.score.calculate(self.root, self.model, self.calculated)
        scores = self.records.append("league_score_inference_receipt", "isolated-fixture", {
            "direction_receipt": trial.score.reference(direction), "route": self.score_route,
            "as_of": self.clock.isoformat(), "score_projection": projection})
        self.source = {"candidate_trial_refs": {"authorization": trial.score.reference(auth),
            "direction": trial.score.reference(direction), "score": trial.score.reference(scores),
            "totals": None}}
        patches = (
            patch.object(trial.market, "selected_route", return_value=self.route),
            patch.object(trial.market, "resolve_route", return_value={}),
            patch.object(trial.market, "calculate", return_value=self.calculated),
            patch.object(trial.score, "selected_route", return_value=self.score_route),
            patch.object(trial.score, "resolve_route", return_value=self.model))
        for mocked in patches:
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_client_fields_cannot_override_receipts_or_grant_production(self):
        result = trial.project(self.root, self.source | {"final_probabilities": {"home_win": 1}},
                               now=self.clock)
        self.assertEqual(result["final_probabilities"]["home_win"], .4)
        self.assertTrue(result["prediction_blocked"])
        self.assertFalse(result["production_qualified"])
        self.assertEqual(result["candidate_delivery_status"], "complete")

    def test_expired_missing_score_and_tampered_hash_block(self):
        with self.assertRaisesRegex(ValueError, "expired"):
            trial.project(self.root, self.source, now=self.clock + timedelta(hours=3))
        for kind in ("score", "direction", "authorization"):
            source = deepcopy(self.source)
            source["candidate_trial_refs"][kind]["payload_hash"] = "tampered"
            with self.assertRaisesRegex(ValueError, "receipt_invalid"):
                trial.project(self.root, source, now=self.clock)
        source = deepcopy(self.source)
        source["candidate_trial_refs"]["score"] = None
        with self.assertRaisesRegex(ValueError, "receipt_invalid"):
            trial.project(self.root, source, now=self.clock)

    def test_queue_stores_references_rechecks_and_cancels_after_kickoff(self):
        publisher = Publisher(self.root)
        outbox = publisher.enqueue_aggregate([{"result": self.source}],
            channel="candidate_workspace", key="isolated", metadata={}, now=self.clock)
        payload = self.records.history("delivery_request", outbox)[-1]["payload"]
        self.assertIn("trial_refs", payload["members"][0])
        self.assertNotIn("blocked_envelope", payload["members"][0])
        self.assertIsNotNone(publisher.aggregate_envelope(payload, now=self.clock))
        self.assertIsNone(publisher.aggregate_envelope(payload, now=self.clock + timedelta(hours=3)))
        from domain.local_delivery import workspace_sender
        outcome = publisher.deliver(outbox, workspace_sender(self.root),
            authorized_channels={"candidate_workspace"}, now=self.clock)
        self.assertEqual(outcome["status"], "DELIVERED")
        self.assertEqual(len(list((self.root / ".okooo-scraper/runtime/candidate_deliveries").glob("*.json"))), 1)

    def test_new_direction_receipt_supersedes_old_queue(self):
        old = self.records.get_record(self.source["candidate_trial_refs"]["direction"]["record_id"])
        self.records.append(old["kind"], old["entity"], old["payload"] | {"new_version": True})
        with self.assertRaisesRegex(ValueError, "superseded"):
            trial.project(self.root, self.source, now=self.clock)

    def test_public_and_card_and_scheduler_use_same_verified_candidate(self):
        import json
        from types import SimpleNamespace
        import daily_auto_predict as scheduler
        from domain.publication import public_prediction
        from feishu_prediction_layout import detailed_match_elements
        public = public_prediction(self.source | {"_artifact_base_dir": str(self.root)}, now=self.clock)
        self.assertEqual(public["candidate_delivery_status"], "complete")
        text = str(detailed_match_elements(public, 1, 1, object, base_dir=self.root))
        self.assertIn("候选自动试运行", text)
        self.assertIn("比分绝对概率", text)
        with patch.object(scheduler, "BASE_DIR", self.root), patch.object(scheduler, "run_owned",
                return_value=SimpleNamespace(stdout=json.dumps({"success": True, "data": public}),
                                             stderr="", returncode=0)):
            result = scheduler._predict_once({"home_team": "A", "away_team": "B",
                "league": self.league, "match_date": self.clock.date().isoformat(),
                "match_time": "23:00", "match_id": "isolated"}, 1)
        self.assertEqual(result.status, "ok")


if __name__ == "__main__":
    unittest.main()
