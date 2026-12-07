"""水位格式不应改变模型信号；采集面板变化不能伪造价格变化。"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from domain.market_water import normalize_water_pair, normalize_water_block, water_movement, comparable_water_block
from domain.operation_weight_learner import extract_delta_vector, refresh_operation_weights, FEATURE_SCHEMA_VERSION
from domain.postprocess_ou_signal import _OverUnderSignalMixin
from domain.upset import UpsetAnalyzer
from okooo_live_snapshot import extract_current_odds
from okooo_save_snapshot import (
    _parse_asian_on_current_page, _parse_totals_on_current_page, _extract_totals_time_point,
    _parse_europe_on_current_page, _parse_kelly_on_current_page, _parse_kelly_anywhere_on_page,
)
from test_market_change_integrity import TextBrowser


class TestWaterDataContract(unittest.TestCase):
    def test_totals_profile_ignores_changed_company_water_and_normalizes_formats(self):
        from domain.odds import HistoricalOddsReference
        block = {"initial": {"line": 2.5, "over": 2.1, "under": 1.8, "water_companies": ["A"]},
                 "final": {"line": 2.5, "over": 1.8, "under": 2.1, "water_companies": ["B"]}}
        profile = HistoricalOddsReference._extract_market_movement_profile({"大小球": block})
        self.assertEqual(profile["totals_direction"], "balanced")
        self.assertEqual(profile["totals_strength"], 0)
        mixed = {"initial": {"line": 2.5, "over": 1.1, "under": .8, "format": "hong_kong"},
                 "final": {"line": 2.5, "over": 1.95, "under": 1.8, "format": "decimal"}}
        native = HistoricalOddsReference._extract_market_movement_profile({"大小球": mixed})
        decimal = HistoricalOddsReference._extract_market_movement_profile({
            "大小球": normalize_water_block(mixed, ("over", "under"))})
        self.assertEqual(native, decimal)

    def test_declared_high_hk_and_low_decimal_are_not_guessed(self):
        self.assertEqual(normalize_water_pair({"over": 1.3, "under": 1.4, "format": "hong_kong"})["over_decimal"], 2.3)
        self.assertEqual(normalize_water_pair({"over": 1.1, "under": 1.15, "format": "decimal"})["over_decimal"], 1.1)

    def test_invalid_formats_and_nonfinite_prices_are_rejected(self):
        for fmt, value in (("american", 2), ("decimal", float("nan")), ("hong_kong", float("inf")), ("decimal", .9)):
            self.assertFalse(normalize_water_pair({"over": value, "under": value, "format": fmt})["available"])

    def test_format_switch_keeps_zero_movement_and_no_drop_signal(self):
        initial = {"line": 2.5, "over": .9, "under": .95, "format": "hong_kong"}
        final = {"line": 2.5, "over": 1.9, "under": 1.95, "format": "decimal"}
        block = {"initial": initial, "final": final}
        self.assertEqual(water_movement(block, ("over", "under"))["delta"], {"over": 0, "under": 0})
        mixin = _OverUnderSignalMixin()
        mixin._safe_float = lambda x: float(x) if x is not None else None
        result = mixin.extract_over_under_market_signal({"大小球": block})
        self.assertNotIn("over_water_drop", result["signals"])
        self.assertNotIn("under_water_drop", result["signals"])

    def test_normalization_is_idempotent_and_preserves_original(self):
        block = {"initial": {"home_water": .9, "away_water": .95},
                 "final": {"home_water": .8, "away_water": 1.05}}
        result = normalize_water_block(block)
        self.assertEqual(normalize_water_block(result), result)
        self.assertEqual(block["initial"]["home_water"], .9)
        self.assertEqual(result["initial"]["water_raw"]["home_water"], .9)
        self.assertAlmostEqual(result["delta"]["home_water"], -.1)

    def test_panel_changed_suppresses_movement_but_preserves_final(self):
        block = {"initial": {"home_water": 1.9, "away_water": 1.9, "water_companies": ["A"]},
                 "final": {"home_water": 1.8, "away_water": 2, "water_companies": ["A", "B"]}}
        result = comparable_water_block(block)
        self.assertEqual(result["water_comparison"]["reason"], "company_panel_changed")
        self.assertNotIn("home_water", result["initial"])
        self.assertEqual(result["final"]["home_water"], 1.8)
        self.assertIsNone(result["delta"]["home_water"])
        self.assertNotIn("home_water", comparable_water_block(result)["initial"])

    def test_learning_return_rate_change_does_not_fake_direction(self):
        euro = {"initial": {"home": 2, "draw": 4, "away": 4},
                "final": {"home": 2.2, "draw": 4.4, "away": 4.4}}
        result = extract_delta_vector(euro)
        self.assertAlmostEqual(result["euro_fav_imp_move"], 0)
        self.assertAlmostEqual(result["euro_spread_widen"], 0)

    def test_learning_receive_switch_weakens_home_support(self):
        euro = {"initial": {"home": 2, "draw": 3.5, "away": 4},
                "final": {"home": 2, "draw": 3.5, "away": 4}}
        asian = {"initial": {"handicap": -.25, "home_water": .9, "away_water": .9},
                 "final": {"handicap": .5, "home_water": 1.9, "away_water": 1.9}}
        result = extract_delta_vector(euro, asian)
        self.assertEqual(result["hcp_deepen"], -.75)
        self.assertEqual(result["fav_water_drop"], 0)

    def test_old_schema_cache_is_rebuilt_even_if_recent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            paths = type("Paths", (), {"runtime_file": lambda self, name: root / name})()
            (root / "operation_weights.json").write_text(json.dumps({"weights": {"old": {}}}))
            (root / "prediction_archive.json").write_text(json.dumps({"match": {
                "actual_score": "2-0", "market_snapshot": {"欧赔": {
                    "initial": {"home": 2, "draw": 4, "away": 4},
                    "final": {"home": 2, "draw": 4, "away": 4}}}}}))
            result = refresh_operation_weights(paths)
            self.assertEqual(result["feature_schema_version"], FEATURE_SCHEMA_VERSION)
            self.assertNotIn("old", result["weights"])

    def test_normal_decimal_water_not_automatically_high(self):
        analyzer = object.__new__(UpsetAnalyzer)
        base = {"final": {"handicap_value": -1, "home_water": 1.9, "away_water": 1.9}}
        result = analyzer.analyze_handicap_vs_strength("H", "A", 20, base)
        self.assertFalse(any("水位偏高" in w for w in result["warning_factors"]))
        base["final"]["home_water"] = 2.1
        result = analyzer.analyze_handicap_vs_strength("H", "A", 20, base)
        self.assertTrue(any("水位偏高" in w for w in result["warning_factors"]))

    def test_live_extraction_carries_format_and_timeseries(self):
        result = extract_current_odds({"大小球": {"format": "hong_kong",
            "final": {"line": 2.5, "over": 1.3, "under": .7},
            "snapshots": [{"captured_at": "2026-10-27T12:00:00"}]}})
        self.assertEqual(result["大小球"]["final"]["over"], 2.3)
        self.assertEqual(len(result["大小球"]["snapshots"]), 1)

    def test_time_point_preserves_format_and_company_provenance(self):
        point = _extract_totals_time_point({"final": {"line": 2.5, "over": 1.3,
            "under": .7, "format": "hong_kong", "water_companies": ["A"]}}, "2026-10-27T12:00:00")
        self.assertEqual(point["format"], "hong_kong")
        self.assertEqual(point["water_companies"], ["A"])
        block = {"initial": point, "final": {**point, "over": 2.3, "under": 1.7, "format": "decimal"}}
        self.assertEqual(water_movement(block, ("over", "under"))["delta"]["over"], 0)

    def test_market_format_inherits_into_company_ev_quotes(self):
        from domain.actuarial_calibration import quoted_totals
        market = {"format": "hong_kong", "companies": [{"company": "Bet365",
            "final": {"line": 2.5, "over": 1.3, "under": .7}}]}
        normalized = normalize_water_block(market, ("over", "under"))
        self.assertEqual(quoted_totals(normalized, 2.5)["over"], 2.3)
        self.assertEqual(quoted_totals(normalized, 2.5)["under"], 1.7)

    def test_market_format_inherits_into_selection_probabilities(self):
        from domain.selection_policy import _totals_context
        line, over, under = _totals_context({"market_snapshot": {"大小球": {
            "format": "hong_kong", "final": {"line": 2.5, "over": 1.3, "under": .7}}}})
        self.assertEqual(line, 2.5)
        self.assertAlmostEqual(over, (1 / 2.3) / (1 / 2.3 + 1 / 1.7))

    def test_nonfinite_handicap_never_becomes_level_ball(self):
        from domain.odds import parse_handicap_value
        from domain.market_quality import assess_full_real_market
        for value in (float("nan"), float("inf"), "nan", "inf", "nan/0"):
            self.assertIsNone(parse_handicap_value(value))
        for value in (.12, 365, float("nan")):
            gate = assess_full_real_market({"亚值": {"final": {
                "handicap": value, "home_water": 1.9, "away_water": 1.9}}})
            self.assertFalse(gate["checks"]["asian_final"])

    def test_kelly_stake_rejects_nonfinite_and_invalid_probability(self):
        from domain.postprocess_kelly import _KellyMixin
        for p, odds in ((.5, float("inf")), (float("nan"), 2), (1.1, 2), (-.1, 2)):
            self.assertIsNone(_KellyMixin.kelly_fraction(p, odds))
        self.assertAlmostEqual(_KellyMixin.kelly_fraction(.6, 2), .2)

    def test_live_extraction_keeps_kelly_company_and_original_line(self):
        kelly = {"company": "A", "companies": [{"company": "A"}],
                 "_matched_line": "raw", "final": {"home": .9, "draw": .95, "away": .97}}
        result = extract_current_odds({"凯利": kelly})["凯利"]
        for key, value in kelly.items():
            self.assertEqual(result[key], value)
        self.assertTrue(result["available"])
        self.assertEqual(result["initial_status"], "unavailable")
        for name in ("欧赔", "亚值", "大小球", "凯利"):
            self.assertIsInstance(extract_current_odds({name: []})[name], dict)

    def test_invalid_kelly_is_suppressed_and_original_preserved(self):
        from domain.market_water import normalize_market_water
        for value in (0, -1, float("nan"), float("inf")):
            source = {"home": .9, "draw": value, "away": .95}
            block = normalize_market_water({"凯利": {"final": source}})["凯利"]
            self.assertFalse(block["available"])
            self.assertEqual(block["final"], {})
            self.assertIs(block["final_raw"], source)
        source = {"home": .9, "draw": .95, "away": .97}
        block = normalize_market_water({"凯利": {"blocked": True, "final": source}})["凯利"]
        self.assertEqual(block["final"], {})
        self.assertFalse(block["available"])

    def test_invalid_final_cannot_be_reported_available(self):
        for name, row in (("欧赔", {"home": float("nan"), "draw": 3, "away": 4}),
                          ("亚值", {"handicap": .12, "home_water": 1.9, "away_water": 1.9}),
                          ("大小球", {"line": 2.12, "over": 1.9, "under": 1.9}),
                          ("凯利", {"home": .9, "draw": 0, "away": .95})):
            result = extract_current_odds({name: {"found": True, "final": row}})
            self.assertEqual(result["market_fetch_status"][name]["status"], "unavailable")

    @unittest.skipUnless(shutil.which("node"), "离线执行实际采集JS需要Node")
    def test_euro_average_row_is_not_an_extra_bookmaker(self):
        result = _parse_europe_on_current_page(TextBrowser([
            "9**均 2.00 3.50 3.80 2.00 3.50 3.80",
            "b**365 2.10 3.50 3.80 2.10 3.50 3.80",
            "皇* 2.20 3.50 3.80 2.20 3.50 3.80"]))
        self.assertEqual(len(result["companies"]), 2)
        self.assertAlmostEqual(result["final"]["home"], 2.15)

    @unittest.skipUnless(shutil.which("node"), "离线执行实际采集JS需要Node")
    def test_conflicting_euro_company_exits_consensus(self):
        result = _parse_europe_on_current_page(TextBrowser([
            "Bet365 2.00 3.50 3.80 2.00 3.50 3.80",
            "Bet365 2.10 3.50 3.80 2.10 3.50 3.80",
            "Pinnacle 2.20 3.50 3.80 2.20 3.50 3.80"]))
        self.assertEqual({c["company"] for c in result["companies"]}, {"Pinnacle"})

    @unittest.skipUnless(shutil.which("node"), "离线执行实际采集JS需要Node")
    def test_kelly_does_not_complete_initial_from_neighbor(self):
        result = _parse_kelly_on_current_page(TextBrowser([
            "Bet365 0.90 0.91 0.92 Pinnacle 0.93 0.94 0.95 0.96 0.97 0.98"]))
        self.assertEqual({c["company"] for c in result["companies"]}, {"Pinnacle"})

    @unittest.skipUnless(shutil.which("node"), "离线执行实际采集JS需要Node")
    def test_masked_kelly_preserves_companies_and_does_not_convert_water(self):
        result = _parse_kelly_anywhere_on_page(TextBrowser([
            "9**均 0.90 0.91 0.92 0.93 0.94 0.95",
            "b**365 0.80 0.90 0.95 0.90 0.95 1.00",
            "皇* 0.90 0.90 0.95 1.00 0.95 1.00"]))
        self.assertEqual(len(result["companies"]), 2)
        self.assertAlmostEqual(result["final"]["home"], .95)
        self.assertTrue(all(c["_matched_line"] for c in result["companies"]))

    @unittest.skipUnless(shutil.which("node"), "离线执行实际采集JS需要Node")
    def test_asian_aggregation_uses_same_company_transition(self):
        result = _parse_asian_on_current_page(TextBrowser([
            "B**365 1.80半球2.00 1.90半球1.90 >",
            "皇* 1.80半球2.00 1.90半球1.90 >",
            "立* 1.90平/半1.90 1.40半球2.50 >"]))
        self.assertEqual(set(result["initial"]["water_companies"]), set(result["final"]["water_companies"]))
        self.assertAlmostEqual(result["final"]["home_water"], 1.9)

    @unittest.skipUnless(shutil.which("node"), "离线执行实际采集JS需要Node")
    def test_totals_aggregation_normalizes_mixed_formats_before_average(self):
        result = _parse_totals_on_current_page(TextBrowser([
            "B**365 0.90 2.5 0.95 1.90 2.5 1.95 >",
            "皇* 1.90 2.5 1.95 1.90 2.5 1.95 >"]))
        self.assertEqual(set(result["initial"]["water_companies"]), set(result["final"]["water_companies"]))
        self.assertEqual(result["initial"]["over"], result["final"]["over"])


if __name__ == "__main__":
    unittest.main()
