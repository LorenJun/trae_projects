from copy import deepcopy
from itertools import combinations
import unittest

from domain.trial_pool import allocate_joint_tickets, _rows, build_trial_renjiu_plans
from domain.trial_validation import apply_totals_observation_gate, freeze_validation_variants
from domain.lightweight_score_projection import project_lightweight_scores, projected_score_probability
from domain.totals_settlement import totals_pick


class TrialOptimizationTest(unittest.TestCase):
    def rows(self, count=9):
        return [{"slot": i + 1, "primary": "主胜", "league": str(i // 3),
                 "risk_index": 10, "selections": ["3", "1"],
                 "probabilities": {"3": .7 - i * .01, "1": .2 + i * .01, "0": .1}}
                for i in range(count)]

    def test_budget_expands_joint_risk_coverage_and_discloses_losses(self):
        rows = self.rows()
        original = deepcopy(rows)
        small, large = (allocate_joint_tickets(rows, n) for n in (32, 64))
        for allocation, n in ((small, 32), (large, 64)):
            self.assertEqual(allocation["lines"], n)
            self.assertEqual(len(set(allocation["tickets"])), n)
            self.assertEqual(allocation["full_pool_lines"], 512)
            self.assertEqual(allocation["joint_combination_coverage"], n / 512)
            self.assertFalse(allocation["full_protection_available"])
            for scenario in allocation["scenario_coverage"]:
                count = sum(all(ticket[int(slot) - 1] == code
                                for slot, code in scenario["assignments"].items())
                            for ticket in allocation["tickets"])
                self.assertEqual(count, scenario["covered_lines"])
                self.assertGreaterEqual(count, scenario["minimum"])
            self.assertTrue(all(sum(c != "-" for c in ticket) == 9 for ticket in allocation["tickets"]))
        for i in range(3):
            self.assertGreaterEqual(sum(t[i] == "1" for t in large["tickets"]), 4)
        for i, j in combinations(range(3), 2):
            self.assertGreaterEqual(sum(t[i] == t[j] == "1" for t in large["tickets"]), 7)
        self.assertEqual(rows, original)
        self.assertEqual(small, allocate_joint_tickets(rows, 32))

    def test_insufficient_budget_never_returns_direction_only_protection(self):
        self.assertIsNone(allocate_joint_tickets(self.rows(), 1))
        self.assertIsNone(allocate_joint_tickets(self.rows(), 0))
        full = allocate_joint_tickets(self.rows(3), 32)
        self.assertEqual(full["lines"], 8)
        self.assertTrue(full["full_protection_available"])

    def test_trial_scope_requires_frozen_selection_and_real_three_markets(self):
        from domain.selection_decision import seal
        from test_lightweight_memory_prediction import LightweightMemoryPredictionTest
        snapshot = LightweightMemoryPredictionTest()._snapshot()
        result = {"issue_mode": "market_trial", "production_qualified": False,
                  "market_snapshot": snapshot,
                  "final_probabilities": {"home_win": .6, "draw": .25, "away_win": .15},
                  "selection_policy": {"available": True, "primary": "主胜",
                     "selection_codes": ["3", "1"], "required_cover_codes": ["3", "1"],
                     "forbid_single": True, "risk_index": 15}}
        seal(result, scope="candidate_observation")
        item = {"slot": 1, "league_name": "英超", "result": result}
        self.assertEqual(len(_rows([item])), 1)
        self.assertEqual(_rows([item, item]), [])
        for mutation in ({"prediction_blocked": True}, {"issue_mode": "formal"},
                         {"production_qualified": True},
                         {"market_snapshot": {"欧赔": snapshot["欧赔"]}}):
            changed = {**deepcopy(result), **mutation}
            seal(changed, scope="candidate_observation")
            self.assertEqual(_rows([{**item, "result": changed}]), [])
        missing = deepcopy(item)
        missing["result"].pop("selection_decision")
        self.assertEqual(_rows([missing]), [])
        with self.assertRaises(ValueError):
            build_trial_renjiu_plans({}, base_dir=".")

    def test_weak_weights_observe_without_mutating_price_or_score_inputs(self):
        from domain.fourteen_issue_prediction import _ou_summary, _ou_detail
        for weight in (.48, .496, .5, .504, .52):
            ou = {"available": True, "line": 2.75, "over": weight, "under": 1 - weight,
                  "probability_semantics": "price_implied_weight"}
            apply_totals_observation_gate(ou)
            self.assertIsNone(totals_pick(ou))
            self.assertEqual(ou["over"], weight)
            self.assertIn("中性", _ou_summary({"over_under": ou}))
            self.assertEqual(_ou_detail({"over_under": ou})["direction"], "中性")
            self.assertFalse(ou["trial_observation_gate"]["validated_threshold"])
        ou = {"available": True, "line": 2.5, "over": .54, "under": .46,
              "market_price_weights": {"over": .52, "under": .48}}
        apply_totals_observation_gate(ou)
        self.assertIsNone(totals_pick(ou))  # candidate shift cannot manufacture an edge
        strong = {"available": True, "line": 2.5, "over": .55, "under": .45}
        apply_totals_observation_gate(strong)
        self.assertEqual(totals_pick(strong)["side"], "大")

    def test_shadow_tail_preserves_marginals_and_asian_stakes(self):
        p = {"home_win": .3, "draw": .25, "away_win": .45}
        for side in ("home", "away"):
            projection = project_lightweight_scores(p, 2.75, .53, league_code="championship",
                                                   side_tail={"side": side, "strength": .05})
            # Integrate the public cell probabilities independently from the fit.
            cells = [(h, a, projected_score_probability(projection, [h, a]))
                     for h in range(18) for a in range(18)]
            for key, predicate in (("home_win", lambda h, a: h > a),
                                   ("draw", lambda h, a: h == a),
                                   ("away_win", lambda h, a: h < a)):
                self.assertAlmostEqual(sum(v for h, a, v in cells if predicate(h, a)), p[key], places=7)
            wins = sum(v * ((h + a > 2.5) + (h + a > 3)) / 2 for h, a, v in cells)
            losses = sum(v * ((h + a < 2.5) + (h + a < 3)) / 2 for h, a, v in cells)
            self.assertAlmostEqual(wins / (wins + losses), .53, places=7)
            ranked = sorted(((f"{h}-{a}", v) for h, a, v in cells), key=lambda x: (-x[1], x[0]))[:3]
            self.assertEqual([s for s, _ in ranked], [s for s, _ in projection["global_top3"]])
            self.assertFalse(projection["production_qualified"])

    def test_frozen_controls_are_separate_and_never_replace_current_prediction(self):
        market = {"home_win": .55, "draw": .25, "away_win": .20}
        current = {"home_win": .545, "draw": .255, "away_win": .20}
        projection = project_lightweight_scores(current, 2.5, .52, league_code="premier_league")
        original = deepcopy(projection)
        frozen = freeze_validation_variants(market, .5, current, projection,
                                           league_code="premier_league", line=2.5)
        self.assertEqual(set(frozen["variants"]), {"market", "current", "tail_home", "tail_away"})
        self.assertEqual(frozen["variants"]["market"]["probabilities"], market)
        self.assertEqual(frozen["variants"]["current"]["probabilities"], current)
        self.assertEqual(projection, original)
        frozen["variants"]["current"]["projection"]["global_top3"].clear()
        self.assertEqual(projection, original)
        self.assertFalse(frozen["validated_improvement"])

    def test_public_trial_builder_consumes_whole_issue_freeze_and_rejects_tampering(self):
        import hashlib
        import json
        from pathlib import Path
        import tempfile
        from datetime import datetime, timedelta
        from domain.prediction_evidence import BEIJING
        from unittest.mock import patch
        from test_fourteen_market_trial import FourteenMarketTrialTest
        from storage.revisions import RevisionRepository, digest

        with tempfile.TemporaryDirectory() as root:
            fixture_time = datetime(2026, 12, 1, 12, tzinfo=BEIJING)
            with patch("test_fourteen_market_trial.datetime") as fixture_clock:
                fixture_clock.now.return_value = fixture_time
                clock, report = FourteenMarketTrialTest().delivery_fixture(root)
            repository = RevisionRepository(root)
            keys = ("issue", "slot", "match_id", "league_name", "home_team",
                    "away_team", "match_date", "match_time")
            for item in report["predictions"]:
                slot, result = item["slot"], item["result"]
                item["league_name"] = result["league_name"] = f"fixture_league_{(slot - 1) // 3}"
                result["issue_mode"] = "market_trial"
                primary = "主胜" if slot <= 6 else "客胜"
                result["selection_policy"] = {
                    "available": slot <= 9, "primary": primary,
                    "selection_codes": ["3", "1"] if slot <= 6 else ["0", "1"],
                    "required_cover_codes": ["1"], "forbid_single": True,
                    "risk_index": 10}
            fixtures = [{k: item[k] for k in keys} for item in report["predictions"]]
            with patch("storage.revisions.datetime") as ledger_clock:
                ledger_clock.now.return_value = clock
                run = repository.append("fourteen_issue_trial_run", report["run_id"], {
                    "run_id": report["run_id"], "issue": report["issue"],
                    "generated_at": report["generated_at"], "matches": fixtures})
                report["trial_run_reference"] = {k: run[k] for k in ("record_id", "payload_hash")}
                for item, fixture in zip(report["predictions"], fixtures):
                    record = repository.append("fourteen_issue_trial_decision",
                        f"{report['run_id']}:{item['slot']}", {
                            "run_reference": report["trial_run_reference"],
                            "fixture": fixture, "result": item["result"]})
                    item["decision_reference"] = {k: record[k] for k in ("record_id", "payload_hash")}
                    path = Path(report["evidence_dir"]) / f"decision_{item['slot']}.json"
                    path.write_text(json.dumps(item["result"]))
                    item["decision_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            original = digest(report)
            plans = build_trial_renjiu_plans(report, base_dir=root, now=clock)
            self.assertEqual(plans["candidate_count"], 9)
            self.assertEqual(plans["legal_match_combinations"], 1)
            for plan, budget in zip(plans["plans"], (64, 128)):
                self.assertTrue(plan["available"])
                self.assertEqual(plan["cost"], budget)
                self.assertEqual(plan["slots"], list(range(1, 10)))
                self.assertEqual(plan["joint_combination_coverage"], (budget // 2) / 512)
                self.assertTrue(all(p["decision_consumption"] == "verified_issue_freeze"
                                    for p in plan["picks"]))
            self.assertEqual(digest(report), original)
            with self.assertRaisesRegex(ValueError, "refresh_expired"):
                build_trial_renjiu_plans(report, base_dir=root, now=clock + timedelta(hours=2))
            report["predictions"][0]["result"]["selection_policy"]["selection_codes"] = ["3"]
            with self.assertRaisesRegex(ValueError, "independent_freeze_changed"):
                build_trial_renjiu_plans(report, base_dir=root, now=clock)


if __name__ == "__main__":
    unittest.main()
