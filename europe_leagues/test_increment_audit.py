"""Layer proposals, draw restoration and bound candidate observations."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory

from domain.league_increment_audit import compose_trace, frozen_trace, candidate_audit
from domain.selection_decision import seal, sha, verified, PREVIOUS_BOUND_FIELDS
from test_decision_integration import result
from domain.selection_policy import build_selection_policy


def head(shift=0):
    return {"trained": True, "names": [], "mean": [], "scale": [],
            "beta": [shift], "shrink": 1.}


class IncrementAuditTest(unittest.TestCase):
    def trace(self, base, changed=None, admitted=True, layers=None, league="la_liga"):
        feature = {"league": league, "arms": {"market_power": base}, "direction_features": [0]*27}
        weak = {"admitted": admitted, "weak": False, "values": {}}
        models = {"original": {"p": base}, "league_draw": {"p": changed or base},
                  "weak": {"direction": head(0), "draw": head(0)}, **(layers or {})}
        before = deepcopy((feature, weak, models))
        with patch("domain.league_market_runtime.draw.predict", side_effect=lambda f, m, a: list(m["p"])):
            trace = compose_trace(feature, weak, {"mask": True, "values": {}}, models)
        self.assertEqual((feature, weak, models), before)
        self.assertLessEqual(trace["maximum_probability_error"], 1e-12)
        return trace

    def test_intermediate_proposal_is_recorded_before_draw_restore(self):
        trace = self.trace([.35, .40, .25], [.50, .20, .30])
        stage = {s["layer"]: s for s in trace["stages"]}
        self.assertEqual(stage["league_draw"]["top1_proposed"], 0)
        self.assertTrue(stage["original_draw_restore_142"]["restored"])
        self.assertEqual(trace["base142"], [.35, .40, .25])
        for p, q in zip(trace["probabilities"], [.35, .40, .25]):
            self.assertAlmostEqual(p, q, places=14)

    def test_each_head_uses_same_base_and_aggregate_can_restore(self):
        model = {"direction": head(.15), "draw": head(0)}
        trace = self.trace([.32, .36, .32], layers={"data": model, "rolling": model})
        stage = {s["layer"]: s for s in trace["stages"]}
        self.assertFalse(stage["data"]["restored"])
        self.assertFalse(stage["rolling"]["restored"])
        self.assertEqual(stage["data"]["model_reference_base"], stage["rolling"]["model_reference_base"])
        self.assertTrue(stage["original_draw_restore_final"]["restored"])
        self.assertEqual(trace["probabilities"], [.32, .36, .32])

    def test_internal_head_restore_is_visible(self):
        model = {"direction": head(.4), "draw": head(-.25)}
        trace = self.trace([.32, .36, .32], layers={"data": model})
        stage = next(s for s in trace["stages"] if s["layer"] == "data")
        self.assertTrue(stage["restored"])
        self.assertNotEqual(stage["proposed"], stage["layer_after_internal_guard"])

    def test_outside_gate_retains_base_and_disabled_layers_are_explicit(self):
        trace = self.trace([.6, .25, .15], [.35, .5, .15], admitted=False)
        stage = {s["layer"]: s for s in trace["stages"]}
        self.assertEqual(stage["league_draw"]["gate"], "outside_target_gate")
        self.assertEqual(stage["data"]["gate"], "disabled_for_league")
        for p, q in zip(trace["probabilities"], [.6, .25, .15]):
            self.assertAlmostEqual(p, q)

    def test_frozen_trace_rejects_kickoff_and_future_snapshot(self):
        payload = {"inputs": {"as_of": "2026-11-08T22:00:00+08:00",
                             "snapshot": {"captured_at": "2026-11-08T21:00:00+08:00"}},
                   "calculated": {"target": {"kickoff": "2026-11-08T22:00:00+08:00"}}}
        with self.assertRaisesRegex(ValueError, "prematch"):
            frozen_trace(".", payload)
        payload["inputs"]["as_of"] = "2026-11-08T21:04:00+08:00"
        payload["inputs"]["snapshot"]["captured_at"] = "2026-11-08T21:05:00+08:00"
        with self.assertRaisesRegex(ValueError, "prematch"):
            frozen_trace(".", payload)

    def test_legacy_audit_does_not_invent_layers(self):
        audit = candidate_audit(".", {"candidate_trial_refs": {}}, {"inputs": {}})
        self.assertFalse(audit["available"])
        self.assertNotIn("stages", audit)

    def test_delivery_audit_separates_score_totals_and_experience_evidence(self):
        projection = {
            "candidate_trial_refs": {"score": {"record_id": "scores"}, "paired_odds": {}},
            "final_probabilities": {"home_win": .405, "draw": .3, "away_win": .295},
            "candidate_score_projection": {"global_top3": [["1-1", .12]]},
            "over_under": {"line": 2.75, "total_lambda": 2.7},
            "market_snapshot": {},
            "paired_odds_adjustment": {"applied": True,
                "joint_projection_policy": {"schema": "current_joint_score_totals_v2"},
                "totals_experience": {"applied": True, "delta_pp": {"over": -.5}}}}
        direction = {"inputs": {k: {} for k in ("route", "source", "as_of", "identity")}}
        with TemporaryDirectory() as folder, \
                patch("domain.league_increment_audit.frozen_trace",
                      return_value={"available": True, "probabilities": [.4, .3, .3], "stages": []}), \
                patch("domain.league_trial_delivery.receipt",
                      return_value={"payload": {"score_projection": {"method": "baseline"}}}):
            audit = candidate_audit(folder, projection, direction)
        layers = {s["layer"]: s for s in audit["stages"]}
        self.assertFalse(layers["selected_totals"]["available"])
        self.assertEqual(layers["selected_score"]["score_projection"]["method"], "baseline")
        self.assertNotIn("totals_experience", layers["paired_odds"]["mode"])
        self.assertEqual(layers["totals_experience"]["before"], layers["totals_experience"]["after"])
        self.assertEqual(layers["totals_experience"]["mode"]["delta_pp"]["over"], -.5)
        self.assertEqual(layers["delivered_joint_distribution"]["totals_projection"], projection["over_under"])

    def test_frozen_trace_rebuilds_receipt_inputs_and_checks_final_probability(self):
        base = [.6, .25, .15]
        models = {"original": {"trained": False}, "league_draw": {"trained": False},
                  "weak": {"direction": {"trained": False}, "draw": {"trained": False}}}
        feature = {"league": "la_liga", "arms": {"market_power": base}}
        payload = {"inputs": {"as_of": "2026-11-08T21:04:00+08:00", "route": {}, "source": {},
                             "snapshot": {"captured_at": "2026-11-08T21:03:00+08:00"}},
                   "calculated": {"target": {"kickoff": "2026-11-08T22:00:00+08:00",
                                             "id": "target", "league": "la_liga", "date": "2026-11-08",
                                             "season": "2026", "home_id": "10", "away_id": "20"},
                                  "features": feature, "probabilities": base,
                                  "state": {"home": {"previous_ids": []}, "away": {"previous_ids": []}},
                                  "market_review_snapshot": {"capture_before_kickoff": True, "final": base}}}
        package = {"models": models, "team_route": {}, "historical_facts": {}}
        with TemporaryDirectory() as folder, \
                patch("domain.league_market_runtime.resolve_route", return_value=package), \
                patch("domain.direction_runtime.resolve_route", return_value=({"season": "2026"}, {}, {})), \
                patch("domain.fotmob_runtime.resolve_batch", return_value=({}, [], [])), \
                patch("domain.direction_runtime.history_rows", return_value=[]), \
                patch("domain.league_increment_audit.load_input_object", return_value="[]"), \
                patch("domain.league_market_runtime.helper_module"), \
                patch("domain.league_market_runtime.state.state_values",
                      side_effect=lambda row: {"state_draw_logit_residual": row["base"][1]}), \
                patch("domain.league_market_runtime.data.values"), \
                patch("domain.league_market_runtime.rolling.add_rolling"):
            trace = frozen_trace(folder, payload)
            self.assertTrue(trace["available"])
            self.assertLess(trace["maximum_receipt_error"], 1e-12)
            payload["calculated"]["probabilities"] = [.5, .3, .2]
            with self.assertRaisesRegex(ValueError, "frozen_probability_conflict"):
                frozen_trace(folder, payload)

    def test_observation_tamper_breaks_seal_and_legacy_version_stays_readable(self):
        source = result()
        source["selection_policy"] = build_selection_policy(source)
        source["increment_audit"] = {"available": False}
        source["prematch_context"] = {"observation_only": True}
        seal(source)
        for field in ("increment_audit", "prematch_context"):
            damaged = deepcopy(source)
            damaged[field]["tamper"] = 1
            with self.assertRaisesRegex(ValueError, "integrity"):
                verified(damaged)
        source.pop("increment_audit")
        source.pop("prematch_context")
        seal(source)
        body = {k: v for k, v in source["selection_decision"].items() if k != "sha256"}
        # v1 predates all three observation fields; later schema additions cannot
        # change the historical fixture's field set.
        historical_fields = tuple(k for k in PREVIOUS_BOUND_FIELDS if k not in (
            "increment_audit", "prematch_context", "new_information_shadow"))
        body.update(schema="selection_decision_v1",
                    input_sha256=sha({k: source.get(k) for k in historical_fields}))
        source["selection_decision"] = {**body, "sha256": sha(body)}
        self.assertEqual(verified(source)["schema"], "selection_decision_v1")
        source["increment_audit"] = {"available": True}
        with self.assertRaisesRegex(ValueError, "integrity"):
            verified(source)
