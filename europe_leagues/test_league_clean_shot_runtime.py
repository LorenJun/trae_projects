"""联合矩阵结算、前日窗口及候选交付的隔离回归。"""
from copy import deepcopy
from datetime import timedelta
import json
import unittest
from unittest.mock import patch

import numpy as np
from domain import league_clean_shot_runtime as clean
from domain import league_trial_delivery as trial
from storage.input_objects import store_input_object
from storage.revisions import digest
import test_league_totals_water as existing


class TestCleanMatrix(unittest.TestCase):
    def test_split_stake_uses_same_score_mass_and_keeps_absolute_probabilities(self):
        q = np.zeros((clean.joint.GRID+1)**2)
        for h, a, p in ((0, 0, .1), (1, 1, .2), (2, 0, .3), (1, 2, .4)):
            q[h*(clean.joint.GRID+1)+a] = p
        result = clean.project_matrix(q, [.3, .3, .4], 2.25,
                                      {"over": 1.9, "under": 2.0}, {})
        scores = result["score_projection"]
        totals = result["totals_projection"]
        self.assertEqual(scores["global_top3"][0], ("1-2", .4))
        self.assertAlmostEqual(sum(scores["goal_intensities"].values()), totals["total_lambda"])
        self.assertLess(scores["maximum_marginal_error"], 1e-12)
        over = totals["distributions"]["over"]
        under = totals["distributions"]["under"]
        self.assertAlmostEqual(over["loss"], .1)
        self.assertAlmostEqual(over["half_loss"], .5)
        self.assertAlmostEqual(over["win"], .4)
        self.assertAlmostEqual(over["win_stake"], .4)
        self.assertAlmostEqual(over["loss_stake"], .35)
        self.assertAlmostEqual(under["half_win"], .5)
        self.assertAlmostEqual(over["expected_net_return"], .01)
        self.assertAlmostEqual(sum(over[k] for k in ("win", "half_win", "push", "half_loss", "loss")), 1)

    def test_window_excludes_other_league_and_entire_target_day(self):
        target = {"id": "target", "league": clean.LEAGUE, "season": "2026",
                  "date": "2026-11-03", "home_id": "A", "away_id": "B"}
        def fact(day, league=clean.LEAGUE, value=1):
            return {"id": league+day, "league": league, "season": "2026", "date": day,
                    "teams": ["A", "B"], "stats": [{k: value for k in (
                        "shot_xg", "np_xg", "setpiece_xg", "eleven_np_xg", "tied_np_xg")}]*2,
                    "tied_regulation_minutes_proxy": 45, "eleven_regulation_minutes_proxy": 90}
        prior = [fact(f"2026-10-{d}") for d in (25, 26, 27)]
        output = clean.window(target, prior)
        poison = [fact("2026-11-03", value=999), fact("2026-11-04", value=999),
                  fact("2026-10-28", "serie_a", 999)]
        self.assertEqual(clean.window(target, prior+poison), output)
        with self.assertRaisesRegex(ValueError, "coldstart"):
            clean.window(target, prior[:2]+poison)


