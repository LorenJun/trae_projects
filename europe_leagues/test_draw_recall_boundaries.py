"""平局候选最终决策与历史风险的时间、联赛边界回归。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from domain.adjustment_ledger import AdjustmentLedger
from domain.draw_risk import assess_draw_risk
from domain.inference import InferencePipelineService


class DrawRecallBoundariesTest(unittest.TestCase):
    def decide(self, probabilities=None, *, locked=False, enabled=True,
               allow_flip=True, ledger=None, odds=None):
        p = probabilities or {"home_win": .306879, "draw": .323569, "away_win": .369552}
        labels = {"home_win": "主胜", "draw": "平局", "away_win": "客胜"}
        ranked = sorted([(labels[k], v) for k, v in p.items()], key=lambda item: -item[1])
        ledger = ledger or AdjustmentLedger(p)
        output, diag = object.__new__(InferencePipelineService)._finalize_home_venue_draw_decision(
            ranked_probabilities=ranked,
            european_odds=odds or {"final": {"home": 3., "draw": 3., "away": 2.5}},
            home_advantage=1.12, policy={"enabled": enabled, "gap_threshold": .05,
                                        "market_draw_floor": .27},
            ledger=ledger, locked=locked, allow_flip=allow_flip)
        return ranked, output, diag, ledger

    def test_final_candidate_selects_draw_without_falsifying_probabilities(self):
        ranked, output, diag, ledger = self.decide()
        self.assertTrue(diag["applied"])
        self.assertEqual(output[0][0], "平局")
        self.assertEqual(dict(ranked), dict(output))
        self.assertEqual(ledger.snapshot()["final_decision"], "draw")
        self.assertTrue(diag["adjustment_ledger"]["decision_only"])

    def test_policy_lock_market_and_gap_reject_unqualified_candidates(self):
        for kwargs in ({"enabled": False}, {"locked": True}, {"allow_flip": False},
                       {"probabilities": {"home_win": .26, "draw": .32, "away_win": .42}},
                       {"odds": {"final": {"home": 2., "draw": 5., "away": 3.}}}):
            with self.subTest(kwargs=kwargs):
                ranked, output, diag, _ = self.decide(**kwargs)
                self.assertFalse(diag["applied"])
                self.assertEqual(output, ranked)

    def test_decision_respects_remaining_budget_duplicate_source_and_previous_flip(self):
        p = {"home_win": .306879, "draw": .323569, "away_win": .369552}
        budget = AdjustmentLedger(p, migration_budget=.001)
        duplicate = AdjustmentLedger(p)
        duplicate.arbitrate_decision(stage="prior", candidate_top="home_win",
                                    source_group="draw_market_confirmation")
        flipped = AdjustmentLedger(p)
        flipped.arbitrate_decision(stage="prior", candidate_top="home_win",
                                  source_group="other")
        for ledger, reason in ((budget, "decision_migration_budget_exceeded"),
                               (duplicate, "duplicate_source"),
                               (flipped, "second_flip_blocked")):
            with self.subTest(reason=reason):
                ranked, output, diag, _ = self.decide(ledger=ledger)
                self.assertFalse(diag["applied"])
                self.assertEqual(output, ranked)
                self.assertEqual(diag["adjustment_ledger"]["reason"], reason)

    def test_candidate_is_rechecked_after_probabilities_change(self):
        self.assertFalse(self.decide({"home_win": .26, "draw": .32, "away_win": .42})[2]["applied"])
        self.assertTrue(self.decide()[2]["applied"])

    def risk(self, records, market=None):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "samples.json"
            path.write_text(json.dumps({"records_by_league": records}))
            before = path.read_bytes()
            with patch("domain.draw_risk.prediction_memory_samples_path", return_value=path):
                result = assess_draw_risk(current_odds=market or self.market(),
                    base_dir=root, league_code="la_liga", cutoff="2026-10-01")
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(Path(root).iterdir()), [path])
            return result

    @staticmethod
    def market():
        return {"欧赔": {"final": {"draw": 4.2}},
                "亚值": {"final": {"handicap_value": 1.25}}}

    def sample(self, day="2026-09-30", result="平局"):
        return dict(self.market(), match_date=day, actual_result=result, actual_score="1-1")

    def test_history_excludes_same_day_future_unknown_dates_and_other_leagues(self):
        valid = [self.sample()] * 5 + [self.sample(result="主胜")] * 5
        excluded = [self.sample("2026-10-01"), self.sample("2026-10-02"),
                    self.sample(""), self.sample("bad")]
        clean = self.risk({"la_liga": valid})
        polluted = self.risk({"la_liga": valid + excluded, "serie_a": [self.sample()] * 100})
        self.assertEqual(clean, polluted)
        self.assertEqual(clean["baseline_sample_size"], 10)
        self.assertEqual(clean["history_cutoff_exclusive"], "2026-10-01")

    def test_unrelated_market_shape_cannot_inherit_high_risk_cohort(self):
        market = {"欧赔": {"final": {"draw": 3.2}},
                  "亚值": {"final": {"handicap_value": .25}}}
        result = self.risk({"la_liga": [self.sample()] * 5}, market)
        self.assertFalse(result["available"])
        self.assertEqual(result["reason"], "market_shape_not_applicable")

    def test_missing_cache_and_boundary_do_not_write_or_raise(self):
        self.assertEqual(assess_draw_risk(current_odds=self.market())["reason"],
                         "missing_history_boundary")
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "missing.json"
            with patch("domain.draw_risk.prediction_memory_samples_path", return_value=path):
                result = assess_draw_risk(current_odds=self.market(), league_code="la_liga",
                                         cutoff="2026-10-01")
            self.assertEqual(result["risk_level"], "unknown")
            self.assertFalse(path.exists())
