"""OU operator experience: exact pairing, split stakes and immutable delivery."""
from copy import deepcopy
from datetime import timedelta
import unittest
from unittest.mock import patch
import numpy as np

from domain import totals_experience as experience
from domain import paired_odds_trial as overlay
from domain import league_trial_delivery as trial
import test_league_totals_water as fixtures


def snapshot(date="2026-11-10", captured="2026-11-10T10:00:00+08:00"):
    rows, ks, ous = [], [], []
    for i in range(3):
        name = f"company-{i}"
        rows.append({"company": f"okooo:{100+i}",
            "initial": {"home": 2.5, "draw": 3.4, "away": 3.0},
            "final": {"home": 2.4, "draw": 3.5, "away": 3.1, "display_company": name}})
        ks.append({"company": name, "initial": {"home": .95, "draw": .9, "away": .95},
                   "final": {"home": .95, "draw": .94, "away": .95}})
        ous.append({"company": name,
            "initial": {"line": 2.5, "over": 1.9, "under": 1.9, "format": "decimal"},
            "final": {"line": 2.75, "over": 2.02, "under": 1.8, "format": "decimal"}})
    return {"match_id": "test", "home_team": "A", "away_team": "B",
        "match_date": date, "captured_at": captured,
        "欧赔": {"final": rows[0]["final"], "companies": rows},
        "凯利": {"companies": ks},
        "亚值": {"initial": {"handicap_value": -.25, "home_water": .9, "away_water": .95},
                 "final": {"handicap_value": -.25, "home_water": .9, "away_water": .95}},
        "大小球": {"final": ous[0]["final"], "companies": ous}}


