"""赛季初节奏改动必须保留的日期与成熟窗口约束。"""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from domain.draw_research import historical_features, prior_team
from domain.draw_research import logit
from domain.draw_history import adaptive_pace, team_pace, ADAPTIVE_PACE_VERSION
from domain.draw_joint_model import (history_ready, version_for_league, RANK_PROFILES,
                                    early_training_candidate)
from domain.draw_market_model import DrawMarketModel
from domain.prospective_validation import fingerprint


class TestDrawEarlySeason(unittest.TestCase):
    def history(self, n):
        return {team: [{"date": f"2026-08-{i:02d}", "gf": float(i), "ga": 1.,
                        "xf": float(i), "xa": 1.}
                       for i in range(1, n + 1)] for team in ("主", "客")}

    def test_same_day_future_and_input_order_do_not_change_features(self):
        history = self.history(8)
        expected = historical_features(history, history, "主", "客", "2026-08-09")
        changed = deepcopy(history)
        for rows in changed.values():
            rows.extend([{"date": day, "gf": 99., "ga": 99., "xf": 99., "xa": 99.}
                         for day in ("2026-08-09", "2026-08-10")])
            rows.reverse()
        self.assertEqual(expected, historical_features(
            changed, changed, "主", "客", "2026-08-09"))

    def test_mature_window_keeps_exact_five_vs_three_difference(self):
        history = self.history(8)
        values, audit, _ = historical_features(history, history, "主", "客", "2026-08-09")
        self.assertAlmostEqual(values["goal_pace_change"], 4.)
        self.assertAlmostEqual(values["xg_pace_change"], 4.)
        self.assertEqual(audit["goal"]["home"]["n"], 5)
        self.assertEqual(audit["goal"]["home"]["older_n"], 3)

    def test_two_matches_cannot_supply_real_pace_features(self):
        history = self.history(2)
        values, _, _ = historical_features(history, history, "主", "客", "2026-08-09")
        self.assertIsNone(values["goal_pace_change"])
        self.assertIsNone(values["xg_pace_change"])

    def test_query_day_cannot_make_a_team_history_mature(self):
        history = self.history(7)
        history["主"].append({"date": "2026-08-09", "gf": 99., "ga": 99.})
        recent = prior_team(history, "主", "2026-08-09")
        self.assertEqual(recent["older_n"], 2)
        self.assertEqual(recent["last_date"], "2026-08-07")

    def test_four_and_six_matches_have_disjoint_shrunk_short_pace(self):
        for n, window, expected in ((4, 2, .8), (6, 3, 1.8), (7, 3, 1.8)):
            with self.subTest(n=n):
                history = self.history(n)
                values, audit = adaptive_pace(history, history, "主", "客", "2026-08-09")
                self.assertAlmostEqual(values["goal_pace_adaptive"], expected)
                self.assertAlmostEqual(values["xg_pace_adaptive"], expected)
                side = audit["sources"]["goal"]["home"]
                self.assertEqual(side["recent_n"], window)
                self.assertEqual(side["older_n"], window)
                self.assertFalse(set(side["recent_dates"]) & set(side["older_dates"]))
                self.assertEqual(side["mode"], "early_disjoint_short")

    def test_mature_adaptive_pace_matches_legacy_without_shrinkage(self):
        history = self.history(8)
        old, _, _ = historical_features(history, history, "主", "客", "2026-08-09")
        new, audit = adaptive_pace(history, history, "主", "客", "2026-08-09")
        self.assertAlmostEqual(new["goal_pace_adaptive"], old["goal_pace_change"])
        self.assertAlmostEqual(new["xg_pace_adaptive"], old["xg_pace_change"])
        self.assertEqual(audit["sources"]["goal"]["confidence"], 1.)

    def test_three_matches_or_missing_xg_remain_unavailable(self):
        history = self.history(3)
        values, audit = adaptive_pace(history, history, "主", "客", "2026-08-09")
        self.assertIsNone(values["goal_pace_adaptive"])
        self.assertFalse(audit["available"])
        history = self.history(6)
        values, audit = adaptive_pace(history, {}, "主", "客", "2026-08-09")
        self.assertIsNotNone(values["goal_pace_adaptive"])
        self.assertIsNone(values["xg_pace_adaptive"])
        self.assertFalse(audit["available"])

    def test_adaptive_pace_excludes_same_day_future_and_other_teams(self):
        history = self.history(6)
        expected = adaptive_pace(history, history, "主", "客", "2026-08-09")
        changed = deepcopy(history)
        for rows in changed.values():
            rows.extend([{"date": day, "gf": 99., "ga": 99., "xf": 99., "xa": 99.}
                         for day in ("2026-08-09", "2026-08-10")])
            rows.reverse()
        changed["其他"] = self.history(8)["主"]
        self.assertEqual(expected, adaptive_pace(changed, changed, "主", "客", "2026-08-09"))
        with self.assertRaises(ValueError):
            team_pace(history, "主", "invalid", fields=("gf", "ga"))

    def test_mixed_maturity_uses_the_less_confident_side(self):
        history = self.history(8)
        history["客"] = history["客"][:4]
        values, audit = adaptive_pace(history, history, "主", "客", "2026-08-09")
        self.assertAlmostEqual(values["goal_pace_adaptive"], 1.2)
        self.assertEqual(audit["sources"]["goal"]["confidence"], .4)

    def test_old_history_audit_cannot_qualify_new_pace_model(self):
        old = {"availability": {"goal": True, "xg": True}}
        for league in ("bundesliga", "ligue_1"):
            self.assertFalse(history_ready(league, old))
            self.assertNotEqual(version_for_league(league), version_for_league("la_liga"))
            self.assertIn("goal_pace_adaptive", RANK_PROFILES[league])
        self.assertTrue(history_ready("la_liga", old))
        new = {**old, "adaptive_pace": {"version": ADAPTIVE_PACE_VERSION, "available": True}}
        self.assertTrue(history_ready("bundesliga", new))
        new["adaptive_pace"]["version"] = "different"
        self.assertFalse(history_ready("bundesliga", new))


