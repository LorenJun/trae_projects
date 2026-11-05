import unittest
from itertools import combinations, product
from math import exp, prod

from domain.football_pool import build_fourteen_portfolio, build_renjiu_portfolio


def _prediction(slot, *, double=False, avoid=False, risk=30, probabilities=None):
    primary = "主胜" if slot % 2 else "客胜"
    codes = ["3", "1"] if double and primary == "主胜" else ["0", "1"] if double else ["3"] if primary == "主胜" else ["0"]
    item = {
        "slot": slot,
        "league_name": ["英超", "西甲", "德甲", "法甲"][slot % 4],
        "home_team": f"H{slot}",
        "away_team": f"A{slot}",
        "result": {
            "prediction": primary,
            "selection_policy": {
                "available": True,
                "action": "double_required" if double else "single_allowed",
                "primary": primary,
                "selection_codes": codes,
                "risk_index": risk,
                "top_probability": 0.62 if not double else 0.48,
            },
            "betting_decision": {
                "market_grade": "A",
                "market_avoid": avoid,
            },
        },
    }
    if probabilities is not None:
        favorite, draw, underdog = probabilities
        item["result"]["final_probabilities"] = {
            "home_win": favorite if primary == "主胜" else underdog,
            "draw": draw,
            "away_win": favorite if primary == "客胜" else underdog,
        }
        item["result"]["selection_policy"]["top_probability"] = favorite
    return item


def _balanced_fourteen():
    predictions = [_prediction(slot) for slot in range(1, 15)]
    for item in predictions[2::3]:
        item["result"]["prediction"] = "平局"
        item["result"]["selection_policy"]["primary"] = "平局"
        item["result"]["selection_policy"]["selection_codes"] = ["1"]
    return predictions