class TestTotalsExperience(unittest.TestCase):
    def setUp(self):
        self.market = snapshot()
        self.rules = experience.policy()
        self.p = [.4, .3, .3]
        self.model = {"model": {"league": "premier_league", "recipe": "baseline",
            "cutoff": "2026-11-03", "maximum_training_date": None}}
        self.calculated = {"probabilities": self.p[:],
                           "features": {"direction_features": [0., 2.7]+[0.]*17+[2.75]}}
        self.prior = overlay.continuation_matrix(
            self.p, {}, {"total_lambda": 2.7}, self.model, self.calculated)
        self.projected, self.ou = overlay.continuation_projection(
            self.prior, self.p, self.model, self.calculated, self.market, None, {})
        self.target = {"league": "premier_league", "date": "2026-11-10",
                       "kickoff": "2026-11-10T20:00:00+08:00"}
        self.as_of = "2026-11-10T11:00:00+08:00"

    def apply(self):
        return experience.adjust(self.projected, self.ou, self.p, self.market, self.target,
            self.as_of, self.model, experience_policy=self.rules, matrix_prior=self.prior)

    def test_quarter_line_coherence_probability_cap_and_no_overlap_accumulation(self):
        original = deepcopy((self.market, self.projected, self.ou))
        scores, ou, diag = self.apply()
        self.assertTrue(diag["applied"])
        self.assertEqual(len(diag["comparisons"]), 2)
        self.assertAlmostEqual(diag["delta_pp"]["over"], -.5)
        self.assertEqual(scores["target_marginals"], self.p)
        self.assertLess(scores["maximum_marginal_error"], 1e-10)
        self.assertAlmostEqual(scores["matrix_mean"], ou["total_lambda"])
        for side in ("over", "under"):
            d = ou["distributions"][side]
            self.assertAlmostEqual(sum(d[k] for k in ("win", "half_win", "push", "half_loss", "loss")), 1)
            self.assertAlmostEqual(d["nonpush_stake_share"], diag["after"][side])
            self.assertAlmostEqual(d["expected_net_return"], d["win_stake"]*(ou["quote"][side]-1)-d["loss_stake"])
        self.assertEqual(original, (self.market, self.projected, self.ou))

    def test_small_sample_is_used_without_statistical_gate(self):
        self.target["league"] = "serie_a"
        for r in self.market["凯利"]["companies"]:
            r["final"]["draw"] = .88
        scores, ou, diag = self.apply()
        self.assertTrue(diag["applied"])
        self.assertGreater(diag["delta_pp"]["over"], 0)
        self.assertFalse(diag["statistical_validation"])
        self.assertFalse(ou["production_qualified"])

    def test_identity_dates_effective_time_and_three_markets_do_not_adjust(self):
        for alteration in ("future_capture", "wrong_date", "after_kickoff", "before_effective", "missing_market", "other_league"):
            with self.subTest(alteration=alteration):
                self.setUp()
                if alteration == "future_capture":
                    self.market["captured_at"] = "2026-11-10T12:00:00+08:00"
                elif alteration == "wrong_date":
                    self.market["match_date"] = "2026-11-11"
                elif alteration == "after_kickoff":
                    self.as_of = self.target["kickoff"]
                elif alteration == "before_effective":
                    self.rules["effective_at"] = "2026-11-11T00:00:00+08:00"
                elif alteration == "other_league":
                    self.target["league"] = "cup"
                else:
                    self.market.pop("欧赔")
                scores, ou, diag = self.apply()
                self.assertFalse(diag["applied"])
                self.assertIs(scores, self.projected)
                self.assertIs(ou, self.ou)

    def test_same_day_seed_and_single_company_consensus_are_not_used(self):
        self.rules["seeds"]["premier_league"] = {
            k: [*v[:3], self.target["date"]] for k,v in self.rules["seeds"]["premier_league"].items()}
        self.assertFalse(self.apply()[2]["applied"])
        self.rules = experience.policy()
        self.market["大小球"]["companies"] = self.market["大小球"]["companies"][:1]
        self.assertFalse(self.apply()[2]["applied"])

    def test_exact_display_pairing_and_duplicate_labels_do_not_guess(self):
        f = experience.paired_features(self.market)
        self.assertEqual(f["pair_matches"], 3)
        self.assertAlmostEqual(f["relative_draw"], .04)
        self.market["凯利"]["companies"][0]["company"] = "unmatched"
        self.assertEqual(experience.paired_features(self.market)["pair_matches"], 2)
        self.market["凯利"]["companies"].append(deepcopy(self.market["凯利"]["companies"][1]))
        self.assertEqual(experience.paired_features(self.market)["pair_matches"], 1)

    def test_upstream_shape_is_preserved_before_totals_tilt(self):
        from scripts.research import research_joint_score_totals as joint
        from domain.league_clean_shot_runtime import project_matrix
        self.model["model"]["recipe"] = "market_total"
        self.calculated["probabilities"] = self.p[:]
        changed = [.405, .3, .295]
        prior = overlay.continuation_matrix(changed, self.projected, self.ou,
                                            self.model, self.calculated)
        rebuilt = joint.project(joint.base_matrix(self.model["model"],
                                self.calculated["features"]["direction_features"], changed), changed, 2.7)
        self.assertGreater(float(np.max(abs(prior-rebuilt))), 1e-5)
        value = project_matrix(prior, changed, self.ou["line"], self.ou["quote"], {})
        with patch.object(joint, "base_matrix", side_effect=AssertionError("unexpected rebuild")):
            scores, ou, diag = experience.adjust(
                value["score_projection"], value["totals_projection"], changed, self.market,
                self.target, self.as_of, self.model,
                experience_policy=self.rules, matrix_prior=prior)
        self.assertTrue(diag["applied"])
        self.assertEqual(diag["matrix_source"], "upstream_joint")
        self.assertEqual(scores["target_marginals"], changed)
        self.assertAlmostEqual(diag["delta_pp"]["over"], -.5)
        damaged = prior.copy()
        damaged[0] += .001
        with self.assertRaisesRegex(ValueError, "upstream_matrix_conflict"):
            experience.adjust(value["score_projection"], value["totals_projection"], changed,
                self.market, self.target, self.as_of, self.model,
                experience_policy=self.rules, matrix_prior=damaged)
        with self.assertRaisesRegex(ValueError, "upstream_matrix_required"):
            experience.adjust(value["score_projection"], value["totals_projection"], changed,
                self.market, self.target, self.as_of, self.model,
                experience_policy=self.rules, matrix_prior=None)


