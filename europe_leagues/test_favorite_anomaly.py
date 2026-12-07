"""Synthetic engineering fixtures; empirical claims come only from real frozen replay."""
from copy import deepcopy
import math
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from domain import favorite_anomaly as anomaly
from domain.market_settlement import settle_market
from scripts.research import research_joint_score_totals as joint


def grid():
    q = np.zeros_like(joint.T, dtype=float)
    for h, a, mass in ((0, 1, .1), (1, 1, .1), (1, 0, .3), (2, 0, .25), (3, 0, .25)):
        q[h*(joint.GRID+1)+a] = mass
    return q


def snapshot():
    return {"captured_at": "2099-11-20T20:00:00+08:00", "亚值": {"companies": [
        {"company": "Bet365", "final": {"line": -1.25, "home_water": 1.8,
         "away_water": 2.0, "format": "decimal"}}]}}


def team_form():
    return {"recent": [{"id": str(i), "kickoff": f"2099-11-{1+i:02d}T20:00:00+08:00",
                       "xf": x, "gf": 1, "ga": 0}
                      for i, x in enumerate((2.5, 2.2, 2.0, 1.0, .8))],
            "previous_ids": ["p"+str(i) for i in range(5)], "xgd": .5, "xgd_change": -.8}


class FavoriteAnomalyTest(unittest.TestCase):
    def lightweight_result(self, *, side="home", mixture=0., tail=None, line=1.5):
        from domain.lightweight_score_projection import project_lightweight_scores
        p = dict(zip(anomaly.KEYS, (.65, .20, .15) if side == "home" else (.15, .20, .65)))
        s = snapshot()
        s.update({"欧赔": {"final": {"home": 1.5, "draw": 4., "away": 5.}},
                  "大小球": {"final": {"line": 2.5, "over": 1.9, "under": 1.9}}})
        signed = -line if side == "home" else line
        s["亚值"]["final"] = {"handicap_value": signed, "home_water": 1.9, "away_water": 1.9}
        s["亚值"]["companies"][0]["final"].update(line=signed, home_water=1.9, away_water=1.9)
        return {"final_probabilities": p, "market_snapshot": s,
                "score_projection_status": "complete", "league_code": "championship",
                "match_date": "2099-11-21", "as_of_time": s["captured_at"],
                "score_projection": project_lightweight_scores(
                    p, 2.5, .5, league_code="championship", pace_mixture=mixture, side_tail=tail)}

    def independent_mixture_cells(self, projection):
        rates = projection["goal_intensities"]
        tail = projection.get("side_tail")
        strength = tail["strength"] if tail else projection["pace_mixture"]
        scales = [(1-strength, 1., 1.)]
        for scale in (.6, 1.4):
            scales.append((strength/2,
                           scale if not tail or tail["side"] == "home" else 1.,
                           scale if not tail or tail["side"] == "away" else 1.))
        groups = [[], [], []]
        for h in range(35):
            for a in range(35):
                value = sum(w * math.exp(-rates["home"]*hp-rates["away"]*ap)
                            * (rates["home"]*hp)**h/math.factorial(h)
                            * (rates["away"]*ap)**a/math.factorial(a) for w, hp, ap in scales)
                groups[0 if h > a else 1 if h == a else 2].append((h, a, value))
        return [(h, a, v*p/math.fsum(cell[2] for cell in group))
                for p, group in zip(projection["target_marginals"], groups) for h, a, v in group]

    def test_lightweight_frozen_schemas_match_independent_handicap_and_wdl(self):
        for side in ("home", "away"):
            for mixture, tail in ((0., None), (.01, None), (.15, None),
                                  (0., {"side": side, "strength": .15})):
                for line in (1., 1.25, 1.5):
                    with self.subTest(side=side, mixture=mixture, tail=tail, line=line):
                        result = self.lightweight_result(side=side, mixture=mixture, tail=tail, line=line)
                        original = deepcopy(result)
                        with TemporaryDirectory() as root:
                            observed = anomaly.lightweight_observation(root, result)
                        self.assertTrue(observed["available"])
                        quote = observed["primary_quote"]
                        states = dict.fromkeys(quote["states"], 0.)
                        win_lose = win = loss = 0.
                        cells = self.independent_mixture_cells(result["score_projection"])
                        for h, a, probability in cells:
                            settled = settle_market(h, a, market="AH", side=side,
                                                    line=quote["line"], decimal_odds=1.9)
                            states[settled["label"]] += probability
                            win += probability*max(settled["units"], 0)
                            loss += probability*max(-settled["units"], 0)
                            if (h > a if side == "home" else h < a) and settled["units"] < 0:
                                win_lose += probability
                        self.assertAlmostEqual(sum(states.values()), 1., places=10)
                        for key, value in states.items():
                            self.assertAlmostEqual(quote["states"][key], value, places=10)
                        self.assertAlmostEqual(quote["win_probability"], .65, places=10)
                        self.assertAlmostEqual(quote["win_but_lose_handicap_probability"], win_lose, places=10)
                        self.assertAlmostEqual(quote["price_gap"], .5-win/(win+loss), places=10)
                        self.assertEqual(result, original)

    def test_mixture_handicap_is_not_replaced_by_single_poisson(self):
        result = self.lightweight_result(mixture=.15, line=2.5)
        with TemporaryDirectory() as root:
            observed = anomaly.lightweight_observation(root, result)
        single = deepcopy(result["score_projection"])
        single["pace_mixture"] = 0.
        cells = self.independent_mixture_cells(single)
        single_win = sum(p for h, a, p in cells if h-a > 2.5)
        self.assertGreater(abs(observed["primary_quote"]["states"]["win"]-single_win), 1e-4)

    def test_lightweight_rejects_tampered_frozen_distribution_and_missing_markets(self):
        for field in ("pace", "rates", "target", "marginals", "top3", "tail", "total", "nan"):
            with self.subTest(field=field):
                result = self.lightweight_result(mixture=.15)
                projection = result["score_projection"]
                if field == "pace":
                    projection["pace_mixture"] = .01
                elif field == "rates":
                    projection["goal_intensities"]["home"] += .1
                elif field == "target":
                    projection["target_marginals"][0] += .01
                elif field == "marginals":
                    projection["projected_marginals"][0] += .01
                elif field == "top3":
                    projection["global_top3"][0] = ["9-9", .1]
                elif field == "tail":
                    projection["side_tail"] = {"side": "home", "strength": .1}
                elif field == "total":
                    projection["total_goals"]["at_least_four"] += .01
                else:
                    projection["goal_intensities"]["home"] = float("nan")
                with TemporaryDirectory() as root, self.assertRaisesRegex(ValueError, "grid_binding"):
                    anomaly.lightweight_observation(root, result)
        for missing in ("欧赔", "亚值", "大小球"):
            result = self.lightweight_result(mixture=.01)
            result["market_snapshot"].pop(missing)
            self.assertEqual(anomaly.lightweight_observation(".", result)["reason"], "three_markets_required")
        result = self.lightweight_result(mixture=.01)
        result["prediction_blocked"] = True
        self.assertFalse(anomaly.lightweight_observation(".", result)["available"])
        for schema, status in (("unknown", "complete"), ("market_implied_shared_pace_v2", "incomplete")):
            result = self.lightweight_result(mixture=.01)
            result["score_projection"]["schema"] = schema
            result["score_projection_status"] = status
            self.assertEqual(anomaly.lightweight_observation(".", result)["reason"], "market_score_grid_unavailable")

    def test_distribution_matches_independent_score_settlement_for_both_sides(self):
        for side in ("home", "away"):
            for line in (-2.25, -1.75, -1.25, -1, 0, 1.25, 2.25):
                quote = {"line": line, "home": 1.9, "away": 1.95}
                observed = anomaly.distribution(grid(), quote, side)
                expected = dict.fromkeys(observed["states"], 0.)
                net = 0.
                for h, a, mass in ((0, 1, .1), (1, 1, .1), (1, 0, .3), (2, 0, .25), (3, 0, .25)):
                    value = settle_market(h, a, market="AH", side=side, line=line, decimal_odds=quote[side])
                    expected[value["label"]] += mass
                    net += mass*value["profit"]
                for name, probability in expected.items():
                    self.assertAlmostEqual(observed["states"][name], probability)
                self.assertAlmostEqual(observed["model_quote_net_return"], net)

    def test_quarter_line_counts_half_loss_in_win_but_lose_event(self):
        observed = anomaly.distribution(grid(), {"line": -1.25, "home": 1.8, "away": 2.}, "home")
        self.assertAlmostEqual(observed["win_probability"], .8)
        self.assertAlmostEqual(observed["win_but_lose_handicap_probability"], .3)
        self.assertAlmostEqual(observed["conditional_win_but_lose_handicap"], .375)
        self.assertAlmostEqual(observed["fair_decimal_price"], 1.7)

    def test_integer_line_push_is_not_counted_as_losing(self):
        observed = anomaly.distribution(grid(), {"line": -1, "home": 1.8, "away": 2.}, "home")
        self.assertAlmostEqual(observed["states"]["push"], .3)
        self.assertEqual(observed["win_but_lose_handicap_probability"], 0.)

    def test_distribution_rejects_missing_mass_and_nonfinite_values(self):
        for q in (grid()*.5, np.full_like(grid(), np.nan), -grid()):
            with self.assertRaisesRegex(ValueError, "probability_invalid"):
                anomaly.distribution(q, {"line": -1., "home": 1.8, "away": 2.}, "home")

    def test_quote_uses_actual_company_and_explicit_hong_kong_conversion(self):
        s = snapshot()
        s["亚值"]["companies"][0]["final"].update(home_water=.8, away_water=1., format="hk")
        s["亚值"]["companies"].append({"company": "consensus average", "final": {}})
        result = anomaly.quotes(s, as_of=s["captured_at"])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["home"], 1.8)
        self.assertFalse(result[0]["executable_qualified"])

    def test_future_quote_and_duplicate_company_conflict_are_rejected(self):
        s = snapshot()
        s["亚值"]["companies"][0]["final"]["captured_at"] = "2099-11-21T01:00:00+08:00"
        with self.assertRaisesRegex(ValueError, "quote_time_conflict"):
            anomaly.quotes(s, as_of=s["captured_at"])
        s = snapshot()
        other = deepcopy(s["亚值"]["companies"][0])
        other["final"]["home_water"] = 2.
        s["亚值"]["companies"].append(other)
        with self.assertRaisesRegex(ValueError, "duplicate_company_conflict"):
            anomaly.quotes(s, as_of=s["captured_at"])

    def test_form_measures_real_prior_window_change_without_causal_claim(self):
        f = anomaly.form(team_form(), {"kickoff": "2099-11-21T22:00:00+08:00"})
        self.assertAlmostEqual(f["previous_xgd"], 1.3)
        self.assertAlmostEqual(f["attack_change"], .9-6.7/3)
        self.assertTrue(f["deterioration"])
        self.assertFalse(f["national_causality_verified"])
        self.assertFalse(f["opponent_strength_controlled"])

    def test_form_requires_previous_window_and_excludes_same_beijing_day(self):
        target = {"kickoff": "2099-11-21T22:00:00+08:00"}
        s = team_form()
        s["previous_ids"] = []
        self.assertFalse(anomaly.form(s, target)["available"])
        s = team_form()
        s["recent"][-1]["kickoff"] = "2099-11-20T17:00:00+00:00"
        with self.assertRaisesRegex(ValueError, "form_cutoff_conflict"):
            anomaly.form(s, target)

    def test_peer_context_excludes_same_day_future_registration_league_and_duplicates(self):
        current = {"line": -1.25, "win_probability": .8, "conditional_win_but_lose_handicap": .4}
        target = {"league": "serie_a", "kickoff": "2099-11-21T22:00:00+08:00"}
        row = {"record_id": "one", "recorded_at": "2099-11-19T20:00:00+08:00", "payload": {
            "target": {"id": "m", "league": "serie_a", "kickoff": "2099-11-19T22:00:00+08:00"},
            "favorite_data_anomaly": {"available": True, "policy": deepcopy(anomaly.POLICY),
                                      "primary_quote": dict(current, conditional_win_but_lose_handicap=.2)}}}
        rows = [row, deepcopy(row)]
        for mutation in ("same_day", "future", "league", "policy"):
            r = deepcopy(row)
            r["payload"]["target"]["id"] = mutation
            if mutation == "same_day":
                r["payload"]["target"]["kickoff"] = target["kickoff"]
            elif mutation == "future":
                r["recorded_at"] = "2099-11-22T20:00:00+08:00"
            elif mutation == "league":
                r["payload"]["target"]["league"] = "la_liga"
            else:
                r["payload"]["favorite_data_anomaly"]["policy"] = {}
            rows.append(r)
        result = anomaly.references(rows, target, "2099-11-21T20:00:00+08:00", current)
        self.assertEqual(result["record_ids"], ["one"])
        self.assertFalse(result["available"])
        self.assertIsNone(result["current_minus_median"])

    def test_observe_surfaces_quantitative_signal_without_changing_probabilities(self):
        s = snapshot()
        s["亚值"]["companies"][0]["final"]["line"] = -2.25
        p = dict(zip(anomaly.KEYS, (.8, .1, .1)))
        d = {"inputs": {"snapshot": s, "as_of": s["captured_at"]},
             "calculated": {"target": {"kickoff": "2099-11-21T22:00:00+08:00", "date": "2099-11-21", "league": "serie_a"},
                            "state": {"home": team_form()}}}
        projection = {"candidate_trial_refs": {}, "market_snapshot": s, "final_probabilities": p}
        with patch.object(anomaly, "frozen_matrix", return_value=(grid(), d, {"available": True,
                          "reason": "test", "probabilities": p})) as frozen:
            result = anomaly.observe(".", projection)
            frozen.assert_called_once_with(".", {})
        self.assertTrue(result["win_cover_divergence"])
        self.assertTrue(result["joint_signal"])
        self.assertFalse(result["formal_probabilities_changed"])
        self.assertFalse(result["national_causality_verified"])
        self.assertEqual(projection["final_probabilities"], p)

    def test_observe_rejects_client_probability_tampering(self):
        p = dict(zip(anomaly.KEYS, (.8, .1, .1)))
        with patch.object(anomaly, "frozen_matrix", return_value=(grid(), {}, {"available": True,
                          "reason": "test", "probabilities": p})):
            with self.assertRaisesRegex(ValueError, "probability_binding"):
                anomaly.observe(".", {"candidate_trial_refs": {}, "final_probabilities": dict(p, home_win=.9)})

    def test_score_observation_uses_bound_quarter_settlement_and_event_probability(self):
        q = anomaly.distribution(grid(), {"line": -1.25, "home": 1.8, "away": 2.}, "home")
        observation = {"available": True, "primary_quote": q,
                       **dict.fromkeys(("pricing_tension", "form_price_conflict",
                                        "win_cover_divergence", "joint_signal"), False)}
        result = anomaly.score_observation(observation, 1, 0)
        self.assertEqual(result["actual_settlement"]["label"], "half_loss")
        self.assertEqual(result["actual_win_but_lose_handicap"], 1)
        self.assertAlmostEqual(result["win_but_lose_brier"], .49)
        self.assertIsNone(anomaly.score_observation({"available": False}, 1, 0))

    def test_frozen_matrix_legacy_missing_grid_stays_unavailable(self):
        with TemporaryDirectory() as root:
            q, _, value = anomaly.frozen_matrix(root, {})
        self.assertIsNone(q)
        self.assertEqual(value["reason"], "missing_frozen_joint_receipt")

    def test_frozen_matrix_invalid_reference_is_not_silently_skipped(self):
        with TemporaryDirectory() as root:
            with self.assertRaisesRegex(ValueError, "trial_receipt_invalid"):
                anomaly.frozen_matrix(root, {"paired_odds": {"record_id": "p"},
                                             "direction": {"record_id": "missing"}})


if __name__ == "__main__":
    unittest.main()