class TestEarlyLeagueTraining(unittest.TestCase):
    def rows(self, n=8, draws=2, league="bundesliga"):
        return [{"id": str(i), "league": league, "date": f"2026-08-{i+1:02d}",
                 "market": [.45, .25, .30], "y": 1 if i < draws else 0}
                for i in range(n)]

    def evaluate(self, rows, league="bundesliga", values=None):
        return early_training_candidate(
            rows, league=league, cutoff="2026-10-28",
            values=values or {"market_draw_logit": logit(.25)},
            baseline=[.5, .2, .3])

    def test_early_training_requires_eight_rows_and_two_of_each_class(self):
        for n, draws in ((7, 2), (8, 1), (8, 7), (0, 0)):
            p, diag = self.evaluate(self.rows(n, draws))
            self.assertIsNone(p)
            self.assertFalse(diag["available"])
        for league in ("bundesliga", "ligue_1"):
            p, diag = self.evaluate(self.rows(8, 2, league), league)
            self.assertIsNotNone(p)
            self.assertEqual(diag["training_n"], 8)

    def test_neutral_prior_preserves_market_mass_and_conditional_direction(self):
        p, diag = self.evaluate(self.rows())
        self.assertAlmostEqual(p[1], .25)
        self.assertAlmostEqual(p[0]/p[2], .5/.3)
        self.assertAlmostEqual(sum(p), 1.)
        self.assertAlmostEqual(diag["artifact"]["beta"][0], 0.)
        self.assertAlmostEqual(diag["sample_confidence"], 8/38)
        self.assertFalse(diag["adjustment_eligible"])
        self.assertFalse(diag["allow_flip"])
        self.assertFalse(diag["joint_qualification"]["deployment_authorized"])

    def test_learned_intercept_moves_both_ways_with_strong_shrinkage(self):
        for draws, expected_sign in ((2, -1), (6, 1)):
            p, diag = self.evaluate(self.rows(8, draws), values={"market_draw_logit": logit(.5)})
            beta = diag["artifact"]["beta"][0]
            # Training offset remains .25; query offset is an independent real quote.
            if draws == 2:
                self.assertAlmostEqual(beta, 0.)
                self.assertAlmostEqual(p[1], .5)
            else:
                self.assertGreater(beta * expected_sign, 0.)
                self.assertLess(p[1], .75)
        rows = self.rows(8, 2)
        for row in rows:
            row["market"] = [.3, .5, .2]
        p, diag = self.evaluate(rows, values={"market_draw_logit": logit(.5)})
        self.assertLess(diag["artifact"]["beta"][0], 0.)
        self.assertGreater(p[1], .25)

    def test_same_day_future_other_league_and_input_order_are_isolated(self):
        rows = self.rows()
        expected = self.evaluate(rows)
        changed = deepcopy(rows)
        changed.extend([{**r, "date": day, "y": 1, "market": [.01, .98, .01]}
                        for r in rows for day in ("2026-10-28", "2026-10-29")])
        changed.extend(self.rows(8, 6, "ligue_1"))
        changed.reverse()
        self.assertEqual(expected, self.evaluate(changed))
        self.assertLess(expected[1]["training_max_date"], "2026-10-28")

    def test_mature_fit_and_other_leagues_never_use_early_intercept(self):
        rows = self.rows(30, 5)
        # Dates may repeat within a round; exclusion is by whole calendar day.
        for row in rows:
            row["date"] = "2026-08-01"
        self.assertEqual(self.evaluate(rows)[1]["reason"], "mature_league_training")
        for league in ("premier_league", "la_liga", "serie_a"):
            p, diag = self.evaluate(self.rows(8, 2, league), league)
            self.assertIsNone(p)
            self.assertEqual(diag["reason"], "early_training_league_not_enabled")

    def test_invalid_query_market_offset_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "invalid_market_logit_offset"):
            self.evaluate(self.rows(), values={"market_draw_logit": float("nan")})

    def test_formal_early_stage_keeps_missing_history_and_cannot_adjust(self):
        from test_draw_joint_model import TestDrawJointModel
        helper = TestDrawJointModel()
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            snapshot, data = helper.install(base)
            data["rows"] = [r for r in data["rows"] if r["league"] == "bundesliga"][:8]
            for i, row in enumerate(data["rows"]):
                row["y"] = 1 if i < 2 else 0
            data["rows_sha256"] = fingerprint(data["rows"])
            policy_path = base/"config/draw_market_model.json"
            policy = json.loads(policy_path.read_text())
            policy["training_sha256"] = data["rows_sha256"]
            policy_path.write_text(json.dumps(policy))
            (base/"config/draw_market_training_2026-27.json").write_text(json.dumps(data))
            audit = {"availability": {"goal": False, "xg": False},
                     "adaptive_pace": {"version": ADAPTIVE_PACE_VERSION, "available": False}}
            with patch("domain.draw_history.DrawHistoryProvider.features",
                       return_value=({"goal_total": None, "xg_total": None}, audit)), patch(
                "domain.draw_joint_model.prior_validation",
                return_value=({"passed": True, "deployment_authorized": True}, [])) as gate, patch(
                "domain.prediction_evidence.certified_evaluation_entries", return_value=([], {})):
                p, diag = DrawMarketModel(base).candidate(
                    league="bundesliga", home="主", away="客", cutoff="2026-10-28",
                    snapshot=snapshot, baseline=[.5, .2, .3])
            self.assertIsNone(p)
            self.assertTrue(diag["available"])
            self.assertEqual(diag["training_stage"], "early_market_intercept")
            self.assertEqual(diag["history_audit"], audit)
            self.assertIsNone(diag["features"]["xg_total"])
            self.assertFalse(diag["applied"])
            self.assertFalse(diag["joint_applied"])
            self.assertFalse(diag["adjustment_eligible"])
            gate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