class TestTotalsExperienceDelivery(fixtures.TestTrialDelivery):
    def freeze_joint(self, schema):
        ref = self.source["candidate_trial_refs"]["authorization"]
        auth = trial.receipt(self.records, ref, "league_trial_delivery_route")
        row = self.records.append(auth["kind"], auth["entity"], auth["payload"] | {
            "joint_projection_policy": overlay.joint_policy(
                (self.clock-timedelta(seconds=10)).isoformat()) | {"schema": schema}})
        self.source["candidate_trial_refs"]["authorization"] = trial.score.reference(row)

    def prepare(self):
        self.snapshot.clear()
        self.snapshot.update(snapshot(self.clock.date().isoformat(),
            (self.clock-timedelta(seconds=5)).isoformat()))
        self.calculated["features"]["direction_features"][19] = 2.75
        direction = trial.receipt(self.records, self.source["candidate_trial_refs"]["direction"],
                                  "league_market_inference_receipt")
        new_direction = self.records.append(direction["kind"], direction["entity"],
            direction["payload"] | {"calculated": self.calculated,
                "inputs": direction["payload"]["inputs"] | {"snapshot": self.snapshot}})
        self.source["candidate_trial_refs"]["direction"] = trial.score.reference(new_direction)
        scores = self.records.append("league_score_inference_receipt", direction["entity"], {
            "direction_receipt": trial.score.reference(new_direction), "route": self.score_route,
            "as_of": self.clock.isoformat(),
            "score_projection": trial.score.calculate(self.root, self.model, self.calculated)})
        self.source["candidate_trial_refs"]["score"] = trial.score.reference(scores)
        auth = trial.receipt(self.records, self.source["candidate_trial_refs"]["authorization"],
                             "league_trial_delivery_route")
        auth = self.records.append(auth["kind"], auth["entity"], auth["payload"] | {"paired_odds_enabled": True})
        self.source["candidate_trial_refs"]["authorization"] = trial.score.reference(auth)
        rules = experience.policy()
        rules["effective_at"] = (self.clock-timedelta(seconds=10)).isoformat()
        source = {"league_code": self.league, "candidate_execution_status": "complete",
                  "candidate_receipt": trial.score.reference(new_direction),
                  "candidate_score_receipt": trial.score.reference(scores)}
        with patch.object(experience, "policy", return_value=rules):
            attached = overlay.attach(self.root, source)
        self.source["candidate_trial_refs"]["paired_odds"] = attached["candidate_paired_odds_receipt"]

    def test_frozen_policy_and_card_use_same_adjusted_probabilities(self):
        from feishu_prediction_layout import totals_experience_lines
        self.freeze_joint(overlay.JOINT_SCHEMA)
        self.prepare()
        result = trial.project(self.root, self.source, now=self.clock)
        diag = result["paired_odds_adjustment"]["totals_experience"]
        self.assertTrue(diag["applied"])
        self.assertEqual(result["final_probabilities"], {"home_win": .4, "draw": .3, "away_win": .3})
        self.assertAlmostEqual(result["over_under"]["distributions"]["over"]["nonpush_stake_share"], diag["after"]["over"])
        with patch.object(experience, "POLICY", {"schema": "changed-global-policy"}):
            self.assertEqual(result, trial.project(self.root, self.source, now=self.clock))
        self.assertIn("大小球联赛经验", "\n".join(totals_experience_lines(result)))

    def test_old_receipt_without_policy_keeps_original_scores_and_totals(self):
        self.prepare()
        ref = self.source["candidate_trial_refs"]["paired_odds"]
        old = trial.receipt(self.records, ref, "paired_odds_inference_receipt")
        body = deepcopy(old["payload"])
        body.pop("totals_experience_policy", None)
        row = self.records.append(old["kind"], old["entity"], body)
        self.source["candidate_trial_refs"]["paired_odds"] = trial.score.reference(row)
        result = trial.project(self.root, self.source, now=self.clock)
        self.assertNotIn("totals_experience", result["paired_odds_adjustment"])
        self.assertEqual(result["over_under"]["arm"], "selected_score_baseline")

    def test_v2_delivery_uses_upstream_matrix_and_frozen_schema(self):
        self.freeze_joint(overlay.JOINT_SCHEMA)
        self.prepare()
        result = trial.project(self.root, self.source, now=self.clock)
        diag = result["paired_odds_adjustment"]
        self.assertEqual(diag["joint_projection_policy"]["schema"], overlay.JOINT_SCHEMA)
        self.assertEqual(diag["totals_experience"]["matrix_source"], "upstream_joint")
        self.assertEqual(result["over_under"]["distribution_source"], "same_joint_score_matrix")
        self.assertEqual(result, trial.project(self.root, self.source, now=self.clock))

    def test_removed_v1_policy_is_explicitly_rejected(self):
        self.freeze_joint("current_joint_score_totals_v1")
        self.prepare()
        with self.assertRaisesRegex(ValueError, "joint_projection_policy_time_or_schema_conflict"):
            trial.project(self.root, self.source, now=self.clock)

    def test_v2_no_signal_still_delivers_joint_scores_and_totals(self):
        self.freeze_joint(overlay.JOINT_SCHEMA)
        self.prepare()
        ref = self.source["candidate_trial_refs"]["paired_odds"]
        row = trial.receipt(self.records, ref, "paired_odds_inference_receipt")
        body = deepcopy(row["payload"])
        body["totals_experience_policy"]["seeds"] = {}
        changed = self.records.append(row["kind"], row["entity"], body)
        self.source["candidate_trial_refs"]["paired_odds"] = trial.score.reference(changed)
        result = trial.project(self.root, self.source, now=self.clock)
        self.assertFalse(result["paired_odds_adjustment"]["totals_experience"]["applied"])
        self.assertEqual(result["candidate_score_projection"]["method"], overlay.JOINT_SCHEMA)
        self.assertEqual(result["over_under"]["arm"], overlay.JOINT_SCHEMA)


if __name__ == "__main__":
    unittest.main()