class TestCleanDelivery(existing.TestTrialDelivery):
    def setUp(self):
        super().setUp()
        self.clean_route = {"record_id": "isolated-clean", "payload_hash": "isolated"}
        self.package = {"cutoff": self.clock.date().isoformat(), "maximum_training_date": "2026-10-30",
                        "direction_route": self.route, "score_route": self.score_route,
                        "models": {name: {"trained": True, "names": [], "mean": [], "scale": [],
                                  "beta": [value], "shrink": 1.}
                                   for name, value in (("direction", .1), ("draw", .05), ("total", .1))}}
        self.snapshot["欧赔"] = {"final": {"home": 2.4, "draw": 3.2, "away": 3.1}}
        self.snapshot["亚值"] = {"final": {"handicap_value": -.25, "home_water": .9, "away_water": .95}}
        self.snapshot["大小球"]["final"] = {"line": 2.5, "over": 1.9, "under": 1.9}
        # Reissue the direction receipt because its snapshot is frozen.
        direction = self.records.append("league_market_inference_receipt", "isolated-fixture", {
            "inputs": {"route": self.route, "identity": {}, "source": {},
                "snapshot": self.snapshot, "as_of": self.clock.isoformat()},
            "calculated": self.calculated})
        scores = self.records.append("league_score_inference_receipt", "isolated-fixture", {
            "route": self.score_route, "direction_receipt": trial.score.reference(direction),
            "as_of": self.clock.isoformat(),
            "score_projection": trial.score.calculate(self.root, self.model, self.calculated)})
        auth = self.records.append("league_trial_delivery_route", self.league, {
            "schema": trial.SCHEMA, "league": self.league, "direction_route": self.route,
            "score_route": self.score_route, "totals_route": None, "clean_shot_route": self.clean_route,
            "authorized": True, "production_qualified": False, "dependencies": {},
            "effective_at": (self.clock-timedelta(seconds=10)).isoformat()})
        self.source["candidate_trial_refs"].update(
            authorization=trial.score.reference(auth), direction=trial.score.reference(direction),
            score=trial.score.reference(scores))
        self.feature = {"values": {}, "dependencies": [{"maximum_date": "2026-10-30"}]*2}
        for mock in (
            patch.object(clean, "selected_route", side_effect=lambda root, league:
                         self.clean_route if league == self.league else None),
            patch.object(clean, "resolve_route", return_value=self.package),
            patch.object(clean, "live_window", return_value=self.feature)):
            mock.start()
            self.addCleanup(mock.stop)
        projected = clean.calculate(self.root, self.package, self.calculated,
                                    self.records.get_record(direction["record_id"])["payload"]["inputs"], self.model)
        row = self.records.append("league_clean_shot_inference_receipt", "isolated-fixture", {
            "schema": clean.SCHEMA, "route": self.clean_route,
            "direction_receipt": trial.score.reference(direction), "score_receipt": trial.score.reference(scores),
            "as_of": self.clock.isoformat(), "joint_projection": projected, "production_qualified": False})
        self.source["candidate_trial_refs"]["clean_shot"] = trial.score.reference(row)
        self.projected = projected

    def test_client_fields_cannot_override_receipts_or_grant_production(self):
        result = trial.project(self.root, self.source | {"final_probabilities": {"home_win": 1}},
                               now=self.clock)
        self.assertEqual(list(result["final_probabilities"].values()), self.projected["probabilities"])
        self.assertNotEqual(result["final_probabilities"]["home_win"], .4)
        self.assertEqual(result["candidate_score_projection"]["recipe"], clean.ARM)
        self.assertEqual(result["over_under"]["distribution_source"], "same_joint_score_matrix")
        self.assertTrue(result["prediction_blocked"])
        self.assertFalse(result["production_qualified"])
        self.assertEqual(result["candidate_delivery_status"], "complete")

    def test_aggregate_and_local_replay_preserve_sealed_candidate_and_shadow(self):
        from domain.publisher import Publisher
        from domain.local_delivery import workspace_sender
        from domain.selection_decision import verified
        from storage.revisions import RevisionConflict
        def attach(root, projection):
            projection["new_information_shadow"] = {"status": "frozen", "reference": {"record_id": "first"}}
            return projection
        publisher = Publisher(self.root)
        with patch("domain.prematch_increment.attach", side_effect=attach):
            outbox = publisher.enqueue_aggregate([{"result": self.source}],
                channel="candidate_workspace", key="sealed-candidate", metadata={}, now=self.clock)
        payload = self.records.history("delivery_request", outbox)[-1]["payload"]
        expected = payload["members"][0]["candidate_envelope"]
        with patch("domain.selection_decision.candidate", side_effect=AssertionError("reselected")):
            envelope = publisher.aggregate_envelope(payload, now=self.clock)
            self.assertEqual(envelope["entries"][0]["result"], expected)
            verified(envelope["entries"][0]["result"])
            sender = workspace_sender(self.root)
            sender("candidate_workspace", envelope, idempotency_key=outbox)
            sender("candidate_workspace", envelope, idempotency_key=outbox)
        path = self.root/".okooo-scraper/runtime/candidate_deliveries"/(outbox+".json")
        self.assertEqual(json.loads(path.read_text()), expected)
        damaged = deepcopy(payload)
        damaged["members"][0]["candidate_envelope"]["new_information_shadow"]["status"] = "changed"
        self.assertIsNone(publisher.aggregate_envelope(damaged, now=self.clock))
        for field in ("over_under", "candidate_score_projection"):
            damaged = deepcopy(payload)
            damaged["members"][0]["candidate_envelope"][field]["tampered"] = True
            self.assertIsNone(publisher.aggregate_envelope(damaged, now=self.clock))
        path.write_text("{}")
        with self.assertRaises(RevisionConflict):
            sender("candidate_workspace", envelope, idempotency_key=outbox)

    def test_missing_tampered_or_recomputed_clean_receipt_blocks(self):
        for linked in (None, self.source["candidate_trial_refs"]["clean_shot"] | {"payload_hash": "tamper"}):
            source = deepcopy(self.source)
            source["candidate_trial_refs"]["clean_shot"] = linked
            with self.assertRaisesRegex(ValueError, "receipt_invalid"):
                trial.project(self.root, source, now=self.clock)
        with patch.object(clean, "calculate", return_value=self.projected | {"tamper": 1}):
            with self.assertRaisesRegex(ValueError, "recomputation_conflict"):
                trial.project(self.root, self.source, now=self.clock)

    def test_old_authorization_cannot_fall_back_when_overlay_selected(self):
        rows = self.records.history("league_trial_delivery_route", self.league)
        self.records.append("league_trial_delivery_route", self.league,
                            rows[-1]["payload"] | {"clean_shot_route": None})
        self.source["candidate_trial_refs"]["authorization"] = trial.score.reference(
            self.records.history("league_trial_delivery_route", self.league)[-1])
        with self.assertRaisesRegex(ValueError, "clean_shot_route_superseded"):
            trial.project(self.root, self.source, now=self.clock)

    def test_time_league_missing_markets_and_history_block(self):
        direction = self.records.get_record(self.source["candidate_trial_refs"]["direction"]["record_id"])
        for target_change in ({"date": "2026-10-30"}, {"league": "la_liga"}):
            changed = deepcopy(self.calculated)
            changed["target"].update(target_change)
            with self.assertRaisesRegex(ValueError, "time_or_league_conflict"):
                clean.calculate(self.root, self.package, changed, direction["payload"]["inputs"], self.model)
        for kind in ("欧赔", "亚值", "大小球"):
            inputs = deepcopy(direction["payload"]["inputs"])
            inputs["snapshot"].pop(kind)
            with self.assertRaisesRegex(ValueError, "three_markets_required"):
                clean.calculate(self.root, self.package, self.calculated, inputs, self.model)
        with patch.object(clean, "live_window", side_effect=ValueError("raw_shots_or_events_missing")):
            with self.assertRaisesRegex(ValueError, "raw_shots_or_events_missing"):
                trial.project(self.root, self.source, now=self.clock)

    def test_attach_records_joint_receipt_and_records_missing_history_failure(self):
        source = {"league_code": self.league, "candidate_execution_status": "complete",
                  "candidate_receipt": self.source["candidate_trial_refs"]["direction"],
                  "candidate_score_receipt": self.source["candidate_trial_refs"]["score"]}
        result = clean.attach(self.root, deepcopy(source))
        self.assertEqual(result["candidate_clean_shot_status"], "complete")
        row = self.records.get_record(result["candidate_clean_shot_receipt"]["record_id"])
        self.assertEqual(digest(row["payload"]["joint_projection"]), digest(self.projected))
        with patch.object(clean, "live_window", side_effect=ValueError("raw_shots_or_events_missing")):
            blocked = clean.attach(self.root, deepcopy(source))
        self.assertEqual(blocked["candidate_clean_shot_status"], "blocked")
        self.assertNotIn("candidate_clean_shot_receipt", blocked)
        failures = self.records.history("league_clean_shot_execution_failure", self.league)
        self.assertEqual(failures[-1]["payload"]["error"], "raw_shots_or_events_missing")

    def test_live_window_rebuilds_current_season_from_receipt_batch(self):
        target = self.calculated["target"] | {"season": "2026"}
        with self.records.transaction() as connection:
            linked = store_input_object(self.records, json.dumps([
                {"id": "old", "league": self.league, "season": "2025"},
                {"id": "stale-current", "league": self.league, "season": "2026"}]), connection=connection)
            raw = store_input_object(self.records, "frozen-raw", connection=connection)
        fact = {"native_event_id": "fresh", "kickoff": "2026-10-30T00:00:00+00:00"}
        same_day = {"native_event_id": "same-day", "kickoff": self.clock.isoformat()}
        batch = {"documents": {"fresh": {"source": {"sha256": "audit"}, "body_object": raw}}}
        # Bypass only the setUp feature mock; exercise the actual live adapter.
        with patch.object(clean, "resolve_batch", return_value=(batch, [], [fact, same_day])), \
             patch.object(clean.clean, "extract", return_value={"id": "fresh", "season": "2026"}) as extract, \
             patch.object(clean, "window", return_value={}) as window:
            original_live(self.root, {"objects": {"clean_facts": linked}}, {"target": target},
                          {"source": {"record_id": "batch"}, "as_of": self.clock.isoformat()})
        extract.assert_called_once_with(fact | {"source": {"sha256": "audit"}}, b"frozen-raw")
        self.assertEqual([r["id"] for r in window.call_args.args[1]], ["old", "fresh"])


