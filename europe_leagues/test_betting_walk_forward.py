from copy import deepcopy
import tempfile
import unittest
from pathlib import Path

from scripts.betting_decision_walk_forward import evaluate_walk_forward


class BettingWalkForwardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base_dir = tmp.name
        config_dir = Path(tmp.name) / "config"
        config_dir.mkdir()
        source = Path(__file__).resolve().parent / "config" / "betting_policy.json"
        (config_dir / "betting_policy.json").write_text(
            source.read_text(encoding="utf-8"), encoding="utf-8"
        )

    def _sample(self, match_id, day, *, league="premier_league", time="20:00"):
        market = {
            "欧赔": {"final": {"home": 2.0, "draw": 3.2, "away": 4.0}},
            "亚值": {"final": {"handicap_value": -0.5, "home_water": 0.9, "away_water": 0.95}},
            "大小球": {"final": {"line": 2.5, "over": 0.9, "under": 0.95}},
        }
        return {
            "match_id": str(match_id),
            "match_date": day,
            "match_time": time,
            "league": league,
            "league_name": "英超联赛",
            "actual_score": "1-0",
            "actual_winner": "home",
            "prematch_prediction": {
                "evidence_schema": 1,
                "generated_at": f"{day}T18:00:00+08:00",
                "recorded_at": f"{day}T18:05:00+08:00",
                "kickoff_at": f"{day}T{time}:00+08:00",
                "predicted_winner": "home",
                "final_probabilities": {"home_win": 0.7, "draw": 0.2, "away_win": 0.1},
                "selection_policy": {
                    "available": True,
                    "action": "single_allowed",
                    "selection_codes": ["3"],
                },
                "market_snapshot": market,
                "market_quality_gate": {"passed": True},
                "betting_decision": {
                    "market_grade": "S",
                    "recommended_market": "1x2",
                    "market_caution": False,
                    "market_avoid": False,
                },
            },
        }

    def _evaluate(self, samples):
        before = deepcopy(samples)
        report = evaluate_walk_forward(samples, base_dir=self.base_dir)
        self.assertEqual(samples, before)
        return report

    def test_evidence_readiness_uses_only_prior_matches(self):
        samples = {
            str(index): self._sample(index, f"2026-01-{index + 1:02d}")
            for index in reversed(range(22))
        }
        report = self._evaluate(samples)
        actions = report["overall"]["by_action"]
        self.assertEqual(actions["shadow"]["decision_count"], 20)
        self.assertEqual(actions["bet"]["decision_count"], 2)
        self.assertEqual(report["overall"]["shadow_replay_count"], 0)
        self.assertEqual(report["sample_count"], 22)
        self.assertEqual(report["excluded_evidence"], {})
        self.assertEqual(
            [row["prior_league_samples"] for row in report["records"]], list(range(22))
        )
        self.assertEqual(
            [row["match_id"] for row in report["records"]],
            [str(index) for index in range(22)],
        )
        self.assertTrue(all(row["profit"] == 1.0 for row in report["records"]))
        self.assertTrue(
            all(row["evaluation_mode"] == "walk_forward_shadow" for row in report["records"])
        )

    def test_mutable_full_fields_cannot_change_frozen_decisions_or_odds(self):
        sample = self._sample("frozen", "2026-01-01")
        baseline = self._evaluate({"frozen": sample})
        sample.update({
            "predicted_winner": "away",
            "final_probabilities": {"home_win": 0.1, "draw": 0.1, "away_win": 0.8},
            "selection_policy": {"available": True, "action": "avoid"},
            "market_quality_gate": {"passed": False},
            "market_grade": "C",
            "market_avoid": True,
            "market_caution": True,
            "recommended_market": "over_under",
            "market_snapshot": {"欧赔": {"final": {"home": 9.0}}},
            "closing_prices": {"euro": {"home": 9.0, "away": 1.1}},
            "predicted_ou": {"side": "大", "line": 0.5},
            "betting_decision": {"action": "no_bet", "recommended_market": "ah"},
        })
        self.assertEqual(self._evaluate({"frozen": sample}), baseline)
        record = baseline["records"][0]
        self.assertEqual(record["action"], "shadow")
        self.assertEqual(record["selection_action"], "single_allowed")
        self.assertEqual(record["market"], "1x2")
        self.assertEqual(record["profit"], 1.0)
        self.assertEqual(record["odds_bucket"], "1.80-2.19")

    def test_invalid_evidence_is_excluded_and_never_trains_readiness(self):
        invalid = {}
        reasons = {}
        for reason in (
            "unverified_legacy", "missing_time", "invalid_time_order",
            "post_kickoff", "match_date_mismatch", "prematch_missing_market_gate",
            "identity_conflict",
        ):
            sample = self._sample(reason, "2026-01-01")
            version = sample["prematch_prediction"]
            if reason == "unverified_legacy":
                sample.update(deepcopy(version))
                del sample["prematch_prediction"]
            elif reason == "missing_time":
                del version["recorded_at"]
            elif reason == "invalid_time_order":
                version["generated_at"] = "2026-01-01T18:06:00+08:00"
            elif reason == "post_kickoff":
                version["recorded_at"] = version["kickoff_at"]
            elif reason == "match_date_mismatch":
                version["kickoff_at"] = "2026-01-02T20:00:00+08:00"
            elif reason == "prematch_missing_market_gate":
                del version["market_quality_gate"]
                sample["market_quality_gate"] = {"passed": True}
            else:
                sample["identity_conflicts"] = ["conflicting match identity"]
            invalid[reason] = sample
            reasons[reason] = 1
        valid = self._sample("valid", "2026-01-02")
        report = self._evaluate({**invalid, "valid": valid})
        self.assertEqual(report["excluded_evidence"], reasons)
        self.assertEqual(report["sample_count"], 1)
        self.assertEqual(report["records"][0]["match_id"], "valid")
        self.assertEqual(report["records"][0]["prior_league_samples"], 0)
        self.assertEqual(report["records"][0]["action"], "shadow")

    def test_frozen_selection_and_betting_avoid_are_not_rescued_by_full_fields(self):
        for field in ("selection_policy", "betting_decision"):
            with self.subTest(field=field):
                sample = self._sample("avoid", "2026-01-01")
                sample["selection_policy"] = {
                    "available": True, "action": "single_allowed", "selection_codes": ["3"]
                }
                sample["market_avoid"] = False
                if field == "selection_policy":
                    sample["prematch_prediction"][field]["action"] = "avoid"
                else:
                    sample["prematch_prediction"][field]["market_avoid"] = True
                row = self._evaluate({"avoid": sample})["records"][0]
                self.assertEqual(row["action"], "no_bet")
                self.assertIsNone(row["profit"])
                self.assertEqual(row["odds_bucket"], "missing")
                self.assertEqual(
                    row["selection_action"],
                    "avoid" if field == "selection_policy" else "single_allowed",
                )

    def test_same_day_nineteen_matches_withhold_counts_until_next_day(self):
        samples = {"prior": self._sample("prior", "2026-01-01")}
        samples.update({
            f"day-{index:02d}": self._sample(
                f"day-{index:02d}", "2026-01-02", time="21:00" if index % 2 else "20:00"
            )
            for index in range(19)
        })
        samples["next-0"] = self._sample("next-0", "2026-01-03")
        samples["next-1"] = self._sample("next-1", "2026-01-03", time="21:00")
        report = self._evaluate(dict(reversed(list(samples.items()))))
        records = report["records"]
        same_day = [row for row in records if row["match_date"] == "2026-01-02"]
        next_day = [row for row in records if row["match_date"] == "2026-01-03"]
        self.assertEqual(len(same_day), 19)
        self.assertEqual([row["prior_league_samples"] for row in same_day], [1] * 19)
        self.assertEqual([row["action"] for row in same_day], ["shadow"] * 19)
        self.assertEqual([row["prior_league_samples"] for row in next_day], [20, 20])
        self.assertEqual([row["action"] for row in next_day], ["bet", "bet"])
        self.assertEqual(
            [row["match_id"] for row in same_day],
            [f"day-{index:02d}" for index in range(0, 19, 2)]
            + [f"day-{index:02d}" for index in range(1, 19, 2)],
        )
        self.assertEqual(report["train_window"]["overall"]["decision_count"], 1)
        self.assertEqual(report["holdout_window"]["overall"]["decision_count"], 21)
        self.assertEqual(report["holdout_window"]["by_action"]["shadow"]["decision_count"], 19)
        self.assertEqual(report["holdout_window"]["by_action"]["bet"]["decision_count"], 2)

    def test_all_same_day_stays_in_holdout_without_training(self):
        samples = {
            str(index): self._sample(index, "2026-01-01") for index in range(21)
        }
        report = self._evaluate(samples)
        self.assertEqual(report["sample_count"], 21)
        self.assertEqual(report["train_window"]["overall"]["decision_count"], 0)
        self.assertEqual(report["holdout_window"]["overall"]["decision_count"], 21)
        self.assertEqual(report["overall"]["by_action"]["shadow"]["decision_count"], 21)
        self.assertEqual([row["prior_league_samples"] for row in report["records"]], [0] * 21)

    def test_prior_samples_are_isolated_by_league_and_unfinished_games_are_ignored(self):
        samples = {
            "a": self._sample("a", "2026-01-01"),
            "b": self._sample("b", "2026-01-02", league="la_liga"),
            "c": self._sample("c", "2026-01-03"),
            "unfinished": self._sample("unfinished", "2026-01-01"),
        }
        samples["unfinished"]["actual_winner"] = None
        report = self._evaluate(samples)
        self.assertEqual(report["sample_count"], 3)
        self.assertEqual(report["excluded_evidence"], {})
        self.assertEqual([row["match_id"] for row in report["records"]], ["a", "b", "c"])
        self.assertEqual([row["prior_league_samples"] for row in report["records"]], [0, 0, 1])

    def test_frozen_asian_and_totals_prices_are_used_for_settlement(self):
        for market, expected_profit in (("ah", 0.9), ("over_under", 0.95)):
            with self.subTest(market=market):
                sample = self._sample(market, "2026-01-01")
                version = sample["prematch_prediction"]
                version["betting_decision"]["recommended_market"] = market
                if market == "over_under":
                    sample["league"] = "bundesliga"
                    version["over_under"] = {"line": 2.5, "over": 0.2, "under": 0.8}
                sample["recommended_market"] = "1x2"
                sample["closing_prices"] = {
                    "asian": {"line": 1.5, "home": 5.0, "away": 5.0},
                    "totals": {"line": 0.5, "over": 5.0, "under": 5.0},
                }
                sample["predicted_ou"] = {"side": "大", "line": 0.5}
                row = self._evaluate({market: sample})["records"][0]
                self.assertEqual(row["action"], "shadow")
                self.assertEqual(row["market"], market)
                self.assertAlmostEqual(row["profit"], expected_profit)
                self.assertEqual(
                    row["odds_bucket"],
                    "water<=0.90" if market == "ah" else "water0.91-1.00",
                )

    def test_empty_samples_have_empty_records_and_windows(self):
        report = self._evaluate({})
        self.assertEqual(report["sample_count"], 0)
        self.assertEqual(report["records"], [])
        self.assertEqual(report["excluded_evidence"], {})
        self.assertEqual(report["method"], "match_date_grouped_expanding_certified_evidence")
        for window in ("train_window", "holdout_window", "overall"):
            self.assertEqual(report[window]["overall"]["decision_count"], 0)
            self.assertEqual(report[window]["by_action"], {})


if __name__ == "__main__":
    unittest.main()
