"""Asian pricing, daily evidence boundaries and joint probability contracts."""

import math
import unittest
from copy import deepcopy

from domain.actuarial_calibration import (
    SCHEMA, authorized, build_calibration, draw_offset, joint_scores,
    poisson_mass, quoted_totals, score_audit, settlement_probabilities,
    totals_value, validate_rows, actuarial_display,
)
from domain.selection_policy import build_tail_audit, build_selection_policy


class ActuarialCalibrationTest(unittest.TestCase):
    def market(self, line=2.75, over=1.9, under=1.9):
        return {"companies": [{"company": "Bet365", "final": {
            "line": line, "over": over, "under": under,
        }}]}

    def test_quarter_line_prices_half_loss_with_push_half_stake(self):
        mean = 3.2
        mass = poisson_mass(mean)
        for line, side in ((2.75, "under"), (2.25, "over")):
            value = totals_value({"total_lambda": mean, "line": line}, self.market(line))
            p = value[side]["settlement_probabilities"]
            boundary = 3 if line == 2.75 else 2
            self.assertAlmostEqual(p["half_loss"], mass[boundary])
            self.assertAlmostEqual(sum(p.values()), 1)
            ev = sum(prob * (
                .9 if label == "win" else .45 if label == "half_win"
                else 0 if label == "push" else -.5 if label == "half_loss" else -1
            ) for label, prob in p.items())
            self.assertAlmostEqual(value[side]["expected_net_return"], ev)

    def test_integer_push_and_complementary_settlements(self):
        for line in (2, 2.25, 2.5, 2.75, 3):
            over = settlement_probabilities(3, line, "over")
            under = settlement_probabilities(3, line, "under")
            self.assertAlmostEqual(over["win"], under["loss"])
            self.assertAlmostEqual(over["half_win"], under["half_loss"])
            self.assertAlmostEqual(over["push"], under["push"])
        self.assertAlmostEqual(settlement_probabilities(3, 3, "over")["push"], poisson_mass(3)[3])

    def test_consensus_and_wrong_lines_never_become_executable_quotes(self):
        self.assertFalse(quoted_totals({"final": {"over": 1.9, "under": 1.9, "line": 2.5}}, 2.5)["available"])
        self.assertFalse(quoted_totals(self.market(), 2.5)["available"])
        market = self.market(2.5)
        market["companies"].insert(0, {"company": "Other", "final": {"over": 2.3, "under": 1.5, "line": 2.5}})
        self.assertEqual(quoted_totals(market, 2.5)["company"], "Bet365")
        self.assertAlmostEqual(quoted_totals(self.market(2.5, .9, .8), 2.5)["over"], 1.9)

    def test_invalid_distributions_and_nonfinite_quotes_are_blocked(self):
        for mean in (float("nan"), -1, 0, 99):
            self.assertFalse(totals_value({"total_lambda": mean, "line": 2.5}, self.market(2.5))["available"])
        self.assertFalse(quoted_totals(self.market(2.5, float("inf")), 2.5)["available"])
        self.assertFalse(totals_value({"total_lambda": 3, "line": 2.3}, self.market(2.3))["available"])

    def test_joint_distribution_has_matching_ou_mean_and_1x2_marginals(self):
        target = {"home_win": .45, "draw": .27, "away_win": .28}
        joint, audit = joint_scores(1.4, 1.2, 3.4, target, rho=-.05)
        self.assertTrue(audit["converged"])
        self.assertAlmostEqual(sum(joint.values()), 1)
        self.assertAlmostEqual(audit["projected_mean"], 3.4)
        observed = dict.fromkeys(target, 0)
        for score, p in joint.items():
            h, a = map(int, score.split("-"))
            observed["home_win" if h > a else "away_win" if h < a else "draw"] += p
        for key in target:
            self.assertAlmostEqual(observed[key], target[key], places=6)

    def test_infeasible_joint_candidate_is_not_silently_accepted(self):
        _, audit = joint_scores(.2, .2, .4, {"home_win": .45, "draw": .1, "away_win": .45})
        self.assertFalse(audit["converged"])

    def test_rerank_weights_do_not_become_absolute_probabilities(self):
        joint, diag = joint_scores(1.4, 1.2, 3.4, {"home_win": .45, "draw": .27, "away_win": .28})
        audit = score_audit({"1-1": .1, "1-0": .12, "0-0": .08, "2-1": .7},
                            [("1-1", .8), ("1-0", .1), ("0-0", .1)], joint, diag)
        self.assertAlmostEqual(audit["top3_mass"], .3)
        self.assertAlmostEqual(audit["remaining_mass"], .7)
        self.assertTrue(any(sum(map(int, s.split("-"))) >= 5 for s, p in audit["risk_candidates"]))
        self.assertEqual(audit["candidate_status"], "shadow_only")
        text = actuarial_display({"score_probability_audit": audit, "over_under": {"ou_neutral": True}})
        self.assertIn("70.0%", text)
        self.assertIn("观望", text)

    def test_draw_calibration_preserves_committed_direction(self):
        for offset in (-.25, .25):
            for p in ({"home_win": .38, "draw": .37, "away_win": .25},
                      {"home_win": .35, "draw": .4, "away_win": .25}):
                after = draw_offset(p, offset)
                self.assertEqual(max(after, key=after.get), max(p, key=p.get))
                self.assertAlmostEqual(sum(after.values()), 1)

    def test_market_draw_protection_preserves_1x2_and_budget_contract(self):
        result = {"final_probabilities": {"home_win": .61, "draw": .15, "away_win": .24},
                  "market_snapshot": {"欧赔": {"final": {"home": 2.5, "draw": 3, "away": 3.5}}}}
        before = deepcopy(result)
        audit = build_tail_audit(result, ["主胜"])
        self.assertTrue(audit["market_draw_protection"])
        self.assertTrue(audit["draw_omitted"])
        self.assertFalse(audit["mandatory_covers_passed"])
        self.assertFalse(audit["budget_relaxation_allowed"])
        policy = build_selection_policy(result)
        self.assertIn("平局", policy["selections"])
        self.assertEqual(result, before)

    def test_same_day_and_future_frozen_records_are_excluded(self):
        def entry(day, schema=1, gate=True):
            return {"league": "premier_league", "match_date": day, "home_team": "A", "away_team": "B",
                    "actual_score": "1-1", "actual_winner": "draw",
                    "prematch_prediction": {"evidence_schema": schema,
                        "generated_at": day+"T08:00:00", "recorded_at": day+"T09:00:00",
                        "kickoff_at": day+"T20:00:00", "market_quality_gate": {"passed": gate},
                        "final_probabilities": {"home_win": .4, "draw": .3, "away_win": .3},
                        "actuarial_inputs": {"schema": SCHEMA, "draw_probabilities": {"home_win": .4, "draw": .3, "away_win": .3}},
                        "over_under": {"total_lambda": 3, "line": 2.5,
                            "actuarial_calibration": {"schema": SCHEMA, "base_total_lambda": 2.9}}}}
        archive = {"a": entry("2026-10-25"), "b": entry("2026-10-26"),
                   "c": entry("2026-10-27"), "d": entry("2026-10-24", gate=False)}
        model = build_calibration(archive, league="premier_league", match_date="2026-10-26")
        self.assertEqual(model["draw"]["sample_count"], 1)
        self.assertEqual(model["scores"]["sample_count"], 0)
        self.assertFalse(model["totals"]["passed"])
        self.assertFalse(authorized(model, "draw", league="premier_league", cutoff="2026-10-26"))

    def test_daily_training_does_not_split_single_day(self):
        rows = [{"date": "2026-09-01", "league": "premier_league", "winner": "draw",
                 "p": {"home_win": .4, "draw": .3, "away_win": .3}} for _ in range(90)]
        gate = validate_rows(rows, "premier_league", "draw")
        self.assertEqual(gate["validation_count"], 0)
        self.assertFalse(gate["passed"])
        model = {"schema": SCHEMA, "league": "premier_league",
                 "history_cutoff_exclusive": "2026-10-26", "draw": gate}
        self.assertFalse(authorized(model, "draw", league="la_liga", cutoff="2026-10-26"))
        self.assertFalse(authorized(model, "draw", league="premier_league", cutoff="2026-10-27"))

    def test_frozen_probability_audit_survives_compaction(self):
        from result_manager import ResultManager
        data = {
            "score_probability_audit": {"top3_absolute": [["1-0", .12]], "remaining_mass": .88},
            "actuarial_calibration": {"schema": SCHEMA},
            "actuarial_inputs": {"schema": SCHEMA, "scores": {"1-0": .12}, "joint": {"1-0": .1}},
        }
        version = ResultManager._prediction_version_snapshot(data)
        compact = ResultManager._compact_archive_full_prediction(data)
        for key, value in data.items():
            self.assertEqual(version[key], value)
            self.assertEqual(compact[key], value)

    def test_partial_score_blend_still_preserves_both_marginals(self):
        target = {"home_win": .45, "draw": .27, "away_win": .28}
        joint, _ = joint_scores(1.2, 1.1, 3.4, target)
        seed = {s: .5*p for s, p in joint.items()}
        seed["1-0"] += .5
        distribution, audit = joint_scores(1.2, 1.1, 3.4, target, seed=seed)
        self.assertTrue(audit["converged"])
        self.assertAlmostEqual(audit["projected_mean"], 3.4)
        self.assertAlmostEqual(sum(distribution.values()), 1)

    def test_daily_evidence_gate_can_pass_with_consistent_out_of_date_gain(self):
        from datetime import date, timedelta
        rows = [{"date": (date(2026, 8, 1)+timedelta(days=i)).isoformat(),
                 "league": "premier_league", "winner": "draw",
                 "p": {"home_win": .4, "draw": .35, "away_win": .25}} for i in range(65)]
        gate = validate_rows(rows, "premier_league", "draw")
        self.assertTrue(gate["passed"])
        self.assertEqual(gate["validation_count"], 35)
        self.assertLess(gate["nll_cluster_upper95"], 0)
        self.assertLess(gate["brier_delta"], 0)


if __name__ == "__main__":
    unittest.main()