original_live = clean.live_window


class TestCleanRoute(unittest.TestCase):
    setUp = existing.TestTrialDelivery.setUp

    def test_frozen_dependency_and_base_route_changes_reject_execution(self):
        body = {"schema": clean.SCHEMA, "league": self.league, "execution_selected": True,
                "production_qualified": False, "effective_at": self.clock.isoformat(),
                "dependencies": {}, "numerical_versions": [clean.scipy.__version__, clean.np.__version__],
                "direction_route": self.route, "score_route": self.score_route}
        linked = trial.score.reference(self.records.append("league_clean_shot_model_route", self.league, body))
        clean.resolve_route(self.root, linked, self.league, self.clock.isoformat())
        with patch.object(trial.market, "selected_route", return_value={"record_id": "new"}):
            with self.assertRaisesRegex(ValueError, "base_route_superseded"):
                clean.resolve_route(self.root, linked, self.league, self.clock.isoformat())
        with self.assertRaisesRegex(ValueError, "route_invalid"):
            clean.resolve_route(self.root, linked, "serie_a", self.clock.isoformat())
        changed = trial.score.reference(self.records.append("league_clean_shot_model_route", self.league,
                                      body | {"dependencies": {str(clean.__file__): "tampered"}}))
        with self.assertRaisesRegex(ValueError, "dependency_changed"):
            clean.resolve_route(self.root, changed, self.league, self.clock.isoformat())
        with self.assertRaisesRegex(ValueError, "superseded"):
            clean.resolve_route(self.root, linked, self.league, self.clock.isoformat())

if __name__ == "__main__":
    unittest.main()
