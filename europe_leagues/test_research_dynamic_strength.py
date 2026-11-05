"""动态攻防的时间隔离、进球转化与独立残差约束。"""
from copy import deepcopy
import math
import unittest

from domain.research_dynamic_strength import dynamic_state, event_features, fit_event, apply_events


class ResearchDynamicStrengthTest(unittest.TestCase):
    def history(self):
        return [{"id": str(i), "league": "la_liga", "date": f"2026-09-{i:02d}",
                 "home_id": "A", "away_id": "B", "xg": [2., 1.], "goals": [2, 1]}
                for i in range(1, 21)]

    def row(self, day="2026-09-21"):
        return {"id": "query", "league": "la_liga", "date": day,
                "home_id": "A", "away_id": "B"}

    def residual_row(self, day="2026-09-21", label=0):
        row = self.row(day)
        row["label"] = label
        row["dynamic_state"] = dynamic_state(row, self.history())
        row["arms"] = {"dynamic_dc": {"prob": [.55, .25, .2], "lambdas": [2., 1.]}}
        return row

    def test_dynamic_state_excludes_target_day_future_and_unrelated_league(self):
        target, history = self.row(), self.history()
        baseline = dynamic_state(target, history)
        history.extend([{**history[-1], "id": "same_day", "date": target["date"],
                         "goals": [99, 0], "xg": [99., 0.]},
                        {**history[-1], "id": "future_other_league", "date": "2026-10-01",
                         "league": "ligue_1"}])
        target["goals"] = [99, 0]
        self.assertEqual(dynamic_state(target, history), baseline)
        self.assertEqual(baseline["max_day"], "2026-09-20")
        with self.assertRaisesRegex(ValueError, "cross_league"):
            dynamic_state(target, history+[{
                **history[0], "league": "ligue_1", "id": "past_other"}])

    def test_dynamic_state_constant_rates_have_exact_neutral_conversion(self):
        result = dynamic_state(self.row(), self.history())
        self.assertEqual(result["league_conversion"], 1.)
        for team in result["states"]:
            self.assertAlmostEqual(team["attack"], 1.)
            self.assertAlmostEqual(team["defense"], 1.)
            self.assertAlmostEqual(team["finishing"], 1.)
            self.assertAlmostEqual(team["conceding"], 1.)
        self.assertAlmostEqual(result["xg_offsets"][0], 2.)
        self.assertAlmostEqual(result["xg_offsets"][1], 1.)
        self.assertEqual(result["xg_offsets"], result["goal_offsets"])

    def test_dynamic_state_recent_conversion_changes_goal_not_xg_offset(self):
        history = self.history()
        baseline = dynamic_state(self.row(), history)
        for old in history[-5:]:
            old["goals"] = [4, 0]
        current = dynamic_state(self.row(), history)
        self.assertEqual(current["xg_offsets"], baseline["xg_offsets"])
        self.assertGreater(current["goal_offsets"][0], baseline["goal_offsets"][0])
        self.assertLess(current["goal_offsets"][1], baseline["goal_offsets"][1])
        self.assertGreater(current["states"][0]["finishing"], baseline["states"][0]["finishing"])

    def test_dynamic_state_recency_and_zero_xg_keep_finite_shrunk_rates(self):
        history = self.history()
        for old in history:
            old["xg"] = [0., 0.]
            old["goals"] = [0, 0]
        state = dynamic_state(self.row(), history)
        self.assertTrue(all(math.isfinite(v) and .15 <= v <= 5 for v in state["goal_offsets"]))
        self.assertLess(state["states"][0]["effective_matches"], len(history))
        with self.assertRaisesRegex(ValueError, "insufficient"):
            dynamic_state(self.row(), history[:2])

    def test_event_features_does_not_read_result_or_market_and_orients_weak_side(self):
        row = self.residual_row()
        before = {h: event_features(row, h) for h in ("draw", "weak")}
        row["label"] = 2
        row["market_binding"] = {"market_prob": [.01, .01, .98]}
        self.assertEqual(before, {h: event_features(row, h) for h in ("draw", "weak")})
        row["dynamic_state"]["states"][1]["attack_shift"] = .3
        self.assertAlmostEqual(event_features(row, "weak")[0], .3)

    def test_fit_event_whole_day_cutoff_and_weak_head_excludes_draws(self):
        rows = [self.residual_row(f"2026-10-{i:02d}", i % 3) for i in range(1, 31)]
        for i, row in enumerate(rows):
            row["id"] = str(i)
        draw = fit_event(rows, "draw", league="la_liga", cutoff="2026-11-01")
        weak = fit_event(rows, "weak", league="la_liga", cutoff="2026-11-01")
        self.assertEqual(len(draw["training_ids"]), 30)
        self.assertEqual(len(weak["training_ids"]), 20)
        self.assertEqual(weak["positives"], 10)
        changed = rows+[{
            **rows[0], "id": "same_day", "date": "2026-11-01", "label": 2}]
        self.assertEqual(draw, fit_event(changed, "draw", league="la_liga", cutoff="2026-11-01"))
        self.assertIsNone(fit_event(rows[:19], "draw", league="la_liga", cutoff="2026-11-01"))

    def artifact(self, head, intercept):
        return {"head": head, "league": "la_liga", "cutoff": "2026-09-21",
                "max_day": "2026-09-20", "means": [0.]*4, "scales": [1.]*4,
                "beta": [intercept, 0., 0., 0., 0.], "shrink": 1.}

    def test_apply_events_separate_mass_and_conditional_side(self):
        row = self.residual_row()
        original = row["arms"]["dynamic_dc"]["prob"]
        unadjusted = apply_events(row, {})
        for a, b in zip(original, unadjusted):
            self.assertAlmostEqual(a, b)
        draw = apply_events(row, {"draw": self.artifact("draw", .5)})
        self.assertGreater(draw[1], original[1])
        self.assertAlmostEqual(draw[0]/draw[2], original[0]/original[2])
        weak = apply_events(row, {"weak": self.artifact("weak", .5)})
        self.assertAlmostEqual(weak[1], original[1])
        self.assertGreater(weak[2], original[2])
        joint = apply_events(row, {h: self.artifact(h, .5) for h in ("draw", "weak")})
        self.assertAlmostEqual(sum(joint), 1.)
        self.assertAlmostEqual(joint[1], draw[1])
        self.assertTrue(all(v > 0 for v in joint))

    def test_apply_events_rejects_same_day_wrong_league_or_wrong_head_artifact(self):
        row = self.residual_row()
        for change in ({"max_day": row["date"]}, {"league": "ligue_1"}, {"head": "weak"}):
            with self.assertRaisesRegex(ValueError, "provenance"):
                apply_events(row, {"draw": {**self.artifact("draw", .1), **change}})

    def test_cli_dynamic_strength_profile_preserves_default(self):
        from app.cli import build_parser
        parser = build_parser()
        args = ["research-native-walkforward", "--source-dir", "native", "--market-inputs", "odds",
                "--output", "new", "--as-of-date", "2026-10-31"]
        self.assertEqual(parser.parse_args(args).profile, "baseline")
        dynamic = parser.parse_args(args+["--profile", "dynamic-strength",
                                         "--baseline-dir", "frozen", "--reference-dir", "gate"])
        self.assertEqual(dynamic.reference_dir, "gate")