class FootballPoolTest(unittest.TestCase):
    def test_alert_constraints_remain_mandatory_on_ticket(self):
        predictions = [_prediction(slot, probabilities=(.65, .25, .1)) for slot in range(1, 10)]
        predictions[0]["result"]["important_upset_alert"] = {
            "forbid_single": True, "required_cover_codes": ["1"],
        }
        ticket = build_renjiu_portfolio(predictions, budget=64)
        pick = next(row for row in ticket["picks"] if row["slot"] == 1)
        self.assertTrue({"3", "1"}.issubset(pick["selections"]))
        self.assertTrue(ticket["constraints"]["mandatory_covers_ok"])

    def test_avoid_from_policy_or_alert_is_excluded(self):
        for source in ("selection_policy", "important_upset_alert"):
            with self.subTest(source=source):
                predictions = [_prediction(slot) for slot in range(1, 10)]
                predictions[0]["result"].setdefault(source, {})["market_avoid"] = True
                self.assertFalse(build_renjiu_portfolio(predictions, budget=64)["available"])

    def test_probability_refresh_preserves_existing_avoid_action(self):
        predictions = [_prediction(slot, probabilities=(.65, .25, .1)) for slot in range(1, 10)]
        predictions[0]["result"]["selection_policy"]["action"] = "avoid"
        ticket = build_renjiu_portfolio(predictions, budget=64)
        self.assertFalse(ticket["available"])
        self.assertEqual(ticket["candidate_count"], 8)
        self.assertIsNone(ticket["minimum_legal_cost"])

    def test_fourteen_rejects_invalid_money_parameters(self):
        for budget, price in ((-1, 2), (float("nan"), 2), (64, 0), (64, -2), (64, float("inf"))):
            with self.subTest(budget=budget, price=price):
                with self.assertRaises(ValueError):
                    build_fourteen_portfolio(_balanced_fourteen(), budget=budget, unit_price=price)

    def test_renjiu_respects_64_budget_and_exposure_constraints(self):
        predictions = [
            _prediction(slot, double=slot <= 5, risk=50 if slot <= 5 else 25)
            for slot in range(1, 15)
        ]
        portfolio = build_renjiu_portfolio(predictions, budget=64)
        self.assertTrue(portfolio["available"])
        self.assertLessEqual(portfolio["ticket_lines"], 32)
        self.assertLessEqual(portfolio["cost"], 64)
        self.assertEqual(len(portfolio["picks"]), 9)
        self.assertTrue(all(portfolio["constraints"].values()))

    def test_fourteen_does_not_break_hard_gates_to_fit_budget(self):
        predictions = [
            _prediction(slot, double=slot <= 6, risk=50 if slot <= 6 else 25)
            for slot in range(1, 15)
        ]
        portfolio = build_fourteen_portfolio(predictions, budget=64)
        self.assertFalse(portfolio["available"])
        self.assertEqual(portfolio["ticket_lines"], 64)
        self.assertEqual(portfolio["cost"], 128)
        self.assertIn("不允许强行降为单选", portfolio["reason"])

    def test_renjiu_exact_64_uses_five_doubles_and_four_singles(self):
        predictions = [
            _prediction(slot, probabilities=(0.65, 0.25, 0.1))
            for slot in range(1, 10)
        ]

        portfolio = build_renjiu_portfolio(predictions, budget=64)

        self.assertTrue(portfolio["available"])
        self.assertEqual(portfolio["ticket_lines"], 32)
        self.assertEqual(portfolio["cost"], 64)
        self.assertEqual(portfolio["unused_budget"], 0)
        counts = [pick["selection_count"] for pick in portfolio["picks"]]
        self.assertEqual(counts.count(2), 5)
        self.assertEqual(counts.count(1), 4)
        self.assertEqual(counts.count(3), 0)
        self.assertTrue(all(portfolio["constraints"].values()))
        self.assertEqual(len({pick["slot"] for pick in portfolio["picks"]}), 9)
        for pick in portfolio["picks"]:
            primary = "3" if pick["slot"] % 2 else "0"
            self.assertIn(primary, pick["selections"])
            if pick["selection_count"] == 2:
                self.assertEqual(set(pick["selections"]), {primary, "1"})

    def test_renjiu_small_portfolio_matches_exhaustive_optimal_coverage(self):
        predictions = [
            _prediction(1, probabilities=(0.65, 0.25, 0.1), risk=25),
            _prediction(2, probabilities=(0.5, 0.35, 0.15), risk=15),
            _prediction(3, probabilities=(0.8, 0.12, 0.08), risk=55),
            _prediction(4, probabilities=(0.55, 0.4, 0.05), risk=20),
        ]
        code_keys = {"3": "home_win", "1": "draw", "0": "away_win"}
        selections = (
            ("3",), ("1",), ("0",), ("3", "1"),
            ("3", "0"), ("1", "0"), ("3", "1", "0"),
        )
        best_utility = 0.0
        for fixtures in combinations(predictions, 3):
            from domain.selection_policy import build_selection_policy
            required = [
                set(build_selection_policy(fixture["result"])["selection_codes"])
                for fixture in fixtures
            ]
            for ticket in product(selections, repeat=3):
                if prod(map(len, ticket)) > 4:
                    continue
                if not all(codes.issubset(cover) for codes, cover in zip(required, ticket)):
                    continue
                coverage = prod(
                    sum(fixture["result"]["final_probabilities"][code_keys[code]]
                        for code in cover)
                    for fixture, cover in zip(fixtures, ticket)
                )
                risk = sum(
                    fixture["result"]["selection_policy"]["risk_index"]
                    for fixture in fixtures
                )
                best_utility = max(best_utility, coverage * exp(-0.0035 * risk))

        portfolio = build_renjiu_portfolio(predictions, budget=8, target_matches=3)

        self.assertTrue(portfolio["available"])
        self.assertEqual(len(portfolio["picks"]), 3)
        self.assertLessEqual(portfolio["ticket_lines"], 4)
        self.assertTrue(all(portfolio["constraints"].values()))
        by_slot = {item["slot"]: item for item in predictions}
        actual_coverage = prod(
            sum(by_slot[pick["slot"]]["result"]["final_probabilities"][code_keys[code]]
                for code in pick["selections"])
            for pick in portfolio["picks"]
        )
        actual_risk = sum(
            by_slot[pick["slot"]]["result"]["selection_policy"]["risk_index"]
            for pick in portfolio["picks"]
        )
        self.assertAlmostEqual(
            actual_coverage * exp(-0.0035 * actual_risk), best_utility, places=12
        )

    def test_renjiu_allocates_useful_cover_to_low_confidence_fixture(self):
        predictions = [
            _prediction(slot, probabilities=(0.95, 0.03, 0.02), risk=20)
            for slot in range(1, 10)
        ]
        predictions[0] = _prediction(1, probabilities=(0.5, 0.4, 0.1), risk=20)

        portfolio = build_renjiu_portfolio(predictions, budget=4)

        self.assertTrue(portfolio["available"])
        self.assertEqual(portfolio["cost"], 4)
        doubles = [pick for pick in portfolio["picks"] if pick["selection_count"] == 2]
        self.assertEqual([pick["slot"] for pick in doubles], [1])
        self.assertEqual(set(doubles[0]["selections"]), {"3", "1"})
        self.assertTrue(all(
            pick["selection_count"] == 1 for pick in portfolio["picks"][1:]
        ))

    def test_renjiu_risk_penalty_prefers_safer_equal_probability_fixtures(self):
        predictions = [
            _prediction(slot, probabilities=(0.65, 0.25, 0.1), risk=10 if slot < 4 else 69)
            for slot in range(1, 5)
        ]

        portfolio = build_renjiu_portfolio(predictions, budget=2, target_matches=3)

        self.assertTrue(portfolio["available"])
        self.assertEqual([pick["slot"] for pick in portfolio["picks"]], [1, 2, 3])
        self.assertEqual(portfolio["cost"], 2)

    def test_renjiu_ignores_market_avoid_even_with_superior_probability(self):
        for source in ("betting_decision", "result"):
            with self.subTest(source=source):
                predictions = [
                    _prediction(slot, probabilities=(0.65, 0.25, 0.1))
                    for slot in range(1, 10)
                ]
                avoided = _prediction(10, probabilities=(0.99, 0.005, 0.005), risk=0)
                target = avoided["result"]
                if source == "betting_decision":
                    target = target["betting_decision"]
                target["market_avoid"] = True
                predictions.append(avoided)

                portfolio = build_renjiu_portfolio(predictions, budget=64)

                self.assertTrue(portfolio["available"])
                self.assertEqual(
                    {pick["slot"] for pick in portfolio["picks"]}, set(range(1, 10))
                )
                self.assertFalse(any(pick["market_avoid"] for pick in portfolio["picks"]))

    def test_renjiu_does_not_use_avoided_row_to_reach_nine_matches(self):
        predictions = [_prediction(slot, avoid=slot == 9) for slot in range(1, 10)]

        portfolio = build_renjiu_portfolio(predictions, budget=64)

        self.assertFalse(portfolio["available"])
        self.assertEqual(portfolio["candidate_count"], 8)
        self.assertEqual(portfolio["picks"], [])

    def test_renjiu_excludes_blocked_or_failed_supplied_market_gate(self):
        invalid_results = (
            {"prediction_blocked": True},
            {"market_quality_gate": {"passed": False}},
            {"market_quality_gate": {}},
        )
        for invalid in invalid_results:
            with self.subTest(invalid=invalid):
                predictions = [
                    _prediction(slot, probabilities=(0.65, 0.25, 0.1))
                    for slot in range(1, 10)
                ]
                blocked = _prediction(10, probabilities=(0.99, 0.005, 0.005), risk=0)
                blocked["result"].update(invalid)

                portfolio = build_renjiu_portfolio([*predictions, blocked], budget=64)

                self.assertTrue(portfolio["available"])
                self.assertEqual(
                    {pick["slot"] for pick in portfolio["picks"]}, set(range(1, 10))
                )
                predictions[-1]["result"].update(invalid)
                unavailable = build_renjiu_portfolio(predictions, budget=64)
                self.assertFalse(unavailable["available"])
                self.assertEqual(unavailable["candidate_count"], 8)

    def test_renjiu_accepts_passed_supplied_market_gate(self):
        predictions = [_prediction(slot) for slot in range(1, 10)]
        predictions[-1]["result"]["market_quality_gate"] = {"passed": True}

        portfolio = build_renjiu_portfolio(predictions, budget=64)

        self.assertTrue(portfolio["available"])
        self.assertEqual(len(portfolio["picks"]), 9)

    def test_renjiu_preserves_result_protection_signals_under_budget(self):
        signals = (
            ({"euro_upset_similarity": {
                "available": True, "recommended_action": "hedge",
                "dominant_outcome": "away",
            }}, {"3", "0"}),
            ({"upset_potential": {"laliga_home_pump_away_over_trap": {
                "detected": True,
            }}}, {"3", "1", "0"}),
            ({"dealer_operation_pattern": {"verdict": "deceptive"}}, {"3", "1"}),
            ({"realtime": {"context_applied": {"market_operation_pattern": {
                "verdict": "deceptive",
            }}}}, {"3", "1"}),
        )
        for signal, required in signals:
            with self.subTest(signal=signal):
                predictions = [
                    _prediction(slot, probabilities=(0.65, 0.25, 0.1))
                    for slot in range(1, 10)
                ]
                predictions[0]["result"].update(signal)
                minimum_budget = 2 * len(required)

                portfolio = build_renjiu_portfolio(predictions, budget=minimum_budget)

                self.assertTrue(portfolio["available"])
                protected = portfolio["picks"][0]
                self.assertEqual(set(protected["selections"]), required)
                self.assertEqual(portfolio["cost"], minimum_budget)
                self.assertTrue(portfolio["constraints"]["mandatory_covers_ok"])
                unavailable = build_renjiu_portfolio(
                    predictions, budget=minimum_budget - 2
                )
                self.assertFalse(unavailable["available"])
                self.assertEqual(unavailable["picks"], [])

    def test_renjiu_preserves_explicit_required_cover_and_forbid_single(self):
        policies = (
            {"required_cover_codes": ["0"]},
            {"forbid_single": True},
            {"single_allowed": False},
        )
        for policy in policies:
            with self.subTest(policy=policy):
                predictions = [
                    _prediction(slot, probabilities=(0.65, 0.25, 0.1))
                    for slot in range(1, 10)
                ]
                predictions[0]["result"]["selection_policy"].update(policy)

                portfolio = build_renjiu_portfolio(predictions, budget=4)

                self.assertTrue(portfolio["available"])
                required = {"3", "0"} if "required_cover_codes" in policy else {"3", "1"}
                self.assertEqual(set(portfolio["picks"][0]["selections"]), required)
                self.assertTrue(portfolio["constraints"]["mandatory_covers_ok"])
                self.assertFalse(build_renjiu_portfolio(predictions, budget=2)["available"])

    def test_renjiu_never_selects_duplicate_slots(self):
        predictions = [_prediction(slot) for slot in range(1, 10)]
        duplicate = _prediction(1, probabilities=(0.99, 0.005, 0.005), risk=0)

        portfolio = build_renjiu_portfolio([*predictions, duplicate], budget=64)

        self.assertTrue(portfolio["available"])
        self.assertEqual(len(portfolio["picks"]), 9)
        self.assertEqual(len({pick["slot"] for pick in portfolio["picks"]}), 9)
        self.assertTrue(portfolio["constraints"]["unique_slots_ok"])
        impossible = build_renjiu_portfolio([*predictions[:8], duplicate], budget=64)
        self.assertFalse(impossible["available"])
        self.assertEqual(impossible["picks"], [])

    def test_renjiu_cannot_buy_past_budget_or_drop_mandatory_doubles(self):
        predictions = [
            _prediction(slot, double=slot <= 6, probabilities=(0.6, 0.3, 0.1))
            for slot in range(1, 10)
        ]

        portfolio = build_renjiu_portfolio(predictions, budget=64)

        self.assertFalse(portfolio["available"])
        self.assertEqual(portfolio["max_lines"], 32)
        self.assertEqual(portfolio["picks"], [])

    def test_renjiu_rejects_hard_exposure_violations_without_relaxing_risk(self):
        for exposure in ("league", "direction", "risk"):
            with self.subTest(exposure=exposure):
                predictions = [_prediction(slot) for slot in range(1, 10)]
                if exposure == "league":
                    for item in predictions[:5]:
                        item["league_name"] = "英超"
                elif exposure == "direction":
                    for item in predictions[:7]:
                        item["result"]["selection_policy"]["primary"] = "主胜"
                        item["result"]["selection_policy"]["selection_codes"] = ["3"]
                else:
                    for item in predictions[:4]:
                        item["result"]["selection_policy"]["risk_index"] = 70

                portfolio = build_renjiu_portfolio(predictions, budget=64)

                self.assertFalse(portfolio["available"])
                self.assertEqual(portfolio["picks"], [])

    def test_renjiu_zero_budget_does_not_fall_back_to_default(self):
        predictions = [_prediction(slot) for slot in range(1, 10)]

        portfolio = build_renjiu_portfolio(predictions, budget=0)

        self.assertFalse(portfolio["available"])
        self.assertEqual(portfolio["budget"], 0)
        self.assertEqual(portfolio["max_lines"], 0)
        self.assertEqual(portfolio["picks"], [])

    def test_renjiu_policy_only_inputs_keep_compatibility(self):
        predictions = [_prediction(slot, double=slot <= 2) for slot in range(1, 10)]

        portfolio = build_renjiu_portfolio(predictions, budget=64)

        self.assertTrue(portfolio["available"])
        self.assertEqual(portfolio["ticket_lines"], 4)
        self.assertEqual(portfolio["cost"], 8)
        self.assertTrue(all(portfolio["constraints"].values()))
        for item, pick in zip(predictions, portfolio["picks"]):
            self.assertEqual(pick["selections"],
                             item["result"]["selection_policy"]["selection_codes"])

    def test_fourteen_available_requires_all_exposure_constraints(self):
        portfolio = build_fourteen_portfolio(_balanced_fourteen(), budget=64)

        self.assertTrue(portfolio["available"])
        self.assertEqual(len(portfolio["picks"]), 14)
        self.assertEqual(portfolio["ticket_lines"], 1)
        self.assertEqual(portfolio["cost"], 2)
        self.assertTrue(all(portfolio["constraints"].values()))

    def test_fourteen_affordability_does_not_override_exposure_constraints(self):
        constraints = (
            ("league_exposure_ok", "league"),
            ("primary_direction_exposure_ok", "direction"),
            ("high_risk_exposure_ok", "risk"),
            ("unique_slots_ok", "duplicate"),
        )
        for constraint, scenario in constraints:
            with self.subTest(scenario=scenario):
                predictions = _balanced_fourteen()
                if scenario == "league":
                    for item in predictions[:5]:
                        item["league_name"] = "英超"
                elif scenario == "direction":
                    predictions = [_prediction(slot) for slot in range(1, 15)]
                elif scenario == "risk":
                    for item in predictions[:4]:
                        item["result"]["selection_policy"]["risk_index"] = 70
                else:
                    predictions[-1]["slot"] = predictions[0]["slot"]

                portfolio = build_fourteen_portfolio(predictions, budget=64)

                self.assertLessEqual(portfolio["cost"], 64)
                self.assertFalse(portfolio["available"])
                self.assertFalse(portfolio["constraints"][constraint])

    def test_fourteen_reports_blocked_supplied_gate(self):
        for invalid in (
            {"prediction_blocked": True},
            {"market_quality_gate": {"passed": False}},
            {"market_quality_gate": {}},
        ):
            with self.subTest(invalid=invalid):
                predictions = _balanced_fourteen()
                predictions[3]["result"].update(invalid)

                portfolio = build_fourteen_portfolio(predictions, budget=64)

                self.assertFalse(portfolio["available"])
                self.assertEqual(portfolio["blocked_slots"], [4])
                self.assertEqual(len(portfolio["picks"]), 13)

    def test_fourteen_zero_budget_preserves_minimum_ticket(self):
        portfolio = build_fourteen_portfolio(_balanced_fourteen(), budget=0)

        self.assertFalse(portfolio["available"])
        self.assertEqual(portfolio["budget"], 0)
        self.assertEqual(portfolio["ticket_lines"], 1)
        self.assertEqual(portfolio["cost"], 2)
        self.assertEqual(len(portfolio["picks"]), 14)


if __name__ == "__main__":
    unittest.main()
